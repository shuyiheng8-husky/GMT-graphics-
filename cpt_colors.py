# -*- coding: utf-8 -*-
"""从 GMT 的 CPT 文件读取真实颜色。不使用固定色带。"""
from __future__ import annotations

import colorsys
import shutil
from pathlib import Path

_NAMES = {
    "black": (0, 0, 0), "white": (255, 255, 255), "red": (255, 0, 0),
    "green": (0, 255, 0), "blue": (0, 0, 255), "yellow": (255, 255, 0),
    "cyan": (0, 255, 255), "magenta": (255, 0, 255), "gray": (128, 128, 128),
    "grey": (128, 128, 128), "orange": (255, 165, 0), "brown": (165, 42, 42),
    "navy": (0, 0, 128), "purple": (128, 0, 128),
}

_LIB: list[dict] | None = None


def _num(tok: str) -> float | None:
    try:
        return float(tok)
    except ValueError:
        return None


def _rgb_of(parts: list[float], model: str) -> tuple[int, int, int]:
    """GMT 的 r/g/b 按 0–255 记。1/0/0 是 (1,0,0)，不是纯红。HSV 才用 0–1 的饱和度和明度。"""
    if model == "hsv" and len(parts) >= 3:
        h, s, v = parts[0], parts[1], parts[2]
        if h > 1:
            h = (h % 360) / 360.0
        if s > 1:
            s = s / 100.0 if s > 1 else s
        if v > 1:
            v = v / 100.0 if v > 1 else v
        r, g, b = colorsys.hsv_to_rgb(max(0, min(1, h)), max(0, min(1, s)), max(0, min(1, v)))
        return int(round(r * 255)), int(round(g * 255)), int(round(b * 255))
    vals = [int(round(max(0, min(255, p)))) for p in parts[:3]]
    while len(vals) < 3:
        vals.append(vals[-1] if vals else 0)
    return vals[0], vals[1], vals[2]


def _color_at(tokens: list[str], i: int, model: str) -> tuple[tuple[int, int, int], int]:
    tok = tokens[i]
    low = tok.lower()
    if low in _NAMES:
        return _NAMES[low], i + 1
    if low.startswith("gray") or low.startswith("grey"):
        rest = low[4:]
        n = _num(rest) if rest else None
        if n is None:
            return (128, 128, 128), i + 1
        v = int(round(max(0, min(255, n))))
        return (v, v, v), i + 1
    if "/" in tok:
        parts = [_num(p) for p in tok.split("/")]
        parts = [p for p in parts if p is not None]
        if len(parts) >= 3 and model == "hsv":
            return _hsv_parts(parts[:3]), i + 1
        if len(parts) >= 3:
            return _rgb_of(parts[:3], model), i + 1
        if len(parts) == 1:
            v = _rgb_of([parts[0], parts[0], parts[0]], "rgb")
            return v, i + 1
    a = _num(tok)
    b = _num(tokens[i + 1]) if i + 1 < len(tokens) else None
    c = _num(tokens[i + 2]) if i + 2 < len(tokens) else None
    if a is not None and b is not None and c is not None:
        return _rgb_of([a, b, c], model), i + 3
    if a is not None:
        v = _rgb_of([a, a, a], "rgb")
        return v, i + 1
    return (128, 128, 128), i + 1


def parse_cpt_full(text: str) -> dict:
    model = "rgb"
    segs = []
    specials: dict[str, tuple[int, int, int]] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            up = line.upper()
            if "COLOR_MODEL" in up and "HSV" in up:
                model = "hsv"
            continue
        if line[0] in "BFNbfn" and (len(line) == 1 or line[1].isspace()):
            tokens = line.split()
            if len(tokens) >= 2:
                col, _ = _color_at(tokens, 1, model)
                if model == "hsv" and col and isinstance(col[0], float):
                    col = _hsv_to_rgb(col)
                specials[tokens[0].upper()] = col
            continue
        tokens = line.split()
        if not tokens:
            continue
        z0 = _num(tokens[0])
        if z0 is None:
            continue
        c0, j = _color_at(tokens, 1, model)
        if j < len(tokens):
            z1 = _num(tokens[j])
            if z1 is not None and j + 1 < len(tokens):
                c1, _ = _color_at(tokens, j + 1, model)
                segs.append((z0, c0, z1, c1))
                continue
        segs.append((z0, c0, z0, c0))
    return {"segments": segs, "specials": specials, "model": model}


def parse_cpt(text: str) -> list[tuple[float, tuple[int, int, int], float, tuple[int, int, int]]]:
    return parse_cpt_full(text)["segments"]


def _hsv_parts(parts: list[float]) -> tuple[float, float, float]:
    h, s, v = parts[0], parts[1], parts[2]
    if h > 1:
        h = (h % 360.0) / 360.0
    if s > 1:
        s = s / 100.0
    if v > 1:
        v = v / 100.0
    return max(0.0, min(1.0, h)), max(0.0, min(1.0, s)), max(0.0, min(1.0, v))


def _hsv_to_rgb(hsv: tuple[float, float, float]) -> tuple[int, int, int]:
    r, g, b = colorsys.hsv_to_rgb(*hsv)
    return int(round(r * 255)), int(round(g * 255)), int(round(b * 255))


def sample_segments(segs: list, n: int = 96, model: str = "rgb") -> list[tuple[int, int, int]]:
    if not segs:
        return [(160, 160, 160)] * n
    z0 = segs[0][0]
    z1 = segs[-1][2]
    if z1 <= z0:
        # 归一化色标或单点：按色段顺序铺开，不把全部采样挤成同一种颜色
        out = []
        for i in range(n):
            t = i / max(1, n - 1)
            k = min(len(segs) - 1, int(t * len(segs)))
            seg = segs[k]
            local = (t * len(segs)) - k
            out.append(_blend(seg[1], seg[3], local, model))
        return out
    out = []
    for i in range(n):
        z = z0 + (z1 - z0) * (i / max(1, n - 1))
        col = segs[-1][3]
        for a, c0, b, c1 in segs:
            if z <= b or a == segs[-1][0]:
                span = b - a
                t = 0 if span == 0 else max(0, min(1, (z - a) / span))
                col = _blend(c0, c1, t, model)
                if z <= b:
                    break
        out.append(col)
    return out


def _blend(a, b, t: float, model: str) -> tuple[int, int, int]:
    if model == "hsv":
        return _hsv_to_rgb(tuple(a[i] + (b[i] - a[i]) * t for i in range(3)))
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def _share_cpt(root: Path) -> Path | None:
    p = root / "gmt" / "share" / "cpt"
    return p if p.is_dir() else None


def _entry(path: Path, cpt_root: Path, group: str) -> dict:
    rel = path.relative_to(cpt_root).as_posix()
    value = rel[:-4] if rel.lower().endswith(".cpt") else rel
    text = path.read_text(encoding="utf-8", errors="replace")
    parsed = parse_cpt_full(text)
    segs = parsed["segments"]
    zrange = ""
    if segs and segs[-1][2] != segs[0][0]:
        zrange = f"{segs[0][0]:g} – {segs[-1][2]:g}"
    return {
        "value": value,
        "name": path.stem,
        "source": "内置" if group != "自定义" else "自定义",
        "group": group,
        "path": str(path),
        "samples": sample_segments(segs, model=parsed["model"]),
        "stops": len(segs),
        "zrange": zrange,
        "specials": parsed["specials"],
    }


def load_library(root: Path, extra: Path | None = None) -> list[dict]:
    global _LIB
    items: list[dict] = []
    seen = set()
    cpt_root = _share_cpt(root)
    if cpt_root:
        for f in sorted(cpt_root.glob("*.cpt")):
            item = _entry(f, cpt_root, "常用")
            if item["value"] not in seen:
                seen.add(item["value"])
                items.append(item)
        for d in sorted([p for p in cpt_root.iterdir() if p.is_dir()], key=lambda p: p.name.lower()):
            for f in sorted(d.rglob("*.cpt")):
                item = _entry(f, cpt_root, d.name)
                if item["value"] not in seen:
                    seen.add(item["value"])
                    items.append(item)
    user = extra or (root / "cpt_user")
    if user.is_dir():
        for f in sorted(user.glob("*.cpt")):
            item = _entry(f, user, "自定义")
            item["value"] = "cpt_user/" + f.stem
            item["source"] = "自定义"
            seen.add(item["value"])
            items.append(item)
    _LIB = items
    return items


def library(root: Path) -> list[dict]:
    if _LIB is None:
        return load_library(root)
    return _LIB


def find(root: Path, value: str) -> dict | None:
    value = (value or "").strip()
    if not value:
        return None
    items = library(root)
    for item in items:
        if item["value"] == value:
            return item
    path = Path(value)
    if path.is_file():
        segs = parse_cpt(path.read_text(encoding="utf-8", errors="replace"))
        return {"value": value, "name": path.stem, "group": "文件", "source": "文件", "path": str(path), "samples": sample_segments(segs), "stops": len(segs)}
    named = [item for item in items if item["name"] == value or item["name"] == Path(value).name]
    if len(named) == 1:
        return named[0]
    return None


def resolve_for_gmt(root: Path, value: str) -> str:
    """自定义色标必须变成实际文件。内置色标仍用 GMT 认识的名字。"""
    value = (value or "").strip()
    if not value:
        return value
    if Path(value).is_file():
        return str(Path(value).resolve())
    item = find(root, value)
    if item and item.get("source") == "自定义" and item.get("path"):
        return str(Path(item["path"]).resolve())
    return value


def import_cpt(src: Path, root: Path, replace: bool = False) -> dict:
    src = Path(src)
    if not src.is_file():
        raise FileNotFoundError(str(src))
    text = src.read_text(encoding="utf-8", errors="replace")
    parsed = parse_cpt_full(text)
    if not parsed["segments"]:
        raise ValueError("这个文件里没有读到色标色段")
    dest_dir = root / "cpt_user"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / src.name
    if dest.exists() and not replace:
        raise FileExistsError(f"已经有同名色标 {dest.name}。要替换请确认后再导入。")
    shutil.copyfile(src, dest)
    load_library(root)
    found = find(root, "cpt_user/" + src.stem)
    if not found:
        raise RuntimeError("导入后没有在列表里找到这个色标")
    return found
