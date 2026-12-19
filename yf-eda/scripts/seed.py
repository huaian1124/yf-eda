"""在全新本地空页中按立创料号核对库件，输出可复用的已放置种子工程。"""
import json,sys,tempfile,time,zipfile
from datetime import datetime
from pathlib import Path
from collections import Counter
from collect import session
from check import load
from pinbook import require,unique

HERE=Path(__file__).resolve().parent
LIB='0819f05c4eef4c71ace90d822a990e87'
def read_js():
    return (HERE/'read_page.js').read_text('utf-8-sig').split('const state=await read();')[0]

def dump(path, obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False)+'\n','utf8')

def pack(project,dest):
    files=[f for f in project.rglob('*') if f.is_file()]
    require(len(files)==5 and {p.suffix for p in files}=={'.eprj3','.esch2','.epcb2','.epan2','.ecfg'},'非标准单页目录')
    with zipfile.ZipFile(dest,'x',zipfile.ZIP_DEFLATED) as z:
        for p in files:z.write(p,p.relative_to(project.parent).as_posix())
    with zipfile.ZipFile(dest) as z:require(z.testzip() is None,'打包损坏')

def seed(design,dest):
    require(not dest.exists(),'输出目录已存在')
    parts=design['parts']
    require(parts and design['chip'] in parts and len(parts)<=80,'仅支持一页、一个主器件和少量外围')
    now=datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    with tempfile.TemporaryDirectory(prefix='yf_eda_seed_') as tmp:
        prj=Path(tmp)/'Seed'
        prj.mkdir();f=prj/'Seed.eprj3'
        dump(f,dict(name='Seed',format='folder',created_at=now,updated_at=now,ticket=1,g_ticket=1,boards=[],default_sheet='',pcb_count=0,
            profile={k:{} for k in 'boards schematics sheets pcbs panels blockSymbols simSchematics simulations'.split()},config={}))
        with session(f) as execute:
            def act(code,**kw):return execute(read_js()+code,**kw)
            require(act("""const z=value=>({showTitle:false,showValue:false,value});
            const s=await read();need(!s.parts.length&&!s.wires.length&&!s.flags.length,'非空白页');
            return await S.modifySchematicPageTitleBlock(true,{Size:z('A3'),'Page Size':z('A3'),Version:z('1.0 RC4'),Drawed:z('yf-eda')})"""),'幅面设置失败')
            time.sleep(2)
            require(act("""const id=(await C.getAll()).find(c=>c.getState_ComponentType()==='sheet').getState_PrimitiveId();
            const a=(await A.getAll()).find(a=>a.getState_Key()==='Size'&&a.getState_ParentPrimitiveId()===id);
            return !!(await A.modify(a.getState_PrimitiveId(),{value:'A3'}))"""),'图框设置失败')
            catalog={}
            for spec in parts.values():
                code=spec['code']
                if code in catalog:continue
                # 不能用模糊检索的排名代替料号、符号、焊盘三项校对。
                a=act("""const D=eda.lib_Device;
                const rows=await D.search(args.query,undefined,undefined,undefined,50,1);
                const h=rows.find(q=>q.supplierId===args.orderCode&&q.libraryUuid===args.lib);
                need(h,'未找到指定系统料号 '+args.orderCode);
                const [d,s,f]=await Promise.all([D.get(h.uuid,h.libraryUuid),eda.lib_Symbol.getGeometry(h.symbolUuid,h.libraryUuid),eda.lib_Footprint.getGeometry(h.footprintUuid,h.libraryUuid)]);
                need(d?.property?.supplierId===args.orderCode && s.uuid===d.association.symbolUuid && f.uuid===d.association.footprintUuid,'库件不匹配');
                return {uuid:h.uuid,mpn:d.property.manufacturerId,sub:d.subPartNames,pins:s.pins,pads:f.pads.map(p=>p.padNumber),symbol:s.uuid,footprint:f.uuid}""",
                     lib=LIB,orderCode=code,query=spec.get('query',code))
                require(len(a['sub'])==1 and a['pins'] and Counter(p['pinNumber'] for p in a['pins'])==Counter(a['pads']),code+' 多分部或焊盘不符')
                a['tips']=unique((p['pinNumber'],[p['x'],p['y']]) for p in a.pop('pins'))
                catalog[code]=a
                print('系统库',code,a['mpn'],len(a['tips']),flush=True)
            items=[]
            for i,(key,v) in enumerate(parts.items()):
                a=catalog[v['code']]
                require({key+'.'+n for n in a['tips']}=={p for p in design['pins'] if p.startswith(key+'.')},key+' 球位集合不符')
                v.update(tips=a['tips'],symbol=a['symbol'])
                items.append(dict(ref=key,code=v['code'],uuid=a['uuid'],caption=v['caption'],fit=v['fit'],sub=a['sub'][0],
                                  x=850 if i==0 else 120+155*(i%9),y=610 if i==0 else 965-87*(i//9)))
            for i in range(0,len(items),5):
                require(act("""const before=await read();need(before.parts.length===args.count&&!before.wires.length,'工程已变动');
                for(const p of args.items){
                 const v=await C.create({uuid:p.uuid,libraryUuid:args.lib},p.x,p.y,p.sub,0,false);
                 const c=await C.modify(v.getState_PrimitiveId(),{designator:p.ref,addIntoBom:p.fit,name:p.caption,rotation:0,mirror:false});
                 need(c?.getState_Designator()===p.ref&&c.getState_SupplierId()===p.code,'器件验证错误 '+p.ref);
                }return await eda.sch_Document.save()""",lib=LIB,items=items[i:i+5],count=i),'放置失败')
            s=act('return await read()')
            require(len(s['parts'])==len(parts) and {p['ref'] for p in s['parts']}==set(parts),'放置缺失')
        dest.mkdir(parents=True)
        pack(prj,dest/'seed.zip');dump(dest/'input.json',design);dump(dest/'catalog.json',catalog)
        print('种子已核验',len(parts),'件')
if __name__=='__main__':
    if len(sys.argv)!=3:sys.exit('用法  seed.py design.json 新目录')
    seed(load(sys.argv[1]),Path(sys.argv[2]))
