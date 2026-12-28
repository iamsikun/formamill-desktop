"""Gloss and metal from a SketchUp material's name, in the languages our sample files use. A person or an assistant can correct it."""
from __future__ import annotations

import re

# kind: (pattern, roughness, metallic, specular)
KINDS = {
    "mirror": (r"mirror|espelho|espejo|gương|镜|鏡", .02, 1., .5),
    "chrome": (r"chrome|polished (?:steel|metal)|镀铬|鍍鉻", .08, 1., .5),
    "brass": (r"brass|\bgold|bronze|铜|銅|金色", .25, 1., .5),
    "steel": (r"stainless|\bsteel|metal|alumin|iron|inox|不锈钢|不鏽鋼|金属|金屬|inoxid|铝|鋁|铁|鐵", .34, .9, .5),
    "marble": (r"marble|quartz|granite|terrazzo|calacatta|carrara|travert|大理石|mármore|mármol|đá|石英|花岗|花崗|水磨石|岩板", .18, 0., .5),
    "tile": (r"tile|ceramic|porcelain|瓷|砖|磚", .22, 0., .5),
    "gloss": (r"gloss|lacquer|acrylic|plastic|plast|bóng|brilh|brillo|烤漆|亚克力|壓克力|塑", .18, 0., .5),
    "leather": (r"leather|vinyl|couro|cuero|皮革|皮", .45, 0., .4),
    "fabric": (r"fabric|cloth|carpet|linen|cotton|velvet|wool|rug|curtain|drapery|tecido|tela|vải|布|绒|絨|地毯|窗帘|窗簾", .92, 0., .15),
    "concrete": (r"concrete|cement|plaster|stucco|gypsum|brick|混凝土|水泥|石膏", .85, 0., .25),
    "wood": (r"wood|timber|veneer|\boak|walnut|\bash\b|birch|maple|teak|pine|plywood|laminate|parquet|madeira|madera|gỗ|木|橡|胡桃|板", .42, 0., .45),
    "paper": (r"paper|book|label|poster|print|纸|紙|书|書", .7, 0., .3),
    "foliage": (r"leaf|leaves|plant|grass|vegetation|foliage|folha|hoja|\blá\b|叶|葉|草|植", .55, 0., .35),
}
DEFAULT = (.40, 0., .45)


def kind(name):
    lower = name.casefold().replace("_", " ")
    return next((key for key, row in KINDS.items() if re.search(row[0], lower)), None)


def surface(name, override=None):
    """(roughness, metallic, specular) for a material name, or for a kind someone chose."""
    key = override or kind(name)
    return KINDS[key][1:] if key in KINDS else DEFAULT
