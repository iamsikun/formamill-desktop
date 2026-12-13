"""Small offline vocabulary for unambiguous photo requests. Unmatched text goes to the planner."""
from __future__ import annotations

import re
import unicodedata

from .render import ASPECTS


STYLES = {
    "daylight": ("日光家居", "日光", "自然光", "daylight"),
    "loft": ("木梁阁楼", "木樑閣樓", "木梁", "木樑", "loft"),
    "studio": ("纯色摄影棚", "純色攝影棚", "摄影棚", "攝影棚", "studio"),
    "boutique": ("暖光展厅", "暖光展廳", "暖光", "展厅", "展廳", "showroom"),
}
VIEWS = {
    "overview": ("主图", "主圖", "全景", "hero"),
    "detail": ("特写", "特寫", "细节图", "細節圖", "detail"),
    "high": ("俯视图", "俯視圖", "俯视", "俯視", "highangle"),
    "elevation": ("正立面", "正面图", "正面圖", "elevation"),
    "aisle": ("柜间视角", "櫃間視角", "柜间", "櫃間", "aisle"),
}
QUALITY = {"preview": ("预览", "預覽", "草图", "草圖", "preview"),
           "standard": ("高清", "1080p", "standard"), "print": ("4k", "印刷", "print")}
SLOTS = {"fronts": ("门板", "門板", "柜门", "櫃門", "doors", "fronts"),
         "body": ("柜体", "櫃體", "casework"), "counter": ("台面", "檯面", "counter")}
FINISHES = {"walnut": ("胡桃木", "walnut"), "oak": ("橡木", "oak"), "marble": ("大理石", "marble"),
            "ivory": ("象牙白", "ivory"), "white": ("白色", "white"), "sage": ("鼠尾草绿", "鼠尾草綠", "sage"),
            "graphite": ("石墨灰", "graphite"), "blue": ("雾蓝", "霧藍", "blue")}
TERMS = {word: (key, value) for key, mapping in (("preset", STYLES), ("view", VIEWS), ("quality", QUALITY))
         for value, words in mapping.items() for word in words}
TERMS.update({ratio: ("aspect", ratio) for ratio in ASPECTS})
TERMS.update({word: ("product_mask", True) for word in
              ("产品蒙版", "產品遮罩", "蒙版", "遮罩", "productmask", "mask")})
# Separators and requests must be explicitly recognised too. Never silently skip a design edit or a negation.
FILLER = ("给这个工程", "給這個工程", "当前工程", "當前工程", "帮我", "幫我", "请", "請", "只改效果图",
          "只改效果圖", "渲染", "效果图", "效果圖", "宣传图", "宣傳圖", "产品图", "產品圖", "出图", "出圖", "算圖",
          "和", "与", "與", "的", "附上", "附带", "附帶", "附", "带", "帶", "一张", "一張", "画幅", "畫幅",
          "thisdesign", "pleaserender", "render", "productshot", "with", "and", "in")
TOKENS = re.compile("|".join(sorted((*TERMS, *FILLER), key=len, reverse=True)))
TARGETS = {word: target for target, words in SLOTS.items() for word in words}
MATERIALS = {word: finish for finish, words in FINISHES.items() for word in words}
TARGET = "(" + "|".join(TARGETS) + ")"
SURFACE = "(" + "|".join(MATERIALS) + ")"
FINISH = re.compile(f"(?:把)?{TARGET}(?:改成|换成|換成|用|为|為|in){SURFACE}|{SURFACE}(?:的)?{TARGET}")


def photo_settings(text):
    text = re.sub(r"[\s,.。!、]+", "", unicodedata.normalize("NFKC", text.casefold()))
    options, finishes, views = {}, {}, []
    while text:
        if match := FINISH.match(text):
            a, b, c, d = match.groups()
            target, finish = TARGETS[a or d], MATERIALS[b or c]
            if target in finishes:
                return None
            finishes[target] = finish
        elif match := TOKENS.match(text):
            if pair := TERMS.get(match[0]):
                field, value = pair
                if field == "view":
                    if value not in views:
                        views.append(value)
                elif field in options and options[field] != value:
                    return None
                else:
                    options[field] = value
        else:
            return None
        text = text[match.end():]
    if finishes:
        options["finishes"] = [{"target": target, "finish": finish} for target, finish in finishes.items()]
    return {**options, "views": views or ["overview"]}
