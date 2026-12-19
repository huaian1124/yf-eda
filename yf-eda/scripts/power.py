"""单页稳压分配与模拟电源滤波。由端点与角色生成支路，不从器件位号推断连接关系。"""
from collections import Counter
from buslayout import require,natural

def branches(d):
    pins=d['pins'];parts=d['parts'];g=d['ground']
    used=set();balls=set();out=[]
    for b in d['branches']:
        net=b['net']
        bead,=[k for k in parts if k.startswith('FL') and pins[k+'.2']==net]
        caps=[k for k in parts if k.startswith('C') and pins[k+'.1']==net and pins[k+'.2']==g]
        require(1<=len(caps)<=5 and bead not in used,'分支重复或旁路数量超限 '+net)
        require(b['balls'] and not balls.intersection(b['balls']) and len(set(b['balls']))==len(b['balls']),'球位重复')
        balls.update(b['balls']);used.update([bead,*caps])
        out.append(dict(**b,bead=bead,source=pins[bead+'.1'],caps=caps))
    require(used==set(parts) and 1<=len(out)<=9,'滤波器件遗漏或分组过多')
    return out

def layout(d,mode):
    require(mode=='A','电源页仅验证 A 版')
    parts=d['parts'];pins=d['pins'];chip=d['chip'];g=d['ground']
    require(set(pins)=={k+'.'+t for k,p in parts.items()for t in p['tips']} and all(pins.values()),'库脚不匹配或有未定义端点')
    placed={};attrs={};flags=[];wires=[];tracks={};blocks={};texts=[];polys=[]
    ink='#15384D';teal='#006962';gray='#435F72';warm='#8B441D'
    def text(x,y,s,size=12,c=ink,bold=False):texts.append([x,y,s,size,c,0,bold,'Microsoft YaHei'])
    def rule(x,y,u,c='#BCD2D6',weight=1):polys.append([[x,y,u,y],c,weight,'none'])
    def place(k,x,y,angle,tx,ty,vx,vy,size=11,align=5):
        require(k in parts and k not in placed,k+' 重复布置或不存在')
        placed[k]=[x,y,angle]
        attrs[k]=[[tx,ty,size,ink,align,True],[vx,vy,size-1,gray,align,True]]
    def part(k,x,y,vertical=False):
        (a,b),(u,v)=[parts[k]['tips'][n]for n in ('1','2')]
        for angle in range(0,360,90):
            aligned=(a==u==0 and b>0>v) if vertical else (b==v==0 and a<0<u)
            if aligned:break
            a,b,u,v=-b,a,-v,u
        else:raise ValueError(k+' 非正交两端器件')
        if vertical:place(k,x,y,angle,x+14,y+8,x+14,y-9,11,2)
        else:place(k,x,y,angle,x-27,y+16,x+31,y+16)
    def flag(net,x,y,rot=0,di=None):
        f=dict(net=net,x=x,y=y,rotation=rot)
        if di:f.update(direction=di,side='RIGHT' if di=='Out' else 'LEFT')
        flags.append(f);return x,y
    def wire(n,*paths,label=None):
        wires.append(dict(net=n,points=paths,label=label))
    def bank(n,points,items,y,dy=70):
        require(items,'空旁路组')
        foot=[]
        for k,x in items:
            require(pins[k+'.1']==n and pins[k+'.2']==g,'旁路接错网络 '+k)
            part(k,x,y-dy//2,True);foot.append((x,y-dy))
            points.append([(x,y),k+'.1'])
        wire(g,[*foot,flag(g,foot[-1][0]+40,y-dy,270)],*[[k+'.2',z] for (k,_),z in zip(items,foot)])
    rule(45,1080,1605,teal,2)
    text(1450,1115,'yf-eda',17,ink,True)
    if d['topology']=='railbank':
        text(45,1115,'模拟电源    /    磁珠滤波与去耦',23,ink,True)
        text(1020,1115,'BeagleBone AI-64    ·    B1    /    14',14,teal,True)
        for x,s in [(45,'输入电源'),(270,'隔离磁珠'),(445,'旁路电容    /    灰色标为不装配'),(1110,'输出网络'),(1380,'U19T    /    球位')]:
            text(x,1045,s,14,teal,True)
        count=0
        for i,r in enumerate(branches(d)):
            y=990-i*90;n=r['net'];k=r['bead']
            part(k,305,y)
            for caption in attrs[k]:caption[1]=y-19
            wire(r['source'],[flag(r['source'],175,y,90),k+'.1'])
            items=[(cap,455+120*j)for j,cap in enumerate(r['caps'])]
            count+=len(items)
            lines=[[k+'.2',*[(x,y)for _,x in items],flag(n,1110,y,0,'Out')]]
            bank(n,lines,items,y,60)
            wire(n,*lines)
            tracks.setdefault(r['source'],[]).append(f'{k}.2 @{n}')
            text(1380,y,'   '.join(r['balls']),12,ink,True)
            if i in [1,3,5,7]:rule(45,y-77,1605)
        text(45,159,f'{len(d["branches"])} 条电源支路     /     {count} 只电容     /     U19T 作为页外负载',15,teal,True)
        text(45,116,'按原图将 USB 与未使用的 UFS 支路归入同一网络。C238 原位于 AB9 支路。',12)
        text(45,62,'BeagleBoard.org    /    CC BY 4.0    ·    原图局部重排，未展开 SoC 其余部分。',11,gray)
    else:
        supply(d,blocks,tracks,place,part,flag,wire,bank,text,rule)
    require(set(placed)==set(parts),'器件未全部放置')
    require(all(n%5==0 for t in placed.values()for n in t[:2]),'器件偏离网格')
    main=blocks.get(chip,{'box':{},'loc':{}})
    return dict(box=main['box'],loc=main['loc'],blocks=blocks,layout=placed,attrs=attrs,flags=flags,wires=wires,polys=polys,texts=texts,tracks=tracks,mode=mode)

def audit_roles(d,s,plan):
    byref={q['ref']:q for q in s['parts']}
    for k,block in plan['blocks'].items():
        names={q['number']:q['name'] for q in byref[k]['pins']}
        require(names==block['legends'],k+' 回读脚名变化')
    for k,p in d['parts'].items():
        require(byref[k]['mpn']==p['query'],k+' 原稿型号与原生库不一致')


def supply(d,blocks,tracks,place,part,flag,wire,bank,text,rule):
    p=d['pins'];parts=d['parts'];g=d['ground'];sw=d['chip'];first,second=d['ldos']
    teal='#006962';warm='#8B441D';gray='#435F72'
    def name(k,n):return k+'.'+str(n)
    def net(k,n):return p[name(k,n)]
    def pair(prefix,a,b):
        k,=[r for r in parts if r.startswith(prefix) and net(r,1)==a and net(r,2)==b]
        return k
    def body(k,y,pins,legends,hh):
        loc={str(n):[x,dy,rot]for n,x,dy,rot in pins}
        require(set(loc)==set(parts[k]['tips']),k+' 引脚集合有变')
        blocks[k]=dict(loc=loc,box=dict(x=805,y=y,hw=80,hh=hh,lead=25),legends={str(i+1):v for i,v in enumerate(legends.split())})
        place(k,805,y,0,725,y+hh+17,777,y+hh+17,13,2)
    def common(k,n,m,low):
        wire(g,[name(k,n),(790,low),(805,low),(820,low),name(k,m)],[(805,low),flag(g,805,low-10)])
    text(45,1115,'电源分配    /    负载开关与双路 LDO',23,'#15384D',True)
    text(1020,1115,'BeagleBone AI-64    ·    B1    /    32',14,teal,True)
    text(45,1032,'01    3.3 V    /    负载开关',16,teal,True)
    en=net(sw,3);vin=net(sw,1);vio=net(sw,7);ct=net(sw,6)
    text(1100,1032,'原稿同一导线另标 '+d['alias'][vio],12,gray)
    body(sw,915,[(1,-105,55,0),(2,-105,30,0),(4,-105,5,0),(3,-105,-55,0),
                 (7,105,55,180),(8,105,30,180),(6,105,-55,180),(5,-15,-110,90),(9,15,-110,90)],
                 'VIN1 VIN2 ON VBIAS GND CT OUT1 OUT2 EP',85)
    entries=d['bypass']
    def taps(key,xs):return list(zip(entries[key],xs,strict=True))
    lines=[[flag(vin,205,970,90),(340,970),(480,970),(625,970),name(sw,1)],
           [(625,970),(625,945),(625,920),name(sw,4)],[(625,945),name(sw,2)]]
    bank(vin,lines,taps(sw+'.1',[340,480]),970);wire(vin,*lines)
    lines=[[name(sw,7),(1000,970),(1180,970),(1320,970),flag(vio,1450,970,270)],
           [name(sw,8),(1000,945),(1000,970)]]
    bank(vio,lines,taps(sw+'.7',[1180,1320]),970);wire(vio,*lines)
    rp=pair('R',en,g);c=pair('C',ct,g)
    part(rp,450,825,True);part(c,1080,825,True)
    wire(en,[flag(en,205,860,0,'In'),(450,860),name(sw,3)],[(450,860),rp+'.1'])
    wire(g,[rp+'.2',flag(g,450,785)])
    wire(ct,[name(sw,6),(1080,860),c+'.1'],label=[950,862,0])
    wire(g,[c+'.2',flag(g,1080,785)])
    common(sw,5,9,785)
    tracks['开关使能']=[f'@{en} {sw}.3']
    sources=[k for k in parts if k.startswith('FL') and net(k,2)==net(second,1)]
    require(len(sources)==2 and sum(parts[k]['fit']for k in sources)==1,'备选输入只允许装一路磁珠')
    sources.sort(key=lambda k:not parts[k]['fit'])
    require({net(k,1)for k in sources}=={vin,net(first,9)},'备选电源不符')
    for j,k in enumerate([first,second]):
        y=[620,300][j];u=y+80;o=y+15
        vi,pg,bias,on,ss,fb,out=[net(k,n) for n in (1,3,4,5,7,8,9)]
        rule(45,y+138,500);rule(955,y+138,1605)
        text(45,y+111,['02    2.5 V    /    以太网','03    1.1 V    /    USB 集线器与以太网'][j],15,teal,True)
        body(k,y,[(1,-105,80,0),(2,-105,55,0),(4,-105,-10,0),(5,-105,-55,0),(7,-105,-95,0),
                  (3,105,80,180),(9,105,15,180),(10,105,-10,180),(8,105,-65,180),(6,-15,-135,90),(11,15,-135,90)],
                  'IN1 IN2 PG BIAS EN GND SS FB OUT1 OUT2 EP',110)
        if j:
            hi,lo=sources
            for c,h in [(hi,u),(lo,u-45)]:
                part(c,245,h)
                wire(net(c,1),[flag(net(c,1),155,h,90),c+'.1'])
            lines=[[hi+'.2',(350,u),(440,u),(555,u),(645,u),name(k,1)],
                   [lo+'.2',(350,u-45),(350,u)],[(645,u), (645,u-25),name(k,2)]]
            label=[360,u+2,0]
        else:
            lines=[[flag(vi,205,u,90),(440,u),(555,u),(645,u),name(k,1)],
                   [(645,u),(645,u-25),name(k,2)]]
            label=None
        bank(vi,lines,taps(k+'.1',[440,555]),u,60);wire(vi,*lines,label=label)
        lines=[[flag(bias,205,y-10,90),(315,y-10),name(k,4)]]
        bank(bias,lines,taps(k+'.4',[315]),y-10)
        wire(bias,*lines)
        re=pair('R',vio,on);part(re,555,y-55)
        wire(vio,[flag(vio,470,y-55,90),re+'.1'])
        wire(on,[re+'.2',name(k,5)],label=[600,y-53,0])
        c=pair('C',ss,g);part(c,560,y-130,True)
        wire(ss,[name(k,7),(560,y-95),c+'.1'],label=[607,y-93,0])
        wire(g,[c+'.2',flag(g,560,y-165)])
        common(k,6,11,y-150)
        r=pair('R',out,pg)
        place(r,1100,u,180,1073,u+16,1131,u+16)
        wire(pg,[name(k,3),r+'.2'],label=[961,u+2,0])
        wire(out,[r+'.1',flag(out,1210,u,270)])
        top=pair('R',out,fb);bot=pair('R',fb,g)
        part(top,1110,y-25,True);part(bot,1220,y-65)
        lines=[[name(k,9),(995,o),(1110,o),(1330,o),(1440,o),flag(out,1505,o,270)],
               [name(k,10),(995,y-10),(995,o)],[(1110,o),top+'.1']]
        bank(out,lines,taps(k+'.9',[1330,1440]),o)
        wire(out,*lines)
        wire(fb,[name(k,8),(1110,y-65),bot+'.1'],[(1110,y-65),top+'.2'],label=[965,y-63,0])
        wire(g,[bot+'.2',flag(g,1280,y-65,270)])
        text(963,y-89,'反馈分压    /    '+top+'  ·  '+bot,11,gray)
    text(45,113,'输入选择',15,teal,True)
    hi,lo=sources
    text(150,113,f'{hi} 已装，取自 {net(hi,1)}。{lo} 不装，保留 {net(lo,1)} 备选支路。',13,warm)
    text(45,58,'BeagleBoard.org    /    CC BY 4.0    ·    原图局部重排。灰色为不装件，未绘 DDR 降压支路。',11,gray)
