"""重排自带库件的空白种子副本。保留封装、源标识与实际脚名。"""
from pathlib import Path
import json
from pinbook import require
from check import unique

def reshape(rows,plan):
    nums=unique((v['parentId'],v['value']) for h,v in rows if v and h['type']=='ATTR' and v['key']=='Pin Number')
    loc=plan['loc']
    require(set(nums.values())==set(loc) and len(nums)==len(loc),'主芯片封装脚号不一致')
    body=False
    # 排阻只改变项目内部符号，四条独立的折线均附着于原元件。
    zigzags=sorted({v[1] for v in loc.values()}) if plan.get('array') else []
    if plan.get('array'):require(len(zigzags)==4,'需四对独立引脚')
    w,z,b,fs=plan['box']['hw'],plan['box']['hh'],plan['box']['lead'],10
    for h,v in rows:
        k=h['type']
        if v is None:
            yield h,v
            continue
        if k=='PART':v['BBOX']=[-w,-z,w,z]
        if k in ('RECT','POLY','ARC','CIRCLE','ELLIPSE','BEZIER','TEXT','LINE'):
            if body and zigzags:
                y=zigzags.pop()
                points=[(-w,0),(-24,0),(-20,6),(-12,-6),(-4,6),(4,-6),(12,6),(20,-6),(24,0),(w,0)]
                h['type']='POLY'
                v={key:v[key] for key in ('partId','groupId','locked','zIndex','yAxisDirection')}
                v.update(points=[dict(x=x,y=y+a)for x,a in points],closed=False,strokeColor='#245977',strokeStyle='SOLID',fillColor='none',strokeWidth=1,fillStyle='NONE',startShape=None,endShape=None)
                yield h,v
                continue
            if body:continue
            body=True;h['type']='RECT'
            v={key:v[key]for key in ('partId','groupId','locked','zIndex','yAxisDirection')}
            v.update(dotX1=-w,dotY1=-z,dotX2=w,dotY2=z,radiusX=0,radiusY=0,rotation=0,strokeColor='#245977',strokeStyle='SOLID',fillColor='none',strokeWidth=1,fillStyle='NONE')
        if k=='PIN':
            x,y,rot=loc[nums[h['id']]]
            v.update(x=x,y=y,rotation=rot,length=b,color='#23516B')
        if k=='ATTR' and v['parentId'] in nums and v['key'] in ('Pin Name','Pin Number'):
            x,y,rot=loc[nums[v['parentId']]]
            label=v['key']=='Pin Name'
            no=nums[v['parentId']]
            if label and no in plan.get('legends',{}):v['value']=plan['legends'][no]
            if rot in (0,180):
                tx=(-1 if x<0 else 1)*(w-5 if label else w+3)
                ty=y+3 if label and plan.get('array') else y-fs*.56 if label else y+.1
                align='LEFT' if (x<0)==label else 'RIGHT'
            else:
                tx=x+(fs*.56 if label else -.5)
                ty=(1 if y>0 else -1)*(z-4 if label else z+3)
                align='LEFT' if (y<0)==label else 'RIGHT'
            v.update(x=tx,y=ty,rotation=rot%180,color='#14384d' if label else '#151515',fontFamily='Arial',fontSize=fs if label else 8,align=align+'_BOTTOM',valueVisible=True)
        yield h,v
    require(body and not zigzags,'未找到足够的符号轮廓')

def arrange(folder,d,plan):
    f,=folder.rglob('*.esch2')
    docs=[]
    for line in f.read_text('utf-8-sig').split('\n'):
        if not line:continue
        h,v=line.split('||',1)
        h=json.loads(h);v=json.loads(v.removesuffix('|') or 'null')
        if h['type']=='DOCHEAD':docs.append([])
        docs[-1].append((h,v))
    page,=[rows for rows in docs if rows[0][1]['docType']=='SCH_PAGE']
    if d.get('hosts') and d.get('topology')=='microsd':
        frame,=[h['id'] for h,v in page if h['type']=='COMPONENT' and v['x']==v['y']==0]
        stamp,=[v for h,v in page if h['type']=='ATTR' and v.get('parentId')==frame and v['key']=='Version']
        stamp['value']='1.0'
    refs=unique((v['parentId'],v['value']) for h,v in page if v and h['type']=='ATTR' and v['key']=='Designator' and v.get('value'))
    require(len(refs)==len(plan['layout']) and set(refs.values())==set(plan['layout']),'种子位号集合不一致')
    placed=set()
    for h,v in page:
        if h['type']=='COMPONENT' and h['id'] in refs:
            key=refs[h['id']]
            x,y,a=plan['layout'][key]
            require(not v.get('isMirror'),'种子不应镜像')
            v.update(x=x,y=y,rotation=a);placed.add(key)
    require(placed==set(plan['layout']),'未找到器件')
    views=plan.get('blocks',{d['chip']:plan})
    # 同型号稳压器可共用一种符号，要求每个实例都采用相同的相对几何。
    by_symbol={}
    for ref,view in views.items():
        symbol=d['parts'][ref]['symbol']
        first=by_symbol.setdefault(symbol,ref)
        for field in ('loc','legends'):
            require(view.get(field)==views[first].get(field),'同符号实例脚序不一致')
        for field in ('hw','hh','lead'):
            require(view['box'][field]==views[first]['box'][field],'同符号实例尺寸不一致')
    changed=set()
    for i,rows in enumerate(docs):
        if rows[0][1]['docType']!='SYMBOL':continue
        src=next(v for h,v in rows if h['type']=='META')['source'].split('|')[0]
        if src in by_symbol:
            require(all(k in views for k,q in d['parts'].items() if q['symbol']==src),'主器件符号被其他器件共用')
            docs[i]=list(reshape(rows,views[by_symbol[src]]));changed.add(src)
    require(changed==by_symbol.keys(),'未定位全部符号')
    def fmt(v):return json.dumps(v,ensure_ascii=False,separators=(',',':'))
    f.write_text(''.join(fmt(h)+'||'+(fmt(v) if v is not None else '')+'|\n' for rows in docs for h,v in rows),'utf8',newline='\n')
