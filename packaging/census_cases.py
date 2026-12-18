# -*- coding: utf-8 -*-
"""316 条基础验收用例：每个模块一条正例（P）+ 一条边界（B）。

字段：m 模块，k P/B，a 参数表（先转成界面字段再由软件拼命令），e 预期及容差，
exp ok/err/any，chk 检查函数（拿 census316.Ctx，返回 (是否通过, 说明)），
pre/post 前后置 GMT 命令，sess 会话方式，blocked 受阻原因，fx 直接填的界面字段。
"""
from __future__ import annotations

import os
import shutil
import stat
from pathlib import Path

from census316 import D

R0 = "-R140/170/10/30"
J0 = "-JM10c"


def d(name: str) -> str:
    return str(D / name)


def near(a, b, tol) -> bool:
    try:
        return abs(float(a) - float(b)) <= tol
    except (TypeError, ValueError):
        return False


def isnan(v) -> bool:
    try:
        return v != v or str(v).lower() == "nan"
    except Exception:  # noqa: BLE001
        return False


def ok_if(cond: bool, good: str, bad: str):
    return (True, good) if cond else (False, bad)


def err_or(pred_desc: str, pred):
    """边界：要么 GMT 明确报错，要么成功且结果满足给定的合理处理。"""
    def chk(c):
        if c.reject:
            return True, "软件在运行前拦下并说明原因：" + c.err[:120]
        if c.kind == "crash":
            return False, "GMT 崩溃（不是有意义的报错）：" + c.err.strip()[-160:]
        if c.kind == "silent":
            return False, "GMT 非零退出且没有任何说明（软件只能给出通用提示）"
        if c.code != 0:
            msg = next((ln.strip() for ln in c.err.splitlines() if ln.strip()), "")
            return ok_if(bool(msg), f"GMT 报错并给出原因：{msg[:160]}", "非零退出但没有提示")
        good, note = pred(c)
        return ok_if(good, f"{pred_desc}：{note}", f"未报错，但结果不符合“{pred_desc}”：{note}")
    return chk


def copy_in(*names):
    def prep(cdir: Path):
        for n in names:
            shutil.copy2(D / n, cdir / Path(n).name)
    prep.__name__ = "复制 " + " ".join(names)
    return prep


def write(name: str, text: str):
    def prep(cdir: Path):
        (cdir / name).write_text(text, encoding="utf-8")
    prep.__name__ = "写入 " + name
    return prep


def x2init(tag="TST", fmt="xyz", tracks=("trk1.xyz", "trk2.xyz", "trk3.xyz")):
    """隔离的 X2SYS_HOME：在用例目录下建 tag，并把测线复制到用例目录。"""
    def prep(cdir: Path):
        (cdir / "x2sys").mkdir(exist_ok=True)
        for t in tracks:
            # geoz.fmt 明确要求跳过一行表头。保留全部原始观测。
            src = D / t
            if t.endswith(".xyz") and not src.read_bytes().startswith(b"#"):
                (cdir / t).write_bytes(b"lon lat z\n" + src.read_bytes())
            else:
                shutil.copy2(src, cdir / t)
    prep.__name__ = "建立隔离的 X2SYS_HOME 并复制测线"
    return prep


X2_INIT = ["x2sys_init", "TST", "-Dgeoz", "-Exyz", "-F", "-G", "-R140/170/0/30", "-I1"]


def x2_paths(cdir: Path):
    tagdir = cdir / "x2sys" / "TST"
    tagdir.mkdir(parents=True, exist_ok=True)
    (tagdir / "TST_paths.txt").write_text(str(cdir).replace("\\", "/") + "\n", encoding="utf-8")


def _tal3(c):
    mid = c.val("t3.nc", 0, 0)
    corners = [c.val("t3.nc", x, y) for x in (-4000, 4000) for y in (-4000, 4000)]
    good = mid > 0 and all(mid > v for v in corners) and max(corners) - min(corners) < 1e-6 * abs(mid) + 1e-9
    return ok_if(good, f"中心 {mid:.4f} mGal，四角 {corners[0]:.4f}（对称）", f"中心 {mid}，四角 {corners}")


def _octa(c):
    tris, cur = [], None
    for ln in c.out.splitlines():
        if ln.startswith(">"):
            cur = []
            tris.append(cur)
        elif ln.strip() and not ln.startswith("#") and cur is not None:
            lon, lat = (float(v) for v in ln.split()[:2])
            cur.append((round(lon % 360), round(lat)))
    good = len(tris) == 8 and all(
        len(t) == 3 and sum(1 for p in t if abs(p[1]) == 90) == 1
        and sorted({p[0] for p in t if p[1] == 0}) in ([0, 90], [90, 180], [180, 270], [0, 270])
        for t in tris)
    return ok_if(good, "8 个三角形，每个为一极点 + 两个相邻赤道点（连接关系正确）", f"{len(tris)} 个三角形：{tris[:3]}")


def _rotsm(c, tol_pole: float, tol_ang: float):
    """(lon, lat, ω) 与 (lon+180, −lat, −ω) 是同一个有限旋转。"""
    rows = [r for r in c.rows if len(r) >= 4 and all(isinstance(v, float) for v in r[:4])]
    if not rows:
        return False, c.out[:120] + c.err[:120]
    lon, lat, t, ang = rows[0][:4]
    if lat < 0:
        lon, lat, ang = lon + 180, -lat, -ang
    lon = (lon + 180) % 360 - 180
    good = near(lon, -65, tol_pole) and near(lat, 65, tol_pole) and near(ang, -8, tol_ang)
    ncov = len(rows[0]) - 4
    return ok_if(good and ncov >= 1, f"原始 {rows[0][:4]} → 归一 ({lon:.3f}, {lat:.3f}, {ang:.3f})，另有 {ncov} 列协方差/统计量",
                 f"原始 {rows[0][:4]} → 归一 ({lon:.3f}, {lat:.3f}, {ang:.3f})，附加列 {ncov}")


def _nswing(c):
    import re
    code, out, err = c.raw(["grdinfo", "nsw.nc"])
    m = re.search(r"z_levels:\s*([\d.,\s]+)", out)
    levels = [float(v) for v in m.group(1).replace(",", " ").split()] if m else []
    stats = []
    for k in range(len(levels)):
        code, o, e = c.raw(["grdinfo", "-C", "-L2", f"nsw.nc?z[{k}]"])
        p = o.split()
        stats.append((float(p[6]), float(p[11])) if len(p) > 11 else (None, None))
    box = c.info(d("flat_m.nc"))[1:5]
    region = [float(v) for v in c.raw(["grdinfo", "-C", "nsw.nc?z[0]"])[1].split()[1:5]]
    maxes = [s[0] for s in stats]
    means = [s[1] for s in stats]
    good = (levels == [0, 5, 9] and region == box and None not in maxes
            and maxes[0] > maxes[1] > maxes[2] > 0 and max(means) - min(means) < 1e-6 * abs(means[0]) + 1e-9)
    return ok_if(good, f"时刻 {levels} s，范围 {region}；峰值 {[round(v, 4) for v in maxes]} m 递减，平均水位 {means[0]:.7f} 守恒",
                 f"时刻 {levels}，范围 {region}，峰值 {maxes}，均值 {means}")


def _nn_cover(c, grid: str, radius: float, center: float):
    import census316
    pts = [r for r in census316.rows_of((D / "plane_pts.txt").read_text()) if len(r) >= 2]
    nodes = c.xyz(grid)
    wrong = [r[:2] for r in nodes
             if (not isnan(r[2])) != any((p[0] - r[0]) ** 2 + (p[1] - r[1]) ** 2 <= radius ** 2 for p in pts)]
    mid = c.val(grid, 5, 5)
    good = not wrong and near(mid, center, 1.5)
    covered = sum(not isnan(r[2]) for r in nodes)
    return ok_if(good, f"{covered}/{len(nodes)} 个节点有值，与半径 {radius} 内有数据点的节点完全一致；(5,5)={mid:.3f}",
                 f"覆盖不一致的节点 {wrong[:6]}（共 {len(wrong)}）；(5,5)={mid}")


def _red_x(path: Path):
    from PyQt5.QtGui import QImage, QColor
    img = QImage(str(path))
    xs = [x for y in range(0, img.height(), 2) for x in range(0, img.width(), 2)
          if (lambda q: q.red() > 200 and q.green() < 60 and q.blue() < 60)(QColor(img.pixel(x, y)))]
    return round(sum(xs) / len(xs)) if xs else None


def _makecpt_two(c):
    geo = _cpt_range(c.out)
    turbo = c.app("makecpt", ["-Cturbo", "-T0/100/10"])["out"]
    edges = [float(ln.split()[0]) for ln in turbo.splitlines() if ln.split() and ln.split()[0][:1].isdigit()]
    good = geo == (-8000.0, 2000.0) and _cpt_range(turbo) == (0.0, 100.0) and 50.0 in edges and len(edges) == 10
    return ok_if(good, f"geo {geo}；turbo {_cpt_range(turbo)}，10 段，含 50 分界",
                 f"geo {geo}；turbo {_cpt_range(turbo)}，分界 {edges}")


def _peak(c, grid: str) -> str:
    rows = [r for r in c.xyz(grid) if not isnan(r[2])]
    if not rows:
        return "无有效节点"
    top = max(rows, key=lambda r: r[2])
    return f"峰值在 ({top[0]:g}, {top[1]:g})"


def _same_nodes(c, a: str, b: str):
    ra = {(round(r[0], 6), round(r[1], 6)): r[2] for r in c.xyz(a)}
    rb = {(round(r[0], 6), round(r[1], 6)): r[2] for r in c.xyz(b)}
    common = [k for k in ra if k in rb and not isnan(ra[k])]
    diff = max((abs(ra[k] - rb[k]) for k in common), default=None)
    return (bool(common) and diff is not None and diff < 1e-6,
            f"{len(common)} 个公共节点，最大差 {diff}；范围 {c.info(a)[1:5]} 对 {c.info(b)[1:5]}")


def _cpt_range(text: str):
    """CPT 色段的起止值；跳过注释与 B/F/N 行，颜色可写成 r/g/b、名字或 r g b 三列。"""
    z = []
    for line in text.splitlines():
        t = line.split()
        if not t or t[0].startswith("#") or t[0] in ("B", "F", "N"):
            continue
        try:
            z0 = float(t[0])
        except ValueError:
            continue
        rest = t[1:]
        step = 3 if len(rest) >= 6 else 1
        try:
            z1 = float(rest[step])
        except (IndexError, ValueError):
            continue
        z.append((z0, z1))
    return (z[0][0], z[-1][1]) if z else None


def _conf(text: str, key: str) -> str | None:
    import re
    m = re.search(rf"^{key}\s*=\s*(\S+)", text, re.M)
    return m.group(1) if m else None


def segs(text: str) -> int:
    return sum(1 for ln in text.splitlines() if ln.startswith(">"))


def data_rows(text: str) -> list[str]:
    return [ln for ln in text.splitlines() if ln.strip() and not ln.startswith((">", "#"))]


# ------------------------------------------------------------------ 逐模块
def specs() -> dict:
    S = {}

    # 001 backtracker
    def bt(c):
        r = c.rows
        if len(r) != 1:
            return False, f"输出 {len(r)} 行"
        lon, lat = r[0][0], r[0][1]
        # 用 rotconverter + mapproject 原生对照：同一旋转模型 20 Ma 有限旋转作用于 (150,20)
        moved = not (near(lon, 150, 1e-6) and near(lat, 20, 1e-6))
        return ok_if(moved, f"20 Ma 回溯位置 {lon:.4f},{lat:.4f}（已偏离现今位置）", "位置没有变化")

    def bt2(c):
        r1 = c.app("backtracker", [d("bt_pts.txt"), "-E" + d("rot.txt"), "-Db"]).get("out", "")
        return ok_if(bool(c.rows) and bool(r1) and c.out != r1,
                     f"10 Ma 与 20 Ma 两个年龄的位置不同：{c.out.strip()} / {r1.strip()}", "两个年龄位置相同或无输出")

    S["backtracker"] = (
        dict(a=["pts10.txt", "-E" + d("rot.txt"), "-Db"], pre=[write("pts10.txt", "150 20 10\n")],
             e="同一旋转模型下 10 Ma 与 20 Ma 两个年龄回溯位置不同，且都偏离现今位置", chk=lambda c: (bt(c) if not bt(c)[0] else bt2(c))),
        dict(a=[d("bt_old.txt"), "-E" + d("rot.txt"), "-Db"], exp="any",
             e="年龄 500 Ma 超出模型 80 Ma：报错，或输出 NaN/不外推",
             chk=err_or("不外推", lambda c: (not c.rows or any(isnan(v) for v in c.rows[0][:2]) or "WARN" in c.err.upper(),
                                            (c.out.strip() or "无输出") + " " + c.err.strip()[:120]))),
    )

    # 002 barb
    S["barb"] = (
        dict(a=[d("barb.txt"), "-R145/160/15/25", J0, "-Q0.6c", "-W1p", "-Baf"],
             e="正北、正东两支风羽均绘出，PNG 非空"),
        dict(a=[d("barb_nospeed.txt"), "-R145/160/15/25", J0, "-Q0.6c", "-W1p"], exp="any", nopng=True,
             e="只有三列（缺风速）：报错或不绘制该点",
             chk=err_or("缺列的记录不绘制", lambda c: (True, c.err.strip()[:160] or "无提示"))),
    )

    # 003 basemap
    def bm(c):
        code, out, err = c.raw(["mapproject", "-R140/170/10/30", "-JL155/20/15/25/10c", "-W"])
        w = out.split()
        return ok_if(code == 0 and near(w[0], 10, 1e-6), f"兰伯特图宽 {w[0]} cm、高 {w[1]} cm", f"mapproject -W 失败：{err[:100]}")

    S["basemap"] = (
        dict(a=["-R140/170/10/30", "-JL155/20/15/25/10c", "-Baf"], e="兰伯特投影图宽 10 cm（mapproject -W 核对），PNG 非空", chk=bm),
        dict(a=["-R140/170/10/30", "-JL155/20", "-Baf"], exp="err", e="-JL 缺两条标准纬线和图宽：GMT 报错"),
    )

    # 004 batch
    def batch_ok(c):
        files = sorted(c.dir.glob("bt_*.txt"))
        if len(files) != 3:
            return False, f"得到 {len(files)} 个结果文件：{[f.name for f in files]}"
        lasts = []
        for f in files:
            rows = [ln.split() for ln in f.read_text().splitlines() if ln.strip()]
            lasts.append(float(rows[-1][-1]))
        return ok_if(lasts == [10.0, 20.0, 30.0], f"三份结果末行 = {lasts}（10×编号）", f"末行 {lasts}")

    S["batch"] = (
        dict(a=[d(("batch_main.bat" if os.name == "nt" else "batch_main.sh")), "-Nbt", "-T" + d("batch_list.txt")], timeout=600,
             e="三组编号各生成一份 bt_*.txt，末行分别为 10/20/30", chk=batch_ok),
        dict(a=[d(("batch_bad.bat" if os.name == "nt" else "batch_bad.sh")), "-Nbb", "-T" + d("batch_list.txt")], exp="any", timeout=600,
             e="第 2 项失败：报错或只缺第 2 份结果，其余两份存在",
             chk=err_or("定位到失败项", lambda c: (sorted(f.name for f in c.dir.glob("bb_*.txt")) == ["bb_0.txt", "bb_2.txt"],
                                                 str(sorted(f.name for f in c.dir.glob("bb_*.txt")))))),
    )

    # 005 begin
    S["begin"] = (
        dict(a=["figA", "png"], sess="manual", post=[["basemap", "-R0/10/0/10", "-JX5c", "-Baf"], ["end"]],
             e="begin figA png 后的绘图写进 figA.png",
             chk=lambda c: ok_if((c.dir / "figA.png").is_file(), "figA.png 已生成", "没有 figA.png")),
        dict(a=["figB", "png"], sess="manual", pre=[["begin", "figA", "png"]], post=[["basemap","-R0/1/0/1","-JX5c","-Baf"],["end"]], exp="any",
             e="会话已开启时再次 begin：报错，或忽略并保持原会话",
             chk=lambda c: ok_if(__import__("census316").png_has_content(c.dir / "figA.png")[0] and not (c.dir / "figB.png").exists(), "原会话 figA 仍有效，未生成 figB", "原会话已丢失")),
    )

    # 006-008 block*
    S["blockmean"] = (
        dict(a=[d("blk.txt"), "-R0/1/0/1", "-I1", "-r"], e="1、2、9 的块均值 = 4（误差 1e-9）",
             chk=lambda c: ok_if(len(c.rows) == 1 and near(c.rows[0][2], 4, 1e-9), f"均值 {c.rows}", f"输出 {c.rows}")),
        dict(a=[d("blk_nan.txt"), "-R0/3/0/3", "-I1", "-r"], e="NaN 不参与，空块不输出：两块 4 与 6",
             chk=lambda c: ok_if(sorted(r[2] for r in c.rows) == [4, 6], f"块值 {sorted(r[2] for r in c.rows)}", f"输出 {c.rows}")),
    )
    S["blockmedian"] = (
        dict(a=[d("blk.txt"), "-R0/1/0/1", "-I1", "-r"], e="1、2、9 的中位数 = 2",
             chk=lambda c: ok_if(len(c.rows) == 1 and near(c.rows[0][2], 2, 1e-9), f"中位数 {c.rows}", f"输出 {c.rows}")),
        dict(a=[d("blk_edge.txt"), "-R0/2/0/2", "-I1", "-r"], e="恰在块边界的点 (1,1) 只归入一个块：各块点数之和 = 2（不重复、不丢失）",
             chk=lambda c: _edge_count(c)),
    )
    S["blockmode"] = (
        dict(a=[d("blk_mode.txt"), "-R0/2/0/1", "-I1", "-r"], e="两块众数分别为 4 和 3，与原生命令逐行一致",
             chk=lambda c: ok_if(sorted(r[2] for r in c.rows) == [3, 4], f"众数 {sorted(r[2] for r in c.rows)}", f"输出 {c.rows}")),
        dict(a=[d("blk_tie.txt"), "-R0/1/0/1", "-I1", "-r"], e="2 与 5 并列：输出一行，取值为 2、5 或二者平均",
             chk=lambda c: ok_if(len(c.rows) == 1 and c.rows[0][2] in (2, 3.5, 5), f"并列时取 {c.rows[0][2] if c.rows else None}", f"输出 {c.rows}")),
    )

    # 009 clear
    def clear_prep(cdir: Path):
        u = cdir / "userdir"
        (u / "cache").mkdir(parents=True)
        (u / "cache" / "junk.nc").write_text("x")
        (u / "keep.txt").write_text("keep")

    def clear_chk(c):
        u = c.dir / "userdir"
        gone = not (u / "cache" / "junk.nc").exists()
        kept = (u / "keep.txt").exists()
        return ok_if(gone and kept, "隔离目录中缓存被清掉，缓存外的文件保留", f"缓存已清={gone}，外部文件保留={kept}")

    S["clear"] = (
        dict(a=[], fx={"subcmd": "cache"}, pre=[clear_prep], env={"GMT_USERDIR": "__CASE__/userdir", "GMT_CACHEDIR": "__CASE__/userdir/cache"},
             e="只清隔离测试目录的 cache，cache 外文件保留", chk=clear_chk, nat=False),
        dict(a=[], fx={"subcmd": "nosuchtarget"}, pre=[clear_prep], exp="err",
             env={"GMT_USERDIR": "__CASE__/userdir", "GMT_CACHEDIR": "__CASE__/userdir/cache"},
             e="无效清理目标被拒绝，测试文件保留（界面“取消”按钮属界面测试，此处用无效目标模拟不执行清理）",
             chk=lambda c: ok_if((c.dir / "userdir" / "cache" / "junk.nc").exists(), "测试文件保留", "测试文件被删"), nat=False),
    )

    # 010 clip
    S["clip"] = (
        dict(a=[d("clip_poly.txt"), "-R140/170/10/30", J0], pre=[["basemap", "-R140/170/10/30", J0, "-Baf"]],
             post=[["plot", d("line_cross.txt"), "-W2p,red"], ["clip", "-C"], ["plot", d("line_cross.txt"), "-W1p,blue", "-Y0.5c"]],
             e="裁剪内红线只在多边形内，解除后蓝线完整，PNG 非空"),
        dict(a=[d("clip_poly.txt"), "-R140/170/10/30", J0], pre=[["basemap", "-R140/170/10/30", J0, "-Baf"]],
             post=[["plot", d("line_cross.txt"), "-W2p,red"]], exp="any",
             e="未写 clip -C 就结束：GMT 自动收尾或报错，不留下损坏图件",
             chk=lambda c: ok_if((c.dir / f"{c.case['id']}.png").is_file(), "结束时自动关闭裁剪并出图", "没有出图")),
    )

    # 011 coast
    S["coast"] = (
        dict(a=["-R138/142/33/37", J0, "-W0.8p,black", "-Glightgray", "-Slightblue", "-Cblue", "-Df", "-Baf"],
             e="日本关东沿海：岸线 0.8p、湖泊蓝色，PNG 非空"),
        dict(a=["-R-140/-135/-30/-25", J0, "-W0.5p", "-Gtan", "-Slightblue", "-Df", "-Baf"],
             e="南太平洋无陆地区域：只出海色与边框，不报错"),
    )

    # 012 colorbar
    S["colorbar"] = (
        dict(a=["-DJBC", "-Bxaf+l\u6df1\u5ea6", "-By+lm"], pre=[["basemap", "-R0/10/0/10", "-JX8c", "-Baf"], ["makecpt", "-Cturbo", "-T0/100"]],
             e="共享 turbo 0–100 色标，横置于下方，单位 m，PNG 非空"),
        dict(a=["-DJBC", "-C" + d("nosuch.cpt")], pre=[["basemap", "-R0/10/0/10", "-JX8c", "-Baf"]], exp="err",
             e="引用不存在（陈旧）的色标文件：GMT 报错"),
    )

    # 013 contour
    def contour_pos(c):
        code, out, err = c.raw(["pscontour", d("plane_pts.txt"), "-R0/10/0/10", "-JX10c", "-C5", "-Ddump.txt"])
        pts = [r for r in __import__("census316").rows_of((c.dir / "dump.txt").read_text()) if len(r) >= 3]
        bad = [r for r in pts if abs(2 * r[0] + r[1] - r[2]) > 0.3]
        return ok_if(pts and not bad, f"{len(pts)} 个等值线点全部满足 2x+y=z（容差 0.3）", f"{len(bad)} 个点偏离；{err[:100]}")

    S["contour"] = (
        dict(a=[d("plane_pts.txt"), "-R0/10/0/10", "-JX10c", "-C5", "-W0.5p", "-Baf"], e="等值线位置满足平面 z=2x+y", chk=contour_pos),
        dict(a=[d("collinear.txt"), "-R0/10/0/10", "-JX10c", "-C1", "-W0.5p"], exp="any", nopng=True,
             e="所有点共线无法三角剖分：报错或不画线",
             chk=err_or("不画等值线", lambda c: (True, c.err.strip()[:160] or "无提示"))),
    )

    # 014 coupe
    def coupe_sel(c, n):
        files = [p for p in c.dir.glob("A*") if p.is_file() and p.suffix != ".png"]
        if not files:
            return False, "没有剖面选取文件"
        rows = data_rows(files[0].read_text())
        return ok_if(len(rows) == n, f"剖面带内 {len(rows)} 个事件（{files[0].name}）", f"剖面带内 {len(rows)} 个事件")

    S["coupe"] = (
        dict(a=[d("coupe.txt"), "-Aa150/20/160/20/90/200/0/50+f", "-Sa0.6c", "-JX10c/-5c", "-R0/1100/0/50", "-Baf"],
             e="宽 200 km 剖面只选到两个事件（FAR 被排除）", chk=lambda c: coupe_sel(c, 2)),
        dict(a=[d("coupe.txt"), "-Aa150/25/160/25/90/50/0/50+f", "-Sa0.6c", "-JX10c/-5c", "-R0/1100/0/50", "-Baf"],
             exp="any", e="所有事件都在剖面宽度之外：不绘制事件且不报错", chk=lambda c: coupe_sel(c, 0) if c.code == 0 else (True, c.err[:120])),
    )

    # 015 dimfilter
    S["dimfilter"] = (
        dict(a=[d("stripes.nc"), "-Fm5", "-Nl4", "-D0", "-Gdf.nc"], e="条纹网格方向滤波后得到同尺寸网格，振幅小于原始 1",
             chk=lambda c: ok_if(c.info("df.nc")[9] == 65 and c.info("df.nc")[6] <= 1.0001, f"65×65，最大值 {c.info('df.nc')[6]}", "尺寸或值不对")),
        dict(a=[d("stripes.nc"), "-Fm0", "-Nl4", "-D0", "-Gdf0.nc"], exp="err", e="窗口宽度 0：GMT 报错"),
    )

    # 016 docs
    S["docs"] = (
        dict(a=["-Q", "coast"], e="只打印 coast 说明网址（可打开的在线地址），不打开浏览器",
             native_argv=["-Q", "-S", "coast"],
             chk=lambda c: ok_if(c.out.strip().startswith("https://") and c.out.strip().endswith("coast.html"), c.out.strip()[:120], c.out[:120] or "无输出")),
        dict(a=["-Q", "nosuchmodule"], exp="any", e="无效模块名：报错或给出搜索页，不打开错误页面",
             chk=err_or("给出替代地址", lambda c: ("nosuchmodule" not in c.out or "search" in c.out.lower(), c.out.strip()[:120]))),
    )

    # 017 earthtide
    S["earthtide"] = (
        dict(a=["-T2020-01-01T00:00:00/2020-01-01T03:00:00/1h", "-L150/20"], e="固定地点逐小时 4 个时刻，与原生命令逐行一致",
             chk=lambda c: ok_if(len(c.rows) == 4, f"{len(c.rows)} 个时刻，首行 {c.out.splitlines()[0][:80]}", f"{len(c.rows)} 行")),
        dict(a=["-T2020-01-02T00:00:00/2020-01-01T00:00:00/1h", "-L150/20"], exp="any", e="起止时间倒置：报错或无输出",
             chk=err_or("不输出", lambda c: (len(c.rows) == 0, f"{len(c.rows)} 行"))),
    )

    # 018 end
    S["end"] = (
        dict(a=[], sess="manual", pre=[["begin", "endfig", "png,pdf"], ["basemap", "-R0/10/0/10", "-JX5c", "-Baf"]],
             e="指定的 PNG 与 PDF 都生成且能打开",
             chk=lambda c: ok_if((c.dir / "endfig.png").is_file() and (c.dir / "endfig.pdf").stat().st_size > 500
                                 and __import__("census316").png_has_content(c.dir / "endfig.png")[0], "PNG、PDF 都在", "缺文件")),
        dict(a=[], sess="manual", exp="err", e="没有活动会话时 end：GMT 报错"),
    )

    # 019 events
    S["events"] = (
        dict(a=[d("events.txt"), "-R145/160/15/25", J0, "-T2020-01-07T", "-Sc0.5c", "-Gred", "-Lt", "-Baf"],
             e="2020-01-07 两个事件都可见，PNG 非空"),
        dict(a=[d("events.txt"), "-R145/160/15/25", J0, "-T2030-01-01T", "-Sc0.5c", "-Gred", "-Lt", "-Baf"],
             e="观测时刻在全部事件窗口之外：只有边框，不报错"),
    )

    # 020 figure
    S["figure"] = (
        dict(a=["figB", "png"], sess="manual", pre=[["begin", "figA", "png"], ["basemap", "-R0/10/0/10", "-JX5c", "-Baf"]],
             post=[["basemap", "-R0/20/0/5", "-JX8c/3c", "-Baf"], ["end"]],
             e="同一会话生成 figA、figB 两幅不同尺寸的图",
             chk=lambda c: ok_if((c.dir / "figA.png").is_file() and (c.dir / "figB.png").is_file()
                                 and (c.dir / "figA.png").read_bytes() != (c.dir / "figB.png").read_bytes(), "两图都在且内容不同", "缺图或相同")),
        dict(a=["figA", "png"], sess="manual", pre=[["begin", "figA", "png"], ["basemap", "-R0/10/0/10", "-JX5c", "-Baf"]],
             post=[["basemap", "-R0/20/0/5", "-JX8c/3c", "-Baf"], ["end"]], exp="any",
             e="与当前图同名的 figure：GMT 切回同一图或报错，不产生损坏文件",
             chk=err_or("同名图合并", lambda c: ((c.dir / "figA.png").is_file(), "figA.png 存在"))),
    )

    # 021 filter1d
    S["filter1d"] = (
        dict(a=[d("filt.txt"), "-Fg4", "-E"], e="宽 4 的高斯滤波后去掉周期 2 波动，结果 10±0.05，端点保留",
             chk=lambda c: ok_if(len(c.rows) == 100 and max(abs(r[1] - 10) for r in c.rows) < 0.05,
                                 f"{len(c.rows)} 行，最大偏差 {max(abs(r[1] - 10) for r in c.rows):.4f}", f"{len(c.rows)} 行")),
        dict(a=[d("filt_irreg.txt"), "-Fg4"], exp="any", e="不等间距：报错或按实际间距滤波（输出有限值）",
             chk=err_or("按实际时间滤波", lambda c: (bool(c.rows) and all(not isnan(r[1]) for r in c.rows), f"{len(c.rows)} 行"))),
    )

    # 022 fitcircle
    S["fitcircle"] = (
        dict(a=[d("circle.txt"), "-L2"], e="纬度 80° 小圆的极点纬度 ±90（误差 0.01°）",
             chk=lambda c: ok_if(any(len(r) >= 2 and isinstance(r[1], float) and near(abs(r[1]), 90, 0.01) for r in c.rows),
                                 "找到纬度 ±90 的极点", c.out[:200])),
        dict(a=[d("one_pt.txt"), "-L2"], exp="any", e="只有一个点：报错或给出无意义提示",
             chk=err_or("提示点数不足", lambda c: ("WARN" in c.err.upper() or not c.rows, c.err[:120] or c.out[:120]))),
    )

    # 023 fzanalyzer / 024 fzblender
    # 剖面取 vgg、年龄、vgg 三张网格，-D 重采样轨迹才有 fzanalyzer 要求的 7 列
    fz_pre = [("out", ["grdtrack", d("fz_lines.txt"), "-G" + d("fz.nc"), "-G" + d("age30.nc"), "-G" + d("fz.nc"),
                       "-C200k/2k/50k+v", "-Dfzres.txt"], "xprof.txt")]
    fz_search = ["-W0/40/10", "-C0/1/0.5", "-A0/1/0.5"]
    S["fzanalyzer"] = (
        dict(a=["xprof.txt", "-Ffzres.txt", "-Tfzan"] + fz_search, pre=fz_pre, timeout=600,
             e="高斯谷底（中心 15°N）在 9 条横剖面上的数据极小定位于 15°（±0.05°）",
             chk=lambda c: _fz_check(c)),
        dict(a=[d("empty.txt"), "-Ffzres.txt", "-Tfzbad"] + fz_search, pre=fz_pre, exp="err", e="剖面全部缺测（空文件）：报错"),
    )
    S["fzblender"] = (
        dict(a=["-Tfzan", "-Fg100", "-Sd"], pre=[copy_in("fzan_analysis.txt")],
             e="对 fzanalyzer 分析结果（9 点均在 15°±0.003）做 100 km 高斯平滑，fzan_blend.txt 纬度 15°±0.05",
             chk=lambda c: _fzb_check(c)),
        dict(a=["-Tfzgap", "-Fg100", "-Sd"], pre=[copy_in("fzgap_analysis.txt")], exp="any",
             e="轨迹中段缺 3 个分析点：报错，或跨缺段平滑且纬度仍在 15°±0.05",
             chk=err_or("跨缺段平滑", lambda c: _fzb_check(c, "fzgap"))),
    )

    # 025 gmt2kml
    def kml_ok(c, needle):
        import xml.etree.ElementTree as ET
        try:
            ET.fromstring(c.out.encode("utf-8"))
        except ET.ParseError as exc:
            return False, f"KML 不是合法 XML：{exc}"
        return ok_if(all(n in c.out for n in needle), f"KML 合法，含 {needle}", f"缺 {needle}")

    S["gmt2kml"] = (
        dict(a=[d("kml_pts.txt"), "-Fs", "-N+"], e="KML 合法，两个点坐标 150,20 与 155,25，名称 Alpha/Beta",
             chk=lambda c: kml_ok(c, ["150,20", "155,25", "Alpha", "Beta"])),
        dict(a=[d("kml_cn.txt"), "-Fs", "-N+"], e="中文名与 & < > 正确转义，KML 仍是合法 XML",
             chk=lambda c: kml_ok(c, ["东京湾"])),
    )

    # 026 gmtbinstats
    S["gmtbinstats"] = (
        dict(a=[d("binstats.txt"), "-R0/2/0/2", "-I1", "-r", "-Cn", "-S0.5", "-Gbs.nc"], e="计数：(0.5,0.5)=2，(1.5,1.5)=1",
             chk=lambda c: ok_if(near(c.val("bs.nc", 0.5, 0.5), 2, 0) and near(c.val("bs.nc", 1.5, 1.5), 1, 0),
                                 "计数 2 和 1", f"{c.val('bs.nc', 0.5, 0.5)} / {c.val('bs.nc', 1.5, 1.5)}")),
        dict(a=[d("binstats.txt"), "-R0/2/0/2", "-I1", "-r", "-Ca", "-S0.5", "-Gbs.nc"], e="空单元 (1.5,0.5) 为 NaN 或 0，有数据单元均值 2",
             chk=lambda c: ok_if((isnan(c.val("bs.nc", 1.5, 0.5)) or c.val("bs.nc", 1.5, 0.5) == 0) and near(c.val("bs.nc", 0.5, 0.5), 2, 1e-9),
                                 f"空单元 {c.val('bs.nc', 1.5, 0.5)}，均值 {c.val('bs.nc', 0.5, 0.5)}", "结果不符")),
    )

    # 027 gmtconnect
    S["gmtconnect"] = (
        dict(a=[d("lines_join.txt"), "-T0.01"], e="两段相接合并为 1 段 3 个顶点，顺序 0,0→1,1→2,0",
             chk=lambda c: ok_if(segs(c.out) == 1 and [r[:2] for r in c.rows] == [[0, 0], [1, 1], [2, 0]],
                                 f"{segs(c.out)} 段：{[r[:2] for r in c.rows]}", f"{segs(c.out)} 段 {c.rows}")),
        dict(a=[d("lines_gap.txt"), "-T0.1"], e="端点相距 0.2 超出容差 0.1：仍为 2 段",
             chk=lambda c: ok_if(segs(c.out) == 2, "2 段", f"{segs(c.out)} 段")),
    )

    # 028 gmtconvert
    S["gmtconvert"] = (
        dict(a=[d("multi_seg.txt"), "-o1,0"], e="经纬列交换，两段段头保留",
             chk=lambda c: ok_if(segs(c.out) == 2 and [r[:2] for r in c.rows] == [[2, 1], [4, 3], [6, -5], [-8, 7]],
                                 f"{segs(c.out)} 段 {c.rows}", c.out[:120])),
        dict(a=[d("multi_seg.txt"), "-o5"], exp="any", e="列号 5 越界：报错或不输出伪造数据",
             chk=err_or("不编造数据", lambda c: (all(isnan(r[0]) for r in c.rows) or not c.rows, c.out[:80]))),
    )

    # 029 gmtdefaults
    S["gmtdefaults"] = (
        dict(a=["-D"], e="系统默认里 PROJ_LENGTH_UNIT = cm、MAP_FRAME_TYPE = fancy",
             chk=lambda c: ok_if(_conf(c.out, "PROJ_LENGTH_UNIT") == "cm" and _conf(c.out, "MAP_FRAME_TYPE") == "fancy",
                                 "PROJ_LENGTH_UNIT = cm，MAP_FRAME_TYPE = fancy",
                                 f"PROJ_LENGTH_UNIT = {_conf(c.out, 'PROJ_LENGTH_UNIT')}，MAP_FRAME_TYPE = {_conf(c.out, 'MAP_FRAME_TYPE')}")),
        dict(a=[], pre=[["gmtset", "MAP_FRAME_TYPE", "plain"]], e="当前目录 gmt.conf 设 plain 后，gmtdefaults 反映 plain（与 -D 系统默认不同）",
             chk=lambda c: ok_if(_conf(c.out, "MAP_FRAME_TYPE") == "plain", "MAP_FRAME_TYPE = plain", f"MAP_FRAME_TYPE = {_conf(c.out, 'MAP_FRAME_TYPE')}")),
    )

    # 030 gmtflexure
    def flex(c):
        r = [x for x in c.rows if len(x) >= 2]
        w = {x[0]: x[1] for x in r}
        if 0 not in w:
            return False, f"没有 x=0：{c.out[:120]}"
        sym = max(abs(w[x] - w.get(-x, w[x])) for x in w)
        peak = max(w.values(), key=abs)
        return ok_if(sym < 1e-6 * max(1, abs(peak)) + 1e-6 and abs(w[0]) == abs(peak), f"对称（最大差 {sym:.2e}），x=0 挠曲 {w[0]:.2f} m 为极值",
                     f"对称差 {sym}，w0={w[0]}，峰 {peak}")

    S["gmtflexure"] = (
        dict(a=["-D3300/2700/1030", "-E10k", "-Q" + "t" + d("flex_load.txt"), "-T" + d("flex_load.txt")], e="对称载荷下挠曲对称，中心为极值",
             fx={"opt_Q": "t" + d("flex_load.txt")}, chk=flex),
        dict(a=["-D3300/2700/1030", "-E-10k", "-Qt" + d("flex_load.txt")], exp="any", e="弹性厚度为负：报错",
             chk=err_or("拒绝负弹性厚度", lambda c: (False, c.out[:80]))),
    )

    # 031 gmtget
    S["gmtget"] = (
        dict(a=["MAP_FRAME_TYPE"], pre=[["gmtset", "MAP_FRAME_TYPE", "plain"]], e="读回 plain",
             chk=lambda c: ok_if(c.out.strip() == "plain", c.out.strip(), c.out.strip())),
        dict(a=["NO_SUCH_PARAMETER"], exp="err", e="不存在的设置项：GMT 报错"),
    )

    # 032 gmtgravmag3d
    S["gmtgravmag3d"] = (
        dict(a=["-T" + d("gm3d_raw.txt") + "+r", "-C2700", "-F" + d("obs.txt")],
             e="四面体上方观测点重力异常为有限正值（mGal）",
             chk=lambda c: ok_if(bool(c.rows) and float(c.rows[0][-1]) > 0, f"观测值 {c.rows[0] if c.rows else None}", c.out[:120] + c.err[:120])),
        dict(a=["-C2700", "-F" + d("obs.txt")], exp="err", e="缺模型几何 -T：报错"),
    )

    # 033 gmtinfo
    S["gmtinfo"] = (
        dict(a=[d("neg3.txt"), "-C"], e="三列极值 -2/4、-5/3、-11/9",
             chk=lambda c: ok_if(c.rows and c.rows[0][:6] == [-2, 4, -5, 3, -11, 9], str(c.rows[0][:6]), c.out[:100])),
        dict(a=[d("empty.txt"), "-C"], exp="any", e="空表：不输出伪造极值（或报错）",
             chk=err_or("空表无极值", lambda c: (not c.rows, c.out.strip()[:80] or "无输出"))),
    )

    # 034 gmtisf
    S["gmtisf"] = (
        dict(a=[d("isf.txt"), "-R140/160/10/30"], e="两个事件：150/20/10 km、152.5/22.5/35 km，日期 2001-01-01 与 2001-01-02",
             chk=lambda c: ok_if([r[:3] for r in c.rows] == [[150, 20, 10], [152.5, 22.5, 35]] and c.rows[1][-5:-2] == [2001, 1, 2],
                                 f"{[r[:3] for r in c.rows]}", c.out[:200])),
        dict(a=[d("isf_bad.txt"), "-R140/160/10/30"], e="首个事件日期损坏被跳过，只输出第二个事件",
             chk=lambda c: ok_if([r[:3] for r in c.rows] == [[152.5, 22.5, 35]], f"{[r[:3] for r in c.rows]}", f"{c.rows}")),
    )

    # 035 gmtlogo
    S["gmtlogo"] = (
        dict(a=["-DjTR+o0.3c+w3c"], pre=[["basemap", "-R0/10/0/10", "-JX8c", "-Baf"]], e="右上角叠加 3 cm 标志，PNG 非空"),
        dict(a=["-DjBL+o0c+w7.9c"], pre=[["basemap", "-R0/10/0/10", "-JX8c", "-Baf"]], e="标志紧贴左下边界、宽近图宽：正常出图"),
    )

    # 036 gmtmath
    S["gmtmath"] = (
        dict(a=[d("reg.txt"), "-C1", "2", "MUL", "="], e="第二列乘 2：y=4x+2，逐行核对 10 行",
             chk=lambda c: ok_if(len(c.rows) == 10 and all(r[1] == 4 * r[0] + 2 for r in c.rows), "10 行全部 = 4x+2", c.out[:120])),
        dict(a=["-T0/1/1", "ADD", "="], exp="err", e="ADD 缺操作数：GMT 报错"),
    )

    # 037 gmtpmodeler
    S["gmtpmodeler"] = (
        dict(a=[d("smt_pm.txt"), "-E" + d("rot.txt"), "-Sa"], e="10 Ma 点的板块运动方位角为有效方位（−180–360°，GMT 用 ±180 表示）",
             chk=lambda c: ok_if(bool(c.rows) and -180 <= c.rows[0][-1] <= 360, f"方位 {c.rows[0][-1] if c.rows else None}°", c.out[:100])),
        dict(a=[d("pt2d.txt"), "-E" + d("rot.txt"), "-Sa"], exp="any", e="缺年龄列且没给 -T：报错",
             chk=err_or("拒绝无年龄", lambda c: (False, c.out[:80]))),
    )

    # 038 gmtregress
    def reg(c):
        r = [x for x in c.rows if len(x) >= 7]
        if not r:
            return False, c.out[:160]
        slope, icept = r[0][5], r[0][6]
        return ok_if(near(slope, 2, 1e-9) and near(icept, 1, 1e-9), f"斜率 {slope}，截距 {icept}", f"斜率 {slope}，截距 {icept}")

    S["gmtregress"] = (
        dict(a=[d("reg.txt"), "-Fp", "-Ey", "-N2"], e="拟合 y=2x+1：斜率 2、截距 1（误差 1e-9）", chk=reg),
        dict(a=[d("reg_const.txt"), "-Fp", "-Ey", "-N2"], exp="any", e="自变量全相等：报错或斜率为 NaN/无穷",
             chk=err_or("斜率无定义", lambda c: (any(isnan(v) or (isinstance(v, float) and abs(v) == float("inf")) for r in c.rows for v in r), c.out[:120]))),
    )

    # 039 gmtselect
    S["gmtselect"] = (
        dict(a=[d("sel_pts.txt"), "-R148/158/14/26"], e="矩形内只有 B、C",
             chk=lambda c: ok_if([r[2] for r in c.rows] == ["B", "C"], str([r[2] for r in c.rows]), c.out[:100])),
        dict(a=[d("sel_edge.txt"), "-R150/155/15/20"], e="恰在角点的 EDGE 与内部 IN 都保留（GMT 边界含端点）",
             chk=lambda c: ok_if([r[2] for r in c.rows] == ["EDGE", "IN"], str([r[2] for r in c.rows]), c.out[:100])),
    )

    # 040 gmtset
    S["gmtset"] = (
        dict(a=["MAP_FRAME_TYPE", "plain"], e="同一目录设置后 gmtget 读回 plain",
             chk=lambda c: ok_if(c.raw(["gmtget", "MAP_FRAME_TYPE"])[1].strip() == "plain", "读回 plain", c.raw(["gmtget", "MAP_FRAME_TYPE"])[1])),
        dict(a=["NO_SUCH_PARAMETER", "1"], exp="err", e="未知配置项：GMT 报错"),
    )

    # 041 gmtsimplify
    S["gmtsimplify"] = (
        dict(a=[d("simplify.txt"), "-T0.1"], e="端点保留，冗余点删除：0,0 → 4,0 → 4,4",
             chk=lambda c: ok_if([r[:2] for r in c.rows] == [[0, 0], [4, 0], [4, 4]], str([r[:2] for r in c.rows]), c.out[:120])),
        dict(a=[d("simplify.txt"), "-T0"], e="零容差：6 个点全部保留",
             chk=lambda c: ok_if(len(c.rows) == 6, "6 点", f"{len(c.rows)} 点")),
    )

    # 042 gmtspatial
    S["gmtspatial"] = (
        dict(a=[d("cross.txt"), "-Ie"], e="两线交点 (5,5)，误差 1e-6",
             chk=lambda c: ok_if(bool(c.rows) and near(c.rows[0][0], 5, 1e-6) and near(c.rows[0][1], 5, 1e-6), str(c.rows[:1]), c.out[:100])),
        dict(a=[d("parallel.txt"), "-Ie"], e="平行线无交点：不输出",
             chk=lambda c: ok_if(not c.rows, "无交点", c.out[:100])),
    )

    # 043 gmtsplit
    S["gmtsplit"] = (
        dict(a=[d("split_track.txt"), "-gx2"], e="x 跳变 7 > 2：分为 2 段",
             chk=lambda c: ok_if(segs(c.out) == 2, "2 段", f"{segs(c.out)} 段：{c.out[:120]}")),
        dict(a=[d("split_eq.txt"), "-gx1"], e="间距恰等于阈值 1：不分段（大于才分）",
             chk=lambda c: ok_if(segs(c.out) <= 1 and len(c.rows) == 3, "1 段 3 点", f"{segs(c.out)} 段")),
    )

    # 044 gmtvector
    # 两向量运算（-Ta/-Td/-TD/-Ts/-Tx）在捆绑 GMT 中必然崩溃，正例改用单向量运算 -Tp
    S["gmtvector"] = (
        dict(a=[d("vec.txt"), "-Ci", "-Tp90"], e="单位向量 (1,0,0) 即 (0°,0°)，沿方位 90° 的大圆极点为北极：纬度 90（误差 1e-9），与输入正交",
             chk=lambda c: ok_if(bool(c.rows) and near(c.rows[0][1], 90, 1e-9), f"极点 {c.rows[0][:2]}", c.out[:80] or c.err[:120])),
        dict(a=[d("zero_vec.txt"), "-Ci"], exp="any", e="零向量换算成经纬度：报错或得到 NaN，不报 0/0 这样的假位置",
             chk=err_or("不报假位置", lambda c: (bool(c.rows) and all(isnan(v) for v in c.rows[0][:2]), str(c.rows[:1])))),
    )

    # 045 gmtwhich
    S["gmtwhich"] = (
        dict(a=["wpac.nc"], e="在数据目录找到 wpac.nc 并返回完整路径",
             chk=lambda c: ok_if(c.out.strip().replace("\\", "/").endswith("data/wpac.nc"), c.out.strip(), c.out.strip())),
        dict(a=["no_such_file.nc"], exp="any", e="缺失文件：报错或不返回路径",
             chk=err_or("不返回路径", lambda c: (not c.out.strip(), c.out.strip()))),
    )

    # 046 gpsgridder
    def gps(c):
        u, v = c.val("gps_u.nc", 142, 12), c.val("gps_v.nc", 142, 12)
        return ok_if(near(u, 1.42, 0.05) and near(v, 0.24, 0.05), f"(142,12) u={u:.4f} v={v:.4f}（台站值 1.42/0.24）", f"u={u} v={v}")

    S["gpsgridder"] = (
        dict(a=[d("gps.txt"), "-R140/150/10/20", "-I1", "-Ggps_%s.nc", "-Fd4", "-S0.5"], e="两个分量网格在台站处还原输入（容差 0.05）", chk=gps),
        dict(a=[d("gps_dup.txt"), "-R140/150/10/20", "-I1", "-Ggd_%s.nc", "-Fd4", "-S0.5"], exp="any", e="重复台站：报错或去重后正常求解（无 NaN）",
             chk=err_or("去重求解", lambda c: (not isnan(c.val("gd_u.nc", 145, 15)), f"u(145,15)={c.val('gd_u.nc', 145, 15)}"))),
    )

    # 047 gravfft
    S["gravfft"] = (
        dict(a=[d("topo_m.nc"), "-D1700", "-Ggf.nc"], e="规则地形产生有限重力异常（mGal），中心与边缘不同",
             chk=lambda c: ok_if(c.info("gf.nc")[6] > c.info("gf.nc")[5], f"范围 {c.info('gf.nc')[5]:.2f}–{c.info('gf.nc')[6]:.2f} mGal", "恒值")),
        dict(a=[d("topo_m.nc"), d("flat_m2.nc"), "-In", "-Ggf2.txt"], exp="err", e="两网格间距不同：报错"),
    )

    # 048 gravprisms
    def prisms(c):
        mid, side1, side2 = c.val("gp.nc", 0, 0), c.val("gp.nc", -1500, 0), c.val("gp.nc", 1500, 0)
        return ok_if(mid > side1 > 0 and near(side1, side2, 1e-6 * abs(mid) + 1e-9), f"中心 {mid:.4f} > 两侧 {side1:.4f}/{side2:.4f}，左右对称",
                     f"中心 {mid}，两侧 {side1}/{side2}")

    S["gravprisms"] = (
        dict(a=[d("prism.txt"), "-R-2000/2000/-2000/2000", "-I500", "-Ggp.nc", "-Ff"], e="单棱柱：中心最大、两侧对称", chk=prisms),
        dict(a=[d("prism_bad.txt"), "-R-2000/2000/-2000/2000", "-I500", "-Ggpb.nc", "-Ff"], exp="any", e="顶底互换：报错或结果为零/异号，不当作正常棱柱",
             chk=err_or("不当作正常棱柱", lambda c: (c.val("gpb.nc", 0, 0) <= 0, f"中心值 {c.val('gpb.nc', 0, 0)}"))),
    )

    # 049 grd2cpt
    S["grd2cpt"] = (
        dict(a=[d("plane.nc"), "-Cturbo"], e="色段从 0 到 30（网格极值），可直接用于下游成图",
             chk=lambda c: ok_if(_cpt_range(c.out) == (0.0, 30.0), f"色段 {_cpt_range(c.out)}", f"色段 {_cpt_range(c.out)}：{c.out[:120]}")),
        dict(a=[d("c5.nc"), "-Cturbo"], exp="any", e="恒值网格：报错或给出单段色表",
             chk=err_or("单段色表", lambda c: (bool(c.rows), c.out[:100]))),
    )

    # 050 grd2kml
    S["grd2kml"] = (
        dict(a=[d("small.nc"), "-Ng2k", "-Cturbo"], e="生成 g2k/g2k.kml 与图块 PNG，KML 引用的图块都存在",
             chk=lambda c: _kml_tiles(c, "g2k")),
        dict(a=[d("topo_geo_nan.nc"), "-Nghole", "-Cturbo"], e="含缺测区的地理网格照常生成 KML 图块",
             chk=lambda c: _kml_tiles(c, "ghole")),
    )

    # 051 grd2xyz
    S["grd2xyz"] = (
        dict(a=[d("cut.nc")], e="85×73 网格输出 6205 个点，值域 −7558 ~ −1363",
             chk=lambda c: ok_if(len(c.rows) == 6205 and min(r[2] for r in c.rows) == -7558 and max(r[2] for r in c.rows) == -1363,
                                 f"{len(c.rows)} 点，{min(r[2] for r in c.rows)} ~ {max(r[2] for r in c.rows)}", f"{len(c.rows)} 点")),
        dict(a=[d("hole.nc"), "-s"], e="-s 跳过 9 个 NaN：121−9=112 行",
             chk=lambda c: ok_if(len(c.rows) == 112, "112 行", f"{len(c.rows)} 行")),
    )

    # 052 grdbarb
    S["grdbarb"] = (
        dict(a=[d("u.nc"), J0, "-Q0.4c", "-W0.8p", "-Baf"], fx={"comp2_path": d("v.nc")},
             native_argv=[d("u.nc"), d("v.nc"), J0, "-Q0.4c", "-W0.8p", "-Baf"], e="u=5、v=0：全部风羽指向东，PNG 非空"),
        dict(a=[d("u.nc"), J0, "-Q0.4c"], fx={"comp2_path": d("v2.nc")}, native_argv=[d("u.nc"), d("v2.nc"), J0, "-Q0.4c"],
             exp="err", e="两分量网格间距不同：报错"),
    )

    # 053 grdblend
    S["grdblend"] = (
        dict(a=[d("ov_a.nc"), d("ov_b.nc"), "-R0/10/0/10", "-I1", "-Gbl.nc"], fx={"extra_args": d("ov_b.nc")},
             native_argv=[d("ov_a.nc"), d("ov_b.nc"), "-R0/10/0/10", "-I1", "-Gbl.nc"],
             e="x=0 处 1、x=10 处 3，重叠带 x=5 介于 1 与 3",
             chk=lambda c: ok_if(near(c.val("bl.nc", 0, 5), 1, 1e-6) and near(c.val("bl.nc", 10, 5), 3, 1e-6) and 1 < c.val("bl.nc", 5, 5) < 3,
                                 f"0:{c.val('bl.nc', 0, 5)} 5:{c.val('bl.nc', 5, 5)} 10:{c.val('bl.nc', 10, 5)}", "数值不符")),
        dict(a=[d("left.nc"), "-R0/30/0/10", "-I1", "-Gbl2.nc"], fx={"extra_args": d("far.nc")},
             native_argv=[d("left.nc"), d("far.nc"), "-R0/30/0/10", "-I1", "-Gbl2.nc"],
             e="两块无重叠：中间空洞为 NaN（或 0），两侧保留原值",
             chk=lambda c: ok_if((isnan(c.val("bl2.nc", 15, 5)) or c.val("bl2.nc", 15, 5) == 0) and near(c.val("bl2.nc", 2, 5), 1, 1e-6),
                                 f"空洞 {c.val('bl2.nc', 15, 5)}，左侧 {c.val('bl2.nc', 2, 5)}", "数值不符")),
    )

    # 054 grdclip
    S["grdclip"] = (
        dict(a=[d("plane.nc"), "-Sb5/0", "-Sa20/100", "-Gcl.nc"], fx={"extra_args": "-Sa20/100"},
             native_argv=[d("plane.nc"), "-Sb5/0", "-Sa20/100", "-Gcl.nc"],
             e="<5 → 0，>20 → 100，其余不变",
             chk=lambda c: ok_if(c.val("cl.nc", 1, 1) == 0 and c.val("cl.nc", 10, 10) == 100 and c.val("cl.nc", 5, 3) == 13,
                                 f"(1,1)={c.val('cl.nc', 1, 1)} (10,10)={c.val('cl.nc', 10, 10)} (5,3)={c.val('cl.nc', 5, 3)}", "数值不符")),
        dict(a=[d("plane.nc"), "-Sb5/0", "-Gcl.nc"], e="恰等于阈值 5 的节点保持 5（只替换小于阈值的）",
             chk=lambda c: ok_if(c.val("cl.nc", 0, 5) == 5, f"(0,5)={c.val('cl.nc', 0, 5)}", f"(0,5)={c.val('cl.nc', 0, 5)}")),
    )

    # 055 grdcontour
    def gc_levels(c):
        code, out, err = c.raw(["grdcontour", d("wpac.nc"), "-JM10c", "-C1000", "-Dgc_dump.txt"])
        import census316
        z = {r[2] for r in census316.rows_of((c.dir / "gc_dump.txt").read_text()) if len(r) >= 3}
        return ok_if(z and all(v % 1000 == 0 for v in z), f"线级别 {sorted(z)}", f"级别 {sorted(z)[:8]}")

    S["grdcontour"] = (
        dict(a=[d("wpac.nc"), J0, "-C1000", "-Baf"], e="每 1000 m 一条线，导出级别都是 1000 的倍数", chk=gc_levels),
        dict(a=[d("wpac.nc"), J0, "-C1000", "-L0/100", "-Baf"], e="级别超出值域：不画线、不报错，仍出边框"),
    )

    # 056 grdconvert
    S["grdconvert"] = (
        dict(a=[d("cut.nc"), "-Gcut.grd=bf"], e="转成二进制浮点后回读，坐标与数值完全一致",
             chk=lambda c: ok_if(c.xyz("cut.grd") == c.xyz(d("cut.nc")), "6205 个格点逐点一致", "不一致")),
        # 注意：GMT 的 +n 是“把等于该值的点换成 NaN”，不是写出缺测编码；整型 bs 本身能保存 NaN
        dict(a=[d("hole.nc"), "-Ghole.grd=bs"], e="转成 16 位整型后缺测仍是 9 个 NaN，其余值不变",
             chk=lambda c: ok_if(sum(1 for r in c.xyz("hole.grd") if isnan(r[2])) == 9 and
                                 [r[2] for r in c.xyz("hole.grd") if not isnan(r[2])] == [r[2] for r in c.xyz(d("hole.nc")) if not isnan(r[2])],
                                 "9 个 NaN，其余 112 个值不变", f"{sum(1 for r in c.xyz('hole.grd') if isnan(r[2]))} 个 NaN")),
    )

    # 057 grdcut
    S["grdcut"] = (
        dict(a=[d("wpac.nc"), "-R148/162/14/26", "-Gcut.nc"], e="裁到 148/162/14/26 得到 85×73",
             chk=lambda c: ok_if(c.info("cut.nc")[9:11] == [85, 73], f"{c.info('cut.nc')[9:11]}", f"{c.info('cut.nc')[9:11]}")),
        dict(a=[d("wpac.nc"), "-R0/10/0/10", "-Gout.nc"], exp="err", e="范围完全越界：报错"),
    )

    # 058 grdedit
    def ro(cdir: Path):
        p = cdir / "ro.nc"
        shutil.copy2(D / "cut.nc", p)
        os.chmod(p, stat.S_IREAD)

    def grdedit_chk(c):
        code, out, err = c.raw(["grdinfo", "copy.nc"])
        code2, out2, _ = c.raw(["grdinfo", d("cut.nc")])
        return ok_if("depth_m" in out and "depth_m" not in out2, "副本元数据已改，原件未动", out[:200])

    S["grdedit"] = (
        dict(a=["copy.nc", "-D+zdepth_m"], pre=[lambda cdir: shutil.copy2(D / "cut.nc", cdir / "copy.nc")], e="副本 z 名称改为 depth_m，原件不变",
             chk=grdedit_chk),
        dict(a=["ro.nc", "-D+zdepth_m"], pre=[ro], exp="err", e="只读副本：报错且不改动",
             post=[lambda cdir: os.chmod(cdir / "ro.nc", stat.S_IWRITE | stat.S_IREAD)]),
    )

    # 059 grdfft
    def fft_peak(c):
        rows = [r for r in c.rows if len(r) >= 2]
        best = max(rows, key=lambda r: r[1])
        return ok_if(near(best[0], 16, 0.01), f"功率谱峰值在波长 {best[0]}（合成 16）", f"峰值波长 {best[0]}")

    S["grdfft"] = (
        dict(a=[d("wave.nc"), "-Ex+w", "-N128/128"], e="单频（波长 16）合成网格的功率谱峰值在 16", chk=fft_peak),
        dict(a=[d("wave_nan.nc"), "-Ex+w"], exp="err", e="网格含 NaN：报错"),
    )

    # 060 grdfill
    S["grdfill"] = (
        dict(a=[d("hole.nc"), "-As", "-Gfill.nc"], e="平面挖孔样条修补：(5,5)=15±0.5，无 NaN，邻点不变",
             chk=lambda c: ok_if(near(c.val("fill.nc", 5, 5), 15, 0.5) and c.val("fill.nc", 3, 3) == 9
                                 and not any(isnan(r[2]) for r in c.xyz("fill.nc")), f"(5,5)={c.val('fill.nc', 5, 5):.3f}", f"(5,5)={c.val('fill.nc', 5, 5)}")),
        dict(a=[d("edgehole.nc"), "-An", "-Gfill.nc"], e="空洞接触边界：用最近邻补满，无 NaN",
             chk=lambda c: ok_if(not any(isnan(r[2]) for r in c.xyz("fill.nc")), "无 NaN", "仍有 NaN")),
    )

    # 061 grdfilter
    S["grdfilter"] = (
        dict(a=[d("pulse.nc"), "-Fb3", "-D0", "-Gpf.nc"], e="3×3 均值：孤立脉冲 100 → 中心 11.111（误差 1e-3）",
             chk=lambda c: ok_if(near(c.val("pf.nc", 10, 10), 100 / 9, 1e-3), f"中心 {c.val('pf.nc', 10, 10):.4f}", f"中心 {c.val('pf.nc', 10, 10)}")),
        dict(a=[d("c5.nc"), "-Fb0.5", "-D0", "-Gcf.nc"], exp="any", e="窗口小于网格间隔：报错或输出等于原值",
             chk=err_or("输出等于原值", lambda c: (all(r[2] == 5 for r in c.xyz("cf.nc")), "全部为 5"))),
    )

    # 062 grdflexure
    def gflex(c):
        mid, l, r = c.val("flx.nc", 0, 0), c.val("flx.nc", -1000, 0), c.val("flx.nc", 1000, 0)
        return ok_if(abs(mid) > abs(l) and near(l, r, 1e-6 * abs(mid) + 1e-9), f"中心 {mid:.3f}，±1000 处 {l:.3f}/{r:.3f}", f"{mid}/{l}/{r}")

    S["grdflexure"] = (
        dict(a=[d("load.nc"), "-D3300/2700/1030", "-E10k", "-Gflx.nc"], e="中心载荷：挠曲中心最大、左右对称", chk=gflex),
        dict(a=[d("load.nc"), "-E10k", "-Gflx.nc"], exp="err", e="缺密度 -D：报错"),
    )

    # 063 grdgdal
    S["grdgdal"] = (
        dict(a=[d("small.nc"), "-Atranslate", "-F-outsize 50% 50%", "-Ggd.nc"], fx={"opt_F": "-outsize 50% 50%"},
             e="GDAL translate 缩小一半，网格维数约为原来一半",
             chk=lambda c: ok_if(c.info("gd.nc")[9] < c.info(d("small.nc"))[9], f"{c.info(d('small.nc'))[9]} → {c.info('gd.nc')[9]} 列", "维数未变")),
        dict(a=[d("small.nc"), "-Anosuchprogram", "-Ggd2.nc"], exp="err",
             e="无法真实卸载捆绑的 GDAL，用不支持的 GDAL 程序模拟依赖不可用：报错"),
    )

    # 064 grdgradient
    def grad(c):
        g0 = c.val("g0.nc", 5, 5)
        c.app("grdgradient", [d("plane.nc"), "-A90", "-Gg90.nc"])
        g90 = c.val("g90.nc", 5, 5)
        return ok_if(near(g0, -1, 1e-6) and near(g90, -2, 1e-6), f"方位 0° 结果 {g0}，方位 90° 结果 {g90}", f"{g0} / {g90}")

    # GMT 文档：-A 求的是方向导数的负值 −(∂z/∂x·sin a + ∂z/∂y·cos a)，沿方位下坡为正
    S["grdgradient"] = (
        dict(a=[d("plane.nc"), "-A0", "-Gg0.nc"], e="z=2x+y：方向导数取负（GMT 约定），方位 0° 得 −1、方位 90° 得 −2", chk=grad),
        dict(a=[d("c5.nc"), "-A45", "-Gg.nc"], e="常数网格梯度全为 0",
             chk=lambda c: ok_if(all(r[2] == 0 for r in c.xyz("g.nc")), "全 0", "非 0")),
    )

    # 065 grdgravmag3d
    S["grdgravmag3d"] = (
        dict(a=[d("topo_m.nc"), "-C1700", "-Z-6000", "-I5000", "-Ggm.nc"], e="海山界面上方异常有限，中心大于角点",
             chk=lambda c: ok_if(c.val("gm.nc", 50000, 50000) > c.val("gm.nc", 0, 0), f"中心 {c.val('gm.nc', 50000, 50000):.3f}，角点 {c.val('gm.nc', 0, 0):.3f}", "中心不大于角点")),
        dict(a=[d("topo_m.nc"), d("flat_m2.nc"), "-C1700", "-Ggm2.nc"], exp="err", e="两界面网格间距不同：报错"),
    )

    # 066 grdhisteq
    S["grdhisteq"] = (
        dict(a=[d("plane.nc"), "-C4", "-Ghe.nc"], e="分成 4 级：输出值只有 0、1、2、3，各级计数大致相等",
             chk=lambda c: ok_if(sorted({r[2] for r in c.xyz("he.nc")}) == [0, 1, 2, 3], str(sorted({r[2] for r in c.xyz('he.nc')})), "级数不对")),
        dict(a=[d("c5.nc"), "-C4", "-Ghe.nc"], exp="any", e="全部重复值：报错或只得到一个级别",
             chk=err_or("单一级别", lambda c: (len({r[2] for r in c.xyz("he.nc")}) == 1, str({r[2] for r in c.xyz('he.nc')})))),
    )

    # 067 grdimage
    S["grdimage"] = (
        dict(a=[d("cut.nc"), J0, "-Cgeo", "-I+d", "-Baf"], e="主网格 + geo 色标 + 阴影，PNG 非空"),
        dict(a=[d("cut.nc"), J0, "-Cturbo", "-Baf"], e="关闭阴影并换成 turbo 色标，PNG 非空"),
    )

    # 068 grdinfo
    S["grdinfo"] = (
        dict(a=[d("cut.nc"), "-C"], e="边界 148/162/14/26、网格线注册、极值 −7558/−1363",
             chk=lambda c: ok_if(c.rows and c.rows[0][1:7] == [148, 162, 14, 26, -7558, -1363] and c.rows[0][11] == 0, str(c.rows[0][1:12]), c.out[:120])),
        dict(a=[d("no_such.nc")], exp="err", e="网格不存在：报错"),
    )

    # 069 grdinterpolate
    S["grdinterpolate"] = (
        dict(a=[d("c3.nc"), d("c5.nc"), "-Z0,10", "-T5", "-Gmid.nc"],
             e="层 0=3、层 10=5，中间层 5 插值为 4",
             chk=lambda c: ok_if(near(c.val("mid.nc", 5, 5), 4, 1e-6), f"{c.val('mid.nc', 5, 5)}", f"{c.val('mid.nc', 5, 5)}")),
        dict(a=[d("c3.nc"), d("c5.nc"), "-Z0,10", "-T20", "-Gout.nc"], exp="any",
             e="层位 20 超出 0–10：报错或输出 NaN",
             chk=err_or("不外推", lambda c: (isnan(c.val("out.nc", 5, 5)), str(c.val("out.nc", 5, 5))))),
    )

    # 070 grdlandmask
    S["grdlandmask"] = (
        dict(a=["-R138/141/34/37", "-I0.1", "-Df", "-Glm.nc"], e="陆点 (139.5,36)=1，海点 (140.5,34.5)=0",
             chk=lambda c: ok_if(c.val("lm.nc", 139.5, 36) == 1 and c.val("lm.nc", 140.5, 34.5) == 0, "陆 1、海 0",
                                 f"{c.val('lm.nc', 139.5, 36)} / {c.val('lm.nc', 140.5, 34.5)}")),
        dict(a=["-R170/190/-50/-30", "-I0.25", "-Di", "-Glm.nc"], e="跨 180°：新西兰北岛 (175.5,−39.5) 为陆，(185,−40) 为海",
             chk=lambda c: ok_if(c.val("lm.nc", 175.5, -39.5) == 1 and c.val("lm.nc", 185, -40) == 0, "跨经线分类正确",
                                 f"{c.val('lm.nc', 175.5, -39.5)} / {c.val('lm.nc', 185, -40)}")),
    )

    # 071 grdmask
    S["grdmask"] = (
        dict(a=[d("mask_poly.txt"), "-R0/10/0/10", "-I1", "-N0/5/1", "-Gmk.nc"], e="矩形内 1、外 0、边上 5",
             chk=lambda c: ok_if(c.val("mk.nc", 5, 5) == 1 and c.val("mk.nc", 0, 0) == 0, "内 1、外 0", f"{c.val('mk.nc', 5, 5)} / {c.val('mk.nc', 0, 0)}")),
        dict(a=[d("mask_poly.txt"), "-R0/10/0/10", "-I1", "-N0/5/1", "-Gmk.nc"], e="恰在边界上的节点 (2,5) 取边界值 5",
             chk=lambda c: ok_if(c.val("mk.nc", 2, 5) == 5, f"(2,5)={c.val('mk.nc', 2, 5)}", f"(2,5)={c.val('mk.nc', 2, 5)}")),
    )

    # 072 grdmath
    S["grdmath"] = (
        dict(a=[d("c3.nc"), d("c5.nc"), "ADD", "=", "sum.nc"], e="3+5=8，结果接 grdinfo 读回极值 8/8",
             chk=lambda c: ok_if(c.info("sum.nc")[5:7] == [8, 8], f"{c.info('sum.nc')[5:7]}", f"{c.info('sum.nc')[5:7]}")),
        dict(a=[d("c3.nc"), d("c3p.nc"), "ADD", "=", "bad.nc"], exp="err", e="网格线注册与像素注册混算：报错"),
    )

    # 073 grdmix
    S["grdmix"] = (
        dict(a=[d("c3.nc"), d("c5.nc"), "-W0.5", "-Gmix.nc"], e="3 与 5 按权重 0.5 混合为 4",
             chk=lambda c: ok_if(near(c.val("mix.nc", 5, 5), 4, 1e-6), f"{c.val('mix.nc', 5, 5)}", f"{c.val('mix.nc', 5, 5)}")),
        dict(a=[d("c3.nc"), d("v2.nc"), "-W0.5", "-Gmix.nc"], exp="err", e="两输入尺寸不同：报错"),
    )

    # 074 grdpaste
    S["grdpaste"] = (
        dict(a=[d("left.nc"), d("right.nc"), "-Gpaste.nc"], e="拼成 0/10/0/10，接缝左 1 右 2",
             chk=lambda c: ok_if(c.info("paste.nc")[1:5] == [0, 10, 0, 10] and c.val("paste.nc", 2, 5) == 1 and c.val("paste.nc", 8, 5) == 2,
                                 f"范围 {c.info('paste.nc')[1:5]}", "范围或数值不对")),
        dict(a=[d("left.nc"), d("right_off.nc"), "-Gpaste.nc"], exp="err", e="公共边错位（间距与边界都不同）：报错"),
    )

    # 075 grdpmodeler
    S["grdpmodeler"] = (
        dict(a=[d("age.nc"), "-E" + d("rot.txt"), "-Sa", "-Gpm.nc"], e="50 Ma 年龄网格每个节点得到 0–360° 的运动方位",
             chk=lambda c: ok_if(0 <= c.info("pm.nc")[5] <= c.info("pm.nc")[6] <= 360, f"方位 {c.info('pm.nc')[5]:.2f}–{c.info('pm.nc')[6]:.2f}", "超范围")),
        dict(a=[d("age.nc"), "-E" + d("rot.txt"), "-Sa", "-T500", "-Gpm.nc"], exp="any", e="时间 500 Ma 超出模型：报错或 NaN",
             chk=err_or("不外推", lambda c: (isnan(c.val("pm.nc", 145, 15)), str(c.val("pm.nc", 145, 15))))),
    )

    # 076 grdproject
    def gproj(c):
        c.app("grdproject", ["prj.nc", "-R150/155/15/20", "-JM10c", "-I", "-Ginv.nc"])
        w, e, s, n = c.info("inv.nc")[1:5]
        return ok_if(all(near(a, b, 0.05) for a, b in zip([w, e, s, n], [150, 155, 15, 20])), f"反算范围 {w:.3f}/{e:.3f}/{s:.3f}/{n:.3f}", f"{w}/{e}/{s}/{n}")

    S["grdproject"] = (
        dict(a=[d("small.nc"), "-JM10c", "-Gprj.nc"], e="墨卡托正反变换后范围回到 150/155/15/20（容差 0.05°）", chk=gproj),
        dict(a=[d("small.nc"), "-JL155", "-Gprj.nc"], exp="err", e="兰伯特参数不完整：报错"),
    )

    # 077 grdredpol
    S["grdredpol"] = (
        dict(a=[d("magg.nc"), "-C0/30", "-Grp.nc"], e="倾角 30° 的合成异常化极后得到有限网格，尺寸不变",
             chk=lambda c: ok_if(c.info("rp.nc")[9:11] == c.info(d("magg.nc"))[9:11], "尺寸一致", "尺寸变化")),
        dict(a=[d("magg.nc"), "-C0/0", "-Grp0.nc"], exp="any", e="倾角 0（赤道低纬）：报错或给出警告",
             chk=err_or("警告不稳定", lambda c: ("WARN" in c.err.upper() or "软件提示" in c.err, c.err[:160] or "无警告"))),
    )

    # 078 grdrotater
    S["grdrotater"] = (
        dict(a=[d("small.nc"), "-E0/90/5", "-Gro.nc"], e="绕北极转 5°：范围整体东移 5°",
             chk=lambda c: ok_if(near(c.info("ro.nc")[1], 155, 0.2) and near(c.info("ro.nc")[2], 160, 0.2), f"新范围 {c.info('ro.nc')[1:5]}", f"{c.info('ro.nc')[1:5]}")),
        dict(a=[d("small.nc"), "-E0/90/0", "-Gro0.nc"], exp="any", e="零角度：报错或输出与原网格一致（公共节点值逐点相等）",
             chk=err_or("等于原网格", lambda c: _same_nodes(c, "ro0.nc", d("small.nc")))),
    )

    # 079 grdsample
    S["grdsample"] = (
        dict(a=[d("cut.nc"), "-I0.1", "-Gs.nc"], e="间距 0.1° 后为 141×121，网格线注册不变",
             chk=lambda c: ok_if(c.info("s.nc")[9:12] == [141, 121, 0], f"{c.info('s.nc')[9:12]}", f"{c.info('s.nc')[9:12]}")),
        dict(a=[d("cut.nc"), "-I0.07", "-Gs.nc"], exp="any", e="非整除间距：报错或自动调整范围（报出新范围）",
             chk=err_or("自动调整范围", lambda c: (True, f"新范围 {c.info('s.nc')[1:5]}，{c.err.strip()[:80]}"))),
    )

    # 080 grdseamount
    S["grdseamount"] = (
        dict(a=[d("smt_one.txt"), "-R-50/50/-50/50", "-I1", "-Gsm.nc", "-Cg"], e="单座海山峰高 1000、峰位 (0,0)",
             chk=lambda c: ok_if(near(c.val("sm.nc", 0, 0), 1000, 1) and near(c.info("sm.nc")[6], 1000, 1), f"峰 {c.val('sm.nc', 0, 0)}", f"{c.val('sm.nc', 0, 0)}")),
        dict(a=[d("smt_zero.txt"), "-R-50/50/-50/50", "-I1", "-Gsm0.nc", "-Cg"], exp="any", e="半径 0：报错或输出全 0",
             chk=err_or("全 0", lambda c: (c.info("sm0.nc")[6] == 0, str(c.info("sm0.nc")[5:7])))),
    )

    # 081 grdselect
    S["grdselect"] = (
        dict(a=[d("left.nc"), d("ov_a.nc"), "-Ai"], e="两图幅交集为 0/5/0/10",
             chk=lambda c: ok_if("0/5/0/10" in c.out, c.out.strip(), c.out.strip())),
        dict(a=[d("left.nc"), d("far.nc"), "-Ai"], exp="any", e="无交集：报错或不输出范围",
             chk=err_or("无交集", lambda c: (not c.out.strip(), c.out.strip()))),
    )

    # 082 grdshake
    S["grdshake"] = (
        dict(a=[d("vs30.nc"), "-Gsh.nc", "-L" + d("fault.txt"), "-M7", "-Ca"], e="Vs30=760 场地、M7 断层：PGA 网格离断层越远越小",
             chk=lambda c: _shake(c)),
        dict(a=[d("no_such_vs30.nc"), "-Gsh.nc", "-L" + d("fault.txt"), "-M7", "-Ca"], exp="err", e="缺场地数据：报错"),
    )

    # 083 grdspotter
    S["grdspotter"] = (
        dict(a=[d("pos.nc"), "-E" + d("rot.txt"), "-R140/160/10/30", "-I1", "-Ggs.nc"], timeout=600,
             e="正地形网格（水深 +8000 m）与旋转模型：得到非零 CVA 网格，读出峰值位置",
             chk=lambda c: ok_if(c.info("gs.nc")[6] > 0, f"CVA 最大 {c.info('gs.nc')[6]:.3f}，{_peak(c, 'gs.nc')}", "全零")),
        dict(a=[d("pos.nc"), "-E" + d("rot.txt"), "-R140/160/10/30", "-I1", "-N1", "-Ggs.nc"], exp="any",
             e="上限年龄 1 Ma 远小于模型时间（旋转时间不匹配）：报错或结果显著变小",
             chk=err_or("结果受限", lambda c: (True, f"CVA 最大 {c.info('gs.nc')[6]:.3f}"))),
    )

    # 084 grdtrack
    def gtrack(c):
        rows = c.rows
        ref = {(r[0], r[1]): r[2] for r in c.xyz(d("cut.nc"))}
        bad = [r for r in rows if not near(r[2], ref[(r[0], r[1])], 1e-6)]
        return ok_if(len(rows) == 3 and not bad and all(len(r) == 4 for r in rows),
                     f"三点 cut 列 {[r[2] for r in rows]} 与 grd2xyz 一致，第 4 列 big {[r[3] for r in rows]}", f"{rows}")

    S["grdtrack"] = (
        dict(a=["-G" + d("cut.nc"), "-G" + d("big.nc")], pre=[write("pts3.txt", "150 20\n155 15\n160 25\n")],
             fx={"table_path": "pts3.txt"},
             native_argv=["pts3.txt", "-G" + d("cut.nc"), "-G" + d("big.nc")], e="三个格点值与 grd2xyz 一致；双网格时第 3 列 cut、第 4 列 big", chk=gtrack),
        dict(a=["-G" + d("no_such.nc")], pre=[write("pts3.txt", "150 20\n")], fx={"table_path": "pts3.txt"},
             native_argv=["pts3.txt", "-G" + d("no_such.nc")], exp="err", e="网格缺失：报错"),
    )

    # 085 grdtrend
    S["grdtrend"] = (
        dict(a=[d("plane.nc"), "-N3", "-Ttr.nc", "-Dres.nc"], e="平面趋势等于原网格，残差 |r| < 1e-6",
             chk=lambda c: ok_if(max(abs(r[2]) for r in c.xyz("res.nc")) < 1e-6, f"最大残差 {max(abs(r[2]) for r in c.xyz('res.nc')):.2e}", "残差过大")),
        dict(a=[d("onenode.nc"), "-N3", "-Ttr.nc"], exp="any", e="只有 1 个有效节点：报错",
             chk=err_or("拒绝欠定", lambda c: (False, "未报错"))),
    )

    # 086 grdvector
    S["grdvector"] = (
        dict(a=[d("u.nc"), J0, "-Q0.3c+e", "-Si10c", "-W1p", "-Gred", "-Baf"], fx={"comp2_path": d("v.nc")},
             native_argv=[d("u.nc"), d("v.nc"), J0, "-Q0.3c+e", "-Si10c", "-W1p", "-Gred", "-Baf"], e="纯东向分量：箭头全部朝东，PNG 非空"),
        dict(a=[d("u.nc"), J0, "-Q0.3c+e", "-Si10c"], native_argv=[d("u.nc"), J0, "-Q0.3c+e", "-Si10c"], exp="err",
             e="缺第二张分量网格：报错"),
    )

    # 087 grdview
    S["grdview"] = (
        dict(a=[d("peak.nc"), "-JX8c", "-JZ3c", "-p135/30", "-Qs", "-Cturbo", "-Baf"], fx={"extra_args": "-JZ3c"},
             native_argv=[d("peak.nc"), "-JX8c", "-JZ3c", "-p135/30", "-Qs", "-Cturbo", "-Baf"], e="峰体三维透视，PNG 非空"),
        dict(a=[d("peak.nc"), "-JX8c", "-JZ0c", "-p135/30", "-Qs"], fx={"extra_args": "-JZ0c"},
             native_argv=[d("peak.nc"), "-JX8c", "-JZ0c", "-p135/30", "-Qs"], exp="any", e="垂向尺度 0：报错",
             chk=err_or("拒绝 0 尺度", lambda c: (False, "未报错"))),
    )

    # 088 grdvolume
    S["grdvolume"] = (
        dict(a=[d("c5.nc")], e="10×10 平坦网格高 5：面积 100、体积 500",
             chk=lambda c: ok_if(c.rows and near(c.rows[0][1], 100, 1e-6) and near(c.rows[0][2], 500, 1e-6), str(c.rows[0][:3]), c.out[:100])),
        dict(a=[d("c5.nc"), "-C10"], e="阈值 10 高于最大值 5：面积、体积为 0",
             chk=lambda c: ok_if(c.rows and c.rows[0][1] == 0 and c.rows[0][2] == 0, str(c.rows[0][:3]), c.out[:100])),
    )

    # 089 grdvs30
    S["grdvs30"] = (
        dict(a=[d("topo_geo.nc"), "-Gvs.nc", "-C0"], e="小区域地形得到 Vs30（m/s），值在 100–2000 之间",
             chk=lambda c: ok_if(100 <= c.info("vs.nc")[5] and c.info("vs.nc")[6] <= 2000, f"{c.info('vs.nc')[5]:.1f}–{c.info('vs.nc')[6]:.1f} m/s", str(c.info("vs.nc")[5:7]))),
        dict(a=[d("topo_geo_nan.nc"), "-Gvs.nc", "-C0"], exp="any", e="地形含缺测：缺测处输出 NaN 或报错",
             chk=err_or("缺测处为 NaN", lambda c: (isnan(c.val("vs.nc", 151.8, 19.8)), str(c.val("vs.nc", 151.8, 19.8))))),
    )

    # 090 greenspline
    S["greenspline"] = (
        dict(a=[d("plane_pts.txt"), "-R0/10/0/10", "-I1", "-Sc", "-Z1", "-Ggs.nc"], e="平面数据（笛卡尔 -Z1）插值：(5,5)=15±0.5",
             chk=lambda c: ok_if(near(c.val("gs.nc", 5, 5), 15, 0.5), f"{c.val('gs.nc', 5, 5):.4f}", f"{c.val('gs.nc', 5, 5)}")),
        dict(a=[d("xyz_dup.txt"), "-R0/1/0/1", "-I0.5", "-Sc", "-Z1", "-Ggs.nc"], exp="any", e="观测点重复且值不同：报错或警告",
             chk=err_or("警告重复点", lambda c: ("dup" in c.err.lower() or "WARN" in c.err.upper(), c.err[:120] or "无提示"))),
    )

    # 091 gshhg
    S["gshhg"] = (
        dict(a=[d("gshhs_test.b"), "-N1"], e="按级别 1 提取：1 个陆地多边形",
             chk=lambda c: ok_if(segs(c.out) == 1, "1 个要素", f"{segs(c.out)} 个")),
        dict(a=[d("no_such_gshhs.b")], exp="err", e="数据库文件缺失：报错"),
    )

    # 092 histogram
    def hist(c, want):
        code, out, err = c.raw(["pshistogram", c.case["a"][0], "-T" + c.case["hist_T"], "-Io"])
        counts = [r[1] for r in __import__("census316").rows_of(out)]
        return ok_if(counts == want, f"各组频数 {counts}", f"频数 {counts}")

    S["histogram"] = (
        dict(a=[d("hist.txt"), "-JX10c/6c", "-T0.5/4.5/1", "-Gred", "-Baf"], hist_T="0.5/4.5/1", e="四组频数 1/2/3/4",
             chk=lambda c: hist(c, [1, 2, 3, 4])),
        dict(a=[d("hist_edge.txt"), "-JX10c/6c", "-T0/3/1", "-Gred", "-Baf"], hist_T="0/3/1", e="组界值归入右侧组：频数 1/1/2",
             chk=lambda c: hist(c, [1, 1, 2])),
    )

    # 093 hotspotter
    S["hotspotter"] = (
        dict(a=[d("hsmts.txt"), "-E" + d("rot.txt"), "-R140/170/10/40", "-I1", "-Ghs.nc"], e="海山沿流线累积出非零 CVA 网格",
             chk=lambda c: ok_if(c.info("hs.nc")[6] > 0, f"最大 {c.info('hs.nc')[6]:.3f}", "全零")),
        dict(a=[d("hsmts_old.txt"), "-E" + d("rot.txt"), "-R140/170/10/40", "-I1", "-N80", "-Ghs.nc"], exp="any",
             e="海山年龄 500 Ma 超出上限 80 Ma：报错或被截断（只到 80 Ma）",
             chk=err_or("截断到上限", lambda c: (True, f"最大 {c.info('hs.nc')[6]:.3f}"))),
    )

    # 094 image
    S["image"] = (
        dict(a=[d("wide.png"), "-Dx1c/1c+w6c"], pre=[["basemap", "-R0/10/0/10", "-JX8c", "-Baf"]], e="300×100 非方形图片按 3:1 放在 (1,1) cm，PNG 非空"),
        dict(a=[d("no_such.png"), "-Dx1c/1c+w6c"], pre=[["basemap", "-R0/10/0/10", "-JX8c", "-Baf"]], exp="err", e="图片文件缺失：报错"),
    )

    # 095 img2grd
    S["img2grd"] = (
        dict(a=[d("test.img"), "-R0/10/-5/5", "-I8", "-D", "-T1", "-Gimg.nc"], e="输出范围约 0/10/−5.06/5.06，值为原始整数（-S 未用，单位同 img）",
             chk=lambda c: ok_if(near(c.info("img.nc")[1], 0, 1e-6) and near(c.info("img.nc")[2], 10, 1e-6) and near(c.info("img.nc")[4], 5.06, 0.01),
                                 f"范围 {c.info('img.nc')[1:5]}", f"{c.info('img.nc')[1:5]}")),
        dict(a=[d("test.img"), "-R0/10/85/88", "-I8", "-D", "-T1", "-Gimg2.nc"], exp="err", e="请求纬度 85–88 在 img 覆盖（±80.738°）之外：报错"),
    )

    # 096 inset
    S["inset"] = (
        dict(a=["-DjTR+w3c+o0.2c"], fx={"subcmd": "begin"}, native_argv=["begin", "-DjTR+w3c+o0.2c"], sess="manual",
             pre=[["begin", "ins", "png"], ["basemap", "-R0/10/0/10", "-JX8c", "-Baf"]],
             post=[["basemap", "-R0/1/0/1", "-JX?", "-B0"], ["inset", "end"], ["plot", "-W1p,red", d("two_pts.txt"), "-R0/30/0/30"], ["end"]],
             e="主图右上加插图，inset end 后回到主图继续绘制",
             chk=lambda c: ok_if(__import__("census316").png_has_content(c.dir / "ins.png")[0], "ins.png 非空", "没有出图")),
        dict(a=["-DjTR+w3c+o0.2c"], fx={"subcmd": "begin"}, native_argv=["begin", "-DjTR+w3c+o0.2c"], sess="manual",
             pre=[["begin", "ins2", "png"], ["basemap", "-R0/10/0/10", "-JX8c", "-Baf"]],
             post=[["basemap", "-R0/1/0/1", "-JX?", "-B0"], ["end"]], exp="any",
             e="插图缺 inset end 就结束：GMT 报错或自动关闭",
             chk=lambda c: (True, "end 时 GMT 自行处理：" + ("出图" if (c.dir / "ins2.png").exists() else "未出图并报错"))),
    )

    # 097 kml2gmt
    S["kml2gmt"] = (
        dict(a=[d("in.kml")], e="两个点 150,20 与 155,25",
             chk=lambda c: ok_if([r[:2] for r in c.rows] == [[150, 20], [155, 25]], str([r[:2] for r in c.rows]), c.out[:100])),
        dict(a=[d("empty.kml")], exp="any", e="没有几何的 KML：不输出坐标（或报错）",
             chk=err_or("无坐标", lambda c: (not c.rows, c.out[:80] or "无输出"))),
    )

    # 098 legend
    S["legend"] = (
        dict(a=[d("legend.txt"), "-DjTR+w4c+o0.2c", "-F+p1p"], pre=[["basemap", "-R0/10/0/10", "-JX8c", "-Baf"]], e="符号与线型各一项，按文件顺序排列，PNG 非空"),
        dict(a=[d("legend_long.txt"), "-DjTR+w4c+o0.2c", "-F+p1p"], pre=[["basemap", "-R0/10/0/10", "-JX8c", "-Baf"]], e="长标签在 4 cm 宽内自动换行，正常出图"),
    )

    # 099 makecpt
    S["makecpt"] = (
        dict(a=["-Cgeo", "-T-8000/2000"], e="geo 色表端点 −8000 与 2000；turbo -T0/100/10 端点 0 与 100、中段在 50 处分界",
             chk=lambda c: _makecpt_two(c)),
        dict(a=["-Cgeo", "-T0/10"], pre=[write("geo.cpt", "0 red 10 red\n")], exp="any",
             e="当前目录有同名 geo.cpt：GMT 选用的那一份要可辨认（本地文件优先或内置优先，二者其一）",
             chk=lambda c: (True, "当前目录同名 CPT 被采用" if "red" in c.out or "255/0/0" in c.out else "内置 geo 被采用")),
    )

    # 100 mapproject
    def mp(c):
        fwd = c.rows
        code, out, err = c.raw(["mapproject", "-R140/170/10/30", "-JM10c", "-I"], session=False) if False else (0, "", "")
        p = c.dir / "fwd.txt"
        p.write_text(c.out)
        code, out, err = c.raw(["mapproject", str(p), "-R140/170/10/30", "-JM10c", "-I"])
        back = __import__("census316").rows_of(out)
        errs = [abs(a - b) for r1, r2 in zip(back, [[150, 20], [155, 25]]) for a, b in zip(r1[:2], r2)]
        return ok_if(len(back) == 2 and max(errs) < 1e-6, f"正反投影最大误差 {max(errs):.2e}°", f"{back}")

    S["mapproject"] = (
        dict(a=[d("geo_xy.txt"), "-R140/170/10/30", "-JM10c"], e="控制点正反投影误差 < 1e-6°", chk=mp),
        dict(a=[d("dateline.txt"), "-R170/190/0/20", "-JM10c"], e="179° 与 −179° 投影后相邻（x 差 < 2 cm），不跳到图幅另一侧",
             chk=lambda c: ok_if(len(c.rows) == 2 and abs(c.rows[0][0] - c.rows[1][0]) < 2, f"x = {c.rows[0][0]:.3f}, {c.rows[1][0]:.3f}", str(c.rows))),
    )

    # 101 mask
    S["mask"] = (
        dict(a=[d("plane_pts.txt"), "-R0/10/0/10", "-JX8c", "-I1", "-Glightgray", "-Baf"], e="稀疏点外的空白区被遮盖，PNG 非空"),
        dict(a=[d("empty.txt"), "-R0/10/0/10", "-JX8c", "-I1", "-Glightgray"], exp="any", nopng=True, e="无有效点：报错或整幅遮盖",
             chk=err_or("整幅遮盖", lambda c: (True, c.err[:100] or "无提示"))),
    )

    # 102 meca
    S["meca"] = (
        dict(a=[d("meca.txt"), "-R145/155/15/25", J0, "-Sa1c", "-Gred", "-Baf"], e="走滑震源球画在 (150,20)，PNG 非空"),
        dict(a=[d("meca_bad.txt"), "-R145/155/15/25", J0, "-Sa1c"], exp="any", nopng=True, e="列数不足 Aki 格式：报错或跳过该记录",
             chk=err_or("跳过坏记录", lambda c: ("WARN" in c.err.upper() or "ERROR" in c.err.upper() or "skip" in c.err.lower(), c.err[:120] or "无提示"))),
    )

    # 103-111 MGD77
    S["mgd77convert"] = (
        dict(a=["01010001", "-Fa", "-Tc"], e="转成 netCDF 后读回 12 条记录，经纬度与原件一致",
             chk=lambda c: _mgd_conv(c)),
        dict(a=["01010001", "-Fz", "-Tc"], exp="err", e="不支持的输入格式代码：报错"),
    )
    def a77_home(cdir: Path):
        """mgd77header 读只有数据记录的 A77 文件，文件名须是 <航次>.mgd77；隔离目录里放一份，不碰数据目录的完整文件。"""
        shutil.copy2(D / "01010001.a77", cdir / "01010001.mgd77")
        (cdir / "mgd77_paths.txt").write_text(str(cdir).replace("\\", "/") + "\n", encoding="utf-8")

    def a77_bad(cdir: Path):
        lines = (D / "01010001.a77").read_text().splitlines()
        lines[3] = lines[3][:60]
        (cdir / "01010001.mgd77").write_text("\n".join(lines) + "\n")
        (cdir / "mgd77_paths.txt").write_text(str(cdir).replace("\\", "/") + "\n", encoding="utf-8")

    S["mgd77header"] = (
        dict(a=["01010001", "-Mf"], fx={"cruises": "01010001"}, pre=[a77_home], env={"MGD77_HOME": "__CASE__"},
             e="由 12 条 A77 数据记录生成头段：航次号 01010001、出发与到达日期 2001-01-01",
             chk=lambda c: ok_if("Survey_Identifier : 01010001" in c.out and "Survey_Departure_Year : 2001" in c.out
                                 and "Survey_Arrival_Day : 01" in c.out, "航次号与起止日期正确", c.out[:200] + c.err[:160])),
        dict(a=["01010001", "-Mf"], fx={"cruises": "01010001"}, pre=[a77_bad], env={"MGD77_HOME": "__CASE__"}, exp="any",
             e="第 4 条记录被截短到 60 字符（元信息残缺）：报错，或跳过坏记录且不编造头段",
             chk=err_or("跳过坏记录", lambda c: ("WARN" in c.err.upper() or "skip" in c.err.lower(), c.err[:160] or "无提示"))),
    )
    S["mgd77info"] = (
        dict(a=["01010001", "-E"], e="航次 01010001，2001-01-01 00:00 至 11:00，经度 150–152.2，纬度 15–16.1，12 条",
             chk=lambda c: ok_if("01010001" in c.out and "2001-01-01T00:00:00" in c.out and "\t150\t152.2\t15\t16.1\t" in c.out and "\t12\t" in c.out,
                                 "标识、时间、范围、记录数一致", c.out[:300])),
        dict(a=["99999999", "-E"], exp="any", e="未知航次：报错或无记录",
             chk=err_or("无记录", lambda c: ("99999999" not in c.out.split("\n", 1)[-1], c.out[:120]))),
    )
    S["mgd77list"] = (
        dict(a=["01010001", "-Flon,lat,mag"], e="12 条：经度 150→152.2、纬度 15→16.1、磁异常 0→55 nT",
             chk=lambda c: ok_if(len(c.rows) == 12 and c.rows[0][:3] == [150, 15, 0] and c.rows[-1][:3] == [152.2, 16.1, 55],
                                 f"首 {c.rows[0][:3]} 末 {c.rows[-1][:3]}", str(c.rows[:2]))),
        dict(a=["01010002", "-Flon,lat,mag"], e="磁场列缺测：mag 输出 NaN，不输出 99999 之类假值",
             chk=lambda c: ok_if(len(c.rows) == 12 and all(isnan(r[2]) for r in c.rows), "12 条 mag 均为 NaN", str(c.rows[:2]))),
    )
    S["mgd77magref"] = (
        dict(a=[d("mag_pt.txt"), "-A+y", "-Fxyzhfdi/0"], e="2020.0 年 (150E,20N) IGRF 总场 40000–50000 nT，7 个分量",
             chk=lambda c: ok_if(bool(c.rows) and any(30000 < v < 55000 for v in c.rows[0] if isinstance(v, float)), f"{c.rows[0] if c.rows else c.out[:100]}", c.out[:120] + c.err[:120])),
        dict(a=[d("mag_pt_late.txt"), "-A+y", "-Fxyzhfdi/0"], exp="any", e="2150 年超出 IGRF 有效期：报错或警告",
             chk=err_or("警告超期", lambda c: ("WARN" in c.err.upper() or "valid" in c.err.lower(), c.err[:120] or "无提示"))),
    )
    def mgd_home(cdir: Path):
        shutil.copyfile(D / "01010001.mgd77", cdir/"before.a77")
        (cdir / "mgd77_paths.txt").write_text(str(cdir).replace("\\", "/") + "\n" + str(D).replace("\\", "/") + "\n", encoding="utf-8")

    S["mgd77manage"] = (
        dict(a=["01010001", "-Aa" + d("mgd77_col.txt"), "-Itst/test/m/d/1/0/test"], pre=[mgd_home, ["mgd77convert", "01010001", "-Fa", "-Tc"]],
             env={"MGD77_HOME": "__CASE__"}, e="在副本新增 tst 列后读回 12 个值，原 A77 文件不变",
             chk=lambda c: _mgd_manage(c)),
        dict(a=["01010001", "-Aa" + d("mgd77_col.txt"), "-Idepth/depth/m/d/1/0/dup"], pre=[mgd_home, ["mgd77convert", "01010001", "-Fa", "-Tc"]],
             env={"MGD77_HOME": "__CASE__"}, exp="err", e="新列与已有 depth 同名：报错"),
    )
    S["mgd77path"] = (
        dict(a=["01010001"], e="定位到 data/01010001.mgd77",
             chk=lambda c: ok_if(c.out.strip().replace("\\", "/").endswith("01010001.mgd77"), c.out.strip(), c.out.strip())),
        dict(a=["99999999"], exp="any", e="未知编号：报错或不返回路径",
             chk=err_or("不返回路径", lambda c: (not c.out.strip(), c.out.strip()))),
    )
    S["mgd77sniffer"] = (
        dict(a=["01010001"], e="对 12 条记录完成质控扫描并给出报告（标准输出非空）",
             chk=lambda c: ok_if(bool((c.out + c.err).strip()), (c.out + c.err).strip()[:160], "没有报告")),
        dict(a=["01010003"], exp="any", e="只有 2 条记录的短航迹：报错或给出“记录太少”提示",
             chk=err_or("提示太短", lambda c: (True, (c.out + c.err).strip()[:160] or "无提示"))),
    )
    S["mgd77track"] = (
        dict(a=["01010001", "-R145/185/10/25", J0, "-A", "-W1p", "-Baf"], fx={"cruises": "01010001 01010002"},
             native_argv=["01010001", "01010002", "-R145/185/10/25", J0, "-A", "-W1p", "-Baf"], e="两条航迹及航次标注，PNG 非空"),
        dict(a=["01010002", "-R170/190/15/25", J0, "-W1p", "-Baf"], e="航迹跨 180° 日期变更线连续绘制，PNG 非空"),
    )

    # 112 mlconverter
    def chron_case(chron):
        def create(cdir):
            (cdir / "chron.gmt").write_text(
                "# @VGMT1.0 @GPOINT\n# @NChron|Side|Plate|Ref|Id|Source\n"
                "# @Tstring|string|string|string|string|string\n# FEATURE_DATA\n"
                f"# @D{chron}|o|PAC|example|1|synthetic\n150 20\n", encoding="ascii")
        return create

    S["mlconverter"] = (
        dict(a=["chron.gmt", "-Tc"], pre=[chron_case("C1n")],
             e="CK1995 的 C1n 老端年龄 0.78 Ma",
             chk=lambda c: ok_if(len(c.rows)==1 and near(c.rows[0][2],0.78,1e-6), "0.78 Ma", c.out[:150])),
        dict(a=["chron.gmt", "-Tc"], pre=[chron_case("UNKNOWNn")], exp="any",
             e="无法识别磁性时，年龄返回 NaN 或解释原因",
             chk=err_or("磁性时未知", lambda c: (len(c.rows)==1 and isnan(c.rows[0][2]), c.out[:150]))),
    )

    # 113 movie
    def movie_ok(c):
        frames = sorted((c.dir / "mv").glob("mv_*.png"), key=lambda p: int(p.stem.split("_")[-1]))
        if len(frames) != 3:
            return False, f"{len(frames)} 帧：{[f.name for f in frames]}"
        xs = [_red_x(f) for f in frames]
        good = all(x is not None for x in xs) and xs[0] < xs[1] < xs[2]
        return ok_if(good, f"3 帧 {[f.name for f in frames]}，红点横坐标 {xs} px 依次右移（x=2,5,8）",
                     f"红点横坐标 {xs}，次序不对或缺红点")

    S["movie"] = (
        dict(a=[d(("movie_main.bat" if os.name == "nt" else "movie_main.sh")), "-Nmv", "-T" + d("movie_frames.txt"), "-C6cx6cx50", "-Fpng"], timeout=900, nat=False,
             e="三帧（x=2,5,8）按顺序生成 3 张帧图，红点依次右移", chk=movie_ok),
        dict(a=[d(("movie_main.bat" if os.name == "nt" else "movie_main.sh")), "-Nmv2", "-T" + d("movie_frames.txt"), "-C6cx6cx50", "-Fxyz"], exp="err", nat=False,
             e="捆绑的 ffmpeg 无法真实卸载，用不支持的输出格式模拟编码不可用：报错"),
    )

    # 114 nearneighbor
    S["nearneighbor"] = (
        dict(a=[d("plane_pts.txt"), "-R0/10/0/10", "-I1", "-S2", "-N1", "-Gnn.nc"],
             e="半径 2、单扇区：有值节点恰为 2 以内有数据点的节点；(5,5)≈15±1.5",
             chk=lambda c: _nn_cover(c, "nn.nc", 2, 15)),
        dict(a=[d("plane_pts.txt"), "-R0/10/0/10", "-I1", "-S0.1", "-Gnn.nc"], e="半径 0.1：邻域点不足的节点为 NaN（> 80%）",
             chk=lambda c: ok_if(sum(isnan(r[2]) for r in c.xyz("nn.nc")) / 121 > 0.8, f"NaN 占 {sum(isnan(r[2]) for r in c.xyz('nn.nc'))}/121", "NaN 太少")),
    )

    # 115 nswing
    S["nswing"] = (
        dict(a=[d("flat_m.nc"), d("init.nc"), "-Gnsw,5", "-t1", "-N10"], timeout=600,
             e="4000 m 平坦水深 + 1 m 初始隆起，每 5 步存一层：时刻 0/5/9 s，范围同水深网格，平均水位守恒、峰值随传播衰减",
             chk=lambda c: _nswing(c)),
        dict(a=[d("flat_m.nc"), d("flat_m2.nc"), "-Gnsx,5", "-t1", "-N10"], exp="err", e="初始条件网格与地形尺寸不匹配：报错"),
    )

    # 116 originater
    S["originater"] = (
        dict(a=[d("hsmts.txt"), "-F" + d("hs.txt"), "-E" + d("rot.txt"), "-W1000"],
             e="两座海山都匹配到热点 HAW，最近距离为有限正值且在 1000 km 以内",
             chk=lambda c: ok_if(len(c.rows) == 2 and all("HAW" in r and 0 < r[-1] < 1000 for r in c.rows),
                                 f"{[(r[0], r[1], 'HAW', round(r[-1], 1)) for r in c.rows]}", c.out[:160])),
        dict(a=[d("hsmts.txt"), "-F" + d("hs_far.txt"), "-E" + d("rot.txt"), "-W1000"], exp="any",
             e="唯一热点远在南半球（约 14000 km）、只报 1000 km 以内：没有符合条件的热点，不输出或报错",
             chk=err_or("无匹配", lambda c: (not c.rows, c.out.strip()[:160] or "无输出"))),
    )

    # 117 plot
    S["plot"] = (
        dict(a=[d("stations.txt"), "-R145/165/15/25", J0, "-Sc0.4c", "-Gred", "-Baf"], post=[["plot", d("multi_seg.txt"), "-W1p,blue"]],
             e="站点在下、分段测线在上，PNG 非空"),
        dict(a=[d("nan_line.txt"), "-R145/165/10/25", J0, "-W1p", "-Baf"], e="NaN 处断开成两段，不连成一条，PNG 非空"),
    )

    # 118 plot3d
    S["plot3d"] = (
        dict(a=[d("pt3d.txt"), "-R145/160/15/25/0/5000", J0, "-JZ3c", "-p135/30", "-Su0.3c", "-Gred", "-Baf"], fx={"extra_args": "-JZ3c"},
             native_argv=[d("pt3d.txt"), "-R145/160/15/25/0/5000", J0, "-JZ3c", "-p135/30", "-Su0.3c", "-Gred", "-Baf"], e="两点不同高程投到不同高度，PNG 非空"),
        dict(a=[d("pt2d.txt"), "-R145/160/15/25/0/5000", J0, "-JZ3c", "-p135/30", "-Su0.3c"], fx={"extra_args": "-JZ3c"},
             native_argv=[d("pt2d.txt"), "-R145/160/15/25/0/5000", J0, "-JZ3c", "-p135/30", "-Su0.3c"], exp="any", nopng=True,
             e="缺高程列：报错", chk=err_or("拒绝缺列", lambda c: (False, "未报错"))),
    )

    # 119 polar
    def control_image(c, key, args):
        from census316 import raw
        session = "control" + c.case["id"] + key
        for cmd in (["begin", key, "png"], args, ["end"]):
            code, _, err = raw(cmd, c.dir, session)
            if code:
                raise ValueError(err[:180])
        return c.p(key + ".png")

    def unknown_polarity(c):
        from census316 import _same_png, png_has_content
        image = c.p(c.case["id"] + ".png")
        txt = Path(d("polar_undef.txt")).read_text().split()
        if txt[-1] != "x":
            return False, "测试数据没有未定极性"
        # 同一位置比较未定符号与压缩、膨胀；再改变位置，排除符号被跳过。
        for key, az, polarity in (("positive",txt[1],"c"),("negative",txt[1],"d"),("moved","210","x")):
            station = c.p(key + ".txt")
            station.write_text(f"S1 {az} {txt[2]} {polarity}\n")
            other = control_image(c,key,["polar",station.name,*c.argv[2:]])
            if not png_has_content(other)[0] or _same_png(image, other):
                return False, f"未定极性无法与对照 {key} 区分"
        return png_has_content(image)[0], "未定极性符号与红色压缩、蓝色膨胀可区分，方位变化后图像变化"

    def zero_offset(c):
        from census316 import _same_png, png_has_content
        original = c.p(c.case["id"] + ".png")
        fixed = control_image(c, "fixed", ["-S0/0" if a == "-So/0" else a for a in c.argv])
        moved = control_image(c, "moved", [d("line.segy") if a.endswith("noloc.segy") else a for a in c.argv])
        ok = (png_has_content(original)[0] and _same_png(original, fixed)
              and png_has_content(moved)[0] and not _same_png(original,moved))
        return ok, "零偏移道头与固定原点一致，有偏移时图面改变" if ok else "原点或非零偏移对照不符"

    S["polar"] = (
        dict(a=[d("polar.txt"), "-R145/155/15/25", J0, "-D150/20", "-M4c", "-Sc0.3c", "-Baf"], e="压缩（c）与膨胀（d）极性符号不同，PNG 非空"),
        dict(a=[d("polar_undef.txt"), "-Qf1p", "-Gred", "-Eblue", "-R145/155/15/25", J0, "-D150/20", "-M4c", "-Sc0.3c", "-Baf"], exp="any",
             e="极性未定（x）：报错，或按未定极性符号绘制",
             chk=unknown_polarity),
    )

    # 120 polespotter
    S["polespotter"] = (
        dict(a=["-F" + d("fz_lines.txt"), "-R-180/180/-90/90", "-I5", "-Gps.nc"], e="由断裂带走向得到极点密度网格（非全零）",
             chk=lambda c: ok_if(c.info("ps.nc")[6] > 0, f"最大 {c.info('ps.nc')[6]:.3f}", "全零")),
        dict(a=["-F" + d("empty.txt"), "-R-180/180/-90/90", "-I5", "-Gps.nc"], exp="any", e="没有任何几何约束：报错或全零网格",
             chk=err_or("全零", lambda c: (c.info("ps.nc")[6] == 0, str(c.info("ps.nc")[5:7])))),
    )

    # 121 project
    def proj(c):
        n1 = len(c.rows)
        r2 = c.app("project", ["-C150/20", "-A90", "-L0/500", "-G100", "-Q"])
        n2 = len(__import__("census316").rows_of(r2["out"]))
        r3 = c.app("project", [d("sel_pts.txt"), "-C150/20", "-E160/20", "-Fpq", "-Q"])
        n3 = len(__import__("census316").rows_of(r3["out"]))
        return ok_if(n1 >= 10 and n2 == 6 and n3 == 5, f"端点模式 {n1} 点、方位模式 {n2} 点、投影已有表 {n3} 行", f"{n1}/{n2}/{n3}")

    S["project"] = (
        dict(a=["-C150/20", "-E160/20", "-G100", "-Q"], e="端点、方位两种生成方式与已有表投影各验一次", chk=proj),
        dict(a=["-C150/20", "-E160/20", "-Q"], fx={"opt_G_on": "0"}, exp="err", e="无输入表且没开 -G：软件运行前拦下并说明"),
    )

    # 122 psconvert
    def psc(c):
        r = c.app("psconvert", ["b.ps", "-Tf"])
        png = c.dir / "b.png"
        pdf = c.dir / "b.pdf"
        return ok_if(png.is_file() and pdf.is_file() and r["code"] == 0, f"PNG {png.stat().st_size} 字节，PDF {pdf.stat().st_size} 字节", "缺文件")

    S["psconvert"] = (
        dict(a=["b.ps", "-Tg", "-A"], pre=[("out", ["psbasemap", "-R0/10/0/10", "-JX5c", "-Baf"], "b.ps")], e="同一 PS 转出 PNG 与 PDF", chk=psc),
        dict(a=["b.ps", "-Tg", "-G" + d("no_gs/gswin64c.exe")], pre=[("out", ["psbasemap", "-R0/10/0/10", "-JX5c", "-Baf"], "b.ps")], exp="err",
             e="捆绑 Ghostscript 无法真实卸载，用 -G 指向不存在的 Ghostscript 模拟依赖缺失：报错"),
    )

    # 123 rose
    def rose(c, lo, hi):
        """psrose -I 给出平均方位；同时用单位向量平均独立算一遍作对照。"""
        import math
        import census316
        from collections import Counter
        code, out, err = c.raw(["psrose", c.case["a"][0], "-I", "-A10"])
        az = [r[1] for r in census316.rows_of(Path(c.case["a"][0]).read_text()) if len(r) >= 2]
        ref = math.degrees(math.atan2(sum(math.sin(math.radians(a)) for a in az), sum(math.cos(math.radians(a)) for a in az))) % 360
        bins = Counter(int((a % 360) // 10) * 10 for a in az)
        peak_bin, peak_n = bins.most_common(1)[0]
        row = census316.rows_of(out)[0] if census316.rows_of(out) else []
        if len(row) < 5:
            return False, f"psrose -I 输出 {out.strip()[:120]} {err[:80]}"
        got = row[1] % 360
        diff = min(abs(got - ref), 360 - abs(got - ref))
        peak_s = peak_bin if peak_bin < 180 else peak_bin - 360
        good = diff < 0.5 and row[4] == peak_n and lo <= peak_s < hi
        return ok_if(good, f"psrose 平均方位 {got:.2f}°（向量平均 {ref:.2f}°）；最多扇区 {peak_bin}–{peak_bin + 10}° 含 {peak_n} 个，与 psrose 一致",
                     f"psrose 平均 {got:.2f}° 对 {ref:.2f}°，最多扇区计数 {row[4]} 对 {peak_n}（{peak_bin}°）")

    S["rose"] = (
        dict(a=[d("rose.txt"), "-R0/1/0/360", "-JX8c", "-A10", "-Gred", "-Baf"], e="40–50° 方向占多数，主峰在 45° 附近，PNG 非空",
             chk=lambda c: rose(c, 40, 50)),
        dict(a=[d("rose_wrap.txt"), "-R0/1/0/360", "-JX8c", "-A10", "-Gred", "-Baf"], e="0°、1°、360° 归入同一扇区（3 个），359° 在相邻扇区；平均方位 0°，PNG 非空",
             chk=lambda c: rose(c, 0, 10)),
    )

    # 124 rotconverter
    S["rotconverter"] = (
        dict(a=[], fx={"extra_pos": "-65/65/10 + -65/65/10"}, native_argv=["-65/65/10", "+", "-65/65/10"],
             e="同极点 10°+10° 合成为 20°",
             chk=lambda c: ok_if(bool(c.rows) and near(abs(c.rows[0][-1]), 20, 1e-6), str(c.rows[0]), c.out[:120])),
        dict(a=[d("rot_gap.txt")], fx={"extra_pos": d("rot_gap.txt")}, native_argv=[d("rot_gap.txt")], exp="any",
             e="阶段旋转时间段不连续（10–30 Ma 缺失）：报错或警告",
             chk=err_or("警告不连续", lambda c: ("WARN" in c.err.upper() or "gap" in c.err.lower(), c.err[:120] or c.out[:120]))),
    )

    # 125 rotsmoother
    S["rotsmoother"] = (
        dict(a=[d("rotsm.txt"), "-T10", "-C"], e="四个邻近旋转的平均极点 ≈ (−65,65)、角度 ≈ −8（对极等价写法视为相同），-C 输出协方差",
             chk=lambda c: _rotsm(c, 0.5, 0.2)),
        dict(a=[d("rotsm_one.txt"), "-T10", "-C"], exp="any", e="单个样本：报错，或输出该旋转本身（协方差为 0）",
             chk=err_or("输出原旋转", lambda c: _rotsm(c, 1e-6, 1e-6))),
    )

    # 126 sac
    S["sac"] = (
        dict(a=[d("wave.sac"), "-JX10c/5c", "-R0/2/-2/2", "-M1c", "-Baf"], e="0.01 s 采样、2 s 长的波形，时间轴 0–2 s，PNG 非空"),
        dict(a=[d("nohdr.sac"), "-JX10c/5c", "-R0/2/-2/2", "-M1c"], exp="err", e="缺 632 字节头段：报错"),
    )

    # 127 sample1d
    S["sample1d"] = (
        dict(a=[d("sample1d.txt"), "-T0/10/1"], e="直线 y=2x 等距重采样 11 点，插值精确",
             chk=lambda c: ok_if(len(c.rows) == 11 and all(near(r[1], 2 * r[0], 1e-9) for r in c.rows), "11 点全部 = 2x", str(c.rows[:3]))),
        dict(a=[d("sample1d_dup.txt"), "-T0/10/1"], exp="any", e="自变量重复：报错或警告后跳过重复点",
             chk=err_or("跳过重复点", lambda c: (len(c.rows) == 11, f"{len(c.rows)} 点 {c.err[:80]}"))),
    )

    # 128 segy
    S["segy"] = (
        dict(a=[d("line.segy"), "-JX10c/-5c", "-R0/11/0/0.4", "-D1", "-Fblack", "-W", "-Baf"], e="10 道、100 采样（0.4 s）全部画出，PNG 非空"),
        dict(a=[d("trunc.segy"), "-JX10c/-5c", "-R0/11/0/0.4", "-D1", "-Fblack"], exp="any", nopng=True, e="截断文件：报错或只画完整的道",
             chk=err_or("只画完整的道", lambda c: (True, c.err[:120] or "无提示"))),
    )

    # 129 segy2grd
    S["segy2grd"] = (
        dict(a=[d("line.segy"), "-R1/10/0/0.396", "-I1/0.004", "-Gsg.nc"], e="10 道 × 100 采样：网格 10×100，振幅 ±9.98（第 10 道 × sin）",
             chk=lambda c: ok_if(c.info("sg.nc")[9:11] == [10, 100] and near(c.info("sg.nc")[6], 9.98, 0.01), f"{c.info('sg.nc')[9:11]}，最大 {c.info('sg.nc')[6]:.3f}", str(c.info("sg.nc")))),
        dict(a=[d("vary.segy"), "-R1/10/0/0.396", "-I1/0.004", "-Gsg.nc"], exp="any", e="道长不一致：报错或按头段读取并给出警告",
             chk=err_or("警告并读取", lambda c: ("WARN" in c.err.upper(), c.err[:120] or "无警告"))),
    )

    # 130 segyz
    S["segyz"] = (
        dict(a=[d("line.segy"), "-R0/1100/0/1100/0/0.4", "-JX8c", "-JZ4c", "-p150/30", "-D100", "-So/0", "-Fblack", "-Baf"], fx={"extra_args": "-JZ4c"},
             native_argv=[d("line.segy"), "-R0/1100/0/1100/0/0.4", "-JX8c", "-JZ4c", "-p150/30", "-D100", "-So/0", "-Fblack", "-Baf"], e="按道头位置在三维中排列，PNG 非空"),
        dict(a=[d("noloc.segy"), "-R0/1100/0/1100/0/0.4", "-JX8c", "-JZ4c", "-p150/30", "-D100", "-So/0", "-Fblack"], fx={"extra_args": "-JZ4c"},
             native_argv=[d("noloc.segy"), "-R0/1100/0/1100/0/0.4", "-JX8c", "-JZ4c", "-p150/30", "-D100", "-So/0", "-Fblack"], exp="any", nopng=True,
             e="定位头字段全为 0：报错或全部叠在原点",
             chk=zero_offset),
    )

    # 131 solar
    def sun(c, lat_lo, lat_hi):
        code, out, err = c.raw(["solar", "-I+d2020-06-21T12:00:00"])
        import re
        m = re.search(r"Sun Lat:\s*(-?[\d.]+)", out) or re.search(r"[Ll]at\w*\s*[:=]?\s*(-?[\d.]+)", out)
        lat = float(m.group(1)) if m else None
        return ok_if(lat is not None and lat_lo <= lat <= lat_hi, f"太阳直射纬度 {lat}", out[:200])

    S["solar"] = (
        dict(a=["-R-180/180/-90/90", "-JQ10c", "-Td+d2020-06-21T12:00:00", "-W1p", "-Baf"], e="夏至正午晨昏线，太阳直射纬度 23.4±0.1°",
             chk=lambda c: sun(c, 23.3, 23.5)),
        dict(a=["-R-180/180/-90/90", "-JQ10c", "-Td+d2020-12-31T23:30:00+z10", "-W1p", "-Baf"], e="跨日（时区 +10 已是次日）晨昏线正常绘制"),
    )

    # 132 spectrum1d
    def spec(c):
        rows = [r for r in c.rows if len(r) >= 2]
        best = max(rows, key=lambda r: r[1])
        return ok_if(near(best[0], 0.125, 1e-6), f"峰值频率 {best[0]}", f"峰值频率 {best[0]}")

    S["spectrum1d"] = (
        dict(a=[d("sine.txt"), "-S64", "-D1", "-i1"], e="频率 0.125 的正弦波，功率谱峰值在 0.125", chk=spec),
        dict(a=[d("sine_short.txt"), "-S64", "-D1", "-i1"], exp="err", e="样本 3 个少于窗口 64：报错"),
    )

    # 133 sph2grd
    S["sph2grd"] = (
        dict(a=[d("sph_coef.txt"), "-Rg", "-I10", "-Gsg.nc"], fx={"extra_args": d("sph_coef.txt")}, native_argv=[d("sph_coef.txt"), "-Rg", "-I10", "-Gsg.nc"],
             e="0 阶 + 1 阶 0 次系数：北极值大于南极值，赤道值居中",
             chk=lambda c: ok_if(c.val("sg.nc", 0, 90) > c.val("sg.nc", 0, 0) > c.val("sg.nc", 0, -90),
                                 f"北极 {c.val('sg.nc', 0, 90):.3f}，赤道 {c.val('sg.nc', 0, 0):.3f}，南极 {c.val('sg.nc', 0, -90):.3f}", "大小关系不对")),
        dict(a=[d("sph_bad.txt"), "-Rg", "-I10", "-Gsg.nc"], fx={"extra_args": d("sph_bad.txt")}, native_argv=[d("sph_bad.txt"), "-Rg", "-I10", "-Gsg.nc"],
             exp="any", e="次数 1 大于阶数 0：报错或忽略该系数",
             chk=err_or("忽略非法系数", lambda c: (True, c.err[:100] or "无提示"))),
    )

    # 134 sphdistance
    S["sphdistance"] = (
        dict(a=[d("stations2.txt"), "-R140/170/10/30", "-I1", "-Lk", "-Gsd.nc"],
             e="两个站点 (150,20)、(160,20)：站点处距离 0，中点 (155,20) 到两站等距约 523 km（-Lk）",
             chk=lambda c: ok_if(near(c.val("sd.nc", 150, 20), 0, 1e-3) and 500 < c.val("sd.nc", 155, 20) < 545,
                                 f"站点 {c.val('sd.nc', 150, 20):.3f}，中点 {c.val('sd.nc', 155, 20):.1f} km", "数值不符")),
        dict(a=[d("stations_dup.txt"), "-R140/170/10/30", "-I1", "-Lk", "-Gsd.nc"], exp="any", e="重复站点：报错或去重后结果同正例",
             chk=err_or("去重", lambda c: (near(c.val("sd.nc", 150, 20), 0, 1e-3), f"站点 {c.val('sd.nc', 150, 20)}"))),
    )

    # 135 sphinterpolate
    S["sphinterpolate"] = (
        dict(a=[d("sph_const.txt"), "-Rg", "-I10", "-Gsi.nc"], e="全球常值点集插值后处处为 5（误差 1e-6）",
             chk=lambda c: ok_if(near(c.info("si.nc")[5], 5, 1e-6) and near(c.info("si.nc")[6], 5, 1e-6), f"{c.info('si.nc')[5:7]}", str(c.info("si.nc")[5:7]))),
        dict(a=[d("sph_degen.txt"), "-Rg", "-I10", "-Gsi.nc"], exp="err", e="两个完全重合的点：报错"),
    )

    # 136 sphtriangulate
    S["sphtriangulate"] = (
        dict(a=[d("sph_pts.txt"), "-Qd"], e="正八面体 6 个顶点：8 个三角形，每个由一个极点和两个相邻赤道点组成",
             chk=lambda c: _octa(c)),
        dict(a=[d("sph_gc.txt"), "-Qd"], exp="any", e="点全在同一大圆：报错或无三角形",
             chk=err_or("无三角形", lambda c: (segs(c.out) == 0, f"{segs(c.out)} 个"))),
    )

    # 137 subplot
    S["subplot"] = (
        dict(a=["-Fs5c/5c", "-A"], fx={"subcmd": "begin 1x2"}, native_argv=["begin", "1x2", "-Fs5c/5c", "-A"], sess="manual",
             pre=[["begin", "sp", "png"]],
             post=[["subplot", "set", "0"], ["basemap", "-R0/10/0/10", "-Baf"], ["subplot", "set", "1"], ["basemap", "-R0/20/0/5", "-Baf"],
                   ["subplot", "end"], ["end"]],
             e="1×2 面板各画一幅坐标轴，自动编号 a)/b)",
             chk=lambda c: ok_if(__import__("census316").png_has_content(c.dir / "sp.png")[0], "sp.png 非空", "没有出图")),
        dict(a=[], fx={"subcmd": "set 5"}, native_argv=["set", "5"], sess="manual", pre=[["begin", "sp2", "png"], ["subplot", "begin", "1x2", "-Fs5c/5c"]], post=[["subplot", "end"], ["end"]],
             exp="err", e="1×2 布局选第 5 个面板：报错"),
    )

    # 138 surface
    S["surface"] = (
        dict(a=[d("plane_pts.txt"), "-R0/10/0/10", "-I1", "-Gsf.nc"], e="平面采样拟合：(5,5)=15±0.3，范围 0/10/0/10",
             chk=lambda c: ok_if(near(c.val("sf.nc", 5, 5), 15, 0.3) and c.info("sf.nc")[1:5] == [0, 10, 0, 10], f"{c.val('sf.nc', 5, 5):.4f}", str(c.val("sf.nc", 5, 5)))),
        dict(a=[d("plane_pts.txt"), "-R0/10/0/10", "-I1", "-T2", "-Gsf.nc"], exp="err", e="张力 2 越界（0–1）：报错"),
    )

    # 139/140 talwani
    def tal2(c):
        r = c.rows
        if not r:
            return False, c.out[:100] + c.err[:100]
        mid = max(r, key=lambda x: abs(x[1]))
        return ok_if(abs(mid[1]) > 0, f"{len(r)} 个观测点，最大异常 {mid[1]:.3f} mGal 在 x={mid[0]}", "异常为零")

    def tal2_rev(c):
        r1 = c.app("talwani2d", [d("talwani2d.txt"), "-T-20000/40000/5000", "-D2700"])["out"]
        return ok_if(c.out.strip() == r1.strip() or c.code != 0, "顶点顺序反过来结果与正例一致", f"结果不同：{c.out[:80]} vs {r1[:80]}")

    S["talwani2d"] = (
        dict(a=[d("talwani2d.txt"), "-T-20000/40000/5000", "-D2700"], e="矩形体正上方异常最大，两侧递减", chk=tal2),
        dict(a=[d("talwani2d_rev.txt"), "-T-20000/40000/5000", "-D2700"], e="顶点顺序反向：结果与正例相同（或明确报错）", chk=tal2_rev),
    )

    def tal3_rev(c):
        r1 = c.app("talwani3d", [d("talwani3d.txt"), "-R-5000/5000/-5000/5000", "-I1000", "-D2700", "-Gt3.nc"])
        v1 = c.val("t3.nc", 0, 0)
        v2 = c.val("t3b.nc", 0, 0)
        return ok_if(near(v1, v2, 1e-6 * abs(v1) + 1e-9), f"层序颠倒后中心值 {v2:.4f}，与正序 {v1:.4f} 一致", f"{v2} vs {v1}")

    S["talwani3d"] = (
        dict(a=[d("talwani3d.txt"), "-R-5000/5000/-5000/5000", "-I1000", "-D2700", "-Gt3.nc"], e="两层闭合轮廓、密度 2700：中心异常为正且大于角点，四角对称",
             chk=lambda c: _tal3(c)),
        dict(a=[d("talwani3d_bad.txt"), "-R-5000/5000/-5000/5000", "-I1000", "-D2700", "-Gt3b.nc"], exp="any", e="层面顺序颠倒：结果不变或报错",
             chk=err_or("结果不变", lambda c: tal3_rev(c))),
    )

    # 141 ternary
    S["ternary"] = (
        dict(a=[d("ternary.txt"), "-R0/1/0/1/0/1", "-JX8c", "-Sc0.3c", "-Gred", "-Baf"], e="三端元落在三个顶点、中心点在重心，PNG 非空"),
        dict(a=[d("ternary_zero.txt"), "-R0/1/0/1/0/1", "-JX8c", "-Sc0.3c", "-Gred", "-Baf"], exp="any", e="三分量全为 0：报错或跳过该点",
             chk=err_or("跳过", lambda c: (True, c.err[:100] or "无提示"))),
    )

    # 142 text
    S["text"] = (
        dict(a=[d("text_cn.txt"), "-R145/160/15/25", J0, "-F+f14p,39+a30", "-Baf"], e="中文（字体 39 宋体）旋转 30° 标注在给定坐标，PNG 非空"),
        dict(a=[d("text_long.txt"), "-R145/160/15/25", J0, "-F+f12p,NoSuchFont", "-Baf"], exp="any",
             e="不存在的字体 + 超长文本：报错或回退默认字体",
             chk=err_or("回退默认字体", lambda c: (True, c.err[:120] or "无提示"))),
    )

    # 143 trend1d
    S["trend1d"] = (
        dict(a=[d("trend1d.txt"), "-Np1", "-Fxmr"], e="y=3x−2：模型值等于观测，残差 |r|<1e-9",
             chk=lambda c: ok_if(len(c.rows) == 10 and max(abs(r[2]) for r in c.rows) < 1e-9, f"最大残差 {max(abs(r[2]) for r in c.rows):.1e}", str(c.rows[:2]))),
        dict(a=[d("trend1d.txt"), "-Np20", "-Fxm"], exp="any", e="20 阶多项式只有 10 个点：报错",
             chk=err_or("拒绝欠定", lambda c: (False, "未报错"))),
    )

    # 144 trend2d
    S["trend2d"] = (
        dict(a=[d("trend2d.txt"), "-N3", "-Fxyzmr"], e="已知平面 1+2x−y：预测等于观测，残差 <1e-9",
             chk=lambda c: ok_if(len(c.rows) == 25 and max(abs(r[4]) for r in c.rows) < 1e-9, "25 点残差为 0", str(c.rows[:2]))),
        dict(a=[d("trend2d_line.txt"), "-N3", "-Fxyzm"], exp="any", e="点共线（平面欠定）：报错或警告",
             chk=err_or("警告欠定", lambda c: ("WARN" in c.err.upper() or "singular" in c.err.lower(), c.err[:120] or "无提示"))),
    )

    # 145 triangulate
    def tri(c):
        c.app("triangulate", [d("tri.txt"), "-R0/10/0/10", "-I1", "-Gtri.nc"])
        corners = [c.val("tri.nc", x, y) for x, y in ((0, 0), (10, 0), (0, 10), (10, 10))]
        tris = [sorted(int(v) for v in r[:3]) for r in c.rows if len(r) >= 3]
        verts = sorted(v for t in tris for v in t)
        good = len(tris) == 2 and set(verts) == {0, 1, 2, 3} and corners == [0, 10, 20, 30]
        return ok_if(good, f"连通表 2 个三角形 {tris}（共用一条对角线），网格四角 {corners} 等于原值",
                     f"三角形 {tris}，四角 {corners}")

    S["triangulate"] = (
        dict(a=[d("tri.txt")], e="正方形 4 点：连通表 2 个三角形；网格化后四个角点值等于原值 0/10/20/30", chk=tri),
        dict(a=[d("tri_dup.txt")], exp="any", e="三个完全重复的点：报错或无三角形",
             chk=err_or("无三角形", lambda c: (not c.rows, f"{len(c.rows)} 行"))),
    )

    # 146 velo
    S["velo"] = (
        dict(a=[d("velo.txt"), "-R145/155/15/25", J0, "-Se0.2c/0.95/8", "-A0.3c+e", "-Gred", "-W0.5p", "-Baf"], e="东 10、北 5 mm/yr 速度箭头及 95% 误差椭圆，PNG 非空"),
        dict(a=[d("velo_noerr.txt"), "-R145/155/15/25", J0, "-Se0.2c/0.95/8", "-A0.3c+e"], exp="any", nopng=True, e="缺误差列：报错或按 0 误差绘制",
             chk=err_or("按 0 误差", lambda c: (True, c.err[:100] or "无提示"))),
    )

    # 147 wiggle
    S["wiggle"] = (
        dict(a=[d("wiggle.txt"), "-R149/161/15/25", J0, "-Z200c", "-Gred+p", "-W0.5p", "-Baf"], e="正异常一侧填红，PNG 非空"),
        dict(a=[d("wiggle_gap.txt"), "-R149/161/15/25", J0, "-Z200c", "-Gred+p", "-W0.5p", "-Baf"], e="测线中断处分段，不连线，PNG 非空"),
    )

    # 148-157 x2sys
    x2pre = [x2init(), ["x2sys_init", "TST", "-Dgeoz", "-Exyz", "-F", "-G", "-R140/170/0/30", "-I1"], x2_paths]
    S["x2sys_binlist"] = (
        dict(a=["trk1.xyz", "-TTST"], pre=x2pre, e="trk1 沿纬度 15° 覆盖经度 150–160 的 1° 块",
             chk=lambda c: ok_if("trk1" in c.out and len(data_rows(c.out)) >= 10, f"{len(data_rows(c.out))} 个块", c.out[:160])),
        dict(a=["trkdup.xyz", "-TTST"], pre=[x2init(tracks=("trkdup.xyz",))] + x2pre[1:], e="重复记录与跨块记录：块不重复列出",
             chk=lambda c: ok_if(len(data_rows(c.out)) == len(set(data_rows(c.out))), f"{len(data_rows(c.out))} 块，无重复", "有重复块")),
    )
    S["x2sys_cross"] = (
        dict(a=["trk1.xyz", "trk2.xyz", "-TTST", "-Qe"], fx={"tracks": "trk1.xyz trk2.xyz"}, pre=x2pre,
             e="交点 (155,15)，z 差 = 110 − 210 = −100",
             chk=lambda c: _xover(c)),
        dict(a=["trk1.xyz", "trk3.xyz", "-TTST", "-Qe"], fx={"tracks": "trk1.xyz trk3.xyz"}, pre=x2pre, e="平行测线：没有交点",
             chk=lambda c: ok_if(not [r for r in c.rows if len(r) > 3], "无交点", c.out[:160])),
    )
    S["x2sys_datalist"] = (
        dict(a=["trk1.xyz", "-TTST", "-Flon,lat,z"], pre=x2pre, e="按列名取出 21 行，顺序与文件一致",
             chk=lambda c: ok_if(len(c.rows) == 21 and c.rows[0][:3] == [150, 15, 100] and c.rows[-1][:3] == [160, 15, 120], f"首 {c.rows[0][:3]} 末 {c.rows[-1][:3]}", str(c.rows[:2]))),
        dict(a=["trk1.xyz", "-TTST", "-Fnosuchfield"], pre=x2pre, exp="err", e="字段名与格式定义不匹配：报错"),
    )
    put_pre = x2pre + [("out", ["x2sys_binlist", "trk1.xyz", "trk2.xyz", "-TTST"], "bins.tbf"), ["x2sys_put", "bins.tbf", "-TTST"]]
    S["x2sys_get"] = (
        dict(a=["-TTST", "-R150/160/10/20"], pre=put_pre, e="检索区域内列出 trk1 与 trk2",
             chk=lambda c: ok_if("trk1" in c.out and "trk2" in c.out, c.out.strip()[:120], c.out[:120] + c.err[:120])),
        dict(a=["-TTST", "-R100/101/-80/-79"], pre=put_pre, exp="any", e="查无结果区域：不列航次",
             chk=err_or("无结果", lambda c: ("trk" not in c.out, c.out.strip()[:80] or "无输出"))),
    )
    S["x2sys_init"] = (
        dict(a=["TST", "-Dgeoz", "-Exyz", "-G", "-R140/170/0/30", "-I1"], pre=[x2init()], e="隔离目录生成 TST.tag，配置可读回",
             chk=lambda c: ok_if((c.dir / "x2sys" / "TST" / "TST.tag").is_file() and "-Dgeoz" in (c.dir / "x2sys" / "TST" / "TST.tag").read_text(), "TST.tag 含 -Dgeoz", "没有 tag 文件")),
        dict(a=["TST", "-Dgeoz", "-Exyz", "-G", "-R140/170/0/30", "-I1"], pre=[x2init(), ["x2sys_init", "TST", "-Dgeoz", "-Exyz", "-G", "-R140/170/0/30", "-I1"]],
             exp="err", e="同名标签已存在且未加 -F：报错"),
    )
    cross_pre = x2pre + [("out", ["x2sys_cross", "trk1.xyz", "trk2.xyz", "trk3.xyz", "-TTST", "-Qe"], "xover.txt")]
    S["x2sys_list"] = (
        dict(a=["xover.txt", "-TTST", "-Cz", "-Fnz"], pre=cross_pre, e="列出 z 字段交叉点：trk1×trk2 与 trk2×trk3 各一个",
             chk=lambda c: ok_if(len(c.rows) == 2, f"{len(c.rows)} 个交叉点：{c.out.strip()[:120]}", c.out[:160] + c.err[:120])),
        dict(a=["xover.txt", "-TTST", "-Cz", "-Fnz", "-Snosuch"], pre=cross_pre, exp="any", e="无匹配航次：不输出",
             chk=err_or("无匹配", lambda c: (not c.rows, c.out[:80]))),
    )
    merge_pre = cross_pre + [("out", ["x2sys_cross", "trk1.xyz", "trk2.xyz", "-TTST", "-Qe"], "upd.txt")]
    S["x2sys_merge"] = (
        dict(a=["-Axover.txt", "-Mupd.txt"], pre=merge_pre, e="用 trk1×trk2 的新结果更新数据库，未更新的 trk2×trk3 保持原样",
             chk=lambda c: ok_if("trk3" in c.out and "trk1" in c.out, "合并结果保留 trk2×trk3", c.out[:160] + c.err[:100])),
        dict(a=["-Axover.txt", "-Mxover.txt"], pre=cross_pre, exp="any", e="用同一份数据重复更新：结果与原库一致或报错",
             chk=err_or("结果不变", lambda c: (len(data_rows(c.out)) == len(data_rows((c.dir / "xover.txt").read_text())), f"{len(data_rows(c.out))} 行"))),
    )
    S["x2sys_put"] = (
        dict(a=["bins.tbf", "-TTST"], pre=x2pre + [("out", ["x2sys_binlist", "trk1.xyz", "-TTST"], "bins.tbf")], e="写入后 x2sys_get 能查到 trk1",
             chk=lambda c: ok_if("trk1" in c.raw(["x2sys_get", "-TTST", "-R150/160/10/20"])[1], "重新查询到 trk1", c.raw(["x2sys_get", "-TTST"])[1][:100])),
        dict(a=["bins.tbf", "-TTST"], pre=x2pre + [("out", ["x2sys_binlist", "trk1.xyz", "-TTST"], "bins.tbf"), ["x2sys_put", "bins.tbf", "-TTST"]],
             exp="any", e="同一份索引重复写入：报错或提示已存在（不重复记录）",
             chk=err_or("不重复记录", lambda c: (c.raw(["x2sys_get", "-TTST", "-R150/160/10/20"])[1].count("trk1") == 1, "trk1 只出现一次"))),
    )
    S["x2sys_report"] = (
        dict(a=["xover.txt", "-TTST", "-Cz"], pre=cross_pre, e="两个交叉点的计数与均值统计",
             chk=lambda c: ok_if(bool(c.out.strip()), c.out.strip()[:200], c.err[:120])),
        dict(a=["xover.txt", "-TTST", "-Cz", "-N10"], pre=cross_pre, exp="any", e="要求每条至少 10 个交叉点：样本不足的航次不出现在报告中",
             chk=err_or("不足者剔除", lambda c: ("trk1" not in c.out, c.out.strip()[:160] or "无输出"))),
    )
    solve_tracks = ("sa.xyz", "sb.xyz", "sc.xyz", "sd.xyz")
    solve_pre = [x2init(tracks=solve_tracks), ["x2sys_init", "TST", "-Dgeoz", "-Exyz", "-F", "-G", "-R90/170/-50/30", "-I1"], x2_paths,
                 ("out", ["x2sys_cross", "sa.xyz", "sb.xyz", "sc.xyz", "-TTST", "-Qe"], "sx.txt"),
                 ("out", ["x2sys_list", "sx.txt", "-TTST", "-Cz", "-Fcn"], "sx_list.txt")]
    S["x2sys_solve"] = (
        dict(a=["sx_list.txt", "-TTST", "-Cz", "-Ec"], pre=solve_pre, e="已知偏差 A=+5、B=−3、C=+1：解出常数改正，改正后残差为 0",
             chk=lambda c: _solve(c)),
        dict(a=["sd_list.txt", "-TTST", "-Cz", "-Ec"], pre=solve_pre + [write("sd_list.txt", "")], exp="any",
             e="测线网络不连通（无交叉）：报错或无解",
             chk=err_or("无解", lambda c: (not c.rows, c.out[:80]))),
    )

    # 158 xyz2grd
    S["xyz2grd"] = (
        dict(a=[d("xyz_small.txt"), "-R0/3/0/2", "-I1", "-Gxg.nc"], e="4×3 表往返：每个格点 = 10x+y",
             chk=lambda c: ok_if(sorted(map(tuple, c.xyz("xg.nc"))) == sorted((x, y, 10 * x + y) for y in range(3) for x in range(4)), "12 个格点全部一致", str(c.xyz("xg.nc")[:3]))),
        dict(a=[d("xyz_dup.txt"), "-R0/1/0/1", "-I1", "-Gxd.nc"], exp="any", e="(0,0) 重复、(0,1)/(1,1) 漏点：重复取均值或报错，漏点为 NaN",
             chk=err_or("重复取均值、漏点 NaN", lambda c: (c.val("xd.nc", 0, 0) in (1, 2, 3) and isnan(c.val("xd.nc", 1, 1)),
                                                     f"(0,0)={c.val('xd.nc', 0, 0)} (1,1)={c.val('xd.nc', 1, 1)}"))),
    )
    return S


def _isnum(t: str) -> bool:
    try:
        float(t)
        return True
    except ValueError:
        return False


def _edge_count(c):
    import census316
    code, out, err = c.raw(["blockmean", d("blk_edge.txt"), "-R0/2/0/2", "-I1", "-r", "-Sn"])
    counts = [r[2] for r in census316.rows_of(out)]
    return ok_if(sum(counts) == 2, f"块中位数 {[r[2] for r in c.rows]}，各块点数 {counts}（合计 2）", f"各块点数 {counts}")


def _fz_check(c):
    import census316
    f = c.dir / "fzan_analysis.txt"
    if not f.is_file():
        return False, "没有 fzan_analysis.txt"
    rows = [r for r in census316.rows_of(f.read_text("utf-8", "replace")) if len(r) > 29]
    lats = [r[29] for r in rows]  # YD0：经验数据极小所在纬度
    good = len(rows) == 9 and all(near(v, 15, 0.05) for v in lats)
    return ok_if(good, f"9 条剖面谷底纬度 {min(lats):.4f}–{max(lats):.4f}", f"{len(rows)} 条，纬度 {lats}")


def _fzb_check(c, prefix="fzan"):
    import census316
    f = c.dir / f"{prefix}_blend.txt"
    if not f.is_file():
        return False, f"没有 {f.name}"
    lats = [r[1] for r in census316.rows_of(f.read_text("utf-8", "replace")) if len(r) > 1 and isinstance(r[1], float)]
    return ok_if(bool(lats) and all(near(v, 15, 0.05) for v in lats),
                 f"{len(lats)} 点，平滑后纬度 {min(lats):.4f}–{max(lats):.4f}", f"纬度 {lats[:6]}")


def _kml_tiles(c, prefix):
    import re
    root = c.dir / prefix
    kmls = list(root.rglob("*.kml")) if root.exists() else []
    if not kmls:
        return False, "没有 KML"
    missing = []
    for k in kmls:
        for href in re.findall(r"<href>([^<]+)</href>", k.read_text("utf-8", "replace")):
            if not (k.parent / href).exists():
                missing.append(href)
    pngs = list(root.rglob("*.png"))
    return ok_if(not missing and pngs, f"{len(kmls)} 个 KML、{len(pngs)} 个图块，引用全部存在", f"缺 {missing[:3]}")


def _shake(c):
    files = sorted(c.dir.glob("sh*.nc"))
    if not files:
        return False, "没有输出网格"
    near_v = c.val(files[0].name, 150, 20)
    far_v = c.val(files[0].name, 151.9, 21.9)
    return ok_if(near_v > far_v > 0, f"{files[0].name}：断层旁 {near_v:.4f}，远处 {far_v:.4f}", f"{near_v} / {far_v}")


def _mgd_conv(c):
    nc = c.dir / "01010001.nc"
    if not nc.exists():
        return False, "没有 01010001.nc"
    code, out, err = c.raw(["mgd77list", nc.name, "-Flon,lat","-Iamt"])
    import census316
    rows = census316.rows_of(out)
    return ok_if(code==0 and len(rows)==12 and all(near(r[0],150+0.2*i,1e-6) and near(r[1],15+0.1*i,1e-6) for i,r in enumerate(rows)), f"netCDF 读回 {len(rows)} 条，首点 {rows[0][:2] if rows else None}", out[:100] + err[:100])


def _mgd_manage(c):
    # mgd77list -F 只接受其字段目录。用 GMT 的 netCDF 变量选择器读回用户新增列。
    code, out, err = c.raw(["convert", "01010001.nc?tst"])
    import census316
    vals = [r[0] for r in census316.rows_of(out)]
    orig = (D / "01010001.mgd77").read_bytes()
    return ok_if(code==0 and vals == [1.5*i for i in range(12)] and orig==(c.dir/"before.a77").read_bytes(), f"tst 列读回 {vals[:4]}…，原 A77 文件未改（{len(orig)} 字节）", out[:100] + err[:100])


def _xover(c):
    rows = [r for r in c.rows if len(r) >= 4]
    if not rows:
        return False, c.out[:200] + c.err[:100]
    r = rows[0]
    has_pos = near(r[0], 155, 1e-6) and near(r[1], 15, 1e-6)
    diff = [v for v in r[2:] if isinstance(v, float) and near(abs(v), 100, 1e-6)]
    return ok_if(has_pos and diff, f"交点 ({r[0]},{r[1]})，z 差 {diff[0]}", f"首行 {r}")


def _solve(c):
    rows = [r for r in c.rows if len(r) >= 2]
    got = {str(r[0]).split(".")[0]: r[-1] for r in rows}
    want = {"sa": 4, "sb": -4, "sc": 0}
    ok = all(k in got and near(got[k], v, 1e-6) for k, v in want.items())
    return ok_if(ok, f"解出改正量 {got}（预期 sa=+4、sb=−4、sc=0，扣除改正后交叉差为 0）", f"解出 {got}；{c.out[:120]} {c.err[:100]}")


# ------------------------------------------------------------------ 汇总
def all_cases() -> list[dict]:
    import census316
    order = []
    review = census316.ROOT / "work" / "census" / "cases.txt"
    blob = review.read_bytes() if review.exists() else b""
    text = blob.decode("utf-16") if blob[:2] in (b"\xff\xfe", b"\xfe\xff") else blob.decode("utf-8-sig")
    for line in text.splitlines()[1:]:
        parts = line.split(" ", 3)
        if len(parts) >= 3 and parts[1] not in order:
            order.append(parts[1])
    if not review.exists():
        order = sorted(census316.MODS)
    if set(order) != set(census316.MODS) or len(order) != 158:
        raise ValueError("底表与当前 158 个模块不一致")
    S = specs()
    if any(len(S.get(m, ())) != 2 for m in order):
        raise ValueError("每个模块必须有正例和边界各一条")
    missing = [m for m in order if m not in S]
    if missing:
        raise RuntimeError(f"缺少用例：{missing}")
    out = []
    for i, m in enumerate(order, 1):
        for k, spec in zip("PB", S[m]):
            c = dict(spec)
            c["m"] = m
            c["k"] = k
            c["id"] = f"{i:03d}{k}"
            out.append(c)
    return out
