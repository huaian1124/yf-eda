"""使用同一份核对结果生成独立可打印的逐脚清单和并列差异表。"""
from html import escape
from pathlib import Path
import sys
from pinbook import run,require

def h(value):
    return escape(str(value),quote=True)

def render(report,title):
    direction={"Out":"出页","In":"入页","BI":"双向"}
    parts=report['pins']
    o=['''<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
body{margin:3% auto;max-width:1480px;padding:0 3%;font:14px/1.5 Arial,"Microsoft YaHei",sans-serif;color:#152e40}
h1{border-top:3px solid #006b69;padding-top:.45em;font-size:24px}h2{color:#006b69;font-size:18px;margin:1.5em 0 .6em}
p{color:#465a68}table{border-collapse:collapse;width:100%;font-size:13px;margin:0 0 16px}
th,td{padding:.55em .7em;text-align:left;border-bottom:1px solid #ccdadf;overflow-wrap:anywhere}
th{background:#133448;color:#fff}td:first-child{white-space:nowrap}tr:nth-child(2n){background:#f0f6f6}
code{font:1em Consolas,monospace}b{color:#00534e}small{color:#4c6676}
nav{display:flex;gap:8px;flex-wrap:wrap}a{color:#006462}nav a{padding:4px 8px;border:1px solid #bdd6d6}
.sheet{overflow:auto}tr{break-inside:avoid}body>small{letter-spacing:1.5px}
@page{size:A3 landscape;margin:11mm}@media print{nav{display:none}body{margin:0;padding:0;max-width:none}.sheet{overflow:visible}h2{break-after:avoid}th{color:#142836;border-top:1px solid #006760}thead{display:table-header-group}}
</style>''',f'<title>yf-eda · {h(title)}</title><small id="top">yf-eda　/　工程核对</small><h1>{h(title)}</h1>']
    o.append(f'<p>{len(parts)} 个端点，{len(report["wireGroups"])} 组导线。按端点、BOM 和回读核对。原生 DRC 与实物方向需单独确认。</p>')
    references=list(dict.fromkeys(v['ref'] for v in parts.values()))
    o.append('<nav>'+''.join(f'<a href="#part{i}">{h(v)}</a>' for i,v in enumerate(references))+'</nav>')
    for name,rows in report.get('differences',{}).items():
        cols=list(rows[0]['cells'])
        o.append(f'<h2>{h(name)} · 同功能行对照</h2><div class=sheet><table><thead><tr><th>行</th>')
        o.extend('<th>'+h(t)+'</th>' for t in cols)
        o.append('<th>不同项</th></tr></thead><tbody>')
        for row in rows:
            o.append(f'<tr><td>{row["row"]:02d}</td>')
            for k in cols:
                v=row['cells'][k]
                via=' → '.join(f'{a} ({b})' for a,b in zip(v['series'],v['value'])) or '直连'
                o.append(f"""<td><b>{h(v['key'])}　{h(v['role'])}</b><br><code>{h(v['net'])}</code>　{h(direction[v['direction']])}<br><small>{h(via)}</small></td>""")
            fields={'pin':'脚号','role':'功能','net':'网名','direction':'方向','series':'途经器件','value':'参数'}
            o.append('<td>'+('、'.join(fields[f] for f in row['different']) or '相同')+'</td></tr>')
        o.append('</tbody></table></div>')
    for i,ref in enumerate(references):
        rows=[v for v in parts.values() if v['ref']==ref]
        part=rows[0]
        o.append(f"""<h2 id="part{i}">{h(ref)}　{h(part['part'])}　<small>{h(part['code'])} · {'装配' if part['bom'] else '不装配'}</small></h2>
        <div class=sheet><table><thead><tr><th>脚号</th><th>脚名</th><th>本端网络</th><th>同网端点</th><th>核对</th></tr></thead><tbody>""")
        for v in rows:
            label=h(ref+'.'+v['pin'])
            o.append(f"""<tr><td><code>{label}</code></td><td>{h(v['name'])}</td><td><code>{h(v['net'] or 'NC')}</code></td>
            <td>{h('、'.join(v['peers']) or '—')}</td><td><input type=checkbox aria-label="已核 {label}"></td></tr>""")
        o.append('</tbody></table></div>')
    return ''.join(o)+'<a href="#top">返回器件索引</a></html>'
if __name__=='__main__':
    if len(sys.argv)!=4:sys.exit('用法  sheet.py 证据目录 文件前缀 新表.html')
    folder,tag,file=sys.argv[1:]
    path=Path(file)
    require(path.suffix.lower()=='.html','只输出 HTML 文件')
    result=render(run(folder,tag),path.stem)
    with path.open('x',encoding='utf8') as f:f.write(result)
    print('已生成',path.name)
