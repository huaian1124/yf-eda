"""依原稿标题栏分组，按双向页码引用频次安排组内阅读顺序。"""
from collections import Counter
from pathlib import Path
import re
from pinbook import require
def outline(src,groups):
    import pymupdf
    names={};counts={}
    with pymupdf.open(src) as pdf:
        for i,p in enumerate(pdf,1):
            words=p.get_text('words')
            line=' '.join(w[4] for w in words if w[0]>530 and 527<w[1]<579)
            match=re.search(r'AI-64 (\d+)\. (.*?) <Variant',line)
            require(match and int(match[1])==i and 'B1' in line,'请核实原版页码或标题 '+str(i))
            names[i]=match[2]
            counts[i]=Counter(int(j) for w in words if re.fullmatch(r'\[\d+(?:,\d+)*\]',w[4])
                              for j in w[4][1:-1].split(',') if int(j)!=i and 0<int(j)<=len(pdf))
    require(sorted(x for group in groups.values() for x in group)==list(names),'标题分类缺漏或重复')
    result=[]
    for title,group in groups.items():
        # 入口页由功能定义，下一页优先选两端同时引用且数量多的页。
        left=list(group);plan=[]
        while left:
            i=left.pop(0)
            def weight(j):return min(counts[i][j],counts[j][i])
            links=sorted([j for j in names if weight(j)],key=lambda j:(-weight(j),j))
            plan.append(dict(page=i,title=names[i],related=links))
            if left and any(weight(j) for j in left):
                pick=max(left,key=weight);left.remove(pick);left.insert(0,pick)
        result.append(dict(title=title,items=plan))
    return result
