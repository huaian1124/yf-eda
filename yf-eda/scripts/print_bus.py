"""从重新打开的原生单页 SVG 导出 A3 阅读版。仅处理可信本地文件。"""
from pathlib import Path
import json,sys,base64,re
from xml.etree import ElementTree as ET
import pymupdf as pdf
from playwright.sync_api import sync_playwright
from check import load
from pinbook import require
from seed import dump

def render(p,d):
    raw=(d/'zip.svg').read_text('utf8')
    require(raw.count('<g id="gridBg">')==1 and 'viewBox="-10.5 -1180.5 1676 1191"' in raw,'图框版本或尺寸不符')
    svg=raw.replace('<g id="gridBg">','<g id="gridBg" style="display:none">').replace('fill="#FFFCF8"','fill="#FFFFFF"')
    root=ET.fromstring(svg)
    for node in root.iter():
        require(node.tag.split('}')[-1].lower() not in ('script','foreignobject'),'不支持活动内容')
        for k,v in node.attrib.items():
            require(not k.lower().startswith('on'),'不支持事件属性')
            if k.endswith('href'):require(v.startswith(('#','data:image/')),'不支持远程图片')
    p.set_content('<meta charset="utf-8"><style>body{margin:0}</style>'+svg)
    p.evaluate('document.fonts.ready')
    collisions=p.evaluate("""()=>{
      const words=Array.from(document.querySelectorAll('text'), el=>[el.textContent.trim(),el.getBoundingClientRect()]).filter(e=>e[0]&&e[1].width>0)
      const result=[];
      for(let i=0;i<words.length;i++){
        let [s,r]=words[i]
        for(let j=i+1;j<words.length;j++){
         let [t,q]=words[j]
         let w=Math.min(r.right,q.right)-Math.max(r.left,q.left), h=Math.min(r.bottom,q.bottom)-Math.max(r.top,q.top)
         if(w>1.1 && h>1.1) result.push([s,t,+w.toFixed(2),+h.toFixed(2)])
        }
      }
      return result
    }""")
    img=base64.b64encode(svg.encode()).decode('ascii')
    p.set_content('<style>@page{size:420mm 297mm;margin:0}body{margin:0}img{width:420mm;height:297mm;object-fit:contain;display:block}</style><img src="data:image/svg+xml;base64,'+img+'">')
    p.locator('img').evaluate('e=>e.decode()')
    buf=p.pdf(prefer_css_page_size=True,print_background=True)
    with pdf.open(stream=buf,filetype='pdf') as doc:
        page=doc[0]
        require(len(doc)==1 and abs(page.rect.width*25.4/72-420)<.5 and abs(page.rect.height*25.4/72-297)<.5,'纸张错误')
        words={w[4]for w in page.get_text('words')}
        missing=set(load(d/'input.json')['parts'])-words
        nets={v['net']for v in load(d/'zip.json')['state']['flags'] if v['kind']=='offPageConnector'}
        absent=sorted(v for v in nets if v not in page.get_text())
        page.get_pixmap(matrix=pdf.Matrix(1.08,1.08)).save(d/'view.png')
    (d/'print.svg').write_text(svg,'utf8')
    (d/'sheet.pdf').write_bytes(buf)
    dump(d/'proof.json',dict(overlap=collisions,missing=sorted(missing),absent=absent))
    print(d,len(collisions),collisions[:4],list(missing)[:2],absent[:2])
if __name__=='__main__':
    with sync_playwright() as pw,pw.chromium.launch(channel='chrome',headless=True) as b:
        page=b.new_page(offline=True,java_script_enabled=True)
        for path in sys.argv[1:]:render(page,Path(path))
