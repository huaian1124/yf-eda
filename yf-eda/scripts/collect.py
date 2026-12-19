"""在临时目录解包本地单页工程，仅对本次创建的隐藏会话做回读。"""
import json,os,sys,subprocess,time,zipfile,tempfile,shutil
from pathlib import Path
from check import load
from pinbook import require
def cli(*args):
    p=subprocess.run([shutil.which('lceda-pro') or 'lceda-pro',*args],capture_output=True,timeout=345,
                     creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    try:r=json.loads(p.stdout)
    except ValueError as exc:raise RuntimeError('客户端未返回有效 JSON') from exc
    require(r.get('ok') and p.returncode==0,str(r.get('error','命令失败'))[:500])
    return r['value']

def unpack(archive,root):
    reserved=getattr(os.path,'isreserved',lambda name:Path(name).is_reserved())
    with zipfile.ZipFile(archive) as z:
        files=[f for f in z.infolist() if not f.is_dir()]
        require(0<len(files)<=100 and sum(f.file_size for f in files)<256*1024*1024,'仅支持小型单页工程')
        for f in files:
            p=Path(f.filename)
            require(not p.is_absolute() and '..' not in p.parts and ':' not in f.filename
                    and (root/p).resolve().is_relative_to(root) and all(not a.endswith((' ','.')) and not reserved(a) for a in p.parts)
                    and p.suffix.lower() in {'.eprj3','.esch2','.ecfg','.epcb2','.epan2'},'工程路径或扩展名异常')
            (root/p).parent.mkdir(exist_ok=True,parents=True)
            with z.open(f) as src,(root/p).open('xb') as dst:shutil.copyfileobj(src,dst)
    f,=root.rglob('*.eprj3')
    sheet,=root.rglob('*.esch2')
    profile=load(f)['profile']
    page,=profile['sheets'].keys()
    require(sheet.is_relative_to(f.parent/'sch'),'图页不在工程目录中')
    return f,page,sheet.parent.name,sheet.stem

from contextlib import contextmanager

@contextmanager
def session(f,page=None,*,book=False):
    """只连接本次创建的本地隐藏会话，退出时只关闭该会话。"""
    f=f.resolve()
    require(f.suffix=='.eprj3' and f.is_file(),'本地工程缺失')
    previous={v['sessionId'] for v in cli('session','list')}
    opened=cli('open','--headless','--path',f.as_posix())
    sid=opened['sessionId']
    require(sid not in previous and opened['headless'] and Path(opened['path']).resolve()==f,'非新建副本')
    try:
        own,=[v for v in cli('session','list') if v['sessionId']==sid]
        require(own['status']=='alive' and own['origin']=='cli' and own['headless'] and Path(own['path']).resolve()==f,'会话目标不符')
        def invoke(*args):
            return cli('invoke','--session',str(sid),'--timeout','300000',*args)
        # 新空白工程由编辑器异步补建第一页，须等磁盘清单和活动页都就绪。
        for _ in range(32):
            sheets=load(f)['profile']['sheets']
            if not sheets:
                time.sleep(.4)
                continue
            require((book and page in sheets) or (not book and len(sheets)==1),'需要明确指定多页工程及页号')
            target=page if book else next(iter(sheets))
            info=invoke('--code',"""const p=await eda.dmt_Project.getCurrentProjectInfo();
                const a=await eda.dmt_Schematic.getAllSchematicsInfo();
                const b=a?.[0]?.page;
                const t=b?.find(v=>v.uuid===__CLI__.args.id);
                return p&&a?.length===1&&t?{project:p.uuid,page:t.uuid,sch:a[0].name,name:t.name,ids:b.map(v=>v.uuid)}:null""",
                '--args',json.dumps({'id':target}))
            if info and sorted(info.pop('ids'))==sorted(sheets):break
            time.sleep(.4)
        else:raise RuntimeError('工程图页未就绪')
        require(page in (None,info['page']),'页号不符')
        disk={q.resolve() for q in f.parent.rglob('*.esch2')}
        require(len(disk)==len(sheets) and (f.parent/'sch'/info['sch']/(info['name']+'.esch2')).resolve() in disk,'页名与磁盘不符')
        data=json.dumps(info,ensure_ascii=False)
        ready=invoke('--code',"""const id=__CLI__.args.page,E=eda.dmt_EditorControl;
             const t=await E.openDocument(id);
             return !!t && !!(await E.waitForDocumentReady(id,20000))""",'--args',data)
        require(ready,'原理图未就绪')
        # 图页标签就绪可能先于图签元数据。只重试只读查询。
        for _ in range(32):
            try:
                loaded=invoke('--code',"""const s=await eda.dmt_Schematic.getCurrentSchematicPageInfo();
                  return s?.uuid===__CLI__.args.page && !!s.titleBlockData?.Width?.value && !!s.titleBlockData?.Symbol?.value""",'--args',data)
                if loaded:break
            except ValueError as exc:
                if 'DOCUMENT_NOT_READY' not in str(exc) and 'Symbol' not in str(exc):raise
            time.sleep(.5)
        else:raise RuntimeError('图页或标题栏尚未就绪')
        def execute(code,**payload):
            require(not info.keys() & payload.keys(),'禁止覆盖会话身份')
            # 用文件传递 JSON 数据，避免 Windows 命令行长度限制。
            params=json.dumps(dict(info,**payload),ensure_ascii=False,allow_nan=False)
            with tempfile.TemporaryDirectory(prefix='yf_eda_task_') as job:
                path=Path(job)/'job.js'
                path.write_text('const task='+params+';\n'+code.replace('__CLI__.args','task'),'utf8')
                return invoke('--code-file',str(path))
        yield execute
    finally:
        closed=cli('session','close','--session',str(sid),'--destroy')
        require(closed['status']=='closed' and closed['sessionId']==sid,'隐藏会话未关闭')

def capture(execute,dest,*,sheet=None):
    # 跨进程传输只使用 ASCII，避免多字节汉字被分块解码为替换字符。
    code=Path(__file__).with_name('read_page.js').read_text('utf-8-sig')
    if sheet:
        code=code.replace('svg:await svg.text()', '''svg:await new Promise((ok,fail)=>{
           const reader=new FileReader();reader.onload=()=>ok(reader.result.split(',')[1]);
           reader.onerror=()=>fail(reader.error);reader.readAsDataURL(svg)})''')
    wrapper=r"""const result=await (async()=>{PAYLOAD})();
    return JSON.stringify(result).replace(/[^\x20-\x7e]/g,c=>'\\u'+c.charCodeAt(0).toString(16).padStart(4,'0'));"""
    encoded=execute(wrapper.replace('PAYLOAD',code))
    require(encoded.isascii(),'回读编码异常')
    r=json.loads(encoded)
    require('\\ufffd' not in encoded.lower(),'检测到替换字符，请核查原图中文字')
    require(not r['embedded'],'发现嵌入对象')
    if sheet:
        import io,base64
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(r['svg'],validate=True))) as z:
            member,=[f for f in z.infolist() if '-'+sheet+'_' in f.filename and f.filename.endswith('.svg')]
            require(member.file_size<32*1024**2,'图形过大')
            r['svg']=z.read(member).decode('utf8')
            require(chr(65533) not in r['svg'],'图形编码损坏')
    dest.mkdir(parents=True)
    for key,ext in [('netlist','enet'),('svg','svg'),('bom','tsv')]:
        (dest/('zip.'+ext)).write_bytes(r.pop(key).encode('utf8'))
    r['state'].pop('project',None)
    (dest/'zip.json').write_text(json.dumps(r,ensure_ascii=False,indent=1),'utf8')
    return r

def collect(archive,dest):
    require(not dest.exists(),'请指定新的输出目录，避免覆盖')
    with tempfile.TemporaryDirectory(prefix='yf_eda_') as tmp:
        f,page,sch,name=unpack(archive,Path(tmp).resolve())
        with session(f,page) as execute:
            r=capture(execute,dest)
            print(len(r['state']['parts']),'个器件，DRC',r['passed'],'，记录',len(r['violations']),'组')
if __name__=='__main__':
    if len(sys.argv)!=3:sys.exit('用法  collect.py 可信单页工程.zip 新输出目录')
    collect(Path(sys.argv[1]),Path(sys.argv[2]))
