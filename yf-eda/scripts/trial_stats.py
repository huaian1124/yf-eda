"""汇总独立试读记录。跳过或答错计入总题数，耗时仅统计未离页且答对的题目。"""
import sys,json,math
from pathlib import Path
from statistics import median
from collections import defaultdict
from check import load
from pinbook import require

def summarize(records):
    seen=set();groups=defaultdict(list)
    for r in records:
        require(r['version']=='0.5.0' and r['results'],'版本不符或空记录')
        raw=json.dumps(r,sort_keys=True)
        require(raw not in seen,'请勿重复导入相同记录')
        seen.add(raw)
        tested=set()
        for q in r['results']:
            key=(q['board'],q['mode'])
            require(q['mode'] in ('A','B','C') and key not in tested,'重复展示或未知方案')
            tested.add(key)
            require(isinstance(q['expected'],str) and q['expected'] and isinstance(q['answer'],str),'答案无效')
            require(all(type(q[k]) is bool for k in ('pass','blurred','skipped')),'检查标记无效')
            require(q['pass']==(not q['skipped'] and q['answer']==q['expected']),'记录与答案不符')
            require(type(q['zooms']) is int and q['zooms']>=0,'放大次数无效')
            require(type(q['seconds']) in (int,float) and math.isfinite(q['seconds']) and q['seconds']>=0,'时间无效')
            groups[key].append(q)
        require(all(sum(b==v for b,_ in tested)==2 for v,_ in tested),'缺同板配对记录')
    output=[]
    for (board,mode),qs in sorted(groups.items()):
        times=[v['seconds'] for v in qs if v['pass'] and not v['blurred']]
        output.append(dict(board=board,mode=mode,total=len(qs),correct=sum(v['pass'] for v in qs),
            skipped=sum(v['skipped'] for v in qs),blurred=sum(v['blurred']for v in qs),timed=len(times),
            medianSeconds=median(times) if times else None,zooms=sum(v['zooms']for v in qs)))
    return output
if __name__=='__main__':
    if len(sys.argv)<2:sys.exit('用法 trial_stats.py 试读记录1.json [试读记录2.json ...]')
    print(json.dumps(summarize([load(n) for n in sys.argv[1:]]),ensure_ascii=False,indent=2))
