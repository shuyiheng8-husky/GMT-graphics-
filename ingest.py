"""Local file recognition and conversion to editable GMT Studio documents."""
from __future__ import annotations
import csv, hashlib, io, math, re, shlex, subprocess, os, zipfile
from pathlib import Path
from collections import Counter
import numpy as np
import studio as st

SCRIPTS={'.bat','.cmd','.sh','.bash','.ps1','.gmtsh'}
PICTURES={'.png','.jpg','.jpeg','.webp','.bmp','.tif','.tiff'}
GRIDS={'.grd','.nc','.nc4','.tiff','.tif','.asc','.img','.bil'}
MODES={'line':'折线','points':'散点','color':'按 Z 值着色','grid':'规则 XYZ 网格','surface':'散点插值曲面','meca':'震源机制（Aki 格式）','hist':'单列直方图'}
FIELDS={'x':['lon','long','longitude','经度','x','easting','东坐标','距离','distance','time','时间'],
        'y':['lat','latitude','纬度','y','northing','北坐标','幅值','amplitude'],
        'z':['depth','深度','震源深度','z','elevation','height','高程','海拔','重力异常','gravity','value','数值','mag','magnitude','震级','mw'],
        'strike':['strike','走向','str'], 'dip':['dip','倾角'], 'rake':['rake','滑动角','滑移角','slip'],
        'mag':['mag','magnitude','震级','mw','ml','ms','m']}
def number(x):
    return format(float(x),'.14g')
def series(values):
    return '/'.join(map(number,values))
def asset(cache,content,suffix):
    cache.mkdir(parents=True,exist_ok=True)
    p=cache/('data_'+hashlib.sha256(content).hexdigest()[:24]+suffix)
    if not p.exists() or hashlib.sha256(p.read_bytes()).digest()!=hashlib.sha256(content).digest():
        tmp=p.with_suffix('.'+st.uid())
        try:tmp.write_bytes(content);tmp.replace(p)
        finally:tmp.unlink(missing_ok=True)
    return str(p.resolve())
def decode(path):
    if path.stat().st_size>128*1024**2:raise ValueError('文本超过 128 MiB，请先分块或转换为网格。')
    data=path.read_bytes()
    if data.startswith((b'\xff\xfe',b'\xfe\xff')):return data.decode('utf-16')
    if b'\0' in data:raise ValueError('无法作为文本读取。请提供表格、网格、图片或 GMT 脚本。')
    for enc in ('utf-8-sig','gb18030'):
        try:return data.decode(enc)
        except UnicodeError:continue
    raise ValueError('无法识别文本编码，请转为 UTF-8。')

def report(p,kind,summary,notes,**kw):
    return dict(path=str(p),kind=kind,summary=summary,notes=notes,**kw)

def finish(d,info,cache):
    info['pipeline']=[s['module'] for s in d['steps']]
    info['assets']=list(dict.fromkeys(v for s in d['steps'] for k,v in s['values'].items()
                                      if (k.endswith('_path') or k=='-C') and v.startswith(str(cache.resolve())+os.sep)))
    d['inbound']=info
    return st.validate(d)

def limits(x):
    a,b=float(x.min()),float(x.max())
    margin=(b-a)*.055 if a!=b else max(abs(a)*.015,.1)
    return a-margin,b+margin

def bounds(x,y,geo):
    if geo:
        if np.min(y)<-90 or np.max(y)>90 or np.min(x)<-360 or np.max(x)>360:
            raise ValueError('经纬度超出范围，请检查 X、Y 列的选择，或改为直角坐标。')
        a,b=limits(x);c,d=limits(y)
        if b-a>=360:a,b=(-180,180) if x.min()<0 else (0,360)
        return a,b,max(c,-90),min(d,90)
    return *limits(x),*limits(y)

def projection(r,geo):
    if not geo:return 'X15c/9c'
    a,b,c,d=r
    if c<=-80 or d>=80 or b-a>160:return 'Q15c'
    return 'M15c' if (d-c)/(b-a)<1.4 else 'M9c'

def scale(z):
    a=float(z.min());b=float(z.max())
    if a==b:a,b=limits(z)
    return st.step('makecpt',C='turbo',T=series([a,b])+'/64+n',Z='')

def map_grid(g,r,geo,bar=True):
    image=st.step('grdimage',g,J=projection(r,geo),B='af',C='viridis')
    steps=[image]
    if bar:steps.append(st.step('colorbar',**st.DEFAULTS['colorbar']))
    return steps

def read_grid(p,cache):
    if not st.server.GMT:raise ValueError('未找到 GMT，无法检查网格。')
    cache.mkdir(parents=True,exist_ok=True)
    args,cwd,info=st.ext.stage_call([str(p),'-Cn'],cache,'grdinfo')
    try:
        run=subprocess.run([st.server.GMT,'grdinfo',*args],capture_output=True,env=st.server.gmt_env(),
                           cwd=cwd,timeout=35,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    finally:
        if info:
            import shutil
            shutil.rmtree(info['stage'],ignore_errors=True)
    lines=run.stdout.decode('utf8','replace').splitlines()
    if run.returncode or len(lines)!=1 or len(lines[0].split())!=12:
        raise ValueError('GMT 不能将文件读为单个二维网格。多变量或多波段数据请先选择一个数值层。')
    raw=list(map(float,lines[0].split()))
    r=raw[:4];a,b,dx,dy,nx,ny,reg,geo=raw[4:]
    if not all(math.isfinite(v) for v in r) or min(nx,ny)<2:raise ValueError('网格缺少有效范围。')
    if (r[3]-r[2])/(r[1]-r[0])>15 and geo:raise ValueError('网格过于狭长，建议使用参数面板指定投影和图宽。')
    d=st.new(p.stem,*map_grid(str(p),r,bool(geo)))
    info=report(p,'grid',f'二维网格  ·  {int(nx)} × {int(ny)}  ·  '+('经纬度' if geo else '直角坐标'),
                ['用 GMT grdinfo 实读网格头。未做重采样和插值。','范围  '+series(r),'间距  '+series([dx,dy]),
                 '网格头记录的数值范围  '+series([a,b]),'像元配准' if reg else '网格线配准'],
                region=r,geo=bool(geo))
    return finish(d,info,cache)

def rows_of(p,text=None):
    sheet=None
    if p.suffix.lower()=='.xlsx':
        from openpyxl import load_workbook
        with zipfile.ZipFile(p) as z:
            if sum(x.file_size for x in z.infolist())>192*1024**2:raise ValueError('工作簿过大，建议导出 CSV 后导入。')
        book=load_workbook(p,read_only=True,data_only=True,keep_links=False)
        try:
            ws=book.active;sheet=ws.title
            if ws.max_column and ws.max_column>512:raise ValueError('工作表超过 512 列，请选择需要的列导出。')
            rows=[]
            for row in ws.iter_rows(values_only=True):
                if any(v is not None for v in row):rows.append(['' if v is None else str(v) for v in row])
                if len(rows)>500001:raise ValueError('单个工作表超过 50 万行，请分块。')
            return rows,[],sheet
        finally:book.close()
    lines=[s.strip() for s in text.splitlines() if s.strip() and not s.lstrip().startswith(('#','//'))]
    if not lines:return [],[],None
    first=next((s for s in lines if not s.startswith('>')),'')
    sep=max(',;\t',key=first.count)
    if first.count(sep)==0:sep=None
    rows=[];breaks=[]
    for line in lines:
        if line.startswith('>'):
            if rows:breaks.append(len(rows))
            continue
        items=next(csv.reader([line],delimiter=sep,skipinitialspace=True)) if sep else line.split()
        if len(items)>512 or len(rows)>1000000:raise ValueError('表格超过 512 列或 100 万行，请选列或分块导入。')
        rows.append([item.strip() for item in items])
    return rows,breaks,sheet

def numeric(v):
    try:return float(v)
    except (ValueError,TypeError):return float('nan')
def normalized(v):
    return re.sub(r'[\s_\-°]+','',re.split(r'[(（\[]',v.lower())[0]).removesuffix('deg').removesuffix('km')
def regular_axis(values):
    uniq=np.unique(values)
    if len(uniq)<2:return None
    h=(uniq[-1]-uniq[0])/(len(uniq)-1)
    return h if np.allclose(np.diff(uniq),h,rtol=1e-5,atol=h*1e-7) else None

def table(p,text,cache,options):
    rows,breaks,sheet=rows_of(p,text)
    if not rows:raise ValueError('没有发现数据记录。')
    def count(row):return sum(math.isfinite(numeric(v)) for v in row)
    header=len(rows)>1 and count(rows[0])<max(count(row) for row in rows[1:6]) and not any(
        v.lower() in ('nan','na','') for v in rows[0])
    width=max(map(len,rows))
    headers=rows.pop(0) if header else []
    cols=[(headers[i] if i<len(headers) and headers[i] else '第 %d 列'%(i+1)) for i in range(width)]
    names=[normalized(t) for t in cols]
    def col(key):
        return next((names.index(x) for x in FIELDS[key] if x in names),None)
    if len(rows)*width>9000000:raise ValueError('表格过宽，请保留需要的数值列。')
    arr=np.full((len(rows),width),np.nan)
    for i,row in enumerate(rows):arr[i,:len(row)]=[numeric(v) for v in row]
    good=[int(x) for x in np.flatnonzero(np.isfinite(arr).any(axis=0))]
    if not good:raise ValueError('未找到可用的数值列，请检查分隔符和表头。')
    # Reserve identified fields before guessing the remaining numeric columns.
    mapping=[col(k) for k in ('x','y','z')]
    mapping=[i if i in good else None for i in mapping]
    for n in range(3):
        if mapping[n] is None:
            mapping[n]=next((j for j in good if j not in mapping and names[j] not in ('id','序号','编号','台站编号','台站','station','index')),None)
    if mapping[0] is None:
        mapping=[i for i in mapping if i is not None]+[None]*mapping.count(None)
        if mapping[0] is None:mapping[0]=good[0]
    if mapping[1] is None and mapping[2] is not None:mapping[1],mapping[2]=mapping[2],None
    if options.get('columns') is not None:mapping=options['columns']
    if any(k is not None and not 0<=k<width for k in mapping):raise ValueError('原始表格的列数发生了变化，请重新导入。')
    x,y,z=mapping
    geo=bool(options.get('geo',x is not None and y is not None and names[x] in FIELDS['x'][:4] and names[y] in FIELDS['y'][:3]))
    focal=[x,y,z]+[col(k) for k in ('strike','dip','rake','mag')]
    named=all(v is not None for v in focal) and len(set(focal))==7
    if not named:focal=good[:7]
    candidate=named or (not header and width==len(good)==7 and len(rows)>0)
    if candidate:
        f=arr[:,focal]
        candidate=bool(np.isfinite(f).all() and np.all((f[:,3]>=0)&(f[:,3]<=360)&(f[:,4]>=0)&(f[:,4]<=90)&(abs(f[:,5])<=180)&(f[:,6]>=-3)&(f[:,6]<=11)))
    if candidate and not header and 'geo' not in options:geo=bool(np.max(abs(f[:,1]))<=90 and np.max(abs(f[:,0]))<=360)
    validxy=y is not None and x is not None
    regular=False
    if validxy and z is not None:
        trip=arr[:,[x,y,z]]
        if len(trip)>=4 and np.isfinite(trip[:,:2]).all():
            dx=regular_axis(trip[:,0]);dy=regular_axis(trip[:,1])
            regular=bool(dx and dy and len(np.unique(trip[:,0]))*len(np.unique(trip[:,1]))==len(trip)
                         and len(np.unique(trip[:,:2],axis=0))==len(trip))
    if not validxy:default='hist'
    elif candidate:default='meca'
    elif breaks:default='line'
    elif regular:default='grid'
    elif z is not None:default='color'
    elif not geo and len(rows)>1 and (np.all(np.diff(arr[:,x])>=0) or np.all(np.diff(arr[:,x])<=0)):default='line'
    else:default='points'
    mode=options.get('mode',default)
    used={'hist':[x],'line':[x,y],'points':[x,y],'color':[x,y,z],'grid':[x,y,z],'surface':[x,y,z],'meca':focal}[mode]
    if mode=='meca' and (not candidate or len(used)!=7):raise ValueError('请核对七列震源数据的走向、倾角、滑动角及震级。')
    if None in used or len(set(used))!=len(used):raise ValueError('所选绘法需要不同的数值列，请调整列选择。')
    if mode=='grid' and not regular:raise ValueError('坐标没有构成完整、无重复的等间距矩形网格。可按数值着色或选择散点插值。')
    selected=arr[:,used]
    mask=np.isfinite(selected).all(axis=1)
    if mode=='grid':mask=np.isfinite(selected[:,:2]).all(axis=1)
    if not mask.any():raise ValueError('选中的列没有共同有效的数据行。')
    values=selected[mask]
    if mode=='grid' and not np.any(np.isfinite(values[:,2])):raise ValueError('网格数值列为空。')
    notes=['工作表  '+sheet] if sheet else []
    notes+=['读取 %d 行，使用 %d 行。原文件保持不变。'%(len(rows),len(values)),'使用列  '+'  ·  '.join(str(i+1)+' '+cols[i] for i in used)]
    if not mask.all():notes.append('忽略 %d 行缺测或非数值记录，折线在缺测处断开。'%int((~mask).sum()))
    if not header:notes.append('未识别到表头，已按列序和数值分布推荐。请核对物理含义。')
    if candidate and not named:notes.append('七列符合震源机制的常见数值范围，仅为推测。请核对走向、倾角、滑动角和震级顺序。')
    if mode=='meca':notes.append('采用经度、纬度、深度、走向、倾角、滑动角、震级格式。符号固定大小。')
    if mode=='surface':notes.append('按全域 80 × 80 个单元做曲面插值，张力 0.35。外推区域不代表观测。')
    if mode=='grid':notes.append('经检查，坐标构成完整等间距网格。以网格线配准装入原值，不插值。')
    if mode=='color':notes.append('用颜色表示选中的 Z 列。散点之间不补值。')
    if mode=='line':notes.append('按原始行序连接，保留 GMT 分段边界。')
    if mode!='hist':notes.append('地理坐标，请核对经纬度。' if geo else '按直角坐标绘制。若为经纬度，可在列设置中切换。')
    cuts={j-int(header) for j in breaks}
    buf=io.StringIO()
    if mode=='line' and (cuts or not mask.all()):
        last=-2
        for i in np.nonzero(mask)[0]:
            if last>=0 and (i in cuts or i>last+1):buf.write('>\n')
            buf.write('\t'.join(format(t,'.17g') for t in selected[i])+'\n');last=i
    else:np.savetxt(buf,values,fmt='%.17g',delimiter='\t')
    src=asset(cache,buf.getvalue().encode(),'.txt')
    if mode=='hist':
        spread=float(np.ptp(values[:,0]));inc=spread/max(2,min(100,round(math.sqrt(len(values))))) if spread else 1
        steps=[st.step('histogram',src,J='X15c/9c',B='af',T=number(inc),G='48/132/154',W='0.35p,white')]
    else:
        u,v=values[:,0],values[:,1]
        r=bounds(u,v,geo);j=projection(r,geo)
        if mode in ('grid','surface'):
            if min(np.ptp(u),np.ptp(v))<=0:raise ValueError('网格需要两个方向均有跨度。')
            r=(u.min(),u.max(),v.min(),v.max())
            if mode=='grid':
                grid=st.step('xyz2grd',src,R=series(r),I=series([dx,dy]))
            else:
                if len(values)<4:raise ValueError('曲面插值至少需要四个有效点。')
                grid=st.step('surface',src,R=series(r),I=series([np.ptp(u)/80,np.ptp(v)/80]),T='0.35')
            steps=[grid,*map_grid(st.ref(grid),r,geo)]
        else:
            base=dict(R=series(r),J=j,B='af')
            if mode=='meca':steps=[st.step('meca',src,**base,**st.DEFAULTS['meca'])]
            elif mode=='color':
                c=scale(values[:,2])
                steps=[c,st.step('plot',src,C=st.ref(c),S='c0.18c',W='0.18p,55/65/82',**base),st.step('colorbar',C=st.ref(c),**st.DEFAULTS['colorbar'])]
            elif mode=='line':steps=[st.step('plot',src,W='1.1p,24/108/148',**base)]
            else:steps=[st.step('plot',src,S='c0.17c',G='12/127/139',W='0.25p,white',**base)]
    d=st.new(p.stem,*steps,selected=1 if mode=='color' else 0)
    opts=dict(mode=mode,columns=mapping,geo=geo)
    return finish(d,report(p,'table',f'{MODES[mode]}  ·  {len(values)} 条记录',notes,columns=cols,preview=rows[:8],options=opts),cache)

ALIASES={'set':'gmtset','get':'gmtget','math':'gmtmath','info':'gmtinfo','convert':'gmtconvert','select':'gmtselect',
         'psxy':'plot','psxyz':'plot3d','psbasemap':'basemap','pscoast':'coast','pstext':'text','psscale':'colorbar',
         'pscontour':'contour','pshistogram':'histogram','pslegend':'legend','psimage':'image','psmeca':'meca',
         'pscoupe':'coupe','psvelo':'velo','pspolar':'polar','psrose':'rose','psclip':'clip','pswiggle':'wiggle'}
VAR=re.compile(r'\$\{(\w+)\}|\$(\w+)|%([A-Za-z_]\w*)%')

def looks_script(text):
    return bool(re.search(r'(?im)^\s*@?(?:gmt(?:\.exe)?\s+\w+|(?:psxy|pscoast|psbasemap|grdimage|basemap|plot|coast|grdcontour|makecpt|grdcut|grdview|grdmath|grdtrack|meca)\s+[^\n]*-[A-Za-z])',text))

def commands(text):
    """Parse a literal, line-oriented subset. Never pass text to a command interpreter."""
    lines=iter(enumerate(text.splitlines(),1));variables={}
    def expand(value):
        def replace(m):
            key=next(s for s in m.groups() if s)
            if key not in variables:raise ValueError('找不到变量 '+key+'，请将其改为具体值。')
            return variables[key]
        return VAR.sub(replace,value)
    for num,line in lines:
        try:
            line=line.strip()
            if not line or line.startswith(('#','::')) or line.lower().startswith('rem '):continue
            if line.lower() in ('@echo off','echo off','set -e','set -eu','setlocal','endlocal','pause','exit 0'):continue
            while line.endswith(('\\','^','`')):
                line=line[:-1].rstrip()+' '+next(lines,(0,''))[1].strip()
            if '$(' in line or '`' in line:raise ValueError('不执行命令替换，请先提供具体值。')
            assignment=re.fullmatch(r'(?i)(?:(?:set|export)\s+)?\$?([A-Za-z_]\w*)\s*=\s*(.+)',line)
            if assignment:
                variables[assignment[1]]=expand(assignment[2].strip().strip('"').strip("'"))
                continue
            line=re.sub(r'\s+#\s.*$','',line)
            line=re.sub(r'(?<![<>])\s*(>>|>|<<|<)\s*(?=[^<>\s])',r' \1 ',line)
            tokens=[expand(t) for t in st.split(line)]
            if not tokens:continue
            data=None
            if tokens[0].lower()=='echo' and '|' in tokens:
                idx=tokens.index('|')
                data=' '.join(tokens[1:idx]);tokens=tokens[idx+1:]
            if tokens and tokens[0].lstrip('@').lower() in ('gmt','gmt.exe'):tokens.pop(0)
            if not tokens:raise ValueError('缺少 GMT 模块。')
            original=tokens.pop(0)
            m=ALIASES.get(original,original)
            if m not in st.MODULES:raise ValueError('不能解析 '+original+'。只导入 GMT 命令，不执行脚本控制语句。')
            if '<<' in tokens:
                idx=tokens.index('<<');end=tokens[idx+1]
                del tokens[idx:idx+2];chunk=[]
                for _,raw in lines:
                    if raw.strip()==end:break
                    chunk.append(raw)
                else:raise ValueError('没有找到数据段结束标记 '+end)
                data='\n'.join(chunk)
            if '<' in tokens:
                idx=tokens.index('<');fn=tokens[idx+1];del tokens[idx:idx+2];tokens.insert(0,fn)
            if any(t in ('|','&&','&','||',';') or t.endswith(';') for t in tokens):
                raise ValueError('一行只支持一条 GMT 命令。请预先处理管道和其他程序。')
            yield num,m,tokens,data,original
        except (ValueError,IndexError) as exc:
            raise ValueError(f'第 {num} 行　{exc}') from exc

def script(p,text,cache,companions=()):
    known={q.name:q for q in companions}
    commands_out=[];notes=[];outputs=set();missing=set()
    opened=False;closed=False;figure=False;dpi=150;session=False
    for num,m,t,data,orig in commands(text):
        if m=='begin':
            if opened or closed:raise ValueError('一个文件只支持一个 begin/end 会话，请将多幅独立会话分开。')
            opened=session=True
            match=next((re.fullmatch(r'E(\d+)',s) for s in t if re.fullmatch(r'E\d+',s)),None)
            if match and int(match[1]) in (96,120,150,200,300,600):dpi=int(match[1])
            notes.append('绘图会话转为程序管理，预览使用 PNG 和 PDF，原始输出路径不会被覆盖。')
            continue
        if m=='end':
            if not opened:raise ValueError(f'第 {num} 行　end 前缺少 begin。')
            closed=True;opened=False
            continue
        if closed:raise ValueError(f'第 {num} 行　暂不支持 end 之后的命令。')
        if m=='psconvert' and figure:
            notes.append('原脚本的 psconvert 转为本程序的 PNG 和 PDF 输出。');continue
        if orig!=m:notes.append(f'第 {num} 行　{orig} 转为 {m}。')
        if data is not None:
            t.insert(0,asset(cache,(data+'\n').encode(),'.txt'))
        def filename(token,required):
            if token in outputs or token.startswith('@'):return token
            path=Path(token)
            if path.name in known:return str(known[path.name])
            candidate=path if path.is_absolute() else p.parent/path
            if candidate.is_file():return str(candidate.resolve())
            if token.startswith('sample/') and (st.ROOT/token).is_file():return token
            if required:
                missing.add(str(candidate))
                return str(candidate)
            return token
        args=[];out=''
        if len(t)>1 and t[-2] in ('>','>>'):
            out=t[-1];append=t[-2]=='>>';t=t[:-2]
            if m in st.PLOTS and out.lower().endswith(('.ps','.eps')):
                out='';notes.append('已将经典模式的 PS 图层叠加转换为现代会话。')
            elif append:raise ValueError(f'第 {num} 行　只有经典 PS 绘图支持追加重定向。')
            elif not re.fullmatch(r'[a-zA-Z0-9_-][a-zA-Z0-9._-]*',out):
                raise ValueError(f'第 {num} 行　请为输出使用单独的英文文件名。')
        for v in t:
            if v in ('-K','-O','-P') and m in st.PLOTS and not (m in ('meca','coupe') and v=='-P'):
                # Only remove legacy layout switches for classic aliases.
                if orig.startswith('ps') or v in ('-K','-O') and m in ('grdimage','grdcontour'):continue
            if v in ('-R','-J') and figure and m in st.PLOTS:continue
            if v in ('-png','-pdf','-jpg','-eps','-svg','-ps') and m in st.PLOTS:
                if len(t)<2 or t[-2]!=v:raise ValueError('单行绘图的输出格式和文件名请放在命令末尾。')
                notes.append('单行绘图转为程序管理的绘图会话。');break
            if v.startswith('-G') and m in st.GRIDS:
                name=v[2:]
                if not re.fullmatch(r'[a-zA-Z0-9_.-]+',name) or name in ('.','..'):raise ValueError(f'第 {num} 行　输出网格名只允许工作目录内的文件名。')
                outputs.add(name)
            elif v.startswith(('-C','-I','-G')) and len(v)>2 and (v[2:] in outputs or Path(v[2:]).suffix.lower() in GRIDS|{'.cpt'}):
                v=v[:2]+filename(v[2:],True)
            elif not v.startswith('-') and m not in ('gmtset','gmtget','gmtmath','grdmath','inset','subplot','figure'):
                filepos=any(st.positional_key(f).endswith('_path') for f in st.MODULES[m]['positionals'])
                if filepos:v=filename(v,True)
            args.append(v)
        if out:outputs.add(out)
        if m in st.PLOTS:figure=True
        commands_out.append(shlex.join(['gmt',m,*args])+(' > '+out if out else ''))
    if opened:raise ValueError('绘图会话缺少 gmt end。')
    if not commands_out:raise ValueError('未找到可导入的 GMT 绘图或数据命令。')
    d=st.recompile(st.new(p.stem),'\n'.join(commands_out));d['dpi']=dpi
    if session and d['steps'][0]['module'] in ('gmtset','subplot','inset','figure'):
        d['steps'].insert(0,st.step('begin'));d['steps'].append(st.step('end'))
    if missing:notes+=['缺少输入文件，请在积木内重新选择，或与脚本同时拖入。']+sorted(missing)
    if st.risk(d):notes.append('包含高级参数或需要手动确认的模块。核对代码后按运行。')
    if not notes:notes.append('保留输入路径和参数，并按原文件顺序生成积木。')
    info=report(p,'script',f'GMT 脚本  ·  {len(d["steps"])} 块积木',list(dict.fromkeys(notes)),missing=sorted(missing),original=text[:120000])
    return finish(d,info,cache)

def load_one(p,cache,options=None,companions=()):
    p=Path(p).resolve();suffix=p.suffix.lower()
    if not p.is_file():raise ValueError('文件不存在  '+str(p))
    options=options or {}
    if suffix in GRIDS and suffix not in PICTURES:return read_grid(p,cache)
    if suffix in PICTURES:
        from figure_reader import analyse
        return analyse(p,cache,options)
    if suffix=='.xlsx':return table(p,None,cache,options)
    text=decode(p)
    if suffix in SCRIPTS or looks_script(text):return script(p,text,cache,companions)
    return table(p,text,cache,options)

def load(paths,cache,options=None):
    paths=[Path(p).resolve() for p in paths]
    if not paths:raise ValueError('请选择文件。')
    scripts=[p for p in paths if p.suffix.lower() in SCRIPTS or (p.suffix.lower()=='.gmt' and looks_script(decode(p)))]
    if not scripts and len(paths)>1:
        scripts=[p for p in paths if p.suffix.lower()=='.txt' and looks_script(decode(p))]
    if len(scripts)>1:raise ValueError('请一次导入一个 GMT 脚本，可以同时选中它的数据文件。')
    if scripts:return load_one(scripts[0],cache,options,[p for p in paths if p!=scripts[0]])
    if len(paths)==1:return load_one(paths[0],cache,options)
    if len(paths)>16:raise ValueError('一次最多合并 16 个图层。')
    if any(p.suffix.lower() in PICTURES for p in paths):raise ValueError('图件分析请一次拖入一张图片。')
    paths.sort(key=lambda q:q.suffix.lower() not in GRIDS)
    docs=[load_one(p,cache) for p in paths]
    layers=[];notes=[];assets=[];geo=set();regions=[]
    for d in docs:
        info=d['inbound'];mode=info.get('options',{}).get('mode')
        if info['kind']=='grid' and not layers:
            geo.add(info['geo']);regions.append(info['region']);layers=d['steps'][:];continue
        if mode not in ('points','line','meca','color'):raise ValueError('多文件可组合一张网格和多张点线表。请单独导入其他类型。')
        geo.add(info['options']['geo'])
        layers.extend(d['steps']);assets+=info['assets']
        notes.append(Path(info['path']).name+'  '+info['summary'])
    if len(geo)>1:raise ValueError('地理坐标与直角坐标混用。请为地理数据加 lon、lat 表头，统一后再叠加。')
    if sum(s['module']=='colorbar' for s in layers)>1:
        raise ValueError('不同色带的多个色标可能重叠。请单独导入着色数据，或只保留 XY 两列叠加。')
    for s in layers:
        v=s['values']
        if '-R' in v:regions.append(list(map(float,v.pop('-R').split('/'))))
        if s['module'] in ('plot','meca'):
            v.pop('-J',None);v.pop('-B',None)
    if layers[0]['module']!='grdimage':
        a,b,c,e=zip(*regions)
        r=min(a),max(b),min(c),max(e)
        layers.insert(0,st.step('basemap',R=series(r),J=projection(r,geo.pop()),B='af'))
    else:notes.append('以网格范围为准，范围以外的记录不显示。')
    return finish(st.new(paths[0].stem+' 等图层',*layers),report(paths[0],'layers',f'叠加 {len(paths)} 个文件',notes),cache)
