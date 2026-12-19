"""从卡座的脚号与网络反查串阻、偏置、保护和屏蔽支路。输入不含图面位置。"""
from collections import defaultdict
from buslayout import require,natural

def mate(parts,k,t):
    # 四路独立电阻，按已核对的库符号脚号成对匹配，不能套用到共端排阻。
    if parts[k]['code']=='C192933':return str(9-int(t))
    return '1' if t=='2' else '2'

def analyze(d):
    p=d['pins'];parts=d['parts'];j=d['chip'];roles=d['roles']
    g=d['ground'];v=d['supply']
    expected={str(i)for i in range(1,10)}|{'S1','S2','S3','S4'}
    require(set(roles) in [expected,expected|{'10'}] and len(set(roles.values()))==len(roles),'卡座开关或屏蔽映射错误')
    require(set(roles.values())==set(parts[j]['tips']),'卡座库脚不匹配')
    separate='10' in roles
    require(parts[j]['code']==('C961682' if separate else 'C9900081624'),'未核验此卡座的端子映射')
    for n,k in roles.items():
        expected=(str(10+int(n[1])) if separate else 'G'+n[1]) if n.startswith('S') else n
        require(k==expected,'信号脚、开关或屏蔽映射改变 '+n)
    require({a+'.'+b for a,q in parts.items()for b in q['tips']}==set(p),'参考表缺脚或多脚')
    def net(n):return p[j+'.'+roles[n]]
    require(net('4')==v and net('6')==g and g!=v,'卡座供电或地脚错配')
    if '10' in roles:require(net('9')==g,'独立开关公共端非地，请单独复核')
    peers=defaultdict(list)
    for k in sorted(parts,key=natural):
        if k==j:continue
        array=parts[k]['code']=='C192933'
        require(set(parts[k]['tips'])==({str(i)for i in range(1,9)} if array else {'1','2'}),k+' 未核对的端子类型')
        for t in ('1234' if array else '1'):
            u=mate(parts,k,t);a,b=p[k+'.'+t],p[k+'.'+u]
            require(a and b and a!=b,k+' 支路短接或缺脚')
            peers[a].append((k,t,b));peers[b].append((k,u,a))
    rows=[];ports=d['directions']
    for n,role in [('5','CLK'),('3','CMD'),('7','DAT0'),('8','DAT1'),('1','DAT2'),('2','DAT3'),('10' if '10'in roles else '9','CD')]:
        s=net(n);links={}
        for k,t,other in peers[s]:
            if k.startswith('R') and other in ports:kind='series'
            elif k.startswith('R') and other!=g:kind='pull'
            elif k.startswith(('D','C')) and other==g:kind='shunt'
            else:raise ValueError('不支持的信号支路 '+k)
            require(kind not in links,'同类支路重复 '+s)
            links[kind]=(k,t,other)
        upstream=links['series'][2] if 'series'in links else s
        require(upstream in ports and ports[upstream]==('In' if role=='CLK' else 'Out' if role=='CD' else 'BI'),role+' 端口或方向错误')
        rows.append(dict(pin=n,role=role,net=s,port=upstream,**links))
    require(len(ports)==len(rows) and set(ports)=={r['port']for r in rows},'跨页端口重复或遗漏')
    bypass=[(k,t)for k,t,other in peers[v]if k.startswith('C') and other==g]
    require(0<len(bypass)<=3,'卡座旁路电容应为一至三只')
    arrays=[k for k in parts if parts[k]['code']=='C192933']
    if arrays:
        require(len(arrays)==1,'仅适用一颗四联独立上拉排阻')
        taps=[r['pull'] for r in rows if r.get('pull') and r['pull'][0]==arrays[0]]
        require(len(taps)==4 and len({t[2]for t in taps})==1 and len({min(int(t[1]),9-int(t[1]))for t in taps})==4,'排阻脚对或供电不一致')
    return rows,bypass

def layout(d,mode):
    rows,bypass=analyze(d)
    chip=d['chip'];parts=d['parts'];pins=d['pins'];roles=d['roles'];g=d['ground'];v=d['supply']
    # 在主干上依次放置串联、上拉与保护。缺少串阻时让上拉列向源端靠拢。
    has_series=any('series'in r for r in rows)
    pitch,pad,offset={'A':(90,35,0),'B':(80,25,-55),'C':(85,45,35)}[mode]
    array=next((k for k,p in parts.items() if p['code']=='C192933'),None)
    if array:
        rows=sorted(rows,key=lambda r:bool(r.get('pull') and r['pull'][0]==array))
    blocks={}
    left=885+offset;right=1165+offset;cx=left+140
    box=dict(x=cx,y=630,hw=115,hh=365,lead=25)
    loc={};attrs={};layout={};flags=[];wires=[];tracks={};labels={};texts=[];polys=[]
    teal='#006962';ink='#15384D';gray='#435F72';warm='#8B441D'
    def text(x,y,t,size=12,color=ink,bold=False):
        texts.append([x,y,t,size,color,0,bold,'Microsoft YaHei'])
    def line(x,y,u,ink=teal,w=1):polys.append([[x,y,u,y],ink,w,'none'])
    def put(k,x,y,rot,tx,ty,vx,vy,size=11,align=5):
        require(k not in layout,k+' 重复布置')
        layout[k]=[x,y,rot]
        attrs[k]=[[tx,ty,size,ink,align,True],[vx,vy,size-1,gray,align,True]]
    def flag(net,x,y,angle=0,ground=False):
        flags.append(dict(net=net,x=x,y=y,rotation=angle,**({'ground':True}if ground and net!='GND' else {})))
        return (x,y)
    def wire(net,*paths,label=None):wires.append(dict(net=net,points=paths,label=label))
    def tip(n,y,title,side=1):
        k=roles[n];require(k not in loc,'重复卡座脚')
        loc[k]=[side*140,y-630,180 if side>0 else 0];labels[k]=title
        return chip+'.'+k
    def two(k,first,vertical=False):
        # 实测库符号可能水平或竖直，按端点向量定旋转。
        a,b=first,'2' if first=='1'else '1'
        x,y=parts[k]['tips'][a];u,w=parts[k]['tips'][b]
        for angle in range(0,360,90):
            aligned=(x==u==0 and y>0>w) if vertical else (y==w==0 and x<0<u)
            if aligned:
                return angle,k+'.'+a,k+'.'+b
            x,y,u,w=-y,x,-w,u
        raise ValueError(k+' 库脚非轴对齐')
    put(chip,cx,630,0,left+25,1015,left+max(73,14+len(chip)*9)+25,1015,14,2)
    text(48,1115,'microSD    /    卡座与信号调理',24,ink,True)
    text(840,1112,d['source'],15,teal,True);text(1454,1112,'yf-eda',17,ink,True)
    line(48,1078,1600,teal,2)
    text(48,1025,'01    总线与检测',16,teal,True)
    text(1195+offset,1025,'02    供电与屏蔽',16,teal,True)
    bias=(505 if has_series else 395)+offset
    prot=(680 if has_series else 635)+offset
    if has_series:text(630 if array else 268,1025,'串联',12,gray)
    text(245 if array else bias-22,1025,'上拉',12,gray)
    if array:text(450,1025,'主控端口',12,gray)
    if any('shunt'in r for r in rows):text(prot-25,1025,'对地支路',12,gray)
    # 依据通道数量与分组空白居中
    top=630+3*pitch+pad
    def row_y(i):return top-i*pitch-pad*((i>=2)+(i>=6))
    if array:
        taps=[(row_y(i)+30,r['pull']) for i,r in enumerate(rows)if r.get('pull') and r['pull'][0]==array]
        yc=5*round((taps[0][0]+taps[-1][0])/10)
        half=max(abs(y-yc)for y,_ in taps)+20
        put(array,250,yc,0,206,yc+half+16,292,yc+half+16)
        pos={};legend={}
        for y,(k,t,rail)in taps:
            a=mate(parts,k,t)
            pos[a]=[-85,y-yc,0];pos[t]=[85,y-yc,180]
            ix=min(int(a),int(t))
            legend[a]='R'+str(ix)+'A';legend[t]='R'+str(ix)+'B'
        blocks[array]=dict(box=dict(x=250,y=yc,hw=60,hh=half,lead=25),loc=pos,legends=legend,array=True)
        tree=[(120,y)for y,_ in taps]
        wire(rail,[flag(rail,120,tree[0][1]+30),*tree],*[[pt,array+'.'+mate(parts,array,q[1])] for pt,(_,q)in zip(tree,taps)])
    for i,r in enumerate(rows):
        y=row_y(i);s=r['net'];port=r['port']
        pt=tip(r['pin'],y,r['role'], -1)
        entry=525 if array else 180
        flags.append(dict(net=port,x=entry,y=y,side='LEFT',direction=d['directions'][port]))
        start=(entry,y);path=['@'+port]
        if 'series'in r:
            k,t,_=r['series'];ang,a,b=two(k,'1' if t=='2' else '2')
            sx=640 if array else 290
            put(k,sx,y,ang,sx-26,y+15,sx+27,y+15)
            wire(port,[start,a]);start=b;path.extend([a,b])
        main=[start];branches=[]
        for kind,x in [('pull',bias),('shunt',prot)]:
            if kind not in r:continue
            k,t,rail=r[kind]
            if array and kind=='pull':
                require('series' not in r and 'shunt' not in r,'排阻行还含其他支路，需另排')
                x=730+offset
                main.append((x,y))
                if k==array:contact=k+'.'+t
                else:
                    ang,a,contact=two(k,mate(parts,k,t))
                    put(k,265,y+30,ang,237,y+46,294,y+46)
                    wire(rail,[flag(rail,170,y+30,90),a])
                branches.append([(x,y),(x,y+30),contact])
                continue
            ang,a,b=two(k,mate(parts,k,t))
            main.append((x,y))
            put(k,x-55,y+30,ang,x-77,y+45,x-28,y+45,10)
            branches.append([(x,y),(x,y+30),b])
            flagpt=flag(rail,x-100,y+30,90,kind=='shunt')
            wire(rail,[a,flagpt])
        main.append(pt)
        wire(s,main,*branches,label=[left-123,y+2,0] if port!=s and not s.startswith("$") else None)
        path.append(pt)
        tracks.setdefault('时钟与命令' if i<2 else '数据' if i<6 else '检测',[]).append(' '.join(path))
        if i in (1,5):line(390 if array else 48,y-30,left-25,'#C1CFD5')
    # 旁路电容同向落地，电源主干不穿越信号行。
    bus=[tip('4',940,'VDD')];floor=[]
    filters=[k for k in parts if k.startswith('L') and pins[k+'.2']==v]
    step=120
    if filters and len(bypass)>1:
        step=min(120,((1470-right-95-85)//(len(bypass)-1)//5)*5)
        require(step>=80,'磁珠与电容组净空不足，请换列距')
    for i,(k,t) in enumerate(bypass):
        x=right+95+i*step;ang,a,b=two(k,t,True)
        put(k,x,890,ang,x+16,898,x+16,879,11,2)
        bus.append((x,940));floor.append((x,840))
    full=right+115+(len(bypass)-1)*step
    if filters:
        k,=filters
        require(len(filters)==1 and parts[k]['fit'],'电源入口需一只已装磁珠')
        ang,a,b=two(k,'2')
        xx=right+215 if len(bypass)==1 else full+65
        put(k,xx,940,ang,xx-28,958,xx+41,958)
        bus.append(a)
        rail=pins[b];wire(rail,[b,flag(rail,xx+90,940,270)])
    else:
        bus.append(flag(v,full,965))
        pivot=(full,940);bus.insert(-1,pivot)
    wire(v,bus,*[[bus[i+1],k+'.'+t] for i,(k,t)in enumerate(bypass)],
         label=[right+16,942,0] if filters and not v.startswith('$') else None)
    wire(g,[*floor,flag(g,floor[-1][0]+45,840,270,True)],*[[k+'.'+('2' if t=='1' else '1'),floor[i]] for i,(k,t)in enumerate(bypass)])
    for n,y,title in [('6',775,'VSS'),('9',715,'SW_A')]:
        if n=='9' and '10' not in roles:continue
        wire(g,[tip(n,y,title),flag(g,right+110,y,270,True)])
    text(right+64,642,'屏蔽端子',14,teal,True)
    shell=[pins[chip+'.'+roles['S'+str(i)]]for i in range(1,5)]
    shared=len(set(shell))==1 and shell[0].startswith('$')
    if shared:
        n=shell[0]
        res,=[k for k in parts if k.startswith('R') and len(parts[k]['tips'])==2 and {pins[k+'.1'],pins[k+'.2']}=={n,g}]
        nodes=[(right+95,570-i*80)for i in range(4)]
        ang,a,b=two(res,'1' if pins[res+'.1']==n else '2',True)
        put(res,right+95,280,ang,right+110,290,right+110,272,11,2)
        wire(n,[*nodes,a],*[[tip('S'+str(i),pt[1],'S'+str(i)),pt]for i,pt in enumerate(nodes,1)])
        wire(g,[b,flag(g,right+95,230)])
    for i in range(0 if shared else 4):
        n='S'+str(i+1);y=570-i*80;end=tip(n,y,n);net=pins[end]
        if net.startswith('$'):
            matches=[k for k in parts if k.startswith('C')and net in (pins[k+'.1'],pins[k+'.2'])]
            require(len(matches)==1,'未识别的屏蔽支路 '+net)
            c,=matches
            ang,a,b=two(c,'1' if net==pins[c+'.1']else '2')
            put(c,right+130,y,ang,right+98,y+17,right+155,y+17)
            wire(net,[end,a]);wire(g,[b,flag(g,right+225,y,270,True)])
        else:wire(net,[end,flag(net,right+110,y,270,True)])
    text(48,213,'03    核对提示',15,teal,True)
    text(48,166,d['note'],13)
    text(48,125,d.get('mappingNote','原稿 S1–S4 对应 11–14，库脚 CLX 按原稿标为 CLK。原件 YL004-030-001，图示借用 TF-021。' if '10'in roles else '原稿 10–13 对应 G1–G4。原件 ST-TF-003J，图示借用 ST-TF-003A。'),12,warm)
    line(48,93,904,'#B5C9CF')
    text(48,55,'原图局部重排    /    只用于原理图审阅，未确认封装替换。',11,gray)
    require(set(parts)==set(layout) and set(loc)==set(roles.values()),'仍有未布置器件或引脚')
    require(all(x%5==0 and y%5==0 for x,y,_ in layout.values()),'器件未对齐五单位网格')
    if d.get('hosts'):
        text(right+246,765,'主控球位',13,teal,True)
        for i,r in enumerate(rows):
            text(right+246,716-28*i,r['role']+'    /    '+d['hosts'][r['port']],12)
    blocks[chip]=dict(box=box,loc=loc,legends=labels)
    return dict(box=box,loc=loc,blocks=blocks,layout=layout,attrs=attrs,flags=flags,wires=wires,polys=polys,texts=texts,tracks=tracks,mode=mode)
