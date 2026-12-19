"""Check numerical integrity and corrections beyond the sample figures."""
import sys, tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import studio as st,ingest,numpy as np
checks=[]
def add(name,success,**meta):
    assert success,(name,meta)
    checks.append(dict(name=name,passed=bool(success),**meta));print(name,flush=True)
with tempfile.TemporaryDirectory() as t:
    folder=Path(t); cache=folder/'src'
    def src(name,txt):
        p=folder/name;p.write_text(txt,encoding='utf8');return p
    def load(p,opts=None):return ingest.load([p],cache,opts)
    p=src('incomplete.csv','x,y,z\n0,0,1\n1,0,2\n2,0,3\n0,1,4\n1,1,5\n')
    add('缺少一个坐标的三列网格保持为着色点',load(p)['inbound']['options']['mode']=='color')
    p=src('duplicate.xyz','0 1 2\n1 1 3\n1 0 8\n1 0 9')
    add('重复坐标不装入规则网格',load(p)['inbound']['options']['mode']=='color')
    try:load(p,{'mode':'grid'})
    except ValueError as e:add('手动选择不规则网格时阻止转换','等间距' in str(e))
    else:raise AssertionError()
    p=src('lines.dat','x y\n1 4\n2 5\n3 NaN\n4 7\n5 8\n>\n6 9\n7 11')
    info=load(p)['inbound']
    add('缺测和分段各断开一次',Path(info['assets'][0]).read_text().count('>')==2)
    p=src('precision.txt','0 1.0000000000000002\n1 0.1234567890123456')
    add('双精度数值归一化时无十进制截断',np.array_equal(np.loadtxt(load(p)['inbound']['assets'][0]),np.loadtxt(p)))
    p=src('s.csv','id,latitude,longitude,depth\n1,31,114,9\n2,30,113,7')
    a=load(p);add('识别数字编号并按经纬度重排',a['inbound']['options']['columns']==[2,1,3])
    before=p.read_bytes()
    d=load(p,dict(mode='points',columns=[3,1,None],geo=False))
    add('手动重选 X、Y 列不改动原文件',np.array_equal(np.loadtxt(d['inbound']['assets'][0]),[[9,31],[7,30]]) and p.read_bytes()==before)
    p=src('test.bat','@echo off\nset REG=0/3/0/4\ngmt begin test png\ngmt basemap -R%REG% -JX10c/7c -Bxa1 -Bya2 -BWSen\necho 1 2 | gmt plot -Sc0.2c -Gblue\ngmt end')
    d=load(p)
    r=st.run(d)
    add('Windows 变量、重复坐标轴选项和常量输入',r.ok and not st.risk(d) and '-BWSen' in r.code() and '-Bya2' in r.code())
    r.clean()
    p=src('test.gmt','gmt plot absent.xy -R0/10/0/10 -JX12c -Baf -Sc0.2c')
    add('识别到缺失外部文件',len(load(p)['inbound']['missing'])==1)
    other=folder/'other';other.mkdir();q=src('other/absent.xy','1 2\n3 4')
    d=ingest.load([p,q],cache)
    add('共同拖入同名数据文件后解除缺失提示',not d['inbound']['missing'] and str(q) in st.program(d))
    p=src('regular.xyz',''.join(f'{x} {y} {np.sin(x/6)*np.cos(y/6):.8f}\n' for x in range(51) for y in range(36)))
    d=load(p)
    d['steps'].append(st.step('grd2xyz',st.ref(d['steps'][0])))
    r=st.run(d)
    try:
        assert r.ok,r.error
        a=np.loadtxt(p,encoding='utf-8-sig');b=np.loadtxt(r.outputs['04_grd2xyz.txt'])
        def order(a):return a[np.lexsort((a[:,1],a[:,0]))]
        err=np.max(abs(order(a)-order(b)),axis=0)
        add('原始 XYZ 与 GMT 装网格再输出的 1836 个节点逐点比较',err[0]==err[1]==0 and err[2]<1e-6,max_absolute_error=err.tolist(),count=len(a))
    finally:r.clean()
    def picture(doc,name):
        r=st.run(doc)
        try:
            assert r.ok,r.error
            out=folder/name
            out.write_bytes(r.outputs['figure.png'].read_bytes())
            return out
        finally:r.clean()
    p=picture(load(p),'grid.png')
    d=load(p,dict(region=[0,50,0,35],scale=[-1,1]))
    a=np.loadtxt(d['inbound']['assets'][0])
    x,y,z=a.T;mask=np.isfinite(z)
    diff=abs(z[mask]-np.sin(x[mask]/6)*np.cos(y[mask]/6))
    add('单张渐变色标合成图校准后与已知函数比较',mask.mean()>.8 and diff.mean()<.10,mean_absolute_error=float(diff.mean()),valid_fraction=float(mask.mean()))
    table=src('points.xy','115 24\n116 30\n119 29\n')
    pts=st.new('points',st.step('plot',str(table),R='110/120/20/34',J='X14c/8c',B='af',S='c0.24c',G='red'))
    info=load(picture(pts,'scatter.png'))['inbound']
    add('合成散点图按色块提取三个中心',len(np.loadtxt(info['assets'][0]))==3)
    p=folder/'scatter.png'
    try:load(p,dict(region=[1,1,0,1]))
    except ValueError as e:add('拒绝零跨度的图像校准','范围' in str(e))
    else:raise AssertionError()
(st.ROOT/'work').mkdir(exist_ok=True)
st.save_json(st.ROOT/'work/additional.json',checks)
