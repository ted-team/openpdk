# 本项目 PDK 使用指南

本文介绍如何在电路设计、仿真与物理验证中使用本项目提供的 PDK，涵盖 MIT 开源教学工艺 `mini` 以及本地评估工艺 `mock180` / `mock130` / `mock90` / `mock65` / `mock40` / `mock28`。

所有 SDK 命令均在项目根目录（同时包含 `sdk/` 与 `pdks/` 的目录）下执行。

## 1. 内置 PDK 一览

本项目在 `pdks/` 下提供 7 套基于 BSIM4 4.8.1（SPICE Level 54）的合成平面 CMOS 工艺库。所有库共享一致的双层金属布线结构（M1 / V1 / M2）、8 种器件、3 个工艺角（`tt`、`ff`、`ss`）与 14 条 DRC 规则，并在本地工作区中包含预编译 OA 视图。

| PDK | 供电 | 最小栅长 (`PO.W`) | 环振栅长 | 器件 / 角 / DRC | 随库 QA | 授权与定位 | 入口文档 |
| --- | ---: | ---: | ---: | --- | ---: | --- | --- |
| `mini` | 1.2 V | 0.18 µm | 0.20 µm | 8 / 3 / 14 | 302 项 | MIT，支持源码打包分发 | [使用与复建](../pdks/mini/README.md) · [手册](../pdks/mini/PDK.md) |
| `mock180` | 1.8 V | 0.18 µm | 0.20 µm | 8 / 3 / 14 | 301 项 | 本地评估，不随 `mini` 分发 | [说明](../pdks/mock180/README.md) · [手册](../pdks/mock180/PDK.md) |
| `mock130` | 1.2 V | 0.13 µm | 0.13 µm | 8 / 3 / 14 | 301 项 | 本地评估，不随 `mini` 分发 | [说明](../pdks/mock130/README.md) · [手册](../pdks/mock130/PDK.md) |
| `mock90` | 1.2 V | 0.09 µm | 0.10 µm | 8 / 3 / 14 | 301 项 | 本地评估，不随 `mini` 分发 | [说明](../pdks/mock90/README.md) · [手册](../pdks/mock90/PDK.md) |
| `mock65` | 1.2 V | 0.06 µm | 0.06 µm | 8 / 3 / 14 | 301 项 | 本地评估，不随 `mini` 分发 | [说明](../pdks/mock65/README.md) · [手册](../pdks/mock65/PDK.md) |
| `mock40` | 1.1 V | 0.04 µm | 0.04 µm | 8 / 3 / 14 | 301 项 | 本地评估，不随 `mini` 分发 | [说明](../pdks/mock40/README.md) · [手册](../pdks/mock40/PDK.md) |
| `mock28` | 0.9 V | 0.028 µm | 0.03 µm | 8 / 3 / 14 | 301 项 | 本地评估，不随 `mini` 分发 | [说明](../pdks/mock28/README.md) · [手册](../pdks/mock28/PDK.md) |

> [!NOTE]
> `mock*` 节点的电路级对标数据见 [平面 CMOS 电路对标](planar-benchmarks.md) 与 [mock180 性能对照](../pdks/mock180/README.md#性能对照)。`mini` 比各 `mock*` 多 1 项 `delivery/source`（MIT 源码 ZIP 打包、安装与独立重建校验）。

## 2. PDK 目录结构

以 `pdks/mini/` 为例（其余 `mock*` 节点采用相同目录布局）：

```text
pdks/mini/
├── cds.lib                 # Cadence 库定义：DEFINE mini ./mini
├── techfile                # OA ASCII 技术文件（层、显示绑定、网格、布线、VIA12）
├── mapfile                 # GDS Stream 映射（仅映射 drawing 用途）
├── display.drf             # Virtuoso 显示资源文件
├── pdk.json                # 紧凑工艺定义（有序模块清单，决定 OA 层号顺序）
├── provenance.json         # 来源与许可声明
├── PDK.md                  # 完整工艺设计手册（附 manual/*.svg 插图）
├── mini/                   # OA 器件库（含 libInit.il、tech.db 及 8 器件视图）
│   └── libInit.il          # 打开库时自动加载同级 ../display.drf
├── skill/                  # 按器件拆分的建库源码（build.il、pcell/、cdf/、symbol/）
├── models/spectre/         # Spectre 模型入口（{tt,ss,ff}.scs 与同目录 .sp BSIM4 卡）
├── Calibre/                # 可执行 SVRF 规则（drc/、lvs/ 及 devices.cdl、rcx/）
├── manual/                 # 设计手册 SVG 插图（display、pcell、symbol、drc）
└── qa/                     # 随库验收套件（run.py、各模块 cases.csv、ring5、ota5t）
```

## 3. 在 Virtuoso 中接入与使用

### 3.1 直接引用项目内的 PDK

新建独立的设计工作目录（切勿在 `pdks/<pdk>/` 源码目录内直接开展设计或加载 `skill/build.il`），在设计目录的 `cds.lib` 中加入目标工艺的绝对路径（以 `mini` 为例）：

```text
DEFINE basic /path/to/IC618/tools/dfII/etc/cdslib/basic
INCLUDE /path/to/openpdk/pdks/mini/cds.lib
DEFINE my_design ./my_design
```

启动 `virtuoso` 后：
- 打开 `mini`（或目标 `mock*`）任意单元时，库内 `libInit.il` 会自动加载同级的 `display.drf`。
- 新建设计单元放入您自己的设计库（例如 `my_design`），并将其技术库绑定到目标 PDK。
- 切换版本或节点前，先关闭已打开的库并避免在 `cds.lib` 中重复定义同名库。

### 3.2 导出独立可移动运行库（推荐跨工作区或换 OA 版本时使用）

若需要将 PDK 复制到其他目录、或在新的 Cadence/OA 版本中重新编译 OA 数据库，可使用 `deliver` 命令：

```bash
# 仅导出文本源码（cds.lib、techfile、mapfile、display.drf、skill、models、Calibre、qa）
python3 -m sdk deliver mini

# 导出并用本机 Virtuoso 编译 OA 器件库，同时另起进程重开核对 PCell/CDF/视图与显示包
python3 -m sdk deliver mini --oa
```

命令最后一行会打印独立运行库目录路径（位于 `~/.ted/openpdk/<工作区标识>/<pdk>/delivery/`）。将该目录整体复制到目标路径后，在设计目录的 `cds.lib` 中 `INCLUDE <独立目录>/cds.lib` 即可。

若想验证当前目录中的交付文本与手册是否和 `pdk.json` 完全一致，可执行离线或带 OA 编译的复建：

```bash
python3 -m sdk reproduce mini       # 仅需 Python 3.9+，逐字节核对交付源码、QA 与 PDK.md
python3 -m sdk reproduce mini --oa  # 额外在独立目录编译 OA 并校验 8 个 layout 与 32 个符号/停止视图
```

### 3.3 器件原语、参数单位与视图约定

全部 7 套内置工艺提供以下 8 种器件，每种器件均具备 `layout`、`symbol`、`spectre`、`auCdl`、`auLvs` 五个视图：

| 器件 | 类别 | 端口顺序 | 原理图 CDF 默认值 | 版图 PCell 参数（单位） | 网表映射与说明 |
| --- | --- | --- | --- | --- | --- |
| `nch` / `nch_lvt` / `nch_hvt` | NMOS（SVT/LVT/HVT） | `D G S B` | `w="1u"`, `l="0.2u"` | `w=1.0`, `l=0.2`（µm） | 实例前缀 `M`，BSIM4 4.8.1；LVT/HVT 通过标记层区分 |
| `pch` / `pch_lvt` / `pch_hvt` | PMOS（SVT/LVT/HVT） | `D G S B` | `w="1u"`, `l="0.2u"` | `w=1.0`, `l=0.2`（µm） | 实例前缀 `M`，版图体端 `B` 在 `M1/pin` 上提供逻辑接入点 |
| `rpoly` | 多晶条形电阻 | `A B` | `w="1u"`, `l="4u"` | `w=1.0`, `l=4.0`（µm） | 实例前缀 `R`，标记层 `RES`，方阻随工艺角倍率 `r` 缩放 |
| `mom` | 单层 M2 插指电容 | `A B` | `l="4"`, `m="4"` | `l=4.0`（µm）, `m=4`（整数） | 实例前缀 `X`，网表映射到 `l_um`、`nfinger` |

使用注意事项：
- **参数单位差异**：MOS 与电阻在原理图 CDF 中使用带 `u` 的长度字符串（如 `"1u"`），在版图 PCell 中使用 µm 浮点数（如 `1.0`）；MOM 的 `l` 为母线内沿到指尖的物理指长（须 `> 0.4 µm`），`m` 为两端合计指数量（整数 `>= 2`），两者均不带单位后缀。
- **无 callback / 无自动同步**：CDF 不含回调函数，未启用原理图到版图的自动同步（Lx）。
- **源漏接触建议**：简化 MOS PCell 固定在源漏区放置接触孔，实例化时建议保持 `w >= 1 µm`。
- **体端连接**：MOS 版图中的 `B` 端子位于 `M1/pin`（OA 逻辑接入标记，不输出至 GDS），无实体阱/衬底接触 PCell。

## 4. 在 Spectre 中使用仿真模型

每个 PDK 在 `pdks/<pdk>/models/spectre/` 下提供 `tt.scs`、`ss.scs`、`ff.scs` 以及同目录对应的 `.sp`（BSIM4 模型卡）。`.scs` 入口以相对路径包含同目录 `.sp`，并定义 `rpoly` 与 `mom` 子电路。

仿真时只需 `include` 单个工艺角的 `.scs`（不可在同一仿真中混用多个工艺角）：

```spectre
simulator lang=spectre
global 0
include "/path/to/openpdk/pdks/mini/models/spectre/tt.scs"

Vdd (vdd 0) vsource dc=1.2
Vin (in 0) vsource dc=0.6
Mn (out in 0 0) nch w=1u l=0.2u
Mp (out in vdd vdd) pch w=2u l=0.2u
R1 (out n1) rpoly w=1u l=4u
X1 (n1 0) mom l_um=4 nfinger=5

dcOp dc
```

模型公式与约定：
- **MOS**：BSIM4 4.8.1（`level=54 version=4.8.1`，标称温度 27 °C）。仅使用 Spectre。
- **电阻 `rpoly`**：`R = Rsh * r_corner * l / w`（例如 `mini` 的 `tt` 角为 `100 Ω/□`，`ff` 为 `0.9×`，`ss` 为 `1.1×`）。
- **电容 `mom`**：`C = (nfinger - 1) * (l_um - 0.4) * edge_ff_um`（`mini` 及各 `mock*` 的 `edge_ff_um = 0.2 fF/µm`，三个角共用同一系数）。

## 5. 使用 Calibre 规则（DRC / LVS / xRC）

每个 PDK 的 `Calibre/` 目录中均已随库生成可执行的 SVRF 规则，默认顶层名为 `TOP`：
- `Calibre/drc/<pdk>.drc`
- `Calibre/lvs/<pdk>.lvs` 与 `Calibre/lvs/devices.cdl`（MOM 原语端口声明）
- `Calibre/rcx/<pdk>.pex`

若要针对自己的顶层单元名（例如 `my_ota`）生成规则，使用 `calibre` 命令（无需 EDA 许可）：

```bash
# 生成全部三套规则（DRC + LVS + xRC），输出目录默认在 ~/.ted/openpdk/... 下
python3 -m sdk calibre mini --top my_ota

# 仅生成某类规则并指定新建输出目录
python3 -m sdk calibre mini --kind drc --top my_ota --out /path/to/new_dir
```

在各自独立的工作目录中运行 Calibre（避免不同检查复用同一数据库）：

```bash
# 1) DRC：工作目录放入 layout.gds
calibre -drc "$RULES/drc/mini.drc"

# 2) LVS：工作目录放入带端口文本的 layout.gds、source.cdl 与 devices.cdl
cp "$RULES/lvs/devices.cdl" .
calibre -lvs -hier -spice extracted.sp "$RULES/lvs/mini.lvs"

# 3) xRC：工作目录放入带端口文本的 layout.gds，按三阶段顺序执行
calibre -xrc -phdb "$RULES/rcx/mini.pex"
calibre -xrc -pdb -rc "$RULES/rcx/mini.pex"
calibre -xrc -fmt -rc "$RULES/rcx/mini.pex"
```

关键约定与边界：
- **端口与体网文本**：LVS/xRC 读取布线金属（`M1`、`M2`）同层同号的文本作为端口；NMOS 衬底体网通过保留层（默认 `250/0`）上的文本 `vss` 标注，PMOS 井体网通过 `NW` 上的文本 `vdd` 标注。由于规则开启了 `VIRTUAL CONNECT NAME "vdd" "vss"`，缺少实体衬底接触时可能掩盖部分电源开路。
- **判断结果不能只看退出码**：Calibre 退出码为 0 时仍可能出现违规或 `INCORRECT`，请务必检查 `drc.summary`、`lvs.report` 与 `pex.report`。
- **xRC 范围与体端处理**：xRC 仅建模 `M1`/`M2` 方阻、对地面积电容及 `V1` 面积缩放电阻（地网为 `VSS`），未建模耦合电容、接触孔电阻或工艺角变化；提取出的后仿网表中 MOS 体端若无物理井接触将悬空，可参考 `pdks/mini/qa/e2e/ota5t/pex.py` 显式补接虚拟体端后再仿真。

## 6. 查询 PDK 信息、显示资源与设计手册

### 6.1 只读查询命令（无需 EDA）

`query` 命令按模块检索器件、参数、规则、工艺角、图层和布线技术信息；匹配成功退出码 `0`，无匹配退出码 `1`，参数或配置错误退出码 `2`。

```bash
python3 -m sdk help query
python3 -m sdk query all mini MOM电容
python3 -m sdk query pcell mini mom --exact --json
python3 -m sdk query symbol mini nch --exact
python3 -m sdk query model mock65 pch_lvt --corner ff --json
python3 -m sdk query drc mini M1.ENC.CT --exact
python3 -m sdk query lvs mini mom
python3 -m sdk query corner mock28
python3 -m sdk query layer mini M1 --exact --json
python3 -m sdk query tech mini VIA12 --exact
```

追加 `--verified` 可读取本机最近一次通过回归的归档版本（`verified/LATEST`），默认读取当前工作区定义。

### 6.2 导出或自定义显示资源（DRF / techDisplays / SVG）

```bash
# 按已注册 PDK 导出 display.drf、techDisplays.tf、preview.svg 与 display.json
python3 -m sdk display mini
python3 -m sdk display mini --theme light

# 脱离 SDK 独立使用单文件脚本（仅依赖 Python 标准库）
python3 sdk/display.py --name demo --layers NW OD PO CT M1 M1/pin V1 M2
python3 sdk/display.py --name demo --layermap pdks/mini/mapfile --theme light
```

可通过 `--overrides styles.json` 局部覆盖指定层/用途的 `color`、`fill` 或 `line`（例如 `{"M1":{"color":"#53acef","fill":"stripe"},"M1/pin":{"line":"bold"}}`）。详见 [README.md](../README.md#独立生成显示资源)。

## 7. 运行随库 QA 与端到端电路例

每个内置 PDK 都携带完整的 `qa/` 目录，所有测试库、日志和报告均写入 `~/.ted/openpdk/` 下的本机运行目录，不会污染 PDK 源码目录。

### 7.1 随库 QA 套件

```bash
# 仅查看测例计划（免 EDA）
python3 pdks/mini/qa/run.py --list

# 运行完整实机门禁并核对全部测例（需要 Virtuoso / vlink / Spectre / Calibre / KLayout）
python3 pdks/mini/qa/run.py

# 核对当前版本的验收状态与缺项
python3 -m sdk qa mini --missing
python3 -m sdk qa mini --json
```

对于通过 `deliver` 移动到其他位置的独立运行库，在运行库根目录通过 `--sdk` 指定同版本 OpenPDK 根目录：

```bash
python3 qa/run.py --sdk /path/to/openpdk --list
python3 qa/run.py --sdk /path/to/openpdk
```

### 7.2 五级反相器环振（`qa/e2e/ring5`）

仅需 Python 3 与 Spectre，覆盖 `tt`、`ss`、`ff` 三角与每级 5 fF / 20 fF 两种负载：

```bash
python3 pdks/mini/qa/e2e/ring5/verify.py
python3 pdks/mock65/qa/e2e/ring5/verify.py
```

详细测试条件与判据见 [mini ring5 说明](../pdks/mini/qa/e2e/ring5/README.md)。

### 7.3 五管单级 OTA 端到端示例（`qa/e2e/ota5t`）

在隔离库 `<pdk>_ota` 中验证 `ota5` 原理图与版图构建、SI 导出、Stream GDS 导出、Calibre DRC/LVS/xRC、三角前后仿及 4 项故障/敏感性对照实验：

```bash
# 从脚本重建 OA 原理图与版图并执行完整验证（适用于 mini 及所有 mock*）
python3 pdks/mini/qa/e2e/ota5t/verify.py
python3 pdks/mock180/qa/e2e/ota5t/verify.py

# 若存在预编译的 mini_ota OA 视图，可追加 --saved 直接核验已有视图
python3 pdks/mini/qa/e2e/ota5t/verify.py --saved
```

若在移动后的独立运行库中单独运行 OTA 测例，先设置环境变量 `OPENPDK_SDK=/path/to/openpdk`。要在 Virtuoso 中交互查看 `mini_ota / ota5`，参考 [mini ota5t 说明](../pdks/mini/qa/e2e/ota5t/README.md#在-virtuoso-打开)。

## 8. 适用边界与限制

- 本项目全部 PDK 均为合成或简化拟合模型，仅用于教学、流程演示与工具链回归，**不得用于流片签核**，也不代表任何晶圆厂设计规则。
- `mini` 采用 MIT 许可，支持通过 `package` / `install` 制作可重现源码包；`mock*` 节点仅限本地评估，不继承 `mini` 的分发授权。
- 物理与仿真边界：仅覆盖两层金属（M1/M2）与单层通孔（V1）；无实体衬底/井接触 PCell；未建模器件失配、噪声、全温扫描、统计蒙特卡洛、射频寄生、电迁移或任意几何签核。
