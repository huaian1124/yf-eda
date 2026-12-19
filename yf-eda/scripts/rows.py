"""验证指定引脚间是否有不绕行的水平主干，支路不计入主干长度。"""
import json
import sys
from pathlib import Path

def inspect_rows(scene, groups):
    state=scene["state"]
    anchors={}
    def put(name,x,y):
        if name in anchors:raise ValueError(f"重名端点 {name}")
        anchors[name]=(x,y)
    for part in state["parts"]:
        for pin in part["pins"]:
            put(part["ref"]+"."+pin["number"],pin["x"],pin["y"])
    for port in state["flags"]:
        if port["kind"]=="offPageConnector":put("@"+port["net"],port["x"],port["y"])
    segments={}
    for wire in state["wires"]:
        line=wire["line"]
        if len(line)%4:raise ValueError("线段字段不完整")
        for i in range(0,len(line),4):
            x,y,u,v=line[i:i+4]
            if y==v:segments.setdefault(y,[]).append((min(x,u),max(x,u)))
    result={}
    for group,rows in groups.items():
        if not rows:raise ValueError(group)
        ys=[]
        for row in rows:
            keys=row.split()
            if len(keys)<2 or len(keys)%2:raise ValueError(row)
            pts=[anchors[k] for k in keys]
            y=pts[0][1]
            if any(py!=y for _,py in pts):raise ValueError("主干未对齐 "+row)
            if any(a[0]>=b[0] for a,b in zip(pts,pts[1:])):raise ValueError("左右顺序有误 "+row)
            for (x,_),(end,_) in zip(pts[::2],pts[1::2]):
                for a,b in sorted(segments.get(y,[])):
                    if a<=x<b:x=b
                if x<end:raise ValueError("主干不连续 "+row)
            ys.append(y)
        gaps=[a-b for a,b in zip(ys,ys[1:])]
        if any(v<=0 for v in gaps):raise ValueError("上下顺序有误 "+group)
        result[group]=dict(rows=len(rows),y=ys,gaps=gaps)
    if not result:raise ValueError("未指定主干")
    return result

if __name__=="__main__":
    def load(p):return json.loads(Path(p).read_text("utf-8-sig"))
    if len(sys.argv)!=3:sys.exit("用法  rows.py 回读.json 主干表.json")
    print(json.dumps(inspect_rows(load(sys.argv[1]),load(sys.argv[2])),ensure_ascii=False,indent=2))
