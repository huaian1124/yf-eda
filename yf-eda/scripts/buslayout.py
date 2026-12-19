"""面向总线和多芯片接口详图的正交布局器。输入只描述功能分组、电气关系和边界。"""
from collections import Counter
import math,re
from itertools import combinations

def require(ok,why):
    if not ok:raise ValueError(why)
def natural(s):
    return [int(x) if x.isdigit() else x for x in re.split('(\\d+)',s)]
def snap(v):return round(v/5)*5
def validate(d):
    chip=d['chip']
    require(chip in d['parts'] and d['groups'],'主器件或分组缺失')
    labels=set()
    allpins=set()
    for name,spec in d['parts'].items():
        require(spec['tips'] and re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*',name),'位号或库记录错误')
        allpins.update(name+'.'+k for k in spec['tips'])
    require(allpins==set(d['pins']),'输入球位与系统器件不符')
    for g in d['groups']:
        require(g['label'] not in labels and g['rows'],'分组重名或为空')
        labels.add(g['label'])
        require(g['role'] in ('supply','ground','clock','control','address','data','strobe','mask','local'),'未知分组')
        require(g['direction'] in ('','In','Out','BI'),'端口方向无效')
        for row in g['rows']:
            require(row['net'] and row['net']==d['pins'][chip+'.'+row['pin']],'主脚网络不符')
            require(not row.get('inputs') or len(row['inputs'])==3,'复位支路只支持三路')
            require(not row.get('sourceLoad') or row.get('series'),'外端下拉必须明确串件')
            require(not row.get('parallel') or row.get('load'),'缺并联主支路')
            require(not row.get('pull') or not row.get('load'),'同一端请先拆分双偏置')
            require(not row.get('series') or (row.get('source') and g['direction']),'串件两侧必须明确网络和方向')
            require(not row.get('inputs') or not row.get('series'),'分支类型不兼容')
    require(sum(len(g['rows']) for g in d['groups'] if g['role']=='data')<=20,'数据行过多，请按字节分区')

def compute(d,mode):
    if d.get('topology') in ('supply','railbank'):
        from power import layout
        return layout(d,mode)
    if d.get('topology')=='microsd':
        from microsd import layout
        return layout(d,mode)
    if d.get('topology')=='banks':
        from banks import layout
        return layout(d,mode)
    validate(d)
    chip=d['chip'];parts=d['parts'];ref=d['pins']
    # 各策略分别控制行距、功能组间隔、引出长度及最小端子节距。
    pitch,pad,reach,step={'A':(20,10,345,15),'B':(15,5,255,10),'C':(20,20,305,15)}[mode]
    has_buffer=any(q.get('buffer') for g in d['groups'] for q in g['rows'])
    if has_buffer:pitch=max(pitch,20)
    extra_blocks={}
    wires=[];flags=[];texts=[];polys=[];attrs={};layout={};pins={};tracks={};box={}
    ink='#142E44';teal='#006B6B';gray='#425C71';accent='#814124'
    def txt(x,y,value,size=11,col=ink,bold=False):
        texts.append([x,y,value,size,col,0,bold,'Microsoft YaHei'])
    def seg(x,y,X,Y,col='#B2CACD',wd=1):
        polys.append([[x,y,X,Y],col,wd,'none'])
    def cap(k,x,y,xx,yy,sz=10,a=5):
        attrs[k]=[[x,y,sz,ink,a,True],[xx,yy,sz-1,gray,a,True]]
    def flag(net,x,y,r=0,di=None):
        flags.append(dict(net=net,x=x,y=y,rotation=r,**({'ground':True} if net==ground and net!='GND' else {}),**({'direction':di,'side':'LEFT' if x<cx else 'RIGHT'}if di else {})))
        return x,y
    def w(n,*paths,label=None):
        wires.append(dict(net=n,points=paths,label=label))
    def add(k,x,y,rot=0):
        require(k not in layout,k+' 重复放置')
        layout[k]=[x,y,rot]
    def tip(no,x,y,rot):
        require(no not in pins,no+' 重复球号')
        pins[no]=[x-cx,y-cy,rot]
        return chip+'.'+no
    nc=sorted([k.split('.')[1] for k,v in ref.items() if not v and k.startswith(chip+'.')],key=natural)
    ground=d.get('ground','GND')
    # 少量空脚放在上下两边，不为它们单独占用右侧信号区。
    reserve_side=len(nc)*step>180
    if reserve_side:pad={'A':5,'B':0,'C':10}[mode]
    banks={'supply':[],'ground':[]};left=[];right=[]
    for group in d['groups']:
        r=group['role']
        if r in banks:banks[r].append(group);continue
        # 大量保留脚单独排到外缘。双总线按地址侧、数据侧分组。
        side=right if not reserve_side and r in ('data','strobe','mask','local') and not any(q.get('inputs') or q.get('pull') or q.get('series') for q in group['rows']) else left
        side.append(group)
    def gaps(row):
        if row.get('buffer'):return (85,65)
        if row.get('inputs'):return (42,32)
        if row.get('pull'):return (30,0) if row.get('series') else (27,0)
        if row.get('load') or row.get('sourceLoad'):return (0,58)
        if row.get('test'):return (8,8)
        return (0,0)
    def centers(groups):
        dist=0;prev=0;result=[]
        for g in groups:
            rows=[]
            if result:dist+=pad
            for q in g['rows']:
                before,after=gaps(q)
                dist+=max(pitch,prev+before+12)
                rows.append((q,dist));prev=after
            result.append((g,rows))
        return dist+prev,result
    L,R=centers(left),centers(right)
    # 保留脚在三条边之间分配，按实际数量反推器件尺寸。
    nr=math.ceil(len(nc)/3) if reserve_side else 0
    nt=(len(nc)-nr)//2
    ntop=nc[nr:nr+nt];nbot=nc[nr+nt:]
    def railwidth(groups,spares):
        return sum(max((len(g['rows'])-1)*step+24,100 if g['role']=='supply' else 46) for g in groups)+len(spares)*step
    width=max(420,railwidth(banks['supply'],ntop),railwidth(banks['ground'],nbot))+100
    hx=math.ceil(width/10)*5
    if nc and not reserve_side and right: hx=max(hx,300)
    content=max(L[0],R[0],(nr-1)*step)
    hy=math.ceil((content+66)/10)*5
    hy=max(170,hy)
    if hy>385 and pad>0:
        # 优先收紧组间空白，保持逐行节距。
        while pad>0 and hy>385:
            pad=max(0,pad-5)
            L,R=centers(left),centers(right)
            hy=math.ceil((max(L[0],R[0],(nr-1)*step)+66)/10)*5
    require(hy<=385 and hx<=500,f'容量 {hx} {hy} {content}')
    cx=830 if right else min(1130,1525-hx)
    if mode=='C' and has_buffer:cx=min(1545-hx,cx+20)
    # 电源名在母线之上，按实际字号给页眉留出空间。
    cy=min(625,1000-hy) if has_buffer else 625;lead=25
    add(chip,cx,cy)
    if cy+hy+65>=1080:cy-=5;layout[chip]=[cx,cy,0]
    box.update(x=cx,y=cy,hw=hx,hh=hy,lead=lead)
    cap(chip,50,1036,113,1036,16,2)
    for top,spares in [(True,ntop),(False,nbot)]:
        kind='supply' if top else 'ground';gs=banks[kind];s=1 if top else -1
        y=cy+s*(hy+lead);Y=y+s*10
        x=snap(cx-railwidth(gs,spares)/2)
        for g in gs:
            rows=g['rows'];n=rows[0]['net']
            require(all(t['net']==n for t in rows),'同一母线出现多个网名')
            span=max((len(rows)-1)*step+24,100 if top else 46)
            xx=[snap(x+(span-(len(rows)-1)*step)/2)+i*step for i in range(len(rows))]
            joints=[(X,Y)for X in xx]
            stems=[[tip(q['pin'],X,y,270 if top else 90),(X,Y)] for X,q in zip(xx,rows)]
            if len(joints)==1:
                w(n,[stems[0][0],flag(n,xx[0],Y+s*10)])
            else:
                w(n,joints,*stems,[joints[0],flag(n,xx[0],Y+s*10)])
            x+=span
        for no in spares:
            tip(no,snap(x+step//2),y,270 if top else 90);x+=step
    for i,no in enumerate(nc[:nr]):tip(no,cx+hx+lead,snap(cy+((nr-1)/2-i)*step),180)
    def sideplan(data,sign):
        height,groups=data
        end=cx+sign*(hx+lead)
        boundary=end+sign*min(reach,(end-190 if sign<0 else 1465-end))
        if any(q.get('pull') or q.get('series') or q.get('inputs') for g in groups for q,_ in g[1]):
            boundary=max(190,end-445)
        boundary=snap(boundary)
        for g,rows in groups:
            def yy(offset):return snap(cy+(height+pitch)/2)-snap(offset)
            ys=[yy(off) for _,off in rows]
            # 组名留在器件内部，不把说明文字放在引脚名和导线上。
            ix=cx+sign*(hx-135)
            txt(ix-24,round((ys[0]+ys[-1])/2),g['label'],11,teal,True)
            if len(ys)>1:
                seg(ix-sign*42,ys[-1]-4,ix-sign*42,ys[0]+4,'#83B5B4',1.5)
            for q,off in rows:
                y=yy(off);n=q['net'];ball=q['pin'];k=tip(ball,end,y,0 if sign<0 else 180)
                line=[k];a=q.get('pull');load=q.get('load');series=q.get('series')
                if q['host']:txt(end+sign*55-10,y+7,q['host'],9,gray)
                if a:
                    tx=end-(60 if q.get('inputs') else 80);ry=y+20;rx=tx-85
                    if q.get('buffer'):
                        tx=end-45
                        rx=tx-65
                    add(a,rx,ry)
                    if q.get('series'):
                        cap(a,rx-15,ry+11,rx+18,ry+11,10)
                    else:
                        cap(a,rx-28,ry+8,rx+26,ry+8,9,2)
                    w(q['rail'],[flag(q['rail'],rx-50,ry,90),a+'.1'])
                    line.append((tx,y))
                    tap=[(tx,y),(tx,ry),a+'.2']
                branches=[tap] if a else []
                if q.get('parallel'):
                    cap2=q['parallel'];tx=end-105
                    add(cap2,tx,y-30,270);cap(cap2,tx+13,y-24,tx+13,y-36,10,2)
                    line.append((tx,y));branches.append([(tx,y),cap2+'.1'])
                    w(ground,[cap2+'.2',flag(ground,tx,y-55)])
                if load:
                    tx=end+sign*(210 if load.startswith('C') else 130)
                    add(load,tx,y-30,270)
                    cap(load,tx+13,y-24,tx+13,y-36,10,2)
                    line.append((tx,y))
                    branches.append([(tx,y),load+'.1'])
                    if q.get('test'):w(ground,[load+'.2',(tx,y-55),flag(ground,tx+30,y-55,270)])
                    else:w(ground,[load+'.2',flag(ground,tx,y-55)])
                label=None
                if q.get('inputs'):
                    xs=end-320
                    # 多路二极管汇合，按引脚顺序分出两个相邻 T 点。
                    bus=xs+55
                    line.append((bus,y))
                    for j,r in enumerate(q['inputs']):
                        Y=y+30*(1-j)
                        add(r,xs,Y,0);cap(r,xs-49,Y+9,xs+24,Y+8,9,2);attrs[r][1][-1]=False
                        w(ref[r+'.1'],[flag(ref[r+'.1'],boundary,Y,0,'In'),r+'.1'])
                        if j==0:branches.append([(bus,y),(bus,Y),r+'.2'])
                        elif j==1:branches.append([(bus,y),(bus,y-15),(bus,y-30),q['inputs'][2]+'.2'])
                        else:branches.append([(bus,y-15),(bus-10,y-15),(bus-10,y),q['inputs'][1]+'.2'])
                elif q.get('test'):
                    tp=q['test'];x=end+sign*(195 if load else 215)
                    add(tp,x,y,180 if sign<0 else 0);cap(tp,x+16,y+6,x+16,y-8,10,2)
                    if sign<0:cap(tp,x-78,y+5,x-78,y-7,10,2)
                    line.append(tp+'.1')
                elif q.get('buffer'):
                    b=q['buffer']
                    require(series and sign==-1 and not load and end-boundary>=400,'缓冲通道需要左侧走线空间和串阻')
                    u=b['ref']; r=b['series']; c=b['cap']
                    xx=snap((end+boundary)/2)-70
                    endpoint_power=u+'.'+b['power'];power=ref[endpoint_power]
                    add(u,xx,y)
                    cap(u,xx-64,y+25,xx-64,y-28,10,8)
                    loc2={b['input']:[-55,0,0],b['output']:[55,0,180],b['power']:[0,45,270],b['ground']:[10,-45,90]}
                    for j,t in enumerate(b['unused']):loc2[t]=[-15-j*15,-45,90]
                    require(set(loc2)==set(parts[u]['tips']),'缓冲器球号不完整')
                    extra_blocks[u]=dict(box=dict(x=xx,y=y,hw=40,hh=30,lead=15),loc=loc2)
                    add(c,xx+70,y+50)
                    cap(c,xx+70,y+64,xx+70,y+35,10)
                    w(power,[endpoint_power,(xx,y+50),flag(power,xx,y+60)],[(xx,y+50),c+'.1'])
                    w(ground,[c+'.2',flag(ground,xx+95,y+50,270)])
                    w(ground,[u+'.'+b['ground'],(xx+10,y-50),flag(ground,xx+30,y-50,270)])
                    rx0=snap((boundary+xx-55)/2); rx1=end-150
                    add(r,rx0,y);cap(r,rx0-22,y+10,rx0+11,y+10,9)
                    add(series,rx1,y);cap(series,rx1-20,y-11,rx1+13,y-11,10)
                    inp=u+'.'+b['input'];outp=u+'.'+b['output']
                    w(q['source'],[flag(q['source'],boundary,y,0,g['direction']),r+'.1'])
                    w(ref[inp],[r+'.2',inp]);w(ref[outp],[outp,series+'.1'])
                    line.append(series+'.2');label=[rx1+23,y+2,0]
                    tracks.setdefault(g['label'],[]).append(f"@{q['source']} {r}.1 {r}.2 {inp} {outp} {series}.1 {series}.2 {k}")
                elif series:
                    sx=end-(320 if a else 245)
                    add(series,sx,y)
                    if a:
                        cap(series,sx-21,y+10,sx+9,y+10,10)
                    else:
                        cap(series,sx-52,y+10,sx+25,y+10,10,2)
                    src=flag(q['source'],boundary,y,0,g['direction'])
                    if q.get('sourceLoad'):
                        z=q['sourceLoad'];xx=sx-85
                        add(z,xx,y-30,270);cap(z,xx+13,y-24,xx+13,y-36,10,2)
                        w(q['source'],[src,(xx,y),series+'.1'],[(xx,y),z+'.1'])
                        w(ground,[z+'.2',flag(ground,xx,y-55)])
                    else:w(q['source'],[src,series+'.1'])
                    tracks.setdefault(g['label'],[]).append(f"@{q['source']} {series}.1 {series}.2 {k}")
                    line.append(series+'.2');label=[sx+50,y+1,0] if not a else [end-170,y+1,0]
                elif g['direction']:
                    line.append(flag(n,boundary,y,0,g['direction']))
                    tracks.setdefault(g['label'],[]).append(f'@{n} {k}' if sign<0 else f'{k} @{n}')
                if not g['direction'] and not n.startswith('$'):
                    label=[end-93 if sign<0 else end+10,y+2,0]
                w(n,line,*branches,label=label)
    sideplan(L,-1);sideplan(R,1)
    # 中心保留球号核对区，按总线行自动生成，不改变电气映射。
    rows=[q for g in d['groups'] if g['role']=='data' for q in g['rows']]
    mid=cx+(65 if reserve_side else 0)
    if rows and hx>=265 and hy>230:
        txt(mid-68,cy+180,'控制器与器件球号',14,ink,True)
        txt(mid-68,cy+152,'网络',11,teal,True)
        txt(mid+3,cy+152,d['host'],11,teal,True)
        txt(mid+55,cy+152,chip,11,teal,True)
        seg(mid-69,cy+140,mid+76,cy+140)
        for i,q in enumerate(rows):
            y=cy+125-16*i
            txt(mid-68,y,q['net'],10,ink)
            txt(mid+3,y,q['host'] or q.get('source','').split('_')[-1],10,accent,True);txt(mid+55,y,q['pin'],10,ink,True)
        if nc and len(rows)<=9:
            txt(mid-68,cy-45,'保留与未接球位    '+str(len(nc)),12,gray)
            txt(mid-68,cy-72,'按封装脚号编排，叉号为未连接。',11,gray)
    require(set(parts)==set(layout),'器件放置不全')
    require({chip+'.'+n for n in pins}=={n for n in ref if n.startswith(chip+'.')},'主器件脚号不全')
    txt(52,1119,d['title'],22,ink,True)
    txt(995,1116,d['source'],14,teal,True);txt(1460,1116,'yf-eda',16,ink,True)
    seg(50,1080,1600,1080,teal,2)
    txt(50,162,'边界说明',13,teal,True);txt(170,162,d['note'],12,ink)
    txt(50,127,'读图索引',13,teal,True);txt(170,127,d.get('guide',d['host']+' 球号标在线旁，芯片脚号标在符号边缘。端口表示裁切边界，非原板新增元件。'),11,gray)
    txt(50,92,'图纸范围',13,teal,True);txt(170,92,'存储器侧接口详图。省略主控、板外分区和外部电源去耦阵列。测试点与电阻按本页所绘部分统计。',11,gray)
    seg(48,74,900,74)
    txt(50,46,d.get('credit','yf-eda')+'    /    '+mode+'     ·     仅作原理图训练',11,gray)
    result=dict(box=box,layout=layout,attrs=attrs,loc=pins,wires=wires,flags=flags,texts=texts,polys=polys,tracks=tracks,mode=mode)
    if extra_blocks:
        result['blocks']={chip:dict(box=box,loc=pins),**extra_blocks}
    return result

def compile_geometry(d,plan,actual=None):
    """将相对引脚与回读坐标对齐，逐段检查干线、分支、端点与连通集合。"""
    loc=plan['loc'];layout=plan['layout'];chip=d['chip']
    contacts={}
    for k,(x,y,angle) in layout.items():
        for no,pt in d['parts'][k]['tips'].items():
            u,v=pt
            for _ in range(angle//90):u,v=-v,u
            if 'blocks' in plan and k in plan['blocks']:u,v=plan['blocks'][k]['loc'][no][:2]
            elif k==chip and 'blocks' not in plan:u,v=loc[no][:2]
            contacts[k+'.'+no]=(x+u,y+v)
    if actual is not None:require(contacts==actual,'实测脚位偏离方案')
    names={v:k for k,v in contacts.items()}
    require(len(names)==len(contacts),'端子重合')
    segments=[];assigned={};length=0;turns=0;paths=[]
    for j,wire in enumerate(plan['wires']):
        arr=[];net=wire['net'];degrees=Counter()
        for path in wire['points']:
            pts=[contacts[v] if isinstance(v,str) else tuple(v) for v in path]
            for a,b in zip(pts,pts[1:]):
                require((a[0]==b[0])!=(a[1]==b[1]),f'{net} 非正交线 {a} {b}')
                length+=abs(a[0]-b[0])+abs(a[1]-b[1])
                segments.append((j,*sorted((a,b))));degrees.update([a,b])
            for a,b,c in zip(pts,pts[1:],pts[2:]):turns+=(a[0]==b[0])!=(b[0]==c[0])
            arr.append([n for t in pts for n in t])
        for pt,degree in degrees.items():
            require(degree<=3,f'四向结点 {pt}')
            if pt in names:
                key=names[pt];require(key not in assigned and degree==1,f'意外端点 {key}')
                assigned[key]=net
        paths.append(dict(paths=arr,label=wire['label'],net='' if net.startswith('$') else net))
    require(assigned=={k:v for k,v in d['pins'].items() if v},'端点差异 '+str([(k,assigned.get(k)) for k,v in d['pins'].items() if v and assigned.get(k)!=v][:5]))
    seen=set()
    marks={ (f['x'],f['y']):f['net'] for f in plan['flags'] }
    require(len(marks)==len(plan['flags']) and not set(marks)&set(names),'端口位置冲突')
    for j,a,b in segments:
        for z in [a,b]:
            if z in marks:
                require(plan['wires'][j]['net']==marks[z],'端口与主干网名不符')
                seen.add(z)
        for x,y in set(names)|set(marks):
            require(not (a[0]==x==b[0] and a[1]<y<b[1] or a[1]==y==b[1] and a[0]<x<b[0]),'线段穿过其他端点')
    require(seen==set(marks),'存在未接入的标记')
    crosses=[]
    for (i,a,b),(j,c,e) in combinations(segments,2):
        if max(a[0],c[0])>min(b[0],e[0]) or max(a[1],c[1])>min(b[1],e[1]):continue
        if i==j and set((a,b))&set((c,e)):continue
        p=(max(a[0],c[0]),max(a[1],c[1]))
        require(p not in (a,b,c,e),f'误接 {i} {j} {p}')
        crosses.append(p)
    require(sorted(crosses)==sorted(tuple(pt) for pt in plan.get('crossings',[])),'非预期交叉 '+str(crosses))
    gaps=[]
    for group in plan['tracks'].values():
        pts=[contacts[next(q for q in r.split() if not q.startswith('@'))] for r in group]
        gaps.extend(abs(a[1]-b[1])for a,b in zip(pts,pts[1:]))
    return paths,dict(length=length,bends=turns,crossings=len(crosses),gap=min(gaps) if gaps else None,
                      body=sum(4*q['box']['hw']*q['box']['hh'] for q in plan.get('blocks',{chip:plan}).values()),pins=len(names))
