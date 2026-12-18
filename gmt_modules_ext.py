#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""All-module parameter-panel runner for GMT GUI."""
from __future__ import annotations

import json
import os
import re
import shlex
import compat67
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path

SAFE_FLAG = re.compile(r"^[A-Za-z]$")
SAFE_VAL = re.compile(r"^[\w./:+@%,\-\\ =\[\]\|]*$", re.UNICODE)


def _non_ascii(text: str) -> bool:
    return any(ord(ch) > 127 for ch in str(text))


def kill_tree(proc: subprocess.Popen) -> None:
    """连同 GMT 拉起的 gswin64c/ffmpeg 一起结束；只杀 gmt.exe 会留下孤儿进程继续占 CPU。"""
    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    else:
        proc.kill()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()


def session_dir(env: dict) -> Path | None:
    name = env.get("GMT_SESSION_NAME")
    if not name:
        return None
    user = env.get("GMT_USERDIR") or str(Path.home() / ".gmt")
    return Path(user) / "sessions" / f"gmt_session.{name}"


def abandon_session(gmt: str, cwd: Path, env: dict, timeout: int = 60) -> None:
    """出错后收掉现代模式会话，不再出图。

    直接删掉会话目录；出错时图多半是空的，走 gmt end 会卡在 Ghostscript 裁边上。
    找不到会话目录时才退回 gmt end，并在超时后连子进程一起结束。
    """
    sdir = session_dir(env)
    if sdir is not None and sdir.is_dir():
        shutil.rmtree(sdir, ignore_errors=True)
        if not sdir.exists():
            return
    proc = subprocess.Popen([gmt, "end"], cwd=str(cwd), env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        kill_tree(proc)


# ------------------------------------------------------------------ 运行前检查与结果判读
_CRASH_CODES = {
    0xC0000005: "访问越界（0xC0000005）",
    0xC0000409: "栈缓冲区检查失败（0xC0000409）",
    0xC00000FD: "栈溢出（0xC00000FD）",
    0xC0000374: "堆损坏（0xC0000374）",
}
_FATAL_MARKERS = ("[ERROR]", "Error returned from GMT API")
_BENIGN_ERRORS = re.compile(r"\[ERROR\]: (Process FZ cross-profile|Read FZ analysis file|Perform primary filtering$|Process FZ .* \[segment [0-9]+\]$|Save FZ blend results to )")


def judge_result(name: str, code: int, err: str) -> tuple[int, str, str]:
    """把 GMT 的退出码和错误输出判成 (有效退出码, 补充说明, 类别)。

    类别：ok / stderr_error（退出码 0 但输出了错误，结果不可信）/ crash / silent（非零退出且无任何说明）。
    """
    ucode = code & 0xFFFFFFFF if code < 0 and code != -9 else code
    if ucode in _CRASH_CODES:
        return code, (f"GMT {name} 程序崩溃：{_CRASH_CODES[ucode]}，没有给出任何说明。"
                      "这是捆绑 GMT 自身的缺陷；即使已生成输出文件，内容也可能不完整，请核对后再用，"
                      "或换一组参数、改用其他模块。"), "crash"
    if code < 0 or re.search(r"Caught signal number|Segmentation fault|double free|Assertion .+ failed", err or ""):
        return code or 1, f"GMT {name} 异常终止（{code}），不能使用可能残缺的产物。", "crash"
    if code == 0:
        bad = next((ln.strip() for ln in (err or "").splitlines()
                    if any(m in ln for m in _FATAL_MARKERS) and not _BENIGN_ERRORS.search(ln)), "")
        if bad:
            return 1, f"GMT {name} 退出码为 0，但输出了错误：{bad[:200]}。结果没有正确写出，按失败处理。", "stderr_error"
        return 0, "", "ok"
    if not (err or "").strip():
        return code, (f"GMT {name} 失败（退出码 {code}），没有给出原因。"
                      "常见原因：输入点太少或全部重复、文件被截断、参数组合不被支持。"), "silent"
    return code, "", "ok"


def _input_files(args: list[str], cwd: Path | None) -> list[Path]:
    out = []
    for a in args:
        a = str(a)
        if a.startswith("-") or "=" in a:
            continue
        p = Path(a)
        if not p.is_absolute() and cwd is not None:
            p = Path(cwd) / p
        if p.is_file():
            out.append(p)
    return out


def _table_rows(path: Path, ncol: int) -> list[tuple[float, ...]]:
    rows = []
    for line in path.read_text("utf-8", "replace").splitlines():
        s = line.strip()
        if not s or s[0] in "#>":
            continue
        parts = s.replace(",", " ").split()
        try:
            rows.append(tuple(float(v) for v in parts[:ncol]))
        except ValueError:
            continue
    return [r for r in rows if len(r) == ncol]


def depth_range(fields: dict) -> tuple[float,float]:
    """Read untransformed text tables only. Never guess post-transform depth columns."""
    import math
    if fields.get("src_table")=="link" or fields.get("extra_args") or any(
            _flag_active(fields,k) for k in ("i","b","e","q","h","d")):
        raise ValueError("已启用上游数据或读表选项，请按处理后的深度手动设置色带范围。")
    path=Path(fields.get("table_path") or "")
    if not path.is_file():
        raise ValueError("请先选择震源目录。")
    low,high=0.0,math.inf
    if _flag_active(fields,"D"):
        low,high=map(float,fields["opt_D"].split("/"))
    start,end=math.inf,-math.inf
    with path.open("r",encoding="utf-8-sig",errors="replace") as stream:
        for number,line in enumerate(stream,1):
            line=line.strip()
            if not line or line.startswith(("#",">")):
                continue
            try:
                depth=float(line.replace(","," ").split()[2])
            except (ValueError,IndexError):
                raise ValueError(f"第 {number} 行无法读取深度，请检查列顺序或表头。") from None
            if math.isfinite(depth) and low<=depth<=high:
                start,end=min(start,depth),max(end,depth)
    if not start<end:
        raise ValueError("需要至少两个不同的有效深度才能按范围分级。")
    return start,end


def _opt(args: list[str], flag: str) -> str | None:
    for a in args:
        a = str(a)
        if a.startswith("-" + flag):
            return a[2:]
    return None


def _lead_number(text: str | None) -> float | None:
    m = re.match(r"\s*([+-]?\d+(?:\.\d*)?(?:[eE][+-]?\d+)?)", text or "")
    return float(m.group(1)) if m else None


def _collinear(pts: list[tuple[float, float]]) -> bool:
    if len(pts) < 3:
        return True
    x0, y0 = pts[0]
    far = max(pts, key=lambda p: (p[0] - x0) ** 2 + (p[1] - y0) ** 2)
    dx, dy = far[0] - x0, far[1] - y0
    scale = (dx * dx + dy * dy) or 1.0
    return all(abs(dx * (p[1] - y0) - dy * (p[0] - x0)) <= 1e-9 * scale for p in pts)


def _sac_header_ok(path: Path) -> bool:
    blob = path.read_bytes()[:632]
    if len(blob) < 632:
        return False
    import struct
    return any(struct.unpack(fmt, blob[304:308])[0] == 6 for fmt in ("<i", ">i"))


def _segy_problem(path: Path) -> str:
    import struct
    blob = path.read_bytes()
    if len(blob) < 3600 + 240:
        return "文件不到 3840 字节，没有完整的卷头和第一道"
    ns_bin = struct.unpack(">H", blob[3220:3222])[0]
    fmt = struct.unpack(">H", blob[3224:3226])[0]
    bps = {1: 4, 2: 4, 3: 2, 5: 4, 8: 1}.get(fmt, 4)
    pos, k = 3600, 0
    while pos < len(blob):
        if pos + 240 > len(blob):
            return f"第 {k + 1} 道的道头不完整，文件被截断"
        ns = struct.unpack(">H", blob[pos + 114:pos + 116])[0] or ns_bin
        pos += 240 + ns * bps
        k += 1
        if pos > len(blob):
            return f"第 {k} 道只有部分采样（应 {ns} 个），文件被截断"
    return ""


_DOC_TOPICS = {"gmt", "gmt.conf", "cookbook", "tutorial", "gallery", "api", "settings", "defaults",
               "anim", "animations", "changes", "proj-codes", "colorbar", "cpt", "modern", "classic"}
_MODULE_NAMES: set[str] = set()


def _app_roots() -> list[Path]:
    import sys
    roots = [Path(__file__).resolve().parent]
    if getattr(sys, "frozen", False):
        roots.insert(0, Path(sys.executable).resolve().parent)
    return roots


def _module_names() -> set[str]:
    if not _MODULE_NAMES:
        for root in _app_roots():
            try:
                _MODULE_NAMES.update(m["name"] for m in load_catalog(root).get("modules", []))
            except (OSError, ValueError, KeyError):
                continue
            if _MODULE_NAMES:
                break
    return _MODULE_NAMES


def preflight(name: str, args: list[str], cwd: Path | None = None, gmt: str | None = None,
              env: dict | None = None) -> list[str]:
    """运行前拦下 GMT 会默默算错、崩溃或卡死的输入。返回提示列表；不能运行时抛出 RuntimeError。"""
    args = [str(a) for a in args]
    files = _input_files(args, cwd)
    notes: list[str] = []

    if name == "mgd77sniffer" and gmt:
        for token in args:
            if token.startswith("-"):
                continue
            path = Path(token)
            if not path.is_absolute() and cwd:
                path = Path(cwd) / path
            if not path.is_file() and re.fullmatch(r"[a-zA-Z0-9_-]+", token):
                located = subprocess.run([gmt,"mgd77path",token],cwd=cwd,env=env,
                    capture_output=True,timeout=20,text=True,errors="replace")
                if not located.returncode and located.stdout.strip():
                    path = Path(located.stdout.strip().splitlines()[0])
            if path.is_file() and path.suffix.lower()==".mgd77":
                with path.open("rb") as stream:
                    for _ in range(24):
                        stream.readline()
                    count = sum(1 for _ in range(3) if stream.readline().strip())
                if count < 3:
                    raise RuntimeError(f"{path.name} 只有 {count} 条航迹记录，不能可靠进行三点异常检查。请提供更长的航迹。")

    if name == "begin" and env:
        active = session_dir(env)
        if active and (active / "gmt.session").is_file():
            raise RuntimeError("已有绘图会话，先用 end 结束当前图组，或用 figure 新增图件。")
    if name in ("grdfft", "grdvs30") and gmt and not any(a.startswith("-R") for a in args):
        for grid in files:
            if grid.suffix.lower() not in {".nc", ".grd"}:
                continue
            info = subprocess.run([gmt, "grdinfo", str(grid), "-Cn", "-M"], cwd=cwd, env=env,
                                  capture_output=True, timeout=90, text=True, errors="replace")
            for line in info.stdout.splitlines():
                columns = line.split()
                if info.returncode == 0 and len(columns) == 17 and columns[14].isdigit() and int(columns[14]):
                    if name == "grdvs30":
                        raise RuntimeError(f"{grid.name} 有 {columns[14]} 个 NaN。缺测地形可能被误算成有效 Vs30，请先裁出有效区域或完成缺测处理。")
                    raise RuntimeError(f"{grid.name} 有 {columns[14]} 个 NaN。请先检查缺测范围并补齐，不能直接做傅里叶变换。")
    if files and not any(a.startswith(("-bi", "-i", "-h", "-:")) for a in args):
        if name in {"mask", "fzanalyzer"} and not any(f.stat().st_size for f in files):
            raise RuntimeError(f"{name} 的输入文件为空，请提供有效记录。")
        if len(files) == 1 and files[0].suffix.lower() in {".txt", ".xyz", ".csv", ".tsv"}:
            if name == "contour" and not any(a.startswith("-E") for a in args):
                points = sorted(set(_table_rows(files[0], 2)))
                if len(points) < 3 or _collinear(points):
                    raise RuntimeError("contour 需要至少三个不共线的有效点才能构建三角网。")
            if name in ("meca", "coupe") and any(a.startswith("-Sa") for a in args) and "-Fo" not in args:
                if not _table_rows(files[0], 7):
                    raise RuntimeError(f"{name} -Sa 需要 X、Y、深度、走向、倾角、滑动角和震级七列。")
            if name == "ternary" and not any(sum(r) != 0 for r in _table_rows(files[0], 3)):
                raise RuntimeError("ternary 没有可归一化的记录，三个分量的和不能为零。")
    if name == "x2sys_solve" and files and not files[0].stat().st_size:
        raise RuntimeError("交叉点表为空，无法求解测线改正量。")

    if name == "docs":
        topic = next((a for a in args if not a.startswith("-")), "")
        if topic and topic.lower() not in _DOC_TOPICS and topic not in _module_names():
            raise RuntimeError(f"没有名为“{topic}”的 GMT 模块或文档页。请填写模块名（如 coast）或 "
                               "gmt.conf、cookbook、tutorial、gallery、api 之一。")

    if name == "subplot" and args[:1] == ["set"] and env:
        sdir = session_dir(env)
        layouts = sorted(sdir.glob("gmt.subplot.*"), key=lambda p: p.stat().st_mtime) if sdir and sdir.is_dir() else []
        target = next((a for a in args[1:] if not a.startswith("-")), None)
        if layouts and target:
            row = next((ln.split() for ln in layouts[-1].read_text("utf-8", "replace").splitlines()
                        if ln.strip() and not ln.startswith("#")), [])
            nrow, ncol = (int(row[3]), int(row[4])) if len(row) > 4 else (0, 0)
            try:
                parts = [int(v) for v in target.split(",")]
            except ValueError:
                parts = []
            bad = (len(parts) == 1 and not 0 <= parts[0] < nrow * ncol) or \
                  (len(parts) == 2 and not (0 <= parts[0] < nrow and 0 <= parts[1] < ncol))
            if nrow and bad:
                raise RuntimeError(f"当前子图布局是 {nrow}×{ncol}，面板编号从 0 起，最大为 {nrow * ncol - 1}"
                                   f"（或行,列 不超过 {nrow - 1},{ncol - 1}），所选面板 {target} 越界。")

    if name == "gmtvector":
        op = _opt(args, "T")
        if op and op[:1] in "aDdsx":
            raise RuntimeError(f"捆绑的 GMT 6.7.0 在做 gmtvector 两向量运算（-T{op[:1]}）时会直接崩溃（0xC0000409），"
                               "得不到结果。可改用 -Tp（大圆极点）、-Tr（旋转）、-Tt（平移）或不加 -T 做坐标换算。")
        if "-Ci" in args and "-Co" not in args:
            for f in files:
                for i, r in enumerate(_table_rows(f, 3), 1):
                    if r == (0.0, 0.0, 0.0):
                        raise RuntimeError(f"{f.name} 第 {i} 行是零向量，没有方向，无法换算成经纬度"
                                           "（GMT 会输出 0/0 这个假位置）。")

    if name in ("gmtflexure", "grdflexure"):
        te = _lead_number(_opt(args, "E"))
        if te is not None and te < 0:
            raise RuntimeError(f"{name} 的弹性厚度 -E 不能为负（当前 {te:g}）。请填写 0 或正数，例如 -E10k。")

    if name == "fitcircle" and files:
        n = len(set(_table_rows(files[0], 2)))
        if n < 2:
            raise RuntimeError(f"fitcircle 至少需要 2 个不同的点才能拟合大圆或小圆，当前只有 {n} 个。")

    if name in ("sphdistance", "sphinterpolate", "sphtriangulate", "triangulate") and files:
        pts = sorted(set(_table_rows(files[0], 2)))
        if name == "sphdistance" and len(pts) == 2:
            try:
                supported = compat67.two_sites([str(a) for a in args],Path(cwd or "."))
            except (OSError,ValueError) as exc:
                raise RuntimeError(str(exc)) from exc
            if not supported:
                raise RuntimeError("当前只有 2 个不重合的站点。请同时填写 -R、-I 和 -G，以 -Lk 计算千米距离。")
        elif len(pts) < 3:
            raise RuntimeError(f"{name} 至少需要 3 个不重合的点，当前只有 {len(pts)} 个（重复点只算一次）。")
        if name == "triangulate" and _collinear(pts):
            raise RuntimeError("triangulate 的输入点全部共线，无法组成三角形。")

    if name == "trend2d" and files:
        n_model = int(_lead_number(_opt(args, "N")) or 0)
        pts = sorted(set(_table_rows(files[0], 2)))
        if n_model >= 3 and _collinear(pts):
            raise RuntimeError(f"trend2d -N{n_model} 需要 x、y 两个方向的变化，但输入点全部共线，平面趋势欠定。")

    if name == "gravprisms" and files and _opt(args, "C") is None:
        for i, r in enumerate(_table_rows(files[0], 4), 1):
            if r[2] > r[3]:
                raise RuntimeError(f"gravprisms 第 {i} 个棱柱的底 z_lo={r[2]:g} 高于顶 z_hi={r[3]:g}。"
                                   "格式是 x y z_lo z_hi …，请交换这两列。")

    if name == "sac":
        for f in files:
            if not _sac_header_ok(f):
                raise RuntimeError(f"{f.name} 没有有效的 632 字节 SAC 头段（版本号不是 6），不是 SAC 文件或已损坏。")

    if name in ("segy", "segyz", "segy2grd"):
        for f in files:
            if f.suffix.lower() in (".segy", ".sgy", ".seg"):
                why = _segy_problem(f)
                if why:
                    raise RuntimeError(f"{f.name}：{why}。GMT 读到这里会直接退出且不说明原因。")

    if name == "surface":
        t = _opt(args, "T")
        if t is not None:
            v = _lead_number(t.lstrip("bi"))
            if v is not None and not 0 <= v <= 1:
                raise RuntimeError(f"surface 张力 -T 必须在 0 到 1 之间，当前 {v:g}。")

    if name == "grdredpol":
        c = _opt(args, "C")
        if c and "/" in c:
            dip = _lead_number(c.split("/")[1])
            if dip is not None and abs(dip) < 15:
                notes.append(f"倾角 {dip:g}° 接近赤道，化极在低纬度很不稳定，结果会放大南北向噪声，请谨慎解释。")

    if name == "grdgravmag3d" and gmt:
        grids = [f for f in files if f.suffix.lower() in (".nc", ".grd")]
        if len(grids) >= 2:
            infos = []
            for g in grids[:2]:
                p = subprocess.run([gmt, "grdinfo", "-C", str(g)], capture_output=True, text=True, env=env,
                                   timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                infos.append(p.stdout.split()[1:5] + p.stdout.split()[7:11])
            if infos[0] != infos[1]:
                raise RuntimeError("grdgravmag3d 的顶、底两个界面网格范围或间距不同，GMT 会按错位的节点计算。"
                                   "请先用 grdsample 把两张网格重采样到同一范围和间距。")
    return notes


def _xml_escape_file(src: Path, dest: Path) -> bool:
    text = src.read_text("utf-8", "replace")
    if not any(ch in text for ch in "&<>"):
        return False
    lines = []
    for line in text.splitlines():
        head, body = (">", line[1:]) if line.startswith(">") else ("", line)
        body = re.sub(r"&(?!(?:amp|lt|gt|quot|apos|#\d+);)", "&amp;", body)
        lines.append(head + body.replace("<", "&lt;").replace(">", "&gt;"))
    dest.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return True


def finalize_args(name: str, args: list[str], uploads: Path, job: str) -> list[str]:
    """模块特有的参数修正，界面上无法表达或 GMT 有已知问题的地方。"""
    if name == "docs":
        # 捆绑 GMT 的本地文档地址写死为编译机路径 c:/programs/gmt6/...，并不存在，只能用 -S 在线页
        lead = [f for f in ("-Q", "-S") if f in args or f == "-S"]
        args = lead + [a for a in args if a not in ("-Q", "-S")]
    if name == "gmt2kml" and job != "preview":
        for i, a in enumerate(args):
            p = Path(str(a))
            if not str(a).startswith("-") and p.is_file():
                dest = Path(uploads) / f"{job}_xmlsafe_{p.name}"
                if _xml_escape_file(p, dest):
                    args[i] = str(dest)
                break
    return args


# 中文字形：GMT 6.7 自带的 PostScript 字体没有汉字，Ghostscript 也找不到 “Microsoft YaHei”。
# 做法：在 ASCII 的中转目录里放 PSL_custom_fonts.txt（GMT_USERDIR 读它）和 Ghostscript 的 cidfmap，
# 把字体名 AppCJK 指到系统里的中文字体文件；文字按系统代码页 GBK 编码交给 GMT（stage_call 已这样编码），
# 所以用 GBK-EUC-H。
CJK_FONT = "AppCJK--GBK-EUC-H"
_CJK_DONE: dict[str, str] = {}


def _cjk_font_file() -> Path | None:
    cands: list[Path] = []
    if os.name == "nt":
        wf = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        cands += [wf / n for n in ("msyh.ttc", "simhei.ttf", "simsun.ttc")]
    for root in _app_roots():
        cands.append(root / "fonts" / "NotoSansCJKsc-Regular.ttf")
    cands += [Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
              Path("/usr/share/fonts/truetype/wqy/wqy-microhei.ttc")]
    return next((c for c in cands if c.is_file()), None)


def cjk_env() -> dict[str, str]:
    """返回画中文所需的 GMT_USERDIR / GS_LIB；找不到中文字体时返回空字典。"""
    if "ready" in _CJK_DONE:
        return {k: v for k, v in _CJK_DONE.items() if k != "ready"}
    custom = os.environ.get("GMT_APP_CJK_FONT")
    font = Path(custom) if custom else (_cjk_font_file() if os.name == "nt" else None)
    if font and not font.is_file():
        font = None
    if font is None:
        _CJK_DONE["ready"] = ""
        return {}
    try:
        base = _stage_root()
    except RuntimeError:
        _CJK_DONE["ready"] = ""
        return {}
    home, gs = base / "gmt_home", base / "gs_font"
    home.mkdir(parents=True, exist_ok=True)
    gs.mkdir(parents=True, exist_ok=True)
    if _non_ascii(str(font)):
        local = gs / ("AppCJK" + font.suffix)
        if not local.is_file() or local.stat().st_size != font.stat().st_size:
            shutil.copy2(font, local)
        font = local
    fonts_txt = "AppCJK--GBK-EUC-H\t0.700\t1\nAppCJK--UniGB-UTF8-H\t0.700\t1\n"
    if not (home / "PSL_custom_fonts.txt").is_file() or (home / "PSL_custom_fonts.txt").read_text("ascii", "replace") != fonts_txt:
        (home / "PSL_custom_fonts.txt").write_text(fonts_txt, encoding="ascii")
    sub = "/SubfontID 0 " if font.suffix.lower() == ".ttc" else ""
    cid = f"/AppCJK << /FileType /TrueType /Path ({font.as_posix()}) {sub}/CSI [(GB1) 5] >> ;\n"
    if not (gs / "cidfmap").is_file() or (gs / "cidfmap").read_text("ascii", "replace") != cid:
        (gs / "cidfmap").write_text(cid, encoding="ascii")
    dirs = [str(gs)]
    cmap = Path("/usr/share/poppler/cMap/Adobe-GB1")
    if os.name != "nt" and cmap.is_dir():
        resources = gs / "Resource"
        resources.mkdir(exist_ok=True)
        if not (resources / "CMap").exists():
            (resources / "CMap").symlink_to(cmap, target_is_directory=True)
        dirs.append(str(resources))
    _CJK_DONE.update(ready="1", GMT_USERDIR=str(home), GS_LIB=os.pathsep.join(dirs))
    return {"GMT_USERDIR": str(home), "GS_LIB": os.pathsep.join(dirs)}


def apply_cjk_env(env: dict) -> dict:
    """把中文字体目录并进 GMT 环境；调用方自己设过 GMT_USERDIR 的不改。"""
    fonts = cjk_env()
    if not fonts:
        return env
    env.setdefault("GMT_USERDIR", fonts["GMT_USERDIR"])
    old = env.get("GS_LIB", "")
    if fonts["GS_LIB"] not in old.split(os.pathsep):
        env["GS_LIB"] = fonts["GS_LIB"] + (os.pathsep + old if old else "")
    return env


def cjk_font_args() -> list[str]:
    f = CJK_FONT if os.name == "nt" else "AppCJK--UniGB-UTF8-H"
    # 刻度字体不动：中文字体里没有 GMT 画度符号用的环形字形，换了会变成乱码
    return ["set", "FONT_TITLE", f"16p,{f},black", "FONT_LABEL", f"12p,{f},black"]


def _stage_root() -> Path:
    if os.name != "nt":
        import tempfile
        return Path(tempfile.gettempdir()) / f"gmt_stage_{os.getuid()}"
    for cand in (Path(r"C:\Users\Public\gmt_stage"), Path(r"C:\gmt_stage")):
        if not _non_ascii(str(cand)):
            cand.mkdir(parents=True, exist_ok=True)
            return cand
    raise RuntimeError("找不到纯 ASCII 的临时目录，GMT 无法直接打开中文路径")


_OUTPUT_FLAGS = ("-G", "-D", "-A", "-F", "-T", "-W", "-M", "-N", "-S")

_PATH_SUFFIXES = (
    ".grd", ".nc", ".cpt", ".txt", ".dat", ".tsv", ".csv", ".xyz",
    ".png", ".pdf", ".jpg", ".jpeg", ".tif", ".tiff", ".gif",
)


def _looks_like_path(text: str) -> bool:
    """路径里有分隔符或文件后缀。-Baf+t标题 这种修饰不是路径。"""
    if any(sep in text for sep in ("/", "\\")) or (len(text) > 2 and text[1] == ":"):
        return True
    head = text.split("+", 1)[0]
    return head.lower().endswith(_PATH_SUFFIXES)


def classify_token(token: str) -> str:
    """text 原样保留。infile 是已有文件。outfile 是要写出的路径。"""
    token = str(token)
    if len(token) > 2 and token[0] == "-" and token[1].isalpha():
        body = token[2:]
        if Path(body).is_file():
            return "infile"
        if _looks_like_path(body):
            return "missing"
        return "text"
    if Path(token).is_file():
        return "infile"
    if _looks_like_path(token):
        return "missing"
    return "text"


def _drive_path(token: str) -> bool:
    body = token[2:] if len(token) > 2 and token[0] == "-" and token[1].isalpha() else token
    return Path(body).is_absolute() or bool(re.match(r"^[A-Za-z]:[\\/]", body))


def _nocolon_path(token: str, cwd: Path) -> str:
    """x2sys 把文件名里的 ':' 当成时间列分隔符，D:\\… 这种路径会被截断，改成相对路径。"""
    prefix = ""
    body = token
    if len(token) > 2 and token[0] == "-" and token[1].isalpha() and re.match(r"^[A-Za-z]:[\\/]", token[2:]):
        prefix, body = token[:2], token[2:]
    p = Path(body)
    cwd = Path(cwd)
    if p.is_file():
        # 相对路径里的 ../ 也会让 x2sys 找不到测线，只认当前目录下的文件名
        dest = cwd / p.name
        if p.resolve() != dest.resolve():
            cwd.mkdir(parents=True, exist_ok=True)
            if dest.exists() and dest.read_bytes() != p.read_bytes():
                dest = cwd / f"x2_{uuid.uuid4().hex[:6]}_{p.name}"
            shutil.copy2(p, dest)
        return prefix + dest.name
    if p.is_absolute() and p.parent.resolve() == cwd.resolve():
        return prefix + p.name
    return token


def stage_call(args: list[str], cwd: Path, module: str = "") -> tuple[list[str], Path, dict]:
    """中文路径先复制到 ASCII 目录再交给 GMT，并记下用户原来的文件。

    args 可以带模块名（run_gmt），也可以只有参数（run_module 传 module）。"""
    cwd = Path(cwd)
    tokens = [str(a) for a in args]
    module = module or (tokens[0] if tokens else "")
    first_is_arg = bool(module) and bool(tokens) and tokens[0] != module
    colon_fix = module.startswith("x2sys_") and any(_drive_path(t) for t in (tokens if first_is_arg else tokens[1:]))
    interesting = _non_ascii(str(cwd)) or any(_non_ascii(t) for t in tokens) or colon_fix
    if not interesting:
        return tokens, cwd, {}
    stage = _stage_root() / ("s" + uuid.uuid4().hex[:10])
    stage.mkdir(parents=True, exist_ok=True)
    mapping: dict[str, str] = {}
    n = 0

    def copy_in(raw: str) -> str:
        nonlocal n
        src = Path(raw)
        if not src.is_file():
            return raw
        n += 1
        dest = stage / f"in{n}{src.suffix.lower() or '.dat'}"
        shutil.copy2(src, dest)
        mapping[str(dest)] = str(src.resolve())
        return str(dest)

    def park_out(raw: str) -> str:
        nonlocal n
        src = Path(raw)
        n += 1
        dest = stage / f"out{n}{src.suffix.lower() or '.dat'}"
        mapping[str(dest)] = str(src)
        return str(dest)

    new_args = []
    for k, token in enumerate(tokens):
        if colon_fix and (k > 0 or first_is_arg) and _drive_path(token):
            new_args.append(_nocolon_path(token, cwd))
            continue
        kind = classify_token(token)
        # 还不存在的中文输出路径（如 -G结果.nc）也要先写到 ASCII 目录，结束后再拷回
        if _non_ascii(token) and ((kind == "missing" and token[:2] in _OUTPUT_FLAGS)
                                  or (module in _GRID_WRITERS and token.startswith("-G"))):
            new_args.append(token[:2] + park_out(token[2:]))
            continue
        if kind in ("text", "missing") or not _non_ascii(token):
            new_args.append(token)
            continue
        if len(token) > 2 and token[0] == "-" and token[1].isalpha():
            body = token[2:]
            new_args.append(token[:2] + (copy_in(body) if kind == "infile" else park_out(body)))
            continue
        new_args.append(copy_in(token) if kind == "infile" else park_out(token))
    work = cwd
    if _non_ascii(str(cwd)):
        work = stage
    (stage / "path_map.txt").write_text(
        "\n".join(f"{k}\t{v}" for k, v in mapping.items()) + f"\n# cwd\t{cwd}\n",
        encoding="utf-8",
    )
    return new_args, work, {"stage": str(stage), "cwd": str(cwd), "map": mapping}


def stage_finish(info: dict) -> None:
    if not info:
        return
    stage = Path(info["stage"])
    orig = Path(info["cwd"])
    orig.mkdir(parents=True, exist_ok=True)
    for src, dest in (info.get("map") or {}).items():
        sp, dp = Path(src), Path(dest)
        if sp.is_file() and sp.name.startswith("out"):
            dp.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(sp, dp)
    if str(stage) != str(orig):
        for item in stage.iterdir():
            if item.is_file() and not item.name.startswith("in") and item.name != "path_map.txt":
                shutil.copy2(item, orig / item.name)
    (orig / "path_map.txt").write_text(Path(stage, "path_map.txt").read_text(encoding="utf-8"), encoding="utf-8")


def require_input_files(module: str, args: list[str]) -> None:
    """输入文件不存在时先用中文说明，免得只看到 GMT 的英文报错。"""
    for tok in [str(a) for a in args]:
        flag = tok[:2] if len(tok) > 2 and tok[0] == "-" and tok[1].isalpha() else ""
        raw = tok[2:] if flag else tok
        if not flag and tok.startswith("-"):
            continue
        # 150/160/15/25 这类范围也带斜杠，只有写成 Windows 路径或带文件后缀的才当文件查
        if flag in _OUTPUT_FLAGS or not ("\\" in raw or (len(raw) > 2 and raw[1] == ":")
                                         or raw.split("+", 1)[0].lower().endswith(_PATH_SUFFIXES)):
            continue
        if not Path(raw).exists():
            raise RuntimeError(f"{module} 找不到输入文件：{raw}（文件不存在，请检查路径）")


def tokenize(val: str) -> list[str]:
    """按引号切参数。保留 Windows 反斜杠，不用 shell。"""
    val = (val or "").strip()
    if not val:
        return []
    try:
        toks = shlex.split(val, posix=False)
    except ValueError as exc:
        raise RuntimeError(f"参数引号不完整: {exc}") from exc
    # -B 的标题、轴标签可以带空格（-BWSne+t西太平洋 测试图），空格后面的词仍属于这个参数
    out: list[str] = []
    for tok in toks:
        prev = out[-1] if out else ""
        if (prev.startswith("-B") and re.search(r"\+[tLlpsSu]", prev) and not tok.startswith("-")
                and not prev.endswith(('"', "'"))):
            out[-1] = prev + " " + tok
            continue
        out.append(tok)
    return out


def load_catalog(root: Path) -> dict:
    p = root / "module_catalog.json"
    if not p.exists():
        return {"modules": [], "groups": [], "module_count": 0}
    from param_guide import attach_magnetic
    return attach_magnetic(json.loads(p.read_text(encoding="utf-8")))


def module_by_name(catalog: dict, name: str) -> dict | None:
    for m in catalog.get("modules", []):
        if m["name"] == name:
            return m
    return None


def _flag_active(fields: dict, flag: str) -> bool:
    """关掉的开关不算。没写开关时，只有非空文字才算打开。"""
    raw = fields.get(f"opt_{flag}_on")
    val = (fields.get(f"opt_{flag}") or "").strip()
    if raw is None or str(raw) == "":
        return bool(val)
    if str(raw).lower() not in ("1", "true", "on", "yes"):
        return False
    return bool(val)


def project_geometry(fields: dict) -> bool:
    """端点模式要 -C 和 -E。方位模式要 -C、-A 和 -L。关掉的旧文字不参与。"""
    if _flag_active(fields, "C") and _flag_active(fields, "E"):
        return True
    if _flag_active(fields, "C") and _flag_active(fields, "A") and _flag_active(fields, "L"):
        return True
    return False


def project_can_generate(fields: dict) -> bool:
    """无表生成测线还必须有点距 -G，否则 GMT 会去等标准输入。"""
    return project_geometry(fields) and _flag_active(fields, "G")


def _resolve_multi_grids(fields: dict, linked: list) -> list[str]:
    """grdtrack 的多张网格。当前选择是文件就只用文件，是连线就只用连线，顺序跟连线一致。"""
    choice = (fields.get("src_grid") or "").strip()
    explicit = (fields.get("infile_path") or "").strip()
    linked = [str(p).strip() for p in linked if str(p).strip()]
    if choice == "file":
        return [explicit] if explicit else []
    if choice == "link":
        return linked
    if explicit and linked:
        raise RuntimeError("grdtrack 同时有网格文件和上游连线，请在参数里选择用哪一个")
    if linked:
        return linked
    return [explicit] if explicit else []


_FRAME_MODS = ("+t", "+g", "+b", "+n", "+o", "+w", "+x", "+y", "+z", "+i")


def split_frame_args(args: list[str]) -> list[str]:
    """显式指定 x、y、z 轴时，保留每根轴的标签与单位。
    - 单独的 -B+tX 与 -BWSne 同时出现时报错，-B+lX 则可以；
    - -BWSne+tX 合法，但 -BWSne+lX（只有轴标签、没有标题）报错。
    所以标题 +t 等边框修饰符放到边框 -B 上；轴标签 +l、单位 +u 等放到第一个间隔 -B 上，没有就用 -Bp。"""
    frame_letters = set("WSENZwsenzlrbtu")
    items = [str(a) for a in args]
    frame_mods, axis_mods = "", ""
    parsed: list[str | None] = []

    def split_mods(text: str) -> None:
        nonlocal frame_mods, axis_mods
        for m in re.findall(r"\+[^+]*", text):
            if m[1:2] in ("l", "L", "p", "s", "S", "u"):
                axis_mods += m
            else:
                frame_mods += m

    for s in items:
        if s.startswith("-B") and len(s) > 2 and "+" in s:
            body = s[2:]
            cut = body.find("+")
            head = body[:cut]
            if re.match(r"^[ps]?[xyz]", head):
                own = []
                for modifier in re.findall(r"\+[^+]*", body[cut:]):
                    if modifier[1:2] in ("l", "L", "p", "s", "S", "u"):
                        own.append(modifier)
                    else:
                        frame_mods += modifier
                parsed.append("-B" + head + "".join(own))
                continue
            split_mods(body[cut:])
            # 纯边框字母的 -B 先原样保留，最后再挂边框修饰符
            parsed.append("-B" + head if head else None)
            continue
        parsed.append(s)
    if not frame_mods and not axis_mods:
        return items
    if frame_mods:
        idx = next((i for i, s in enumerate(parsed) if s and s.startswith("-B") and len(s) > 2
                    and set(s[2:]) <= frame_letters), None)
        if idx is None:
            parsed.append("-B" + frame_mods)
        else:
            parsed[idx] = parsed[idx] + frame_mods
    if axis_mods:
        idx = next((i for i, s in enumerate(parsed) if s and s.startswith("-B") and len(s) > 2
                    and not set(s[2:].split("+")[0]) <= frame_letters), None)
        if idx is None:
            parsed.append("-Bp" + axis_mods)
        else:
            parsed[idx] = parsed[idx] + axis_mods
    return [s for s in parsed if s is not None]


def build_module_command(mod: dict, fields: dict, files: dict, uploads: Path, job: str) -> tuple[list[str], dict]:
    """Return argv after module name, and meta."""
    args: list[str] = []
    meta = {"saved_uploads": []}

    # positionals / files
    for pos in mod.get("positionals", []):
        pid = pos["id"]
        if pid in ("infile", "table") or pos.get("type") == "file":
            # Several table-producing modules use "infile" in GMT's catalog.
            # The visual table port, including its upstream connection, stores table_path.
            if pid=="infile" and mod["name"] in _TABLE_PRODUCTS and fields.get("table_path"):
                fields=dict(fields,infile_path=fields["table_path"])
            upload_key = pid  # form field name for file
            path = (fields.get(pid + "_path") or fields.get(pid) or "").strip().strip('"')
            if upload_key in files and files[upload_key][1]:
                fname, payload = files[upload_key]
                dest = uploads / f"{job}_{pid}_{Path(fname).name}"
                dest.write_bytes(payload)
                path = str(dest)
                meta["saved_uploads"].append(path)
            required = bool(pos.get("required"))
            if mod.get("name") == "makecpt" and pid == "table":
                required = False
            if mod.get("name") == "grdtrack" and pid == "infile":
                required = False
                if path and not fields.get("_grids"):
                    fields["_grids"] = _resolve_multi_grids(fields, [])
                path = ""
            if mod.get("name") == "project" and pid in ("table", "infile"):
                if project_can_generate(fields) and not path:
                    required = False
                elif not path and project_geometry(fields):
                    raise RuntimeError(
                        "project 没有输入表，要生成测线还缺点距 -G（例如 10 表示每 10 km 一个点）。"
                        "请打开 -G 并填写点距，或接入一张要投影的点表。"
                    )
                elif not path:
                    raise RuntimeError(
                        "project 还不能生成测线。端点模式请填写并打开中心 -C 和终点 -E；"
                        "方位模式请填写并打开中心 -C、方位 -A 和长度 -L。也可以接入一张输入表。"
                        "关掉的开关里残留的旧文字不会算数。"
                    )
            if path:
                args.append(path)
            elif required:
                raise RuntimeError(f"模块 {mod['name']} 需要：{pos['label']}")
        elif pos.get("type") == "text":
            val = (fields.get(pid) or "").strip()
            if val:
                args.extend(tokenize(val))
            elif pos.get("required") and mod.get("name") != "makecpt":
                raise RuntimeError(f"模块 {mod['name']} 需要：{pos['label']}")

    # options from schema: field opt_X_enable / opt_X
    for opt in mod.get("options", []):
        fl = opt.get("flag") or ""
        if not fl or not SAFE_FLAG.match(fl):
            continue
        on_key = f"opt_{fl}_on"
        on_raw = fields.get(on_key, None)
        val = (fields.get(f"opt_{fl}") or "").strip()
        # 显式关闭优先。只有旧工程没写开关时，才把非空值当成打开。
        if on_raw is None or str(on_raw) == "":
            enabled = bool(val)
        else:
            enabled = str(on_raw).lower() in ("1", "true", "on", "yes")
        if not enabled:
            continue
        import gmt_semantics
        from param_guide import problem
        warning = problem(gmt_semantics.param_help(mod["name"], fl) or {}, val)
        if warning:
            raise RuntimeError(f"{mod['name']} -{fl} · {warning}")
        if opt.get("type") == "checkbox":
            args.append(f"-{fl}")
        elif val == "":
            args.append(f"-{fl}")
        else:
            if not SAFE_VAL.match(val) and not Path(val).exists():
                # allow existing paths even with spaces via quoting later; reject shell metacharacters
                if any(ch in val for ch in ";&|<>`$"):
                    raise RuntimeError(f"-{fl} 参数含非法字符")
            args.append(f"-{fl}{val}")

    # shortcuts for R/J if not already
    flags_present = {a[1] for a in args if a.startswith("-") and len(a) > 1}
    region = (fields.get("region_R") or "").strip()
    proj = (fields.get("proj_J") or "").strip()
    if region and "R" not in flags_present:
        args.append(f"-R{region}")
    if proj and "J" not in flags_present:
        args.append(f"-J{proj}")

    extra = (fields.get("extra_args") or "").strip()
    if extra:
        if any(ch in extra for ch in ";&|<>`$"):
            raise RuntimeError("额外参数含非法 shell 字符")
        args.extend(tokenize(extra))

    sub = (fields.get("subcmd") or "").strip()
    if sub:
        if any(ch in sub for ch in ";&|<>`$"):
            raise RuntimeError("子命令含非法 shell 字符")
        args = tokenize(sub) + args

    # GMT 6.7: GDAL Translate with -outsize needs GDAL I/O on both sides.
    if (mod["name"] == "grdgdal" and "-Atranslate" in args
            and any(a.startswith("-F") and "-outsize" in a for a in args)
            and not any(a.startswith("-M") for a in args)
            and fields.get("opt_M_on") != "0"):
        args.append("-M")

    grids = fields.get("_grids")
    if isinstance(grids, list):
        for g in grids:
            g = str(g).strip()
            if g and f"-G{g}" not in args:
                args.append("-G" + g)

    if mod.get("name") in ("grdvector", "grdbarb"):
        comp2 = (fields.get("comp2_path") or "").strip()
        if comp2:
            at = 1 if args and not str(args[0]).startswith("-") else 0
            args.insert(at, comp2)

    args = split_frame_args(args)

    if mod.get("name") == "grdtrack":
        table = (fields.get("table_path") or "").strip()
        leading = []
        flags = []
        seen_flag = False
        for a in args:
            if not seen_flag and not str(a).startswith("-"):
                leading.append(a)
            else:
                seen_flag = True
                flags.append(a)
        if table and table in leading:
            leading = [x for x in leading if x != table]
        args = ([table] if table else []) + flags
        for g in leading:
            if g and f"-G{g}" not in args:
                args.append("-G" + g)

    args = finalize_args(mod.get("name") or "", args, uploads, job)
    return args, meta


_GRID_PRODUCTS = {
    "sphdistance",
    "grdblend", "grdconvert", "grdedit", "grdflexure", "grdlandmask", "grdmask",
    "grdpaste", "grdtrend", "sph2grd", "img2grd", "segy2grd", "grdfft",
    "grdinterpolate", "grdredpol", "grdseamount", "grdgdal",
}
_TABLE_PRODUCTS = {
    "mlconverter", "x2sys_merge", "x2sys_list", "x2sys_solve",
    "filter1d", "fitcircle", "gmtconnect", "gmtregress", "gmtsimplify", "gmtspatial",
    "gmtsplit", "gmtvector", "trend1d", "trend2d", "project", "mapproject", "sample1d",
}
_INFO_MODULES = {"grdinfo", "gmtinfo", "grdvolume"}
# 名字不以 grd 开头、但位置参数确实是网格的模块
_GRID_INPUTS = {"dimfilter", "gravfft"}

_GRID_WRITERS = {
    "sphdistance",
    "grdcut", "grdgradient", "grdsample", "grdfilter", "grdclip", "grdfill", "grdproject",
    "surface", "xyz2grd", "nearneighbor", "triangulate", "greenspline", "sphinterpolate",
}
_TABLE_WRITERS = {"mlconverter", "x2sys_merge", "blockmean", "blockmedian", "blockmode", "grdtrack", "grd2xyz", "gmtconvert", "gmtselect", "project", "mapproject", "sample1d",
                  "mgd77list", "x2sys_cross", "x2sys_datalist", "x2sys_list", "x2sys_report", "x2sys_solve", "x2sys_get"}
_CPT_WRITERS = {"makecpt", "grd2cpt"}
