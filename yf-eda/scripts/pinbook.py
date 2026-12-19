"""按器件脚号生成读图索引，交叉核对网表、物料表、原生回读及指定主干。"""
import csv
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from check import load, unique, compare
from rows import inspect_rows

def require(ok, detail):
    if not ok:
        raise ValueError(detail)

def natural(value):
    return tuple((0, int(v), v) if v.isdecimal() else (1, v) for v in re.split(r'(\d+)',value))

def read_bom(path):
    pairs=[]
    with Path(path).open(encoding='utf-8-sig',newline='') as f:
        for row in csv.DictReader(f,delimiter='\t'):
            names=[s.strip() for s in row['Designator'].split(',')]
            require(len(names)==int(row['Quantity']),f'数量与位号不符 {names}')
            pairs.extend((key,row) for key in names)
    return unique(pairs)

def build(reference, enet, bom, scene):
    compare(reference,enet)
    page=scene['state']
    parts=unique((p['ref'],p) for p in page['parts'])
    components=unique((c['props']['Designator'],c) for c in enet['components'].values())
    require(parts.keys()==components.keys(),'器件集合不一致')
    require({k for k,p in parts.items() if p['bom']}==bom.keys(),'装配集合不一致')
    index={}
    nets=defaultdict(list)
    for ref in sorted(parts,key=natural):
        p=parts[ref]
        c=components[ref]
        props=c['props']
        for k,val in [('Device',p['device']['uuid']),('Symbol',p['symbol']['uuid']),
                      ('Footprint',p['footprint']['uuid']),('Name',p['name']),
                      ('Supplier Part',p['supplier']),('Manufacturer Part',p['mpn']),
                      ('Add into BOM','yes' if p['bom'] else 'no')]:
            require(props.get(k)==val,f'{ref} 的 {k} 与回读不符')
        if p['bom']:
            for key in ['Manufacturer Part','Supplier Part','Value','Comment']:
                field='Name' if key=='Comment' else key
                require((props.get(field) or '')==bom[ref][key],f'{ref} 的 BOM 字段 {key} 不符')
        pins=unique((q['number'],q) for q in p['pins'])
        require(pins.keys()==c['pinInfoMap'].keys(),ref+' 脚号不一致')
        for no in sorted(pins,key=natural):
            q=pins[no]; e=c['pinInfoMap'][no]
            key=ref+'.'+no
            require(key not in index,key+' 端点冲突')
            require(no==e['number'] and e['name']==q['name'],key+' 脚号或脚名不一致')
            require((e['net']=='')==q['nc'],key+' 无连接标记不一致')
            if e['net']:nets[e['net']].append(key)
            index[key]=dict(ref=ref,pin=no,name=e['name'],net=e['net'],reference=reference[key],
                            x=q['x'],y=q['y'],bom=p['bom'],value=props.get('Value') or p['name'],
                            code=p['supplier'],part=p['mpn'])
    require(index.keys()==reference.keys(),'独立表漏脚')
    for key,rec in index.items():
        rec['peers']=[k for k in nets[rec['net']] if k!=key]
    return index

def channels(index,scene,groups,directions):
    """主干表成对描述实接段，器件内部的脚号映射由独立表给出。"""
    result=inspect_rows(scene,groups)
    flags=unique((f['net'],f) for f in scene['state']['flags'] if f['kind']=='offPageConnector')
    require(flags.keys()==directions.keys(),'跨页端口集合不一致')
    for key,f in flags.items():
        kind,angle=directions[key]
        require(kind in ('In','Out','BI') and f['symbol']['name']=='Off-Page-Connector-'+kind
                and f['rotation']==angle and f['mirror'] is False, key+' 方向或镜像错误')
    for group,rows in groups.items():
        for row in rows:
            items=row.split()
            for a,b in zip(items[::2],items[1::2]):
                names=[s[1:] if s.startswith('@') else index[s]['net'] for s in (a,b)]
                require(names[0] and names[0]==names[1],f'{group} 名称或连通性错误 {a} — {b}')
            for a,b in zip(items[1::2],items[2::2]):
                require(index[a]['ref']==index[b]['ref'],f'{group} 跨越不同器件 {a} — {b}')
    return result

def wire_map(index,scene):
    """将单页正交导线组映射到实测端点。只接受组内显式相接、网络唯一的输入。"""
    s=scene['state']
    pads=unique(((q['x'],q['y']),k) for k,q in index.items())
    flags=unique(((q['x'],q['y']),q['net']) for q in s['flags'])
    require(not pads.keys() & flags.keys(),'端口与引脚同点，需单独复核')
    wired=set();used=set();groups=[]
    anchors=set(pads)|set(flags)
    for wire in s['wires']:
        line=wire['line']
        require(line and len(line)%4==0,'无效线组')
        links=defaultdict(set)
        for i in range(0,len(line),4):
            x,y,u,v=line[i:i+4]
            require((x==u)!=(y==v),'只接受水平或竖直的非零段')
            require((u,v) not in links[x,y],'重复导线')
            links[x,y].add((u,v));links[u,v].add((x,y))
            for a,b in anchors:
                require(not (x==u==a and min(y,v)<b<max(y,v) or y==v==b and min(x,u)<a<max(x,u)),
                        f'未分段导线穿过端点 {a},{b}')
        nodes=set();todo=[next(iter(links))]
        while todo:
            q=todo.pop()
            if q not in nodes:
                nodes.add(q);todo.extend(links[q]-nodes)
        require(nodes==links.keys(),'同一线组不连续')
        contacts=nodes & pads.keys()
        marks=nodes & flags.keys()
        require(not contacts & wired and not marks & used,'多个线组共用端点')
        wired.update(contacts);used.update(marks)
        keys=sorted((pads[p] for p in contacts),key=natural)
        names={index[k]['net'] for k in keys}|{flags[p] for p in marks}
        if wire['net']:names.add(wire['net'])
        require(len(names)==1 and '' not in names,f'同一线组网络冲突 {keys}')
        groups.append(dict(id=wire['id'],net=next(iter(names)),keys=keys,line=line))
    require(wired=={pt for pt,k in pads.items() if index[k]['net']},'实接端点与网表不一致')
    require(used==flags.keys(),'有未接入的端口')
    return groups

def group_paths(pins,paths):
    """保留实接段和器件边界，支持端口在左侧或右侧。"""
    result={}
    for title,group in paths.items():
        out=[]
        for line in group:
            row=line.split()
            if row[-1].startswith('@'):
                row=row[::-1]
            require(row[0].startswith('@') and not row[-1].startswith('@'),line)
            endpoint=pins[row[-1]]
            devices=[pins[d] for d in row[1:-1:2]]
            require(all(v['bom'] for v in devices),'路径包含未装件 '+line)
            out.append(dict(net=row[0][1:],number=endpoint['pin'],key=row[-1],local=endpoint['net'],name=endpoint['name'],
                            via=[p['ref'] for p in devices],value=[p['value']for p in devices],start=row[0],path=row))
        result[title]=out
    return result

def differences(paths,ports):
    """按每组中由原稿指定的同一行号比较，保留路径、端口方向和器件差异。"""
    require(len(paths)>=2 and len(set(map(len,paths.values())))==1,'对照组缺失或行数不同')
    rows=[]
    for i,entries in enumerate(zip(*paths.values()),1):
        samples={}
        for col,item in zip(paths,entries):
            samples[col]=dict(key=item['key'],pin=item['number'],role=item['name'],net=item['net'],
                              direction=ports[item['net']][0],series=item['via'],value=item['value'])
        first=next(iter(samples.values()))
        diff=[k for k in first if k!='key' and any(v[k]!=first[k] for v in samples.values())]
        rows.append(dict(row=i,different=diff,cells=samples))
    return rows

def run(folder,tag):
    d=Path(folder)
    scene=load(d/(tag+'.json'))
    index=build(load(d/'pins.json'),load(d/(tag+'.enet')),read_bom(d/(tag+'.tsv')),scene)
    report={'pins':index,'wireGroups':sorted(wire_map(index,scene),key=lambda w:w['id'])}
    if (d/'ports.json').exists() or (d/'paths.json').exists():
        grid=load(d/'paths.json')
        ports=load(d/'ports.json')
        report['groups']=channels(index,scene,grid,ports)
        if (d/'columns.json').is_file():
            cols=load(d/'columns.json')
            for name,keys in cols.items():
                require(len(keys)>=2 and len(set(keys))==len(keys),name+' 对照列重复或缺失')
                selected=group_paths(index,{k:grid[k] for k in keys})
                report.setdefault('differences',{})[name]=differences(selected,ports)
    return report

if __name__=='__main__':
    if len(sys.argv)!=3:sys.exit('用法  pinbook.py 证据目录 回读文件前缀')
    print(json.dumps(run(*sys.argv[1:]),ensure_ascii=False,indent=2))
