"""把已验收的两页接口组为原生卷，并重新打开逐页验证。"""
from pathlib import Path
from archive_names import archive_in
import sys,shutil
from crosspage import extract
from folio import assemble,reopen
from outline import outline
from audit_book import audit
from identity import reconcile
from seed import dump
from check import load
from pinbook import require

def create(src,m2,em,groups,out):
    from print_bus import render,sync_playwright
    from folio_print import review
    require(not out.exists(),'请使用新的输出目录')
    inputs=[m2,em]
    require([load(f/'input.json')['chip'] for f in inputs]==['J4','U26'],'样本模板的主器件不符')
    spec=dict(pages={str(m2):23,str(em):28},aliases={'RESETSTATz':['RESETSTATZ']})
    rails=['GND','VSYS_IO_1V8','VSYS_IO_3V3']
    plan=outline(src,load(groups));idx=extract(src,spec)
    require(idx['sha256']=='e7e3b6821f0f4bedf9adf155679488733dfb3cb9d4e3ce72d0267f2e0f354253','原稿发生变化，须重新核准页号及别名')
    book=out/'原生工程'
    assemble(inputs,idx['rows'],rails,book)
    dump(out/'索引.json',idx);dump(out/'阅读顺序.json',plan)
    shutil.copyfile(src,out/'AI64-B1.pdf')
    reopen(book,book/'回读')
    with sync_playwright() as pw,pw.chromium.launch(channel='chrome',headless=True)as browser:
        p=browser.new_page(offline=True)
        for d in sorted((book/'回读').iterdir()):
            dump(d/'input.json',dict(parts=[q['ref'] for q in load(d/'zip.json')['state']['parts']]))
            render(p,d)
    result=audit(book,inputs,idx['rows'],rails)
    dump(out/'验收.json',result)
    # 保留原验收接口，另报源图与整卷 ENET 的身份差异，不修改或合并器件。
    pairs=[(d/'zip.json',d/'zip.enet')for d in sorted((book/'回读').iterdir())]
    evidence=reconcile(archive_in(book),pairs,load(book/'pins.json'))
    print('跨页身份',evidence['identity']['decision'])
    dump(out/'分部与跨页身份.json',evidence)
    for sheet in evidence['schematics']:
        if sheet['issues'] or any(q['flags']for q in sheet['units']):
            print('存在待核的分部或身份差异，详见分部与跨页身份.json')
    review(book,idx,src,plan,out)
    print('已核对',result['pins'],'脚，原生规则记录',result['rules'])
if __name__=='__main__':
    if len(sys.argv)!=6:sys.exit('用法 plan_book.py 原稿.pdf M2回读目录 eMMC回读目录 分组.json 新目录')
    create(*map(Path,sys.argv[1:]))
