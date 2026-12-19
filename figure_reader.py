"""Read-only figure diagnostics. Pixel estimates are never treated as observations."""
from __future__ import annotations
from pathlib import Path
import json, hashlib, math, io
import numpy as np
from PIL import Image, ImageOps
import studio as st
from ingest import asset, finish, report, series, number, read_grid

def matching_project(p):
    manifest=p.parent/'manifest.json'
    project=p.parent/'project.gmtstudio.json'
    if not manifest.is_file() or not project.is_file():return None
    try:
        files=json.loads(manifest.read_text(encoding='utf8'))['files']
        for file in (p,project):
            with file.open('rb') as f:
                if files[file.name]!=hashlib.file_digest(f,'sha256').hexdigest():return None
        d=st.read_project(project)
        d['inbound']=report(p,'recipe','找到匹配的工程  ·  已恢复积木',
            ['图件与工程的 SHA-256 均与同目录 manifest.json 匹配。','已读取工程记录的参数。原始外部数据仍须可访问，请核对来源后运行。'],
            pipeline=[s['module'] for s in d['steps']],assets=d.get('inbound',{}).get('assets',[]))
        return d
    except (OSError,ValueError,KeyError,TypeError):return None

def detect_frame(a):
    # Look for long dark axis lines; a two-sided frame is enough for a profile.
    h,w=a.shape[:2]
    gray=a.mean(axis=2)
    dark=(gray<106)&(np.ptp(a,axis=2)<42)
    def pair(strength):
        size=len(strength)
        high=np.where(strength>.31)[0]
        if not len(high):return None,None
        return int(high[0]),int(high[-1])
    l,r=pair(dark.mean(axis=0));t,b=pair(dark.mean(axis=1))
    if l is not None and t is not None:
        # Exclude a separate legend frame that extends beyond the main axes.
        for axis,strength in ((0,dark.mean(axis=1)),(1,dark.mean(axis=0))):
            lines=np.flatnonzero(strength>.31)
            groups=np.split(lines,np.flatnonzero(np.diff(lines)>1)+1)
            if len(groups)>2:
                def extent(group):
                    line=dark[group,:] if axis==0 else dark[:,group].T
                    pos=np.where(line.any(axis=0))[0]
                    return int(np.ptp(pos)) if len(pos) else 0
                largest=max(extent(g) for g in groups)
                long=[g for g in groups if extent(g)>.91*largest]
                if len(long)>=2:
                    if axis==0:t,b=int(long[0][-1]),int(long[-1][0])
                    else:l,r=int(long[0][-1]),int(long[-1][0])
        if r-l<.28*w:
            peaks=np.where(dark[b])[0]
            if len(peaks):r=int(peaks.max())
        if b-t<.25*h:
            peaks=np.where(dark[:,l])[0]
            if len(peaks):t=int(peaks.min())
        if r-l>.28*w and b-t>.25*h:return [l,t,r,b],True
    occupied=gray<232
    xx=np.where(occupied.mean(axis=0)>.09)[0];yy=np.where(occupied.mean(axis=1)>.09)[0]
    if len(xx) and len(yy) and np.ptp(xx)>.33*w and np.ptp(yy)>.25*h:
        return list(map(int,[xx[0],yy[0],xx[-1],yy[-1]])),False
    return [0,0,w-1,h-1],False

def bar_pixels(a,rect):
    """Find a long, thin connected strip outside the axes with a smooth colour gradient."""
    l,t,r,b=rect
    best=None;score=0
    for side,band,scale in [('下方',a[b+3:],r-l),('上方',a[:max(0,t-3)],r-l),
                            ('右侧',a[::-1,r+3:].transpose(1,0,2),b-t),
                            ('左侧',a[::-1,:max(l-3,0)].transpose(1,0,2),b-t)]:
        if not band.size:continue
        for i in range(1,len(band)-1,2):
            row=band[i]
            present=np.where(row.min(axis=1)<235)[0]
            if not len(present):continue
            pieces=np.split(present,np.where(np.diff(present)>max(5,.018*scale))[0]+1)
            span=max(pieces,key=len)
            if len(span)<.3*scale:continue
            start=int(span[0]);end=int(span[-1])
            if end-start<35:continue
            samples=np.linspace(start+3,end-3,64).astype(int)
            colors=row[samples].astype(float)
            if np.max(np.ptp(colors,axis=0))<55:continue
            variation=np.abs(np.diff(colors,axis=0)).mean()
            stable=np.abs(band[i-1:i+2,samples].astype(float)-colors).mean()
            n=len(np.unique(colors.astype(int)//12,axis=0))
            if n<6 or variation>22 or stable>14:continue
            rank=n*(end-start)/(1+stable)
            if rank>score:score=rank;best=(side,colors)
    return best

def colorname(rgb):
    return '/'.join(str(int(round(v))) for v in rgb)

def points(mask):
    # 8-connected components, deliberately bounded to sparse foreground masks.
    h,w=mask.shape
    alive=set(np.flatnonzero(mask).tolist())
    out=[]
    for _ in range(15000):
        if not alive:break
        todo=[alive.pop()];xx=[];yy=[]
        while todo:
            pos=todo.pop();y,x=divmod(pos,w)
            xx.append(x);yy.append(y)
            for u in (-1,0,1):
                for v in (-1,0,1):
                    dst=pos+u*w+v
                    if 0<=x+v<w and dst in alive:alive.remove(dst);todo.append(dst)
        dx=max(xx)-min(xx)+1;dy=max(yy)-min(yy)+1
        if len(xx)>=5 and max(dx,dy)<.16*max(w,h) and .32<dx/dy<3.2:
            out.append((float(np.mean(xx)),float(np.mean(yy)),(dx+dy)*.5))
    return sorted(out)

def traces(a,rect):
    l,t,r,b=rect
    pad=max(2,round(min(r-l,b-t)*.008))
    view=a[t+pad:b-pad+1,l+pad:r-pad+1].astype(float)
    h,w=view.shape[:2]
    if min(w,h)<12:return []
    mx=view.max(axis=2);mn=view.min(axis=2)
    color=(mx-mn>36)&(mx>75)
    if color.mean()>.26 or (mx<171).mean()>.35:return []
    groups=[]
    if color.sum()>=10:
        rr,gg,bb=view.transpose(2,0,1)
        hues=np.arctan2((gg-bb)*1.732,2*rr-gg-bb)
        for _ in range(5):
            if color.sum()<12:break
            hist,edges=np.histogram(hues[color],bins=36,range=(-math.pi,math.pi))
            angle=edges[hist.argmax()]+math.pi/36
            mask=color&(np.cos(hues-angle)>.917)
            groups.append(mask);color=color&~mask
    else:
        mask=mx<115
        mask[:,mask.mean(0)>.6]=False
        mask[mask.mean(1)>.65]=False
        groups.append(mask)
    result=[]
    for mask in groups:
        if mask.sum()<10 or mask.sum()>180000:continue
        x=np.where(mask.any(axis=0))[0]
        if len(x)<2:continue
        rgb=np.median(view[mask],axis=0)
        spans=[np.flatnonzero(mask[:,i]) for i in x]
        height=np.array([int(a[-1]-a[0]+1) for a in spans])
        thick=float(np.percentile([len(a) for a in spans],10))
        if len(x)>.48*w and np.median(height)<.12*h and np.percentile(height,85)<.3*h:
            pts=[(int(u),float(np.median(col))) for u,col in zip(x,spans)]
            mode='line'
            if thick>h*.09:continue
        else:
            centers=points(mask)
            if len(centers)<2:continue
            pts=[(x,y) for x,y,r in centers]
            thick=float(np.median([r for x,y,r in centers]));mode='points'
        result.append((mode,colorname(rgb),thick,[(x+pad,y+pad) for x,y in pts]))
    return result

def approximate_grid(a,rect,colors,region,scale,j,cache,notes):
    l,t,r,b=rect
    width=min(360,r-l-1);height=min(300,b-t-1)
    v=a[np.linspace(t+1,b-1,height).astype(int)[:,None],np.linspace(l+1,r-1,width).astype(int)]
    values=[];err=[]
    for chunk in np.array_split(v.reshape((-1,3)).astype(np.float32),32):
        dist=((chunk[:,None,:]-colors[None,:,:])**2).sum(axis=-1)
        values.extend(dist.argmin(axis=1));err.extend(np.sqrt(dist.min(axis=1)))
    z=np.array(values,dtype=float)/(len(colors)-1)
    z=scale[0]+z*(scale[1]-scale[0])
    # Keep pixels unlike the legend (lines, labels, deep shadows) as no data.
    z[np.array(err)>65]=np.nan
    if not np.any(np.isfinite(z)):raise ValueError('图面与色标颜色不匹配，请选择原图配准。')
    x0,x1,y0,y1=region
    x,y=np.meshgrid(np.linspace(x0,x1,width),np.linspace(y1,y0,height))
    buf=io.StringIO()
    np.savetxt(buf,np.column_stack([x.ravel(),y.ravel(),z]),fmt='%.13g')
    data=asset(cache,buf.getvalue().encode(),'.xyz')
    cuts=np.linspace(*scale,len(colors)+1)
    cpt=''.join(f'{number(cuts[i])} {colorname(c)} {number(cuts[i+1])} {colorname(c)}\n' for i,c in enumerate(colors))
    palette=asset(cache,(cpt+'N 245/245/245\n').encode(),'.cpt')
    notes.extend([f'从色标提取 {len(colors)} 级颜色，生成 {width} × {height} 的估计网格。',
                  f'有 {100*np.isnan(z).mean():.1f}% 的像素与色标差异过大，已标为缺测。阴影、注记和重复颜色都会影响估计。'])
    g=st.step('xyz2grd',data,I=series([(x1-x0)/(width-1),(y1-y0)/(height-1)]),R=series(region))
    return [g,st.step('grdimage',st.ref(g),J=j,C=palette,B='af'),st.step('colorbar',C=palette,D='JBC+o0/0.85c+h',B='af+lEstimated')]

def analyse(p,cache,options):
    if not options.get('method'):
        saved=matching_project(p)
        if saved:return saved
    with Image.open(p) as im:
        if im.width*im.height>55000000 or min(im.size)<24:raise ValueError('图件尺寸需至少 24 像素，且不超过 5500 万像素。')
        if p.suffix.lower() in {'.tiff','.tif'} and (len(im.getbands())==1 and (im.mode not in ('1','L') or 34735 in im.tag_v2)):
            return read_grid(p,cache)
        im=ImageOps.exif_transpose(im)
        native=im.size
        im.thumbnail((1500,1200),Image.Resampling.LANCZOS)
        rgba=im.convert('RGBA');white=Image.new('RGB',im.size,'white');white.paste(rgba,mask=rgba.getchannel('A'))
    a=np.array(white)
    frame,found=detect_frame(a)
    w,h=native
    fx,fy=(w-1)/(white.width-1),(h-1)/(white.height-1)
    box=options.get('box') or [round(v*s) for v,s in zip(frame,(fx,fy,fx,fy))]
    if len(box)!=4 or not(0<=box[0]<box[2]<w and 0<=box[1]<box[3]<h):raise ValueError('请核对图框像素坐标，原点为左上角。')
    rect=[round(v/s) for v,s in zip(box,(fx,fy,fx,fy))]
    l,t,r,b=rect
    if min(r-l,b-t)<15:raise ValueError('图框过小，无法识别。')
    bar=bar_pixels(a,rect)
    curves=traces(a,rect)
    mode=options.get('method','auto')
    if mode=='auto':mode='palette' if bar and not curves else 'trace' if curves else 'reference'
    region=options.get('region',[0.,1.,0.,1.]);scale=options.get('scale',[0.,1.])
    if len(region)!=4 or len(scale)!=2 or not all(map(math.isfinite,[*region,*scale])) or not (region[1]>region[0] and region[3]>region[2] and scale[1]>scale[0]):
        raise ValueError('范围必须为有限数，右界大于左界、上界大于下界、色标最大值大于最小值。')
    aspect=(b-t)/(r-l)
    cw=min(15,16/aspect);ch=cw*aspect
    j=f'X{cw:.4f}c/{ch:.4f}c'
    notes=[f'图像 {w} × {h} 像素。'+('检测到轴线。' if found else '未识别到完整轴线，请核对图框。'),
           '原始脚本、单位、投影及观测值无法由像素唯一确定。以下为线性坐标下的估计，可修改图框与数值范围。',
           '横纵轴范围  '+series(region)+'。默认 0 至 1 为相对位置。']
    if bar:notes.append(f'发现疑似{bar[0]}色标，按由左向右或由下向上映射。色标值范围  '+series(scale))
    notes.append('估计结果仅用于复绘与核对，不能代替原始观测。')
    if mode=='trace':
        if not curves:raise ValueError('未提取到可靠的轨迹，请调整图框或使用原图配准。')
        steps=[st.step('basemap',J=j,B='af',R=series(region))]
        for kind,rgb,thick,pixels in curves:
            arr=[]
            for x,y in pixels:
                xx=region[0]+(region[1]-region[0])*x/(r-l)
                yy=region[3]-(region[3]-region[2])*y/(b-t)
                if kind=='line' and arr and x-prev>max(6,.02*(r-l)):arr.append('>')
                arr.append(number(xx)+'\t'+number(yy));prev=x
            f=asset(cache,('\n'.join(arr)+'\n').encode(),'.txt')
            if kind=='line':
                pen=max(.25,min(4,thick*28.346*cw/(r-l)))
                s=st.step('plot',f,W=f'{pen:.2f}p,{rgb}')
            else:s=st.step('plot',f,G=rgb,S=f'c{max(.04,min(.9,thick*cw/(r-l))):.3f}c')
            steps.append(s)
            notes.append(('曲线' if kind=='line' else '散点')+f'  RGB {rgb}  ·  提取 {len(pixels)} 个位置。')
        summary=f'图件估计  ·  {len(curves)} 组点线  ·  请核对坐标'
    elif mode=='palette':
        if not bar:raise ValueError('未找到独立的渐变色标，请确认图框不包含色标。')
        steps=approximate_grid(a,rect,bar[1],region,scale,j,cache,notes)
        summary='色标反查  ·  估计网格，非原始观测'
    else:
        buf=io.BytesIO();white.crop((l,t,r+1,b+1)).save(buf,format='PNG')
        f=asset(cache,buf.getvalue(),'.png')
        steps=[st.step('image',f,D=f'x0/0+w{cw:.4f}c/{ch:.4f}c+jBL'),st.step('basemap',R=series(region),J=j,B='af')]
        notes.append('保留原始图框内的像素作为参考图层，添加可编辑坐标轴。图内地物没有被还原成矢量数据。')
        summary='参考图层  ·  请设置图框与范围'
    opts=dict(method=mode,box=box,region=region,scale=scale)
    return finish(st.new(p.stem+' · 估计复绘',*steps),report(p,'image',summary,notes,options=opts,size=list(native),hasbar=bool(bar)),cache)
