"""统一查找新旧品牌的本地存档，仅在恰好命中一个时返回。"""
from pinbook import require

BRAND='yf-eda'
LEGACY='Pixelcat-eda'

def archive_in(folder):
    hits=[file for file in folder.glob('*.zip') if file.name.startswith((BRAND+'-',LEGACY+'-')) and file.is_file()]
    require(len(hits)==1,'原生归档缺失或重名，请先核对 '+str(folder))
    return hits[0]

def match_signature(expected,recorded):
    """仅兼容旧图原位置的品牌签名，保留其余文字、字号、坐标的逐项检查。"""
    positions={(q['x'],q['y']) for q in recorded if q['text']==LEGACY}
    return [[x,y,LEGACY if s==BRAND and (x,y) in positions else s,*style] for x,y,s,*style in expected]
