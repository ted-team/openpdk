# 本项目 PDK 使用指南

本文介绍如何在电路设计、仿真与物理验证中使用本项目提供的 PDK，涵盖 MIT 开源教学工艺 `mini` 以及MIT 开源合成工艺 `mock180` / `mock130` / `mock90` / `mock65` / `mock40` / `mock28`。

所有 SDK 命令均在项目根目录（同时包含 `sdk/` 与 `pdks/` 的目录）下执行。

## 1. 内置 PDK 一览

本项目在 `pdks/` 下提供 7 套基于 BSIM4 4.8.1（SPICE Level 54）的合成平面 CMOS 工艺库。所有库均具备完整的 17 层物理与标记层（含 `NP`/`PP` 注入与四层金属 `M1`–`M4` + `V1`–`V3`）、8 种器件、3 个工艺角（`tt`、`ff`、`ss`）、44 条按工艺节点比例缩放的 DRC 规则、7 个标准通孔（`M1_OD`/`M1_PO`/`M1_NW`/`M1_SUB`/`VIA12`/`VIA23`/`VIA34`）、保护环模板（`NTAP_RING`/`PTAP_RING`）、CDF 交互回调与无虚拟连接的实体衬底 LVS/xRC，并在本地工作区中包含预编译 OA 视图。

| PDK | 供电 | 最小栅长 (`PO.W`) | 环振栅长 | 制造网格 | 图层 / 器件 / 角 / DRC | 随库 QA | 交付与授权 | 入口文档 |
| --- | ---: | ---: | ---: | ---: | --- | ---: | --- | --- |
| `mini` | 1.2 V | 0.18 µm | 0.20 µm | 0.005 µm | 17 / 8 / 3 / 44 | 482 项 | `oa/` + `ted/`，MIT，支持源码包 | [使用与复建](../pdks/mini/README.md) · [MD](../pdks/mini/PDK.md) · [PDF](../pdks/mini/PDK.pdf) |
| `mock180` | 1.8 V | 0.18 µm | 0.20 µm | 0.005 µm | 17 / 8 / 3 / 44 | 481 项 | `oa/` + `ted/`，MIT | [说明](../pdks/mock180/README.md) · [MD](../pdks/mock180/PDK.md) · [PDF](../pdks/mock180/PDK.pdf) |
| `mock130` | 1.2 V | 0.13 µm | 0.13 µm | 0.005 µm | 17 / 8 / 3 / 44 | 481 项 | `oa/` + `ted/`，MIT | [说明](../pdks/mock130/README.md) · [MD](../pdks/mock130/PDK.md) · [PDF](../pdks/mock130/PDK.pdf) |
| `mock90` | 1.2 V | 0.09 µm | 0.10 µm | 0.005 µm | 17 / 8 / 3 / 44 | 481 项 | `oa/` + `ted/`，MIT | [说明](../pdks/mock90/README.md) · [MD](../pdks/mock90/PDK.md) · [PDF](../pdks/mock90/PDK.pdf) |
| `mock65` | 1.2 V | 0.06 µm | 0.06 µm | 0.005 µm | 17 / 8 / 3 / 44 | 481 项 | `oa/` + `ted/`，MIT | [说明](../pdks/mock65/README.md) · [MD](../pdks/mock65/PDK.md) · [PDF](../pdks/mock65/PDK.pdf) |
| `mock40` | 1.1 V | 0.04 µm | 0.04 µm | 0.005 µm | 17 / 8 / 3 / 44 | 481 项 | `oa/` + `ted/`，MIT | [说明](../pdks/mock40/README.md) · [MD](../pdks/mock40/PDK.md) · [PDF](../pdks/mock40/PDK.pdf) |
| `mock28` | 0.9 V | 0.028 µm | 0.03 µm | 0.001 µm | 17 / 8 / 3 / 44 | 481 项 | `oa/` + `ted/`，MIT | [说明](../pdks/mock28/README.md) · [MD](../pdks/mock28/PDK.md) · [PDF](../pdks/mock28/PDK.pdf) |

> [!NOTE]
> `mock*` 节点的电路级对标数据见 [平面 CMOS 电路对标](planar-benchmarks.md) 与 [mock180 性能对照](../pdks/mock180/README.md#性能对照)。`mini` 比各 `mock*` 多 1 项 `delivery/source`（MIT 源码 ZIP 打包、安装与独立重建校验）。

## 2. PDK 目录结构

以 `pdks/mini/` 为例（其余 `mock*` 节点采用相同目录布局）：

```text
pdks/mini/
├── pdk.json                # 紧凑工艺定义（有序模块清单，决定 OA 层号顺序）
├── provenance.json         # 来源与许可声明
├── PDK.md                  # 完整工艺设计手册（Markdown 源，附 manual/*.svg 与 manual/e2e/*.png）
├── PDK.pdf                 # 与 PDK.md、Web 交互文档严格同源的 A4 可打印矢量 PDF 手册
├── manual/                 # 设计手册 SVG 插图（display、pcell、symbol、drc）与 E2E 实测截图（e2e/*.png）
├── oa/                     # Cadence OpenAccess 版本（未来将并列扩展 aether/、westdb/）
│   ├── cds.lib             # Cadence 库定义：DEFINE mini ./mini
│   ├── techfile            # OA ASCII 技术文件（17 层、显示绑定、网格、4M 布线、7 标准通孔与保护环 MPP）
│   ├── mapfile             # GDS Stream 映射（含 PO/M1-M4 的 drawing/pin/label）
│   ├── display.drf         # Virtuoso 显示资源文件（27 个显示包）
│   ├── mini/               # OA 器件库（含 libInit.il、tech.db 及 8 器件视图）
│   ├── skill/              # 按器件拆分的建库源码（build.il、callbacks.il、pcell/、cdf/、symbol/）
│   ├── models/spectre/     # Spectre 模型入口（{tt,ss,ff}.scs 与同目录 .sp BSIM4 卡）
│   └── Calibre/            # 可执行 SVRF 规则（drc/、lvs/ 及 devices.cdl、rcx/）
├── ted/                    # TED TPDK 版本（由 SDK 直接生成，免耗时适配流程，含完整实机验证）
│   ├── mini.yaml           # TED 主配置（${PDKS_FOLDER}/mini/... 便携路径，指向 ../oa/mini PCell）
│   ├── drc.yaml            # 网格、DBU、tap 与规则元数据
│   ├── drc_name_mapping.yaml / guardring_types.yaml / tpdk.json
│   ├── layers/             # 17 层 drawing + PO/M1-M4 pin/label 规则 YAML
│   ├── cells/ / cell_map/ / mos_bounds/ / mos_fields/ / virtuoso/ / netlist/ / initial/
│   ├── models/             # Spectre toplevel.scs 多角模型库与各角卡
│   ├── foundry/            # layermap、display.drf、techfile 与 cds.lib
│   └── calibre/            # 兼容 TED INCLUDE 包装的 DRC/LVS/xRC SVRF 规则
└── qa/                     # 随库验收套件（run.py、各模块 cases.csv、ring5、ota5t）
```

## 3. 在 Virtuoso 中接入与使用

### 3.1 直接引用项目内的 PDK

新建独立的设计工作目录（切勿在 `pdks/<pdk>/` 源码目录内直接开展设计或加载 `skill/build.il`），在设计目录的 `cds.lib` 中加入目标工艺的绝对路径（以 `mini` 为例）：

```text
DEFINE basic /path/to/IC618/tools/dfII/etc/cdslib/basic
INCLUDE /path/to/openpdk/pdks/mini/oa/cds.lib
DEFINE my_design ./my_design
```

启动 `virtuoso` 后：
- 打开 `mini`（或目标 `mock*`）任意单元时，库内 `oa/<pdk>/libInit.il` 会自动加载同级的 `oa/display.drf` 与 `oa/skill/callbacks.il`（定义 `opdkMosCB`/`opdkResCB`/`opdkMomCB`）。
- 在版图中使用 Create → Via 可直接放置 `M1_OD`/`M1_PO`/`M1_NW`/`M1_SUB`/`VIA12`/`VIA23`/`VIA34`；使用 Create → Multipart Path 可直接绘制 `NTAP_RING`/`PTAP_RING` 保护环。
- 新建设计单元放入您自己的设计库（例如 `my_design`），并将其技术库绑定到目标 PDK。
- 切换版本或节点前，先关闭已打开的库并避免在 `cds.lib` 中重复定义同名库。

### 3.1.1 直接在 TED 中使用与实机验证（`ted/`）

每个 PDK 的 `ted/` 目录已由 SDK 按 TED TPDK 标准格式直接生成，无需运行耗时的 TED 工艺适配流程：

```bash
# 重新直出或刷新 ted/ 目录（免 EDA，毫秒级完成）
python3 -m sdk ted mini

# 离线核对文件完整性与 tpdk.json 的规范 SHA-256 摘要
python3 -m sdk ted mini --check

# 挂载真实 TED 运行时执行全套实机验证（PDK 解析、单管/反相器/LVT 反相器、OA PCell 五管 OTA、宿主 KLayout 审计与 Spectre 瞬态）
python3 -m sdk ted mini --verify
```

### 3.2 导出独立可移动运行库（推荐跨工作区或换 OA 版本时使用）

若需要将 PDK 复制到其他目录、或在新的 Cadence/OA 版本中重新编译 OA 数据库，可使用 `deliver` 命令：

```bash
# 仅导出文本源码（oa/、ted/、qa/）
python3 -m sdk deliver mini

# 导出并用本机 Virtuoso 编译 oa/<pdk> 器件库，同时另起进程重开核对 PCell/CDF/视图与显示包
python3 -m sdk deliver mini --oa
```

命令最后一行会打印独立运行库目录路径（位于 `~/.ted/openpdk/<工作区标识>/<pdk>/delivery/`）。将该目录整体复制到目标路径后，在设计目录的 `cds.lib` 中 `INCLUDE <独立目录>/oa/cds.lib` 即可。若交付树中移除 `ted/` 目录仅保留 `oa/`，端到端示例会自动退化为纯 Virtuoso OA 绘制路径。

若想验证当前目录中的交付文本与手册是否和 `pdk.json` 完全一致，可执行离线或带 OA 编译的复建：

```bash
python3 -m sdk reproduce mini       # 仅需 Python 3.9+，逐字节核对交付源码、QA 与 PDK.md
python3 -m sdk reproduce mini --oa  # 额外在独立目录编译 OA 并校验 8 个 layout 与 32 个符号/停止视图
```

### 3.3 器件原语、参数单位与视图约定

全部 7 套内置工艺提供以下 8 种器件，每种器件均具备 `layout`、`symbol`、`spectre`、`auCdl`、`auLvs` 五个视图：

| 器件 | 类别 | 原理图 / 版图端口 | 原理图 CDF 默认值 | 版图 PCell 参数 | 网表映射与说明 |
| --- | --- | --- | --- | --- | --- |
| `nch` / `nch_lvt` / `nch_hvt` | 多指多孔 NMOS | `D G S B` / `D G S` | `w="1u"`, `wf="1u"`, `l="0.2u"`, `nf="1"`, `m="1"` | `w`, `l`, `nf`（字符串，兼容浮点） | 自动排布源漏 `CT` 阵列与 `NP` 注入；衬底经顶层 `M1_SUB`/`PTAP_RING` 物理接地 |
| `pch` / `pch_lvt` / `pch_hvt` | 多指多孔 PMOS | `D G S B` / `D G S B` | `w="1u"`, `wf="1u"`, `l="0.2u"`, `nf="1"`, `m="1"` | `w`, `l`, `nf`（字符串，兼容浮点） | 内置 `PP` 注入与 `NW` 阱区（含 `B` 引脚）；阱电位经顶层 `M1_NW`/`NTAP_RING` 物理接电源 |
| `rpoly` | 多孔多晶条形电阻 | `A B` / `A B` | `w="1u"`, `l="4u"`, `m="1"` | `w`, `l`（字符串，兼容浮点） | 标记层 `RES` 与端头 `CT` 满足 `RES.S.CT`，两端自动排布多孔阵列 |
| `mom` | 单层/多层 MOM 电容 | `A B` / `A B` | `l="4"`, `m="4"`, `botLayer="2"`, `topLayer="2"`, `nlayer="1"` | `l`, `m`, `botLayer`, `topLayer` | 跨层自动填充 `V1`–`V3` 母线通孔阵列，网表映射到 `l_um`、`nfinger`、`nlayer` |

使用注意事项：
- **统一参数与 CDF 回调（Layout XL 就绪）**：原理图 CDF 与版图 PCell 统一采用带单位字符串参数（如 `"1u"`、`"0.2u"`，PCell 同时向后兼容 µm 数值）。修改 `w`/`wf`/`l`/`nf`/`m` 或 `botLayer`/`topLayer` 时，`skill/callbacks.il` 自动完成网格对齐、下限钳位和总宽/单指宽/叠层数联动。
- **自动多孔源漏阵列**：MOS PCell 根据单指宽 `wf = w / nf` 与工艺 `CT.W`/`CT.S`/`OD.ENC.CT` 规则居中排布最大数量源漏接触孔；`rpoly` 根据条宽 `w` 自动排布端头接触孔阵列。
- **真实物理衬底与阱接触**：NMOS 版图不再包含假 `M1/pin` 体端，PMOS 版图内置 `NW` 阱区；设计者在顶层放置标准通孔 `M1_SUB`/`M1_NW` 或 `PTAP_RING`/`NTAP_RING` 保护环实现物理体端连接。

## 4. 在 Spectre 中使用仿真模型

每个 PDK 在 `pdks/<pdk>/oa/models/spectre/` 下提供 `tt.scs`、`ss.scs`、`ff.scs` 以及同目录对应的 `.sp`（BSIM4 模型卡）。`.scs` 入口以相对路径包含同目录 `.sp`，并定义 `rpoly` 与 `mom` 子电路。

仿真时只需 `include` 单个工艺角的 `.scs`（不可在同一仿真中混用多个工艺角）：

```spectre
simulator lang=spectre
global 0
include "/path/to/openpdk/pdks/mini/oa/models/spectre/tt.scs"

Vdd (vdd 0) vsource dc=1.2
Vin (in 0) vsource dc=0.6
Mn (out in 0 0) nch w=1u l=0.2u nf=1 m=1
Mp (out in vdd vdd) pch w=2u l=0.2u nf=1 m=1
R1 (out n1) rpoly w=1u l=4u m=1
X1 (n1 0) mom l_um=4 nfinger=5 nlayer=1

dcOp dc
```

模型公式与约定：
- **MOS**：BSIM4 4.8.1（`level=54 version=4.8.1`，标称温度 27 °C），`w` 为总宽度（`wf = w / nf`），`m` 为并联倍数。仅使用 Spectre。
- **电阻 `rpoly`**：`R = (Rsh * r_corner * l / w) / m`（例如 `mini` 的 `tt` 角为 `100 Ω/□`，`ff` 为 `0.9×`，`ss` 为 `1.1×`）。
- **电容 `mom`**：`C = nlayer * (nfinger - 1) * (l_um - mom_fw) * edge_ff_um`（`mini` 的 `mom_fw = 0.4 µm`，三个角共用 `edge_ff_um = 0.2 fF/µm`）。

## 5. 使用 Calibre 规则（DRC / LVS / xRC）

每个 PDK 的 `oa/Calibre/` 目录中均已随库生成可执行的 SVRF 规则，默认顶层名为 `TOP`：
- `oa/Calibre/drc/<pdk>.drc`
- `oa/Calibre/lvs/<pdk>.lvs` 与 `oa/Calibre/lvs/devices.cdl`（MOM 原语端口声明）
- `oa/Calibre/rcx/<pdk>.pex`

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
- **原生端口导出与真实实体衬底 LVS**：OA 版图中在 `M1`–`M4` 的 `label` 用途上放置的端口文字会经 `mapfile`（datatype 2）直接写入 GDS，供 Calibre LVS/xRC 读取（无需额外补写文本或 `250/0` 假衬底标签）。LVS 按 `NP`/`PP` 识别 `nsd`/`psd`/`ntap`/`ptap`，通过 `SCONNECT ntap g_NW` 与 `SCONNECT ptap psub` 实现实体体端连接（**无 `VIRTUAL CONNECT`**），并开启 `LVS REDUCE PARALLEL MOS YES` 支持多指并联归并；缺失 `PTAP`/`NTAP` 会直接报 LVS `INCORRECT`。
- **判断结果不能只看退出码**：Calibre 退出码为 0 时仍可能出现违规或 `INCORRECT`，请务必检查 `drc.summary`、`lvs.report` 与 `pex.report`。
- **四层金属 xRC 与实体体端**：xRC 建模 `M1`–`M4` 方阻、对地面积电容及 `V1`–`V3` 面积缩放电阻（地网为 `VSS`），未建模耦合电容、接触孔电阻或工艺角变化；具备物理 `PTAP`/`NTAP` 的版图提取出的后仿网表所有 MOS 体端均直接具有到 `VSS`/`VDD` 的电阻直流通路，无需任何 `Vtie` 虚拟体端补丁即可直接仿真。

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
python3 sdk/display.py --name demo --layermap pdks/mini/oa/mapfile --theme light
```

可通过 `--overrides styles.json` 局部覆盖指定层/用途的 `color`、`fill` 或 `line`（例如 `{"M1":{"color":"#53acef","fill":"stripe"},"M1/pin":{"line":"bold"}}`）。详见 [README.md](../README.md#独立生成显示资源)。

### 6.3 交互式 Web 文档、同源 PDF 与 E2E 实测截图

每个内置 PDK 均提供三套严格同源（源自 `sdk/manual.py` 的 `document()` 模型）的设计手册视图：Markdown (`PDK.md`)、本地交互式 Web 文档 (`sdk serve`) 与矢量 A4 PDF (`PDK.pdf`)，并在第 9 章嵌入 Virtuoso 实机原理图、版图与 Spectre 仿真波形截图（`manual/e2e/`）：

```bash
# 启动本地 Web 文档服务器并自动打开浏览器（支持全文检索、DRC 筛选、工艺角过滤、MOS/rpoly/MOM 实时尺寸计算器、大图缩放及 /PDK.pdf 下载）
python3 -m sdk serve mini
python3 -m sdk serve mock28 --port 8080 --no-browser

# 从同一内容源同步生成 PDK.md、PDK.pdf 或交互式 HTML 文件
python3 -m sdk doc mini --pdf
python3 -m sdk doc mini --html /tmp/mini-doc.html

# 重新在本地调用 Virtuoso/TED 与 Spectre 采集 OTA5 / Ring5 的 6 张实测 PNG 截图（支持 --backend auto|ted|oa）
python3 -m sdk capture mini
```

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
# 从脚本重建 OA 原理图与专业模拟版图并执行完整验证（默认 --backend auto：有 ted/ 与 TED 运行时则用 TED，否则自动退化为纯 OA 绘制）
python3 pdks/mini/qa/e2e/ota5t/verify.py
python3 pdks/mini/qa/e2e/ota5t/verify.py --backend oa     # 显式验证纯 Virtuoso OA 退化路径（同样含共扩散电流镜、2D 共质心差分对与闭合 M1 保护环）
python3 pdks/mock180/qa/e2e/ota5t/verify.py

# 若存在预编译的 mini_ota OA 视图，可追加 --saved 直接核验已有视图
python3 pdks/mini/qa/e2e/ota5t/verify.py --saved
```

若在移动后的独立运行库中单独运行 OTA 测例，先设置环境变量 `OPENPDK_SDK=/path/to/openpdk`。详见 [mini ota5t 说明](../pdks/mini/qa/e2e/ota5t/README.md)。

## 8. 适用边界与限制

- 本项目全部 PDK 均为合成或简化拟合模型，仅用于教学、流程演示与工具链回归，**不得用于流片签核**，也不代表任何晶圆厂设计规则。
- 所有内置节点采用 [MIT 许可](../LICENSE)，随仓库分发。`mini` 另支持通过 `package` / `install` 制作可重现源码包。
- 物理与仿真边界：当前提供 4 层金属（`M1`–`M4`）、3 级通孔（`V1`–`V3`）、多指多孔 PCell、标准衬底/阱通孔（`M1_NW`/`M1_SUB`）与保护环模板（`NTAP_RING`/`PTAP_RING`）；xRC 仅建模对地面积电容与通孔/金属方阻，未建模耦合电容、器件失配、噪声、全温扫描、统计蒙特卡洛、射频寄生、电迁移或任意几何签核。
