"""Build a portable bundle, then test only the files extracted from it."""
import hashlib, json, os, platform, shutil, subprocess, sys, tempfile, zipfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'artifacts'
DEST=OUT/'GMT-Studio-Windows.zip'
VERIFY=OUT/'unpacked'
REPORT=OUT/'windows.json'
PROGRAM='GMT-Studio.exe'

def digest(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def manifest(root):
    return {p.relative_to(root).as_posix():digest(p) for p in sorted(root.rglob('*'))
            if p.is_file() and p!=root/'SHA256.json'}

def save(obj,path):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf8')

def build():
    if os.name!='nt' or sys.maxsize<2**32:raise SystemExit('Requires Windows x64')
    OUT.mkdir(exist_ok=True)
    if DEST.exists() or VERIFY.exists():raise SystemExit('Use a clean artifacts directory')
    with tempfile.TemporaryDirectory(prefix='Studio') as temp:
        stage=Path(temp)/'app';stage.mkdir()
        for p in ROOT.iterdir():
            if p.is_dir() and p.name in ('static','sample','packaging','gmt','tests','examples','.github'):
                shutil.copytree(p,stage/p.name,ignore=shutil.ignore_patterns('*.pyc','__pycache__'))
            elif p.is_file() and p.suffix in ('.py','.md','.json','.html','.txt'):
                shutil.copy2(p,stage/p.name)
        subprocess.run([sys.executable,'-m','PyInstaller','-y','--clean','--onefile','--windowed','--noupx',
            '--name','GMT-Studio','--icon','static/icon.ico','--paths','packaging',
            '--hidden-import','census316','--hidden-import','census_cases','--hidden-import','param_guide',
            '--hidden-import','pypdf','--distpath',str(stage),'--workpath',str(Path(temp)/'build'),
            '--specpath',str(stage),'desktop_app.py'],cwd=stage,check=True)
        (stage/'GMT-Studio.spec').unlink()
        version=subprocess.check_output([str(stage/'gmt/bin/gmt.exe'),'--version'],text=True).strip()
        if version!='6.7.0':raise ValueError(version)
        hashes=manifest(stage);save(hashes,stage/'SHA256.json')
        with zipfile.ZipFile(DEST,'x',zipfile.ZIP_DEFLATED,compresslevel=5) as z:
            for p in stage.rglob('*'):
                if p.is_file():z.write(p,p.relative_to(stage))
        with zipfile.ZipFile(DEST) as z:z.extractall(VERIFY)
        if manifest(VERIFY)!=hashes:raise RuntimeError('Unpacked files differ')
        save(dict(windows=platform.platform(),gmt=version,exe=hashes[PROGRAM],files=len(hashes),
            archive=digest(DEST),commit=os.getenv('GITHUB_SHA'),results={}),REPORT)

def test(which):
    report=json.loads(REPORT.read_text(encoding='utf8'))
    exe=VERIFY/PROGRAM
    if digest(exe)!=report['exe']:raise RuntimeError('EXE changed')
    ui=which=='ui'
    arg='--selftest' if ui else '--census'
    code=subprocess.run([str(exe),arg],cwd=VERIFY,timeout=360 if ui else 2700).returncode
    report['results'][arg]={'actual':code,'expected':0}
    save(report,REPORT)
    fn='studio-checks/desktop.json' if ui else 'census316/census316.json'
    result=json.loads((VERIFY/'work'/fn).read_text(encoding='utf8'))
    print(json.dumps(result if ui else result['summary'],ensure_ascii=False),flush=True)
    if ui:
        valid=result['success'] and result['frozen']
    else:
        cases=result['results']
        valid=(len(cases)==len({(r['module'],r['kind']) for r in cases})==316
               and len({r['module'] for r in cases})==158 and all(r['status']=='通过' for r in cases))
    if not valid or code or digest(exe)!=report['exe']:raise SystemExit('Verification failed')

if __name__=='__main__':
    if sys.argv[1]=='build':build()
    else:test(sys.argv[1])
