"""只验收与原生工程匹配的布局。框内文字逐项核对位置和内容，原生 DRC 单独列出。"""
import math,sys,hashlib,shutil
from collections import Counter
from pathlib import Path
from check import inspect,load
from pinbook import run,require,unique
from buslayout import compile_geometry
from seed import dump

def check_legend(scene,plan,chip):
    s=scene['state'];box=plan['box']
    bounds=scene['boxes']
    main,=[v for v in s['parts'] if v['ref']==chip]
    body=bounds[main['id']]
    left,right=body['minX'],body['maxX']
    low,high=body['minY'],body['maxY']
    if 'blocks' not in plan or plan['blocks']:
        require(abs(left-box['x']+box['hw'])<=1 and abs(right-box['x']-box['hw'])<=1 and
            abs(low-box['y']+box['hh'])<=1 and abs(high-box['y']-box['hh'])<=1,'主符号边界错误')
    for ref,view in plan.get('blocks',{}).items():
        part,=[v for v in s['parts'] if v['ref']==ref]
        b=bounds[part['id']];spec=view['box']
        for axis in 'xy':
            center=spec[axis];half=spec['hw' if axis=='x' else 'hh']
            require(abs(b['min'+axis.upper()]-center+half)<=1 and abs(b['max'+axis.upper()]-center-half)<=1,
                    ref+' 符号边界错误')
    # 预留引脚名称区与编号区，框中仅允许设计计划中逐项声明的文字和分隔线。
    safe=set()
    text=Counter((a['x'],a['y'],a['text'],a['size']) for a in s['texts'])
    require(text==Counter((x,y,t,size) for x,y,t,size,*_ in plan['texts']),'标注内容、字号或位置变化')
    require(Counter(tuple(z['line']) for z in s['dividers'])==Counter(tuple(z[0]) for z in plan['polys']),'分隔线变化')
    for t in s['texts']:
        b=bounds[t['id']]
        if left<=t['x']<=right and low<=t['y']<=high:
            require(left+70<=b['minX'] and b['maxX']<=right-65 and low+35<=b['minY'] and b['maxY']<=high-35,
                    '球号表或分组标题进入引脚区 '+t['text'])
            safe.add((t['text'],tuple(b[z] for z in ('minX','minY','maxX','maxY'))))
    for k,b in bounds.items():
        require(15<b['minX'] and b['maxX']<1640 and 15<b['minY'] and b['maxY']<1155,'图元越界 '+k)
        require(b['maxX']<945 or b['minY']>190,'图元侵入图签 '+k)
    issues=inspect(scene,with_bounds=True)
    remain=[]
    for issue in issues:
        if issue[0]=='对象重叠':
            _,a,b,r,t=issue
            if (a==chip and (b,t) in safe) or (b==chip and (a,r) in safe):continue
        if issue[0]=='dividers' and issue[1]==chip:
            x,y,u,v=issue[2]
            if min(x,u)>left+65 and max(x,u)<right-65 and min(y,v)>low+25 and max(y,v)<high-25:continue
        remain.append(issue)
    return len(issues),remain

def check_roles(d,scene):
    '''核对各通道内部对应关系。仅核网表不能发现把 A1 与 B2 画在同一行的情况。'''
    pins=unique((p['ref']+'.'+str(t['number']),t) for p in scene['parts'] for t in p['pins'])
    def pin(ref,n):
        return pins[f'{ref}.{n}']
    for bank in d.get('banks',[]):
        ref=bank['ref']
        for a,b in bank['pairs']:
            left,right=pin(ref,a),pin(ref,b)
            name=left['name']
            require(name.startswith('A') and name[1:].isdigit() and right['name']=='B'+name[1:]
                    and left['y']==right['y'],f'{ref} 通道错配 {a} / {b}')
        for num,role in zip(bank['power'],('VCCA','VCCB'),strict=True):
            require(pin(ref,num)['name']==role,ref+' 电源脚不符')
        require(pin(ref,bank['oe'])['name']=='OE',ref+' 使能脚不符')
    for group in d.get('groups',[]):
        for q in group['rows']:
            if not q.get('buffer'):continue
            b=q['buffer'];ref=b['ref']
            for key,name in [('input','A'),('output','Y'),('power','VCC'),('ground','GND')]:
                require(pin(ref,b[key])['name']==name,ref+' 缓冲器脚名不符 '+name)
            require(all(pin(ref,n)['nc'] and pin(ref,n)['name']=='NC' for n in b['unused']),ref+' 空脚标记错误')

def trace_warnings(data,scene,bias=None):
    '''将孤立图页的悬空记录定位到实际端口及器件脚，其他位置留待排查。'''
    ports={(q['x'],q['y']):q['net'] for q in scene['state']['flags'] if q['kind']=='offPageConnector'}
    supplies={(q['x'],q['y']):q['net'] for q in scene['state']['flags'] if q['kind']=='netflag'}
    wires={q['id']:q for q in data['wireGroups']}
    report={}
    for warning in scene['violations']:
        if warning['rule']!='SHOWDANDLING':continue
        require(warning['primitives'],'悬空记录缺少对象')
        for item in warning['primitives']:
            key=item['primitiveId']
            w=wires.get(key)
            require(w and len(w['keys'])==1,'悬空对象不属于单脚引出线 '+key)
            a=w['line']
            points=list(zip(a[::2],a[1::2]))
            if not any(ports.get(pt)==w['net'] for pt in points):
                # 截取卡座页时，独立检测上拉的供电端可能是全页唯一负载。
                require(bias and (w['net'],w['keys'][0]) in bias
                        and any(supplies.get(pt)==w['net'] for pt in points),'悬空对象未对应跨页端口或已核对的上拉供电脚 '+key)
            report[key]=[w['net'],w['keys'][0]]
    return report

def audit(path):
    root=Path(path)
    d=load(root/'input.json');p=load(root/'plan.json')
    r=load(root/'zip.json');s=r['state'];chip=d['chip']
    require(not r['embedded'] and [r['frame'][k]['value'] for k in ('Width','Height')]==[1655,1170],'嵌入图元或图幅错误')
    require(len(d['pins'])==len(load(root/'pins.json')) and load(root/'pins.json')==d['pins'],'清单不同')
    if p.get('blocks') or d.get('topology') in ('banks','railbank','supply') or any(q.get('buffer') for g in d.get('groups',[]) for q in g['rows']):
        from buslayout import compute
        from draw_bus import prepare_flags
        import json
        from archive_names import match_signature
        expected=compute(d,p['mode'])
        expected['texts']=match_signature(expected['texts'],s['texts'])
        prepare_flags(expected)
        require(json.loads(json.dumps(expected))==p and p['tracks']==load(root/'paths.json'),'多芯片计划与输入不符')
        check_roles(d,s)
        if d.get('topology') in ('supply','railbank'):
            from power import audit_roles
            audit_roles(d,s,p)
    data=run(root,'zip')
    require(data['pins'] and all(q['code']==d['parts'][q['ref']]['code'] and q['bom']==d['parts'][q['ref']]['fit'] for q in data['pins'].values()),'库料或装配状态不符')
    pts={k:(v['x'],v['y']) for k,v in data['pins'].items()}
    paths,m=compile_geometry(d,p,pts)
    expected=Counter()
    actual=Counter()
    for w in paths:
        for a in w['paths']:
            pairs=list(zip(a[::2],a[1::2]))
            expected.update(tuple(sorted((q,z))) for q,z in zip(pairs,pairs[1:]))
    for wire in s['wires']:
        a=wire['line']
        actual.update(tuple(sorted(((x,y),(u,v)))) for x,y,u,v in zip(a[::4],a[1::4],a[2::4],a[3::4]))
    require(actual==expected and len(s['wires'])==len(paths),'导线段与布局计划不一致')
    require(Counter((q['net'],q['x'],q['y']) for q in s['flags'])==Counter((q['net'],q['x'],q['y']) for q in p['flags']),'端口或电源发生变动')
    raw,hits=check_legend(r,p,chip)
    rules=Counter(e['rule'] for e in r['violations'])
    m.update(parts=len(s['parts']),mode=p['mode'],raw=raw,issues=hits,
             wires=len(s['wires']),rows=sum(g['rows'] for g in data['groups'].values()),
             nc=sum(not x for x in d['pins'].values()),drc=dict(rules),passed=r['passed'],
             eligible=not hits and all(q['type']=='warn' and q['rule'] in ('SHOWDANDLING','ATTRMATCHCODE') for q in r['violations']))
    if d.get('topology')=='microsd':
        from microsd import analyze,mate
        rows,_=analyze(d)
        bias=set()
        for row in rows:
            if 'pull' not in row:continue
            ref,no,rail=row['pull']
            pin=ref+'.'+mate(d['parts'],ref,no)
            if not data['pins'][pin]['peers']:bias.add((rail,pin))
        warnings=trace_warnings(data,r,bias)
        m['powerWarnings']={k:v for k,v in warnings.items() if tuple(v) in bias}
        m['portWarnings']={k:v for k,v in warnings.items() if tuple(v) not in bias}
        names=unique((q['number'],q['name']) for c in s['parts'] if c['ref']==chip for q in c['pins'])
        require(names==p['blocks'][chip]['legends'],'卡座功能名出现变化')
        for ref,block in p['blocks'].items():
            if ref==chip:continue
            pins=unique((v['number'],v) for c in s['parts']if c['ref']==ref for v in c['pins'])
            require({n:v['name']for n,v in pins.items()}==block['legends'],'排阻脚名错误')
            for n in '1234':
                a,b=pins[n],pins[mate(d['parts'],ref,n)]
                require(a['y']==b['y'] and a['rotation']!=b['rotation'],'排阻通道错位')
    elif p.get('blocks'):m['portWarnings']=trace_warnings(data,r)
    return m
if __name__=='__main__':
    if len(sys.argv)!=2:sys.exit('用法  audit_bus.py 工程回读目录')
    r=audit(sys.argv[1]);dump(Path(sys.argv[1])/'audit.json',r)
    print(r['mode'],r['pins'],'脚',r['rows'],'主干',r['drc'],'几何待核',len(r['issues']),r['issues'][:2])
    if not r['eligible']:sys.exit(2)
