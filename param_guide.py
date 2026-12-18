"""GMT 6.7.0 选项说明与可选起始值。只按模块或匹配到的原始语义套用。"""
import re


def enrich(params):
    def guide(entry, title, effect, hint, picks, fill, unit, limits, unset, link, caution, **extra):
        entry.update(title=title, zh=effect, hint=hint, picks=picks, fill=fill,
                     unit=unit, range=limits, unset=unset, depends=link, errors=caution, **extra)
        entry["example"] = "  /  ".join(f"{label}  -{flag}{value}" for label, value in picks) or f"-{flag}"

    for key, e in params.items():
        module, flag = key.split(":", 1)
        orig = e["orig"]
        plot_shift = params.get(module + ":X", {}).get("orig", "").startswith("Shift origin")
        if flag in ("X", "Y") and (plot_shift or module == "subplot"):
            axis, pos, neg, dim = ("水平", "右", "左", "x") if flag == "X" else ("垂直", "上", "下", "y")
            guide(e, axis+"移动图层", f"正值向{pos}，负值向{neg}。移动图纸上的绘图原点，数据坐标不变。",
                  "纸面距离，如 0.5c", [(f"向{pos} 5 mm", "0.5c"), (f"向{neg} 5 mm", "-0.5c")],
                  f"填带正负号的距离。0.5c 向{pos}移半厘米，a0.5c 只临时移动本次绘图。默认 r 为相对移动，后续图层沿用新原点。",
                  "c 为厘米，i 为英寸，p 为磅。省略单位时按 PROJ_LENGTH_UNIT。",
                  "可正、可负。现代模式使用 r 或 a，需保证内容落在页面内。",
                  "叠加同一底图时通常省略，沿用当前绘图原点。",
                  "与另一轴的偏移可独立使用。绘制同一地区的多层数据时保持原点一致。",
                  "图层错位时先检查偏移量。经纬度范围要在 -R 中修改。",
                  syntax=f"-{flag}[a|r]<{dim}shift>",
                  orig=params["meca:X"]["orig"], check="shift")
        elif flag == "c" and orig.startswith("Move to next subplot"):
            guide(e,"子图位置","在多面板图中切换绘图区。行、列从 0 开始计数。","行,列 或面板序号",
                  [("下一幅",""),("左上","0,0"),("首行第 2 幅","0,1")],
                  "选“下一幅”只写 -c，或填行号,列号。例如 1,0 为第二行第一列。也可直接填面板序号。",
                  "无单位","非负整数，不能超出已创建的行列数。","不主动切换面板，继续使用当前面板。",
                  "只在 subplot begin 与 subplot end 之间使用。","往同一幅图叠加多个图层时不要逐层切换面板。",check="panel")
        elif flag == "p" and orig.startswith("Select a 3-D pseudo"):
            guide(e,"观察方向","仰角越低，画面越倾斜。单填一个角度只会平面旋转。","方位角/仰角",
                  [("西北斜视","315/35"),("俯视","180/90")],
                  "从正北顺时针量方位角，仰角从水平面向上量。315/35 从西北方向以 35° 仰角观察。可追加 /底面高度。",
                  "角度用度，底面高度与 z 数据同单位。","常用方位角 0–360°，仰角大于 0° 且不超过 90°。",
                  "常规二维视图，不施加透视变换。","三维底面高度配合 -Jz 或 -JZ。+w 指定固定数据点，+v 指定固定纸面位置。",
                  "底图与叠加层应保持相同视角。倾斜显示不会生成高程数据。")
        elif flag == "t" and orig.startswith("Set layer transparency"):
            guide(e,"图层透明度","0 完全不透明，100 完全透明。提高数值可透出下方底图。","透明度 0–100，不加 %",
                  [("微透","20"),("半透明","50"),("仅填充","40+f")],
                  "填 20 表示透明 20%，保留 80% 不透明度。40/0 让填充透明 40%，描边保持不透明。+f 只调填充，+s 只调描边。",
                  "百分数，直接填写数字。","每项均为 0 到 100，包含端点。",
                  "默认 0，图层不透明。","透明效果在 PDF 或经支持透明度的转换器导出的位图中查看。按记录读透明度仅适用于支持此功能的符号模块。",
                  "不要把透明度误作不透明度。100 会让整层看不见。",check="opacity")
        elif flag == "U" and orig.startswith("Plot GMT Unix"):
            guide(e,"出图时间戳","在图旁标记生成时间，可附加版本标签。正式制图时可关闭。","标签或位置修饰符",
                  [("显示时间",""),("加草稿标记","Draft")],
                  "选“显示时间”只写 -U。可填标签，+jBL 以左下为参考，+o 设置偏移，+t 用自定义文本替代时间。",
                  "偏移可用 c（厘米）、i（英寸）或 p（磅）。","常用参考点为 BL、BR、TL、TR。","不绘制时间戳。",
                  "+c 把当前命令作为标签，可能很长。","这是制图时间，不能代替发震时间或观测时间。")
        elif flag == "V" and (orig.startswith("Change the verbosity") or module=="gmtpmodeler"):
            guide(e,"运行日志","控制运行时显示的消息。排查读表或投影问题时可打开详细信息。","日志级别",
                  [("警告","w"),("详细信息","i"),("调试","d")],
                  "填 q 静默、e 只报错、w 警告、t 计时、i 信息、c 兼容提示或 d 调试。",
                  "无单位","选择一个小写字母。","使用 GMT_VERBOSE，通常为 w。",
                  "只改变运行日志的详细程度。","静默会隐藏诊断信息。首次运行建议保留警告。")
        elif flag=="B" and (orig.startswith("Frame settings") or module=="events"):
            guide(e,"坐标轴与网格","选择刻度、标注和网格线。叠图时通常只画一次边框。","如 af 或 afg",
                  [("自动刻度","af"),("加网格","afg")],
                  "a 为标注间隔，f 为短刻度，g 为网格。a2f1g2 每 2 个单位标注并画网格，每 1 个单位画短刻度。",
                  "与坐标轴一致，经纬度常用度。","间隔应为正数，省略数值时自动选择。",
                  "本层不额外请求坐标标注，已有底图的边框保留。","范围和投影会影响刻度的疏密。",
                  "多个图层反复画坐标轴会使线条变粗。")
        elif flag=="h" and orig.startswith("Input/output file"):
            guide(e,"表头行数","跳过开头的字段名或单位行，避免把它们读成观测值。","如 i1 跳过一行",
                  [("跳过 1 行","i1"),("跳过 2 行","i2")],
                  "i 后填输入表头行数，o 指定输出表头。输入首行为经度、纬度等字段名时填 i1。",
                  "行","非负整数。","通常直接读取数据，取决于 GMT 的表头设置。",
                  "文本表应按行数填写。二进制输入中的表头长度按字节处理。","首行已经是数据时不要选 i1，否则会丢掉首条记录。")
        elif flag=="i" and orig.startswith("Set alternate input"):
            guide(e,"输入列顺序","按指定顺序读列，列号从 0 开始。没有列出的数值列会被舍弃。","列号用英文逗号分隔",
                  [("交换前两列并保留其余 5 列","1,0,2:6")] if module=="meca" else [],
                  "0,1,2 只取前三列。1,0,2:6 对调前两列，并保留第 3 至第 7 列。+s 乘比例，+o 加偏移。",
                  "列号无单位，换算后要核对数据单位。","从 0 至最后一列编号。","按文件原顺序读入。",
                  "所选列须满足本模块的输入格式。","只写 1,0 会丢失深度、震级等后续数值。")
        elif flag=="d" and orig.startswith(("+c Append first column","On (i)nput")):
            guide(e,"缺测值标记","把文件约定的缺测码转换为 NaN，避免极端假值影响计算。","如 i-9999",
                  [],"若数据说明明确用 -9999 表示缺测，填 i-9999。+c2 表示从编号 2 的列开始处理。",
                  "同原始数据。","缺测码须与文件记录相符。","不额外替换指定的缺测码。",
                  "请按数据字典选择，不能根据最小值猜测。","负高程和负异常可能是真实观测值。")
        elif flag=="e" and orig.startswith("Only accept input data"):
            guide(e,"按文本筛选","只读包含指定文字的记录。加 ~ 可排除匹配行。","匹配文字或 /正则表达式/",
                  [],"填 EQ01 保留含 EQ01 的行，~EQ01 排除这些行，/EQ01/i 忽略大小写。",
                  "无单位","字符串或有效的正则表达式。","不按文字筛选。",
                  "用于包含文本的输入记录。","匹配作用于整条记录，EQ01 也可能命中 EQ010。")
        elif flag=="q" and orig.startswith(("Select input rows","Select input (-q")):
            guide(e,"输入行范围","只处理指定的记录，便于先用少量数据检查绘图。","如 i0:9",
                  [("前 10 条","i0:9")],"i0:9 读取编号 0 到 9 的记录。i~0:9 排除这些记录。+c 后加列号可按该列数值区间筛选。",
                  "按行筛选无单位，按列筛选沿用该列单位。","记录号从 0 开始，包含区间端点。",
                  "不按行号筛选。","多段数据可用 +s 每段重新计数。","正式导出前清除试绘用的行数限制。")
        elif module in ("meca", "coupe"):
            cross = module == "coupe"
            if flag=="T":
                suffix = "+p0.5p,black"
                guide(e,"节面显示","只画所选节面和外圆，不填象限。绘制矩张量时，节面叠加在张量图上。",
                      "0 双节面，1 或 2 单节面", [("双节面","0"),("节面 1","1"),("节面 2","2")],
                      f"填 0 同时显示两个节面。填 1 或 2 只画指定节面。单独设笔可填 0{suffix}，兼容旧写法 0/0.5p,black。",
                      "节面编号无单位，线宽 p 为磅。","节面编号只能是 0、1、2。",
                      "不启用时按正常方式画震源球。"+"单写 -T 则显示两个节面。",
                      "默认沿用 -W 的画笔。整层透明度由小写 -t 设置。",
                      "仅凭双力偶解无法判定哪个节面是真实断层面。没有独立约束时建议保留两个节面。",
                      check="mecaT", syntax="-T[<plane>][+p<pen>]")
            elif flag=="W":
                guide(e,"默认画笔","控制线宽、颜色和线型。符号密集时可用细线，放大单个机制解时可适当加粗。",
                      "线宽,颜色,线型",[("细线","0.25p,black"),("标准","0.5p,black"),("加粗","0.8p,black")],
                      "0.5p,black 为黑色实线。0.5p,gray40,- 为灰色虚线。需要保留默认线宽时可直接填颜色名。",
                      "p 为磅，1 磅约 0.353 毫米。","线宽非负。RGB 分量取 0–255。",
                      "使用 GMT 默认线宽和黑色。","-L 可以单设轮廓，-T 可单设节面笔。",
                      "过粗的线会遮盖小震源球内部细节。请按最终印刷尺寸核对。")
            elif flag=="S":
                guide(e,"机制解格式与尺寸","按输入表选择格式。走向、倾角、滑动角和震级组成的七列数据用 a。",
                      "格式与尺寸，如 a0.6c",[("七列","a0.6c"),("七列等大","a0.6c+m"),("GCMT","c0.6c")],
                      "a 的列顺序为 X、Y、深度、走向、倾角、滑动角、震级。例如 114 30 12 210 45 90 5.2。c 需要两组走向、倾角、滑动角，以及地震矩的尾数和指数（dyn·cm）。m、d、z 依次使用完整张量、最佳双力偶和偏张量，列为 X Y 深度 mrr mtt mff mrt mrf mtf 指数。x、y、t 使用主轴数据，p 使用两组走向和一个倾角等信息。",
                      "地理位置用度，深度通常用 km，角度用度。c 作尺寸后缀表示厘米。",
                      "a、c、d、m、p、t、x、y、z。倾角通常为 0–90°。",
                      "必须指定格式。省略尺寸时从必需列后的下一数值列读取。",
                      "a0.6c 以震级 5 为尺寸基准。+m 统一大小，+s 改参考震级，+l 按地震矩线性缩放。"+("剖面由 -A 定义。" if cross else "用 -A 移位时要核对后续坐标列。"),
                      "不能把矩张量分量直接按七列格式读取。同一组数据若用 +m，球的大小就不再表示震级。")
            elif flag=="A" and cross:
                guide(e,"剖面位置与宽度","给定测线后把附近的事件投影到剖面。带宽越大，纳入的远处事件越多。",
                      "如 a112/30/114/30+w10",[],
                      "a 后填起止经纬度，b 后填起点经纬度、走向和长度。c、d 用于笛卡尔坐标。+w10 取两侧各 10 km，+d 调整剖面倾角。",
                      "经纬度与倾角用度，长度、半宽和深度用 km。","起终点不能重合，半宽为正数。",
                      "必须定义剖面。默认垂直于水平面，未设半宽时不限制带宽。",
                      "+r 可从剖面推算范围，+z 调整深度范围，+c 只输出范围。",
                      "不要将走向与测线终点混填。深度向下增加时核对纵轴方向。")
            elif (flag=="A" and not cross) or (flag=="D" and cross):
                guide(e,"错开重叠符号","移动震源球并画引线，原始事件位置保持不变。",
                      "引线样式或偏移",[("读取新位置",""),("标出原点","+s0.08c")],
                      "在必需数据后、事件名之前提供两个新位置数值。+p 设置引线，+s 标出原位置，+g 设置标记填色。"+("新位置为剖面距离与深度，+c 表示提供经纬度。" if cross else "可用 +o0.4c/0.2c 指定纸面偏移。"),
                      "新位置沿用对应坐标单位，纸面偏移可用厘米。","位置必须落在可见绘图区内。",
                      "在原位置绘制。","先确认 -S 的数据格式和附加列。","记录中的标签不能代替两个数值坐标。")
            elif flag=="D":
                guide(e,"震源深度筛选","只绘制指定深度区间内的事件，原始目录保持不变。",
                      "最浅/最深，如 0/30",[("0–30 km","0/30"),("0–70 km","0/70")],
                      "目录第三列为千米时，填 0/30 可查看 0 到 30 km 的事件。",
                      "与第三列一致，示例按 km。","下限不大于上限。","不按深度筛选。",
                      "范围过滤作用于深度列，与 -C 的颜色范围不同。","若深度以米记录，30 km 应写成 30000。")
            elif flag=="C":
                guide(e,"按深度着色","用第三列震源深度查色带，为压缩象限着色。",
                      "深度色带文件",[],"连接上游 makecpt 输出，或选择按目录深度范围生成的 CPT 文件。",
                      "色带数值与第三列深度单位一致。","覆盖要区分的深度范围。","没有当前色带时按 -G 填色。",
                      "图中绘制色标时连接同一份 CPT。" if cross else "GMT 6.7.0 的 meca 会按深度筛选后的最小值和最大值重采样色带。让 makecpt 按实际深度上下界等分，再把同一份 CPT 连接到 colorbar。",
                      "地形高程与震源深度的正负方向可能相反。" if cross else "改变 -D 或更换目录后需重新核对色标。若 CPT 为 0–40 而事件仅有 12–35，直接显示原色标会误导读者。",
                      orig="Use CPT to assign colors based on depth-value in 3rd column.",syntax="-C<cpt>")
            elif flag in ("E","G"):
                comp=flag=="G"
                color="黑色" if comp else "白色"
                guide(e,("压缩" if comp else "膨胀")+"象限填色",
                      "调整压缩象限的颜色，与浅色膨胀象限区分。" if comp else "调整膨胀象限的颜色，与深色压缩象限区分。",
                      "颜色名或 R/G/B", [("黑色","black"),("深蓝","24/61/94")] if comp else [("白色","white"),("浅灰","235/235/235")],
                      "填颜色名、灰度值、R/G/B 或十六进制色值。","通道值无单位。","RGB 各分量 0–255。","默认"+color+"。",
                      "与另一象限保持明度对比。-C 可以按深度为压缩象限着色。","使用 -T 只画节面时普通双力偶不显示象限填色。")
            elif flag=="L":
                guide(e,"震源球轮廓","勾勒符号轮廓，浅色象限在浅色背景上也能辨认。","线宽,颜色",
                      [("细黑线","0.25p,black"),("黑色","0.5p,black")],"填 0.25p,black 加细黑色轮廓。","p 为磅。","线宽非负。",
                      "不额外指定轮廓画笔。","可覆盖 -W 的默认轮廓样式。","符号很小时过粗的描边会遮盖象限。")
            elif flag=="N" or (flag=="Q" and cross):
                border=flag=="N"
                guide(e,"允许越过图框" if border else "关闭剖面文件输出",
                      "保留图框外的符号，边缘处的震源球可能伸到页边。" if border else "只绘制剖面，不另存剖面信息文件。",
                      "",[("启用","")],"勾选启用，取消勾选恢复默认行为。","无单位。","开或关。",
                      "忽略图框外的符号。" if border else "按模块默认行为输出剖面信息。",
                      "范围仍由 -R 控制。" if border else "不改变输入的地震目录。","检查页边是否遮挡标注。" if border else "需要后续处理剖面文件时不要启用。",toggle=True)
            elif flag in ("H","I"):
                scale=flag=="H"
                guide(e,"整体缩放" if scale else "压缩象限明暗",
                      "同时缩放符号和线宽，便于适配版面。" if scale else "正值提亮、负值压暗压缩象限，不改变震源数据。",
                      "比例系数" if scale else "强度值",[("缩小","0.8"),("放大","1.2")] if scale else [("提亮","0.2"),("压暗","-0.2")],
                      "填固定数值。只写开关时需要从输入表读取相应附加列。","无量纲。","用正数，1 为原始大小。" if scale else "通常取 −1 到 1。",
                      "不额外缩放。" if scale else "不改变明暗。","-S 控制基本尺寸。" if scale else "配合 -C 或 -G。",
                      "各图层比较震级时保持相同尺度。" if scale else "明暗变化可能影响深度与颜色的对应关系。")
            elif flag=="F":
                guide(e,"主轴与标签","标出 P、T 轴的位置，或调整轴符号和标签背景。","指令和样式，如 a0.12c",
                      [("显示主轴","a0.12c")],"a 后接主轴符号尺寸。e、g 分别指定 T、P 轴填色，p、t 指定 P、T 轴轮廓，r 增加标签背景。",
                      "符号大小 c 为厘米，画笔 p 为磅。","尺寸为正值。","不额外绘制主轴标记。",
                      "轴标记用 -Fa 启用。","P、T 轴是机制解主轴，不能直接当作区域主应力方向。")
        elif key=="coast:D":
            guide(e,"海岸线分辨率","精度越高，小岛和岬角细节越多，绘制也越慢。","分辨率代码",
                  [("自动","a"),("区域图","i"),("局部细节","h")],
                  "a 按区域自动选择，c、l、i、h、f 对应从粗略到完整的五档岸线。+f 允许缺少所选数据库时退到低一级。",
                  "无单位。","选择一个小写字母。","现代模式自动选取，经典模式为 l。",
                  "-A 还能按面积筛除小岛。","全球图用完整分辨率可能明显变慢。")
        elif key=="gmtmath:T":
            guide(e,"自变量序列","为表达式提供 T 的采样位置。间隔越小，输出记录通常越多。","起点/终点/间隔",
                  [("0 至 10","0/10/1")],"填 0/10/1 生成 0 到 10 的整数序列，也可给出数列文件或逗号分隔的数值。",
                  "由自变量的含义决定。","等距序列的间隔不能为零。","有输入表时可从表列读取自变量。",
                  "配合逆波兰表达式中的 T 使用。","此处设置自变量，不控制色带。")
        elif flag=="x" and "OpenMP" in e["zh"]:
            guide(e,"并行线程数","限制本次计算使用的线程数，为其他程序保留处理能力。","线程数",
                  [("单线程","1"),("四线程","4")],"填正整数限制线程数。负数表示从可用线程数中扣除相应数量。",
                  "个","取值受机器和运行库限制。","沿用 GMT 构建和运行环境的线程设置。",
                  "仅对支持 OpenMP 的构建和并行计算步骤生效。","线程数越多并不一定越快。",orig="Limit the number of cores used in multi-threaded algorithms (OpenMP required).")
        if flag=="R" and orig.startswith("Specify the min/max coordinates"):
            guide(e,"数据或绘图范围","限制地图显示或网格计算的范围。先确认横轴和纵轴的坐标单位。","西/东/南/北",
                [("西太平洋示例","148/162/14/26"),("跨日期线示例","176/190/2/13")],
                "地理坐标按西、东、南、北填写。直角坐标按横轴最小/最大、纵轴最小/最大填写。+r 改为左下角和右上角两组坐标，顺序为 x1/y1/x2/y2。",
                "经纬度用度，直角坐标沿用数据单位。","常规四界要求西小于东、南小于北，地理纬度在 −90 到 90 度之间。",
                "同一成图会话可继承已有范围。独立计算网格时应明确指定四界或提供可读出范围的网格。",
                "网格的四界、间距和配准方式共同决定行列数。","跨 180° 时可用 176/190，不能直接把东界写成 −170 并假定程序识别方向。")
        elif flag=="J" and (module=="basemap" or orig.startswith("+dh Specifying")) and module not in ("grdcut","mapproject","grdproject"):
            guide(e,"地图投影与尺寸","投影决定图上形状、面积或距离的变形。大写代号通常按图宽，小写通常按比例尺。","代号与尺寸，如 M12c",
                [("墨卡托 12 cm","M12c"),("全球温克尔","R16c")],
                "区域地图可先试 M12c。全球图可试 R16c（温克尔三重投影）。普通直角坐标图用 X12c/8c。若需圆锥投影，在投影面板逐项填写中央经线和标准纬线。",
                "c 为厘米，i 为英寸，p 为磅。","图宽为正数。墨卡托投影不包含南北极。","已有图层时通常沿用该层投影。首层需指定适合研究区的投影。",
                "叠加图层要使用一致的范围和投影。","地理范围用 -R 设置。仅修改图宽不会提高观测精度。",syntax="-J代号[投影参数/]图宽")
        elif flag=="b" and orig.startswith("Select native binary table"):
            output=orig.startswith("Select native binary table output")
            both="-bo" in e["syntax"] and "-bi" in e["syntax"]
            direction="o" if output else "i"
            guide(e,"二进制表格"+("输出" if output else "输入"),"按指定列数和数据类型"+("写出" if output else "读取")+"二进制记录。普通文本文件请保持关闭。",
                  "方向、列数和类型，如 "+direction+"3d", [("三列双精度",direction+"3d"),("三列单精度",direction+"3f")],
                  ("i 表示读，o 表示写。" if both else direction+" 表示"+("输出。" if output else "输入。"))+"3d 表示连续三列双精度浮点数，3f 表示三列单精度。混合类型用逗号分组。",
                  "f 每值 4 字节，d 每值 8 字节。","列数为正整数，+b 指定大端，+l 指定小端。","按文本表格处理。","列数和数据类型必须匹配文件中每条记录的实际布局。",
                  "先用少量记录核对坐标和数值范围。字节序不符时也可能读出看似正常的数。")
        elif flag=="f" and orig.startswith("Indicate content of input/output columns"):
            guide(e,"表格列的坐标与时间类型","声明每列代表什么，影响地理距离和时间的解析。","如 g 或 i0x,1y,2T",
                 [("经纬度","g"),("输入第 3 列为时间","i2T")],
                 "以 i 限定输入，o 限定输出。列号从 0 起，x 表示经度，y 表示纬度，T 表示绝对时间。g 用于经度、纬度排列的地理坐标。",
                 "地理坐标用度，时间格式由 GMT 时间设置决定。","列号不能超过文件中实际列数减一。","采用当前模块和投影推断的列类型。","与 -i 选列和输入列顺序一起检查。",
                 "声明地理坐标不会把米换算成经纬度。投影坐标需要先做坐标转换。")
        elif flag=="o" and orig.startswith("Set alternate input output"):
            guide(e,"选择输出列","只写出选中的列，按填写顺序重新排列。","从 0 开始的列号",
                 [("前两列","0,1"),("前三列","0,1,2"),("交换前两列","1,0")],
                 "例如 0,1,3 保留第 1、2、4 列。0:2 表示第 1 至 3 列。需要保留行末文本时可追加 ,t。",
                 "列号没有单位。","非负整数，从 0 开始。","按模块原有顺序输出全部列。","将表传给下一个模块之前，核对新表的列数和物理量。",
                 "这里的列号针对模块计算结果。读取观测文件时选列使用 -i。")
        elif flag=="r" and orig.startswith("Set (g)ridline"):
            guide(e,"网格配准方式","网格线配准的首末节点在边界上，像元配准的节点在单元中心。","g 或 p",
                 [("网格线","g"),("像元中心","p")],
                 "填 g 让边界落在格点上，填 p 让边界落在像元边缘。只启用开关也表示像元配准。",
                 "与横纵坐标单位相同。","宽度 10、间距 1 时，网格线配准有 11 列，像元配准有 10 列。",
                 "新建网格一般采用网格线配准，读取已有网格时核对源文件。","与 -I 间距、-R 范围共同决定节点位置。","同一范围与间距下直接叠加不同配准的网格，可能产生半格偏移。")
        elif flag=="n" and orig.startswith("Specify a grid interpolation"):
            guide(e,"网格重采样方法","改变格点之间的估值方式。地质类别适合最近邻，连续高程可用双线性或双三次。","n、l、c 或 b",
                 [("最近邻","n"),("双线性","l"),("双三次","c")],
                 "n 取最近的值，l 按邻近四点线性加权，c 用双三次样条，b 用 B 样条。+c 把插值结果限制在输入极值内。",
                 "算法代号无单位。","+t 后的有效权重阈值在 0 到 1 之间。","默认双三次插值。","检查边界条件与缺测区附近的插值结果。","类别编号不能做均值插值。双三次插值可能产生超出原始极值的结果。")
        elif flag=="s" and orig.startswith("Suppress output of data records"):
            guide(e,"按缺测值筛选输出","按指定列中的 NaN 决定是否写出整行。","列号，可加 +a 或 +r",
                 [("跳过缺测高程","2"),("只看缺测行","2+r")],
                 "2 检查第三列。多列用逗号隔开，默认全部缺测才跳过，加 +a 则任意一列缺测就跳过。+r 反向筛选。",
                 "列号无单位。","输出列号从 0 开始。","保留全部记录。","用 -di 把输入文件约定的缺测码转换为 NaN 后再筛选。",
                 "删行会改变记录数量，与其他表逐行拼接前先核对索引。")
        elif flag=="g" and orig.startswith("Use data point separations"):
            guide(e,"按点距断开测线","相邻记录的间距超过阈值时开始新段，避免跨越采集空白连线。","如 d10k",
                 [("间隔超过 10 km","d10k"),("经度差超过 1°","x1")],
                 "d 后填两点距离，x 或 y 后填对应方向的坐标差。可先试正常测点间距的 3 倍，再检查断线位置。",
                 "地理距离可用 k 表示千米，x 和 y 沿用坐标单位。","阈值应为正数。","不按相邻点的距离主动分段。","按采集顺序排列记录，地理坐标需正确声明。","点距很不均匀时，统一阈值可能切断稀疏测段。")
        elif flag=="w" and orig.startswith("Wrap selected column"):
            guide(e,"周期折叠","把多个周期内的观测投到同一周期，便于比较日变化或季节变化。","周期类型，可追加列号",
                 [("日周期","d"),("年周期","y"),("角度周期","c360")],
                 "绝对时间按日折叠填 d，按年填 y。数值列填 c周期，例如 c360+c2 对第三列按 360 折叠。",
                 "自定义周期使用所选列原单位。","周期应大于零，列号从 0 开始。","保留原始值。","时间列应先声明为绝对时间。","折叠后不同日期的记录可能落在同一位置，保留原始时间列用于追溯。")
        elif key=="coast:N":
            guide(e,"政治边界","在海岸线底图上描绘国界或资料覆盖范围内的次级边界。","级别/线宽,颜色",
                  [("国界","1/0.5p,gray35"),("次级边界","2/0.25p,gray50")],
                  "1 画国界，2 画美洲部分国家的州省界，3 画海上边界，a 画全部。斜线后可设置画笔。",
                  "线宽用磅。","级别为 1、2、3 或 a。","不绘制政治边界。","依赖随 GMT 安装的边界数据。","2 不提供全球省界。正式发表地图前应核对研究区的边界数据来源。")
        elif key=="coast:A":
            guide(e,"最小要素面积","增大面积阈值会隐藏较小岛屿和湖泊，简化小比例尺地图。","面积，可追加层级",
                  [("不按面积筛选","0"),("至少 100 km²","100")],
                  "填 100 过滤面积不足 100 平方千米的要素。可在后面追加 /最低层级/最高层级。",
                  "面积用平方千米。","面积非负。","默认最小面积为 0。","同时受海岸线分辨率 -D 影响。","近岸和海岛研究先检查小岛是否被滤除。")
        elif key=="x2sys_list:F":
            guide(e,"交叉点输出字段","按顺序输出选定字段，影响下游测线平差能否识别测线名称。","如 cn",
                  [("平差输入","cn"),("位置与误差","xyc")],
                  "c 表示交叉误差，n 表示两条测线的名称，N 表示数字编号。给 x2sys_solve 求常数改正时填 cn。",
                  "误差单位与 -C 所选字段一致。","多个字段代号连续填写。","应显式指定下游所需的字段。","与交叉点文件中的观测量和校正模型对应。","Nc 会把编号放在前面，不能替代 cn。")
        if key=="mgd77manage:A":
            guide(e,"追加航次数据列","将一列观测量按原始记录顺序追加到 MGD77+ 航次副本。","a 后接单列文件路径",[],
                "数值列填 a 后紧跟文件路径。每行一个数，第一行对应航次第一条记录。-I 指定短名/名称/单位/d/1/0/说明。","单位由 -I 声明。",
                "按记录写入要求一个 .nc 航次、行数完全相同且每行一个有限数字。此路径支持未缩放的双精度列。",
                "不新增列。","程序在副本上用 NetCDF 运行库写入和读回核对。","相同行数不代表记录已对齐。写入前按时间和位置核对记录顺序。")
            e["example"]="-Aamagnetic.txt -Ianomaly/Anomaly/nT/d/1/0/observed"
        if key=="fzblender:S":
            guide(e,"断裂带定位依据","决定中心线由实测谷底、模型或人工描绘轨迹中的哪些结果确定。","如 d，仅用观测谷底",[("实测谷底","d")],
                "d 选实测谷底。b 表示混合模型，t 表示谷形模型，u 表示人工描绘轨迹。先检查分析表中对应位置是否有效。","权重无量纲。",
                "仅使用实测谷底时，可用 -Fg100 沿线进行宽度 100 km 的高斯滤波。","由 GMT 使用默认的轨迹组合。",
                "实测振幅或宽度全部不可用时，单段 -Sd 改用 filter1d 平滑位置，无法估计的宽度、权重和两翼保留 NaN。",
                "缺测段两侧都可能参与滤波。不要把跨缺口轨迹当作新观测。")
        if key in START:
            e["title"],e["hint"],e["picks"]=START[key]
        if key=="meca:d":
            e.update(orig="Replace any <nodata> values in input data with NaN. +c Append first column to be affected [2].",syntax="-di<nodata>[+c<col>]")
        if key in ("meca:B","coupe:B"):
            e["required"]=False
        if e.get("title") and flag in ("B","U","V","p","t","c","X","Y"):
            e["syntax"] = e["syntax"].split(" Specify ")[0]
        refine(key, e)
        if not e.get("title"):
            zh=e["zh"].strip()
            parts=re.split(r"[：。；，]",zh,maxsplit=1)
            if len(parts[0])<=13 and len(parts)>1 and len(parts[1])>5:
                e["title"]=parts[0]
                e["summary"]=parts[1].split("。")[0]+"。"
            else:
                e["summary"]=zh.split("。")[0]+"。"
        if re.match(r"^-[a-zA-Z] [A-Z][a-z]",e["syntax"]) and e["syntax"][3:].startswith(("Do not ","Do Not ","Force ","Suppress ","Print ","Report ","Only ")):
            e["syntax"]="-"+flag
            e["toggle"]=True


START={
    "colorbar:D":("色标位置与尺寸","参考点、长度、宽度与偏移",[("下方水平","JBC+w12c/0.35c+o0/0.7c+h"),("右侧垂直","JRM+w8c/0.35c+o0.55c/0")]),
    "plot:S":("符号形状与大小","如 c0.15c",[("圆点","c0.15c"),("三角","t0.2c"),("星形","a0.3c")]),
    "plot:G":("符号或多边形填色","颜色名或 R/G/B",[("蓝色","32/99/155"),("橙红","210/80/44")]),
    "plot:W":("线宽与线型","线宽,颜色,线型",[("细线","0.25p,black"),("实线","0.5p,black"),("虚线","0.5p,black,-")]),
    "coast:W":("海岸线画笔","线宽,颜色",[("细线","0.25p,black"),("标准","0.5p,black")]),
    "coast:G":("陆地填色","颜色名或 R/G/B",[("浅灰","gray90"),("米色","244/240/226")]),
    "coast:S":("水域填色","颜色名或 R/G/B",[("淡蓝","216/236/245"),("白色","white")]),
    "coast:C":("湖泊填色","颜色名或 R/G/B",[("淡蓝","216/236/245"),("白色","white")]),
    "surface:T":("曲面张力","0–1，先比较不同张力的剖面",[("最小曲率","0"),("试算","0.35"),("调和","1")]),
    "surface:I":("输出网格间距","按测点间隔与坐标单位填写",[]),
    "grdgradient:A":("光照方位角","从正北顺时针量取，单位为度",[("西北","315"),("东北","45")]),
    "grdgradient:N":("梯度归一化","如 t0.6",[("柔和","t0.6"),("较强","t1")]),
    "grdimage:I":("地形光照","强度网格路径或 +d",[("自动计算","+d")]),
    "grdimage:Q":("缺测区透明","可指定透明色",[("透明 NaN","")]),
    "grdimage:E":("投影栅格分辨率","单位 dpi",[("预览","150"),("印刷试样","300")]),
    "grdcontour:C":("等值线间距","与网格 z 同单位",[("每 100","100"),("每 500","500")]),
    "grdcontour:A":("等值线标注间隔","按 z 单位填写，n 关闭标注",[("关闭","n"),("每 500","500")]),
    "grdcontour:W":("等值线画笔","线宽,颜色",[("细线","0.25p,gray40"),("黑色","0.5p,black")]),
    "makecpt:T":("色带范围与步长","最小值/最大值/步长",[("海底高程示例","-8000/0/500"),("对称示例","-50/50/5")]),
    "project:G":("测线采样间距","与距离单位一致，地理距离需核对 -Q",[]),
}


def problem(entry,value):
    rule=entry.get("check")
    if rule=="opacity" and value:
        parts=re.sub(r"(?:\+[fs])+$","",value).split("/")
        if parts!=[""] and (len(parts)>2 or any(not re.fullmatch(r"(?:\d+(?:\.\d*)?|\.\d+)",s) or float(s)>100 for s in parts)):
            return "透明度应为 0–100，示例 20 或 40/0。"
    if rule=="panel" and value and not re.fullmatch(r"\d+(?:,\d+)?",value):
        return "请输入非负序号或行,列，例如 0,1。"
    if rule=="mecaT" and value and not re.fullmatch(r"[012]?(?:(?:\+p|/).+)?",value):
        return "节面选 0、1 或 2。画笔写法如 0+p0.5p,black。"
    if rule=="shift" and value and re.search(r"^-[XY]|[°%]$",value):
        return "只填纸面距离，例如 0.5c，不要附加选项名或角度。"
    return ""

# Windows 6.7.0 omitted the mlconverter entry point, so --help yields no schema.
def magnetic_fields():
    result={}
    for flag,title,effect,hint,picks,unset,caution,syntax in [
        ("T","磁极性年代表","同一磁性时的年龄随标尺变化。用于年代对比时，全图应采用同一套标尺。","选择一个字母",
         [("CK 1995","c"),("Gee & Kent 2007","g"),("Gradstein 2004","s"),("Ogg 2012","o")],
         "采用 Gee & Kent 2007。","例如 C1n 老端在 CK 1995 中为 0.78 Ma，在 Ogg 2012 中为 0.781 Ma。","-Tc|g|s|o"),
        ("S","严格匹配编号","只接受标准磁性时编号。拼写不合规范的记录会保留坐标，年龄记为 NaN。","开关，无需数值",
         [("严格匹配","")],"允许忽略大小写、点号和连字符进行匹配。","检查标点与末尾正反极性 n、r。","-S"),
        ("A","保留原始属性","把编号、端点、板块等六项属性附在经度、纬度和年龄之后，便于回溯。","开关，无需数值",
         [("追加属性","")],"只输出经度、纬度和年龄三列。","不能与 -G 同用。","-A"),
        ("G","输出地理点文件","在 GMT/OGR 属性表末尾新增 AnomalyAge，保留点位置。","留空启用，或填 s",
         [("原编号",""),("规范编号","s")],"输出文本表。","需要完整的 OGR 属性名和类型声明，不能同时选 -A。","-G[s]"),
        ("V","日志级别","控制兼容命令的提示量，不改变换算值。","选择日志级别",
         [("静默","q"),("概要","i")],"显示记录数和未知年龄的数量。","遇到 NaN 时先检查编号和年代表。","-V[q|e|w|t|i|c|d]")]:
        result["mlconverter:"+flag]=dict(title=title,zh=effect,hint=hint,picks=picks,fill=hint+"。"+
            "，".join(title+" 填 "+v if v else title+" 只需启用" for title,v in picks),unit="年龄单位 Ma（百万年），选项本身无单位。",
            range="可用写法 "+syntax,unset=unset,depends="输入 GMT/OGR 点表，第二项用 y 取年轻端或 o 取年老端。",syntax=syntax,
            errors=caution,example=" / ".join("-"+flag+v for _,v in picks),orig=syntax,required=False,skip=False)
    return result

MAGNETIC=magnetic_fields()

def attach_magnetic(cat):
    for m in cat.get("modules",[]):
        if m["name"]=="mlconverter":
            m["positionals"][0].update(label="磁性时点表（GMT/OGR）",required=True)
            m["options"]=[dict(id="opt_"+k[-1],flag=k[-1],label=e["title"],type="text",doc=e["orig"],placeholder=e["hint"]) for k,e in MAGNETIC.items()]
    return cat


def refine(key, e):
    """仅在同模块同选项下展示实测填值，避免把语法占位符当成命令。"""
    module, flag = key.split(":")
    option = "-" + flag
    grammar = e["syntax"]
    if flag == "d" and grammar.startswith("-do"):
        e.update(title="输出缺测码",zh="写出表格时把 NaN 换成指定的数字，便于其他软件识别缺测记录。",
                 syntax="-do<nodata>[+c<col>]",orig="Replace any NaNs in output data with <nodata>. +c Append first column to be affected [2].",
                 fill="填 o-9999 把缺测值写成 −9999。附加 +c2 从第 3 列开始替换，列号从 0 起算。",hint="如 o-9999",
                 example="-do-9999+c2",range="使用接收软件约定的缺测标记。",unit="与对应输出列一致。",
                 unset="输出时保留 NaN。",depends="仅影响表格输出，不改变输入数据。",errors="不要选取可能与有效高程或异常值重合的数字。")
    elif flag == "d" and "i-9999" in e["fill"]:
        e["example"]="-di-9999+c2"
        if "[i|o]" in grammar:
            e.update(zh="读入时把指定数字换成 NaN，写出时也可把 NaN 换成缺测码。",fill=e["fill"]+" 写出缺测码用 o-9999。省略方向时同时作用于输入和输出。")
    if key in ("grdedit:J","xyz2grd:J","surface:J"):
        e.update(title="网格坐标参考系",zh="在支持的网格文件中记录坐标参考系。写入标识不会换算坐标或重采样。",
                 fill="先核对数据来源。只有原坐标确为 WGS 84 经纬度时，才可填 EPSG:4326。",syntax="-J<crs>",example="-JEPSG:4326",
                 range="使用与原始数据一致的坐标参考系。",unit="坐标单位由参考系确定。",depends="输出格式需支持坐标系元数据。",
                 errors="需要变换网格坐标时使用 grdproject。不能靠改写标识纠正坐标偏移。")
    elif key in ("grdproject:J","mapproject:J","gmtselect:J"):
        e.update(title="坐标投影",zh={"grdproject":"在地理网格和投影网格之间转换并重新采样。","mapproject":"在经纬度和投影平面坐标之间换算点的位置。","gmtselect":"将输入坐标投影后再做空间筛选，改变距离判据的坐标空间。"}[module],
                 syntax="-J<projection>",fill="输入投影代号及参数。例如 M10c 表示宽 10 厘米的墨卡托投影。换算前核对区域与输出长度单位。",
                 unit="图宽 c 表示厘米。实际坐标单位需结合模块设置。",range="墨卡托投影不能包含极点。",errors="投影后的平面距离与球面距离不同。",example="-JM10c")
    elif key=="backtracker:D":
        e.update(fill="填 b 从较老的位置推到较年轻的位置。填 f 从较年轻的位置反推到较老的位置。",unset="采用 b。",range="二选一，填小写 b 或 f。",example="-Db")
    elif grammar.startswith("-G<outgrid>") and e["fill"].startswith("在框里"):
        e.update(title="输出网格",fill="指定新的网格文件名或可写路径。如需多个结果，按模块要求保留文件名模板中的格式符。",hint="输出网格名称",
                 unit="文件名不带物理单位。",range="文件名或路径，可附格式与缩放选项。",errors="输出与输入应使用不同文件名。写入整数网格前检查量程、缩放因子和缺测码。")
        if module not in ("gpsgridder","earthtide","grdseamount","grdflexure","grdpmodeler","grdrotater","grdgravmag3d","gmtgravmag3d"):
            e["example"]="-Gresult.nc"
        elif module=="gpsgridder":
            e["example"]="-Gvelocity_%s.nc"
            e["fill"]+=" 两个分量分别输出，文件名中用 %s 区分。"
    elif grammar.startswith("-I<xinc>") and e["fill"].startswith("在框里"):
        e.update(title="网格间距",fill="先填横向间距。两轴间距不同时用斜杠分隔，如 1/2。地理网格可以填 10m 表示 10 弧分。",hint="横向间距/纵向间距",
                 unit="直角坐标用轴的单位。地理网格中 m 为弧分，s 为弧秒。",range="间距为正，和区域及配准方式共同决定节点数。",
                 errors="间距减半时，二维等范围网格的节点数约增为四倍。加密不能补足观测。",example="-I1/2")
    elif grammar.startswith("-W[<width>") and "<color>" in grammar and e["fill"].startswith("在框里"):
        e.update(fill="按线宽、颜色、线型顺序用英文逗号分隔。0.5p,black 是黑色实线，0.5p,black,- 是黑色虚线。",
                 syntax="-W[<width>],[<color>],[<style>]",unit="p 为磅，c 为厘米，i 为英寸。",range="线宽非负。RGB 三个通道各为 0 到 255。",
                 example="-W0.5p,black",errors="改颜色而保留默认线宽时可直接填颜色名。线过粗会遮挡邻近细节。")
    elif grammar=="-G<fill>" and e["fill"].startswith("在框里"):
        e.update(fill="可输入颜色名、灰度或以斜杠分隔的红绿蓝分量。例如 32/99/155 为蓝色。",unit="颜色通道无量纲。",
                 range="RGB 各通道为 0 到 255。",example="-G32/99/155",errors="RGB 分量用斜杠分隔，英文逗号用于分隔画笔属性。")
    elif flag=="a" and e["orig"].startswith("Aspatial data selection"):
        e.update(title="矢量属性列",fill="把属性名映射到指定列。填 2=depth 将名为 depth 的字段放到第 3 列，多组用英文逗号分隔。",
                 range="列号从 0 开始。",unit="沿用属性字段的单位。",example="-a2=depth",errors="先核对矢量文件属性名和大小写，避免占用坐标列。")
    elif flag=="l" and e["orig"].startswith("Add symbol"):
        e.update(title="自动图例标签",fill="填图例中的文字，例如 Stations。可在标签后接 + 修饰符控制图例外观。",
                 unit="标签为文本。",range="标签可以包含空格。",example="-lStations",errors="相同图层重复加入会产生重复图例项。")
    if flag=="i" and "0,1,2" in e["fill"] and not e.get("picks"):
        e["example"]="输入至少有三列时选取前三列  -i0,1,2"
    if flag=="e" and "EQ01" in e["fill"]:
        e["example"]="保留含 EQ01 的记录  -eEQ01"
    if flag=="j" and grammar.startswith("-j") and "球" in e["zh"] and "e" in grammar:
        e.update(fill="填 g 用球面大圆距离，e 用椭球测地线，f 用局部平面近似。",example="-je",
                 errors="长距离、高纬度或跨日期变更线时，不宜用局部平面近似。")
    if flag=="E" and grammar.startswith("-E<rottable>"):
        e.update(fill="输入旋转模型文件路径。模型应覆盖待重建的年龄，核对板块编号和旋转方向。",
                 example="若模型文件为 rot.txt，写作 -Erot.txt",errors="不同重建模型使用的板块编号可能不同。")
    if key in ("meca:C","coupe:C"):
        e["example"]="深度色带文件为 depth.cpt 时用 -Cdepth.cpt"
    if key=="segy2grd:I":
        e.update(title="道间距与纵向采样间隔",zh="设置地震剖面写入网格的横向和纵向间距。纵向间隔应与地震道的采样单位匹配。",
                 fill="例如每道占 1 个横坐标单位，时间轴以秒计，采样间隔 4 毫秒时填 1/0.004。",
                 unit="横轴沿用道坐标单位，纵轴按时间或深度轴的实际单位。",example="-I1/0.004",
                 errors="确认道头采样间隔的单位。4 毫秒为 0.004 秒。")
    if key=="project:G":
        e.update(fill="在以 -C 和 -E 指定两端的地理测线上，同时启用 -Q 时填 10 表示每 10 千米采一个点。",unit="启用 -Q 时为千米。",example="-C150/20 -E160/25 -G10 -Q",
                 errors="生成采样点时不需要输入点表。取样地形还需连接 grdtrack。")
    if e.get("picks") and (" … " in e["example"] or e["example"]==option):
        e["example"]="  /  ".join(f"{name}  {option}{v}" for name,v in e["picks"])
    sample = CASE_VALUES.get(key)
    if sample:
        value,case=sample
        if not e.get("picks") and (" … " in e["example"] or e["example"]==option):
            e["example"]=f"用例 {case} 中的写法  {option}{value}"
    if e["fill"].startswith("在框里"):
        if e.get("picks"):
            e["fill"]="。".join(f"{label}填 {v}" if v else f"{label}只需启用该项" for label,v in e["picks"])+"。"
        elif sample:
            e["fill"]=f"试算时在值框填 {value}，对应验收用例 {case}。使用自己的数据时，请核对上面的用途和单位。"
        elif e.get("toggle") or grammar==option or grammar.startswith(option+" "):
            e["fill"]=f"启用后写入 {option}，不用重复输入选项名。"
        else:
            fmt=grammar[len(option):] if grammar.startswith(option) else grammar
            e["fill"]="填写格式为 "+fmt+"。"
            if "<" in fmt:e["fill"]+="用实际值替换尖括号及其中的名称。"
            if "[" in fmt:e["fill"]+="方括号表示可选部分，不输入括号。"
            if "|" in fmt:e["fill"]+="竖线分开的写法任选其一。"
    if " … " in e["example"] or e["example"]==option and not e.get("toggle"):
        if e.get("toggle") or grammar==option or grammar.startswith(option+" "):
            e["example"]="启用选项  "+option
        elif e.get("hint","").startswith("如 ") and re.fullmatch(r"[A-Za-z0-9.+/,-]+",e["hint"][2:]):
            e["example"]=option+e["hint"][2:]
        else:
            e["example"]="格式说明，需按数据替换  "+e["syntax"]
    if e["unset"].endswith("默认）。") or "原文没有写明" in e["unset"]:
        e["unset"]="关闭后不传 "+option+"，不主动指定这一项。"
    if "没有硬性上下限" in e["range"]:
        e["range"]="以本选项列出的格式和输入数据的有效范围为准。"
    if "没有必须同时" in e["depends"]:
        e["depends"]="与同一节点的数据格式和运行模式一起核对。"
    if e["errors"].startswith("框里只填"):
        e["errors"]="值框不写 "+option+" 前缀。"+("修饰符前不要增加空格。" if "+" in grammar else "代码区分大小写。")


# 由 Windows 正例的 argv 提取，只保留当前模块的非路径参数。编号对应随包日志。
CASE_VALUES = {
    'backtracker:D': ('b', '001P'),
    'barb:Q': ('0.6c', '002P'),
    'barb:W': ('1p', '002P'),
    'basemap:J': ('L155/20/15/25/10c', '003P'),
    'batch:N': ('bt', '004P'),
    'blockmean:I': ('1', '006P'),
    'blockmedian:I': ('1', '007P'),
    'blockmode:I': ('1', '008P'),
    'coast:G': ('lightgray', '011P'),
    'coast:S': ('lightblue', '011P'),
    'coast:W': ('0.8p,black', '011P'),
    'colorbar:D': ('JBC', '012P'),
    'contour:C': ('5', '013P'),
    'contour:W': ('0.5p', '013P'),
    'dimfilter:D': ('0', '015P'),
    'dimfilter:F': ('m5', '015P'),
    'dimfilter:N': ('l4', '015P'),
    'earthtide:L': ('150/20', '017P'),
    'events:G': ('red', '019P'),
    'events:L': ('t', '019P'),
    'events:S': ('c0.5c', '019P'),
    'events:T': ('2020-01-07T', '019P'),
    'filter1d:F': ('g4', '021P'),
    'fitcircle:L': ('2', '022P'),
    'fzanalyzer:A': ('0/1/0.5', '023P'),
    'fzanalyzer:C': ('0/1/0.5', '023P'),
    'fzanalyzer:T': ('fzan', '023P'),
    'fzanalyzer:W': ('0/40/10', '023P'),
    'gmt2kml:F': ('s', '025P'),
    'gmt2kml:N': ('+', '025P'),
    'gmtbinstats:C': ('n', '026P'),
    'gmtbinstats:I': ('1', '026P'),
    'gmtbinstats:S': ('0.5', '026P'),
    'gmtconnect:T': ('0.01', '027P'),
    'gmtflexure:D': ('3300/2700/1030', '030P'),
    'gmtflexure:E': ('10k', '030P'),
    'gmtgravmag3d:C': ('2700', '032P'),
    'gmtlogo:D': ('jTR+o0.3c+w3c', '035P'),
    'gmtmath:C': ('1', '036P'),
    'gmtpmodeler:S': ('a', '037P'),
    'gmtregress:E': ('y', '038P'),
    'gmtregress:F': ('p', '038P'),
    'gmtregress:N': ('2', '038P'),
    'gmtsimplify:T': ('0.1', '041P'),
    'gmtspatial:I': ('e', '042P'),
    'gmtvector:C': ('i', '044P'),
    'gmtvector:T': ('p90', '044P'),
    'gpsgridder:F': ('d4', '046P'),
    'gpsgridder:I': ('1', '046P'),
    'gpsgridder:S': ('0.5', '046P'),
    'gravfft:D': ('1700', '047P'),
    'gravprisms:F': ('f', '048P'),
    'gravprisms:I': ('500', '048P'),
    'grd2cpt:C': ('turbo', '049P'),
    'grd2kml:C': ('turbo', '050P'),
    'grd2kml:N': ('g2k', '050P'),
    'grdbarb:Q': ('0.4c', '052P'),
    'grdbarb:W': ('0.8p', '052P'),
    'grdblend:I': ('1', '053P'),
    'grdclip:S': ('b5/0', '054P'),
    'grdfft:E': ('x+w', '059P'),
    'grdfft:N': ('128/128', '059P'),
    'grdfill:A': ('s', '060P'),
    'grdfilter:D': ('0', '061P'),
    'grdfilter:F': ('b3', '061P'),
    'grdflexure:D': ('3300/2700/1030', '062P'),
    'grdflexure:E': ('10k', '062P'),
    'grdgdal:A': ('translate', '063P'),
    'grdgradient:A': ('0', '064P'),
    'grdgravmag3d:C': ('1700', '065P'),
    'grdgravmag3d:I': ('5000', '065P'),
    'grdgravmag3d:Z': ('-6000', '065P'),
    'grdhisteq:C': ('4', '066P'),
    'grdinterpolate:T': ('5', '069P'),
    'grdinterpolate:Z': ('0,10', '069P'),
    'grdlandmask:D': ('f', '070P'),
    'grdlandmask:I': ('0.1', '070P'),
    'grdmask:I': ('1', '071P'),
    'grdmask:N': ('0/5/1', '071P'),
    'grdmix:W': ('0.5', '073P'),
    'grdpmodeler:S': ('a', '075P'),
    'grdproject:J': ('M10c', '076P'),
    'grdredpol:C': ('0/30', '077P'),
    'grdrotater:E': ('0/90/5', '078P'),
    'grdsample:I': ('0.1', '079P'),
    'grdseamount:C': ('g', '080P'),
    'grdseamount:I': ('1', '080P'),
    'grdselect:A': ('i', '081P'),
    'grdshake:C': ('a', '082P'),
    'grdshake:M': ('7', '082P'),
    'grdspotter:I': ('1', '083P'),
    'grdtrend:N': ('3', '085P'),
    'grdvector:G': ('red', '086P'),
    'grdvector:Q': ('0.3c+e', '086P'),
    'grdvector:S': ('i10c', '086P'),
    'grdvector:W': ('1p', '086P'),
    'grdview:C': ('turbo', '087P'),
    'grdview:Q': ('s', '087P'),
    'grdvs30:C': ('0', '089P'),
    'greenspline:I': ('1', '090P'),
    'greenspline:S': ('c', '090P'),
    'greenspline:Z': ('1', '090P'),
    'gshhg:N': ('1', '091P'),
    'histogram:G': ('red', '092P'),
    'histogram:J': ('X10c/6c', '092P'),
    'histogram:T': ('0.5/4.5/1', '092P'),
    'hotspotter:I': ('1', '093P'),
    'image:D': ('x1c/1c+w6c', '094P'),
    'img2grd:I': ('8', '095P'),
    'img2grd:R': ('0/10/-5/5', '095P'),
    'img2grd:T': ('1', '095P'),
    'inset:D': ('jTR+w3c+o0.2c', '096P'),
    'legend:D': ('jTR+w4c+o0.2c', '098P'),
    'legend:F': ('+p1p', '098P'),
    'makecpt:C': ('geo', '099P'),
    'mapproject:J': ('M10c', '100P'),
    'mask:G': ('lightgray', '101P'),
    'mask:I': ('1', '101P'),
    'mgd77convert:F': ('a', '103P'),
    'mgd77convert:T': ('c', '103P'),
    'mgd77header:M': ('f', '104P'),
    'mgd77list:F': ('lon,lat,mag', '106P'),
    'mgd77magref:A': ('+y', '107P'),
    'mgd77magref:F': ('xyzhfdi/0', '107P'),
    'mgd77track:W': ('1p', '111P'),
    'movie:C': ('6cx6cx50', '113P'),
    'movie:F': ('png', '113P'),
    'movie:N': ('mv', '113P'),
    'nearneighbor:I': ('1', '114P'),
    'nearneighbor:N': ('1', '114P'),
    'nearneighbor:S': ('2', '114P'),
    'nswing:G': ('nsw,5', '115P'),
    'nswing:N': ('10', '115P'),
    'nswing:t': ('1', '115P'),
    'originater:W': ('1000', '116P'),
    'plot3d:G': ('red', '118P'),
    'plot3d:S': ('u0.3c', '118P'),
    'plot:G': ('red', '117P'),
    'plot:S': ('c0.4c', '117P'),
    'polar:D': ('150/20', '119P'),
    'polar:M': ('4c', '119P'),
    'polar:S': ('c0.3c', '119P'),
    'polespotter:I': ('5', '120P'),
    'project:E': ('160/20', '121P'),
    'project:G': ('100', '121P'),
    'psconvert:T': ('g', '122P'),
    'rose:A': ('10', '123P'),
    'rose:G': ('red', '123P'),
    'rose:J': ('X8c', '123P'),
    'rose:R': ('0/1/0/360', '123P'),
    'rotsmoother:T': ('10', '125P'),
    'sac:M': ('1c', '126P'),
    'sample1d:T': ('0/10/1', '127P'),
    'segy2grd:I': ('1/0.004', '129P'),
    'segy:D': ('1', '128P'),
    'segy:F': ('black', '128P'),
    'segy:J': ('X10c/-5c', '128P'),
    'segyz:D': ('100', '130P'),
    'segyz:F': ('black', '130P'),
    'segyz:J': ('X8c', '130P'),
    'segyz:S': ('o/0', '130P'),
    'solar:W': ('1p', '131P'),
    'spectrum1d:D': ('1', '132P'),
    'spectrum1d:S': ('64', '132P'),
    'sph2grd:I': ('10', '133P'),
    'sphdistance:I': ('1', '134P'),
    'sphinterpolate:I': ('10', '135P'),
    'sphtriangulate:Q': ('d', '136P'),
    'subplot:F': ('s5c/5c', '137P'),
    'surface:I': ('1', '138P'),
    'talwani2d:D': ('2700', '139P'),
    'talwani2d:T': ('-20000/40000/5000', '139P'),
    'talwani3d:D': ('2700', '140P'),
    'talwani3d:I': ('1000', '140P'),
    'ternary:B': ('af', '141P'),
    'ternary:G': ('red', '141P'),
    'ternary:J': ('X8c', '141P'),
    'ternary:S': ('c0.3c', '141P'),
    'text:F': ('+f14p,39+a30', '142P'),
    'trend1d:F': ('xmr', '143P'),
    'trend2d:F': ('xyzmr', '144P'),
    'trend2d:N': ('3', '144P'),
    'velo:A': ('0.3c+e', '146P'),
    'velo:G': ('red', '146P'),
    'velo:S': ('e0.2c/0.95/8', '146P'),
    'velo:W': ('0.5p', '146P'),
    'wiggle:G': ('red+p', '147P'),
    'wiggle:W': ('0.5p', '147P'),
    'wiggle:Z': ('200c', '147P'),
    'x2sys_binlist:T': ('TST', '148P'),
    'x2sys_cross:Q': ('e', '149P'),
    'x2sys_cross:T': ('TST', '149P'),
    'x2sys_datalist:F': ('lon,lat,z', '150P'),
    'x2sys_datalist:T': ('TST', '150P'),
    'x2sys_get:T': ('TST', '151P'),
    'x2sys_init:D': ('geoz', '152P'),
    'x2sys_init:E': ('xyz', '152P'),
    'x2sys_init:I': ('1', '152P'),
    'x2sys_list:C': ('z', '153P'),
    'x2sys_list:T': ('TST', '153P'),
    'x2sys_put:T': ('TST', '155P'),
    'x2sys_report:C': ('z', '156P'),
    'x2sys_report:T': ('TST', '156P'),
    'x2sys_solve:C': ('z', '157P'),
    'x2sys_solve:E': ('c', '157P'),
    'x2sys_solve:T': ('TST', '157P'),
    'xyz2grd:I': ('1', '158P'),
}
