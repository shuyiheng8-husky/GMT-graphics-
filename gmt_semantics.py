# -*- coding: utf-8 -*-
"""按模块文档判断参数含义。禁止只看参数字母。"""
from __future__ import annotations

import json
import re
from pathlib import Path

# 这些模块的 -C 在 GMT 里就是色标。其余模块即使文档里出现 color palette 字样，
# 也只作为普通文本，避免把测线中心、收敛阈值、湖泊填色误当成色标。
CPT_CARD = {
    "makecpt", "grd2cpt", "grdimage", "grdview", "grdvector", "grdbarb",
    "colorbar", "grdmix", "plot", "plot3d", "barb", "events", "meca", "coupe",
    "rose", "ternary", "velo", "histogram", "gmt2kml", "grd2kml",
}
PROJ_CARD = {"mapproject", "grdproject"}
_CACHE: dict[str, dict] | None = None

_PHRASES = [
    ("name of grid to sample", "要采样的网格。每张网格写一个 -G，结果各占一列，顺序与 -G 相同"),
    ("generate (r,s,p) points along profile every", "沿测线每隔这段距离生成一个点。端点模式和方位模式都不需要输入表"),
    ("location of end point", "测线终点，写成 经度/纬度。和中心 -C 一起用时可以不接输入表"),
    ("azimuth, (<azimuth> in degrees", "方位角，从正北起顺时针，单位是度。和中心、长度一起用时可以不接输入表"),
    ("check the length along the projected track", "沿测线保留的距离范围。方位模式写成 起点/终点，例如 0/100"),
    ("convert to map units", "输出改用地图单位：经纬度是度。生成测线时通常和 -G 一起打开"),
    ("specify increment", "网格或分块间距。地理坐标可用 m 表示弧分，例如 10m"),
    ("sets name of the output grid file", "输出网格文件"),
    ("specify a colortable", "指定色标名或 CPT 文件。点选色带后以这次选择为准"),
    ("set domain from", "色标覆盖的数值范围，写成 最小/最大 或 最小/最大/步长"),
    ("contours to be drawn can be specified", "等值线间距或级别。1000 表示每 1000 个 z 单位一条，不是色标"),
    ("draw shorelines", "海岸线的笔宽和颜色。单位沿用 GMT 的点（p）"),
    ("color palette file to convert grid values to colors", "用色标把网格值转成颜色"),
    ("specify a colortable", "指定色标"),
    ("use cpt to assign colors based on depth-value", "用色标按深度上色"),
    ("use cpt to assign colors based on vector magnitude", "用色标按矢量长度上色"),
    ("use cpt to assign symbol colors", "用色标按第三列数值给符号上色"),
    ("use cpt to assign fill", "用色标给扇区填色"),
    ("use cpt to assign color", "用色标上色"),
    ("assign symbol colors based on z-value", "按第三列数值给符号上色"),
    ("give <cpt> and obtain symbol color", "给出色标，按第三列取色"),
    ("append color palette name to color symbols", "用色标按第三列给符号上色"),
    ("set separate color for lakes and river-lakes", "湖泊和河湖单独填色，默认与海洋相同"),
    ("set the location of the center to be", "测线中心，写成 经度/纬度"),
    ("set final convergence limit", "迭代收敛阈值。最大改正量小于该值时停止"),
    ("contours to be drawn can be specified", "等值线。可以是间隔、级别列表，或一个色标文件"),
    ("change which columns to operate on", "参加运算的数据列。默认除时间列以外都参加"),
    ("output center of block and mean z-value", "输出块中心和平均 z，默认输出平均位置"),
    ("output center of block as location", "输出块中心作为位置"),
    ("output center of block and mode z-value", "输出块中心和众数 z"),
    ("specify the min/max coordinates of your data region", "数据范围。西/东/南/北，单位与数据一致，经纬度可用度分秒"),
    ("specify the region of interest", "地图范围，西/东/南/北"),
    ("select the data map projection", "投影。曲面网格化里它只写入支持 CRS 的网格格式，不改变节点数值"),
    ("specify oblique projection and compute corresponding rectangular region", "斜投影，并算出需要裁出的矩形范围"),
    ("this projection is only used to add crs", "只给网格写入 CRS，不改变数值"),
    ("create equidistant cross-profiles", "沿测线做等间距横剖面"),
    ("set body density in si", "地质体密度，SI 单位。可以是常数或网格"),
    ("set body <density> in si", "地质体密度，SI 单位"),
    ("clean start: ignore any gmt.conf", "干净启动，忽略搜索路径里的 gmt.conf"),
    ("undo existing clip-paths", "取消已有裁剪路径"),
    ("terminate existing clip-path", "结束已有裁剪路径"),
    ("format the min and max into separate columns", "把最小、最大值分成多列输出"),
    ("select level (in %) to use in confidence", "置信水平，单位是百分比"),
    ("pass locations that are within", "保留距离点文件小于给定距离的位置"),
    ("continue field upward", "向上或向下延拓，单位米。正号向上"),
    ("set how many cells (divisions) of data range", "数据范围分成多少段"),
    ("find area, volume, and mean height", "在给定等值范围内计算面积、体积和平均高度"),
    ("solve by svd", "用奇异值分解，并控制保留的特征值个数"),
    ("truncate eigenvalue spectrum", "按条件数截断特征值"),
    ("set the clearance between characters", "文字和边框的间隙。只有同时使用 -W 时才起作用"),
    ("set center value to be removed from z", "绘图前从 z 中减去的中心值"),
    ("clip scaled trace excursions", "按比例缩放后，限制波形振幅"),
    ("add coriolis effect", "加入科氏力"),
    ("coordinates are relative to projection center", "坐标相对于投影中心，默认相对于左下角"),
    ("get projected coordinates relative to projection center", "投影坐标相对于投影中心，默认相对于左下角"),
    ("specify a gap of dimension", "图廓与内容之间的留白"),
    ("control how the current and previous command histories", "如何处理命令历史"),
    ("report information in fields on a single line", "把网格信息打成一行数字。第一项是文件名，后面才是范围"),
]


def _data_path(name: str) -> Path:
    import sys
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / name
    return Path(__file__).resolve().parent / name


def _catalog_path() -> Path:
    return _data_path("module_catalog.json")


_HELP: dict | None = None


def help_data() -> dict:
    """gmt_help_zh.json：模块简介、每个参数的十项中文说明、位置参数和界面字段。"""
    global _HELP
    if _HELP is None:
        try:
            _HELP = json.loads(_data_path("gmt_help_zh.json").read_text(encoding="utf-8"))
            from help_updates import UPDATES
            for key, patch in UPDATES.items():
                if key in _HELP["params"]:
                    _HELP["params"][key].update(patch)
            from param_guide import enrich
            enrich(_HELP["params"])
            for key,e in _HELP['positionals'].items():
                if e.get('fill')=='点「浏览」选择文件，或从上游节点连线':
                    e['fill']='点输入框旁的“…”选择文件。若菜单列出前面某块积木的结果，也可直接选用。'
                if e.get('unset')=='必填，留空时节点无法运行':
                    e['unset']='缺少这项输入时，模块无法运行。'
            for key,zh in {
                'grdimage:infile':'选择要绘制的网格或影像。网格中每个位置的数值按色带着色，光照只改变显示效果。',
                'grdcontour:infile':'选择用来计算等值线的网格。与底图叠加时，通常选择底图使用的同一份网格。',
                'meca:table':'每行对应一个震源。先根据数据列选择 -S 格式。示例按经度、纬度、深度、走向、倾角、滑动角、震级排列。',
                'coupe:table':'每行对应一个震源。按 -S 对应的列顺序准备记录，只有落入剖面范围的事件才会显示。',
                'grdtrack:infile':'从此网格提取测点处的数值。请核对网格范围和测点的坐标系。',
                'grdtrack:table':'前两列是测点的横坐标和纵坐标，地理坐标通常按经度、纬度排列。可直接使用测线投影积木的结果。',
                'plot:table':'前两列为横坐标和纵坐标，地理坐标通常为经度和纬度。画线时按表中记录的先后顺序连接。'
            }.items():
                _HELP['positionals'][key]['zh']=zh
            for key in ('makecpt:table','project:table'):
                if key in _HELP['positionals']:
                    _HELP['positionals'][key]['unset']='可选。生成色带或按指定端点和间距生成测线时可以不选文件。'

            _HELP["positionals"]["mlconverter:table"].update(zh="GMT/OGR 点文件，每个坐标前给出一条磁性时属性。",fill="从 sample 目录打开 chrons.gmt，# @D 行依次填磁性时、端点、板块、文献、编号、来源。",example="# @DC1n|o|PAC|example|1|synthetic，下一行写 150 20。",required=True,unset="必须指定点文件。",errors="经纬度表本身不含磁性时属性，不能用于换算。")
            _HELP["modules"]["mlconverter"].update(brief="按 GMT 6.7 的磁极性年代表换算年龄（Ma）。使用内置兼容计算，未知年龄记为 NaN。")
        except (OSError, ValueError) as exc:
            raise RuntimeError("中文帮助库缺失或损坏，请重新解压完整程序包。") from exc
    return _HELP


def param_help(name: str, flag: str) -> dict | None:
    from param_guide import MAGNETIC
    return MAGNETIC.get(f"{name}:{flag}") or help_data()["params"].get(f"{name}:{flag}")


def positional_help(name: str, pid: str) -> dict | None:
    return help_data()["positionals"].get(f"{name}:{pid}")


def field_help(key: str) -> dict | None:
    return help_data()["fields"].get(key)


def module_help(name: str) -> dict:
    return help_data()["modules"].get(name) or {}


def _mods() -> dict[str, dict]:
    global _CACHE
    if _CACHE is None:
        cat = json.loads(_catalog_path().read_text(encoding="utf-8"))
        from param_guide import attach_magnetic
        attach_magnetic(cat)
        _CACHE = {m["name"]: m for m in cat.get("modules") or []}
    return _CACHE


def module(name: str) -> dict | None:
    return _mods().get(name)


def _low(doc: str) -> str:
    return re.sub(r"\s+", " ", (doc or "").lower()).strip()


def _cpt_doc(doc: str) -> bool:
    d = _low(doc)
    keys = (
        "color palette", "colortable", "color table", "use cpt",
        "assign symbol colors", "assign colors based", "obtain symbol color",
        "color symbols",
    )
    return any(k in d for k in keys)


def _contour_doc(doc: str) -> bool:
    d = _low(doc)
    return "contours to be drawn" in d or ("contour" in d[:80] and "interval" in d)


def role_of(name: str, flag: str, doc: str, opt_type: str, plotting: bool) -> str:
    d = _low(doc)
    if name == "coupe" and flag == "C":
        return "cpt"
    if flag == "C" and _contour_doc(doc):
        return "contour"
    if flag == "C" and _cpt_doc(doc):
        return "cpt" if name in CPT_CARD else "cpt_common"
    if flag == "C" and ("lake" in d or "river-lake" in d):
        return "fill"
    if flag == "C" and "location of the center" in d:
        return "center"
    if flag == "C" and "convergence" in d:
        return "number"
    if flag == "C" and "which columns to operate" in d:
        return "columns"
    if flag == "C" and ("clip-path" in d or "clean start" in d or "no other options" in d):
        return "switch"
    if flag == "R" and ("min/max coordinates" in d or "region of interest" in d or "<west>" in d or "west/east/south/north" in d):
        return "region"
    if flag == "J":
        if "oblique projection and compute corresponding rectangular" in d:
            return "oblique"
        if "only used to add crs" in d or "crs info" in d:
            return "crs"
        if "map projection" in d or "projection" in d:
            if plotting or name in PROJ_CARD:
                return "projection"
            return "proj_text"
    if flag == "B" and any(k in d for k in ("frame", "border", "basemap", "annotation", "axis")):
        return "frame"
    if flag == "W" and "pen" in d:
        return "pen"
    if flag == "A" and "azimuth" in d:
        return "azimuth"
    if opt_type == "checkbox":
        return "switch"
    if flag == "G" and any(k in d for k in ("output grid", "output file", "grid file")):
        return "outfile"
    return "value"


def _option(name: str, flag: str) -> dict | None:
    mod = module(name)
    if not mod:
        return None
    for opt in mod.get("options") or []:
        if opt.get("flag") == flag:
            return opt
    return None


def binds_region(name: str) -> bool:
    opt = _option(name, "R")
    if not opt:
        return False
    mod = module(name) or {}
    return role_of(name, "R", opt.get("doc") or "", opt.get("type") or "", bool(mod.get("is_plotting"))) == "region"


def binds_projection(name: str) -> bool:
    opt = _option(name, "J")
    if not opt:
        return False
    mod = module(name) or {}
    return role_of(name, "J", opt.get("doc") or "", opt.get("type") or "", bool(mod.get("is_plotting"))) == "projection"


def binds_cpt(name: str) -> bool:
    return name in CPT_CARD and _option(name, "C") is not None and role_of(
        name, "C", (_option(name, "C") or {}).get("doc") or "", "text", True
    ) == "cpt"


def translate(doc: str, name: str | None = None, flag: str | None = None) -> str:
    if name and flag:
        entry = param_help(name, flag)
        if entry:
            return entry["zh"]
    d = _low(doc)
    for eng, zh in _PHRASES:
        if eng in d:
            return zh
    sentence = re.split(r"(?<=[.。])\s", (doc or "").strip())[0]
    sentence = re.sub(r"\s+", " ", sentence).strip()
    if any("\u4e00" <= ch <= "\u9fff" for ch in sentence):
        return sentence[:180]
    if not sentence:
        return "这一项不带说明文字。留空则不写入，不要按字母猜测用途。"
    return "帮助库没有收录这段文字，下面是 GMT 原文：" + sentence[:160]


def _default_from(doc: str) -> str:
    m = re.search(r"\[(?:Default|default)([^\]]*)\]", doc or "")
    if not m:
        return "文档没有写默认值"
    inner = m.group(1).strip(" :")
    return inner or "只写开关，不带数值"


def _unit_from(doc: str) -> str:
    d = _low(doc)
    bits = []
    if "meter" in d:
        bits.append("米")
    if "degree" in d or "arc " in d:
        bits.append("度")
    if "percent" in d or "in %" in d:
        bits.append("百分比")
    if " si" in d or "si unit" in d:
        bits.append("SI")
    if "knot" in d:
        bits.append("节或米/秒，见 -N")
    return "、".join(bits) if bits else "见该参数说明，不要擅自换算"


def _limit_from(role: str, doc: str) -> str:
    if role == "cpt_common":
        return "这段文字来自 GMT 的公共选项模板。本模块的主功能不是上色，留空就不会写入 -C。"
    if role == "contour":
        return "这里首先是等值线间隔或级别。填色标文件名只是 GMT 允许的其中一种写法，不是唯一含义。"
    if role == "crs":
        return "只影响网格文件里的 CRS 记录，不重采样，也不改变 z。"
    if role == "oblique":
        return "这不是成图用的图宽投影。它决定裁剪时的斜投影窗口。"
    if role == "center":
        return "这是测线中心的坐标，不是色标，也不是投影代号。"
    if role == "fill":
        return "这是湖泊填色，不是色标文件。"
    if "requires -" in _low(doc):
        return "文档写明它依赖别的选项，缺了会被 GMT 拒绝或忽略。"
    return "没有额外的软件限制。GMT 仍可能因为数据或范围报错。"


_ROLE_ZH = {
    "cpt_common": "公共选项模板里的色标。这个模块的主功能不是上色，留空就不会写入 -C。",
    "contour": "等值线间隔、级别列表，或一个色标文件。不要把它当成只能选色标。",
    "fill": "湖泊和河湖的填色，不是色标文件。",
    "center": "测线中心，写成 经度/纬度。不是色标，也不是投影。",
    "crs": "只给网格写入 CRS，不改变数值，也不是成图时的图宽。",
    "oblique": "斜投影裁剪窗口，不是成图用的图宽。",
}


def views(name: str) -> list[dict]:
    mod = module(name)
    if not mod:
        return []
    plotting = bool(mod.get("is_plotting"))
    out = []
    for opt in mod.get("options") or []:
        flag = opt.get("flag") or ""
        if not flag:
            continue
        doc = opt.get("doc") or ""
        entry = param_help(name, flag)
        if entry and entry.get("skip"):
            continue
        role = role_of(name, flag, doc, opt.get("type") or "", plotting)
        zh = translate(doc, name, flag) if entry else _ROLE_ZH.get(role) or translate(doc)
        if not (zh or "").strip():
            label = (opt.get("label") or "").strip()
            zh = label or "这一项不带说明文字。留空则不写入，不要按字母猜测用途。"
        out.append({
            "flag": flag,
            "role": role,
            "type": opt.get("type") or "text",
            "doc": doc,
            "zh": zh,
            "placeholder": opt.get("placeholder") or "",
        })
    return out


_MODULE_BRIEF = {
    "project": "由中心和终点，或由中心、方位和长度，生成测线；也可以把已有点表投到测线上。输出是点表，不是网格。-G 在生成时是点距。",
    "grdtrack": "沿点表到一张或多张网格上取值。位置表是第一个文件，每张网格用一个 -G，列的顺序与 -G 的顺序一致。",
    "blockmedian": "按给定范围和间距把散点分成小块，每块输出一个中位数位置和 z。它出表，不出网格。",
    "surface": "用可调张力把散点拟合成网格。-C 是收敛阈值，-I 是网格间距，-J 只给支持 CRS 的网格写投影信息，不改变 z。",
    "grdgradient": "计算网格的方向导数，常用来做地形阴影。输入和输出都是网格，本身不成图。",
    "grdimage": "把网格按色标画成地图。主网格是位置参数，阴影网格只进 -I，色标来自 -C 或上游色标文件。",
    "grdcontour": "在网格上画等值线。-C 是等值间距或级别，不是色标选择器。要叠在底图上时，先接上一层图层。",
    "coast": "画海岸线、陆地和河流。-W 是岸线笔，-C 是湖泊填色，不是色标。",
    "colorbar": "按当前色标画色标条。它自己不产生新色标，要和成图用同一份 CPT。",
    "makecpt": "按色标名和数值范围生成一份 CPT 文件。列表里点选的名字会写入 -C，旧的 -C 文字不会留下来顶替。",
}


HELP_SECTIONS = (
    ("zh", "用途与作用"), ("fill", "怎么填"), ("unit", "单位"), ("range", "取值范围"),
    ("unset", "不填时"), ("depends", "依赖与冲突"), ("example", "示例"),
    ("errors", "常见错误"), ("orig", "GMT 原文"),
)


def help_packet(name: str, flag: str | None = None, key: str | None = None) -> dict:
    mod = module(name) or {}
    info = module_help(name)
    title = (mod.get("title") or "").strip()
    usage = (mod.get("usage") or "").strip().splitlines()
    usage_line = usage[0] if usage else f"gmt {name}"
    ports_in, ports_out = [], []
    ports_in = [p.get("label",p["id"]) for p in mod.get("positionals",[])]
    if mod.get("is_plotting"):
        ports_out = ["图层"]
    packet = {
        "name": name,
        "title": title,
        "usage": usage_line,
        "inputs": ports_in or ["无数据输入"],
        "outputs": ports_out or ["无数据输出"],
        "function": "。".join(x for x in (info.get("brief"), _MODULE_BRIEF.get(name)) if x) or translate(title) or name,
        "cn": info.get("cn") or name,
        "category": info.get("category") or "",
        "title_en": info.get("title_en") or title,
    }
    if key and key.startswith("port:"):
        entry = positional_help(name, key[5:])
        if entry:
            packet["field"] = {"label": f"位置参数 <{key[5:]}>", **entry}
            return packet
    elif key and field_help(key):
        packet["field"] = {"label": f"界面字段 {key}", **field_help(key)}
        if flag:
            entry = param_help(name, flag)
            if entry:
                packet["field"]["orig"] = f"对应 GMT 选项 -{flag}：{entry['orig']}"
        return packet
    if flag:
        opt = _option(name, flag) or {}
        doc = opt.get("doc") or ""
        plotting = bool(mod.get("is_plotting"))
        role = role_of(name, flag, doc, opt.get("type") or "", plotting)
        matched = next((row for row in views(name) if row["flag"] == flag), None)
        entry = param_help(name, flag) or {}
        packet["option"] = {
            "flag": flag,
            "role": role,
            "title": entry.get("title", ""),
            "zh": matched["zh"] if matched else translate(doc, name, flag),
            "doc": entry.get("orig") or doc,
            "default": entry.get("unset") or _default_from(doc),
            "unit": entry.get("unit") or _unit_from(doc),
            "limit": _limit_from(role, doc),
            "example": _example(name, flag, role, usage_line, entry.get("example")),
        }
        for k, _label in HELP_SECTIONS:
            if k not in ("zh", "example", "unit"):
                packet["option"][k] = entry.get(k) or ""
        packet["option"]["syntax"] = entry.get("syntax") or f"-{flag}"
        packet["option"]["orig"] = packet["option"]["doc"]
        if not packet["option"]["unset"]:
            packet["option"]["unset"] = packet["option"]["default"]
        if not packet["option"]["depends"]:
            packet["option"]["depends"] = packet["option"]["limit"]
        if not packet["option"]["fill"]:
            packet["option"]["fill"] = f"在框里填 -{flag} 后面的部分"
        if not packet["option"]["range"]:
            packet["option"]["range"] = "GMT 没有硬性上下限"
        if not packet["option"]["errors"]:
            packet["option"]["errors"] = f"格式与语法不符时 GMT 报「Option -{flag}: ...」并退出。"
    else:
        packet["example"] = usage_line if usage_line.startswith("gmt") else f"gmt {usage_line}"
    return packet


def _example(name: str, flag: str, role: str, usage_line: str, built: str | None = None) -> str:
    known = {
        ("grdcut", "R"): "gmt grdcut relief.grd -R148/162/14/26 -Gcut.nc",
        ("grdimage", "C"): "gmt grdimage cut.nc -Cgeo -R148/162/14/26 -JM12c -Baf",
        ("grdimage", "J"): "gmt grdimage cut.nc -R148/162/14/26 -JM12c -Cgeo",
        ("makecpt", "C"): "gmt makecpt -Cgeo -T-8000/2000 > colors.cpt",
        ("makecpt", "T"): "gmt makecpt -Cgeo -T-8000/2000/500 > colors.cpt",
        ("coast", "C"): "gmt coast -R148/162/14/26 -JM12c -W0.4p -Cwhite",
        ("coast", "W"): "gmt coast -R148/162/14/26 -JM12c -W0.5p,40/40/40",
        ("project", "C"): "gmt project -C150/20 -E160/25 -G10 -Q",
        ("project", "E"): "gmt project -C150/20 -E160/25 -G10 -Q",
        ("project", "A"): "gmt project -C150/20 -A45 -L0/100 -G10 -Q",
        ("project", "G"): "gmt project -C150/20 -E160/25 -G10 -Q",
        ("project", "L"): "gmt project -C150/20 -A45 -L0/100 -G10 -Q",
        ("grdtrack", "G"): "gmt grdtrack track.txt -Grelief.grd > samples.txt",
        ("blockmedian", "I"): "gmt blockmedian points.txt -R148/162/14/26 -I10m > blocks.txt",
        ("blockmedian", "R"): "gmt blockmedian points.txt -R148/162/14/26 -I10m > blocks.txt",
        ("surface", "I"): "gmt surface blocks.txt -R148/162/14/26 -I10m -Gsurf.nc",
        ("surface", "G"): "gmt surface blocks.txt -R148/162/14/26 -I10m -Gsurf.nc",
        ("grdcontour", "C"): "gmt grdcontour cut.nc -R148/162/14/26 -JM12c -C1000 -W0.6p",
        ("surface", "C"): "gmt surface points.txt -R120/160/5/33 -I10m -C0.1 -Gsurf.nc",
        ("gmtmath", "C"): "gmt gmtmath -C2 table.txt 2 MUL = out.txt",
        ("grdcontour", "C"): "gmt grdcontour cut.nc -R148/162/14/26 -JM12c -C250 -A1000",
        ("grdgradient", "A"): "gmt grdgradient cut.nc -A315 -Nt1 -Gshade.nc",
        ("colorbar", "C"): "gmt colorbar -Cgeo -DJBC+w12c/0.35c+h",
    }
    if (name, flag) in known:
        return known[(name, flag)]
    if built:
        return built
    if role == "cpt":
        return f"片段，不是完整命令：gmt {name} -Cgeo"
    if role == "region":
        return f"片段，不是完整命令：gmt {name} -R120/160/5/33"
    if role == "projection":
        return f"片段，不是完整命令：gmt {name} -JM12c"
    if usage_line:
        text = usage_line if usage_line.startswith("gmt") else "gmt " + usage_line
        if len(text.split()) <= 3:
            return "片段，不是完整命令：" + text
        return text
    return f"片段，不是完整命令：gmt {name} -{flag}"


def consumed_flags(name: str) -> set[str]:
    """已经做成专用控件的字母，不再做一遍原始输入框。"""
    used = set()
    if binds_region(name):
        used.add("R")
    if binds_projection(name):
        used.add("J")
    if binds_cpt(name):
        used.add("C")
    return used
