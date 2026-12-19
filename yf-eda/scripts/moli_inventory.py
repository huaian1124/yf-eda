"""按原理图和页 ID 盘点本地嘉立创归档，输出身份与端点的复核线索。只读。"""
import argparse, io, json, zipfile
from pathlib import Path
from moli_vendor import sch_pages as origin
from check import load,unique
from pinbook import require

LIMIT=256*1024*1024

def read_documents(path):
    """支持原理图归档和单一 epru 流。不落盘解压，不加载附件代码。"""
    path=Path(path)
    if path.suffix.lower()=='.epru':
        require(path.stat().st_size<=LIMIT,'输入过大')
        with path.open('rb')as stream:return origin.read_stream(stream),None
    if path.suffix.lower()=='.eprj3':
        # 仅收集清单及其 sch 子树，不遍历 PCB、工程旁其他副本或用户目录。
        require(not path.is_symlink() and path.is_file(),'清单不应是链接')
        base=path.resolve().parent
        tree=base/'sch'
        require(tree.is_dir() and tree.resolve()==tree,'原理图目录不可用或已重定向')
        items=[path.resolve()]+[f for f in tree.rglob('*') if f.suffix.lower() in ('.esch2','.ecfg')]
        require(len(items)<=2048 and sum(f.stat().st_size for f in items)<=LIMIT,'工程过大')
        packet=io.BytesIO()
        with zipfile.ZipFile(packet,'w')as z:
            for f in items:
                require(f.is_file() and f.resolve()==f,'原理图文件存在链接')
                z.write(f,f.relative_to(base).as_posix())
        packet.seek(0)
        return read_packet(packet)
    return read_packet(path)

def read_packet(path):
    docs={};profile=None
    with zipfile.ZipFile(path)as archive:
        files=[f for f in archive.infolist() if not f.is_dir()]
        require(len(files)<=2048 and len({f.filename.casefold() for f in files})==len(files),'文件过多或重名')
        def members(ext):return [f for f in files if f.filename.lower().endswith(ext)]
        manifests=members('.eprj3');streams=members('.epru')
        require(len(manifests)+len(streams)==1,'请指定单个工程或提取唯一数据流')
        if streams:
            require(streams[0].file_size<=LIMIT,'流过大')
            with archive.open(streams[0])as stream:return origin.read_stream(stream),None
        cfg=manifests[0]
        selected=members('.ecfg')+members('.esch2')
        require(cfg.file_size<=8*1024*1024 and sum(f.file_size for f in selected)<=LIMIT,'工程过大')
        profile=json.loads(archive.read(cfg),object_pairs_hook=unique)['profile']
        prefix=cfg.filename.rpartition('/')[0]
        # .esch2 内每页均可携带嵌入库。限制对照到本工具实际解析的身份及分部字段。
        for f in selected:
            require(f.filename.startswith((prefix+'/' if prefix else '')+'sch/') and '..' not in Path(f.filename).parts,'图页不在本工程 sch 目录')
            raw=archive.read(f)
            batch=origin.read_stream(io.BytesIO(raw))
            for key,obj in batch.items():
                # 不同图页可复用完全相同的库定义。实际图页或不同定义不得相互覆盖。
                require(key not in docs or (key[0] in ('DEVICE','SYMBOL') and obj==docs[key]),'重复或冲突的文档 '+str(key))
                docs[key]=obj
            if f.filename.lower().endswith('.esch2'):
                headers=[]
                for line in raw.splitlines():
                    if not line.strip():continue
                    head,body=line.split(b'||',1)
                    if json.loads(head)['type']=='DOCHEAD':
                        h=json.loads(body.removesuffix(b'|'))
                        if h['docType']=='SCH_PAGE':headers.append(h)
                header,=headers
                uid=header['uuid'];record=profile['sheets'][uid];meta=origin.meta(docs['SCH_PAGE',uid])
                require(record['uuid']==uid and record['schematic_uuid']==meta['schematic'] and
                        record['title']==meta['title']==Path(f.filename).stem and record['zIndex']==meta['zIndex'] and
                        str(record['version'])==str(header['version']),'清单与图页身份、页序或版本不一致')
    require(set(profile['sheets'])=={k for t,k in docs if t=='SCH_PAGE'} and
            set(profile['schematics'])=={k for t,k in docs if t=='SCH'},'清单与文档集不同')
    for uid,sch in profile['schematics'].items():
        meta=origin.meta(docs['SCH',uid])
        require(meta.get('title')==sch['name'] and meta.get('board')==sch['board'],'原理图归属不一致')
    return docs,profile

def scan(path,enet=None):
    docs,profile=read_documents(path)
    # 本项目仅核对原理图。保留上游对分部和 UID 的判据，不用空 PCB 做比对。
    docs={k:v for k,v in docs.items() if k[0]!='PCB'}
    raw=origin.inventory(docs)
    require(raw['schematics'],'缺少原理图')
    require(not enet or len(raw['schematics'])==1,'多原理图须先限定 ENET 的板级范围')
    comps=unique((v['props']['Designator'],v)for v in load(enet)['components'].values()) if enet else {}
    reports=[]
    for sch in raw['schematics']:
        rows=[];issues=[];ports=[];pages=sch['pages']
        orders=[t['order']for t in pages]
        if None in orders or len(set(orders))!=len(orders):issues.append(dict(type='页序缺失或重复'))
        for pg in pages:
            uid=pg['page'];page=docs['SCH_PAGE',uid];attrs=origin.attrs(page)
            for cid,c in page.get('COMPONENT',{}).items():
                a=attrs[cid];ref=a.get('Designator')
                if not ref:
                    if a.get('Device') and a.get('Name') and a.get('Add into BOM')=='no':
                        # 非物料标记仅作候选。没有符号类型证据不能认定为跨页端口。
                        ports.append(dict(page=uid,id=cid,name=a['Name']))
                    continue
                did=a.get('Device')
                device=origin.meta(docs.get(('DEVICE',did),{})).get('attributes')or {}
                def field(k):
                    v=a.get(k)
                    return device.get(k) if v in (None,'') else v
                sym=field('Symbol');pid=c.get('partId')
                units=docs.get(('SYMBOL',sym),{}).get('PART',{})
                flags=[]
                if not did or ('DEVICE',did) not in docs:flags.append('缺少器件定义')
                if not pid or pid not in units:flags.append('分部无法对应')
                elif not (units[pid]or {}).get('title'):flags.append('分部名为空，核实原始 ID')
                entry=comps.get(ref);pr=entry['props'] if entry else {}
                if enet:
                    if not entry:flags.append('ENET 缺少位号')
                    else:
                        for k in ('Unique ID','Device','Footprint','Symbol','Add into BOM','Convert to PCB'):
                            if field(k)!=pr.get(k):flags.append(k+' 不同')
                            elif k in ('Device','Unique ID','Footprint','Symbol') and not field(k):
                                flags.append(k+' 缺失')
                row=dict(page=uid,order=pg['order'],id=cid,ref=ref,part=pid,uid=field('Unique ID'),device=did,
                         libraryUnits=len(units),symbol=sym,footprint=field('Footprint'),bom=field('Add into BOM'),
                         convert=field('Convert to PCB'),enetUid=pr.get('Unique ID'),flags=flags)
                rows.append(row)
        for ref,obj in sch['references_to_review'].items():
            flags=[q for q in obj['flags'] if q!='CHECK_PCB_MAPPING']
            if flags or len(obj['units'])>1:issues.append(dict(ref=ref,type='分部或身份复核',flags=flags))
        if enet:
            issues.extend(dict(ref=k,type='仅见于 ENET')for k in sorted(set(comps)-{v['ref']for v in rows}))
        locations={}
        for row in rows:locations.setdefault(row['ref'],[]).append(row['order'])
        cross=[]
        for name,mentions in sch['cross_page_names'].items():
            pins=sorted(ref+'.'+n for ref,v in comps.items()for n,p in v['pinInfoMap'].items()if p['net']==name)
            touched=sorted({orders[0] for k in pins if len(orders:=locations.get(k.rsplit('.',1)[0],[]))==1 and orders[0] is not None})
            cross.append(dict(net=name,sourcePages=sorted({x['order']for x in mentions},key=str),enetPages=touched,
                              endpoints=pins,status='多页端点已见' if len(touched)>=2 and set(touched)=={x['order'] for x in mentions} else '待核'))
        reports.append(dict(schema=sch['schematic'],board=sch['board'],pages=pages,units=rows,
                   distinct=sch['distinct_references'],uidConflicts=sch['uid_collisions'],issues=issues,
                   unnamed=sch['missing_designator_candidates'],markerHints=ports,cross=cross))
    return dict(schematics=reports,unassociated=raw['unassociated_pages'],format='eprj3' if profile else 'epru',
                pcb='未执行',write=False,limits='源文件属性仅作线索。同位号多分部不推定物料数量。跨页端点限定唯一位号和本次提供的 ENET。')

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('archive');ap.add_argument('--enet')
    a=ap.parse_args()
    print(json.dumps(scan(a.archive,a.enet),ensure_ascii=False,indent=2))
