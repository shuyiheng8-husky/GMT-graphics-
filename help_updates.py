"""经 GMT 6.7 语法核查的补充说明。界面和离线手册都使用同一份数据。"""
UPDATES = {
    "surface:T": dict(
        zh="张力控制散点间的曲面形状。0 取最小曲率，可能在点间过冲。增大张力通常能减小过冲。1 为调和样条。先比较控制点之间的剖面，再决定取值。",
        fill="填 0.35 同时设置边界和内部。只调内部填 i0.35，只调边界填 b0.35。",
        range="闭区间 0 到 1", unit="无量纲", unset="默认 0，使用最小曲率。",
        example="gmt surface xyz.txt -R148/162/14/26 -I10m -T0.35 -Gsurface.nc",
        errors="不要写 35%。提高张力不增加观测密度，也不保证真实地形更准确。"),
    "makecpt:T": dict(
        zh="设置颜色对应的数值区间。步长越小，区间分得越细。高于上界用前景色，低于下界用背景色。",
        fill="填起点/终点/步长。例 −8000 到 0 米，每 500 米一级，输入 -8000/0/500。",
        unit="与着色数据一致，水深可用米，重力异常可用 mGal。",
        example="gmt makecpt -Cturbo -T-8000/0/500 > depth.cpt",
        errors="负高程数据不要写成正水深范围。数值两端颠倒时先检查符号。"),
    "grdtrack:G": dict(
        zh="逐行读取采样点坐标，按网格的先后次序在原表右侧追加采样列。交换两张网格，两个结果列也交换。",
        fill="每个 -G 对应一张网格。界面选择文件或连接上游，按目标列顺序排列。",
        unit="各列沿用各自网格的单位", unset="必须至少提供一张网格。",
        example="gmt grdtrack points.txt -Gdepth.nc -Ggravity.nc > samples.txt",
        errors="先核对坐标系和覆盖范围。默认可能跳过界外点，不能直接把结果按行号拼回原表。"),
    "grdimage:I": dict(
        zh="用强度调整地形明暗。正值提亮，负值压暗。原始网格值不变。",
        fill="接入 grdgradient 生成的归一化强度网格，或填 +d 自动计算。",
        unit="归一化强度无量纲", unset="省略时不添加此项光照。",
        example="gmt grdimage depth.nc -JM12c -Cgeo -Ishade.nc -Baf -png relief",
        errors="底图网格接主输入，强度网格接阴影输入。两张网格应有一致的区域、间距与配准。"),
    "project:C": dict(zh="定义测线起点或投影中心，测线里程从这里算起。", fill="按经度/纬度输入，例如 150/20。", example="gmt project -C150/20 -E160/25 -G10 -Q > line.txt"),
    "surface:C": dict(zh="迭代时节点改变量小于收敛阈值后可以停止。减小阈值通常要多算几轮。", fill="填正数，例如 0.1。加 % 表示相对于去趋势后数据均方根的百分比。", example="gmt surface xyz.txt -R148/162/14/26 -I10m -C0.1 -Gfit.nc"),
    "coast:C": dict(zh="单独给湖泊或河流等内陆水体着色，不改变陆地高程。", fill="填颜色，例如 lightblue，或用 l/ 和 r/ 限定湖泊、河流。",example="gmt coast -R110/120/25/35 -JM12c -Ggray -Clightblue -Baf -png lakes"),
    "grdimage:C": dict(zh="把网格数值映射为颜色。更换色标会改变颜色，不会重算高程。", fill="填内置名称 turbo，或选择已有的 .cpt 文件。",example="gmt grdimage depth.nc -JM12c -Cturbo -Baf -png map"),
    "grdcontour:C": dict(zh="控制在哪些数值上画等值线。间隔减半通常使线条更密。",fill="等间距时填正数，例如 1000。指定不等间距时可提供等值线文件。",example="gmt grdcontour depth.nc -JM12c -C1000 -Baf -png contours"),
}
