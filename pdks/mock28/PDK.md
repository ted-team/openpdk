# mock28 工艺设计手册

文档规范 v1 · 17 个图层 · 3 个工艺角 · 44 条 DRC 规则

[1 工艺概览](#sec-1)　[2 安装与使用](#sec-2)　[3 层定义](#sec-3)　[4 模型与工艺角](#sec-4)　[5 原理图符号与参数化版图](#sec-5)　[6 设计规则检查（DRC）](#sec-6)　[7 版图与原理图比对（LVS）](#sec-7)　[8 寄生提取（PEX）](#sec-8)　[9 验证与限制](#sec-9)　[10 质量保证（QA）与实测结果](#sec-10)　[11 变更与来源](#sec-11)

<a id="sec-1"></a>

## 1. 工艺概览

<!-- pdk:overview -->
mock28 是基于 28 nm 级自洽平面 CMOS 规则（标称供电 0.9 V，最小栅长 `PO.W = 0.028 µm`）的开源模拟 PDK。它提供 17 个物理与标记层、4 层布线金属（M1–M4）、NP/PP 注入层、多指多孔 MOS/多晶硅电阻/多层叠层 MOM 电容 PCell、标准衬底/阱接触通孔（M1_NW/M1_SUB）与保护环模板（NTAP_RING/PTAP_RING）、统一 CDF 交互回调（Layout XL 就绪）以及无虚拟连接的实体衬底 Calibre DRC/LVS/xRC 规则。

**使用边界**　器件模型采用原创 BSIM4 4.8.1 合成参数，未对晶圆流片数据标定，不具备商业制程量产签核资格。几何单位为 µm，CDF 与 PCell 均支持带单位字符串（如 `1u`、`0.028u`）并自动对齐制造网格 0.001 µm。电容以 fF、阻值以 Ω 表示。
<!-- /pdk -->

<a id="sec-2"></a>

## 2. 安装与使用

<!-- pdk:usage -->
[Calibre 使用说明](README.md#calibre-规则) 列出 [DRC](oa/Calibre/drc/mock28.drc)、[LVS](oa/Calibre/lvs/mock28.lvs) 和 [xRC](oa/Calibre/rcx/mock28.pex) 的输入和命令。完整门禁在工具中验证 44 条几何规则、11 个电路的实体衬底 LVS（含多指并联归并、多层 MOM 识别及缺失衬底接触反例），并提取实体衬底接触反相器在 M1 与 V1/M2 分支下的 RC。xRC 采用合成金属方阻、对地面积电容及通孔电阻，未标定耦合或工艺角。

每个 PDK 目录同时交付 **Cadence OA 版本**（`oa/`）与 **TED TPDK 版本**（`ted/`，由 SDK 从工艺定义直接生成，免去耗时 TED 工艺适配流程，但保留完整实机验证），未来还可扩展 `aether/` 与 `westdb/`。在项目根目录使用 Python 3.9 或更高版本，构建预览与 TED 离线生成无需商业工具；完整回归需要可用的 Virtuoso 授权、Spectre 与 Calibre（已使用 IC6.1.8、Spectre 19.1 与 Calibre 2023.2 验证）。

```bash
python3 -m sdk check mock28
python3 -m sdk build mock28
python3 -m sdk ted mock28 --verify
python3 -m sdk test mock28
```

1. **Cadence OA 流程（`oa/`）**：在独立设计目录的 `cds.lib` 中 `INCLUDE /path/to/openpdk/pdks/mock28/oa/cds.lib` 后启动 Virtuoso，`oa/mock28/libInit.il` 会自动加载 `oa/display.drf` 与 `oa/skill/callbacks.il`（含 `opdkMosCB`、`opdkResCB`、`opdkMomCB`）。修改 `w`/`wf`/`l`/`nf`/`m`、`botLayer`/`topLayer` 等参数会经 CDF 回调自动完成网格对齐、下限钳位和总宽/单指宽联动；版图放置 `M1_NW`/`M1_SUB` 标准通孔或 `NTAP_RING`/`PTAP_RING` 保护环实现物理阱与衬底接触。
2. **TED 流程（`ted/`）**：`ted/` 目录内置完整 TPDK 产物（[主配置](ted/mock28.yaml)、[工艺规则](ted/drc.yaml)、[保护环定义](ted/guardring_types.yaml)、[完整性清单](ted/tpdk.json)、`layers/`、`cells/`、`models/`、`calibre/` 与 `foundry/`）。可运行 `python3 -m sdk ted mock28 --check` 执行离线完整性与 SHA-256 摘要审计，或运行 `python3 -m sdk ted mock28 --verify` 挂载真实 TED 运行时执行 GDS/DRC/LVS/OA PCell/Spectre 全套实机验证。
3. **E2E 版图双后端**：`qa/e2e/ota5t`（共扩散 ABBA 电流镜、二维共质心差分对、紧致四边闭合保护环与双侧全高 M3 电源轨）与 `qa/e2e/ring5`（连续源漏共扩散五级反相器阵列与上下实体 NTAP/PTAP 衬底接触条）默认优先调用 TED 生成版图并执行 Calibre DRC/LVS/xRC 全流程验证；若目标交付树不含 `ted/` 目录或无 TED 运行时，则自动退化为同等规格的纯 Virtuoso OA 绘制（亦支持 `--backend oa` 显式验证）。

启用 Technology 模块的库需要 `strmout`、`strmin` 和 KLayout Python 模块 `klayout.db`。`oa/mapfile` 为 `PO` 和 `M1`–`M4` 映射了 `drawing`（datatype 0）、`pin`（datatype 1）和 `label`（datatype 2），版图端口文字直接随 Stream 导出供 Calibre LVS/xRC 使用。参见 [自动生成的显示图例](manual/display.svg)。

交付目录通过 [oa/cds.lib](oa/cds.lib) 接入 [oa/mock28 器件库](oa/mock28/)，[PCell](oa/skill/pcell/)、[CDF](oa/skill/cdf/)、[符号](oa/skill/symbol/) 与 [回调](oa/skill/callbacks.il) 按器件拆分；并通过 [ted/](ted/) 直接接入 TED。若仅有源码，可运行 `python3 -m sdk deliver mock28 --oa` 建立独立交付树；独立空目录重建并核对产物时运行 `python3 -m sdk reproduce mock28 --oa`。
<!-- /pdk -->

<a id="sec-3"></a>

## 3. 层定义

### OD

<!-- pdk:layer/OD -->
有源区（扩散区）。与栅多晶硅交叠形成沟道，两侧依据沟道宽度自动排布多颗接触孔阵列；在 `NP`/`NW` 或 `PP` 覆盖下亦可构成实体阱接触与衬底接触。
<!-- /pdk -->

OA 层号 1，用途 drawing。 GDS layer/datatype 为 `1/0`，颜色 `#39e778`，填充 `grain`。

### PO

<!-- pdk:layer/PO -->
栅多晶硅或电阻条，支持 `drawing`（2/0）、`pin`（2/1）与 `label`（2/2）。沟道上下两侧满足 `PO.EXT.OD` 延伸规则。
<!-- /pdk -->

OA 层号 2，用途 drawing。 GDS layer/datatype 为 `2/0`，颜色 `#ff494e`，填充 `stripe`。

### CT

<!-- pdk:layer/CT -->
接触孔（精确方孔 0.04 × 0.04 µm）。连接有源区或多晶硅与 M1，须满足 `OD.ENC.CT`/`PO.ENC.CT`、`M1.ENC.CT`、`CT.S` 及 `PO.S.CT`。
<!-- /pdk -->

OA 层号 3，用途 drawing。 GDS layer/datatype 为 `3/0`，颜色 `#f3f7ff`，填充 `checker`。

### M1

<!-- pdk:layer/M1 -->
第一层金属（竖向优先布线），支持 `drawing`（10/0）、`pin`（10/1）与 `label`（10/2）。用于器件源漏短接条、电源轨及局部互连。
<!-- /pdk -->

OA 层号 4，用途 drawing。 GDS layer/datatype 为 `10/0`，颜色 `#23ceff`，填充 `hatch`。

### NW

<!-- pdk:layer/NW -->
N 阱。由 PMOS PCell 自动生成并按 `NW.ENC.OD` 包围 PMOS 有源区；顶层可用连续 `NW` 与 `M1_NW`/`NTAP_RING` 将多个 PMOS 并入同一 N 阱并物理连至电源轨。
<!-- /pdk -->

OA 层号 5，用途 drawing。 GDS layer/datatype 为 `5/0`，颜色 `#d0b45e`，填充 `outline`。

### NP

<!-- pdk:layer/NP -->
N+ 重掺杂注入层。覆盖 NMOS 源漏及 N 阱接触（`NTAP`）有源区，须满足 `NP.W`、`NP.ENC.OD` 且与 `PP` 严格不重叠（`NP.DISJOINT.PP`）。
<!-- /pdk -->

OA 层号 6，用途 drawing。 GDS layer/datatype 为 `6/0`，颜色 `#5ce6ff`，填充 `outline`。

### PP

<!-- pdk:layer/PP -->
P+ 重掺杂注入层。覆盖 PMOS 源漏及 P 衬底接触（`PTAP`）有源区，须满足 `PP.W`、`PP.ENC.OD` 且与 `NP` 严格不重叠（`NP.DISJOINT.PP`）。
<!-- /pdk -->

OA 层号 7，用途 drawing。 GDS layer/datatype 为 `7/0`，颜色 `#ff80cf`，填充 `outline`。

### RES

<!-- pdk:layer/RES -->
多晶硅电阻识别标记。覆盖有效电阻沟道段（长度 `l`），两侧须与端头接触孔保持 `RES.S.CT` 净距，不得压覆接触孔。
<!-- /pdk -->

OA 层号 8，用途 drawing。 GDS layer/datatype 为 `20/1`，颜色 `#cb8cf6`，填充 `outline`。

### LVT

<!-- pdk:layer/LVT -->
低阈值注入标记，覆盖完整有源区及注入区，不能与 HVT 重合。
<!-- /pdk -->

OA 层号 9，用途 drawing。 GDS layer/datatype 为 `21/1`，颜色 `#93cc56`，填充 `outline`。

### HVT

<!-- pdk:layer/HVT -->
高阈值注入标记，覆盖完整有源区及注入区，不能与 LVT 重合。
<!-- /pdk -->

OA 层号 10，用途 drawing。 GDS layer/datatype 为 `22/1`，颜色 `#ff9366`，填充 `outline`。

### M2

<!-- pdk:layer/M2 -->
第二层金属（横向优先布线），支持 `drawing`（12/0）、`pin`（12/1）与 `label`（12/2），用于中层互连及单层/多层 MOM 电容。
<!-- /pdk -->

OA 层号 11，用途 drawing。 GDS layer/datatype 为 `12/0`，颜色 `#ffcc32`，填充 `backhatch`。

### MOM

<!-- pdk:layer/MOM -->
包围整组插指与母线的 MOM 电容识别标记，与覆盖的 M1–M4 金属共同决定叠层数 `nlayer`。
<!-- /pdk -->

OA 层号 12，用途 drawing。 GDS layer/datatype 为 `23/1`，颜色 `#56bbaf`，填充 `outline`。

### V1

<!-- pdk:layer/V1 -->
M1 与 M2 之间的精确方孔层（0.05 × 0.05 µm），通过标准通孔 `VIA12` 放置。
<!-- /pdk -->

OA 层号 13，用途 drawing。 GDS layer/datatype 为 `11/0`，颜色 `#ef76ff`，填充 `cross`。

### M3

<!-- pdk:layer/M3 -->
第三层金属（竖向优先布线），支持 `drawing`（14/0）、`pin`（14/1）与 `label`（14/2），用于长距离信号与多层 MOM 叠层。
<!-- /pdk -->

OA 层号 14，用途 drawing。 GDS layer/datatype 为 `14/0`，颜色 `#ff60b5`，填充 `hatch`。

### V2

<!-- pdk:layer/V2 -->
M2 与 M3 之间的精确方孔层（0.05 × 0.05 µm），通过标准通孔 `VIA23` 放置。
<!-- /pdk -->

OA 层号 15，用途 drawing。 GDS layer/datatype 为 `13/0`，颜色 `#ef76ff`，填充 `cross`。

### M4

<!-- pdk:layer/M4 -->
第四层（顶层）厚金属（横向优先布线），支持 `drawing`（16/0）、`pin`（16/1）与 `label`（16/2），用于全局电源/总线与多层 MOM 叠层。
<!-- /pdk -->

OA 层号 16，用途 drawing。 GDS layer/datatype 为 `16/0`，颜色 `#66f7bf`，填充 `backhatch`。

### V3

<!-- pdk:layer/V3 -->
M3 与 M4 之间的精确方孔层（0.06 × 0.06 µm），通过标准通孔 `VIA34` 放置，顶层 `M4.ENC.V3` 保证单孔 M4 焊盘不窄于 `M4.W`。
<!-- /pdk -->

OA 层号 17，用途 drawing。 GDS layer/datatype 为 `15/0`，颜色 `#ef76ff`，填充 `cross`。

### 制造网格与布线

制造网格 0.001 µm，每微米 1000 DBU。以下尺寸均以 µm 计。

| 层 | 优先方向 | 最小宽度 | 最小布线间距 |
| --- | --- | --- | --- |
| M1 | vertical | 0.05 | 0.05 |
| M2 | horizontal | 0.05 | 0.05 |
| M3 | vertical | 0.05 | 0.05 |
| M4 | horizontal | 0.1 | 0.1 |

### 标准通孔

**M1_OD**　OD → CT → M1。单个方孔边长 0.04，阵列孔间距 0.07，下层包围 0.015，上层包围 0.015。

**M1_PO**　PO → CT → M1。单个方孔边长 0.04，阵列孔间距 0.07，下层包围 0.015，上层包围 0.015。

**M1_NW**　OD → CT → M1。单个方孔边长 0.04，阵列孔间距 0.07，下层包围 0.015，上层包围 0.015；附加包围 NP 0.05、NW 0.09。

**M1_SUB**　OD → CT → M1。单个方孔边长 0.04，阵列孔间距 0.07，下层包围 0.015，上层包围 0.015；附加包围 PP 0.05。

**VIA12**　M1 → V1 → M2。单个方孔边长 0.05，阵列孔间距 0.07，下层包围 0.015，上层包围 0.015。

**VIA23**　M2 → V2 → M3。单个方孔边长 0.05，阵列孔间距 0.07，下层包围 0.015，上层包围 0.015。

**VIA34**　M3 → V3 → M4。单个方孔边长 0.06，阵列孔间距 0.08，下层包围 0.015，上层包围 0.02。

<a id="sec-4"></a>

## 4. 模型与工艺角

### tt

<!-- pdk:corner/tt -->
标称角。用作尺寸、电气量和前后仿比较的基准。
<!-- /pdk -->

BSIM4，供电 0.9 V，基准角 SVT vth0 = 0.4316 / -0.428 V（相对标称 vto 偏移 N +0.0316 V / P +0.02803 V），方阻倍率 1。仅使用 Spectre。

### ff

<!-- pdk:corner/ff -->
快速角，独立的 N、P 参数模拟驱动增强。
<!-- /pdk -->

BSIM4，供电 0.9 V，有效阈值偏移（相对 TT）NMOS -0.01598 V / PMOS |Vth| -0.0159 V（SVT vth0 = 0.4156 / -0.4121 V），方阻倍率 0.9。仅使用 Spectre。

### ss

<!-- pdk:corner/ss -->
慢速角，独立的 N、P 参数模拟驱动降低。
<!-- /pdk -->

BSIM4，供电 0.9 V，有效阈值偏移（相对 TT）NMOS +0.01599 V / PMOS |Vth| +0.01687 V（SVT vth0 = 0.4476 / -0.4449 V），方阻倍率 1.1。仅使用 Spectre。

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
方阻模型。阻值为 `rsh_ohm × (l / w) / m`，其中 `l` 为 `RES` 识别段有效长度，`m` 为并联倍数。标称角下例应为 400 Ω。

`Xtest a b rpoly w=1u l=4u m=1`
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
边缘电容近似。C（fF）= `nlayer × (nfinger − 1) × (l_um − 0.1) × edge_ff_um`。各角共用相同系数。网表以 `l_um` 表示 µm 数值，以 `nfinger` 传递总指数量，以 `nlayer` 传递叠层金属数（`topLayer − botLayer + 1`）。单层默认下例约 2.34 fF，M1–M3 三层叠层约 7.02 fF。

`X1 a b mom l_um=4 nfinger=4 nlayer=1`
<!-- /pdk -->

| 工艺角 | 模型参数 |
| --- | --- |
| TT | edge_ff_um = 0.2，mom_fw_um = 0.1 |
| FF | edge_ff_um = 0.2，mom_fw_um = 0.1 |
| SS | edge_ff_um = 0.2，mom_fw_um = 0.1 |

<a id="sec-5"></a>

## 5. 原理图符号与参数化版图

### nch · symbol

<!-- pdk:symbol/nch -->
标准阈值 NMOS，上端为漏极 D，下端为源极 S，左侧为栅极 G，右侧为体端 B。反相器中体端接 `vss`。支持 `w`（总宽）、`wf`（单指宽）、`l`（栅长）、`nf`（指数）与 `m`（并联倍数），由 `opdkMosCB` 联动对齐网格并同步至版图 PCell。
<!-- /pdk -->

端口顺序 `D G S B` · CDF 默认值 `w=1u, wf=1u, l=0.028u, nf=1, m=1` · 视图 `symbol, spectre, auCdl, auLvs`

![nch 结构与尺寸](manual/symbol/nch.svg)

### pch · symbol

<!-- pdk:symbol/pch -->
标准阈值 PMOS，上端为源极 S，下端为漏极 D，左侧为栅极 G，右侧为体端 B。反相器中体端接 `vdd`。支持 `w`（总宽）、`wf`（单指宽）、`l`（栅长）、`nf`（指数）与 `m`（并联倍数），由 `opdkMosCB` 联动对齐网格并同步至版图 PCell。
<!-- /pdk -->

端口顺序 `D G S B` · CDF 默认值 `w=1u, wf=1u, l=0.028u, nf=1, m=1` · 视图 `symbol, spectre, auCdl, auLvs`

![pch 结构与尺寸](manual/symbol/pch.svg)

### nch_lvt · symbol

<!-- pdk:symbol/nch_lvt -->
低阈值 NMOS，上端为漏极 D，下端为源极 S，左侧为栅极 G，右侧为体端 B。反相器中体端接 `vss`。支持 `w`（总宽）、`wf`（单指宽）、`l`（栅长）、`nf`（指数）与 `m`（并联倍数），由 `opdkMosCB` 联动对齐网格并同步至版图 PCell。
<!-- /pdk -->

端口顺序 `D G S B` · CDF 默认值 `w=1u, wf=1u, l=0.028u, nf=1, m=1` · 视图 `symbol, spectre, auCdl, auLvs`

![nch_lvt 结构与尺寸](manual/symbol/nch_lvt.svg)

### pch_lvt · symbol

<!-- pdk:symbol/pch_lvt -->
低阈值 PMOS，上端为源极 S，下端为漏极 D，左侧为栅极 G，右侧为体端 B。反相器中体端接 `vdd`。支持 `w`（总宽）、`wf`（单指宽）、`l`（栅长）、`nf`（指数）与 `m`（并联倍数），由 `opdkMosCB` 联动对齐网格并同步至版图 PCell。
<!-- /pdk -->

端口顺序 `D G S B` · CDF 默认值 `w=1u, wf=1u, l=0.028u, nf=1, m=1` · 视图 `symbol, spectre, auCdl, auLvs`

![pch_lvt 结构与尺寸](manual/symbol/pch_lvt.svg)

### nch_hvt · symbol

<!-- pdk:symbol/nch_hvt -->
高阈值 NMOS，上端为漏极 D，下端为源极 S，左侧为栅极 G，右侧为体端 B。反相器中体端接 `vss`。支持 `w`（总宽）、`wf`（单指宽）、`l`（栅长）、`nf`（指数）与 `m`（并联倍数），由 `opdkMosCB` 联动对齐网格并同步至版图 PCell。
<!-- /pdk -->

端口顺序 `D G S B` · CDF 默认值 `w=1u, wf=1u, l=0.028u, nf=1, m=1` · 视图 `symbol, spectre, auCdl, auLvs`

![nch_hvt 结构与尺寸](manual/symbol/nch_hvt.svg)

### pch_hvt · symbol

<!-- pdk:symbol/pch_hvt -->
高阈值 PMOS，上端为源极 S，下端为漏极 D，左侧为栅极 G，右侧为体端 B。反相器中体端接 `vdd`。支持 `w`（总宽）、`wf`（单指宽）、`l`（栅长）、`nf`（指数）与 `m`（并联倍数），由 `opdkMosCB` 联动对齐网格并同步至版图 PCell。
<!-- /pdk -->

端口顺序 `D G S B` · CDF 默认值 `w=1u, wf=1u, l=0.028u, nf=1, m=1` · 视图 `symbol, spectre, auCdl, auLvs`

![pch_hvt 结构与尺寸](manual/symbol/pch_hvt.svg)

### rpoly · symbol

<!-- pdk:symbol/rpoly -->
双端多晶硅电阻。A 在上，B 在下。支持 `w`（条宽）、`l`（有效电阻段长）与 `m`（并联倍数），由 `opdkResCB` 校验下限与网格。
<!-- /pdk -->

端口顺序 `A B` · CDF 默认值 `w=1u, l=4u, m=1` · 视图 `symbol, spectre, auCdl, auLvs`

![rpoly 结构与尺寸](manual/symbol/rpoly.svg)

### mom · symbol

<!-- pdk:symbol/mom -->
双端单层/多层插指 MOM 电容。A 在上，B 在下。支持 `l`（指长 µm）、`m`（总指数量）、`botLayer`/`topLayer`（金属层号 1–4）及由 `opdkMomCB` 自动计算的叠层数 `nlayer`。
<!-- /pdk -->

端口顺序 `A B` · CDF 默认值 `l=4, m=4, botLayer=2, topLayer=2, nlayer=1` · 视图 `symbol, spectre, auCdl, auLvs`

![mom 结构与尺寸](manual/symbol/mom.svg)

### nch · layout

<!-- pdk:pcell/nch -->
标准阈值多指多孔 NMOS PCell，自动生成 `NP` 注入、源漏 `M1` 金属条与按单指宽 `wf = w / nf` 居中排布的完整 `CT` 接触孔阵列，不放置阈值标记。位于 P 衬底（`NW` 外），版图只保留实体 `D/G/S` 引脚，体端经顶层 `M1_SUB`/`PTAP_RING` 物理接地。参数 `w`、`l`、`nf` 与原理图 CDF 统一（支持带单位字符串，默认 `w=1u, l=0.028u, nf=1`）。
<!-- /pdk -->

端口 `D G S B` · 标记层 `无`

![nch 结构与尺寸](manual/pcell/nch.svg)

### pch · layout

<!-- pdk:pcell/pch -->
标准阈值多指多孔 PMOS PCell，自动生成 `PP` 注入、源漏 `M1` 金属条与按单指宽 `wf = w / nf` 居中排布的完整 `CT` 接触孔阵列，不放置阈值标记。PCell 内置 `NW` 阱区（含 `B` 引脚），体端经顶层 `M1_NW`/`NTAP_RING` 物理接电源。参数 `w`、`l`、`nf` 与原理图 CDF 统一（支持带单位字符串，默认 `w=1u, l=0.028u, nf=1`）。
<!-- /pdk -->

端口 `D G S B` · 标记层 `无`

![pch 结构与尺寸](manual/pcell/pch.svg)

### rpoly · layout

<!-- pdk:pcell/rpoly -->
双端多孔多晶硅条电阻 PCell。中间 `RES` 有效电阻段长度为 `l`，两端多晶硅接触头按 `RES.S.CT` 与 `RES` 严格隔开，并按条宽 `w` 自动排布多颗 `CT` 与 `M1` 端焊盘（默认 `w=1u, l=4u`）。
<!-- /pdk -->

端口 `A B` · 标记层 `RES`

![rpoly 结构与尺寸](manual/pcell/rpoly.svg)

### nch_lvt · layout

<!-- pdk:pcell/nch_lvt -->
低阈值多指多孔 NMOS PCell，自动生成 `NP` 注入、源漏 `M1` 金属条与按单指宽 `wf = w / nf` 居中排布的完整 `CT` 接触孔阵列，使用 `LVT` 标记覆盖有源区。位于 P 衬底（`NW` 外），版图只保留实体 `D/G/S` 引脚，体端经顶层 `M1_SUB`/`PTAP_RING` 物理接地。参数 `w`、`l`、`nf` 与原理图 CDF 统一（支持带单位字符串，默认 `w=1u, l=0.028u, nf=1`）。
<!-- /pdk -->

端口 `D G S B` · 标记层 `LVT`

![nch_lvt 结构与尺寸](manual/pcell/nch_lvt.svg)

### pch_lvt · layout

<!-- pdk:pcell/pch_lvt -->
低阈值多指多孔 PMOS PCell，自动生成 `PP` 注入、源漏 `M1` 金属条与按单指宽 `wf = w / nf` 居中排布的完整 `CT` 接触孔阵列，使用 `LVT` 标记覆盖有源区。PCell 内置 `NW` 阱区（含 `B` 引脚），体端经顶层 `M1_NW`/`NTAP_RING` 物理接电源。参数 `w`、`l`、`nf` 与原理图 CDF 统一（支持带单位字符串，默认 `w=1u, l=0.028u, nf=1`）。
<!-- /pdk -->

端口 `D G S B` · 标记层 `LVT`

![pch_lvt 结构与尺寸](manual/pcell/pch_lvt.svg)

### nch_hvt · layout

<!-- pdk:pcell/nch_hvt -->
高阈值多指多孔 NMOS PCell，自动生成 `NP` 注入、源漏 `M1` 金属条与按单指宽 `wf = w / nf` 居中排布的完整 `CT` 接触孔阵列，使用 `HVT` 标记覆盖有源区。位于 P 衬底（`NW` 外），版图只保留实体 `D/G/S` 引脚，体端经顶层 `M1_SUB`/`PTAP_RING` 物理接地。参数 `w`、`l`、`nf` 与原理图 CDF 统一（支持带单位字符串，默认 `w=1u, l=0.028u, nf=1`）。
<!-- /pdk -->

端口 `D G S B` · 标记层 `HVT`

![nch_hvt 结构与尺寸](manual/pcell/nch_hvt.svg)

### pch_hvt · layout

<!-- pdk:pcell/pch_hvt -->
高阈值多指多孔 PMOS PCell，自动生成 `PP` 注入、源漏 `M1` 金属条与按单指宽 `wf = w / nf` 居中排布的完整 `CT` 接触孔阵列，使用 `HVT` 标记覆盖有源区。PCell 内置 `NW` 阱区（含 `B` 引脚），体端经顶层 `M1_NW`/`NTAP_RING` 物理接电源。参数 `w`、`l`、`nf` 与原理图 CDF 统一（支持带单位字符串，默认 `w=1u, l=0.028u, nf=1`）。
<!-- /pdk -->

端口 `D G S B` · 标记层 `HVT`

![pch_hvt 结构与尺寸](manual/pcell/pch_hvt.svg)

### mom · layout

<!-- pdk:pcell/mom -->
可配置单层/多层插指 MOM 电容 PCell。`botLayer` 至 `topLayer` 同步生成等间距插指与母线（指宽与指距均为 0.1 µm），跨层时自动在上下母线间填充对应 `V1`/`V2`/`V3` 通孔阵列（默认 `l=4, m=4, botLayer=2, topLayer=2`）。
<!-- /pdk -->

端口 `A B` · 标记层 `MOM`

![mom 结构与尺寸](manual/pcell/mom.svg)

<a id="sec-6"></a>

## 6. 设计规则检查（DRC）

### OD.W

<!-- pdk:drc/OD.W -->
测量有源区 `OD` 合并图形的最小宽度，等于下限时通过。若违规，加宽有源区并复核接触孔包围。
<!-- /pdk -->

**OD** · width · 最小值 **0.05 µm**

![OD.W 结构与尺寸](manual/drc/OD.W.svg)

### OD.S

<!-- pdk:drc/OD.S -->
测量不同有源区 `OD` 矩形之间的最小间距。若违规，拉开相邻晶体管或衬底接触条距离。
<!-- /pdk -->

**OD** · spacing · 最小值 **0.07 µm**

![OD.S 结构与尺寸](manual/drc/OD.S.svg)

### PO.W

<!-- pdk:drc/PO.W -->
测量多晶硅 `PO` 合并图形的最小宽度，等于下限时通过。修改栅长前应同步复核器件模型范围。
<!-- /pdk -->

**PO** · width · 最小值 **0.028 µm**

![PO.W 结构与尺寸](manual/drc/PO.W.svg)

### PO.S

<!-- pdk:drc/PO.S -->
测量相邻多晶硅 `PO` 图形之间的最小净距，适用于多指栅间距与相邻多晶硅走线。
<!-- /pdk -->

**PO** · spacing · 最小值 **0.08 µm**

![PO.S 结构与尺寸](manual/drc/PO.S.svg)

### PO.EXT.OD

<!-- pdk:drc/PO.EXT.OD -->
多晶硅栅在沟道两侧伸出有源区 `OD` 的最小端帽延伸长度（`ENC gate g_PO < limit OPPOSITE`），防止端头套刻偏差造成源漏短路。
<!-- /pdk -->

**PO / OD** · extension · 最小值 **0.08 µm**

![PO.EXT.OD 结构与尺寸](manual/drc/PO.EXT.OD.svg)

### OD.EXT.PO

<!-- pdk:drc/OD.EXT.PO -->
有源区 `OD` 在栅极两侧为源漏扩散区预留的最小延伸长度（`ENC gate g_OD < limit OPPOSITE`）。
<!-- /pdk -->

**OD / PO** · extension · 最小值 **0.08 µm**

![OD.EXT.PO 结构与尺寸](manual/drc/OD.EXT.PO.svg)

### OD.S.PO

<!-- pdk:drc/OD.S.PO -->
场区多晶硅 `PO` 与非本管有源区 `OD` 之间的最小净距（`ABUT < 90 SINGULAR`），避免场区寄生沟道。
<!-- /pdk -->

**OD / PO** · spacing2 · 最小值 **0.025 µm**

![OD.S.PO 结构与尺寸](manual/drc/OD.S.PO.svg)

### CT.W

<!-- pdk:drc/CT.W -->
接触孔 `CT` 必须为精确方孔（`NOT RECTANGLE g_CT == limit BY == limit`），小于或大于限值均报错。
<!-- /pdk -->

**CT** · exact_width · 精确边长 **0.04 µm**

![CT.W 结构与尺寸](manual/drc/CT.W.svg)

### CT.S

<!-- pdk:drc/CT.S -->
相邻接触孔 `CT` 边到边的最小间距，用于多接触孔阵列排布。
<!-- /pdk -->

**CT** · spacing · 最小值 **0.07 µm**

![CT.S 结构与尺寸](manual/drc/CT.S.svg)

### PO.S.CT

<!-- pdk:drc/PO.S.CT -->
多晶硅栅 `PO` 与落在有源区上的源漏接触孔 `ct_od` 之间的最小间距，防止栅与源漏接触短路。
<!-- /pdk -->

**PO / CT** · spacing2 · 最小值 **0.035 µm**

![PO.S.CT 结构与尺寸](manual/drc/PO.S.CT.svg)

### M1.W

<!-- pdk:drc/M1.W -->
第一层金属 `M1` 合并图形的最小线宽。若违规，加宽走线或焊盘并复核相邻线距。
<!-- /pdk -->

**M1** · width · 最小值 **0.05 µm**

![M1.W 结构与尺寸](manual/drc/M1.W.svg)

### M1.S

<!-- pdk:drc/M1.S -->
第一层金属 `M1` 不同导体间的最小线距。重叠或共边矩形合并为同一导体后检查。
<!-- /pdk -->

**M1** · spacing · 最小值 **0.05 µm**

![M1.S 结构与尺寸](manual/drc/M1.S.svg)

### NW.W

<!-- pdk:drc/NW.W -->
N 阱 `NW` 合并图形的最小宽度。若违规，扩展阱区确保满足工艺光刻尺寸。
<!-- /pdk -->

**NW** · width · 最小值 **0.24 µm**

![NW.W 结构与尺寸](manual/drc/NW.W.svg)

### NW.S

<!-- pdk:drc/NW.S -->
不同电位/独立 N 阱 `NW` 之间的最小间距；同电位 N 阱建议合并为连续阱区。
<!-- /pdk -->

**NW** · spacing · 最小值 **0.24 µm**

![NW.S 结构与尺寸](manual/drc/NW.S.svg)

### NW.S.OD

<!-- pdk:drc/NW.S.OD -->
N 阱 `NW` 边缘到阱外有源区（NMOS 或 `PTAP`）的最小净距，防止阱扩散与 NMOS 源漏发生穿通或闩锁。
<!-- /pdk -->

**NW / OD** · spacing2 · 最小值 **0.08 µm**

![NW.S.OD 结构与尺寸](manual/drc/NW.S.OD.svg)

### NP.W

<!-- pdk:drc/NP.W -->
N+ 注入层 `NP` 的最小图形宽度。
<!-- /pdk -->

**NP** · width · 最小值 **0.16 µm**

![NP.W 结构与尺寸](manual/drc/NP.W.svg)

### PP.W

<!-- pdk:drc/PP.W -->
P+ 注入层 `PP` 的最小图形宽度。
<!-- /pdk -->

**PP** · width · 最小值 **0.16 µm**

![PP.W 结构与尺寸](manual/drc/PP.W.svg)

### NP.DISJOINT.PP

<!-- pdk:drc/NP.DISJOINT.PP -->
`NP` 与 `PP` 注入层禁止重叠（允许零宽度共边相接），防止反型补偿导致接触或器件异常。
<!-- /pdk -->

**NP / PP** · disjoint · **禁止重叠**

![NP.DISJOINT.PP 结构与尺寸](manual/drc/NP.DISJOINT.PP.svg)

### RES.W

<!-- pdk:drc/RES.W -->
多晶硅电阻识别层 `RES` 的最小宽度。
<!-- /pdk -->

**RES** · width · 最小值 **0.09 µm**

![RES.W 结构与尺寸](manual/drc/RES.W.svg)

### RES.S.CT

<!-- pdk:drc/RES.S.CT -->
电阻识别层 `RES` 与接触孔 `CT` 之间的最小净距，确保接触孔位于低阻端头而非高阻电阻体上。
<!-- /pdk -->

**RES / CT** · spacing2 · 最小值 **0.044 µm**

![RES.S.CT 结构与尺寸](manual/drc/RES.S.CT.svg)

### M1.ENC.CT

<!-- pdk:drc/M1.ENC.CT -->
第一层金属 `M1` 对每个接触孔 `CT` 四边的最小包围余量。
<!-- /pdk -->

**M1 / CT** · enclosure · 最小值 **0.015 µm**

![M1.ENC.CT 结构与尺寸](manual/drc/M1.ENC.CT.svg)

### OD.ENC.CT

<!-- pdk:drc/OD.ENC.CT -->
有源区 `OD` 对有源区接触孔 `ct_od` 四边的最小包围余量。
<!-- /pdk -->

**OD / CT** · enclosure · 最小值 **0.015 µm**

![OD.ENC.CT 结构与尺寸](manual/drc/OD.ENC.CT.svg)

### PO.ENC.CT

<!-- pdk:drc/PO.ENC.CT -->
多晶硅 `PO` 对多晶硅接触孔 `ct_po` 四边的最小包围余量。
<!-- /pdk -->

**PO / CT** · enclosure · 最小值 **0.015 µm**

![PO.ENC.CT 结构与尺寸](manual/drc/PO.ENC.CT.svg)

### NW.ENC.OD

<!-- pdk:drc/NW.ENC.OD -->
N 阱 `NW` 对阱内有源区（PMOS 与 `NTAP`）四边的最小包围余量。
<!-- /pdk -->

**NW / OD** · enclosure · 最小值 **0.09 µm**

![NW.ENC.OD 结构与尺寸](manual/drc/NW.ENC.OD.svg)

### NP.ENC.OD

<!-- pdk:drc/NP.ENC.OD -->
N+ 注入 `NP` 对其覆盖有源区四边的最小包围余量。
<!-- /pdk -->

**NP / OD** · enclosure · 最小值 **0.05 µm**

![NP.ENC.OD 结构与尺寸](manual/drc/NP.ENC.OD.svg)

### PP.ENC.OD

<!-- pdk:drc/PP.ENC.OD -->
P+ 注入 `PP` 对其覆盖有源区四边的最小包围余量。
<!-- /pdk -->

**PP / OD** · enclosure · 最小值 **0.05 µm**

![PP.ENC.OD 结构与尺寸](manual/drc/PP.ENC.OD.svg)

### M2.W

<!-- pdk:drc/M2.W -->
第二层金属 `M2` 合并图形的最小线宽。
<!-- /pdk -->

**M2** · width · 最小值 **0.05 µm**

![M2.W 结构与尺寸](manual/drc/M2.W.svg)

### M2.S

<!-- pdk:drc/M2.S -->
第二层金属 `M2` 不同导体间的最小线距。
<!-- /pdk -->

**M2** · spacing · 最小值 **0.05 µm**

![M2.S 结构与尺寸](manual/drc/M2.S.svg)

### V1.W

<!-- pdk:drc/V1.W -->
`V1` 通孔必须为精确方孔（`NOT RECTANGLE g_V1 == limit BY == limit`），小于或大于限值均报错。
<!-- /pdk -->

**V1** · exact_width · 精确边长 **0.05 µm**

![V1.W 结构与尺寸](manual/drc/V1.W.svg)

### V1.S

<!-- pdk:drc/V1.S -->
相邻 `V1` 通孔边到边的最小间距。
<!-- /pdk -->

**V1** · spacing · 最小值 **0.07 µm**

![V1.S 结构与尺寸](manual/drc/V1.S.svg)

### M1.ENC.V1

<!-- pdk:drc/M1.ENC.V1 -->
`M1` 对 `V1` 通孔四边的最小包围余量。
<!-- /pdk -->

**M1 / V1** · enclosure · 最小值 **0.015 µm**

![M1.ENC.V1 结构与尺寸](manual/drc/M1.ENC.V1.svg)

### M2.ENC.V1

<!-- pdk:drc/M2.ENC.V1 -->
`M2` 对 `V1` 通孔四边的最小包围余量。
<!-- /pdk -->

**M2 / V1** · enclosure · 最小值 **0.015 µm**

![M2.ENC.V1 结构与尺寸](manual/drc/M2.ENC.V1.svg)

### M3.W

<!-- pdk:drc/M3.W -->
第三层金属 `M3` 合并图形的最小线宽。
<!-- /pdk -->

**M3** · width · 最小值 **0.05 µm**

![M3.W 结构与尺寸](manual/drc/M3.W.svg)

### M3.S

<!-- pdk:drc/M3.S -->
第三层金属 `M3` 不同导体间的最小线距。
<!-- /pdk -->

**M3** · spacing · 最小值 **0.05 µm**

![M3.S 结构与尺寸](manual/drc/M3.S.svg)

### V2.W

<!-- pdk:drc/V2.W -->
`V2` 通孔必须为精确方孔（`NOT RECTANGLE g_V2 == limit BY == limit`），小于或大于限值均报错。
<!-- /pdk -->

**V2** · exact_width · 精确边长 **0.05 µm**

![V2.W 结构与尺寸](manual/drc/V2.W.svg)

### V2.S

<!-- pdk:drc/V2.S -->
相邻 `V2` 通孔边到边的最小间距。
<!-- /pdk -->

**V2** · spacing · 最小值 **0.07 µm**

![V2.S 结构与尺寸](manual/drc/V2.S.svg)

### M2.ENC.V2

<!-- pdk:drc/M2.ENC.V2 -->
`M2` 对 `V2` 通孔四边的最小包围余量。
<!-- /pdk -->

**M2 / V2** · enclosure · 最小值 **0.015 µm**

![M2.ENC.V2 结构与尺寸](manual/drc/M2.ENC.V2.svg)

### M3.ENC.V2

<!-- pdk:drc/M3.ENC.V2 -->
`M3` 对 `V2` 通孔四边的最小包围余量。
<!-- /pdk -->

**M3 / V2** · enclosure · 最小值 **0.015 µm**

![M3.ENC.V2 结构与尺寸](manual/drc/M3.ENC.V2.svg)

### M4.W

<!-- pdk:drc/M4.W -->
第四层（顶层）金属 `M4` 合并图形的最小线宽。
<!-- /pdk -->

**M4** · width · 最小值 **0.1 µm**

![M4.W 结构与尺寸](manual/drc/M4.W.svg)

### M4.S

<!-- pdk:drc/M4.S -->
第四层（顶层）金属 `M4` 不同导体间的最小线距。
<!-- /pdk -->

**M4** · spacing · 最小值 **0.1 µm**

![M4.S 结构与尺寸](manual/drc/M4.S.svg)

### V3.W

<!-- pdk:drc/V3.W -->
`V3` 通孔必须为精确方孔（`NOT RECTANGLE g_V3 == limit BY == limit`），小于或大于限值均报错。
<!-- /pdk -->

**V3** · exact_width · 精确边长 **0.06 µm**

![V3.W 结构与尺寸](manual/drc/V3.W.svg)

### V3.S

<!-- pdk:drc/V3.S -->
相邻 `V3` 通孔边到边的最小间距。
<!-- /pdk -->

**V3** · spacing · 最小值 **0.08 µm**

![V3.S 结构与尺寸](manual/drc/V3.S.svg)

### M3.ENC.V3

<!-- pdk:drc/M3.ENC.V3 -->
`M3` 对 `V3` 通孔四边的最小包围余量。
<!-- /pdk -->

**M3 / V3** · enclosure · 最小值 **0.015 µm**

![M3.ENC.V3 结构与尺寸](manual/drc/M3.ENC.V3.svg)

### M4.ENC.V3

<!-- pdk:drc/M4.ENC.V3 -->
`M4` 对 `V3` 通孔四边的最小包围余量，且保证单孔 `VIA34` 的 M4 焊盘满足 `M4.W`。
<!-- /pdk -->

**M4 / V3** · enclosure · 最小值 **0.02 µm**

![M4.ENC.V3 结构与尺寸](manual/drc/M4.ENC.V3.svg)

<a id="sec-7"></a>

## 7. 版图与原理图比对（LVS）

### nch

<!-- pdk:lvs/nch -->
由 `OD × PO` 与 `NP`、`NW` 外共同识别，不放置阈值标记。体端经物理 `PTAP` 软连接（`SCONNECT`）至 `psub`，无虚拟电源连接；开启 `LVS REDUCE PARALLEL MOS YES` 支持多指归并。
<!-- /pdk -->

OD × PO，NP/PP 注入与 NW 判极性，阈值标记，CT/M1 连通，物理体接触（M1_NW/M1_SUB），支持多指并联合并。

### pch

<!-- pdk:lvs/pch -->
由 `OD × PO` 与 `PP`、`NW` 内共同识别，不放置阈值标记。体端经物理 `NTAP` 软连接（`SCONNECT`）至 `NW`，无虚拟电源连接；开启 `LVS REDUCE PARALLEL MOS YES` 支持多指归并。
<!-- /pdk -->

OD × PO，NP/PP 注入与 NW 判极性，阈值标记，CT/M1 连通，物理体接触（M1_NW/M1_SUB），支持多指并联合并。

### rpoly

<!-- pdk:lvs/rpoly -->
以 `PO AND RES` 识别有效电阻体，`PO NOT RES` 作为两端接口，按面积与接触边长提取 `W`、`L`，要求 `RES` 与 `CT` 严格分离。
<!-- /pdk -->

PO 宽度、RES 标记与 CT 间距、两端多孔阵列与 M1 分离，比较 W/L。

### nch_lvt

<!-- pdk:lvs/nch_lvt -->
由 `OD × PO` 与 `NP`、`NW` 外共同识别，使用 `LVT` 标记覆盖有源区。体端经物理 `PTAP` 软连接（`SCONNECT`）至 `psub`，无虚拟电源连接；开启 `LVS REDUCE PARALLEL MOS YES` 支持多指归并。
<!-- /pdk -->

OD × PO，NP/PP 注入与 NW 判极性，阈值标记，CT/M1 连通，物理体接触（M1_NW/M1_SUB），支持多指并联合并。

### pch_lvt

<!-- pdk:lvs/pch_lvt -->
由 `OD × PO` 与 `PP`、`NW` 内共同识别，使用 `LVT` 标记覆盖有源区。体端经物理 `NTAP` 软连接（`SCONNECT`）至 `NW`，无虚拟电源连接；开启 `LVS REDUCE PARALLEL MOS YES` 支持多指归并。
<!-- /pdk -->

OD × PO，NP/PP 注入与 NW 判极性，阈值标记，CT/M1 连通，物理体接触（M1_NW/M1_SUB），支持多指并联合并。

### nch_hvt

<!-- pdk:lvs/nch_hvt -->
由 `OD × PO` 与 `NP`、`NW` 外共同识别，使用 `HVT` 标记覆盖有源区。体端经物理 `PTAP` 软连接（`SCONNECT`）至 `psub`，无虚拟电源连接；开启 `LVS REDUCE PARALLEL MOS YES` 支持多指归并。
<!-- /pdk -->

OD × PO，NP/PP 注入与 NW 判极性，阈值标记，CT/M1 连通，物理体接触（M1_NW/M1_SUB），支持多指并联合并。

### pch_hvt

<!-- pdk:lvs/pch_hvt -->
由 `OD × PO` 与 `PP`、`NW` 内共同识别，使用 `HVT` 标记覆盖有源区。体端经物理 `NTAP` 软连接（`SCONNECT`）至 `NW`，无虚拟电源连接；开启 `LVS REDUCE PARALLEL MOS YES` 支持多指归并。
<!-- /pdk -->

OD × PO，NP/PP 注入与 NW 判极性，阈值标记，CT/M1 连通，物理体接触（M1_NW/M1_SUB），支持多指并联合并。

### mom

<!-- pdk:lvs/mom -->
在 `MOM` 标记内提取各层交错金属指并计算总指数量 `NFINGER`、指长 `L_UM` 与叠层数 `NLAYER`，通过辅助探测层确保任意金属层子集（单层或多层）均可精确匹配 CDL 源网表。
<!-- /pdk -->

M1–M4 单/多层双母线与交错金属指，通孔阵列连接叠层，标记覆盖，比较指长 l、总指数量 m 与层数 nlayer。

<a id="sec-8"></a>

## 8. 寄生提取（PEX）

<!-- pdk:pex -->
反相器基准、五管 OTA（`ota5`）与五级环形振荡器（`ring5`）均通过实体 `NTAP`/`PTAP` 衬底接触执行 Calibre xRC 寄生提取，无 `Vtie` 虚拟体端电压源。合成互连参数支持四层金属（`M1`–`M4`）方阻与对地面积电容及三级通孔（`V1`–`V3`）电阻，提取完成后校验全部提取 MOS 的体端在电阻网络中具有到 `VSS`/`VDD` 的直流通路，且总寄生电容与 GDS 合并金属面积估算吻合，并支持 TT/FF/SS 前后仿对比。

### 跨库多指电流镜

`mirror12` 采用 `Mref`（`w=1u, nf=1`）、`Mout`（`w=2u, nf=2`）与实体 `PTAP` 衬底接触条，通过 SDK 分段 RC 互连与耦合模型验证多指晶体管与双层金属（`M1`/`V1`/`M2`）前/后仿及三种连通性反例（短路、体端开路/误接、栅极开路）。
<!-- /pdk -->

<a id="sec-9"></a>

## 9. 验证与限制

<!-- pdk:validation -->
运行 `tools/accept-pdk.sh mock28` 执行全链路实机门禁：

1. **SDK 单元测试与独立复建**：验证规则引擎、几何生成器、CDF 回调、Calibre SVRF、MIT 来源声明摘要校验与空目录独立复建。
2. **OA 交付库复开**：从独立目录 `INCLUDE cds.lib` 验证 `libInit.il` 自动加载 `display.drf`（27 个显示包）与 `skill/callbacks.il`（`opdkMosCB`/`opdkResCB`/`opdkMomCB`）、7 个标准通孔（`M1_OD`/`M1_PO`/`M1_NW`/`M1_SUB`/`VIA12`/`VIA23`/`VIA34`）以及 32 个 PCell 轴向实例编辑与恢复。
3. **Stream 往返与 44 条 Calibre DRC**：对每条规则验证 `below`/`equal`/`above` 边界（含 `exact_width` 双侧违规与 `disjoint` 重叠/相接/分离），以及全器件与全部标准通孔组合的 `stream_check` 零违规。
4. **物理衬底 LVS 与 xRC**：直接使用 `mapfile` 导出的 OA 端口文字（datatype 2），验证全部 11 个电路（含 `inv_lvt` `nf=2` 并联归并与 `test_mom_l4_m4_b1t3` 三层 MOM）`LVS CORRECT`、参数错配反例和删除 `PTAP` 衬底接触反例；验证 xRC 物理体端直流通路及 `V1`/`M2` 分支对电容与电阻的增量。
5. **端到端电路验收**：[五级环振](qa/e2e/ring5/README.md) 覆盖 44 条 DRC、物理 `NTAP`/`PTAP` LVS、无 `Vtie` 物理体端 xRC、TT/FF/SS 三角与 5 fF / 20 fF 轻重载前后仿；[五管 OTA](qa/e2e/ota5t/README.md) 覆盖 44 条 DRC、物理 `NTAP`/`PTAP` LVS、无 `Vtie` 物理体端 xRC、三角前后仿与五项对照实验（`narrow`、`wrong_w`、`no_tap`、`extra_m2`、`small_r`）。
<!-- /pdk -->

### 端到端电路实测截图（原理图 · 版图 · 波形）

#### 五管单级 OTA（ota5）

共扩散 ABBA 电流镜、二维共质心差分对、外侧 Dummy、紧致 DRC 最小间距四边闭合保护环、全高左侧 M3 VDD / 右侧 M3 VSS 竖向电源轨与双通孔（V1/V2 ≥ 2）直落金属标签（无凸出方耳焊盘，默认 TED 生成，无 ted/ 时退化为同等规格 Virtuoso OA 绘制）；通过全量 Calibre DRC、无虚拟连接实体衬底 LVS、零 Vtie 物理体端 xRC 寄生提取与 TT/FF/SS 前后仿验收。

![OTA5 Virtuoso 原理图实景截图（M1–M5 差分输入对、电流镜与尾偏置）](manual/e2e/ota5_schematic.png)

![OTA5 Virtuoso 版图实景截图（共扩散电流镜、2D 共质心差分对、外侧 Dummy、紧致保护环与双侧全高 M3 电源轨）](manual/e2e/ota5_layout.png)

![OTA5 Spectre 实测波形（TT/FF/SS 前后仿 AC 幅频/相频与 DC 差分传输）](manual/e2e/ota5_waveforms.png)

#### 五级 CMOS 环形振荡器（ring5）

连续源漏共扩散五级反相器阵列、外侧 Dummy 与标准数字单元式上下实体 NTAP/PTAP 衬底接触条（默认 TED 生成，无 ted/ 时退化为同等规格 Virtuoso OA 绘制）；通过全量 Calibre DRC、无虚拟连接实体衬底 LVS、零 Vtie 物理体端 xRC 寄生提取与 TT/FF/SS（5 fF / 20 fF 负载）前后仿验收。

![Ring5 Virtuoso 原理图实景截图（五级反相器级联与反馈环路）](manual/e2e/ring5_schematic.png)

![Ring5 Virtuoso 版图实景截图（共扩散五级反相器阵列与上下实体 NTAP/PTAP 衬底接触条）](manual/e2e/ring5_layout.png)

![Ring5 Spectre 实测波形（TT/FF/SS 5 fF/级 与 20 fF/级 前后仿瞬态振荡）](manual/e2e/ring5_waveforms.png)

本机验收状态可用 `python3 -m sdk audit mock28 --missing` 查询。

<a id="sec-10"></a>

## 10. 质量保证（QA）与实测结果

本工艺随库提供 **481 项** 自动推导的 QA 验收用例，覆盖 **7 个工程验证域**。离线查看计划可运行 `python3 pdks/mock28/qa/run.py --list`，完整实机验收运行 `tools/accept-pdk.sh mock28`。当前状态：静态契约与手册审计通过（实机结果请运行 `python3 pdks/mock28/qa/run.py` 或 `python3 -m sdk qa mock28 --missing` 查验）。

![QA 全链路验证体系与各域用例覆盖总览](manual/qa/overview.svg)

### QA 验证体系与分域汇总

| 验证域 | 验证内容（QA 做了什么） | 覆盖模块 | 用例数 | 状态与关键结果 |
| --- | --- | --- | ---: | --- |
| **OA 工艺库复开、PCell 与 CDF/符号** | 从独立目录 `INCLUDE oa/cds.lib` 复开并验证 `libInit.il` 自动加载全部 27 个显示包、制造网格（0.001 µm）与 4 层布线约束、7 个标准接触/衬底/金属通孔、全部器件 4 种视图（`symbol`/`spectre`/`auCdl`/`auLvs`）与引脚顺序、CDF 默认值与交互回调（`opdkMosCB`/`opdkResCB`/`opdkMomCB`），以及 32 个 PCell 轴向实例的三阶段编辑与恢复。 | `technology`, `display`, `pcell`, `cdf`, `symbol`, `delivery` | 152 | **静态契约通过 · 待本机运行门禁** — 27 显示包 · 7 标准通孔 · 32 PCell 轴向编辑恢复 |
| **器件模型与多工艺角电学校验** | 在 27 °C 下覆盖 TT/FF/SS 全部工艺角的 Spectre 扫描表征（输出 CSV/SVG）与独立锚点回归：校验 6 类 MOS 的转移/输出/跨导/输出电导曲线与 `Ion` 饱和电流锚点；并核验多晶硅电阻方阻倍率与多支路阻值、单/多层叠层 MOM 电容线性解析公式。 | `model` | 48 | **静态契约通过 · 待本机运行门禁** — 27 °C TT/FF/SS 扫描曲线 + 独立 Spectre 锚点 (rel ≤ 1e-5) |
| **Calibre DRC 规则边界与 Stream 往返** | 对全部 44 条 DRC 规则执行 `below` / `equal` / `above` 三点边界探针（覆盖 `exact_width` 双侧违规、`disjoint` 重叠/相接/分离与延伸/盲区防护）及全器件/全通孔 `stream_check` 版图零违规检查；并经 `strmout`/`strmin`/KLayout 逐层核验 17 个图层的 GDS 几何往返。 | `drc`, `stream` | 193 | **静态契约通过 · 待本机运行门禁** — 44 条规则 × 4 阶段边界探针 + 17 层 GDS 往返 |
| **实体衬底 Calibre LVS 与网表比对** | 直接使用 `oa/mapfile` 导出的原生端口文字（`datatype 2`），验证全部 11 个基准电路（含 `inv_lvt` 多指并联归并与三层通孔叠层 MOM）的 OCEAN/SI/vlink 网表一致性及无 `VIRTUAL CONNECT` 实体衬底 `LVS CORRECT`；并验证尺寸错配、删除 `PTAP` 实体衬底接触及短路/开路/体端误接反例必被拦截。 | `lvs`, `netlist` | 29 | **静态契约通过 · 待本机运行门禁** — 11 电路无虚拟连接 LVS CORRECT + 参数/删 PTAP/连通性反例 |
| **Calibre xRC 寄生提取与电路前后仿** | 对实体衬底接触反相器执行三阶段 Calibre xRC（无 `Vtie` 虚拟体端源），校验总寄生电容与 GDS 合并金属面积估算误差 ≤ 1%、物理体端具备直流通路且叠加 `V1`/`M2` 支路后 RC 严格增大；并在全部工艺角完成基准电路与 `mirror12` 跨库多指电流镜前后仿。 | `pex`, `design` | 40 | **静态契约通过 · 待本机运行门禁** — 零 Vtie 物理体端 xRC（面积比对 ≤ 1%）+ TT/FF/SS 电流镜前后仿 |
| **TED TPDK 摘要审计与实机验证** | 离线重算 `ted/` 全量配置、规则、保护环、图层、器件、模型与 Calibre 产物的规范 SHA-256 树摘要并与 `ted/tpdk.json` 核验一致；本机具备 TED 运行时时，执行真实 TED 挂载、GDS 导出、宿主 KLayout 审计、Calibre DRC/LVS、OA PCell 与 Spectre 实机验证。 | `ted` | 1 | **静态契约通过 · 待本机运行门禁** — 离线 SHA-256 树摘要 + OA-TED 同源审计 |
| **端到端电路全链路验收（OTA5 & Ring5）** | 对 `ota5`（共扩散电流镜、2D 共质心差分对、紧致保护环与双侧全高 M3 电源轨）与 `ring5`（共扩散五级反相器阵列与上下实体 NTAP/PTAP 接触条）执行双后端（TED 默认 / OA 降级）版图生成、全量 Calibre DRC、实体衬底 LVS、零 `Vtie` xRC、TT/FF/SS 前后仿与对照实验验收。 | `e2e/ota5t`, `e2e/ring5` | 18 | **静态契约通过 · 待本机运行门禁** — OTA5（1 pF 前后仿 + 5 项对照）+ Ring5（5 fF/20 fF 三角验收） |

### QA 分域验证图解

#### OA 工艺库复开、PCell 与 CDF/符号（152 项 · 静态契约通过 · 待本机运行门禁）

从独立目录 `INCLUDE oa/cds.lib` 复开并验证 `libInit.il` 自动加载全部 27 个显示包、制造网格（0.001 µm）与 4 层布线约束、7 个标准接触/衬底/金属通孔、全部器件 4 种视图（`symbol`/`spectre`/`auCdl`/`auLvs`）与引脚顺序、CDF 默认值与交互回调（`opdkMosCB`/`opdkResCB`/`opdkMomCB`），以及 32 个 PCell 轴向实例的三阶段编辑与恢复。

![OA 工艺库复开、标准通孔叠层、保护环模板与 CDF 回调验证](manual/qa/technology.svg)

#### 器件模型与多工艺角电学校验（48 项 · 静态契约通过 · 待本机运行门禁）

在 27 °C 下覆盖 TT/FF/SS 全部工艺角的 Spectre 扫描表征（输出 CSV/SVG）与独立锚点回归：校验 6 类 MOS 的转移/输出/跨导/输出电导曲线与 `Ion` 饱和电流锚点；并核验多晶硅电阻方阻倍率与多支路阻值、单/多层叠层 MOM 电容线性解析公式。

![器件模型与 TT/FF/SS 工艺角电学锚点（MOS Ion、rpoly 与 MOM 叠层）](manual/qa/model.svg)

#### Calibre DRC 规则边界与 Stream 往返（193 项 · 静态契约通过 · 待本机运行门禁）

对全部 44 条 DRC 规则执行 `below` / `equal` / `above` 三点边界探针（覆盖 `exact_width` 双侧违规、`disjoint` 重叠/相接/分离与延伸/盲区防护）及全器件/全通孔 `stream_check` 版图零违规检查；并经 `strmout`/`strmin`/KLayout 逐层核验 17 个图层的 GDS 几何往返。

![Calibre DRC 三点边界探针、四大代工盲区反例与规则算子覆盖](manual/qa/drc.svg)

#### 实体衬底 Calibre LVS 与网表比对（29 项 · 静态契约通过 · 待本机运行门禁）

直接使用 `oa/mapfile` 导出的原生端口文字（`datatype 2`），验证全部 11 个基准电路（含 `inv_lvt` 多指并联归并与三层通孔叠层 MOM）的 OCEAN/SI/vlink 网表一致性及无 `VIRTUAL CONNECT` 实体衬底 `LVS CORRECT`；并验证尺寸错配、删除 `PTAP` 实体衬底接触及短路/开路/体端误接反例必被拦截。

![无虚拟连接实体衬底 Calibre LVS 拓扑与反例/隔离对照](manual/qa/lvs.svg)

#### Calibre xRC 寄生提取与电路前后仿（40 项 · 静态契约通过 · 待本机运行门禁）

对实体衬底接触反相器执行三阶段 Calibre xRC（无 `Vtie` 虚拟体端源），校验总寄生电容与 GDS 合并金属面积估算误差 ≤ 1%、物理体端具备直流通路且叠加 `V1`/`M2` 支路后 RC 严格增大；并在全部工艺角完成基准电路与 `mirror12` 跨库多指电流镜前后仿。

![零 Vtie 物理体端 Calibre xRC 寄生增量与 mirror12 三项故障检测](manual/qa/pex.svg)

#### TED TPDK 摘要审计与实机验证（1 项 · 静态契约通过 · 待本机运行门禁）

离线重算 `ted/` 全量配置、规则、保护环、图层、器件、模型与 Calibre 产物的规范 SHA-256 树摘要并与 `ted/tpdk.json` 核验一致；本机具备 TED 运行时时，执行真实 TED 挂载、GDS 导出、宿主 KLayout 审计、Calibre DRC/LVS、OA PCell 与 Spectre 实机验证。

![OA↔TED 同源一致性审计与 6 项 TED 运行时实机验证](manual/qa/ted.svg)

### 端到端电路量化验收结果

#### OTA5 五管单级运放（验收目标基准）

![OTA5 五管运放端到端量化结果（前后仿增益/UGF、xRC 分布与五项对照）](manual/qa/e2e_ota5.svg)

| 工艺角 | 目标增益 (dB) | 目标 UGF (MHz) | 目标 Idd (µA) | 目标 Vout (V) | 门禁前后仿容差判据 |
| --- | ---: | ---: | ---: | ---: | --- |
| **TT** | 30.343 | 26.505 | 16.336 | 0.4224 | 前仿 ±0.5 dB / ±5%；后仿 ΔGain < 1 dB、UGF 降幅 < 5%、ΔVout < 100 mV |
| **SS** | 31.408 | 18.836 | 10.739 | 0.4226 | 前仿 ±0.5 dB / ±5%；后仿 ΔGain < 1 dB、UGF 降幅 < 5%、ΔVout < 100 mV |
| **FF** | 28.919 | 35.798 | 24.459 | 0.4209 | 前仿 ±0.5 dB / ±5%；后仿 ΔGain < 1 dB、UGF 降幅 < 5%、ΔVout < 100 mV |

#### Ring5 五级环形振荡器（验收目标基准）

![Ring5 五级环振端到端量化结果（频率、单级延迟与波形质量）](manual/qa/e2e_ring5.svg)

| 工艺角 | 5 fF/级 频率 (GHz) | 5 fF 单级延迟 (ps) | 20 fF/级 频率 (GHz) | 20 fF 单级延迟 (ps) | 波形质量判据 |
| --- | ---: | ---: | ---: | ---: | --- |
| **TT** | 10.3409 | 9.7 | 3.4155 | 29.3 | ±5%，FF > TT > SS，5 fF > 20 fF，占空比 35–65%，摆幅 10–90% |
| **SS** | 8.8775 | 11.3 | 2.9171 | 34.3 | ±5%，FF > TT > SS，5 fF > 20 fF，占空比 35–65%，摆幅 10–90% |
| **FF** | 12.0029 | 8.3 | 3.9859 | 25.1 | ±5%，FF > TT > SS，5 fF > 20 fF，占空比 35–65%，摆幅 10–90% |

<a id="sec-11"></a>

## 11. 变更与来源

**`00-base.json`**　28 nm，0.9 V 平面 CMOS，标准阈值器件与四层布线与实体衬底接触。来源为原创 BSIM4 教学模型，低高阈值按假设偏移。按本机仿真的器件与电路行为校准。

**`10-resistor.json`**　增加双端多晶硅条形电阻（多孔阵列 + RES 与 CT 间距），验证两个长宽比的阻值。来源为原创矩形测试结构，方阻为假设值。

**`20-enclosure.json`**　接触孔、有源区、阱与注入层的完整包围规则。来源为 mock28 原创按比例缩放包围规则。

**`30-corners.json`**　快慢角覆盖全部器件，比较传播延迟和电阻。来源为独立合成快慢角与等效栅重叠电容，非统计模型。

**`40-vt.json`**　增加 LVT/HVT NMOS 和 PMOS，通过标记层区分，验证延迟排序。来源为原创 BSIM4 教学模型，低高阈值按假设偏移。按本机仿真的器件与电路行为校准。

**`50-mom.json`**　双端单层/多层叠层 MOM 电容，验证实际指长 l、总指数量 m 与叠层数对电容的影响。来源为原创插指 MOM 示例，边缘电容系数是假设值，未标定。

**`60-technology.json`**　定义制造网格、GDS 含 pin/label 映射、显示包、四层金属布线、标准接触/衬底/金属通孔与保护环模板，并验证 GDS 往返。来源为 mock28 独立按比例缩放四层金属与通孔示例。

**`70-schematic.json`**　为全部原语生成带 CDF 与交互回调的 OA 符号和停止视图，验证反相器与无源器件原理图及物理衬底连接 LVS。来源为原创符号和连线，调用本机 Cadence basic 引脚及原生网表工具。
