"""Shared GMT location and subprocess environment, no HTTP service."""
import os,shutil,sys
from pathlib import Path
import gmt_modules_ext
ROOT=Path(sys.executable if getattr(sys,"frozen",False) else __file__).resolve().parent

def find_gmt() -> str | None:
    """优先：捆绑 gmt/ → 环境变量 → PATH → 常见安装路径。"""
    bundled = ROOT / "gmt" / "bin" / ("gmt.exe" if os.name == "nt" else "gmt")
    if bundled.exists():
        return str(bundled)
    env = os.environ.get("GMT_BIN")
    if env and Path(env).exists():
        return env
    hit = shutil.which("gmt")
    if hit:
        return hit
    cands = []
    if os.name == "nt":
        cands += [r"c:\programs\gmt6\bin\gmt.exe", r"C:\Program Files\GMT6\bin\gmt.exe",
                  r"C:\Program Files (x86)\GMT6\bin\gmt.exe"]

    for c in cands:
        if Path(c).exists():
            return c
    return None


GMT = find_gmt()
MODULE_CATALOG = gmt_modules_ext.load_catalog(ROOT)
PIPELINE: list = []


def gmt_root_from_bin(gmt_bin: str | None) -> Path | None:
    if not gmt_bin:
        return None
    p = Path(gmt_bin).resolve().parent  # bin
    root = p.parent
    if (root / "share" / "cpt").exists():
        return root
    return None


def gmt_env(session: str | None = None) -> dict:
    env = os.environ.copy()
    if GMT:
        bin_dir = str(Path(GMT).parent)
        env["PATH"] = bin_dir + os.pathsep + env.get("PATH", "")
        root = gmt_root_from_bin(GMT)
        if root:
            share = root / "share"
            env["GMT_SHAREDIR"] = str(share)
            proj = share / "proj"
            if proj.exists():
                env["PROJ_LIB"] = str(proj)
            gdal = share / "GDAL_DATA"
            if gdal.exists():
                env["GDAL_DATA"] = str(gdal)
    env["PYTHONIOENCODING"] = "utf-8"
    gmt_modules_ext.apply_cjk_env(env)
    if not env.get("X2SYS_HOME"):
        # x2sys_* 没有 X2SYS_HOME 直接退出；目录须是纯 ASCII，GMT 打不开中文路径
        home = gmt_modules_ext._stage_root() / "x2sys"
        home.mkdir(parents=True, exist_ok=True)
        env["X2SYS_HOME"] = str(home)
    if session:
        env["GMT_SESSION_NAME"] = session
    else:
        env.pop("GMT_SESSION_NAME", None)
    return env


