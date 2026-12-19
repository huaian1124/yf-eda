"""核对归档页、原生回读与整卷网表。只生成复核证据，不按 UID 推断物理位号。"""
from collections import defaultdict
from pathlib import Path
import argparse,json
from check import load,unique,compare
from pinbook import require
from moli_inventory import scan


def reconcile(archive, pairs, reference=None):
    """每个活动页提供一份快照与整卷 ENET，按页和图元关联实例。"""
    require(pairs,'缺少页快照和 ENET')
    report=scan(archive,pairs[0][1])
    require(not report['unassociated'],'存在未关联页')
    require(len(report['schematics'])==1,'需指定单一原理图')
    sch,=report['schematics']
    pages=unique((p['page'],p) for p in sch['pages'])
    units=unique(((r['page'],r['id']),r) for r in sch['units'])
    require(units,'没有带位号的图元')
    ordered=defaultdict(list)
    for r in units.values():ordered[r['ref']].append(r)
    captures=unique((s['state']['page'],(s,load(enet))) for snap,enet in pairs for s in [load(snap)])
    require(pages.keys()==captures.keys(),'图页遗漏或归属错误')
    physical={};seen=set();all_pins=set();total=0
    pin_pages=defaultdict(set)
    for pid,(s,enet) in captures.items():
        require(not s.get('embedded'),'存在未支持的嵌入图元')
        comps=unique((v['props']['Designator'],v)for v in enet['components'].values())
        require(ordered.keys()==comps.keys(),'网表与原图位号集合不同')
        if reference is not None:compare(reference,enet)
        if physical:
            require(physical==comps,'不同图页导出的整卷器件记录存在差异')
        else:physical=comps
        for part in s['state']['parts']:
            key=(pid,part['id'])
            require(key in units and key not in seen,'缺失或重复图元 '+part['id'])
            seen.add(key);row=units[key];ref=row['ref']
            require(part['ref']==ref,'同一页图元位号变化 '+ref)
            comp=comps[ref];props=comp['props']
            for field in ('symbol','device','footprint'):
                require(row[field] and row[field]==part[field]['uuid']==props[field.title()],ref+' 身份不符 '+field)
            require(row['bom']==props['Add into BOM']==('yes' if part['bom'] else 'no'),ref+' 装配状态不符')
            require(part['supplier']==props.get('Supplier Part') and part['mpn']==props.get('Manufacturer Part'),ref+' 料号或型号不符')
            pins=unique((p['number'],p)for p in part['pins'])
            for number,p in pins.items():
                e=comp['pinInfoMap'][number]
                require(e['number']==number and e['name']==p['name'] and (e['net']=='')==p['nc'],ref+'.'+number+' 端点不符')
                if (ref,number) in all_pins:row['flags'].append('跨分部共享脚需复核 '+number)
                all_pins.add((ref,number))
                pin_pages[(ref,number)].add(row['order'])
            row['pinNumbers']=sorted(pins)
            row['readbackPart']='未采集'
            sub=part.get('sub') or s['state'].get('partNames',{}).get(part['id'])
            if sub:
                require(row['part']==sub,ref+' 分部身份不符')
                row['readbackPart']=sub
            require(pins,ref+' 缺少回读引脚')
            total+=len(pins)
    require(seen==units.keys(),'快照未覆盖全部源图元')
    require(all_pins=={(ref,n) for ref,c in physical.items()for n in c['pinInfoMap']},'整卷网表存在未覆盖引脚')
    # 对多分部器件，只有各页实际观察到的脚号可用来把整卷端点归回图页。
    for net in sch['cross']:
        targets=set()
        for pin in net['endpoints']:
            targets.update(pin_pages[tuple(pin.rsplit('.',1))])
        net['enetPages']=sorted(targets,key=str)
        net['status']='多页端点已见' if None not in targets and len(targets)>=2 and targets==set(net['sourcePages']) else '待核'
    enet_ids=defaultdict(list)
    for ref,c in physical.items():enet_ids[c['props'].get('Unique ID') or ''].append(ref)
    duplicate={k:v for k,v in enet_ids.items()if not k or len(v)>1}
    unresolved=any(q.get('flags',True) for q in sch['issues'])
    unresolved=unresolved or any(q['status']=='待核' for q in sch['cross'])
    report['identity']=dict(pages=len(pages),instances=len(seen),references=len(physical),pins=len(all_pins),
        pinOccurrences=total,sourceCollisions=len(sch['uidConflicts']),enetCollisions=duplicate,
        uidChanges=[r['ref']for r in units.values() if r['uid']!=r['enetUid']],
        multiPart=[k for k,v in ordered.items()if len(v)>1],
        independentPins=reference is not None,
        missingReadbackParts=sum(r['readbackPart']=='未采集' for r in units.values()),
        decision='保留原图，人工复核' if duplicate or unresolved or sch['unnamed'] or any(
            r['flags'] or r['readbackPart']=='未采集' for r in units.values()) else '身份字段一致')
    report['limits']='按页与图元关联快照，仅用已观察脚号归属网络。多分部同脚须复核。身份字段相符不代表实物或 ERC 通过。'
    return report


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('archive',type=Path)
    cli.add_argument('--page',action='append',nargs=2,required=True,metavar=('SNAPSHOT','ENET'))
    cli.add_argument('--pins',type=Path)
    args=cli.parse_args()
    print(json.dumps(reconcile(args.archive,args.page,load(args.pins)if args.pins else None),ensure_ascii=False,indent=2))
