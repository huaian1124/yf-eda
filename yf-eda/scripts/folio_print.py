"""由原生回读和原图坐标生成可跳转的核对图册。"""
import pymupdf as pdf
from pathlib import Path
import json,base64,csv,hashlib
from folio import zone,order
from archive_names import LEGACY
from check import load
def uri(data,mime='image/png'):
    return 'data:'+mime+';base64,'+base64.b64encode(data).decode()
def proof(src,q):
    pg=src[q['page']-1]
    a=pdf.Rect(q['rect'])
    mid=(a.tl+a.br)*.5
    x=max(0,min(pg.rect.width-154,mid.x-77));y=max(0,min(pg.rect.height-30,mid.y-15))
    clip=pdf.Rect(x,y,x+154,y+30)
    assert clip.contains(a)
    labels={w[4]for w in pg.get_text('words',clip=clip)}
    assert q['name'] in labels and '['+','.join(map(str,q['to']))+']' in labels
    png=pg.get_pixmap(matrix=pdf.Matrix(7,7),clip=clip).tobytes()
    return png,[(a.x0-x)/154,(a.y0-y)/30,(a.x1-x)/154,(a.y1-y)/30]
def link(pg,rect,no,top=0):
    pg.insert_link(dict(kind=pdf.LINK_GOTO,**{'from':rect},page=no,to=pdf.Point(0,top)))
def build(book,idx,original,dest):
    src=pdf.open(original)
    assert hashlib.sha256(Path(original).read_bytes()).hexdigest()==idx['sha256']
    sheets=sorted((book/'回读').glob('*'))
    rows=order(idx['rows'])
    document=pdf.open();svgs=[]
    for d in sheets:
        with pdf.open(d/'sheet.pdf') as p:document.insert_pdf(p)
        svgs.append(uri((d/'print.svg').read_bytes(),'image/svg+xml'))
    entries=[(row,target)for row in rows for target in row['remote']]
    for _ in entries[::8]:document.new_page(width=1191,height=842)
    ink=(.08,.21,.31);teal=(0,.39,.38)
    toc=[[1,'01  跨页信号索引',1],[1,'02  M.2 Key E',2],[1,'03  eMMC',3]]
    data=[];records=[]
    for i,(row,target) in enumerate(entries):
        page=3+i//8;pg=document[page];y=97+i%8*88
        orig=row['origin'];net=row['net'];local=1 if orig['page']==23 else 2
        flag=zone(row['x'],row['y']);pin=row['path'][0]
        if i%8==0:
            toc.append([1,'互引核对　%02d – %02d'%(i+1,min(i+8,len(entries))),page+1])
            pg.insert_text((34,40),'跨页互引核对',fontname='china-s',fontsize=22,color=ink)
            pg.insert_text((206,39),'BEAGLEBONE AI-64    /    B1',fontname='hebo',fontsize=14,color=teal)
            pg.insert_text((999,39),f'yf-eda    /    {page+1:02d}  of  {len(document):02d}',fontsize=12,color=ink)
            for x,t in [(34,'端口与首脚'),(280,'本端原稿'),(721,'对端原稿'),(1050,'返回索引')]:
                pg.insert_text((x,75),t,fontname='china-s',fontsize=13,color=teal)
            link(pg,pdf.Rect(1040,57,1140,81),0)
            pg.insert_text((34,818),'BeagleBoard.org   /   CC BY 4.0      |      Original schematic excerpts     ·     Click a signal to return to the interface sheet.',fontsize=10,color=ink)
        pg.draw_line((34,y-11),(1157,y-11),color=(.76,.83,.86),width=.55)
        pg.insert_text((34,y+16),f'{i+1:02d}   {net}',fontname='hebo',fontsize=12,color=ink)
        pg.insert_text((34,y+42),f'0{local+1}    /    {flag}    /    {pin}    /    {row["direction"]}',fontsize=11,color=teal)
        link(pg,pdf.Rect(32,y,266,y+57),local)
        item=dict(net=net,local=local,zone=flag,path=row['path'],direction=row['direction'],group=row['group'],x=row['x'],y=row['y'],evidence=[])
        for x,q in [(280,orig),(721,target)]:
            png,rect=proof(src,q)
            pg.insert_text((x,y+5),f'{q["page"]:02d}',fontname='hebo',fontsize=11,color=teal)
            destrect=pdf.Rect(x+31,y-5,x+431,y+73)
            pg.insert_image(destrect,stream=png)
            left,t,right,b=rect
            pos=pdf.Rect(destrect.x0+left*400,destrect.y0+t*78,destrect.x0+right*400,destrect.y0+b*78)
            pg.draw_rect(pos,color=(.87,.46,.03),fill=(1,.8,.1),fill_opacity=.16,width=.55)
            item['evidence'].append(dict(page=q['page'],name=q['name'],image=uri(png),rect=rect))
        if target==row['remote'][0]:
            home=document[0];drawing=document[local]
            box=home.search_for(net)[0]
            hit=drawing.search_for(net)[0]
            link(home,box+(-3,-4,147,4),local)
            link(home,pdf.Rect(box.x0-49,box.y0-4,box.x0-9,box.y1+4),page,y-45)
            link(drawing,hit+(-1,-1,1,1),page,y-45)
            data.append(item)
        else:data[-1]['evidence'].append(item['evidence'][1])
        records.append([net,local+1,flag,pin,row['direction'],orig['page'],target['page'],target['name'],'精确' if net==target['name'] else '大小写差异',' → '.join(row['path'])])
    for i in (1,2):
        p=document[i];link(p,(p.search_for('yf-eda') or p.search_for(LEGACY))[0],0)
    document.set_toc(toc)
    document.save(dest/'yf-eda-跨页图册.pdf',deflate=True,garbage=4)
    document.close();src.close()
    with (dest/'跨页索引.csv').open('w',encoding='utf-8-sig',newline='')as f:
        w=csv.writer(f);w.writerow(['网络','图册页','分区','首脚','方向','本端原页','对端原页','对端原文','拼写核对','本页器件脚']);w.writerows(records)
    return dict(images=svgs,rows=data)

def review(book,idx,original,plan,dest):
    data=build(book,idx,original,dest)
    data['plan']=plan
    sheets=sorted((book/'回读').glob('*'))
    states=[load(f/'zip.json')['state'] for f in sheets]
    for item in data['rows']:
        head,=[v for v in states[0]['texts']if v['text']==item['net']]
        p=states[item['local']]
        pins={q['ref']+'.'+v['number']:v for q in p['parts']for v in q['pins']}
        branch=item['group']=='控制' and len(item['path'])>1
        pts=[item['x']]+[pins[k]['x']for k in item['path']if pins[k]['y']==item['y']]
        assert len(pts)>=2
        lo,hi=min(pts),max(pts)
        if item['x']>825:hi+=175
        else:lo=max(16,lo-140)
        item.update(branch=branch,box=[head['x']-58,1170.5-head['y'],501,20],
                    trace=[lo+6,1173.5-item['y'],hi-lo+10,14])
    page=(Path(__file__).resolve().parent.parent/'references/跨页审图.html').read_text('utf-8-sig')
    (dest/'yf-eda-跨页追线.html').write_text(page.replace('__DATA__',json.dumps(data,ensure_ascii=False).replace('<','\\u003c')),'utf8')
