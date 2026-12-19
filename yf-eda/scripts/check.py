"""比对独立引脚表与嘉立创 ENET，另可核对回读图元间距。"""
import json, sys
from pathlib import Path
from itertools import combinations

def unique(items):
    d={}
    for k,v in items:
        if not k or k in d:raise ValueError(f'空键或重复键 {k!r}')
        d[k]=v
    return d

def load(path):
    return json.loads(Path(path).read_text('utf-8-sig'),object_pairs_hook=unique)

def normalized(m):
    groups={}
    for pin,n in m.items():
        if not isinstance(n,str):raise ValueError(pin)
        if n.startswith('$'):groups.setdefault(n,[]).append(pin)
    return {k:sorted(groups[v]) if v.startswith('$') else v for k,v in m.items()}

def compare(ref,net):
    parts=unique((c['props']['Designator'],c['pinInfoMap']) for c in net['components'].values())
    if not ref or any(not pins for pins in parts.values()):raise ValueError('空基准或空引脚集合')
    actual=unique((k+'.'+n,p['net']) for k,pins in parts.items() for n,p in pins.items())
    a,b=normalized(ref),normalized(actual)
    diff=[(k,a.get(k),b.get(k)) for k in sorted(a.keys()|b.keys()) if a.get(k)!=b.get(k)]
    if diff:raise ValueError(f'{len(diff)} 个端点不同，前十项 {diff[:10]}')
    return len(parts),len(actual)

def inspect(scene,with_bounds=False):
    s=scene['state']
    items={v['id']:v for g in ('texts','parts','flags','attrs','wires') for v in s[g]}
    def label(k):
        v=items[k]
        return next((v[x] for x in ('ref','text','value','net') if v.get(x)),k)
    def overlaps(a,b):
        return all(max(a[i],b[i])<=min(a[i+2],b[i+2])+.4 for i in (0,1))
    box={k:tuple(v[x] for x in ('minX','minY','maxX','maxY')) for k,v in scene['boxes'].items()}
    for v in s['parts']+s['texts']+s['flags']+[x for x in s['attrs'] if x['shown'] and x['value']]:
        if v['id'] not in box:raise ValueError('缺少对象边界 '+label(v['id']))
    issues=[]
    for i,j in combinations(box,2):
        if overlaps(box[i],box[j]):issues.append(('对象重叠',label(i),label(j))+((box[i],box[j]) if with_bounds else ()))
    for kind,step in [('wires',4),('dividers',2)]:
        for v in s[kind]:
            path=v['line']
            if len(path)<4 or len(path)%step:raise ValueError('线段数据不完整')
            for i in range(0,len(path)-2,step):
                x,y,u,t=path[i:i+4]
                if x!=u and y!=t:raise ValueError('斜线需单独复核')
                r=v.get('width',0)/2
                seg=min(x,u)-r,min(y,t)-r,max(x,u)+r,max(y,t)+r
                for k,b in box.items():
                    if items[k].get('parent')==v['id'] or not overlaps(seg,b):continue
                    issues.append((kind,label(k),[x,y,u,t]))
    # 实色底板可能盖住位号、端口和导线。标题文字可位于底板内，仍须用导出图检查绘制次序。
    captions={t['id'] for t in s['texts']}
    for panel in s['dividers']:
        if panel.get('fill') in (None,'','none','transparent'):continue
        p=panel['line']
        vertices=list(zip(p[::2],p[1::2]))
        xs,ys=set(p[::2]),set(p[1::2])
        if len(xs)!=2 or len(ys)!=2 or len(set(vertices))!=4:
            issues.append(('非矩形填充需目检',panel['id']));continue
        r=(min(xs),min(ys),max(xs),max(ys))
        for k,b in box.items():
            if k not in captions and overlaps(r,b):issues.append(('底色遮挡',label(k),r))
        for w in s['wires']:
            line=w['line']
            for i in range(0,len(line),4):
                x,y,u,t=line[i:i+4]
                if overlaps(r,(min(x,u),min(y,t),max(x,u),max(y,t))):
                    issues.append(('底色压线',w['id'],r));break

    return issues

if __name__=='__main__':
    if len(sys.argv) not in (3,4):sys.exit('用法  check.py 引脚表.json 导出.enet [回读.json]')
    print('器件数与引脚数',compare(load(sys.argv[1]),load(sys.argv[2])))
    if len(sys.argv)==4:
        issues=inspect(load(sys.argv[3]))
        print('需复核的几何接触',len(issues),issues[:12])
        if issues:sys.exit(2)
