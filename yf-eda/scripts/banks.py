"""A3 中心插座与并行电平转换器布局，按拓扑寻找对应端子。"""
from collections import defaultdict
from buslayout import require,snap,natural

def layout(d,mode):
    pins=d['pins'];parts=d['parts'];hub=d['chip']
    G,V,A=d['ground'],d['supply'],d['low']
    require(len({G,V,A})==3,'三个电源域不可合并')
    peers=defaultdict(list)
    for pt,net in pins.items():
        if net:peers[net].append(pt)
    # 先建立连接矩阵。按主干数量排序，组内顺序只取自输入对照表。
    def endpoint(k,n):return f'{k}.{n}'
    def h(n):return endpoint(hub,n)
    def peer(net,ref):
        linked=[k for k in peers[net] if k.rsplit('.',1)[0]==ref]
        require(len(linked)==1,f'{net} 在 {ref} 侧不能唯一定位')
        return linked[0]
    def resistor(net,other):
        hits=[pt for pt in peers[net] if pt.startswith('R') and pt.split('.')[0]+'.1' in peers[other]]
        require(len(hits)==1,f'无法唯一确定 {net} 的偏置电阻')
        return hits[0].split('.')[0]
    banks=sorted(d['banks'],key=lambda v:-len(v['pairs']))
    require(len(banks)==2 and len(banks[0]['pairs'])<=8 and len(banks[1]['pairs'])<=4,'双组模板容量为 8+4')
    count=len(banks[0]['pairs'])+len(banks[1]['pairs'])
    require(count>1,'转换通道不足')
    dx,pitch,space,branch,gap={'A':(0,20,10,40,20),'B':(-25,15,5,35,15),'C':(15,20,20,40,20)}[mode]
    cx=790+dx;L=cx-160;R=cx+160
    blocks={};placed={};attrs={};flags=[];nets=[];texts=[];polys=[];tracks={};crossings=[]
    ink='#15384D';teal='#006962';gray='#456071';rule='#ACC7CA'
    def txt(x,y,value,size=11,col=ink,bold=False):
        texts.append([x,y,value,size,col,0,bold,'Microsoft YaHei'])
    def bar(x,y,x2,y2,col=rule,width=1):
        polys.append([[x,y,x2,y2],col,width,'none'])
    def pair(k,x,y,xx=None,yy=None,sz=10,a=2):
        attrs[k]=[[x,y,sz,ink,a,True],[xx if xx!=None else x,yy if yy!=None else y-13,sz-1,gray,a,True]]
    def put(k,x,y,angle=0):
        require(k in parts and k not in placed,'重复或未知器件 '+k)
        placed[k]=[x,y,angle]
    def block(k,x,y,w,height):
        put(k,x,y)
        blocks[k]=dict(box=dict(x=x,y=y,hw=w,hh=height,lead=25),loc={})
    def edge(pt,y,right=False):
        ref,n=pt.rsplit('.',1);q=blocks[ref];b=q['box']
        require(n not in q['loc'] and abs(y-b['y'])<=b['hh']-8,pt+' 引脚冲突或超出图框')
        q['loc'][n]=[(1 if right else -1)*(b['hw']+25),y-b['y'],180 if right else 0]
        return pt
    def down(pt,x):
        ref,n=pt.rsplit('.',1);b=blocks[ref]['box']
        require(n not in blocks[ref]['loc'] and abs(x-b['x'])<=b['hw']-5,'底边空间不足 '+pt)
        blocks[ref]['loc'][n]=[x-b['x'],-b['hh']-25,90]
        return pt
    def wire(n,*paths,label=None):
        nets.append(dict(net=n,points=paths,label=label))
    def flag(n,x,y,r=0):
        flags.append(dict(net=n,x=x,y=y,rotation=r));return (x,y)
    def port(n,x,y,right=False):
        flags.append(dict(net=n,x=x,y=y,side='RIGHT' if right else 'LEFT',direction=d['directions'][n]))
        return (x,y)
    def direct(pt,y,x,right=False):
        n=pins[pt];anchor=port(n,x,y,right)
        wire(n,[edge(pt,y,right),anchor])
        return f'{pt} @{n}' if right else f'@{n} {pt}'
    def vres(k,x,y,rot=270):
        put(k,x,y,rot);pair(k,x+12,y+6,sz=9)
    def ground(pt,x,y,rot=0):
        wire(G,[pt,flag(G,x,y,rot)])
    def tap(main,k,x,y,u):
        # 每个上拉在所属行内就近结束，保留原网名，避免跨过整组数据线。
        put(k,x,y+20)
        pair(k,x-27,y+30,x+10,y+30,9)
        wire(A,[flag(A,x-50,y+20,90),k+'.1'])
        return [(u,y),(u,y+20),k+'.2']
    block(hub,cx,630,135,410)
    blocks[hub]['legends']=d['legends']
    pair(hub,cx-135,1059,cx-92,1059,13)
    txt(45,1117,d['title'],23,ink,True)
    txt(1030,1115,d['source'],14,teal,True)
    txt(1460,1115,'yf-eda',17,ink,True)
    bar(45,1080,1600,1080,teal,2)

    # 左侧外围按功能排布。滤波器以实测端点为准。
    u=d['usb'];f=u['filter'];tv=u['esd']
    put(f,300,980);pair(f,300,1022,300,930,11,5)
    put(tv,465,920,90);pair(tv,522,926)
    txt(46,1042,'01    USB 2.0',15,teal,True)
    for ip,op,tp in u['pairs']:
        si,so=endpoint(f,ip),endpoint(f,op);di=endpoint(tv,tp)
        ix,iy=parts[f]['tips'][str(ip)]
        y=980+iy;x=465-parts[tv]['tips'][str(tp)][1]
        n=pins[so];end=peer(n,hub)
        wire(pins[si],[port(pins[si],185,y),si])
        wire(n,[so,(x,y),edge(end,y)],[(x,y),di],label=[L-104,y+2,0])
        tracks.setdefault('USB',[]).append(f'@{pins[si]} {si} {so} {end}')
    ground(peer(G,tv),465,880)
    crossings.append((465-parts[tv]['tips'][str(u['pairs'][0][2])][1],980+parts[f]['tips'][str(u['pairs'][1][0])][1]))
    txt(46,879,'02    SDIO    /    1.8 V',15,teal,True)
    bar(243,879,389,879)
    sd=d['sdio'];y0=830
    for index,i in enumerate(sd):
        pt=h(i);y=y0-index*branch;net=pins[pt]
        r=resistor(net,A);xx=min(L-205,425);node=L-110
        tool=next((v for v in peers[net] if v.startswith(d['clock']+'.')),None)
        if tool:
            k=d['clock'];put(k,220,y);pair(k,220,y+14,220,y-13,10,5)
            src=pins[k+'.1'];wire(src,[port(src,160,y),k+'.1'])
            start=k+'.2';path=f'@{src} {k}.1 {k}.2 {pt}'
        else:
            start=port(net,160,y);path=f'@{net} {pt}'
        wire(net,[start,(node,y),edge(pt,y)],tap(net,r,xx,y,node),label=[node+12,y+2,0] if tool else None)
        tracks.setdefault('SDIO',[]).append(path)
    q=d['reset'];net=pins[q+'.3'];k=resistor(net,A);rst=peer(net,hub)
    y=y0-len(sd)*branch-5
    put(q,300,y-35);pair(q,325,y-27)
    wire(net,[q+'.3',(300,y),(L-110,y),edge(rst,y)],tap(net,k,min(L-205,425),y,L-110),label=[314,y+2,0])
    gate=pins[q+'.1'];wire(gate,[port(gate,205,y-35),q+'.1'])
    wire(G,[q+'.2',(300,y-65),flag(G,335,y-65,270)])
    for i,n in enumerate(d['sideband']):direct(h(n),545-20*i,L-80)
    txt(46,518,'03    PCIe',15,teal,True)
    ys=[500,500-gap-25,410,325,325-gap-25]
    for i,(pos,neg) in enumerate(d['pcie']):
        term=d['bias'];clock=pins[h(pos)]==pins[term+'.1']
        dy=60 if clock else gap
        name='REFCLK' if clock else ('TX' if i in [0,3] else 'RX')+str(i//3)
        txt(56,ys[i]-dy//2,name,11,teal,True)
        if clock:vres(term,400,ys[i]-30)
        for j,n in enumerate([pos,neg]):
            y=ys[i]-dy*j;sig=pins[h(n)]
            if clock:wire(sig,[port(sig,245,y),(400,y),edge(h(n),y)],[(400,y),endpoint(term,j+1)])
            else:direct(h(n),y,245)
            tracks.setdefault(name,[]).append(f'@{sig} {h(n)}')
    # 从连接关系反求每组中心器件脚位。芯片两侧与端口保持共用行。
    for i,bank in enumerate(banks):
        ref=bank['ref'];st=bank['label'];lanes=[]
        for a,b in bank['pairs']:
            na,nb=endpoint(ref,a),endpoint(ref,b)
            mate=peer(pins[na],hub)
            require(pins[nb] in d['directions'],nb+' 缺端口')
            pull=[p.split('.')[0] for p in peers[pins[na]] if p.startswith('R') and p.endswith('.2')]
            require(len(pull)<=1,'不支持多重偏置')
            y=[880,510][i] if not lanes else lanes[-1][-1]-(max(pitch,40) if pull else pitch)-(space if len(lanes) in bank['split'] else 0)
            lanes.append((na,nb,mate,pull,y))
        xc=1265+dx
        ytop=lanes[0][-1]+45
        lo=lanes[-1][-1];oe=endpoint(ref,bank['oe'])
        extras=[pt for pt,n in pins.items() if pt.startswith(ref+'.') and not n]
        bottom=lo-35-len(extras)*15
        top=ytop+20
        ymid=snap((top+bottom)/2)
        block(ref,xc,ymid,50,top-ymid)
        pair(ref,xc-50,top+19,xc-11,top+19,12)
        txt(1480,top+5,st,12,teal,True)
        for inner,outer,mate,pull,y in lanes:
            branches=[]
            nodes=[edge(mate,y,True)]
            if pull:
                rr=pull[0];x=xc-120
                branches.append(tap(pins[inner],rr,xc-170,y,x))
                nodes.append((x,y))
            nodes.append(edge(inner,y))
            wire(pins[inner],nodes,*branches,label=[R+24,y+2,0])
            path=direct(outer,y,1435,True)
            tracks.setdefault(st,[]).append(f'{mate} {inner} {path}')
        for side,(n,cap,power) in enumerate(zip(bank['power'],bank['caps'],[A,V],strict=True)):
            tx=xc+(145 if side else -115)
            put(cap,tx,ytop,270 if side else 90)
            pair(cap,tx,ytop+14,tx,ytop-14,9,5)
            mid=xc+(95 if side else -85)
            wire(power,[edge(endpoint(ref,n),ytop,bool(side)),(mid,ytop),cap+'.1'],[(mid,ytop),flag(power,mid,ytop+20)])
            ground(cap+'.2',tx+(35 if side else -30),ytop,270 if side else 90)
        yoe=lo-25
        r,=[v.split('.')[0] for v in peers[pins[oe]] if v.startswith('R')]
        xo=xc+(-165 if not i else 165)
        put(r,xo,yoe);pair(r,xo,yoe+12,xo,yoe-12,9,5)
        wire(pins[oe],[edge(oe,yoe,bool(i)),endpoint(r,1 if i else 2)])
        wire(A,[endpoint(r,2 if i else 1),flag(A,xo+(65 if i else -65),yoe,270 if i else 90)])
        for b,pt in enumerate(extras):edge(pt,yoe-15-15*b,True)
        grounds=[pt for pt in peers[G] if pt.startswith(ref+'.')]
        require(len(grounds)==2,ref+' 需接地脚及散热焊盘')
        low=ymid-blocks[ref]['box']['hh']-40
        wire(G,[down(grounds[0],xc-15),(xc-15,low),(xc,low),(xc+15,low),down(grounds[1],xc+15)],[(xc,low),flag(G,xc,low-10)])
    for i,rail in enumerate(d['feeds']):
        y=1020 if i==0 else 295
        ca,cb=rail['caps'];a,b=rail['pins']
        x1=R+60;x2=R+140
        put(ca,x1,y-40,270);put(cb,x2,y-40,180)
        pair(ca,x1+13,y-34,sz=9);pair(cb,x2+13,y-34,sz=9)
        extra=[flag(V,x2,y+15)] if not i else [flag(V,x2+65,y,270)]
        wire(V,[edge(h(a),y,True),(R+25,y),(x1,y),(x2,y),*extra],
               [edge(h(b),y-20,True),(R+25,y-20),(R+25,y)],[(x1,y),ca+'.1'],[(x2,y),cb+'.1'])
        gy=y-75
        wire(G,[ca+'.2',(x1,gy),(x2,gy),cb+'.2'],[(x2,gy),flag(G,x2+20 if not i else x2+45,gy,270)])
    for i,n in enumerate(d['leads']):
        y=665-25*i
        tp,=[v.split('.')[0]for v in peers[pins[h(n)]] if v.startswith('TP')]
        put(tp,R+155,y);pair(tp,R+172,y,R+210,y,9)
        wire(pins[h(n)],[edge(h(n),y,True),tp+'.1'],label=[R+30,y+2,0])
    uart,clk,reset,disable2,disable1=d['controls']
    n=pins[h(uart)];r=resistor(n,V)
    vres(r,1380,650)
    wire(n,[edge(h(uart),605,True),(1380,605),port(n,1435,605,True)],[(1380,605),r+'.2'])
    wire(V,[r+'.1',flag(V,1380,685)])
    for i,n in enumerate([clk,reset,disable2,disable1]):direct(h(n),375-i*20,R+40,True)
    n=pins[h(reset)]
    r=resistor(n,V)
    r2,=[pt.split('.')[0]for pt in peers[n] if pt.startswith('R') and pt.endswith('.1')]
    put(r,165,135);pair(r,165,151,165,120,10,5)
    put(r2,340,135);pair(r2,340,151,340,120,10,5)
    wire(V,[r+'.1',(95,135),flag(V,95,160)])
    wire(n,[r+'.2',r2+'.1'],label=[205,137,0])
    ground(r2+'.2',380,135,270)
    for n,x in [(disable1,505),(disable2,635)]:
        x+=min(0,dx)  # 跟随向左压缩的插座，保留底边接地支路净空。
        name=pins[h(n)];k=resistor(name,V)
        vres(k,x,135);wire(V,[k+'.1',flag(V,x,170)])
        wire(name,[k+'.2',(x,95),(x-120,95)],label=[x-118,97,0])
    gnd=sorted([q for q in peers[G] if q.startswith(hub+'.')],key=natural)
    unused=sorted([q for q,n in pins.items() if not n and q.startswith(hub+'.')],key=natural)
    x0=cx-110
    bus=[(x0+10*i,180) for i in range(len(gnd))]
    wire(G,bus+[(bus[-1][0]+15,180),flag(G,bus[-1][0]+15,160)],
         *[[down(pt,x), (x,y)] for (x,y),pt in zip(bus,gnd)])
    unused.sort(key=lambda p:-len(d['legends'][p.split('.')[1]]))
    for i,pt in enumerate(unused):down(pt,bus[-1][0]+10+i*10)
    txt(48,208,'04    复位与禁用信号',14,teal,True)
    bar(245,208,570,208)
    txt(1180,1039,'05    1.8 V    /    3.3 V   电平转换',16,teal,True)
    txt(1320,275,'通道核对',13,teal,True)
    txt(1320,249,'   ·   '.join(b['ref']+'   '+str(len(b['pairs']))+' 路' for b in banks),11,ink)
    txt(1320,225,'灰色元件不装配，叉号为无连接脚。',11,gray)
    bar(45,74,900,74)
    txt(45,46,'BeagleBoard.org    /    CC BY 4.0       ·       电气部分重排，未绘安装孔及螺钉。',11,gray)
    require(set(placed)==set(parts)==set(attrs),'外围未全部放置 '+str(set(parts)-set(placed)))
    for k,b in blocks.items():
        require(set(b['loc'])==set(parts[k]['tips']),'芯片脚位未覆盖 '+k+' '+str(set(parts[k]['tips'])-set(b['loc'])))
    return dict(box=blocks[hub]['box'],loc=blocks[hub]['loc'],layout=placed,attrs=attrs,polys=polys,texts=texts,
                wires=nets,flags=flags,blocks=blocks,tracks=tracks,crossings=crossings,mode=mode)
