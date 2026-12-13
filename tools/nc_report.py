"""Build a self-contained, printable comparison of the offline NC traces."""
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import sys
from zipfile import ZipFile, ZIP_DEFLATED

from formamill.nc_review import parse
from tools.nc_coupon import verify_trace


def diagram(key, text):
    verify_trace(key, text)
    side, face = key.split("-")
    label = ("左板" if side=="left" else "右板") + " · " + ("正面" if face=="front" else "背面")
    dots, rows = [], []
    for i, m in enumerate((m for m in parse(text) if m.mode==1),1):
        x,y,d = (abs(v)//1000 for v in m.xyz)
        color = "#bd501f" if d==18 else "#117568"
        name = "贯穿" if d==18 else f"深 {d} mm"
        anchor = "start" if x<120 else "end"
        tx = x+7 if x<120 else x-7
        dots.append(f'<path d="M0 {150-y}H{x}V150" stroke="{color}" stroke-width=".45" '
                    f'stroke-dasharray="2 2" fill="none"/><circle cx="{x}" cy="{150-y}" r="2.5" fill="{color}"/>'
                    f'<text x="{tx}" y="{153-y}" text-anchor="{anchor}" fill="{color}">{i} · {name}</text>')
        rows.append(f"<tr><td>{i}</td><td>{x}</td><td>{y}</td><td>{d}</td><td>{240-x if face=='back' else x}</td></tr>")
    return f"""<article><h2>{label} <small>{key}</small></h2>
<svg viewBox="-12 -9 264 173" role="img" aria-label="{label}">
<rect width="240" height="150" fill="#f6f3ea" stroke="#8c968e" stroke-width=".7"/>
<path d="M0 133V150H17" stroke="#182e42" stroke-width="1.4" fill="none"/>
<text x="0" y="160">0</text><text x="240" y="160" text-anchor="end">240 mm</text>
<text x="-3" y="4" text-anchor="end">150</text>{''.join(dots)}</svg>
<table><tr><th>孔</th><th>X</th><th>Y</th><th>深度</th><th>正面基准 X</th></tr>{''.join(rows)}</table>
<details><summary>查看 NC 文本</summary><pre>{escape(text)}</pre></details></article>"""


def make(root):
    folder = root/"mirror"
    report = json.loads((root/"cross-check.json").read_bytes())
    cards = []
    for k in ("left-front","right-front","left-back","right-back"):
        f = folder/(k+".nc.txt")
        data = f.read_bytes()
        if sha256(data).hexdigest() != report["synthetic"][f.name]["sha256"]:
            raise ValueError("Re-run independent verification")
        cards.append(diagram(k, data.decode("ascii")))
    table = "".join(f'<tr><td><a href="{escape(v["source"])}">{k}.nc</a></td><td>{v["moves"]:,}</td>'
                    f'<td>{v["inherited_motion"]:,}</td><td>{v["freecad_positions"]:,}</td></tr>'
                    for k,v in report["public"].items())
    html = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>FormaMill · 双面孔位复核</title>
<style>*{box-sizing:border-box}body{margin:auto;max-width:1050px;padding:26px;background:#f2f5f4;color:#183145;
font:16px/1.55 'Segoe UI','Microsoft YaHei',sans-serif}h1{font-size:28px;margin:10px 0}h2{font-size:18px;margin:0 0 8px}
b{color:#ad451c}small{float:right;color:#556873;font-weight:400}section{display:grid;grid-template-columns:1fr 1fr;gap:16px}
article,footer{padding:18px;background:white;border:1px solid #dce3e1;border-radius:12px;break-inside:avoid}
svg{display:block;width:100%;font:6.7px 'Segoe UI','Microsoft YaHei',sans-serif}
table{border-collapse:collapse;width:100%;font-size:14px;font-variant-numeric:tabular-nums}
td,th{text-align:right;border-bottom:1px solid #e5ebe9;padding:5px}td:first-child,th:first-child{text-align:left}
summary,a{color:#09695f;cursor:pointer}details,footer{margin-top:14px}pre{font-size:12px;white-space:pre-wrap;overflow-wrap:anywhere}
@media(max-width:700px){section{grid-template-columns:1fr}body{padding:12px}}
@media print{body{padding:0;background:white}details{display:none}article{padding:6px}svg{max-height:190px}footer{break-before:page}}</style>
<header>FORMA MILL　/　SYN_NC_01　　<b>仅供离线仿真 · 禁止上机</b></header>
<h1>镜像板与翻板孔位复核</h1>
<p>板件 240 × 150 × 18 mm，虚拟孔径 5 mm。每张图以该面左下角为原点。背面沿 Y 轴翻转，换算到正面时 X = 240 − 背面 X。橙色为贯穿孔。每面只标本面发起的加工，贯穿孔不在背面重复标注。</p>
<section>""" + "".join(cards) + """</section><footer><h2>公开样本交叉验证</h2>
<table><tr><th>CAMotics 原件</th><th>运动位置</th><th>沿用上行模式</th><th>FreeCAD 复核</th></tr>""" + table + """
</table><p>三个样本未声明绝对模式，测试中明确假定为绝对坐标。未指定的初始坐标按未知保留。比较的是逐行运动终点，未执行机床指令。</p>
<p>本样件不含主轴、进给、装夹、换刀或整板外轮廓加工设置。仅验证局部孔位。未通过目标软件或设备 的实机验收。</p></footer></html>"""
    (root/"review.html").write_text(html,encoding="utf-8")
    with ZipFile(root/"FormaMill-NC-review.zip","w",compression=ZIP_DEFLATED) as z:
        for f in [root/"review.html", root/"cross-check.json", *[folder/name for name in (
                "README.txt", "mirror.fmill", "project.json", "job.zip", "panels-dxf.zip", "readback.json",
                "left-front.nc.txt", "left-back.nc.txt", "right-front.nc.txt", "right-back.nc.txt")],
                  *([folder/"mirror.FCStd"] if (folder/"mirror.FCStd").is_file() else [])]:
            z.write(f,f.relative_to(root).as_posix())


if __name__=="__main__":
    make(Path(sys.argv[1]))
