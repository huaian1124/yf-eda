"""只在满足硬性条件的已回读候选之间排序。分项是本项目的比较指标，不是人工评分。"""
from pathlib import Path
from statistics import median
import json,sys
from check import load
from seed import dump
from pinbook import require
from audit_bus import audit
from buslayout import compute,compile_geometry

WEIGHTS=(25,20,20,15,10,10)
TITLES=('追线','构图','导线','对齐','文字','占用')

def grade(folder):
    """只对可比的已回读对象计分。位置来自原生端点，计划仅用于定位组别。"""
    root=Path(folder)
    require(load(root/'input.json').get('topology') not in ('railbank','supply'),'电源页请用 audit_bus 与 power_review 复核，常规信号行评分不适用')
    m=audit(root)
    state=load(root/'zip.json')
    scene=state['state']
    proof=load(root/'proof.json')
    require(all(isinstance(proof.get(k),list) for k in ('overlap','missing','absent')),'打印证据不全')
    notices=[]
    for part in scene['parts']:
        for pin in part['pins']:
            if str(pin.get('name','')).upper() in ('NC','N/C','DNC') and not pin['nc']:
                notices.append(part['ref']+'.'+pin['number']+' 库脚名 '+pin['name']+'，实际有接线')
    m['manual']=notices
    m['electricalClear']=bool(m['passed'] and not notices and not state['violations'])
    m['print']=proof
    pins={c['ref']+'.'+p['number']:p for c in scene['parts'] for p in c['pins']}
    plan=load(root/'plan.json')
    routes=load(root/'paths.json')
    require(bool(routes),'没有声明阅读主干')
    # 逐组看实际行距，排除不参与信号流的保留脚。
    banks={0:[],180:[]};uniform=[];steps=[]
    hub=load(root/'input.json')['chip'] if 'blocks' in plan else None
    for rows in routes.values():
        ys=[]
        for line in rows:
            if hub:
                # 按主器件所在边衡量组间距，串联器件位号不同也应在同一列比较。
                key,=[k for k in line.split() if k.startswith(hub+'.')]
                q=pins[key]
            else:q=next(pins[k] for k in line.split() if not k.startswith('@'))
            ys.append(q['y'])
        bank=q['rotation']
        banks.setdefault(bank,[]).append((max(ys),min(ys)))
        gaps=[a-b for a,b in zip(ys,ys[1:])]
        if gaps:
            uniform.append(min(gaps)/max(gaps))
            steps.extend(gaps)
    intervals=[]
    for bank in banks.values():
        bank.sort(reverse=True)
        intervals.extend(a[1]-b[0] for a,b in zip(bank,bank[1:]))
    require(all(x>0 for x in intervals),'同侧信号组相互穿插')
    active=[t for t in scene['attrs'] if t['id'] in state['boxes']]
    size=sorted([t['size'] for t in active+scene['texts'] if t.get('size') and t['id'] in state['boxes']])
    require(size and active,'缺少有效字号或属性边界')
    cap=round(1080-max(state['boxes'][q['id']]['maxY'] for q in active),2)
    reasons=[]
    if m['issues']:reasons.append(f"{len(m['issues'])} 处几何冲突")
    if cap<5:reasons.append(f'标题净空 {cap:g}，低于 5')
    if not state['passed'] and not state['violations']:reasons.append('缺少规则明细')
    if not m['eligible'] and not m['issues']:reasons.append('出现非白名单警告或错误')
    for k,title in [('overlap','文字重叠'),('missing','位号缺失'),('absent','端口缺失')]:
        if proof[k]:reasons.append(title+' '+str(len(proof[k])))
    box=plan['box']
    pitch=median(steps) if steps else None
    split=min(intervals) if intervals else None
    font=size[(len(size)-1)//10]
    align=sum(uniform)/len(uniform) if uniform else None
    # 不让网名长度或未接球数量单独决定构图。留白达到可读阈值后停止奖励。
    group=min(1,split/(1.6*pitch)) if split and pitch else None
    pad=min(1,cap/16)
    balance=max(0,1-abs(box['x']-827.5)/827.5)
    raw=[min(1,min(steps)/20) if steps else None,
         .35*balance+.25*pad+.4*group if group!=None else .6*balance+.4*pad,
         1/(1+m['bends']/max(1,m['wires'])/2+m['length']/max(1,m['rows'])/2000),
         align,min(1,font/11),min(1,380000/m['body'])]
    weights=[w if r!=None else 0 for w,r in zip(WEIGHTS,raw)]
    points=[round(w*(v or 0)*100/sum(weights),3) for w,v in zip(weights,raw)]
    m.update(clearance=cap,eligible=not reasons,reason=reasons,font=font,
             groupGap=split,medianPitch=pitch,regularity=align,points=points,
             score=round(sum(points),2) if not reasons else None)
    return m

def decision(result):
    """将权重独立增减 20%，枚举所有角点，检查是否有稳定首选。"""
    from itertools import product
    ok=[k for k in result if result[k]['eligible']]
    ordered=sorted(ok,key=lambda k:(-result[k]['score'],k))
    review=[];delta=None;wins={k:0 for k in ok}
    if ordered:
        first=ordered[0]
        if len(ok)>1:delta=round(result[first]['score']-result[ordered[1]]['score'],2)
        for t in product((.8,1.2),repeat=len(WEIGHTS)):
            scores={k:sum(p*w for p,w in zip(result[k]['points'],t)) for k in ok}
            for k in ok:
                if max(scores.values())-scores[k]<1e-8:wins[k]+=1
        review=[k for k in ordered if result[first]['score']-result[k]['score']<=1.000001 or wins[k]>0]
    return dict(selected=ordered[0] if len(review)==1 else None,
                status='需并列复核' if len(review)>1 else '唯一合格' if len(ok)==1 else '稳定首选' if review else '无合格候选',
                shortlist=review,order=ordered,margin=delta,weightWins=wins,dimensions=TITLES,weights=WEIGHTS,modes=result)

def select(paths):
    result={};base=None
    for path in map(Path,paths):
        d=load(path/'input.json')
        if base is None:base=d
        require(base==d,'只能对相同输入的候选排名')
        value=grade(path)
        mode=value['mode']
        require(mode not in result,'同一模式只能提交一份候选')
        result[mode]=value
    return decision(result)


def plan(src,dest):
    d=load(src)
    dest.mkdir()
    for m in 'ABC':
        try:
            p=compute(d,m)
            _,metrics=compile_geometry(d,p)
        except ValueError as e:
            print(m,'不适用',str(e)[:120]);continue
        dump(dest/(m+'.json'),p)
        print(m,metrics)
if __name__=='__main__':
    if sys.argv[1:2]==['plan'] and len(sys.argv)==4:
        plan(sys.argv[2],Path(sys.argv[3]))
    elif sys.argv[1:2]==['rank'] and len(sys.argv)>2:
        print(json.dumps(select(sys.argv[2:]),ensure_ascii=False,indent=2))
    else:sys.exit('用法  candidates.py plan input.json 新目录  或  candidates.py rank 已回读候选目录 ...')
