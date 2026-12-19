"""在系统库种子的隔离副本绘制，关闭后打包并再开一次取证。"""
import json,sys,tempfile,time
from pathlib import Path
from collect import session,unpack,capture,collect
from seed import pack,read_js,LIB,dump
from pinbook import require,load,unique
from reshape import arrange
from buslayout import compute,compile_geometry

OPC={'In':'bed46b7cdddf4defa46951916dc9c79a','Out':'22970181b9784aec90f48431d44fe574','BI':'70a6d6e07799410ea05c3fa9610272d9'}

def prepare_flags(plan):
    for f in plan['flags']:
        if 'direction' in f:
            di=f['direction']
            f.update(uuid=OPC[di],libraryUuid=LIB,rotation=0 if (f['side']=='LEFT')==(di=='In') else 180)

def draw(case,mode,dest):
    require(not dest.exists(),'请用新目录，保留旧版证据')
    d=load(case/'input.json')
    design=compute(d,mode)
    prepare_flags(design)
    compile_geometry(d,design)
    name='yf-eda-'+d['chip']+'-'+mode
    with tempfile.TemporaryDirectory(prefix='yf_eda_bus_')as temp:
        f,page,*_=unpack(case/'seed.zip',Path(temp))
        require(f.parent!=Path(temp),'ZIP 中缺工程目录')
        folder=f.parent.rename(Path(temp)/name)
        src=folder/f.name
        p=load(src);p['name']=name
        file=src.rename(folder/(name+'.eprj3'));dump(file,p)
        arrange(folder,d,design)
        with session(file,page) as invoke:
            before=invoke(read_js()+'return await read()')
            actual=unique((c['ref']+'.'+q['number'],(q['x'],q['y'])) for c in before['parts'] for q in c['pins'])
            paths,metrics=compile_geometry(d,design,actual)
            print(name,'引脚与图面位置',len(actual),flush=True)
            parts={k:{n:p[n] for n in ('code','caption','fit')}for k,p in d['parts'].items()}
            nc={}
            for key,net in d['pins'].items():
                if not net:
                    ref,no=key.rsplit('.',1)
                    nc.setdefault(ref,[]).append(no)
            ok=invoke(read_js()+Path(__file__).with_name('draw_bus.js').read_text('utf-8-sig'),
                      chip=d['chip'],parts=parts,nc=nc,routes=paths,**{k:design[k] for k in ['flags','attrs','polys','texts']})
            require(ok,'保存失败')
            time.sleep(.7)
            r=capture(invoke,dest/'before')
        pack(folder,dest/(name+'.zip'))
    dump(dest/'input.json',d);dump(dest/'plan.json',design)
    dump(dest/'pins.json',d['pins']);dump(dest/'paths.json',design['tracks'])
    dump(dest/'ports.json',unique((v['net'],[v['direction'],v['rotation']]) for v in design['flags'] if 'direction' in v))
    collect(dest/(name+'.zip'),dest/'reopen')
    z=load(dest/'reopen/zip.json')
    require(z['state']['page']==page,'重开图页异常')
    for field in ['parts','attrs','wires','flags','texts','dividers']:
        require(unique((v['id'],v) for v in r['state'][field])==unique((v['id'],v) for v in z['state'][field]),'重开出现差异 '+field)
    for f in (dest/'reopen').glob('zip.*'): (dest/f.name).write_bytes(f.read_bytes())
    print(name,'归档重开一致',flush=True)
if __name__=='__main__':
    if len(sys.argv)!=4:sys.exit('用法 draw_bus.py 种子目录 A或B或C 新输出目录')
    draw(Path(sys.argv[1]),sys.argv[2],Path(sys.argv[3]))
