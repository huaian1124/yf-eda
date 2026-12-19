"""跨页回读按页核对图元，按整卷核对器件、电气端点及装配状态。"""
from pathlib import Path
from collections import Counter
from check import inspect,load,unique
from pinbook import require,build,read_bom,wire_map,channels
from folio import legend,combine
from archive_names import match_signature
from audit_bus import check_legend,trace_warnings
from crosspage import verify

def audit(book,inputs,rows,rails):
    root=book/'回读'
    dirs=[root/v for v in ('01-Index','02-M2','03-eMMC')]
    pages=[load(d/'zip.json')for d in dirs]
    parts=[p for r in pages for p in r['state']['parts']]
    ref=combine(inputs,rails)
    require(load(book/'pins.json')==ref,'参考表变化')
    def warnings(r):
        return Counter((w['type'],w['rule'],tuple(sorted((q['sheet'],q['primitiveId'])for q in w['primitives']))) for w in r['violations'])
    for i,(d,r) in enumerate(zip(dirs,pages),1):
        info=r['frame']
        require(not r['embedded'] and [info[k]['value']for k in ('@Page No','@Page Count','@Page Name','Width','Height')]==[i,3,d.name,1655,1170],'页序、图幅或图签错误')
        index=build(ref,load(d/'zip.enet'),read_bom(d/'zip.tsv'),{'state':{'parts':parts}})
        require(warnings(r)==warnings(pages[0]),'不同活动页导出的整卷 DRC 记录不同')
        require(all(v['type']=='warn' and v['rule'] in ('SHOWDANDLING','ATTRMATCHCODE') for v in r['violations']),'需复核新的规则错误')
        proof=load(d/'proof.json')
        require(all(proof[k]==[]for k in ('overlap','missing','absent')),'打印检查失败')
    idx=pages[0];state=idx['state']
    require(not any(state[k] for k in ('parts','flags','wires','dividers')) and not inspect(idx),'索引页出现电气图元或重叠')
    labels=Counter((q['x'],q['y'],q['text'],q['size'],q['bold']) for q in state['texts'])
    require(labels==Counter((x,y,t,size,bold)for x,y,t,size,_,bold in match_signature(legend(rows),state['texts'])),'索引图元不符')
    allw=[];ports={}
    for d,r in zip(inputs,pages[1:]):
        prev=load(d/'zip.json')['state'];s=r['state']
        for key in ('parts','flags','wires','attrs','texts','dividers'):
            require(unique((q['id'],q) for q in s[key])==unique((q['id'],q) for q in prev[key]),str(d)+' 图元变化 '+key)
        require(not check_legend(r,load(d/'plan.json'),load(d/'input.json')['chip'])[1],'图面接触')
        refs={p['ref']for p in s['parts']}
        subset={k:v for k,v in index.items() if v['ref'] in refs}
        allw.extend(wire_map(subset,r))
        channels(subset,r,load(d/'paths.json'),load(d/'ports.json'))
        for f in s['flags']:
            if f['kind']!='offPageConnector':continue
            require(f['net'] not in ports,'两页有同名信号，须先核对是否有意互连')
            ports[f['net']]=(f['x'],f['y'],f['symbol']['name'].split('-')[-1])
    require(ports==unique((q['net'],(q['x'],q['y'],q['direction']))for q in rows),'索引位置或方向不符')
    sheetports={}
    for r in pages[1:]:
        sheetports[r['state']['page']]=trace_warnings({'wireGroups':allw},{'state':r['state'],'violations':[
            w for w in r['violations'] if w['rule']=='SHOWDANDLING' and all(p['sheet']==r['state']['page'] for p in w['primitives'])]})
    warnings_by_id=unique((k,v)for g in sheetports.values() for k,v in g.items())
    rules=Counter(w['rule']for w in idx['violations'])
    require(len(warnings_by_id)==rules['SHOWDANDLING'],'悬空记录无法定位')
    return dict(parts=len(parts),pins=len(index),ports=len(ports),peers=sum(len(q['remote'])for q in rows),
                rules=dict(rules),endpoints=warnings_by_id,passed=all(q['passed']for q in pages))
