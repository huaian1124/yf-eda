"""电源图的可追线审图与网表证据。仅使用重开后的实际图元。"""
from pathlib import Path
from archive_names import archive_in
import base64,csv,json,sys,shutil
from check import load
from pinbook import run,require
from sheet import render
from audit_bus import audit
from power import branches

def describe(d):
    if d['topology']=='railbank':
        for b in branches(d):
            k=b['bead'];caps=b['caps']
            yield dict(title=b['net'],sub=k+'  ·  '+str(len(caps))+' 只电容',path=b['source']+'   →   '+k+'   →   '+b['net'],
                detail='U19T 球位　'+'、'.join(b['balls']),refs=[k,*caps],nets=[b['net']])
        return
    pins=d['pins'];sw=d['chip']
    for k in [sw,*d['ldos']]:
        vin=pins[k+'.1'];vout=pins[k+('.7' if k==sw else '.9')]
        nets=[vout,pins[k+'.3'],pins[k+'.6']] if k==sw else [vout,pins[k+'.3'],pins[k+'.5'],pins[k+'.7'],pins[k+'.8']]
        refs=[k]+[r for l,v in d['bypass'].items()if l.split('.')[0]==k for r in v]
        refs.extend(r for r in d['parts']if r.startswith(('C','R'))and r not in refs and any(pins[r+'.'+n]in nets[1:] for n in ['1','2']))
        feeds=[r for r in d['parts']if r.startswith('FL') and pins[r+'.2']==vin]
        detail='原稿另标 '+d['alias'][vout]+'。保留同一导线，两种名称见图页。' if k==sw else '使能上拉取自 '+pins[sw+'.7']+'，偏置供电取自 '+pins[k+'.4']+'。'
        if feeds:
            active,=[r for r in feeds if d['parts'][r]['fit']]
            spare,=[r for r in feeds if not d['parts'][r]['fit']]
            vin=pins[active+'.1']+'   →   '+active+'   →   '+vin
            detail+=spare+' 未装，'+pins[spare+'.1']+' 为备选输入。'
            refs.extend(feeds);nets.append(pins[active+'.2'])
        yield dict(title=k+'   /   '+vout,sub=d['parts'][k]['query'],path=vin+'   →   '+k+'   →   '+vout,detail=detail,refs=refs,nets=nets)

def publish(folders,out):
    import pymupdf as pdf
    require(not out.exists(),'请使用新目录')
    out.mkdir(parents=True)
    data=[];report=[];checks=[];warnings=[];doc=pdf.open()
    for i,f in enumerate(folders,1):
        result=audit(f);proof=load(f/'proof.json')
        require(result['eligible'] and not any(proof[k] for k in ('overlap','missing','absent')),'图纸尚未通过版面核对')
        power=load(f/'input.json')
        d=run(f,'zip')
        page=load(f/'zip.json');state=page['state'];ports={p['id']:p['ref'] for p in state['parts']}
        label='稳压与开关' if power['topology']=='supply' else '滤波与去耦'
        prefix=f'P{i:02}'
        for j,w in enumerate(page['violations'],1):
            for p in w['primitives']:
                warnings.append([label,j,w['rule'],ports.get(p['primitiveId'],p['name'])])
        archive=archive_in(f)
        shutil.copyfile(archive,out/(prefix+'.zip'))
        (out/(prefix+'.html')).write_text(render(d,label),'utf8')
        with pdf.open(f/'sheet.pdf')as src:doc.insert_pdf(src)
        svg='data:image/svg+xml;base64,'+base64.b64encode((f/'print.svg').read_bytes()).decode()
        groups=[]
        for item in describe(power):
            refs=item['refs'];info=power['parts']
            parts=[k+'  '+info[k]['caption']for k in refs]
            off=[k for k in refs if not info[k]['fit']]
            wires=[z['line']for z in d['wireGroups']if z['net']in item['nets'] and any(k.split('.')[0] in refs for k in z['keys'])]
            require(wires,'找不到实接导线')
            centers=[p['y']for p in state['parts']if p['ref'] in refs]
            report.append([label,item['title'],item['path'],item['detail'],' / '.join(parts),' '.join(off)])
            item.update(parts=parts,off=off,wires=wires,center=round((max(centers)+min(centers))/2))
            groups.append(item)
        require(sorted(k for q in groups for k in q['refs'])==sorted(power['parts']),'分组覆盖不完整')
        for key,p in d['pins'].items():
            checks.append([label,key,p['net'],p['name'],p['part'],p['code'],'装配' if p['bom'] else 'DNP'])
        data.append(dict(name=label,code=prefix,svg=svg,groups=groups,parts=result['parts'],pins=result['pins'],drc=result['drc']))
    doc.set_toc([[1,d['name'],i]for i,d in enumerate(data,1)])
    doc.save(out/'yf-eda-电源图册.pdf',garbage=4,deflate=True);doc.close()
    for name,columns,rows in [('供电支路','图纸 分组 路径 对照 器件 未装',report),('逐脚清单','图纸 引脚 网络 脚名 库型号 库编号 装配',checks),('规则记录','图纸 组号 规则 图元',warnings)]:
        with (out/(name+'.csv')).open('w',newline='',encoding='utf-8-sig')as fp:
            w=csv.writer(fp);w.writerow(columns.split());w.writerows(rows)
    tmpl=Path(__file__).resolve().parent.parent/'references/power.html'
    (out/'yf-eda-电源追线.html').write_text(tmpl.read_text('utf-8-sig').replace('__DATA__',json.dumps(data,ensure_ascii=False).replace('<','\\u003c')),'utf8')
if __name__=='__main__':
    if len(sys.argv)!=4:sys.exit('用法 power_review.py 稳压回读 滤波回读 新审图目录')
    publish([Path(a)for a in sys.argv[1:3]],Path(sys.argv[3]))
