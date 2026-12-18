# -*- coding: utf-8 -*-
"""158 模块 × (正例 + 边界) = 316 条基础验收：用捆绑 GMT 实跑并记录。

每条用例的参数先转成界面字段（opt_X / 位置参数 / extra_args），再交给软件自己的
gmt_modules_ext.build_module_command 拼 argv，经 stage_call 交给 gmt.exe。
成图模块包在现代模式会话里（begin → 模块 → end），检查 PNG 是否真的有内容。

用法：python packaging/census316.py [模块名 ...]
输出：work/census316/census316.json、GMT_316条基础验收用例_结果.csv、每条用例的工作目录
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path

if getattr(sys, "frozen", False):
    ROOT = Path(sys.executable).resolve().parent
else:
    ROOT = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(ROOT))

import compat67
import gmt_modules_ext as ext  # noqa: E402
import server  # noqa: E402

WORK = ROOT / "work" / ("census316" if os.name == "nt" else "census316-linux")
D = WORK / "data"
CAT = server.MODULE_CATALOG
MODS = {m["name"]: m for m in CAT["modules"]}
GMT = server.GMT


# ------------------------------------------------------------------ 执行
def raw(argv: list[str], cwd: Path, session: str | None = None, stdin: bytes | None = None,
        timeout: int = 300, env_extra: dict | None = None) -> tuple[int, str, str]:
    env = server.gmt_env(session)
    env.update(env_extra or {})
    if argv and argv[0] == "end":
        timeout = min(timeout, END_LIMIT)
    return _call([GMT] + [str(a) for a in argv], cwd, env, stdin, timeout)


END_LIMIT = 90


def _call(full: list[str], cwd: Path, env: dict, stdin: bytes | None, timeout: int) -> tuple[int, str, str]:
    import tempfile
    # 缺陷模块可能持续输出错误。用临时文件限制内存，截断必须记为失败。
    with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        proc = subprocess.Popen(full, cwd=str(cwd), env=env,
                                stdin=subprocess.PIPE if stdin else subprocess.DEVNULL,
                                stdout=stdout, stderr=stderr)
        limit = 8 * 1024 * 1024
        deadline = time.monotonic()+timeout
        while True:
            try:
                proc.communicate(stdin, timeout=0.05)
                break
            except subprocess.TimeoutExpired:
                stdin = None
                if max(os.fstat(f.fileno()).st_size for f in (stdout,stderr)) > limit:
                    ext.kill_tree(proc)
                    return -9, "", "输出超过 8 MiB，已中止，不能可靠核对"
                if time.monotonic() >= deadline:
                    ext.kill_tree(proc)
                    return -9, "", f"超时 {timeout}s"
        stdout.seek(0)
        stderr.seek(0)
        out, err = stdout.read(limit+1), stderr.read(limit+1)
        if max(len(out),len(err)) > limit:
            return -9, "", "输出超过 8 MiB，不能可靠核对"
        return proc.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")


def argv_to_fields(mod: dict, argv: list[str]) -> dict:
    """把一条 GMT 参数表拆回界面字段：第一次出现的开关进 opt_X，位置参数进对应输入框，其余进额外参数。"""
    fields: dict = {}
    flags = {o["flag"]: o for o in mod.get("options") or [] if o.get("flag")}
    poss = list(mod.get("positionals") or [])
    extra: list[str] = []
    used: set[str] = set()
    pos_vals: list[str] = []
    for tok in argv:
        tok = str(tok)
        if tok.startswith("-") and len(tok) > 1 and tok[1] in flags and tok[1] not in used and not _is_number(tok):
            fl = tok[1]
            used.add(fl)
            fields[f"opt_{fl}_on"] = "1"
            fields[f"opt_{fl}"] = tok[2:]
        elif tok.startswith("-") and len(tok) > 1 and not _is_number(tok):
            extra.append(tok)
        else:
            pos_vals.append(tok)
    text_pos = [p for p in poss if p.get("type") == "text"]
    file_pos = [p for p in poss if p.get("type") != "text"]
    rest: list[str] = []
    for val in pos_vals:
        if file_pos:
            p = file_pos.pop(0)
            fields[f"{p['id']}_path"] = val
        else:
            rest.append(val)
    if rest:
        if text_pos:
            fields[text_pos[0]["id"]] = " ".join(rest)
        else:
            extra = rest + extra
    if extra:
        fields["extra_args"] = " ".join(extra)
    return fields


def _is_number(tok: str) -> bool:
    try:
        float(tok)
        return True
    except ValueError:
        return False


def app_run(module: str, argv: list[str], cwd: Path, session: str | None = None,
            stdin: bytes | None = None, timeout: int = 300, env_extra: dict | None = None,
            fields_extra: dict | None = None) -> dict:
    mod = MODS[module]
    fields = argv_to_fields(mod, argv)
    fields.update(fields_extra or {})
    try:
        args, _ = ext.build_module_command(mod, dict(fields), {}, cwd, "census")
    except RuntimeError as exc:
        return {"argv": argv, "fields": fields, "code": -1, "out": "", "err": f"软件拒绝：{exc}", "app_reject": True}
    staged, scwd, info = ext.stage_call(list(args), cwd, module)
    env = server.gmt_env(session)
    env.update(env_extra or {})
    shown = [module] + [str(a) for a in args]
    try:
        try:
            notes = ext.preflight(module, staged, scwd, GMT, env)
            actual, text_result, note = compat67.plan(module,staged,scwd)
        except RuntimeError as exc:
            return {"argv": shown, "fields": fields, "code": -1, "out": "", "err": f"软件拒绝：{exc}", "app_reject": True}
        if note:
            notes.append(note)
        if actual:
            code,out,err = _call([GMT,*actual],scwd,env,stdin,timeout)
            compat67.finish(module,staged,actual,scwd,code)
            shown=actual
        else:
            code,out,err = 0,text_result,""
            shown=["compat67",*shown]
    finally:
        ext.stage_finish(info)
    code, why, kind = ext.judge_result(module, code, err)
    if notes:
        err = "".join(f"软件提示：{n}\n" for n in notes) + err
    if why:
        err = (err.rstrip() + "\n" if err.strip() else "") + "软件说明：" + why
    return {"argv": shown, "fields": fields, "code": code, "out": out, "err": err, "kind": kind}


def png_has_content(path: Path) -> tuple[bool, str]:
    if not path.is_file() or path.stat().st_size < 200:
        return False, "没有 PNG"
    try:
        from PyQt5.QtGui import QImage
    except ImportError:
        return False, "缺少 PyQt5，无法验证图像"
    with path.open("rb") as fh:
        header = fh.read(24)
    if len(header) != 24 or struct.unpack(">I", header[16:20])[0] * struct.unpack(">I", header[20:24])[0] > 40000000:
        return False, "PNG 无效或过大，未解码"
    img = QImage(str(path))
    if img.isNull():
        return False, "PNG 读不出"
    from collections import Counter
    step_x = max(1, img.width() // 200)
    step_y = max(1, img.height() // 200)
    seen = Counter(img.pixel(x, y) for y in range(0, img.height(), step_y) for x in range(0, img.width(), step_x))
    total = sum(seen.values())
    drawn = total - seen.most_common(1)[0][1]
    share = drawn / total if total else 0.0
    if share >= 0.002:
        return True, f"{img.width()}×{img.height()}，{len(seen)} 种颜色，非背景像素 {share:.1%}"
    return False, f"{img.width()}×{img.height()}，几乎单色（非背景像素 {share:.2%}）"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


# ------------------------------------------------------------------ 测试数据
def _w(name: str, text: str) -> Path:
    p = D / name
    p.write_text(text, encoding="utf-8", newline="\n")
    return p


def _mgd77_record(sid, y, mo, d, h, mi, lat, lon, depth, mag, faa):
    def num(v, width, scale):
        if v is None:
            return "+" + "9" * (width - 1)
        s = f"{int(round(v * scale)):+0{width}d}"
        return s
    rec = "5" + f"{sid:<8}" + "+00" + f"{y:04d}{mo:02d}{d:02d}{h:02d}" + f"{int(mi * 1000):05d}"
    rec += num(lat, 8, 1e5) + num(lon, 9, 1e5) + "1"
    rec += "999999" + (f"{int(depth * 10):06d}" if depth is not None else "999999") + "  " + "1"
    rec += (f"{int(mag * 10):06d}" if mag is not None else "999999") + "999999"
    rec += ("+99999" if mag is None else f"{int((mag - 35000) * 10):+06d}") + "1" + "99999" + "999999"
    rec += "9999999" + "999999" + (num(faa, 5, 10) if faa is not None else "99999") + "99999" + "999999" + "1"
    assert len(rec) == 120, (len(rec), rec)
    return rec


def mgd77_header(sid: str, lon0: float, lon1: float, lat0: float, lat1: float) -> str:
    """MGD77 头块：24 行 × 80 字符，第 79-80 列为序号。只填 GMT 读头时用到的字段。"""
    lines = []
    first = "4" + f"{sid:<8}" + "MGD77" + " " * 7 + "TESTSHIP" + " " * 12 + "TEST INSTITUTE"
    lines.append(first)
    for i in range(1, 24):
        lines.append("")
    out = []
    for i, ln in enumerate(lines, 1):
        out.append(f"{ln:<78.78}{i:02d}")
    return "\n".join(out)


def make_mgd77(sid: str, pts: list[tuple], path: Path):
    body = [_mgd77_record(sid, 2001, 1, 1, h, m, la, lo, dep, mag, faa) for (h, m, la, lo, dep, mag, faa) in pts]
    lon = [p[3] for p in pts]
    lat = [p[2] for p in pts]
    path.write_text(mgd77_header(sid, min(lon), max(lon), min(lat), max(lat)) + "\n" + "\n".join(body) + "\n",
                    encoding="ascii", newline="\n")


def make_segy(path: Path, ntr: int = 10, ns: int = 100, dt_us: int = 4000, truncate: bool = False,
              vary: bool = False, zero_loc: bool = False):
    text = (b"C 1 GMT CENSUS TEST SEGY" + b" " * 56) * 40
    binh = bytearray(400)
    struct.pack_into(">h", binh, 16, dt_us)
    struct.pack_into(">h", binh, 20, ns)
    struct.pack_into(">h", binh, 24, 5)  # IEEE float
    data = bytearray(text + bytes(binh))
    for t in range(ntr):
        n = ns + (t if vary else 0)
        th = bytearray(240)
        struct.pack_into(">i", th, 0, t + 1)
        struct.pack_into(">i", th, 20, t + 1)          # cdp
        loc = 0 if zero_loc else (t + 1) * 100
        struct.pack_into(">i", th, 36, loc)  # offset
        struct.pack_into(">i", th, 72, loc)  # source x
        struct.pack_into(">i", th, 80, loc)  # group x
        struct.pack_into(">h", th, 114, n)
        struct.pack_into(">h", th, 116, dt_us)
        samples = [math.sin(2 * math.pi * k / 25.0) * (t + 1) for k in range(n)]
        data += th + struct.pack(f">{n}f", *samples)
    if truncate:
        data = data[: 3600 + 240 + 50]
    path.write_bytes(bytes(data))


def make_sac(path: Path, npts: int = 200, delta: float = 0.01, header: bool = True):
    floats = [-12345.0] * 70
    ints = [-12345] * 40
    strs = [b"-12345  "] * 24
    floats[0] = delta
    floats[5] = 0.0      # b
    floats[6] = delta * (npts - 1)
    floats[31] = 20.0    # stla
    floats[32] = 150.0   # stlo
    floats[35] = 10.0    # evla
    floats[36] = 140.0   # evlo
    floats[50] = 1000.0  # dist km
    ints[0:6] = [2001, 1, 0, 0, 0, 0]
    ints[6] = 6          # nvhdr
    ints[9] = npts
    ints[15] = 1         # iftype ITIME
    ints[35] = 1         # leven
    hdr = struct.pack("<70f", *floats) + struct.pack("<40i", *ints) + b"".join(strs)
    assert len(hdr) == 632
    data = struct.pack(f"<{npts}f", *[math.sin(2 * math.pi * 5 * k * delta) for k in range(npts)])
    path.write_bytes((hdr if header else b"") + data)


def make_gshhg(path: Path):
    """两个多边形：一块陆地（level 1，面积大）和一个湖（level 2）。整数为大端，坐标单位微度。"""
    out = bytearray()
    polys = [
        (0, 1, [(150, 10), (160, 10), (160, 20), (150, 20), (150, 10)], 10000.0),
        (1, 2, [(152, 12), (154, 12), (154, 14), (152, 14), (152, 12)], 400.0),
    ]
    for pid, level, pts, area in polys:
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        flag = level | (12 << 8) | (1 << 16)  # level, version 12, greenwich=0, source=1? keep simple
        head = struct.pack(">11i", pid, len(pts), flag, int(min(xs) * 1e6), int(max(xs) * 1e6),
                           int(min(ys) * 1e6), int(max(ys) * 1e6), int(area * 10), int(area * 10), -1, -1)
        out += head
        for x, y in pts:
            out += struct.pack(">2i", int(x * 1e6), int(y * 1e6))
    path.write_bytes(bytes(out))


def make_img(path: Path, ncol: int, nrow: int):
    vals = [int(1000 * math.sin(i / 7.0) + 500 * math.cos(j / 5.0)) for j in range(nrow) for i in range(ncol)]
    path.write_bytes(struct.pack(f">{len(vals)}h", *vals))


def prepare() -> None:
    if D.exists():
        shutil.rmtree(D)
    D.mkdir(parents=True)
    shutil.copy2(ROOT / "sample" / "sample_grid_wpac.grd", D / "wpac.nc")
    shutil.copy2(ROOT / "sample" / "wpac_120_160_10m.grd", D / "big.nc")
    shutil.copy2(ROOT / "static" / "icon.png", D / "logo.png")
    cmds = [
        ["grdcut", "wpac.nc", "-R148/162/14/26", "-Gcut.nc"],
        ["grdcut", "wpac.nc", "-R150/155/15/20", "-Gsmall.nc"],
        ["grdmath", "small.nc", "8000", "ADD", "=", "pos.nc"],
        ["grdmath", "-R0/10/0/10", "-I1", "X", "2", "MUL", "Y", "ADD", "=", "plane.nc"],
        ["grdmath", "-R0/10/0/10", "-I1", "5", "=", "c5.nc"],
        ["grdmath", "-R0/10/0/10", "-I1", "3", "=", "c3.nc"],
        ["grdmath", "-R0/10/0/10", "-I1", "-r", "3", "=", "c3p.nc"],
        ["grdmath", "-R0/20/0/20", "-I1", "X", "10", "EQ", "Y", "10", "EQ", "MUL", "100", "MUL", "=", "pulse.nc"],
        ["grdmath", "-R0/64/0/64", "-I1", "X", "8", "DIV", "2", "MUL", "PI", "MUL", "SIN", "=", "stripes.nc"],
        ["grdmath", "-R-5/5/-5/5", "-I0.25", "X", "X", "MUL", "Y", "Y", "MUL", "ADD", "NEG", "4", "DIV", "EXP", "1000", "MUL", "=", "peak.nc"],
        ["grdmath", "-R140/150/10/20", "-I1", "5", "=", "u.nc"],
        ["grdmath", "-R140/150/10/20", "-I1", "0", "=", "v.nc"],
        ["grdmath", "-R140/150/10/20", "-I2", "0", "=", "v2.nc"],
        ["grdmath", "-R0/10/0/10", "-I1", "X", "4", "GE", "X", "6", "LE", "MUL", "Y", "4", "GE", "MUL", "Y", "6", "LE", "MUL", "1", "NAN", "X", "2", "MUL", "Y", "ADD", "ADD", "=", "hole.nc"],
        ["grdmath", "-R0/10/0/10", "-I1", "X", "2", "LE", "1", "NAN", "X", "2", "MUL", "Y", "ADD", "ADD", "=", "edgehole.nc"],
        ["grdmath", "-R0/10/0/10", "-I1", "X", "0", "EQ", "Y", "0", "EQ", "MUL", "0", "NAN", "=", "onenode.nc"],
        ["grdmath", "-R0/5/0/10", "-I1", "1", "=", "left.nc"],
        ["grdmath", "-R5/10/0/10", "-I1", "2", "=", "right.nc"],
        ["grdmath", "-R5.5/10/0/10", "-I0.5", "2", "=", "right_off.nc"],
        ["grdmath", "-R20/30/0/10", "-I1", "2", "=", "far.nc"],
        ["grdmath", "-R0/6/0/10", "-I1", "1", "=", "ov_a.nc"],
        ["grdmath", "-R4/10/0/10", "-I1", "3", "=", "ov_b.nc"],
        ["grdmath", "-R-3000/3000/-3000/3000", "-I100", "X", "X", "MUL", "Y", "Y", "MUL", "ADD", "SQRT", "500", "LT", "1000", "MUL", "=", "load.nc"],
        ["grdmath", "-R0/100000/0/100000", "-I2000", "X", "50000", "SUB", "DUP", "MUL", "Y", "50000", "SUB", "DUP", "MUL", "ADD", "SQRT", "20000", "LT", "-1000", "MUL", "4000", "SUB", "=", "topo_m.nc"],
        ["grdmath", "-R0/100000/0/100000", "-I2000", "-4000", "=", "flat_m.nc"],
        ["grdmath", "-R0/100000/0/100000", "-I2500", "-4000", "=", "flat_m2.nc"],
        ["grdmath", "-R0/127/0/127", "-I1", "X", "16", "DIV", "2", "MUL", "PI", "MUL", "COS", "100", "MUL", "=", "wave.nc"],
        ["grdmath", "-R0/63/0/63", "-I1", "X", "30", "EQ", "Y", "30", "EQ", "MUL", "1", "NAN", "X", "16", "DIV", "2", "MUL", "PI", "MUL", "COS", "100", "MUL", "ADD", "=", "wave_nan.nc"],
        ["grdmath", "-R-10/10/-10/10", "-I1", "X", "Y", "HYPOT", "NEG", "50", "MUL", "=", "mag.nc"],
        ["grdmath", "-R140/150/10/20", "-I0.5", "Y", "=", "lat.nc"],
    ]
    for c in cmds:
        code, out, err = raw(c, D)
        if code != 0:
            raise RuntimeError(f"准备数据失败：{c}\n{err}")
    import random
    rnd = random.Random(7)
    _w("blk.txt", "0.5 0.5 1\n0.5 0.5 2\n0.5 0.5 9\n")
    _w("blk_mode.txt", "0.5 0.5 4\n0.5 0.5 4\n0.5 0.5 7\n1.5 0.5 3\n1.5 0.5 3\n1.5 0.5 3\n1.5 0.5 8\n")
    _w("blk_tie.txt", "0.5 0.5 2\n0.5 0.5 2\n0.5 0.5 5\n0.5 0.5 5\n")
    _w("blk_edge.txt", "1 1 10\n0.5 0.5 2\n")
    _w("blk_nan.txt", "0.5 0.5 NaN\n0.5 0.5 4\n2.5 2.5 6\n")
    pts = [(rnd.uniform(0, 10), rnd.uniform(0, 10)) for _ in range(60)]
    _w("plane_pts.txt", "".join(f"{x:.4f} {y:.4f} {2 * x + y:.4f}\n" for x, y in pts))
    _w("collinear.txt", "".join(f"{i} {i} {i}\n" for i in range(10)))
    _w("reg.txt", "".join(f"{x} {2 * x + 1}\n" for x in range(10)))
    _w("reg_const.txt", "".join(f"3 {y}\n" for y in range(10)))
    _w("neg3.txt", "1 -5 7\n-2 3 9\n4 0 -11\n")
    _w("empty.txt", "")
    _w("multi_seg.txt", "> A\n1 2\n3 4\n> B\n-5 6\n7 -8\n")
    _w("circle.txt", "".join(f"{lon} 80\n" for lon in range(0, 360, 30)))
    _w("two_pts.txt", "10 10\n20 20\n")
    _w("sel_pts.txt", "145 15 A\n150 20 B\n155 25 C\n160 12 D\n165 22 E\n")
    _w("sel_edge.txt", "150 20 EDGE\n152 18 IN\n")
    _w("lines_join.txt", "> a\n0 0\n1 1\n> b\n1 1\n2 0\n")
    _w("lines_gap.txt", "> a\n0 0\n1 1\n> b\n1.2 1\n2 0\n")
    _w("simplify.txt", "0 0\n1 0.01\n2 0\n3 -0.01\n4 0\n4 4\n")
    _w("cross.txt", "> l1\n0 0\n10 10\n> l2\n0 10\n10 0\n")
    _w("parallel.txt", "> l1\n0 0\n10 0\n> l2\n0 5\n10 5\n")
    _w("split_track.txt", "".join(f"{x} 0 {x}\n" for x in [0, 1, 2, 3, 10, 11, 12]))
    _w("split_eq.txt", "0 0 0\n1 0 1\n2 0 2\n")
    _w("vec.txt", "1 0 0\n")
    _w("zero_vec.txt", "0 0 0\n")
    _w("gps.txt", "".join(f"{x} {y} {0.01 * x:.4f} {0.02 * y:.4f} 0.001 0.001\n" for x in range(140, 151, 2) for y in range(10, 21, 2)))
    _w("gps_dup.txt", "140 10 0.1 0.2 0.001 0.001\n140 10 0.1 0.2 0.001 0.001\n142 12 0.3 0.1 0.001 0.001\n")
    _w("prism.txt", "-500 500 -500 500 -1000 -500 500\n")
    _w("prism_bad.txt", "-500 500 -500 500 -500 -1000 500\n")
    _w("hist.txt", "".join(f"{v}\n" for v in [1, 2, 2, 3, 3, 3, 4, 4, 4, 4]))
    _w("hist_edge.txt", "0\n1\n2\n2\n")
    _w("rose.txt", "".join(f"1 {a}\n" for a in [40, 42, 44, 45, 46, 48, 50, 130, 220]))
    _w("rose_wrap.txt", "1 359\n1 0\n1 1\n1 360\n")
    _w("sample1d.txt", "0 0\n10 20\n")
    _w("sample1d_dup.txt", "0 0\n5 10\n5 11\n10 20\n")
    _w("sine.txt", "".join(f"{k} {math.sin(2 * math.pi * 0.125 * k):.6f}\n" for k in range(256)))
    _w("sine_short.txt", "".join(f"{k} {math.sin(k):.6f}\n" for k in range(3)))
    _w("trend1d.txt", "".join(f"{x} {3 * x - 2}\n" for x in range(10)))
    _w("trend2d.txt", "".join(f"{x} {y} {1 + 2 * x - y}\n" for x in range(5) for y in range(5)))
    _w("trend2d_line.txt", "".join(f"{x} {x} {x}\n" for x in range(6)))
    _w("tri.txt", "0 0 0\n10 0 10\n0 10 20\n10 10 30\n")
    _w("tri_dup.txt", "0 0 0\n0 0 0\n0 0 0\n")
    _w("xyz_small.txt", "".join(f"{x} {y} {10 * x + y}\n" for y in range(3) for x in range(4)))
    _w("xyz_dup.txt", "0 0 1\n0 0 3\n1 0 5\n")
    _w("filt.txt", "".join(f"{t} {10 + math.sin(2 * math.pi * t / 2.0):.6f}\n" for t in range(0, 100)))
    _w("filt_irreg.txt", "".join(f"{t} {10 + math.sin(t):.6f}\n" for t in [0, 1, 1.5, 4, 4.2, 9, 10, 15]))
    _w("kml_pts.txt", "150 20 Alpha\n155 25 Beta\n")
    _w("kml_cn.txt", "150 20 东京湾&<测试>\n")
    _w("geo_xy.txt", "150 20\n155 25\n")
    _w("dateline.txt", "179 10\n-179 10\n")
    _w("stations.txt", "150 20\n160 20\n155 25\n")
    _w("stations2.txt", "150 20\n160 20\n")
    _w("stations_dup.txt", "150 20\n150 20\n160 20\n")
    _w("sph_const.txt", "".join(f"{lon} {lat} 5\n" for lat in (-60, 0, 60) for lon in range(0, 360, 45)))
    _w("sph_degen.txt", "0 0 1\n0 0 1\n")
    _w("sph_gc.txt", "0 0\n30 0\n60 0\n90 0\n")
    _w("sph_pts.txt", "0 0\n90 0\n0 90\n180 0\n0 -90\n270 0\n")
    _w("ternary.txt", "1 0 0\n0 1 0\n0 0 1\n0.333333 0.333333 0.333334\n")
    _w("ternary_zero.txt", "0 0 0\n")
    _w("pt3d.txt", "150 20 0\n155 22 3000\n")
    _w("pt2d.txt", "150 20\n155 22\n")
    _w("nan_line.txt", "150 15\n152 17\nNaN NaN\n156 19\n158 21\n")
    _w("legend.txt", "S 0.3c c 0.3c red - 0.6c 站点\nS 0.3c - 0.5c - 1p,blue 0.6c 测线\n")
    _w("legend_long.txt", "P\nT 这是一段非常非常长的图例说明文字，用来检查自动换行是否正常工作，不应溢出图例框外\n")
    _w("meca.txt", "150 20 10 0 90 0 5 0 0 SS\n")
    _w("meca_bad.txt", "150 20 10 0 90\n")
    _w("coupe.txt", "152 20 10 0 90 0 5 0 0 A\n158 20 30 0 45 90 5 0 0 B\n170 30 20 0 45 90 5 0 0 FAR\n")
    _w("velo.txt", "150 20 10 5 1 1 0 V1\n")
    _w("velo_noerr.txt", "150 20 10 5\n")
    _w("polar.txt", "S1 30 40 c\nS2 120 50 d\nS3 210 60 c\n")
    _w("polar_undef.txt", "S1 30 40 x\n")
    _w("events.txt", "150 20 2020-01-01T 2020-01-10T E1\n155 22 2020-01-05T 2020-01-20T E2\n")
    _w("wiggle.txt", "".join(f"{150 + i * 0.5} 20 {math.sin(i / 2.0) * 100:.2f}\n" for i in range(20)))
    _w("wiggle_gap.txt", "".join(f"{150 + i * 0.5} 20 {math.sin(i / 2.0) * 100:.2f}\n" for i in range(8)) + "> gap\n" + "".join(f"{156 + i * 0.5} 20 {math.sin(i / 2.0) * 100:.2f}\n" for i in range(8)))
    _w("barb.txt", "150 20 0 20\n155 20 90 20\n")
    _w("barb_nospeed.txt", "150 20 0\n")
    _w("contour_line.txt", "150 15 0\n152 17 100\n")
    _w("rot.txt", "-65 65 10 -8\n-65 65 20 -16\n-60 68 40 -32\n-50 70 80 -60\n")
    _w("bt_pts.txt", "150 20 20\n")
    _w("bt_old.txt", "150 20 500\n")
    _w("smts.txt", "150 20 10 30\n152 22 5 20\n")
    _w("hs.txt", "155 19 HAW 1 50 0 90 Y Y Y Test_Hawaii\n")
    _w("hs_far.txt", "10 -60 FAR 2 50 0 90 Y Y Y Far_South\n")
    _w("rot_stage.txt", "-65 65 0 10 -8\n-65 65 10 20 -8\n")
    _w("rot_gap.txt", "-65 65 0 10 -8\n-65 65 30 40 -8\n")
    _w("rotsm.txt", "-65 65 10 -8\n-65.5 65.2 10.2 -8.1\n-64.8 64.9 9.9 -7.9\n-65.1 65.1 10.1 -8.05\n")
    _w("rotsm_one.txt", "-65 65 10 -8\n")
    _w("smt_one.txt", "0 0 20 1000\n")
    _w("smt_zero.txt", "0 0 0 1000\n")
    _w("earthtide_dummy.txt", "")
    _w("talwani2d.txt", "> -Z2700\n0 1000\n20000 1000\n20000 3000\n0 3000\n")
    _w("talwani2d_rev.txt", "> -Z2700\n0 1000\n0 3000\n20000 3000\n20000 1000\n")
    # talwani3d 默认 z 轴向下为正，层面深度写正值
    _w("talwani3d.txt", "> 1000 -Z500\n-1000 -1000\n1000 -1000\n1000 1000\n-1000 1000\n-1000 -1000\n> 3000 -Z500\n-1000 -1000\n1000 -1000\n1000 1000\n-1000 1000\n-1000 -1000\n")
    _w("talwani3d_bad.txt", "> 3000 -Z500\n-1000 -1000\n1000 -1000\n1000 1000\n-1000 1000\n-1000 -1000\n> 1000 -Z500\n-1000 -1000\n1000 -1000\n1000 1000\n-1000 1000\n-1000 -1000\n")
    _w("gm3d_tri.txt", "0 0 -1000\n1000 0 -1000\n0 1000 -1000\n0 0 -2000\n")
    _w("gm3d_body.txt", "0 1 2\n0 1 3\n0 2 3\n1 2 3\n")
    # gmtgravmag3d 的 -T 只认 顶点/索引 两文件形式或 +r 原始三角形式；这里写 +r 形式（z 向上为正）
    tri = [(0, 0, -1000), (1000, 0, -1000), (0, 1000, -1000), (0, 0, -2000)]
    _w("gm3d_raw.txt", "".join(" ".join(f"{v:g}" for k in idx for v in tri[k]) + "\n"
                           for idx in ((0, 1, 2), (0, 1, 3), (0, 2, 3), (1, 2, 3))))
    _w("obs.txt", "300 300 0\n")
    _w("flex_load.txt", "".join(f"{x} {1000 if abs(x) <= 10 else 0}\n" for x in range(-200, 201, 5)))
    _w("binstats.txt", "0.5 0.5 1\n0.5 0.5 3\n1.5 1.5 10\n")
    _w("isf.txt", ISF_SAMPLE)
    _w("isf_bad.txt", ISF_SAMPLE.replace("2001/01/01 00:00:00.00", "2001/1X/01 00:00:00.00"))
    kml = ('<?xml version="1.0" encoding="UTF-8"?>\n<kml xmlns="http://www.opengis.net/kml/2.2">\n<Document>\n'
           '<Placemark>\n<name>A</name>\n<Point>\n<coordinates>150,20,0</coordinates>\n</Point>\n</Placemark>\n'
           '<Placemark>\n<name>B</name>\n<Point>\n<coordinates>155,25,0</coordinates>\n</Point>\n</Placemark>\n'
           '</Document>\n</kml>\n')
    _w("in.kml", kml)
    _w("empty.kml", '<?xml version="1.0" encoding="UTF-8"?>\n<kml xmlns="http://www.opengis.net/kml/2.2"><Document>'
       '<Placemark><name>none</name></Placemark></Document></kml>\n')
    # x2sys 测线：两条直线，在 (155, 15) 交叉
    t1 = "".join(f"{150 + i * 0.5:.1f}\t15\t{100 + i}\n" for i in range(21))
    t2 = "".join(f"155\t{10 + i * 0.5:.1f}\t{200 + i}\n" for i in range(21))
    t3 = "".join(f"{150 + i * 0.5:.1f}\t18\t{300 + i}\n" for i in range(21))
    t_far = "".join(f"{100 + i * 0.5:.1f}\t-40\t{i}\n" for i in range(5))
    for nm, body in (("trk1.xyz", t1), ("trk2.xyz", t2), ("trk3.xyz", t3), ("trkfar.xyz", t_far)):
        _w(nm, body)
    # MGD77 航次：两条，第二条缺磁力
    pts1 = [(h, 0, 15.0 + 0.1 * h, 150.0 + 0.2 * h, 4000 + 10 * h, 35000 + 5 * h, 10.0 + h) for h in range(12)]
    pts2 = [(h, 30, 20.0, 175.0 + 0.5 * h, 5000, None, -5.0) for h in range(12)]
    make_mgd77("01010001", pts1, D / "01010001.mgd77")
    make_mgd77("01010002", pts2, D / "01010002.mgd77")
    _w("mgd77_paths.txt", str(D).replace("\\", "/") + "\n")
    make_segy(D / "line.segy")
    make_segy(D / "trunc.segy", truncate=True)
    make_segy(D / "vary.segy", vary=True)
    make_sac(D / "wave.sac")
    make_sac(D / "nohdr.sac", header=False)
    make_gshhg(D / "gshhs_test.b")
    make_img(D / "test.img", 2700, 2160)
    _w("sph_coef.txt", "0 0 1 0\n1 0 0.5 0\n")
    _w("sph_bad.txt", "0 1 1 0\n")
    _w("batch_main.sh", "#!/usr/bin/env bash\ngmt begin\ngmt math -T0/10/1 T ${BATCH_COL0} MUL = ${BATCH_NAME}.txt\ngmt end\n")
    _w("batch_bad.sh", "#!/usr/bin/env bash\ngmt begin\nif [ ${BATCH_COL0} -eq 2 ]; then gmt nosuchmodule; else gmt math -T0/1/1 T = ${BATCH_NAME}.txt; fi\ngmt end\n")
    _w("batch_list.txt", "1\n2\n3\n")
    _w("movie_main.sh", "#!/usr/bin/env bash\ngmt begin\ngmt basemap -R0/10/0/10 -JX5c -X0.5c -Y0.5c -Baf\necho ${MOVIE_COL0} 5 | gmt plot -Sc0.8c -Gred\ngmt end\n")
    _w("movie_frames.txt", "2\n5\n8\n")
    _w("fz_lines.txt", "> FZ1\n150 15\n152 15\n154 15\n")
    _w("fz_blend.txt", "")
    _w("smt_pm.txt", "150 20 10\n")
    _w("clip_poly.txt", "145 15\n165 15\n165 25\n145 25\n145 15\n")
    _w("line_cross.txt", "140 20\n170 20\n")
    _w("mask_poly.txt", "2 2\n8 2\n8 8\n2 8\n2 2\n")
    _w("one_pt.txt", "10 10\n")
    _w("hsmts.txt", "150 20 10 30 20\n152 22 5 20 25\n")
    _w("hsmts_old.txt", "150 20 10 30 500\n")
    _w("mag_pt.txt", "150 20 0 2020.0\n")
    _w("mag_pt_late.txt", "150 20 0 2150.0\n")
    _w("text_cn.txt", "150 20 中文标注 GMT\n155 22 旋转文字\n")
    _w("text_long.txt", "150 20 " + "超长文本" * 60 + "\n")
    _w("mgd77_col.txt", "".join(f"{i * 1.5}\n" for i in range(12)))
    _w("fault.txt", "150 19\n150 21\n")
    _w("batch_main.bat", "gmt begin\ngmt math -T0/10/1 T %BATCH_COL0% MUL = %BATCH_NAME%.txt\ngmt end\n")
    _w("batch_bad.bat", "gmt begin\nif %BATCH_COL0%==2 gmt nosuchmodule\n"
       "if NOT %BATCH_COL0%==2 gmt math -T0/1/1 T = %BATCH_NAME%.txt\ngmt end\n")
    _w("movie_main.bat", "gmt begin\ngmt basemap -R0/10/0/10 -JX5c -X0.5c -Y0.5c -Baf\n"
       "echo %MOVIE_COL0% 5 | gmt plot -Sc0.8c -Gred\ngmt end\n")
    _w("01010001.a77", "\n".join((D / "01010001.mgd77").read_text().splitlines()[24:]) + "\n")
    _w("prism.txt", "0 0 -1000 -500 1000 1000 500\n")
    _w("prism_bad.txt", "0 0 -500 -1000 1000 1000 500\n")
    # fzanalyzer 在捆绑 GMT 中时常崩溃，fzblender 改用一次完整运行留下的分析结果
    for fx in (ROOT / "packaging" / "census_fixtures").glob("*.txt"):
        shutil.copy2(fx, D / fx.name)
    for nm, lat_or_lon, z, vertical in (("sa.xyz", 15, 5, False), ("sb.xyz", 155, -3, True),
                                        ("sc.xyz", 18, 1, False), ("sd.xyz", -40, 2, False)):
        if vertical:
            body = "".join(f"155\t{10 + i * 0.5:.1f}\t{z}\n" for i in range(21))
        elif nm == "sd.xyz":
            body = "".join(f"{100 + i * 0.5:.1f}\t-40\t{z}\n" for i in range(21))
        else:
            body = "".join(f"{150 + i * 0.5:.1f}\t{lat_or_lon}\t{z}\n" for i in range(21))
        _w(nm, body)
    _w("trkdup.xyz", "150.0\t15\t1\n150.0\t15\t1\n151.0\t15\t2\n152.0\t15\t3\n")
    pts3 = [(0, 0, 21.0, 160.0, 3000, 35000, 1.0), (0, 10, 21.0, 160.01, 3000, 35000, 1.0)]
    make_mgd77("01010003", pts3, D / "01010003.mgd77")
    make_segy(D / "noloc.segy", zero_loc=True)
    more = [
        ["grdmath", "-R140/150/10/20", "-I0.1", "X", "145", "SUB", "DUP", "MUL", "Y", "15", "SUB", "DUP", "MUL", "ADD", "NEG", "EXP", "100", "MUL", "=", "magg.nc"],
        ["grdmath", "-R140/150/10/20", "-I1", "50", "=", "age.nc"],
        ["grdmath", "-R148/152/18/22", "-I0.05", "760", "=", "vs30.nc"],
        ["grdmath", "-R148/156/12/18", "-I0.05", "Y", "15", "SUB", "0.1", "DIV", "2", "POW", "NEG", "EXP", "-500", "MUL", "4000", "SUB", "=", "fz.nc"],
        ["grdmath", "-R148/156/12/18", "-I0.05", "30", "=", "age30.nc"],
        ["grdmath", "-R150/152/18/20", "-I0.05", "-fg", "X", "Y", "ADD", "100", "MUL", "=", "topo_geo.nc"],
        ["grdmath", "-R150/152/18/20", "-I0.05", "-fg", "X", "151", "GT", "Y", "19", "GT", "MUL", "1", "NAN", "X", "Y", "ADD", "100", "MUL", "ADD", "=", "topo_geo_nan.nc"],
        ["grdmath", "-R0/100000/0/100000", "-I2000", "X", "50000", "SUB", "DUP", "MUL", "Y", "50000", "SUB", "DUP", "MUL", "ADD", "1e8", "DIV", "NEG", "EXP", "=", "init.nc"],
    ]
    for c in more:
        code, out, err = raw(c, D)
        if code != 0:
            raise RuntimeError(f"准备数据失败：{c}\n{err}")
    from PyQt5.QtGui import QImage, QColor
    img = QImage(300, 100, QImage.Format_RGB32)
    img.fill(QColor(30, 120, 200))
    for x in range(0, 300, 20):
        for y in range(100):
            img.setPixel(x, y, 0xFFFFFFFF)
    img.save(str(D / "wide.png"))


def _isf_origin(date, time_, lat, lon, depth, oid):
    line = [" "] * 140

    def put(col, text):
        for i, ch in enumerate(text):
            line[col - 1 + i] = ch
    put(1, date)
    put(12, time_)
    put(25, " 0.10")
    put(31, " 0.50")
    put(37, f"{lat:8.4f}")
    put(46, f"{lon:9.4f}")
    put(56, "  5.0")
    put(62, "  4.0")
    put(68, " 10")
    put(72, f"{depth:5.1f}")
    put(79, " 2.0")
    put(84, "  10")
    put(89, "  10")
    put(94, " 90")
    put(98, "  1.00")
    put(105, " 10.00")
    put(112, "m")
    put(114, "i")
    put(116, "ke")
    put(119, "ISC")
    put(129, oid)
    return "".join(line).rstrip()


_ISF_HEAD = ("   Date       Time        Err   RMS Latitude Longitude  Smaj  Smin  Az Depth   Err Ndef Nsta Gap  "
             "mdist  Mdist Qual   Author      OrigID")
_ISF_MAG = "Magnitude  Err Nsta Author      OrigID"
ISF_SAMPLE = "\n".join([
    "DATA_TYPE BULLETIN IMS1.0:short", "ISC Bulletin",
    "Event  1000001 Test Region", _ISF_HEAD, _isf_origin("2001/01/01", "00:00:00.00", 20.0, 150.0, 10.0, "00000001"), "",
    _ISF_MAG, "mb     5.0 0.1   10 ISC       00000001", "",
    "Event  1000002 Test Region", _ISF_HEAD, _isf_origin("2001/01/02", "12:30:00.00", 22.5, 152.5, 35.0, "00000002"), "",
    _ISF_MAG, "mb     5.5 0.1   10 ISC       00000002", "",
    "STOP", "",
])


# ------------------------------------------------------------------ 用例运行
X2 = {"X2SYS_HOME": ""}


class Ctx:
    """检查函数拿到的上下文：本条用例的输出、目录和几个读数工具。"""

    def __init__(self, case: dict, cdir: Path, res: dict, session: str | None):
        self.case = case
        self.dir = cdir
        self.code = res["code"]
        self.out = res["out"]
        self.err = res["err"]
        self.argv = res["argv"]
        self.reject = bool(res.get("app_reject"))
        self.kind = res.get("kind", "ok")
        self.session = session
        self.notes: list[str] = []

    @property
    def rows(self) -> list[list[float]]:
        return rows_of(self.out)

    def p(self, name: str) -> Path:
        return self.dir / name

    def raw(self, argv: list[str], session: bool = False) -> tuple[int, str, str]:
        return raw(argv, self.dir, self.session if session else None, env_extra=case_env(self.case, self.dir))

    def app(self, module: str, argv: list[str]) -> dict:
        return app_run(module, argv, self.dir, env_extra=case_env(self.case, self.dir))

    def info(self, grid: str) -> list:
        code, out, err = raw(["grdinfo", "-C", str(grid)], self.dir)
        if code != 0:
            raise AssertionError(f"grdinfo 读不出 {grid}：{err.strip()[:200]}")
        parts = out.strip().split("\t")
        return [parts[0]] + [float(x) for x in parts[1:]]

    def val(self, grid: str, x: float, y: float) -> float:
        code, out, err = raw(["grdtrack", "-G" + str(grid), "-Z"], self.dir, stdin=f"{x} {y}\n".encode())
        if code != 0 or not out.strip():
            raise AssertionError(f"grdtrack 取不到 {grid} 在 {x},{y} 的值：{err.strip()[:200]}")
        return float(out.split()[0])

    def xyz(self, grid: str) -> list[list[float]]:
        code, out, err = raw(["grd2xyz", str(grid)], self.dir)
        return rows_of(out)


def rows_of(text: str) -> list[list[float]]:
    rows = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s[0] in "#>":
            continue
        vals = []
        for tok in s.replace(",", " ").split():
            try:
                vals.append(float(tok))
            except ValueError:
                vals.append(tok)
        rows.append(vals)
    return rows


def case_env(case: dict, cdir: Path) -> dict:
    env = {"MGD77_HOME": str(D), "X2SYS_HOME": str(cdir / "x2sys"), "GMT_DATADIR": str(D)}
    for k, v in (case.get("env") or {}).items():
        env[k] = v.replace("__CASE__", str(cdir))
    return env


def _run_pre(items, cdir: Path, session: str | None, env: dict) -> list[str]:
    log = []
    for it in items or []:
        if callable(it):
            it(cdir)
            log.append(f"[准备] {getattr(it, '__name__', 'python')}")
            continue
        if isinstance(it, tuple) and it[0] == "out":
            _, argv, fname = it
            code, out, err = raw(argv, cdir, session, env_extra=env)
            (cdir / fname).write_text(out, encoding="utf-8")
        elif isinstance(it, tuple) and it[0] == "nosess":
            code, out, err = raw(it[1], cdir, None, env_extra=env)
        else:
            code, out, err = raw(it, cdir, session, env_extra=env)
        argv = it[1] if isinstance(it, tuple) else it
        log.append(f"gmt {' '.join(map(str, argv))}  → exit {code}" + (f"  {err.strip()[:160]}" if code else ""))
    return log


def _new_files(cdir: Path, before: set) -> list[Path]:
    return sorted(p for p in cdir.rglob("*") if p.is_file() and p not in before
                  and "native" not in p.relative_to(cdir).parts)


def _grid_text(cdir: Path, p: Path) -> str:
    code, out, err = raw(["grd2xyz", str(p)], cdir)
    return out if code == 0 else ("ERR" + err)


def _same_png(a: Path, b: Path) -> bool:
    from PyQt5.QtGui import QImage
    if any("未解码" in png_has_content(p)[1] for p in (a, b)):
        return False
    ia, ib = QImage(str(a)), QImage(str(b))
    return not ia.isNull() and ia == ib


def execute(case: dict) -> dict:
    cid = case["id"]
    m = case["m"]
    cdir = WORK / "cases" / cid
    if cdir.exists():
        shutil.rmtree(cdir, ignore_errors=True)
    cdir.mkdir(parents=True)
    env = case_env(case, cdir)
    sess_mode = case.get("sess", "wrap" if MODS[m]["is_plotting"] else None)
    session = f"c{cid}" if sess_mode else None
    t0 = time.time()
    log: list[str] = []
    if sess_mode == "wrap":
        code, _, err = raw(["begin", cid, "png"] + (["E30"] if case["k"] == "B" and case["m"] in {"contour", "mask", "sac", "subplot", "ternary"} else []), cdir, session, env_extra=env)
        log.append(f"gmt begin {cid} png  → exit {code}")
    log += _run_pre(case.get("pre"), cdir, session, env)
    before = set(p for p in cdir.rglob("*") if p.is_file())
    res = app_run(m, case.get("a", []), cdir, session, stdin=case.get("stdin"), env_extra=env,
                  timeout=case.get("timeout", 300), fields_extra=case.get("fx"))
    log.append(("软件拒绝运行：" + res["err"]) if res.get("app_reject") else
               f"{'' if res['argv'][0]=='compat67' else 'gmt '}{' '.join(res['argv'])}  → exit {res['code']}")
    if m == "subplot" and res.get("app_reject"):
        ext.abandon_session(GMT, cdir, {**server.gmt_env(session), **env})
    else:
        log += _run_pre(case.get("post"), cdir, session, env)
    png_ok, png_note = None, ""
    if sess_mode == "wrap" and res["code"] != 0:
        ext.abandon_session(GMT, cdir, {**server.gmt_env(session), **env})
        log.append("模块失败，按软件做法放弃会话（不出图）")
    elif sess_mode == "wrap":
        code, _, err = raw(["end"], cdir, session, env_extra=env)
        log.append(f"gmt end  → exit {code}" + (f"  {err.strip()[:160]}" if code else ""))
        png_ok, png_note = png_has_content(cdir / f"{cid}.png")
        if code == -9:
            png_note += f"；gmt end 超过 {END_LIMIT}s（图上无可见内容时 GMT 裁边失败、改出整块画布），已结束进程树"
    ctx = Ctx(case, cdir, res, session)
    exp = case.get("exp", "ok")
    ok, detail = True, ""
    try:
        if exp == "ok":
            if res.get("app_reject"):
                ok, detail = False, res["err"]
            elif res["code"] != 0:
                ok, detail = False, f"exit {res['code']}：{res['err'].strip()[:300]}"
        elif exp == "err":
            if res["code"] == 0 and not res.get("app_reject"):
                ok, detail = False, "预期报错却成功退出"
            elif res.get("kind") == "crash":
                ok, detail = False, "GMT 崩溃，不是有意义的报错：" + res["err"].strip()[-160:]
            elif not (res["err"].strip()) or res.get("kind") == "silent":
                ok, detail = False, "GMT 非零退出但没有任何说明（软件只能给出通用提示）"
            else:
                detail = "按预期拒绝：" + _first_error(res["err"])
        if ok and sess_mode == "wrap" and exp == "ok" and not case.get("nopng"):
            if not png_ok:
                ok, detail = False, f"图件检查失败：{png_note}"
        if ok and case.get("chk"):
            got = case["chk"](ctx)
            if isinstance(got, tuple):
                ok2, d2 = got
            else:
                ok2, d2 = bool(got), ""
            ok = ok and ok2
            detail = "；".join(x for x in (detail, d2) if x)
    except Exception as exc:  # noqa: BLE001
        ok, detail = False, f"检查出错：{type(exc).__name__}: {exc}"
    native = _native(case, cdir, res, sess_mode, env) if case.get("nat", True) else "本条不做原生对照"
    if png_note:
        detail = "；".join(x for x in (detail, f"PNG {png_note}") if x)
    status = "通过" if ok else "失败"
    if png_note and "未解码" in png_note:
        status = "受阻"
    if m == "mlconverter" and "No module named" in res["err"]:
        status, detail = "受阻", res["err"][:300]
    elif res.get("kind") == "crash" or res["code"] == -9:
        status = "失败"
        detail = "异常终止或超时，不能算有效边界处理。" + res["err"][:300]
    elif case.get("blocked"):
        status = "受阻"
        detail = case["blocked"] + ("；实测：" + detail if detail else "")
    if status == "通过" and any(word in detail + native for word in ("未解码", "无提示", "像素不同", "格点不同")):
        status = "受阻"
        detail = "证据不足或与基准不符。" + detail
    evidence = [str(p.relative_to(ROOT)) for p in sorted(cdir.glob("*")) if p.is_file()][:12]
    (cdir / "log.txt").write_text("\n".join(log) + "\n\n[stdout]\n" + res["out"][:20000] + "\n[stderr]\n" + res["err"][:20000],
                                  encoding="utf-8")
    return {
        "id": cid, "module": m, "kind": "正例" if case["k"] == "P" else "边界",
        "status": status, "detail": detail, "expect": case.get("e", ""), "argv": res["argv"],
        "fields": res["fields"], "code": res["code"], "app_reject": bool(res.get("app_reject")),
        "native": native, "log": log, "evidence": [str((cdir / "log.txt").relative_to(ROOT))] + evidence,
        "seconds": round(time.time() - t0, 2), "stdout_head": res["out"][:600], "stderr_head": res["err"][:600],
    }


def _first_error(err: str) -> str:
    for line in err.splitlines():
        if "ERROR" in line or "错误" in line or "拒绝" in line or "not" in line.lower():
            return line.strip()[:200]
    return err.strip().splitlines()[0][:200] if err.strip() else ""


def _native(case: dict, cdir: Path, res: dict, sess_mode, env: dict) -> str:
    """用户在命令行直接敲同一条命令（不经软件）的结果，与软件结果比较。"""
    ndir = cdir / "native"
    ndir.mkdir(exist_ok=True)
    m = case["m"]
    session = f"n{case['id']}" if sess_mode else None
    if sess_mode == "wrap":
        raw(["begin", case["id"], "png"] + (["E30"] if case["k"] == "B" and case["m"] in {"contour", "mask", "sac", "subplot", "ternary"} else []), ndir, session, env_extra=env)
    _run_pre(case.get("pre"), ndir, session, env)
    before = set(p for p in ndir.rglob("*") if p.is_file())
    argv = [m] + [str(a) for a in case.get("native_argv", case.get("a", []))]
    code, out, err = raw(argv, ndir, session, stdin=case.get("stdin"), env_extra=env,
                         timeout=case.get("timeout", 300))
    raw_code = code
    code = ext.judge_result(m, code, err)[0]
    if m == "subplot" and res.get("app_reject"):
        ext.abandon_session(GMT, ndir, {**server.gmt_env(session), **env})
    else:
        _run_pre(case.get("post"), ndir, session, env)
    if sess_mode == "wrap" and (code != 0 or res.get("app_reject")):
        ext.abandon_session(GMT, ndir, {**server.gmt_env(session), **env})
    elif sess_mode == "wrap":
        raw(["end"], ndir, session, env_extra=env)
    parts = [f"原生 gmt {' '.join(argv)} → exit {raw_code}" + ("（退出码 0 但输出 GMT 错误，按失败计）" if raw_code == 0 and code else "")]
    if res.get("app_reject"):
        first = next((ln.strip() for ln in err.splitlines() if ln.strip()), "无任何提示")
        return f"软件在调用 GMT 前拦下；同样输入直接交给 GMT：exit {raw_code}，{first[:160]}"
    if (code == 0) != (res["code"] == 0):
        parts.append("退出状态与软件不一致")
        return "；".join(parts)
    if res["out"] or out:
        parts.append("标准输出一致" if _norm(out) == _norm(res["out"]) else "标准输出不同")
    for p in sorted(ndir.rglob("*")):
        if not p.is_file() or p in before:
            continue
        mine = cdir / p.relative_to(ndir)
        if not mine.exists():
            continue
        if p.suffix.lower() == ".png":
            parts.append(f"{p.name} 像素{'一致' if _same_png(p, mine) else '不同'}")
        elif p.suffix.lower() in (".nc", ".grd"):
            parts.append(f"{p.name} 格点{'一致' if _grid_text(ndir, p) == _grid_text(cdir, mine) else '不同'}")
        elif p.stat().st_size < 2_000_000 and p.suffix.lower() not in (".pdf", ".ps", ".eps", ".jpg"):
            parts.append(f"{p.name} {'一致' if _norm(p.read_text('utf-8', 'replace')) == _norm(mine.read_text('utf-8', 'replace')) else '不同'}")
    return "；".join(parts)


def _norm(text: str) -> str:
    keep = []
    for line in text.replace("\r", "").splitlines():
        if "Command :" in line or "gmt_version" in line or "Created by" in line or "<!-- " in line:
            continue
        keep.append(line.replace(str(WORK), "").replace(str(WORK).replace("\\", "/"), ""))
    out = "\n".join(keep)
    return out.replace("/native", "").replace("\\native", "")


CSV_COLS = ["编号", "分类", "模块", "名称", "用途", "用例类型", "测试设计（待精化）", "验收状态", "EXE版本及哈希",
            "输入及工程", "界面操作", "预期及容差", "原生对照", "实际结果", "真实命令及退出码", "证据路径", "失败或受阻原因"]


def write_outputs(results: list[dict], version: str) -> dict:
    review = ROOT / "work" / "review" / "GMT_316条基础验收用例.csv"
    base = {}
    if review.exists():
        with open(review, encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh):
                base[(row["模块"], "正例" if "正" in row["用例类型"] else "边界")] = row
    out_rows = []
    for r in results:
        row = dict(base.get((r["module"], r["kind"]), {}))
        row.setdefault("模块", r["module"])
        row.setdefault("分类", MODS[r["module"]].get("category_label",""))
        row.setdefault("用途", MODS[r["module"]].get("title",""))
        row.setdefault("名称", r["module"])
        row.setdefault("测试设计（待精化）", r["expect"])
        row.setdefault("用例类型", r["kind"])
        row["编号"] = row.get("编号") or r["id"]
        row["验收状态"] = r["status"]
        row["EXE版本及哈希"] = version
        row["输入及工程"] = json.dumps(r["fields"], ensure_ascii=False)
        row["界面操作"] = "无界面，传入字段：" + "，".join(
            f"{k}={v}" for k, v in r["fields"].items() if not k.endswith("_on"))[:400]
        row["预期及容差"] = r["expect"]
        row["原生对照"] = r["native"]
        row["实际结果"] = r["detail"]
        row["真实命令及退出码"] = ("软件拒绝（未调用 GMT）" if r["app_reject"] else
                                  "gmt " + " ".join(r["argv"]) + f"  exit={r['code']}")
        row["证据路径"] = "; ".join(r["evidence"][:6])
        row["失败或受阻原因"] = "" if r["status"] == "通过" else r["detail"]
        out_rows.append(row)
    csv_path = WORK / "GMT_316条基础验收用例_结果.csv"
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=CSV_COLS, extrasaction="ignore")
        w.writeheader()
        w.writerows(out_rows)
    counts = {}
    for r in results:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    mods = {}
    for r in results:
        mods.setdefault(r["module"], []).append(r["status"])
    mod_counts = {"通过": 0, "失败": 0, "受阻": 0}
    for sts in mods.values():
        if "失败" in sts:
            mod_counts["失败"] += 1
        elif "受阻" in sts:
            mod_counts["受阻"] += 1
        else:
            mod_counts["通过"] += 1
    summary = {"version": version, "cases": len(results), "case_counts": counts, "modules": len(mods),
               "module_counts": mod_counts, "time": time.strftime("%Y-%m-%d %H:%M:%S")}
    (WORK / "census316.json").write_text(json.dumps({"summary": summary, "results": results}, ensure_ascii=False, indent=1),
                                         encoding="utf-8")
    return summary


def main(argv: list[str]) -> int:
    import census_cases
    if not GMT or _gmt_version() != "6.7.0":
        raise RuntimeError("需要 GMT 6.7.0")
    if not (D / "prism.txt").exists() or "--prepare" in argv:
        prepare()
    only = [a for a in argv if not a.startswith("--")]
    cases = census_cases.all_cases()
    if only:
        cases = [c for c in cases if c["m"] in only or c["id"] in only]
    version = _exe_version()
    old = {}
    js = WORK / "census316.json"
    if only and js.exists():
        old = {r["id"]: r for r in json.loads(js.read_text(encoding="utf-8"))["results"]}
    results = dict(old)
    for c in cases:
        try:
            r = execute(c)
        except Exception as exc:  # noqa: BLE001
            import traceback
            r = {"id": c["id"], "module": c["m"], "kind": "正例" if c["k"] == "P" else "边界", "status": "失败",
                 "detail": f"运行器异常：{type(exc).__name__}: {exc}", "expect": c.get("e", ""), "argv": [c["m"]],
                 "fields": {}, "code": None, "app_reject": False, "native": "", "log": [traceback.format_exc()],
                 "evidence": [], "seconds": 0, "stdout_head": "", "stderr_head": ""}
        results[r["id"]] = r
        print(f"{r['id']} {r['module']:<15} {r['kind']} {r['status']}  {r['detail'][:150]}", flush=True)
        (WORK / "census316.partial.json").write_text(json.dumps(list(results.values()), ensure_ascii=False), encoding="utf-8")
    ordered = [results[c["id"]] for c in census_cases.all_cases() if c["id"] in results]
    summary = write_outputs(ordered, version)
    print(json.dumps(summary, ensure_ascii=False))
    return int(any(r["status"] != "通过" for r in ordered))


def _exe_version() -> str:

    ver = "GMT Studio 1.1"
    if getattr(sys, "frozen", False):
        return f"EXE {ver}，GMT {_gmt_version()}，SHA256 {hashlib.sha256(Path(sys.executable).read_bytes()).hexdigest()}，命令构建器测试"
    tag = f"源码 {ver}，GMT {_gmt_version()}"
    tag += f"，{sys.platform} 命令构建器测试，未启动 EXE"
    return tag


def _gmt_version() -> str:
    code, out, err = raw(["--version"], ROOT)
    return out.strip() or "?"


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    if "--data" in sys.argv:
        prepare()
        print("data ok", len(list(D.iterdir())))
    else:
        sys.exit(main(sys.argv[1:]))
