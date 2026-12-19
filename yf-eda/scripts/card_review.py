"""按功能而非网名对齐多块板，保留每块板的实际端点和原稿标注。"""
from pathlib import Path
from archive_names import archive_in
import base64,json,csv,sys
from check import load
from microsd import analyze
from candidates import grade
from pinbook import require,run
from sheet import render

def matrix(folder):
    m=grade(folder)
    require(m['eligible'],'需先解决图面或规则异常')
    d=load(folder/'input.json')
    rows,caps=analyze(d);grid=[]
    state=load(folder/'zip.json')['state']
    xy={q['ref']+'.'+p['number']:p['y']for q in state['parts']for p in q['pins']}
    for r in rows:
        def label(kind):
            if kind not in r:return '直连' if kind=='series' else '—'
            k,no,net=r[kind]
            if d['parts'][k]['code']=='C192933':
                return f"{k} · R{min(int(no),9-int(no))}  100k / {net}"
            return k+'  '+d['parts'][k]['caption']+('  /  '+net if kind=='pull' else '')
        pin=d['chip']+'.'+d['roles'][r['pin']]
        grid.append(dict(role=r['role'],pin=pin,net=r['port'],host=d.get('hosts',{}).get(r['port'],''),end=r['net'] if not r['net'].startswith('$') else '局部网',y=xy[pin],series=label('series'),
                    pull=label('pull'),shunt=label('shunt'),direction=d['directions'][r['port']]))
    path=d['supply']
    feed=[k for k in d['parts']if k.startswith('L')and d['pins'][k+'.2']==path]
    if feed:
        bead,=feed
        path=d['pins'][bead+'.1']+' → '+bead+' → '+('卡座' if path.startswith('$')else path)
    return dict(title=d['source'],chip=d['chip'],ref=d['title'],supply=path,notes=d['note'],
                ground=d['ground'],rows=grid,bypass=[k+' '+d['parts'][k]['caption']for k,t in caps],
                pins=m['pins'],parts=m['parts'],warnings=m['drc'])

def publish(pairs,out):
    import pymupdf as pdf
    def uri(p,mime):
        return 'data:'+mime+';base64,'+base64.b64encode(p.read_bytes()).decode()
    require(not out.exists(),'输出目录须为空且不存在')
    out.mkdir(parents=True)
    items=[];atlas=pdf.open();toc=[]
    import shutil
    for folder,original in pairs:
        item=matrix(folder)
        n=len(items)+1
        name='P%02d'%n
        with pdf.open(folder/'sheet.pdf') as src:atlas.insert_pdf(src)
        toc.append([1,item['title'],n])
        (out/(name+'-核对.html')).write_text(render(run(folder,'zip'),item['title']),'utf8')
        archive=archive_in(folder)
        shutil.copyfile(archive,out/(name+'-原生工程.zip'))
        item.update(key=name,svg=uri(folder/'print.svg','image/svg+xml'),before=uri(original,'image/png'))
        items.append(item)
    atlas.set_toc(toc);atlas.save(out/'yf-eda-microSD.pdf',garbage=4,deflate=True);atlas.close()
    with (out/'逐行差异.csv').open('w',encoding='utf-8-sig',newline='')as f:
        w=csv.writer(f);w.writerow(['功能','原稿','上游网络','卡端网络','方向','串联','上拉及电源','对地支路','卡座脚','主控球位','卡供电'])
        for rows in zip(*(d['rows']for d in items),strict=True):
            require(len({r['role']for r in rows})==1,'行功能不一致')
            for d,r in zip(items,rows):
                w.writerow([r['role'],d['title'],r['net'],r['end'],r['direction'],r['series'],r['pull'],r['shunt'],r['pin'],r['host'],d['supply']])
    tpl=(Path(__file__).resolve().parent.parent/'references/microsd.html').read_text('utf-8-sig')
    (out/'yf-eda-三板对照.html').write_text(tpl.replace('__BOARDS__',json.dumps(items,ensure_ascii=False).replace('<','\\u003c')),'utf8')

if __name__=='__main__':
    args=list(map(Path,sys.argv[1:]))
    if len(args)<5 or len(args)%2==0:sys.exit('用法 card_review.py 新目录 回读目录1 原稿1.png 回读目录2 原稿2.png ...')
    publish(list(zip(args[1::2],args[2::2])),args[0])
