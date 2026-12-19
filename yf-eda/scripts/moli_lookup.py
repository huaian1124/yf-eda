"""检索经过归档的茉莉说明文档。仅输出资料片段，不运行示例。"""
from pathlib import Path
from zipfile import ZipFile
import argparse,hashlib,json
from pinbook import require

REF=Path(__file__).resolve().parent.parent/'references'
def search(query,limit=6,archive=None):
    query=query.strip().casefold()
    require(query and 1<=limit<=20,'需要关键词，条数限 1 至 20')
    path=Path(archive) if archive else REF/'moli-docs.zip'
    source=json.loads((REF/'moli-source.json').read_bytes())
    require(path.is_file(),'未安装可选文档。请用 --archive 指定茉莉原始 ZIP，见 references/茉莉融合.md')
    require(path.stat().st_size<32*1024*1024 and hashlib.sha256(path.read_bytes()).hexdigest() in
            (source['docs_sha256'],source['sha256']),'文档归档版本或校验值不符')
    results=[]
    with ZipFile(path) as z:
        for name in z.namelist():
            if not name.endswith('.md'):continue
            lines=z.read(name).decode('utf-8-sig').split('\n')
            hits=[i for i,v in enumerate(lines,1) if query in v.casefold()]
            if not hits and query not in name.casefold():continue
            i=hits[0] if hits else 1
            results.append(dict(path=name.removeprefix('茉莉skill/'),line=i,text=lines[i-1].strip()[:205]))
    results.sort(key=lambda r:(query not in r['path'].casefold(),r['path'].startswith('format/pcb'),len(r['path']),r['path']))
    return results[:limit]
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('query');p.add_argument('--limit',type=int,default=6)
    p.add_argument('--archive',type=Path,help='指定已下载并核实来源的茉莉文档或原始 ZIP')
    a=p.parse_args()
    try:
        for row in search(a.query,a.limit,a.archive):print(f"{row['path']}  L{row['line']}  {row['text']}")
    except (ValueError,OSError) as exc:p.error(str(exc))
