"""GMT Studio. A document is an ordered list of calls. No graph, ports or layout state."""
from __future__ import annotations
from pathlib import Path
from dataclasses import dataclass, field
import hashlib, json, os, shutil, subprocess, time, uuid, re, shlex, threading, tempfile
from copy import deepcopy
import server, compat67, gmt_modules_ext as ext, gmt_semantics as sem

ROOT = server.ROOT
MODULES = {m["name"]:m for m in server.MODULE_CATALOG["modules"]}
LABELS = {m:sem.module_help(m)["cn"] for m in MODULES}
LABELS.update(fzanalyzer="断裂带分析",fzblender="断裂带轨迹融合",polar="震相初动极性",nswing="海啸传播模拟",
              grdtrack="沿测线采样",coupe="震源机制剖面",makecpt="制作色带",grd2cpt="按网格制色带",colorbar="色标")
PLOTS = {m for m,v in MODULES.items() if v.get("is_plotting")}|{"inset","subplot","figure"}
GRIDS = set("grdgradient grdcut grdsample grdclip grdfilter grdfill grdproject grdpaste grdlandmask grdmask surface xyz2grd nearneighbor sphdistance sphinterpolate grdconvert grdredpol segy2grd img2grd".split())
CPTS = {"makecpt","grd2cpt"}
SAFE_AUTO = set("image basemap coast colorbar grdimage grdview plot plot3d text meca coupe grdcontour grdgradient grdcut grdinfo gmtinfo makecpt grd2cpt grdtrack project blockmean blockmedian blockmode surface xyz2grd nearneighbor contour histogram grd2xyz grdsample grdfilter grdclip gmtselect gmtconvert grdvolume mapproject sample1d filter1d".split())
SIDE_EFFECT={"batch","movie","clear","mgd77manage","grdedit","x2sys_init","x2sys_put","gmtset","psconvert","gmtget","docs"}
COMMON = dict(image="D",grdimage="CRJIB",coast="WDSG",basemap="RJB",colorbar="DB",makecpt="CTIZ",grd2cpt="CET",
              plot="SWG",plot3d="SWGJp",meca="SGLT",coupe="ASGT",grdcontour="CAW",contour="CAW",text="FDG",
              grdview="CQJpI",grdgradient="AN",grdcut="R",grdinfo="CT",gmtinfo="CI",project="CEGQ",
              grdtrack="Z",blockmean="RI",blockmedian="RI",blockmode="RI",surface="RIT",grdsample="RI",
              xyz2grd="RIA",grdfilter="DF",sample1d="TN",filter1d="FN",histogram="TWG",segy="DJRF",segy2grd="IR",
              sac="MW",grdvector="QSWA",grdbarb="QW",grd2xyz="Z",grdclip="S",mapproject="JI",gmtselect="RC",
              mlconverter="TSA",grdvolume="CL",gmtmath="TC",grdmath="RI",trend1d="NF",nearneighbor="RISN")
DEFAULTS = {
    'grdimage':dict(C='geo',I='+d'), 'coast':dict(W='0.5p,34/52/71',D='i'),
    'basemap':dict(B='af'), 'colorbar':dict(D='JBC+o0/0.8c+h', B='af'),
    'grdcontour':dict(C='1000',W='0.35p,40/56/70'), 'grdgradient':dict(A='315',N='t0.65'),
    'plot':dict(S='c0.16c',W='0.35p,white',G='200/63/48'), 'meca':dict(S='a0.75c+m',L='0.5p,black',G='26/67/100'),
    'coupe':dict(A='a112.5/30/115.5/30+w30',S='a0.8c+m',Q='',J='X15c/-6c',R='0/290/0/50',B='af'),
    'project':dict(C='150/20',E='160/25',G='10',Q=''), 'makecpt':dict(C='turbo',T='0/100/10'),
    'text':dict(F='+f10p,Helvetica,black'), 'surface':dict(I='10m',T='0.35'),
    'blockmedian':dict(I='10m'), 'grdview':dict(C='geo',Q='s',p='210/30'),
}
def uid():return uuid.uuid4().hex[:10]

def step(m, path='', **kwargs):
    v=dict(id=uid(),module=m,enabled=True,values={},more=[],extra="",before="",raw="",manual=False)
    if path:
        v['values'][MODULES[m]['positionals'][0]['id']+"_path"]=path
    for key,value in kwargs.items():v["values"]["-"+key if len(key)==1 else key]=value
    return v

def ref(s):return '@{'+s['id']+'}'

def new(name, *items, selected=0):
    return {"format":"gmt-studio/1","name":name,"steps":list(items),"selected":selected,"dpi":150}

def templates():
    west="120/160/5/33";grid="sample/wpac_120_160_10m.grd";events="sample/mechanisms_aki.txt"
    pr=step("project",**DEFAULTS["project"])
    bc=step("blockmedian","sample/sample_xyz_wpac.txt",R="148/162/14/26",I="10m")
    sf=step("surface",ref(bc),I="10m",T="0.35",R="148/162/14/26")
    cp=step("makecpt",C="turbo",T="12/35/9+n")
    return [
        new("西太平洋地形",step("grdimage",grid,R=west,J="M16c",C="geo",I="+d",B="af"),
            step("coast",W="0.4p,30/50/64",D="i"),step("colorbar",D="JBC+o0/0.9c+w13c/0.36c+h",B="af+lElevation (m)")),
        new("海岸线底图",step("coast",R="105/125/20/35",J="M16c",B="af",D="i",W="0.5p,35/69/82",G="236/231/211",S="192/224/238")),
        new("震源机制与深度",cp, step("meca",events,S="a0.92c+m",C=ref(cp),J="M16c",R="112.5/115.5/29/31",B="af",L="0.5p,black",W="0.5p,black"),
            step("colorbar",C=ref(cp),D="JBC+o0/0.9c+w13c/0.4c+h",B="af+lDepth (km)"),selected=1),
        new("震源机制剖面",step("coupe",events,**DEFAULTS["coupe"])),
        new("测线采样",pr,step("grdtrack",infile_path=grid,table_path=ref(pr))),
        new("散点插值与等值线",bc,sf,step("grdimage",ref(sf),C="geo",J="M15c",B="af"),
            step("grdcontour",ref(sf),C="1000",W="0.35p,black"),step("colorbar",D="JBC+o0/0.9c+h",B="af+lm"),selected=1),
        new("空白工程")
    ]

def positional_key(pos):
    return pos['id']+('_path' if pos['type']=='file' or pos['id'] in ('table','infile') else '')

def kind(s):
    m=s['module']
    if m in GRIDS:return 'grid'
    if m in CPTS:return 'cpt'
    if m in PLOTS or m in ['begin','end','clear','gmtset']:return ''
    return 'table'

def input_kind(m,k):
    if k=='-C' and m in sem.CPT_CARD:return "cpt"
    if k=='-I' and m in ('grdimage','grdview'):return 'intensity'
    if k=="table_path":return 'table'
    if k in ('infile_path','comp2_path','infile2_path','infile3_path') and (m.startswith('grd') or m in ('gravfft','dimfilter')):return 'grid'
    return None

def previous(steps,m,k):
    t=input_kind(m,k)
    for s in reversed(steps):
        if not s['enabled'] or s["manual"]:continue
        if t=="intensity" and s['module']=="grdgradient":yield s
        elif t and t==kind(s) and not (t=='grid' and s["module"]=='grdgradient'):yield s

def add_step(doc,m,at=None):
    items=doc["steps"]
    if at is None:at=len(items)
    if not 0<=at<=len(items):raise IndexError(at)
    steps=items[:at]
    s=step(m,**DEFAULTS.get(m,{}));v=s['values']
    first=not any(x["enabled"] and x["module"] in PLOTS for x in steps)
    if m in ('coast','grdimage','basemap','plot','meca','grdcontour','text','grdview') and first:
        v.setdefault('-J','M16c');v.setdefault('-B','af')
        if m in ('basemap','coast'):v.setdefault('-R','105/125/20/35')
        if m=="coast":v.update({'-G':'237/234/217','-S':'193/226/238'})
    keys=[positional_key(p) for p in MODULES[m]['positionals']]
    if m in sem.CPT_CARD and m not in CPTS:keys+=['-C']
    if m in ('grdimage','grdview'):keys+=['-I']
    for k in keys:
        if m in ("makecpt","project") and k=="table_path":continue
        src=next(previous(steps,m,k),None)
        if src:v[k]=ref(src)
        elif k=='infile_path' and m=='grdcontour':
            # Overlay the displayed image by default. An explicit file choice overrides it.
            grid=next((t['values'].get(k) for t in reversed(steps) if t['enabled'] and
                       t['module']=='grdimage' and t['values'].get(k)),None)
            if grid:v[k]=grid
    if '-C' in v and m=="meca":v.pop('-G',None)
    items.insert(at,s)
    doc["selected"]=at
    return s

def flags(m):
    return [a["flag"] for a in sem.views(m)]

def common(s,first):
    m=s["module"];allf=flags(m)
    if m in COMMON:chars=COMMON[m]
    else:
        mandatory=[f for f in allf if sem.param_help(m,f).get("required") and f not in "RJ"]
        chars=''.join(dict.fromkeys(mandatory+[f for f in allf if f in "CAGISTDEFNWQ" and f not in mandatory]))[:4]
    if m in PLOTS and first and m not in ("inset","subplot","figure","colorbar","gmtlogo","legend"):
        chars+="RJB"
    if not first and m=='grdimage':chars='CI'
    return list(dict.fromkeys(f for f in chars if f in allf))

def validate(doc):
    if not isinstance(doc,dict) or doc.get('format')!='gmt-studio/1' or not isinstance(doc.get('steps'),list):
        raise ValueError("请选择 GMT Studio 保存的工程文件。")
    if not isinstance(doc.get('name'),str) or not isinstance(doc.get('selected'),int) or doc.get('dpi') not in (96,120,150,200,300,600):raise ValueError('工程名称、页码或分辨率不正确。')
    if 'inbound' in doc:
        info=doc['inbound']
        if not isinstance(info,dict) or not all(isinstance(info.get(k),str) for k in ('kind','path','summary')) or not all(
                isinstance(info.get(k),list) and all(isinstance(v,str) for v in info[k]) for k in ('notes','pipeline','assets')):
            raise ValueError('数据来源记录不完整。')
        if info['kind'] in ('image','table') and not isinstance(info.get('options'),dict):raise ValueError('缺少导入设置。')
    seen=set()
    for s in doc['steps']:
        if not isinstance(s,dict) or s['module'] not in MODULES or not re.fullmatch('[a-f0-9]{10}',s['id']) or s['id'] in seen:raise ValueError('工程中的模块编号不合法。')
        seen.add(s['id'])
        if not all(isinstance(s[k],str) for k in ('extra','before','raw')) or not isinstance(s['values'],dict) or not all(isinstance(k,str) and isinstance(v,str) for k,v in s['values'].items()):raise ValueError('工程参数格式不正确。')
        if not all(isinstance(s[k],bool) for k in ('enabled','manual')) or not isinstance(s['more'],list) or any(f not in flags(s['module']) for f in s["more"]):raise ValueError("选项列表不正确。")
    doc['selected']=max(0,min(len(doc['steps'])-1,doc['selected']))
    return doc

ASSET=re.compile(r'data_([0-9a-f]{24})\.(?:txt|xyz|png|cpt)')

def checked_asset(p):
    match=ASSET.fullmatch(p.name)
    if not match or p.is_symlink():raise ValueError('无效的提取数据路径。')
    with p.open('rb') as f:
        if not hashlib.file_digest(f,'sha256').hexdigest().startswith(match[1]):
            raise ValueError('提取数据已被修改，请重新导入。')

def relink(doc,old,new):
    for step_ in doc['steps']:
        for k,v in step_['values'].items():
            if v==old:step_['values'][k]=new
    assets=doc['inbound']['assets']
    assets[assets.index(old)]=new

def read_project(path):
    doc=validate(json.loads(path.read_text(encoding='utf-8-sig')))
    for name in list(doc.get('inbound',{}).get('assets',[])):
        if not ASSET.fullmatch(name):continue
        p=path.absolute().parent/name
        checked_asset(p)
        relink(doc,name,str(p))
    return doc

def save_json(path,data):
    path=Path(path)
    tmp=path.with_name('.'+path.name+'.'+uid())
    try:
        tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
        tmp.replace(path)
    finally:tmp.unlink(missing_ok=True)

def risk(doc):
    for s in doc['steps']:
        if not s['enabled']:continue
        m=s['module']
        if m not in SAFE_AUTO or s["manual"] or s['before']:return m
        if s['extra']:
            try:extras=split(s['extra'])
            except ValueError:return m
            if m not in PLOTS or not all(t.startswith('-B') for t in extras):return m
        for k,v in s['values'].items():
            if k.startswith('-') and k[1:] not in COMMON.get(m,'')+'RJB' and not (m in ('meca','coupe') and k in ('-C','-Q','-L','-W','-t')) and not (m in ('plot','colorbar','grdimage') and k=='-C') and k not in ('-t','-X','-Y'):
                return m
            if k=='-G' and m in GRIDS and (Path(v).name!=v or '/' in v or '\\' in v):return m
            if v.startswith('@') and not v.startswith('@{'):return m
    return ''

def split(text):
    lexer=shlex.shlex(text,posix=True)
    lexer.whitespace_split=True;lexer.commenters='';lexer.escape=''
    return list(lexer)

@dataclass
class Result:
    folder: Path
    ok: bool=False
    error:str=''
    script:list=field(default_factory=list)
    messages:list=field(default_factory=list)
    outputs:dict=field(default_factory=dict)
    rows:dict=field(default_factory=dict)
    seconds:float=0
    inputs:dict=field(default_factory=dict)
    version:str=''
    def code(self):
        return '\n'.join(self.script)
    def clean(self):
        shutil.rmtree(self.folder,ignore_errors=True)

def run(doc, stop=None, dry=False):
    """Execute in one private modern session. Only completed jobs can be exported."""
    cancel=stop or threading.Event()
    base=ext._stage_root();base.mkdir(parents=True,exist_ok=True)
    dest=Path(tempfile.mkdtemp(prefix='studio_',dir=base))
    res=Result(dest);session='gs'+uid();env=server.gmt_env(session)
    env["GMT_DATA_UPDATE_INTERVAL"]="off"
    env["OMP_NUM_THREADS"]=env.get("OMP_NUM_THREADS","4")
    home=dest/".home";home.mkdir()
    custom=Path(env.get("GMT_USERDIR",home))/"PSL_custom_fonts.txt"
    if custom.exists():shutil.copy2(custom,home/custom.name)
    env["GMT_USERDIR"]=str(home)
    env["X2SYS_HOME"]=str(dest/'x2sys');(dest/'x2sys').mkdir()
    begin=time.perf_counter();active=False;links={};current="";plots=False
    # Store a selection of useful output files, plus complete stdout on disk.
    def issue(m,args,stdout=None,internal=False):
        nonlocal active
        if cancel.is_set():raise InterruptedError('已停止')
        display=[a.replace(str(dest)+os.sep,'') for a in args]
        line=shlex.join(['gmt',m,*display])
        if stdout:line+=' > '+shlex.quote(stdout.name)
        if dry:
            res.script.append(line)
            if m=='begin':active=True
            if m=='end':active=False
            return
        staged,cwd,info=ext.stage_call(args,dest,m)
        try:
            res.messages.extend(ext.preflight(m,staged,cwd,server.GMT,env))
            call,text,note=compat67.plan(m,staged,cwd)
            if note:res.messages.append(note)
            if note:res.script.append("# "+note)
            if note and call:res.messages.append("实际执行  "+shlex.join(["gmt",*call]))
            res.script.append(line)
            temp=stdout or (dest/'.stdout')
            if call:
                with temp.open('wb') as out, (dest/'.stderr').open('wb') as err:
                    child=subprocess.Popen([server.GMT,*call],cwd=cwd,env=env,stdin=subprocess.DEVNULL,
                        stdout=out,stderr=err,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
                    deadline=time.monotonic()+(120 if m=='end' else 1800)
                    while child.poll() is None:
                        if cancel.wait(.025) or time.monotonic()>deadline:
                            ext.kill_tree(child)
                            raise RuntimeError("已停止" if cancel.is_set() else "GMT 运行超时")
                with (dest/'.stderr').open("rb") as f:err=f.read(100000).decode("utf-8","replace").strip()
                compat67.finish(m,staged,call,cwd,child.returncode)
                code,why,_=ext.judge_result(m,child.returncode,err)
                if err:res.messages.append(err)
                if code:raise RuntimeError(why or (err or 'GMT 执行失败')[:1200])
            else:
                temp.write_text(text or '',encoding='utf8')
            if m=='begin':active=True
            if m=='end':active=False
            if stdout and temp.stat().st_size:
                with temp.open('rb') as f:preview=f.read(96000)
                if b'\x00' not in preview:res.rows[stdout.name]=preview.decode('utf-8','replace')
            elif not stdout and temp.stat().st_size:
                with temp.open('rb') as f:res.messages.append(f.read(12000).decode("utf-8","replace"))
        finally:
            ext.stage_finish(info)
            if info:shutil.rmtree(info['stage'],ignore_errors=True)

    def start():
        issue('begin',['figure','png,pdf','E'+str(doc['dpi'])])
    def resolve(value,key):
        if value.startswith('@{'):
            if value not in links:raise ValueError("引用的前序结果不存在。请检查模块顺序、启用状态和输入选择。")
            return links[value]
        if value.startswith('sample/') and (ROOT/value).is_file():value=str((ROOT/value).resolve())
        if len(value)<2048 and value and (key.endswith('_path') or key in ('-C','-I','-G')) and Path(value).is_file():
            p=Path(value).resolve()
            res.inputs[str(p)]=[p.stat().st_size,p.stat().st_mtime_ns]
            return str(p)
        return value
    try:
        if not dry:
            if not server.GMT:raise RuntimeError('未找到 GMT，请检查 gmt/bin 或 GMT_BIN。')
            version=subprocess.run([server.GMT,'--version'],env=env,cwd=dest,capture_output=True,timeout=15,
                      creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),check=True)
            res.version=version.stdout.decode().strip()
        validate(doc)
        used=[s for s in doc['steps'] if s["enabled"]]
        if not used:raise ValueError('请先添加或启用一个模块。')
        explicit=any(s['module']=='begin' for s in used)
        last_grid=None
        for i,s in enumerate(doc['steps'],1):
            if not s['enabled']:continue
            m=s['module'];current=f'{i:02d}  {LABELS[m]} · {m}'
            if m=='begin' and active:raise ValueError("已有绘图会话，请先添加 end。")
            if m in PLOTS and not active and not explicit:start()
            mod=MODULES[m];stem=f"{i:02d}_{m}"
            fields={}
            if s["manual"]:
                args=split(s['raw'])
                args=[resolve(a,"table_path") if not a.startswith("-") else a for a in args]
            else:
                for k,value in s["values"].items():
                    val=resolve(value.strip(),k)
                    if k.startswith('-'):
                        if k[1:] not in flags(m):raise ValueError('不支持的选项 '+k)
                        fields['opt_'+k[1:]]=val;fields['opt_'+k[1:]+'_on']='1'
                    elif k.endswith('_path') and val.startswith('inline:'):
                        path=dest/(stem+'_input.txt')
                        path.write_text(val[7:]+'\n',encoding='utf8');fields[k]=path.name
                    else:fields[k]=val
                if m in GRIDS and not fields.get('opt_G'):
                    fields.update(opt_G=stem+'.nc',opt_G_on='1')
                if m in ('coast','basemap','plot','text','meca','coupe') and not plots and not explicit:
                    if not dry and not fields.get('opt_R') and not s['extra'] and '-R' in ['-'+k for k in flags(m)]:raise ValueError('请填写范围 -R，例如 105/125/20/35。')
                if not dry and m=='grdtrack' and not any(fields.get(k) for k in ['infile_path','opt_G']):raise ValueError('请选择要采样的网格。')
                if dry:
                    mod=deepcopy(mod)
                    for pos in mod["positionals"]:pos["required"]=False
                args,_=ext.build_module_command(mod,fields,{},dest,'preview' if dry else stem)
                args=[*split(s['before']),*args,*split(s['extra'])]
                if m in ('begin','figure') and not s['before']:
                    args=[('figure' if m=='begin' else stem),'png,pdf','E'+str(doc['dpi']),*args]
            if m in PLOTS:plots=True
            output=None;data=None
            if m in CPTS:
                if active and '-H' not in args:args.append('-H')
                data=output=dest/(stem+'.cpt')
            elif m in GRIDS:
                target=next((a[2:].split('=')[0] for a in args if a.startswith('-G')),None)
                if target:data=dest/target
            elif m not in PLOTS and m not in ('begin','end','gmtset','clear'):
                output=dest/(stem+'.txt')
            if s.get("stdout"):
                filename=s['stdout']
                if not re.fullmatch(r'[a-zA-Z0-9_-][a-zA-Z0-9._-]*',filename):raise ValueError("输出名只能包含英文、数字、点、横线和下划线。")
                output=dest/filename
                if m in CPTS:data=output
            issue(m,args,output)
            if data is None and output and (dry or (output.exists() and output.stat().st_size)):data=output
            if data and (dry or (data.is_file() and data.stat().st_size)):
                links[ref(s)]=str(data)
                res.outputs[data.name]=data
                if m in GRIDS:last_grid=data
            elif output and output.exists() and not output.stat().st_size:output.unlink()
        if active:issue('end',[])
        if dry:
            res.ok=True
            return res
        if not plots and last_grid and used[-1]['module'] in GRIDS:
            current="网格速览"
            res.script.append('# 仅用于查看输出网格，不改变网格数据')
            start();issue("grdimage",[str(last_grid),'-JX15c/10c','-Baf','-Cturbo'])
            issue("colorbar",['-DJBC+o0/0.9c+h','-Baf']);issue("end",[])
        for p in sorted(dest.iterdir()):
            if p.is_file() and p.stat().st_size and not p.name.startswith(('.','gmt.','path_map','fz_')) and not p.name.endswith('_input.txt'):
                res.outputs[p.name]=p
        if plots and not explicit and not any(p.suffix.lower() in ('.png','.pdf','.ps','.jpg','.tif','.svg') for p in res.outputs.values()):
            raise ValueError("未生成图件。请检查绘图范围、输入列和符号。若需要非绘图模式，请使用显式会话。")
        for name,stats in res.inputs.items():
            p=Path(name)
            if [p.stat().st_size,p.stat().st_mtime_ns]!=stats:raise ValueError('计算过程中输入文件发生变化，请重新预览。')
        res.ok=True
    except Exception as exc:
        res.error=(current+'　' if current else '')+str(exc)
        res.messages.append(res.error)
    finally:
        shutil.rmtree(home,ignore_errors=True)
        res.seconds=time.perf_counter()-begin
    return res

def program(doc):
    r=run(deepcopy(doc),dry=True)
    try:
        return r.code()+("\n# "+r.error.replace("\n"," ") if not r.ok else "")
    finally:r.clean()

def _parse_line(line):
    toks=split(line)
    if toks and toks[0].lower() in ('gmt','gmt.exe'):toks.pop(0)
    if not toks or toks[0] not in MODULES:
        raise ValueError("每行请输入一个受支持的 GMT 模块，例如 gmt coast -R105/125/20/35 -JM16c -W0.5p。")
    m=toks.pop(0);out=''
    if len(toks)>1 and toks[-2]=='>':
        out=toks[-1];toks=toks[:-2]
        if not re.fullmatch(r'[a-zA-Z0-9_-][a-zA-Z0-9._-]*',out):raise ValueError("请使用工作目录内的输出文件名。")
    if any(t in ('>','>>','|',';','&&','||','<') for t in toks):raise ValueError("此处只支持 GMT 命令，每个模块单独一行。")
    return m,toks,out

def _read_steps(code):
    for i,line in enumerate(code.splitlines(),1):
        if not line.strip() or line.strip().startswith('#'):continue
        try:yield _parse_line(line)
        except ValueError as exc:raise ValueError(f"第 {i} 行　{exc}") from exc

def recompile(doc,code):
    """Preserve blocks and references where possible. Ambiguous command lines stay verbatim."""
    lines=list(_read_steps(code))
    if not lines:raise ValueError("尚未输入 GMT 命令。")
    out=deepcopy(doc)
    old=[s for s in out['steps'] if s['enabled']]
    autogenerated=not any(s['module']=='begin' for s in old)
    wrapper=('begin',['figure','png,pdf','E'+str(doc['dpi'])],'')
    if autogenerated and wrapper in lines and lines[-1]==('end',[],'') and sum(m=='begin' for m,_,_ in lines)==1:
        lines.remove(wrapper);lines.pop()
    names=[m for m,a,o in lines]
    same=names==[s['module'] for s in old]
    if not same and any(not s['enabled'] for s in out["steps"]):
        raise ValueError('调整命令行数之前，请先启用或删除停用的模块，以免丢失它们。')
    if not same:out['steps']=[]
    links={};result=[]
    for idx,(m,args,stdout) in enumerate(lines):
        s=old[idx] if same else step(m)
        if not same:out["steps"].append(s)
        n=out['steps'].index(s)+1
        stem=f'{n:02d}_{m}'
        v={};raw=False;mod=MODULES[m];extra_axes=[]
        pos=[positional_key(p) for p in mod['positionals']]
        known=flags(m)
        if m in ('begin','figure','inset','subplot','gmtmath','grdmath','gmtset','gmtget','nswing'):raw=True
        for a in args:
            if len(a)>1 and a[0]=='-' and a[1] in known and a[:2] not in v:
                k,val=a[:2],a[2:]
                if m=='grdtrack' and k=='-G' and 'infile_path' not in v:k='infile_path'
                if k in ('-K','-O') and val:raw=True
            elif m in PLOTS and a.startswith('-B') and '-B' in v:
                extra_axes.append(a);continue
            elif pos and not a.startswith('-'):
                if m=='grdtrack':k='table_path'
                else:k=pos.pop(0)
                if k in v or not k.endswith('_path'):raw=True
                val=a
            else:raw=True;continue
            if val==stem+'_input.txt' and s['values'].get(k,'').startswith('inline:'):val=s['values'][k]
            elif val in links:val=links[val]
            elif val.startswith(str(ROOT/'sample')+os.sep):val='sample/'+Path(val).name
            if k=='-G' and m in GRIDS and val==stem+'.nc':continue
            v[k]=val
        if stdout and stdout!=stem+('.cpt' if m in CPTS else '.txt'):s['stdout']=stdout
        else:s.pop('stdout',None)
        if raw and any(k.startswith("inline:") for k in s["values"].values()):raise ValueError("含粘贴数据的模块请在参数表中修改，或先将表格保存成文件。")
        s.update(manual=raw,raw=shlex.join(args) if raw else '',values={} if raw else v,before='',extra='' if raw else shlex.join(extra_axes),more=[])
        if stdout:links[stdout]=ref(s)
        if m in GRIDS:
            fn=next((a[2:] for a in args if a.startswith('-G')),None)
            if fn:links[fn]=ref(s)
        result.append(s)
    if not result:raise ValueError("至少需要一条绘图或处理命令。")
    return validate(out)

def write_set(target,doc,res,caption):
    """Copy the reviewed bytes verbatim. Do not rerender a saved selection."""
    target=Path(target)
    if not res or not res.ok:raise ValueError("请先成功运行当前参数。")
    target.parent.mkdir(parents=True,exist_ok=True)
    if target.exists():raise FileExistsError("已有同名方案，请使用其他名称。")
    tmp=target.parent/('.pending_'+uid());tmp.mkdir()
    try:
        snapshot=deepcopy(doc)
        for source in list(dict.fromkeys(doc.get("inbound",{}).get("assets",[]))):
            p=Path(source)
            if source not in res.inputs or not ASSET.fullmatch(p.name):continue
            checked_asset(p)
            shutil.copy2(p,tmp/p.name)
            checked_asset(tmp/p.name)
            relink(snapshot,source,p.name)
        save_json(tmp/"project.gmtstudio.json",snapshot)
        (tmp/"commands.gmt").write_text(program(snapshot)+'\n',encoding="utf8")
        (tmp/"run.log").write_text(res.code()+'\n'+'\n'.join(res.messages),encoding="utf8")
        for name,p in res.outputs.items():
            if Path(name).name!=name or (tmp/name).exists() or name=='manifest.json':raise ValueError("结果文件名冲突。")
            shutil.copy2(p,tmp/name)
        for p in res.folder.glob('*_input.txt'):shutil.copy2(p,tmp/p.name)
        def digest(p):
            with p.open('rb') as fh:return hashlib.file_digest(fh,'sha256').hexdigest()
        inputs={}
        for name,stats in res.inputs.items():
            path=Path(name)
            if not path.is_file() or stats!=[path.stat().st_size,path.stat().st_mtime_ns]:
                raise ValueError("输入文件已经变化。请刷新后重新保留方案。")
            inputs[name]=digest(path)
        save_json(tmp/'manifest.json',dict(title=caption,gmt=res.version,dpi=doc["dpi"],created=time.strftime('%Y-%m-%d %H:%M:%S'),
           files={p.name:digest(p) for p in tmp.iterdir()},inputs=inputs))
        tmp.rename(target)
    except BaseException:
        shutil.rmtree(tmp,ignore_errors=True);raise
