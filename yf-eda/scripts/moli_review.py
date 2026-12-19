"""只读复核嘉立创回读。规则按图页和对象比较，格栅只检验假设，不改变图纸。"""
from collections import Counter,defaultdict
from pathlib import Path
import argparse,math,json
from check import load,unique,inspect
from pinbook import require
from moli_vendor.drc_triage import triage

def normalized(scene):
    entries=[]
    for q in scene['violations']:
        require(q.get('rule') and q.get('type') and q.get('primitives'),'规则对象缺失')
        pairs=sorted((o['sheet'],o['primitiveId'])for o in q['primitives'])
        require(all(k and j for k,j in pairs),'规则定位不完整')
        entries.append(dict(category=q['type'],rule=q['rule'],object_ids=[json.dumps(p)for p in pairs],message=q.get('message')))
    return entries

def rule_report(scene):
    rows=normalized(scene)
    # 上游的 PCB 坐标热区不适用于原理图。只复用分类去重，保留全量和每组对象关系。
    stat=triage({'violations':rows},[],5)
    return dict(raw=stat['count'],categories=stat['categorized_counts'],rules=dict(Counter(r['rule'] for r in rows)),
                objects=sum(len(r['object_ids'])for r in rows),passed=scene['passed'])

def difference(before,after):
    require(before['state']['page']==after['state']['page'],'活动页不一致')
    def group(scene):
        return Counter((r['rule'],r['category'],tuple(r['object_ids']),str(r['message'])) for r in normalized(scene))
    old,new=group(before),group(after)
    def expand(delta):
        return [dict(rule=rule,level=level,objects=[json.loads(t)for t in ids],message=msg,count=n)
                for (rule,level,ids,msg),n in sorted(delta.items())]
    return dict(added=expand(new-old),removed=expand(old-new),unchanged=sum((new&old).values()),write=False)

def nc_map(archive,pageid):
    """依据页内实例、原符号 PIN 及脚号属性解出 NC。绝不从警告名单推测遗漏的端点。"""
    import zipfile
    with zipfile.ZipFile(archive) as z:
        pages=[f for f in z.infolist() if f.filename.lower().endswith('.esch2')]
        require(0<len(pages)<=128 and sum(f.file_size for f in pages)<=256*1024*1024,'需提供文件夹版工程 ZIP')
        found=[]
        for member in pages:
            current=None;docs={}
            with z.open(member) as stream:
                for line in stream:
                    if not line.strip():continue
                    h,pay=line.decode('utf-8-sig').strip().split('||',1)
                    h=json.loads(h);kind=h['type'];value=pay.removesuffix('|')
                    if kind=='DOCHEAD':
                        desc=json.loads(value);key=desc['docType'],desc['uuid']
                        current=None
                        if key[0] in ('SCH_PAGE','SYMBOL'):
                            require(key not in docs,'重复文档')
                            current=docs[key]={}
                    elif current is not None and kind in ('ATTR','COMPONENT','PIN','PART'):
                        key=kind,h['id']
                        if value:current[key]=json.loads(value)
                        else:current.pop(key,None)
            if ('SCH_PAGE',pageid)in docs:found.append(docs)
    require(len(found)==1,'目标页不唯一或不在包中')
    docs=found[0];page=docs['SCH_PAGE',pageid]
    values=unique(((v['parentId'],v['key']),v.get('value')) for (k,i),v in page.items()
                  if k=='ATTR' and v['key'] in ('Designator','Symbol'))
    result={}
    for (kind,key),v in page.items():
        if kind!='ATTR' or v['key']!='NO_CONNECT' or v['value']!='yes':continue
        comp,pin=v['parentId'].rsplit('-',1)
        symbol=docs['SYMBOL',values[comp,'Symbol']]
        require(symbol['PIN',pin]['partId']==page['COMPONENT',comp]['partId'],'NC 分部不符')
        n,=[a['value']for (k,j),a in symbol.items()if k=='ATTR' and a['parentId']==pin and a['key']=='Pin Number']
        result[key]=values[comp,'Designator']+'.'+n
    return result

def coordinates(scene,nc):
    s=scene['state'];points={}
    def put(i,kind,name,xy):
        require(i not in points and xy and len(xy)%2==0 and all(math.isfinite(x)for x in xy),'坐标异常或 ID 重复')
        points[i]=(kind,name,xy)
    for p in s['parts']:put(p['id'],'器件',p['ref'],[p['x'],p['y']])
    for p in s['flags']:put(p['id'],'标记',p['net'],[p['x'],p['y']])
    for w in s['wires']:
        require(len(w['line'])%4==0,'非原生线段记录')
        put(w['id'],'导线',w['net'],w['line'])
    pins={p['ref']+'.'+q['number']:q for p in s['parts'] for q in p['pins']if q['nc']}
    require(sorted(nc.values())==sorted(pins),'NC ID 与实脚覆盖不符')
    for key,pin in nc.items():
        q=pins[pin];put(key,'NC',pin,[q['x'],q['y']])
    return points

def grid(scene,nc,steps=(1,2,2.5,5,10)):
    """原点为零、横纵等步长。命中仅描述现象，不能反推出配置或版本原因。"""
    points=coordinates(scene,nc);page=scene['state']['page']
    actual=Counter()
    for q in scene['violations']:
        if q['rule']=='NETOBJECTONGRID':
            require(q['primitives'],'空格栅告警')
            for v in q['primitives']:
                require(v['sheet']==page and v['primitiveId'] in points,'本页未定位对象')
                actual[v['primitiveId']]+=1
    results=[]
    for step in steps:
        require(math.isfinite(step) and step>0,'无效步长')
        modeled={key for key,(_,_,xy) in points.items() if any(abs(v-round(v/step)*step)>1e-7 for v in xy)}
        results.append(dict(step=step,predicted=len(modeled),extra=sorted(modeled-actual.keys()),missing=sorted(actual.keys()-modeled),
                            exact=modeled==actual.keys()))
    return dict(objectCount=len(points),actual=len(actual),duplicates=sum(actual.values())-len(actual),models=results,
                matchingSteps=[v['step'] for v in results if v['exact']],
                located={i:points[i]for i in actual},setting='未确认',write=False)

def clearance(scene):
    """按实际文字包围框与正交分隔线边缘量距，负值表示相交。"""
    s=scene['state'];boxes=scene['boxes']
    labels=[a for a in s['attrs']if a.get('shown')and a.get('value')]+s['texts']
    hits=[]
    for d in s['dividers']:
        a=d['line'];pad=(d.get('width')or 0)/2
        require(len(a)>=4 and len(a)%2==0,'分隔线格式错误')
        for i in range(0,len(a)-2,2):
            x,y,u,v=a[i:i+4]
            require(x==u or y==v,'斜分隔线待人工检查')
            for q in labels:
                b=boxes[q['id']]
                dx=max(min(x,u)-b['maxX'],b['minX']-max(x,u))-pad
                dy=max(min(y,v)-b['maxY'],b['minY']-max(y,v))-pad
                gap=math.hypot(max(0,dx),max(0,dy)) if max(dx,dy)>0 else max(dx,dy)
                if gap<=.4:
                    hits.append(dict(divider=d['id'],id=q['id'],text=q.get('value',q.get('text')),gap=round(gap,5)))
    return hits

def visible(scene):
    state=scene['state'];boxes=scene['boxes']
    labels=defaultdict(list)
    for a in state['attrs']:
        if a['shown'] and a['key']=='Name' and a.get('value') and a['id'] in boxes:
            labels[a['parent']].append(a)
    review=[];ports=[p for p in state['flags'] if p['kind']=='offPageConnector']
    for p in ports:
        a=labels[p['id']]
        if not p['net'] or len(a)!=1 or a[0]['value']!=p['net']:
            review.append(dict(net=p['net'],id=p['id'],issue='名称未显示、重复或不一致'))
        else:
            b=boxes[a[0]['id']]
            if b['minX']>=b['maxX'] or b['minY']>=b['maxY']:review.append(dict(net=p['net'],id=p['id'],issue='无有效文字范围'))
    return dict(ports=len(ports),issues=review)

def symbol_entries(scene):
    """从真实包围框检查接点的第一段导线是否穿入电源或地标记，方向不靠旋转常量推断。"""
    state=scene['state'];segments=defaultdict(list)
    for wire in state['wires']:
        line=wire['line'];require(line and len(line)%4==0,'导线记录不完整')
        for x,y,u,v in zip(line[::4],line[1::4],line[2::4],line[3::4]):
            segments[(x,y)].append((u,v))
            segments[(u,v)].append((x,y))
    flags=[v for v in state['flags'] if v['kind']=='netflag']
    issues=[]
    for v in flags:
        pos=(v['x'],v['y']);box=scene['boxes'].get(v['id']);details=dict(id=v['id'],net=v['net'],anchor=pos)
        if not box or not segments[pos]:
            issues.append(dict(details,issue='缺少边界或直接落脚段'));continue
        x,y=pos
        for u,w in segments[pos]:
            if (max(min(x,u),box['minX'])<=min(max(x,u),box['maxX']) and
                max(min(y,w),box['minY'])<=min(max(y,w),box['maxY'])):
                issues.append(dict(details,issue='出线与标记边界相交',other=[u,w]))
    return dict(count=len(flags),issues=issues)

def audit(scene):
    result=dict(page=scene['state']['page'],rules=rule_report(scene),visibility=visible(scene),
                symbolEntries=symbol_entries(scene),labelGaps=clearance(scene),write=False)
    result['geometry']=inspect(scene)
    result['limits']='几何接触含符号内部标注候选，请结合原项目验收。仅检查原生多段分隔线，未验证圆角弧段。'
    return result

if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('snapshot');a.add_argument('--before');a.add_argument('--project-zip')
    a.add_argument('--grid',action='store_true',help='对不含 NC 的单页回读试算候选步长，有 NC 必须同时提供工程 ZIP')
    args=a.parse_args()
    scene=load(args.snapshot);result=audit(scene)
    if args.before:result['delta']=difference(load(args.before),scene)
    if args.project_zip:result['grid']=grid(scene,nc_map(args.project_zip,scene['state']['page']))
    elif args.grid:result['grid']=grid(scene,{})
    print(json.dumps(result,ensure_ascii=False,indent=2))
