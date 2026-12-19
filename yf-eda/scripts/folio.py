"""从已核验的单页副本组卷。只接受同一板卡的单页模板，显式传入允许共用的电源网。"""
import json,uuid,zipfile,tempfile
from pathlib import Path
from archive_names import archive_in
from check import load,unique,normalized,compare
from pinbook import require
from seed import dump
from collect import unpack,session,capture
from crosspage import verify

def zone(x,y):
    return 'ABCD'[int((1160-y)*4/1150)]+str(1+int((x-10)*6/1635))

def order(rows):
    return sorted(rows,key=lambda r:(r['origin']['page'],r['x']>825,-r['y'],r['x']))

def legend(rows):
    # shortcut: 这套 A3 索引限定两张功能页，增加第三张功能页时重算分栏。
    pages=sorted({r['origin']['page'] for r in rows})
    require(len(pages)==2,'索引适用于两张功能页')
    rows=order(rows)
    for r in rows:verify(r)
    a,b=([r for r in rows if r['origin']['page']==p] for p in pages)
    mid=sum(r['x']<=825 for r in a)
    require(max(mid,len(b))<=21,'目录过长，请分页')
    ink='#15384D';teal='#006962';gray='#425C71';hot='#8E431B'
    out=[]
    def text(x,y,t,size=13,color=ink,bold=False):
        out.append((x,y,t,size,color,bold))
    text(46,1113,'跨页信号索引     /     BeagleBone AI-64  ·  B1',24,ink,True)
    text(1150,1113,f'{len(rows)} 个端口     /     原稿页码双向核对',15,teal,True)
    text(1484,1113,'yf-eda',16,ink,True)
    for col,group in enumerate([a[:mid],a[mid:],b]):
        x=46+col*528
        text(x,1037,['02     M.2   /   左侧接口','02     M.2   /   右侧控制与转换','03     eMMC   /   数据与复位'][col],18,teal,True)
        for u,t in zip([0,65,295,396,467],['原页','跨页网络','首脚','方向','区']):
            text(x+u,990,t,13,gray,True)
        for j,r in enumerate(group):
            y=950-j*32
            targets=[str(q['page'])for q in r['remote']]
            text(x,y,targets[0] if len(targets)==1 else '多页 *',14,hot,True)
            text(x+65,y,r['net'],13,ink,j%2==0)
            text(x+295,y,r['path'][0],13)
            text(x+396,y,{'BI':'双向','In':'输入','Out':'输出'}[r['direction']],12,gray)
            text(x+467,y,zone(r['x'],r['y']),13,teal,True)
    text(1102,465,'*    RESETSTATz',16,hot,True)
    text(1102,427,'原稿 10、21 页写作 RESETSTATZ，',14)
    text(1102,397,'20、25、28 页写作 RESETSTATz。',14)
    text(1102,355,'按页码互引核对，保留图中原名。',13,gray)
    text(46,215,'阅读顺序',16,teal,True)
    text(46,170,'02 页取自原稿第 23 页，03 页取自第 28 页。原页列指向对端原稿页，区号按本图册的端口坐标计算。',14)
    text(46,133,'首脚为本页信号首先到达的器件脚。跨过串件或缓冲器时请继续按后段网络追线。方向以本页端口为准。',14)
    text(46,68,'BeagleBoard.org    /    CC BY 4.0      ·      仅收录两张接口页，外部电路见原稿。',12,gray)
    return out

def parse(src):
    head,sep,tail=src.rpartition('{"type":"DOCHEAD"')
    require(sep,'缺少图页')
    rows=[]
    for line in (sep+tail).splitlines():
        h,v=line.split('||',1)
        rows.append((json.loads(h),json.loads(v.removesuffix('|'))))
    require(rows[0][1]['docType']=='SCH_PAGE' and rows[1][0]['type']=='META','图页格式不符')
    return head,rows

def encode(prefix,rows):
    def fmt(v):return json.dumps(v,ensure_ascii=False,separators=(',',':'))
    return prefix+'|\n'.join(fmt(h)+'||'+fmt(v) for h,v in rows)

def make_page(src,sch,title,no,items=None):
    prefix,rows=parse(src);header=rows[0][1]
    rows[1][1].update(title=title,schematic=sch,zIndex=no)
    frame=rows[2][0]['id']
    if items:
        header['uuid']=uuid.uuid4().hex[:16]
        template=next(v for h,v in rows if h['type']=='TEXT')
        rows=rows[:3]+[(h,v) for h,v in rows[3:] if h['type']=='ATTR' and v.get('parentId')==frame]
        for i,(x,y,t,size,c,bold) in enumerate(items):
            rows.append((dict(type='TEXT',ticket=500+i,id=uuid.uuid4().hex[:16]),
                         dict(template,x=x,y=y,value=t,fontSize=size,fontWeight=bold,color=c,fillColor=c,zIndex=50+i)))
    for h,v in rows:
        if h['type']=='ATTR' and v.get('parentId')==frame:
            v['value']={'@Page Name':title,'@Page Count':'3','@Page No':str(no),'Version':'1.0 RC4'}.get(v['key'],v['value'])
    return header['uuid'],encode(prefix,rows)

def combine(inputs,rails):
    pins={};seen=set();refs=set()
    for f in inputs:
        ref=load(f/'pins.json')
        compare(ref,load(f/'zip.enet'))
        names={k.split('.')[0]for k in ref}
        require(not names&refs,'跨页位号冲突')
        nets=set(ref.values())-{''}
        require(not (seen & nets)-set(rails),'未批准的同名网络 '+str((seen&nets)-set(rails)))
        seen.update(nets);refs.update(names);pins.update(ref)
    return pins

def assemble(inputs,rows,rails,out):
    require(not out.exists() and len(inputs)==2,'请提供两个输入及新目录')
    pins=combine(inputs,rails)
    planned=legend(rows)
    out.mkdir(parents=True)
    name='yf-eda-Interfaces'
    with tempfile.TemporaryDirectory() as t:
        temp=Path(t);docs=[]
        for i,f in enumerate(inputs):
            root=temp/str(i);root.mkdir()
            file,pid,sch,_=unpack(archive_in(f),root)
            meta=load(file);entry=meta['profile']['sheets'][pid]
            docs.append((entry,next(root.rglob('*.esch2')).read_text('utf8')))
            if not i:project=file;book=meta;folder=next(root.rglob('*.esch2')).parent
        book['name']=name
        schema,=book['profile']['schematics']
        sheets=book['profile']['sheets']={}
        for i,(title,(entry,src)) in enumerate(zip(['01-Index','02-M2','03-eMMC'],[docs[0],*docs]),1):
            pid,page=make_page(src,schema,title,i,planned if i==1 else None)
            require(pid not in sheets,'图页标识重复')
            sheets[pid]=dict(entry,uuid=pid,title=title,schematic_uuid=schema,zIndex=i)
            (folder/(title+'.esch2')).write_text(page,encoding='utf8')
        # 仅打包新图页，保留种子文件原样。
        with zipfile.ZipFile(out/(name+'.zip'),'x',zipfile.ZIP_DEFLATED)as z:
            z.writestr(name+'/'+name+'.eprj3',json.dumps(book,ensure_ascii=False))
            for f in project.parent.rglob('*'):
                if f.is_file() and f.suffix in ('.ecfg','.epcb2','.epan2','.esch2'):
                    if f.suffix=='.esch2' and f.stem not in {q['title']for q in sheets.values()}:continue
                    z.write(f,name+'/'+f.relative_to(project.parent).as_posix())
    dump(out/'pins.json',pins);dump(out/'labels.json',planned)

def reopen(out,dest):
    require(not dest.exists(),'回读目录已存在')
    with tempfile.TemporaryDirectory() as t:
        with zipfile.ZipFile(archive_in(out))as z:
            require(len(z.infolist())==7 and sum(f.file_size for f in z.infolist())<256*1024**2,'归档异常')
            for f in z.infolist():
                p=Path(f.filename)
                require(not p.is_absolute() and '..' not in p.parts and ':' not in f.filename
                        and p.suffix in {'.eprj3','.esch2','.ecfg','.epcb2','.epan2'},'归档路径错误')
            z.extractall(t)
        file,=Path(t).rglob('*.eprj3')
        for pid,entry in load(file)['profile']['sheets'].items():
            with session(file,pid,book=True) as invoke:
                folder=dest/entry['title']
                r=capture(invoke,folder,sheet=entry['title'])
                print(folder,len(r['state']['texts']),len(r['state']['parts']),len(r['violations']),len(load(folder/'zip.enet')['components']),flush=True)
