# mock28 工艺设计手册

文档规范 v1 · 11 个图层 · 3 个工艺角 · 14 条 DRC 规则

[1 工艺概览](#sec-1)　[2 安装与使用](#sec-2)　[3 层定义](#sec-3)　[4 模型与工艺角](#sec-4)　[5 原理图符号与参数化版图](#sec-5)　[6 设计规则检查（DRC）](#sec-6)　[7 版图与原理图比对（LVS）](#sec-7)　[8 寄生提取（PEX）](#sec-8)　[9 验证与限制](#sec-9)　[10 变更与来源](#sec-10)

<a id="sec-1"></a>

## 1. 工艺概览

<!-- pdk:overview -->
mock28 是 0.9 V、28 nm 平面 CMOS 的独立模拟设计实验库。常规阈值 NMOS、PMOS 采用 BSIM4 4.8.1，器件电流按本机参考仿真校准。实际版图和工艺规则沿用项目自有的两层简化结构。最小 PO 宽度为 0.028 µm，默认栅长 0.2 µm。

推荐仅用于早期原型和流程练习。低、高阈值为模型假设，无源器件、布线、几何和统计特性未经制造标定。详见 [校准记录与限制](README.md#性能对照)。

环振栅长 0.03 µm。五管 OTA 共模 0.65 V，尾管偏置 0.45 V。模型采用等效氧化层厚度 1.4 nm，按典型电路校准，几何只对栅长规则及网格作节点适配。
<!-- /pdk -->

<a id="sec-2"></a>

## 2. 安装与使用

<!-- pdk:usage -->
[Calibre 使用说明](README.md#calibre-规则) 列出 [DRC](Calibre/drc/mock28.drc)、[LVS](Calibre/lvs/mock28.lvs) 和 [xRC](Calibre/rcx/mock28.pex) 的输入和命令。完整门禁在工具中验证 14 条几何规则、10 个电路的 LVS 及 3 个参数反例，并提取反相器单层和跨层布线的 RC。xRC 采用合成金属方阻、对地面积电容及 V1 电阻，未标定耦合或工艺角。

在项目根目录使用 Python 3.9 或更高版本。构建预览无需商业工具。完整回归需要可用的 Virtuoso 授权和 Spectre，已使用 IC6.1.8 与 Spectre 19.1 验证。

```bash
python3 -m pdksdk check mock28
python3 -m pdksdk build mock28
python3 -m pdksdk test mock28
```

1. 在 build 输出中查看技术文件 `tech.tf`、PCell 定义 `build.il` 和各角的模型文件。
2. 从 test 打印的工作目录启动 Virtuoso，由其中的 `cds.lib` 绑定 mock28 库。打开 `inv_svt/layout`。修改参数后重新求值，检查接触位置和顶层连接。本库无 callback。
3. 在同一目录用 `spectre inv_svt_tt_pre.scs` 复跑标称角。自建测试台时只包含一个模型角，例如 `include "tt.scs"`。模型名与版图单元名一致。

启用 Technology 模块的库还需要 `strmout`、`strmin` 和 KLayout 的 Python 模块 `klayout.db`。使用与库同版本的 `layermap` 和 `display.drf`。在构建目录启动 Virtuoso 时可在 CIW 执行 `drLoadDrf("display.drf" nil)` 加载显示资源。批处理已加载该文件。参见 [自动生成的显示图例](manual/display.svg)，OD 为绿点，PO 为红色斜纹。M1 与 M2 分别用青蓝和金黄的稀疏斜纹，方向相反。斜纹仅用于辨认层次，实际布线方向见技术约束表。M1/pin 使用亮色交叉纹和粗边框。

技术库优先布线方向和最小尺寸约束分别由 layerRules 和 foundry 约束组提供，virtuosoDefaultSetup 指定可用金属及通孔。M1、M2 布线间距与矩形 DRC 共用规则。独立 DRC 检查所有输入矩形的坐标是否落在制造网格上。MOM 测试结构另按指形检查。

启用原理图模块后，运行目录的 cds.lib 同时引用本机 Cadence basic 库。需要 cds_root、virtuoso、ocean、si 和 spectre。用 Virtuoso 打开 inv_svt 的 schematic 视图，检查 Mn 和 Mp 的栅极是否同接 in、漏极是否同接 out。上管源极和体端接 vdd，下管接 vss。电路顶层供电为 0.9 V。选择 Create → Instance，库名选当前库，视图选 symbol，即可放置器件。用实例属性窗口修改参数并执行 Check and Save。

原语提供 symbol 与三个停止视图。测试电路提供 schematic 和同名 layout。Spectre 使用 tt.scs、ff.scs 或 ss.scs 角落文件，保留旁边的同名 .sp 文件。原理图的 MOS 和电阻长度带单位，版图使用 µm 数字。MOM 的 l 直接输入 µm 数字。修改原理图不会自动修改独立生成的版图，须对应调整参数并重新核验。

示例通过根目录的 [cds.lib](cds.lib) 接入 [mock28 器件库](mock28/)。[PCell](skill/pcell/)、[CDF](skill/cdf/) 和 [符号](skill/symbol/) 按器件拆分。交付目录的技术文件名为 techfile，Stream 映射为 mapfile。仿真模型位于 models/spectre。若仅有源码，可运行 `python3 -m pdksdk deliver mock28 --oa` 建立独立器件库。上文的反相器和下文的电流镜由测试流程另行生成。请勿在交付目录中直接加载建库脚本。

执行 `python3 -m pdksdk reproduce mock28` 可从紧凑定义重建。使用 `python3 pdks/mock28/qa/run.py` 运行随库 QA。本节点仅限本地评估，不进入 mini 源码白名单。
<!-- /pdk -->

<a id="sec-3"></a>

## 3. 层定义

### OD

<!-- pdk:layer/OD -->
有源区。与栅多晶硅交叠形成沟道，接触孔分置栅的两侧。
<!-- /pdk -->

OA 层号 1，用途 drawing。 GDS layer/datatype 为 `1/0`，颜色 `#39e778`，填充 `grain`。

### PO

<!-- pdk:layer/PO -->
栅多晶硅或电阻条。反相器中顶层桥接上下管的栅。
<!-- /pdk -->

OA 层号 2，用途 drawing。 GDS layer/datatype 为 `2/0`，颜色 `#ff494e`，填充 `stripe`。

### CT

<!-- pdk:layer/CT -->
接触孔。连接有源区或多晶硅与 M1，检查金属包围。
<!-- /pdk -->

OA 层号 3，用途 drawing。 GDS layer/datatype 为 `3/0`，颜色 `#f3f7ff`，填充 `checker`。

### M1

<!-- pdk:layer/M1 -->
第一层金属。反相器的供电、输入和输出通过本层连接。
<!-- /pdk -->

OA 层号 4，用途 drawing。 GDS layer/datatype 为 `10/0`，颜色 `#23ceff`，填充 `hatch`。

### NW

<!-- pdk:layer/NW -->
N 阱。完全覆盖 PMOS 有源区，由顶层绘制。
<!-- /pdk -->

OA 层号 5，用途 drawing。 GDS layer/datatype 为 `5/0`，颜色 `#d0b45e`，填充 `outline`。

### RES

<!-- pdk:layer/RES -->
电阻识别标记。边界对准两个端接触中心。
<!-- /pdk -->

OA 层号 6，用途 drawing。 GDS layer/datatype 为 `20/1`，颜色 `#cb8cf6`，填充 `outline`。

### LVT

<!-- pdk:layer/LVT -->
低阈值标记，覆盖完整有源区，不能与 HVT 重合。
<!-- /pdk -->

OA 层号 7，用途 drawing。 GDS layer/datatype 为 `21/1`，颜色 `#93cc56`，填充 `outline`。

### HVT

<!-- pdk:layer/HVT -->
高阈值标记，覆盖完整有源区，不能与 LVT 重合。
<!-- /pdk -->

OA 层号 8，用途 drawing。 GDS layer/datatype 为 `22/1`，颜色 `#ff9366`，填充 `outline`。

### M2

<!-- pdk:layer/M2 -->
第二层金属，用于竖向优先布线、通孔上层金属和插指电容。
<!-- /pdk -->

OA 层号 9，用途 drawing。 GDS layer/datatype 为 `12/0`，颜色 `#ffcc32`，填充 `backhatch`。

### MOM

<!-- pdk:layer/MOM -->
包围整组插指和母线的电容识别标记。
<!-- /pdk -->

OA 层号 10，用途 drawing。 GDS layer/datatype 为 `23/1`，颜色 `#56bbaf`，填充 `outline`。

### V1

<!-- pdk:layer/V1 -->
M1 与 M2 之间的切孔层。使用技术库中的 VIA12 放置单孔，两侧金属由 Via 定义自动生成。CT 用于较低层的接触，不能替代 V1。
<!-- /pdk -->

OA 层号 11，用途 drawing。 GDS layer/datatype 为 `11/0`，颜色 `#ef76ff`，填充 `cross`。

### 制造网格与布线

制造网格 0.001 µm，每微米 1000 DBU。以下尺寸均以 µm 计。

| 层 | 优先方向 | 最小宽度 | 最小布线间距 |
| --- | --- | --- | --- |
| M1 | horizontal | 0.3 | 0.15 |
| M2 | vertical | 0.3 | 0.2 |

### 标准通孔

**VIA12**　M1 → V1 → M2。单个方孔边长 0.2，阵列孔间距 0.2，下层包围 0.1，上层包围 0.1。

<a id="sec-4"></a>

## 4. 模型与工艺角

### tt

<!-- pdk:corner/tt -->
标称角。用作尺寸、电气量和前后仿比较的基准。
<!-- /pdk -->

BSIM4，供电 0.9 V，NMOS 阈值偏移 +0 V，方阻倍率 1。仅使用 Spectre。

### ff

<!-- pdk:corner/ff -->
快速角，独立的 N、P 参数模拟驱动增强。
<!-- /pdk -->

BSIM4，供电 0.9 V，NMOS 阈值偏移 +0 V，方阻倍率 0.9。仅使用 Spectre。

### ss

<!-- pdk:corner/ss -->
慢速角，独立的 N、P 参数模拟驱动降低。
<!-- /pdk -->

BSIM4，供电 0.9 V，NMOS 阈值偏移 +0 V，方阻倍率 1.1。仅使用 Spectre。

### nch

<!-- pdk:model/nch -->
标准阈值 NMOS，BSIM4 4.8.1，SPICE Level 54。vth0_V 是有符号模型参数。u0 单位 cm²/(V·s)，vsat 单位 m/s，ua_nm 和 lint_nm 乘 1e-9，ub_e18 乘 1e-18，cg_p 是 CGSO、CGDO 的等效值，单位 pF/m。
<!-- /pdk -->

| 工艺角 | 模型参数 |
| --- | --- |
| TT | level = 54，cg_p = 23.113，vth0_V = 0.431601，vdd_V = 0.9，toxe_nm = 1.4，dlc_nm = 4.5，u0 = 260.257，vsat = 94517.7，ua_nm = 0.45，ub_e18 = 0.437085，rdsw = 90，lint_nm = 0，voff = -0.13271，nfactor = 1.8，eta0 = 0.01，dsub = 1.4，pclm = 1.33577，pvag = 0，pdiblc2 = 0.00267154，lvth0 = -1.77718e-05，delta = 0.01 |
| FF | level = 54，cg_p = 25.768，vth0_V = 0.415625，vdd_V = 0.9，toxe_nm = 1.4，dlc_nm = 4.5，u0 = 270.724，vsat = 93886.5，ua_nm = 0.45，ub_e18 = 0.382821，rdsw = 90，lint_nm = 0，voff = -0.137506，nfactor = 1.8，eta0 = 0.01，dsub = 1.4，pclm = 1.34169，pvag = 0，pdiblc2 = 0.00268339，lvth0 = -0.000569301，delta = 0.01 |
| SS | level = 54，cg_p = 20.7108，vth0_V = 0.447587，vdd_V = 0.9，toxe_nm = 1.4，dlc_nm = 4.5，u0 = 249.853，vsat = 94172.2，ua_nm = 0.45，ub_e18 = 0.495714，rdsw = 90，lint_nm = 0，voff = -0.131418，nfactor = 1.8，eta0 = 0.01，dsub = 1.4，pclm = 1.31387，pvag = 0，pdiblc2 = 0.00262774，lvth0 = 0.000402692，delta = 0.01 |

### pch

<!-- pdk:model/pch -->
标准阈值 PMOS，BSIM4 4.8.1，SPICE Level 54。vth0_V 是有符号模型参数。u0 单位 cm²/(V·s)，vsat 单位 m/s，ua_nm 和 lint_nm 乘 1e-9，ub_e18 乘 1e-18，cg_p 是 CGSO、CGDO 的等效值，单位 pF/m。
<!-- /pdk -->

| 工艺角 | 模型参数 |
| --- | --- |
| TT | level = 54，cg_p = 23.113，vth0_V = -0.428029，vdd_V = 0.9，toxe_nm = 1.4，dlc_nm = 4.5，u0 = 154.305，vsat = 90312.8，ua_nm = 1.15，ub_e18 = 0.437085，rdsw = 90，lint_nm = 0，voff = -0.13271，nfactor = 1.8，eta0 = 0.01，dsub = 1.4，pclm = 1.33577，pvag = 0，pdiblc2 = 0.00267154，lvth0 = 0.00397464，delta = 0.01 |
| FF | level = 54，cg_p = 25.768，vth0_V = -0.412125，vdd_V = 0.9，toxe_nm = 1.4，dlc_nm = 4.5，u0 = 160.224，vsat = 90401，ua_nm = 1.15，ub_e18 = 0.382821，rdsw = 90，lint_nm = 0，voff = -0.137506，nfactor = 1.8，eta0 = 0.01，dsub = 1.4，pclm = 1.34169，pvag = 0，pdiblc2 = 0.00268339，lvth0 = 0.00448684，delta = 0.01 |
| SS | level = 54，cg_p = 20.7108，vth0_V = -0.444902，vdd_V = 0.9，toxe_nm = 1.4，dlc_nm = 4.5，u0 = 150.48，vsat = 90081.9，ua_nm = 1.15，ub_e18 = 0.495714，rdsw = 90，lint_nm = 0，voff = -0.131418，nfactor = 1.8，eta0 = 0.01，dsub = 1.4，pclm = 1.31387，pvag = 0，pdiblc2 = 0.00262774，lvth0 = 0.00344577，delta = 0.01 |

### rpoly

<!-- pdk:model/rpoly -->
方阻模型。阻值为 rsh_ohm × L/W，L 为接触中心距。标称角下例应为 400 Ω。

`Rtest x 0 rpoly L=4u W=1u`
<!-- /pdk -->

| 工艺角 | 模型参数 |
| --- | --- |
| TT | rsh_ohm = 100 |
| FF | rsh_ohm = 90 |
| SS | rsh_ohm = 110 |

### nch_lvt

<!-- pdk:model/nch_lvt -->
低阈值 NMOS，BSIM4 4.8.1，SPICE Level 54。vth0_V 是有符号模型参数。u0 单位 cm²/(V·s)，vsat 单位 m/s，ua_nm 和 lint_nm 乘 1e-9，ub_e18 乘 1e-18，cg_p 是 CGSO、CGDO 的等效值，单位 pF/m。该变体将阈值绝对值偏移 80 mV。
<!-- /pdk -->

| 工艺角 | 模型参数 |
| --- | --- |
| TT | level = 54，cg_p = 23.113，vth0_V = 0.351601，vdd_V = 0.9，toxe_nm = 1.4，dlc_nm = 4.5，u0 = 260.257，vsat = 94517.7，ua_nm = 0.45，ub_e18 = 0.437085，rdsw = 90，lint_nm = 0，voff = -0.13271，nfactor = 1.8，eta0 = 0.01，dsub = 1.4，pclm = 1.33577，pvag = 0，pdiblc2 = 0.00267154，lvth0 = -1.77718e-05，delta = 0.01 |
| FF | level = 54，cg_p = 25.768，vth0_V = 0.335625，vdd_V = 0.9，toxe_nm = 1.4，dlc_nm = 4.5，u0 = 270.724，vsat = 93886.5，ua_nm = 0.45，ub_e18 = 0.382821，rdsw = 90，lint_nm = 0，voff = -0.137506，nfactor = 1.8，eta0 = 0.01，dsub = 1.4，pclm = 1.34169，pvag = 0，pdiblc2 = 0.00268339，lvth0 = -0.000569301，delta = 0.01 |
| SS | level = 54，cg_p = 20.7108，vth0_V = 0.367587，vdd_V = 0.9，toxe_nm = 1.4，dlc_nm = 4.5，u0 = 249.853，vsat = 94172.2，ua_nm = 0.45，ub_e18 = 0.495714，rdsw = 90，lint_nm = 0，voff = -0.131418，nfactor = 1.8，eta0 = 0.01，dsub = 1.4，pclm = 1.31387，pvag = 0，pdiblc2 = 0.00262774，lvth0 = 0.000402692，delta = 0.01 |

### pch_lvt

<!-- pdk:model/pch_lvt -->
低阈值 PMOS，BSIM4 4.8.1，SPICE Level 54。vth0_V 是有符号模型参数。u0 单位 cm²/(V·s)，vsat 单位 m/s，ua_nm 和 lint_nm 乘 1e-9，ub_e18 乘 1e-18，cg_p 是 CGSO、CGDO 的等效值，单位 pF/m。该变体将阈值绝对值偏移 80 mV。
<!-- /pdk -->

| 工艺角 | 模型参数 |
| --- | --- |
| TT | level = 54，cg_p = 23.113，vth0_V = -0.348029，vdd_V = 0.9，toxe_nm = 1.4，dlc_nm = 4.5，u0 = 154.305，vsat = 90312.8，ua_nm = 1.15，ub_e18 = 0.437085，rdsw = 90，lint_nm = 0，voff = -0.13271，nfactor = 1.8，eta0 = 0.01，dsub = 1.4，pclm = 1.33577，pvag = 0，pdiblc2 = 0.00267154，lvth0 = 0.00397464，delta = 0.01 |
| FF | level = 54，cg_p = 25.768，vth0_V = -0.332125，vdd_V = 0.9，toxe_nm = 1.4，dlc_nm = 4.5，u0 = 160.224，vsat = 90401，ua_nm = 1.15，ub_e18 = 0.382821，rdsw = 90，lint_nm = 0，voff = -0.137506，nfactor = 1.8，eta0 = 0.01，dsub = 1.4，pclm = 1.34169，pvag = 0，pdiblc2 = 0.00268339，lvth0 = 0.00448684，delta = 0.01 |
| SS | level = 54，cg_p = 20.7108，vth0_V = -0.364902，vdd_V = 0.9，toxe_nm = 1.4，dlc_nm = 4.5，u0 = 150.48，vsat = 90081.9，ua_nm = 1.15，ub_e18 = 0.495714，rdsw = 90，lint_nm = 0，voff = -0.131418，nfactor = 1.8，eta0 = 0.01，dsub = 1.4，pclm = 1.31387，pvag = 0，pdiblc2 = 0.00262774，lvth0 = 0.00344577，delta = 0.01 |

### nch_hvt

<!-- pdk:model/nch_hvt -->
高阈值 NMOS，BSIM4 4.8.1，SPICE Level 54。vth0_V 是有符号模型参数。u0 单位 cm²/(V·s)，vsat 单位 m/s，ua_nm 和 lint_nm 乘 1e-9，ub_e18 乘 1e-18，cg_p 是 CGSO、CGDO 的等效值，单位 pF/m。该变体将阈值绝对值偏移 80 mV。
<!-- /pdk -->

| 工艺角 | 模型参数 |
| --- | --- |
| TT | level = 54，cg_p = 23.113，vth0_V = 0.511601，vdd_V = 0.9，toxe_nm = 1.4，dlc_nm = 4.5，u0 = 260.257，vsat = 94517.7，ua_nm = 0.45，ub_e18 = 0.437085，rdsw = 90，lint_nm = 0，voff = -0.13271，nfactor = 1.8，eta0 = 0.01，dsub = 1.4，pclm = 1.33577，pvag = 0，pdiblc2 = 0.00267154，lvth0 = -1.77718e-05，delta = 0.01 |
| FF | level = 54，cg_p = 25.768，vth0_V = 0.495625，vdd_V = 0.9，toxe_nm = 1.4，dlc_nm = 4.5，u0 = 270.724，vsat = 93886.5，ua_nm = 0.45，ub_e18 = 0.382821，rdsw = 90，lint_nm = 0，voff = -0.137506，nfactor = 1.8，eta0 = 0.01，dsub = 1.4，pclm = 1.34169，pvag = 0，pdiblc2 = 0.00268339，lvth0 = -0.000569301，delta = 0.01 |
| SS | level = 54，cg_p = 20.7108，vth0_V = 0.527587，vdd_V = 0.9，toxe_nm = 1.4，dlc_nm = 4.5，u0 = 249.853，vsat = 94172.2，ua_nm = 0.45，ub_e18 = 0.495714，rdsw = 90，lint_nm = 0，voff = -0.131418，nfactor = 1.8，eta0 = 0.01，dsub = 1.4，pclm = 1.31387，pvag = 0，pdiblc2 = 0.00262774，lvth0 = 0.000402692，delta = 0.01 |

### pch_hvt

<!-- pdk:model/pch_hvt -->
高阈值 PMOS，BSIM4 4.8.1，SPICE Level 54。vth0_V 是有符号模型参数。u0 单位 cm²/(V·s)，vsat 单位 m/s，ua_nm 和 lint_nm 乘 1e-9，ub_e18 乘 1e-18，cg_p 是 CGSO、CGDO 的等效值，单位 pF/m。该变体将阈值绝对值偏移 80 mV。
<!-- /pdk -->

| 工艺角 | 模型参数 |
| --- | --- |
| TT | level = 54，cg_p = 23.113，vth0_V = -0.508029，vdd_V = 0.9，toxe_nm = 1.4，dlc_nm = 4.5，u0 = 154.305，vsat = 90312.8，ua_nm = 1.15，ub_e18 = 0.437085，rdsw = 90，lint_nm = 0，voff = -0.13271，nfactor = 1.8，eta0 = 0.01，dsub = 1.4，pclm = 1.33577，pvag = 0，pdiblc2 = 0.00267154，lvth0 = 0.00397464，delta = 0.01 |
| FF | level = 54，cg_p = 25.768，vth0_V = -0.492125，vdd_V = 0.9，toxe_nm = 1.4，dlc_nm = 4.5，u0 = 160.224，vsat = 90401，ua_nm = 1.15，ub_e18 = 0.382821，rdsw = 90，lint_nm = 0，voff = -0.137506，nfactor = 1.8，eta0 = 0.01，dsub = 1.4，pclm = 1.34169，pvag = 0，pdiblc2 = 0.00268339，lvth0 = 0.00448684，delta = 0.01 |
| SS | level = 54，cg_p = 20.7108，vth0_V = -0.524902，vdd_V = 0.9，toxe_nm = 1.4，dlc_nm = 4.5，u0 = 150.48，vsat = 90081.9，ua_nm = 1.15，ub_e18 = 0.495714，rdsw = 90，lint_nm = 0，voff = -0.131418，nfactor = 1.8，eta0 = 0.01，dsub = 1.4，pclm = 1.31387，pvag = 0，pdiblc2 = 0.00262774，lvth0 = 0.00344577，delta = 0.01 |

### mom

<!-- pdk:model/mom -->
边缘电容近似。C（fF）= (m − 1) × (l − 0.4) × edge_ff_um。各角共用相同系数。网表以 l_um 表示 µm 数值，以 nfinger 传递总指数量，避免与并联倍数混淆。下例约 2.16 fF。

`X1 a b mom l_um=4 nfinger=4`
<!-- /pdk -->

| 工艺角 | 模型参数 |
| --- | --- |
| TT | edge_ff_um = 0.2 |
| FF | edge_ff_um = 0.2 |
| SS | edge_ff_um = 0.2 |

<a id="sec-5"></a>

## 5. 原理图符号与参数化版图

### nch · symbol

<!-- pdk:symbol/nch -->
标准阈值 NMOS，上端为漏极 D，左侧是栅极，右侧为体端。反相器中体端接 `vss`。原理图 w、l 采用带单位后缀的长度值，例如 `1u` 和 `0.2u`，版图对应数值为 1 和 0.2 µm。
<!-- /pdk -->

端口顺序 `D G S B` · CDF 默认值 `w=1u, l=0.2u` · 视图 `symbol, spectre, auCdl, auLvs`

![nch 结构与尺寸](manual/symbol/nch.svg)

### pch · symbol

<!-- pdk:symbol/pch -->
标准阈值 PMOS，上端为源极 S，左侧是栅极，右侧为体端。反相器中体端接 `vdd`。原理图 w、l 采用带单位后缀的长度值，例如 `1u` 和 `0.2u`，版图对应数值为 1 和 0.2 µm。
<!-- /pdk -->

端口顺序 `D G S B` · CDF 默认值 `w=1u, l=0.2u` · 视图 `symbol, spectre, auCdl, auLvs`

![pch 结构与尺寸](manual/symbol/pch.svg)

### nch_lvt · symbol

<!-- pdk:symbol/nch_lvt -->
低阈值 NMOS，上端为漏极 D，左侧是栅极，右侧为体端。反相器中体端接 `vss`。原理图 w、l 采用带单位后缀的长度值，例如 `1u` 和 `0.2u`，版图对应数值为 1 和 0.2 µm。
<!-- /pdk -->

端口顺序 `D G S B` · CDF 默认值 `w=1u, l=0.2u` · 视图 `symbol, spectre, auCdl, auLvs`

![nch_lvt 结构与尺寸](manual/symbol/nch_lvt.svg)

### pch_lvt · symbol

<!-- pdk:symbol/pch_lvt -->
低阈值 PMOS，上端为源极 S，左侧是栅极，右侧为体端。反相器中体端接 `vdd`。原理图 w、l 采用带单位后缀的长度值，例如 `1u` 和 `0.2u`，版图对应数值为 1 和 0.2 µm。
<!-- /pdk -->

端口顺序 `D G S B` · CDF 默认值 `w=1u, l=0.2u` · 视图 `symbol, spectre, auCdl, auLvs`

![pch_lvt 结构与尺寸](manual/symbol/pch_lvt.svg)

### nch_hvt · symbol

<!-- pdk:symbol/nch_hvt -->
高阈值 NMOS，上端为漏极 D，左侧是栅极，右侧为体端。反相器中体端接 `vss`。原理图 w、l 采用带单位后缀的长度值，例如 `1u` 和 `0.2u`，版图对应数值为 1 和 0.2 µm。
<!-- /pdk -->

端口顺序 `D G S B` · CDF 默认值 `w=1u, l=0.2u` · 视图 `symbol, spectre, auCdl, auLvs`

![nch_hvt 结构与尺寸](manual/symbol/nch_hvt.svg)

### pch_hvt · symbol

<!-- pdk:symbol/pch_hvt -->
高阈值 PMOS，上端为源极 S，左侧是栅极，右侧为体端。反相器中体端接 `vdd`。原理图 w、l 采用带单位后缀的长度值，例如 `1u` 和 `0.2u`，版图对应数值为 1 和 0.2 µm。
<!-- /pdk -->

端口顺序 `D G S B` · CDF 默认值 `w=1u, l=0.2u` · 视图 `symbol, spectre, auCdl, auLvs`

![pch_hvt 结构与尺寸](manual/symbol/pch_hvt.svg)

### rpoly · symbol

<!-- pdk:symbol/rpoly -->
双端多晶硅电阻。A 在上，B 在下。w 为条宽，l 为两接触中心的距离。原理图使用带单位后缀的长度，默认方块数为 4。
<!-- /pdk -->

端口顺序 `A B` · CDF 默认值 `w=1u, l=4u` · 视图 `symbol, spectre, auCdl, auLvs`

![rpoly 结构与尺寸](manual/symbol/rpoly.svg)

### mom · symbol

<!-- pdk:symbol/mom -->
双端插指电容。A 在上，B 在下。l 输入以 µm 为单位的数值，m 输入两端合计指数量。例 `l=4 m=5` 对应网表 `l_um=4 nfinger=5`。不要把 m 当作并联倍数。
<!-- /pdk -->

端口顺序 `A B` · CDF 默认值 `l=4, m=4` · 视图 `symbol, spectre, auCdl, auLvs`

![mom 结构与尺寸](manual/symbol/mom.svg)

### nch · layout

<!-- pdk:pcell/nch -->
标准阈值单指 NMOS，放在 N 阱外，不放置阈值标记。w 为沟道宽度（默认 1 µm），l 为栅长（默认 0.2 µm）。测试实例取 w = 1 µm，l = 0.2 µm。左源右漏，栅上下延伸。接触孔上沿距有源区底边 0.6 µm，减小 w 时须保留接触覆盖并复查布线。
<!-- /pdk -->

端口 `D G S B` · 标记层 `无`

![nch 结构与尺寸](manual/pcell/nch.svg)

### pch · layout

<!-- pdk:pcell/pch -->
标准阈值单指 PMOS，由顶层 N 阱完整覆盖，不放置阈值标记。w 为沟道宽度（默认 1 µm），l 为栅长（默认 0.2 µm）。测试实例取 w = 2 µm，l = 0.2 µm。左源右漏，栅上下延伸。接触孔上沿距有源区底边 0.6 µm，减小 w 时须保留接触覆盖并复查布线。
<!-- /pdk -->

端口 `D G S B` · 标记层 `无`

![pch 结构与尺寸](manual/pcell/pch.svg)

### rpoly · layout

<!-- pdk:pcell/rpoly -->
双端多晶硅条。w 为条宽，默认 1 µm。l 为接触中心距，默认 4 µm。测试取 w = 1 µm，l = 2 或 4 µm。两端各有独立金属焊盘，修改尺寸后应检查接触覆盖和金属间距。
<!-- /pdk -->

端口 `A B` · 标记层 `RES`

![rpoly 结构与尺寸](manual/pcell/rpoly.svg)

### nch_lvt · layout

<!-- pdk:pcell/nch_lvt -->
低阈值单指 NMOS，放在 N 阱外，用 LVT 覆盖有源区。w 为沟道宽度（默认 1 µm），l 为栅长（默认 0.2 µm）。测试实例取 w = 1 µm，l = 0.2 µm。左源右漏，栅上下延伸。接触孔上沿距有源区底边 0.6 µm，减小 w 时须保留接触覆盖并复查布线。
<!-- /pdk -->

端口 `D G S B` · 标记层 `LVT`

![nch_lvt 结构与尺寸](manual/pcell/nch_lvt.svg)

### pch_lvt · layout

<!-- pdk:pcell/pch_lvt -->
低阈值单指 PMOS，由顶层 N 阱完整覆盖，用 LVT 覆盖有源区。w 为沟道宽度（默认 1 µm），l 为栅长（默认 0.2 µm）。测试实例取 w = 2 µm，l = 0.2 µm。左源右漏，栅上下延伸。接触孔上沿距有源区底边 0.6 µm，减小 w 时须保留接触覆盖并复查布线。
<!-- /pdk -->

端口 `D G S B` · 标记层 `LVT`

![pch_lvt 结构与尺寸](manual/pcell/pch_lvt.svg)

### nch_hvt · layout

<!-- pdk:pcell/nch_hvt -->
高阈值单指 NMOS，放在 N 阱外，用 HVT 覆盖有源区。w 为沟道宽度（默认 1 µm），l 为栅长（默认 0.2 µm）。测试实例取 w = 1 µm，l = 0.2 µm。左源右漏，栅上下延伸。接触孔上沿距有源区底边 0.6 µm，减小 w 时须保留接触覆盖并复查布线。
<!-- /pdk -->

端口 `D G S B` · 标记层 `HVT`

![nch_hvt 结构与尺寸](manual/pcell/nch_hvt.svg)

### pch_hvt · layout

<!-- pdk:pcell/pch_hvt -->
高阈值单指 PMOS，由顶层 N 阱完整覆盖，用 HVT 覆盖有源区。w 为沟道宽度（默认 1 µm），l 为栅长（默认 0.2 µm）。测试实例取 w = 2 µm，l = 0.2 µm。左源右漏，栅上下延伸。接触孔上沿距有源区底边 0.6 µm，减小 w 时须保留接触覆盖并复查布线。
<!-- /pdk -->

端口 `D G S B` · 标记层 `HVT`

![pch_hvt 结构与尺寸](manual/pcell/pch_hvt.svg)

### mom · layout

<!-- pdk:pcell/mom -->
M2 单层插指电容。l 从母线内沿量到指尖，默认 4 µm，须大于 0.4 µm。m 为两极合计指数量，默认 4，须为不小于 2 的整数。指宽、横向间距和端部间距均为 0.4 µm。取 l = 4、m = 5 时下母线连三指，上母线连两指。
<!-- /pdk -->

端口 `A B` · 标记层 `MOM`

![mom 结构与尺寸](manual/pcell/mom.svg)

<a id="sec-6"></a>

## 6. 设计规则检查（DRC）

### OD.W

<!-- pdk:drc/OD.W -->
逐个测量 OD 矩形的短边，等于下限时通过。若违规，扩大有源区并复查接触位置。
<!-- /pdk -->

**OD** · width · 最小值 **0.5 µm**

![OD.W 结构与尺寸](manual/drc/OD.W.svg)

### PO.W

<!-- pdk:drc/PO.W -->
逐个测量 PO 矩形的短边，等于下限时通过。若违规，检查栅长或多晶硅桥宽，不要在未复核模型时直接修改栅长。
<!-- /pdk -->

**PO** · width · 最小值 **0.028 µm**

![PO.W 结构与尺寸](manual/drc/PO.W.svg)

### CT.W

<!-- pdk:drc/CT.W -->
逐个测量 CT 矩形的短边，等于下限时通过。若违规，增大接触孔短边并复查金属包围。
<!-- /pdk -->

**CT** · width · 最小值 **0.19 µm**

![CT.W 结构与尺寸](manual/drc/CT.W.svg)

### M1.W

<!-- pdk:drc/M1.W -->
逐个测量 M1 矩形的短边，等于下限时通过。若违规，加宽窄线或端部金属并复查线间距。
<!-- /pdk -->

**M1** · width · 最小值 **0.3 µm**

![M1.W 结构与尺寸](manual/drc/M1.W.svg)

### NW.W

<!-- pdk:drc/NW.W -->
逐个测量 NW 矩形的短边，等于下限时通过。若违规，扩展阱区并确保完整覆盖 PMOS。
<!-- /pdk -->

**NW** · width · 最小值 **0.5 µm**

![NW.W 结构与尺寸](manual/drc/NW.W.svg)

### M1.S

<!-- pdk:drc/M1.S -->
技术库启用后，M1 矩形重叠或共享非零长度边时视为同一导体。对不同导体的每对矩形分别计算水平和垂直投影净距，取较大者。若两方向均不足，移动其中一根线并重新检查引脚连接。未启用技术库时按每对矩形检查。
<!-- /pdk -->

**M1** · spacing · 最小值 **0.15 µm**

![M1.S 结构与尺寸](manual/drc/M1.S.svg)

### RES.W

<!-- pdk:drc/RES.W -->
逐个测量 RES 矩形的短边，等于下限时通过。若违规，扩大识别标记并复核与电阻条的对应关系。
<!-- /pdk -->

**RES** · width · 最小值 **0.4 µm**

![RES.W 结构与尺寸](manual/drc/RES.W.svg)

### M1.ENC.CT

<!-- pdk:drc/M1.ENC.CT -->
每个 CT 必须由同一个 M1 矩形完整包围。测量左、右、上、下四边的余量，最小值决定是否通过。应延伸不足一侧的金属，不能拼接多个矩形代替。
<!-- /pdk -->

**M1 / CT** · enclosure · 最小值 **0.08 µm**

![M1.ENC.CT 结构与尺寸](manual/drc/M1.ENC.CT.svg)

### M2.W

<!-- pdk:drc/M2.W -->
逐个测量 M2 矩形的短边，等于下限时通过。若违规，检查电容指宽与母线宽度，修改后复核指间距。
<!-- /pdk -->

**M2** · width · 最小值 **0.3 µm**

![M2.W 结构与尺寸](manual/drc/M2.W.svg)

### M2.S

<!-- pdk:drc/M2.S -->
M2 上重叠或共享非零长度边的矩形组成同一导体，MOM 的指与对应母线按此合并。对不同导体间每对矩形取水平和垂直投影净距的较大值。若不足，增大相邻电极间距。仅角点相接不能形成有效连接。同一导体的凹槽与电极短接需另行检查。
<!-- /pdk -->

**M2** · spacing · 最小值 **0.2 µm**

![M2.S 结构与尺寸](manual/drc/M2.S.svg)

### V1.W

<!-- pdk:drc/V1.W -->
检查 V1 切孔矩形短边。若小于限值，应恢复标准通孔尺寸，并重新检查上下层金属包围。
<!-- /pdk -->

**V1** · width · 最小值 **0.2 µm**

![V1.W 结构与尺寸](manual/drc/V1.W.svg)

### V1.S

<!-- pdk:drc/V1.S -->
按两个 V1 矩形水平和垂直投影净距的较大值判定。阵列孔间距从孔边到孔边测量。若不足，移动孔中心并同步调整两侧金属。
<!-- /pdk -->

**V1** · spacing · 最小值 **0.2 µm**

![V1.S 结构与尺寸](manual/drc/V1.S.svg)

### M1.ENC.V1

<!-- pdk:drc/M1.ENC.V1 -->
检查每个 V1 的四边是否由同一 M1 矩形完整包围，最窄侧决定结果。若违规，延长该侧 M1 金属并检查邻线间距。
<!-- /pdk -->

**M1 / V1** · enclosure · 最小值 **0.1 µm**

![M1.ENC.V1 结构与尺寸](manual/drc/M1.ENC.V1.svg)

### M2.ENC.V1

<!-- pdk:drc/M2.ENC.V1 -->
检查每个 V1 的四边是否由同一 M2 矩形完整包围，最窄侧决定结果。若违规，延长该侧 M2 金属并检查邻线间距。
<!-- /pdk -->

**M2 / V1** · enclosure · 最小值 **0.1 µm**

![M2.ENC.V1 结构与尺寸](manual/drc/M2.ENC.V1.svg)

<a id="sec-7"></a>

## 7. 版图与原理图比对（LVS）

### nch

<!-- pdk:lvs/nch -->
放在 N 阱外，不放置阈值标记。体端按测试结构接 `0`。若类型不符，检查有源区是否跨阱边界或叠加多个标记。
<!-- /pdk -->

OD × PO，NW 判极性，阈值标记，CT/M1 连通，体端隐式，比较 W/L 与固定端口。

### pch

<!-- pdk:lvs/pch -->
由顶层 N 阱完整覆盖，不放置阈值标记。体端按测试结构接 `vdd`。若类型不符，检查有源区是否跨阱边界或叠加多个标记。
<!-- /pdk -->

OD × PO，NW 判极性，阈值标记，CT/M1 连通，体端隐式，比较 W/L 与固定端口。

### rpoly

<!-- pdk:lvs/rpoly -->
核对电阻标记、接触中心距和条宽。标记应完整覆盖两接触中心之间的条带。若识别失败，检查两端金属是否相连。
<!-- /pdk -->

PO 宽度、两个 CT 中心距、M1 分离及标记，比较 W/L。

### nch_lvt

<!-- pdk:lvs/nch_lvt -->
放在 N 阱外，用 LVT 覆盖有源区。体端按测试结构接 `0`。若类型不符，检查有源区是否跨阱边界或叠加多个标记。
<!-- /pdk -->

OD × PO，NW 判极性，阈值标记，CT/M1 连通，体端隐式，比较 W/L 与固定端口。

### pch_lvt

<!-- pdk:lvs/pch_lvt -->
由顶层 N 阱完整覆盖，用 LVT 覆盖有源区。体端按测试结构接 `vdd`。若类型不符，检查有源区是否跨阱边界或叠加多个标记。
<!-- /pdk -->

OD × PO，NW 判极性，阈值标记，CT/M1 连通，体端隐式，比较 W/L 与固定端口。

### nch_hvt

<!-- pdk:lvs/nch_hvt -->
放在 N 阱外，用 HVT 覆盖有源区。体端按测试结构接 `0`。若类型不符，检查有源区是否跨阱边界或叠加多个标记。
<!-- /pdk -->

OD × PO，NW 判极性，阈值标记，CT/M1 连通，体端隐式，比较 W/L 与固定端口。

### pch_hvt

<!-- pdk:lvs/pch_hvt -->
由顶层 N 阱完整覆盖，用 HVT 覆盖有源区。体端按测试结构接 `vdd`。若类型不符，检查有源区是否跨阱边界或叠加多个标记。
<!-- /pdk -->

OD × PO，NW 判极性，阈值标记，CT/M1 连通，体端隐式，比较 W/L 与固定端口。

### mom

<!-- pdk:lvs/mom -->
由 M2 矩形反算指长与总指数量，验证两母线交替接指和标记边界。缺指、指尖碰到对侧母线或误把交叠长度当作 l 会造成不一致。
<!-- /pdk -->

M2 双母线与交错金属指，标记覆盖，比较实际指长 l 与总指数量 m。

<a id="sec-8"></a>

## 8. 寄生提取（PEX）

<!-- pdk:pex -->
反相器基准对的四根直线 M1 走线做集总估算。取矩形长边 L 和短边 W（µm），串联电阻为 2 × L/W Ω，内侧节点接地电容为 0.5 × L × W fF。体端保持理想连接。例如 2 µm × 0.4 µm 的直线对应 10 Ω 和 0.4 fF。

在运行目录对比 `inv_svt_tt_pre.sp` 和 `inv_svt_tt_post.sp`，后者引入 `wire_` 内部节点。该反相器未建模耦合、衬底、通孔和分布效应。独立无源器件的 DC 或 AC 测试不包含此回标。

### 双层互连与电流镜

跨库电流镜使用独立的分段模型。M1、M2 的方阻分别取 2、1 Ω，每平方微米对地电容分别取 0.5、0.3 fF，每个 V1 串联 1 Ω。模型按金属并集划分矩形，沿长轴分段，在接入点、中心和通孔处分配节点。估算不同网络的平行边和上下层重叠耦合。忽略横向电阻、屏蔽和衬底效应。参数仅供流程测试。

在 report.json 的 mirror.pex 中查看 SPICE 元件和汇总值。DC 扫描只验证稳态电流，耦合电容另用平行线和重叠线的独立计算值校验。反相器继续使用前述集总模型。
<!-- /pdk -->

<a id="sec-9"></a>

## 9. 验证与限制

<!-- pdk:validation -->
运行第 2 节的 test 命令后，先看 oa.log 是否完成生成，再核对各版图同名的图形文件及 report.json。规则边界分别检查限值下方、恰好等于和上方，mock28 完整技术库的偏移量为一个制造网格（0.001 µm），未启用技术库时用 0.0005 µm 做数值测试。LVS 通过错宽或缺标记等反例验证诊断能力。

反相器在 0.9 V、5 fF 条件下检查高低电平和双向半电源传播延迟。延迟应为正且小于 1 ns，回标后应增加。报告中 pre_ps、post_ps 表示输出下降，rise 前缀表示上升。若包含无源器件，电阻以 1 V 直流测量，电容以 1 MHz、1 V 小信号电流换算。该组测试采用固定结构。未验证统计失配与可靠性。

启用 Technology 时，回归先将反相器、无源测试结构和真实标准通孔实例组合为 `stream_check`，以同一映射表导出 out.gds，再导入独立的 OA 库并重新导出 back.gds。KLayout 分别核对两份 GDS 的根单元、DBU、图层号和 datatype，以及逐层展开后的每个矩形坐标和重复数量。参考图形来自 OA 回读文件，Via 参考来自切孔尺寸和包围规则。详见 report.json 的 gds 条目和 out.log、in.log、back.log。导入时 XSTRM-75 提示以只读方式绑定技术库，仍需检查每层计数。

当前只验证 drawing 用途与矩形几何。导出时展开 PCell 和 Via，不保证跨库保留可编辑参数，也未覆盖文本、引脚、电气网络和任意多边形。

启用原理图模块后，检查 views.txt 中各停止视图的引脚和每个 .oa 文件的实例连接。OCEAN 从保存的原理图生成 Spectre 网表。SI 的 auCdl 引擎分别使用 auCdl 和 auLvs 停止视图，生成 .cdl 和 .lvs 两份 CDL 格式源网表。逐实例核对器件名、端口次序及参数。本机独立 auLvs 后端缺少运行函数。完整门禁另用 Calibre 对 auCdl 源网表和补充端口文字的 GDS 副本进行 LVS。vdd、vss 使用虚拟连接，无法证明实体体接触及电源网络连续。

在 TT 下，Spectre 对三种反相器进行直流端点检查，并对无源测试结构做交流测量。报告见 schematic.tt。反相器的 .from_oa.inc 由重开原理图后的连接生成，vss 映射到节点 0。它用于与版图器件比对和 Spectre 多角前仿。后仿使用版图提取网表。无源结构分别将原理图与版图识别结果对照同一组尺寸和端口要求。

### vlink 实机门禁

从项目根目录运行 `tools/accept-pdk.sh mock28`。脚本在独立的无界面 Virtuoso 会话中加载建库及验收 SKILL 文件。打开验收工作区的 `acceptance_array/layout` 可以检查两列器件。左列使用默认参数，右列使用改参值。每个实例均需能重新打开，具有实际求值图形，且读回参数和外框变化符合测试预期。

对全部原理图执行连接检查、保存和 JSON、CDL 导出。以 inv_svt 额外核对一次 vlink 的 Spectre 磁盘导出，其他电路的 Spectre 网表由 OCEAN 验证。GDS 导出使用带布线的 stream_check。验收阵列本身用于器件求值检查，不参与电路级 LVS。所有检查通过后在 `python3 -m pdksdk paths mock28` 打印的本机目录中查看 verified/ACCEPTED 指向版本的 report.json。普通 test 只更新 LATEST，不能代替本次验收结果。

### 验收证据与能力缺口

使用 `python3 -m pdksdk audit mock28 --missing` 查询未测项及失败项。用 `python3 -m pdksdk coverage mock28 --drc` 分别查看规则资料和边界测试。执行 `python3 -m pdksdk consistency mock28` 会在临时目录生成文件并核对各角模型、视图和技术库。上述查询不启动 Virtuoso。

实机验收对同一个默认实例执行参数编辑，再恢复为显式默认值。每阶段都保存并重新打开，按层核对矩形坐标和数量。实测记录与当前输入版本不符时显示未测。验收逐器件核对 OA 引脚和各角性能曲线。

### 跨库电流镜与表征

mirror12 在 10 µA 下扫描 0.05 至 0.9 V，步长 50 mV。以最接近参考漏压的点检查 1∶2 电流比误差不超过 3%，其余点检查正值、单调性和上界。电流镜受沟道长度调制影响，两管漏压不同时电流比会变化。体端采用逻辑接入点。

在 27 °C、W/L=1/0.028 µm、零体偏置下扫描 Id–Vg 和 Id–Vd。步长 25 mV，固定端电压绝对值为 0.9 V。Spectre 检查单调性、导数及 Ion 回归点。基准来自本库模型。LVT 与 HVT 按阈值偏移构造，未作独立校准。

[五级环振](qa/e2e/ring5/README.md) 检查三个角的轻重载速度、占空比、摆幅及稳定性。[五管 OTA](qa/e2e/ota5t/README.md) 采用 1 pF 负载，检查 DRC、LVS、xRC 和前后仿。前仿相对本库基准要求电流和单位增益频率偏差小于 5%，增益偏差小于 0.5 dB，静态输出偏差小于 15 mV。仅用于固定测试条件下的回归。
<!-- /pdk -->

本机验收状态可用 `python3 -m pdksdk audit mock28 --missing` 查询。

<a id="sec-10"></a>

## 10. 变更与来源

**`00-base.json`**　28 nm，0.9 V 平面 CMOS，标准阈值器件与两层布线。来源为原创 BSIM4 教学模型，低高阈值按假设偏移。按本机仿真的器件与电路行为校准。。

**`10-resistor.json`**　增加双端条形电阻，验证两个长宽比的阻值。来源为原创矩形测试结构，方阻为假设值。

**`20-enclosure.json`**　金属对接触孔四边至少包围 0.08 微米。来源为原创测试限制。

**`30-corners.json`**　快慢角覆盖全部器件，比较传播延迟和电阻。来源为独立合成快慢角与等效栅重叠电容，非统计模型。

**`40-vt.json`**　增加 LVT/HVT NMOS 和 PMOS，通过标记层区分，验证延迟排序。来源为原创 BSIM4 教学模型，低高阈值按假设偏移。按本机仿真的器件与电路行为校准。。

**`50-mom.json`**　双端 MOM 电容，验证实际指长 l 和总指数量 m 对电容的影响。来源为原创单层示例，边缘电容系数是假设值，未标定。

**`60-technology.json`**　定义制造网格、GDS 映射、显示包与双层布线，并验证标准通孔及 GDS 往返。来源为mini 独立流程示例，映射、颜色与尺寸仅用于本库。

**`70-schematic.json`**　为全部原语生成带 CDF 的 OA 符号和停止视图，验证反相器与无源器件原理图。来源为原创符号和连线，调用本机 Cadence basic 引脚及原生网表工具。
