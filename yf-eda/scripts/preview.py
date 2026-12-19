"""按冻结清单只读预演。只输出 JSON，不导入编辑器接口，也不接受写入命令。"""
from collections import defaultdict
from copy import deepcopy
from pathlib import Path
import argparse,hashlib,json
from check import load,unique,inspect
from pinbook import require,build,read_bom,wire_map,natural

FIELDS=['Designator','Name','Temperature Coefficient','Voltage Rating','Tolerance','Supplier Footprint','Manufacturer Part']
LIB='0819f05c4eef4c71ace90d822a990e87'

def snap(n):
    # 仅去除整数坐标的浮点尾差。不可将真实断点吸附到绘图网格。
    return round(n) if abs(n-round(n))<1e-7 else n

def shapes(scene,lib,cfg):
    state=scene['state']
    require(state['page']==cfg['page'] and not scene['embedded'],'页号或对象类型不符')
    parts=unique((p['ref'],p) for p in state['parts'])
    for ref,p in parts.items():
        code=p['supplier'];require(code in lib,'缺库 '+code);q=lib[code]
        require(not p['mirror'] and p['rotation'] in (0,90,180,270),'不支持的朝向 '+ref)
        require(all(p[k]['libraryUuid']==LIB for k in ['device','footprint','symbol']),'库来源不符 '+ref)
        require(p['mpn']==q['mpn'] and p['device']['name']==q['device'] and p['symbol']['name']==q['symbol']
                and q['symbol'] in (q['mpn'],q['mpn']+'_'+code) and (q['sub']==[q['symbol']+'.1'] and p.get('sub',q['sub'][0])==q['sub'][0]
                     or q['sub']==[''] and q['symbol']==p['mpn'] and p.get('sub')==cfg.get('unverified',{}).get(ref) and ref in cfg.get('unverified',{})),'库件身份不符 '+ref)
        shape=cfg.get('blocks',{}).get(ref)
        tips=shape['loc'] if shape else q['tips']
        require(set(tips)==set(q['tips']) and sorted(tips)==sorted(q['pads'])==sorted(t['number'] for t in p['pins']),'端子与焊盘不符 '+ref)
        for pin in p['pins']:
            n=pin['number'];x,y,*extra=tips[n]
            for _ in range(p['rotation']//90):x,y=-y,x
            require((snap(pin['x']),snap(pin['y']))==(snap(p['x']+x),snap(p['y']+y)),'端点偏移 '+ref+'.'+n)
            if shape:
                require(pin['name']==shape['legends'][n] and pin['rotation']==(extra[0]+180)%360,'项目符号不符 '+ref)
            elif extra:
                require(pin['name']==extra[1] and pin['rotation']==(extra[0]+p['rotation'])%360,'脚名或朝向不符 '+ref)
    return parts

def rectangles(s):
    for v in s['dividers']:
        a=v['line']
        if len(a)!=10 or a[:2]!=a[-2:]:continue
        xs,ys=set(a[::2]),set(a[1::2])
        if len(xs)==len(ys)==2 and len(set(zip(a[::2],a[1::2])))==4 and all((a[i]==a[i+2])!=(a[i+1]==a[i+3]) for i in range(0,8,2)):
            yield min(xs),min(ys),max(xs),max(ys)

def region(s,parts):
    boxes=[(l,b,r,t)for l,b,r,t in rectangles(s) if all(l<p['x']<r and b<p['y']<t for p in parts)]
    require(boxes,'缺少公共分区')
    boxes.sort(key=lambda a:(a[2]-a[0])*(a[3]-a[1]))
    l,b,r,t=boxes[0]
    require(all(x<=l and y<=b and z>=r and w>=t for x,y,z,w in boxes),'分区归属冲突')
    return boxes[0]

def read_case(folder,tag,cfg):
    scene=load(folder/(tag+'.json'))
    parts=shapes(scene,load(folder/'库件.json'),cfg)
    s=scene['state']
    for w in s['wires']:w['line']=list(map(snap,w['line']))
    for v in s['flags']:v.update(x=snap(v['x']),y=snap(v['y']))
    if 'rails' in cfg:
        # 仅有截图回读与登记清单的样本不能声称核过 ENET。
        refs=unique((k,(r['net'],code))for r in cfg['rails'] for k,code in r['parts'].items())
        require(set(parts)==set(refs),'登记范围改变')
        idx={}
        for k,p in parts.items():
            rail,code=refs[k]
            require(p['supplier']==code and len(p['pins'])==2,'登记库件不同 '+k)
            for t in p['pins']:
                idx[k+'.'+t['number']]=dict(x=t['x'],y=t['y'],ref=k,name=t['name'],net=rail if t['number']=='1' else 'GND')
        evidence='登记支路，仅图面'
    else:
        enet=load(folder/(tag+'.enet'));bom=read_bom(folder/(tag+'.tsv'))
        table=unique((c['props']['Designator']+'.'+n,v['net'])for c in enet['components'].values()for n,v in c['pinInfoMap'].items())
        for c in enet['components'].values():
            p=c['props'];k=p['Designator']
            if k in bom and p['Name'] in ('={Value}','={Manufacturer Part}'):
                require(bom[k]['Comment']==p[p['Name'][2:-1]],'BOM 公式结果不一致 '+k)
                bom[k]=dict(bom[k],Comment=p['Name'])
        evidence='存档 ENET 与 BOM'
        if 'pins.json' in cfg['fingerprints']:
            table=load(folder/'pins.json');evidence='独立端点表、ENET 与 BOM'
        idx=build(table,enet,bom,scene)
    for t in idx.values():t.update(x=snap(t['x']),y=snap(t['y']))
    return scene,idx,evidence

def preview_labels(scene,parts,refs):
    # 固定的七项标注只在证据齐全的局部副本内演算。
    test=deepcopy(scene);s=test['state'];changes=[]
    l,b,r,t=region(s,[parts[k] for k in refs])
    for ref in refs[1:]:
        p=parts[ref]
        attrs=unique((a['key'],a) for a in s['attrs'] if a['parent']==p['id'] and a['shown'])
        require(set(attrs)==set(FIELDS),'七项属性不齐 '+ref)
        for j,key in enumerate(FIELDS):
            a=attrs[key];rect=test['boxes'][a['id']]
            x=p['x']+([25,61][j%2] if j<6 else 43);y=p['y']+5-11*(j//2)
            if (x,y)==(a['x'],a['y']):continue
            changes.append(dict(id=a['id'],ref=ref,key=key,old=[a['x'],a['y']],new=[x,y]))
            for edge in ('min','max'):
                rect[edge+'X']+=x-a['x'];rect[edge+'Y']+=y-a['y']
            a.update(x=x,y=y)
            require(l<rect['minX']<rect['maxX']<r and b<rect['minY']<rect['maxY']<t,'标注越界')
    require(not inspect(test),'预演存在几何冲突')
    return changes

def analyze(scene,idx,lib,cfg,locks=()):
    s=scene['state'];parts={p['ref']:p for p in s['parts']}
    kinds={k:lib[p['supplier']]['kind'] for k,p in parts.items()}
    lines=wire_map(idx,scene)
    wire=unique((k,w) for w in lines for k in w['keys'])
    by=defaultdict(list)
    for k in idx:by[idx[k]['ref']].append(k)
    def end(k):
        keys=by[idx[k]['ref']]
        require(len(keys)==2,'非两脚支路 '+k)
        q,=[v for v in keys if v!=k]
        require(q in wire and wire[k]['net']!=wire[q]['net'],'两端短接或断开 '+k)
        return q
    def linked(k,kind):
        return [p for p in wire[k]['keys'] if kind in kinds[idx[p]['ref']]]
    def caps(k):
        a=linked(k,'电容')
        require(a and all(wire[end(q)]['net']=='GND' for q in a),'旁路或负载未落地 '+k)
        return a
    def common_ground(a):
        require(len({wire[end(x)]['id'] for x in a})==1,'同名地线分离，需复核')
    def refs(keys):return sorted({idx[q]['ref'] for q in keys},key=natural)
    blocked=set(locks)|set(cfg.get('locks',[]))|set(cfg.get('unverified',{}))
    require(blocked<=parts.keys(),'锁定目标不存在')
    modules=[];ambiguous=[]
    def group(role,root,members,detail):
        modules.append(dict(role=role,root=root,members=members,detail=detail))
    for k,p in parts.items():
        kind=kinds[k]
        if '磁珠' in kind:
            ends=[a for a in by[k] if linked(a,'电容')]
            require(len(ends)==1,'磁珠输出端不唯一 '+k)
            tip=ends[0];a=caps(tip);common_ground(a)
            group('磁珠滤波',k,[k,*refs(a)],dict(source=wire[end(tip)]['net'],net=wire[tip]['net'],
                  contacts=a,ground=[end(x)for x in a],line=wire[tip]['id']))
        elif '无源晶振' in kind:
            tips=[q for q in by[k] if q in wire and wire[q]['net']!='GND']
            require(len(tips)==2 and len({wire[q]['net']for q in tips})==2,'晶振信号侧异常')
            a=[caps(q) for q in tips];members=[k,*refs(a[0]+a[1])]
            region(s,[parts[r]for r in members])
            if any(len(q)!=1 for q in a) or len(members)!=3:
                ambiguous.append(dict(root=k,reason='负载电容候选不唯一',pins=a))
                blocked.update(members)
            group('晶振',k,members,dict(loads=a))
        elif 'DC-DC' in kind:
            signal={idx[q]['name']:q for q in by[k]}
            sw,fb=signal['SW'],signal['FB']
            coil,=linked(sw,'电感')
            out=wire[end(coil)];arms=linked(fb,'电阻')
            high,=[a for a in arms if wire[end(a)] is out]
            low,=[a for a in arms if wire[end(a)]['net']=='GND']
            require(len(arms)==2 and len({wire[sw]['net'],wire[fb]['net'],out['net'],'GND'})==4,'分压支路异常')
            members=[k,idx[coil]['ref'],idx[high]['ref'],idx[low]['ref']]
            region(s,[parts[r]for r in members])
            group('反馈分压',k,members,dict(switch=sw,feedback=fb,output=out['net'],upper=high,lower=low))
        elif 'USB转换' in kind and cfg.get('targets'):
            legs={};members=[k]
            for name in ('RXD','TXD'):
                start,=[q for q in by[k] if idx[q]['name']==name]
                a,=linked(start,'电阻');b=end(a);dest=cfg['targets'][name]
                require(wire[b]['net']==wire[dest]['net'],'串口方向或端点错误 '+name)
                members.append(idx[a]['ref'])
                legs[name]=dict(series=idx[a]['ref'],target=dest,net=wire[b]['net'],
                     sameLine=wire[b] is wire[dest])
            require(legs['RXD']['net']!=legs['TXD']['net'] and len(set(members))==3,'收发不独立')
            group('串口',k,members,legs)
        elif 'LDO' in kind and cfg.get('scope')==k:
            sig={idx[q]['name']:q for q in by[k]}
            a,b=caps(sig['VIN']),caps(sig['VOUT'])
            require(len(a)==len(b)==1 and wire[sig['VIN']]['net']!=wire[sig['VOUT']]['net'],'电源分组歧义')
            group('电源标注',k,[k,*refs(a+b)],dict(vin=a,vout=b))
    for bank in cfg.get('rails',[]):
        net=bank['net'];members=sorted(bank['parts'],key=natural)
        line,=[w for w in lines if w['net']==net and refs(w['keys'])==members]
        a=caps(line['keys'][0]);common_ground(a)
        require(len(a)==len(members)>=2 and refs(a)==members and all('电容' in kinds[r] for r in members),'登记组不完整')
        region(s,[parts[r] for r in members])
        group('登记去耦',net,members,dict(line=line['id']))
    require(modules,'没有匹配的可核对结构')
    for mod in modules:mod['locked']=bool(blocked.intersection(mod['members']))
    changes=[];status='只读'
    if 'scope'in cfg:
        m,=[x for x in modules if x['root']==cfg['scope']]
        if ambiguous:status='歧义保留'
        elif m['locked']:status='锁定保留'
        else:
            require(m['role']=='电源标注','不支持此预演范围')
            require(scene['passed'] and not scene['violations'],'原生规则有待核项，禁止提出标注变更')
            changes=preview_labels(scene,parts,m['members'])
            status='预演' if changes else '无需修改'
    occupied={k for m in modules for k in m['members']}
    return dict(outside=sorted(parts.keys()-occupied,key=natural),status=status,changes=changes,ambiguous=ambiguous,modules=modules,
                unverified=cfg.get('unverified',{}),pins=len(idx),lines=len(lines),
                nc=sum(t['nc'] for p in parts.values()for t in p['pins']),
                geometry=inspect(scene),drc=[w['rule'] for w in scene['violations']],write=False)

def preview(folder,tag='release',locks=()):
    d=Path(folder);cfg=load(d/'基线.json')
    require(tag in ('before','release') and tag+'.json' in cfg['fingerprints'],'未登记的快照')
    required={'库件.json',tag+'.json'}
    if 'rails' not in cfg:required.update([tag+'.enet',tag+'.tsv'])
    if 'blocks' in cfg:required.add('pins.json')
    require(required<=set(cfg['fingerprints']),'基线不完整')
    for name,digest in cfg['fingerprints'].items():
        f=d/name
        require(f.resolve().parent==d.resolve() and hashlib.sha256(f.read_bytes()).hexdigest()==digest,'冻结文件变化 '+name)
    scene,idx,evidence=read_case(d,tag,cfg)
    return dict(evidence=evidence,page=cfg['page'],**analyze(scene,idx,load(d/'库件.json'),cfg,locks))

if __name__=='__main__':
    ps=argparse.ArgumentParser(description='只读预演，不连接编辑器')
    ps.add_argument('folder');ps.add_argument('--tag',choices=['before','release'],default='release')
    ps.add_argument('--lock',action='append',default=[])
    args=ps.parse_args()
    print(json.dumps(preview(args.folder,args.tag,args.lock),ensure_ascii=False,indent=2))
