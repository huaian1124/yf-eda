"""按原图的双向页码核对跨页信号，保留每一端的真实拼写与坐标。"""
from pathlib import Path
from collections import defaultdict
import re,json,hashlib
from check import load,unique
from pinbook import require,run

def labels(pdf,names):
    result=defaultdict(list)
    for i,page in enumerate(pdf,1):
        words=page.get_text('words')
        tags=[w for w in words if re.fullmatch(r'\[\d+(?:,\d+)*\]',w[4])]
        for x,y,r,b,name,*_ in words:
            if name not in names:continue
            near=[q for q in tags if abs(q[1]-y)<.8 and -.5<min(abs(q[0]-r),abs(x-q[2]))<9]
            if not near:continue
            require(len(near)==1,f'{name} 第 {i} 页引用不唯一')
            a,c,u,v,tag,*_=near[0]
            result[i,name].append(dict(page=i,name=name,to=list(map(int,tag[1:-1].split(','))),
                rect=[round(n,2) for n in (min(x,a),min(y,c),max(r,u),max(b,v))]))
    return result

def verify(row):
    local=row['origin'];other=row['remote'];allnodes=[local,*other]
    pages={q['page'] for q in allnodes}
    require(len(pages)==len(allnodes)>1 and row['net']==local['name'],'本端或引用重复')
    for q in allnodes:
        require(sorted(q['to'])==sorted(pages-{q['page']}),row['net']+' 缺少反向页码')
        require(q['name'] in [row['net'],*row['aliases']],row['net']+' 网名不一致')
    require(set(row['aliases'])=={q['name'] for q in other}-{row['net']},'别名未对应原稿')

def extract(pdfpath,spec):
    import pymupdf
    with pymupdf.open(pdfpath) as pdf:
        groups={k:load(Path(k)/'ports.json') for k in spec['pages']}
        names={name for g in groups.values() for name in g}
        hits=labels(pdf,names|{a for g in spec.get('aliases',{}).values() for a in g})
    records=[]
    for folder,source in spec['pages'].items():
        p=Path(folder)
        state=load(p/'zip.json')['state']
        flags=unique((q['net'],q) for q in state['flags'] if q['kind']=='offPageConnector')
        routes={}
        for group,lines in load(p/'paths.json').items():
            for line in lines:
                path=line.split()
                if path[-1].startswith('@'):path.reverse()
                routes[path[0][1:]]=(group,path[1:])
        index=run(p,'zip')
        for net,(direction,_) in groups[folder].items():
            flag=flags[net];x,y=flag['x'],flag['y']
            wires=[q for q in index['wireGroups'] if q['net']==net and (x,y) in zip(q['line'][::2],q['line'][1::2])]
            wire,=wires
            group,path=routes.get(net,('控制',wire['keys']))
            require(path and path[0] in wire['keys'],'引出线与路径不符 '+net)
            local,=hits[source,net]
            alias=spec.get('aliases',{}).get(net,[])
            others=[]
            for dest in local['to']:
                match=[q for n in [net,*alias] for q in hits[dest,n] if source in q['to']]
                require(len(match)==1,f'{net} 第 {source} 到第 {dest} 页有 {len(match)} 个反向引用')
                others.extend(match)
            row=dict(net=net,aliases=alias,origin=local,remote=others,group=group,path=path,
                     direction=direction,x=x,y=y)
            verify(row);records.append(row)
    return dict(sha256=hashlib.sha256(Path(pdfpath).read_bytes()).hexdigest(),rows=records)
