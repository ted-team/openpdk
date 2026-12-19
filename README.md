# OpenPDK · 工艺库与 PDK 开发 SDK

[PDK 使用指南](docs/using-pdk.md) · [SDK 开发 PDK 指南](docs/developing-pdk.md) · [mini 复建指南](pdks/mini/README.md) · [mini 设计手册](pdks/mini/PDK.md) · [平面工艺对标](docs/planar-benchmarks.md) · [开发技能](skills/openpdk-dev/SKILL.md)

OpenPDK 是一个用于**构建、验证与交付合成平面 CMOS PDK** 的开发工具链（`sdk/`）及其配套工艺库集合（`pdks/`）。项目支持：

1. **直接使用内置 PDK**：提供 MIT 许可的教学示例 `mini` 及 6 套 MIT 开源合成节点（`mock180` / `mock130` / `mock90` / `mock65` / `mock40` / `mock28`）。每个 PDK 目录同时交付 **Cadence OA 版本（`oa/`）** 与 **TED TPDK 版本（`ted/`，由 SDK 直接生成，免去耗时 TED 工艺适配流程，但保留完整实机验证）**，未来还可扩展 `aether/` 与 `westdb/`。开箱包含 OA 器件库、PCell/CDF/Symbol SKILL、BSIM4 4.8.1 Spectre 模型、Calibre DRC/LVS/xRC 规则、TED TPDK 产物、同源 MD/Web/PDF 手册与随库 QA。
2. **使用 SDK 开发自定义 PDK**：以有序 JSON 请求驱动技术文件、DRF、PCell、原理图符号、停止视图、Spectre 模型、Calibre SVRF、TED TPDK（`sdk ted`）、随库 QA 与同源 `PDK.md`/`PDK.pdf`/Web 手册的自动生成，并提供离线一致性和实机 Virtuoso / TED / Spectre / Calibre / vlink 全链路验收门禁。

## 仓库结构与内置 PDK

```text
openpdk/
├── sdk/        # OpenPDK SDK 核心源码（Python 3.9+ 标准库实现，命令行入口 python3 -m sdk）
├── pdks/       # 内置工艺库：mini（MIT）与 mock180/130/90/65/40/28（MIT）
├── tests/      # 单元测试套件（python3 -m unittest discover -s tests -v）
├── tools/      # 实机门禁入口（accept-pdk.sh）与 mini 插图生成脚本
├── docs/       # 使用、开发、手册规范、表征、连通性、门禁、分发与对标文档
└── skills/     # Agent 开发技能说明（openpdk-dev）
```

| PDK | 供电 | 最小栅长 (`PO.W`) | 图层 / 金属 / 器件 / 角 / DRC | 随库 QA | 交付形态 | 文档入口 |
| --- | ---: | ---: | --- | ---: | --- | --- |
| `mini` | 1.2 V | 0.18 µm | 17 / 4M / 8 / 3 / 44 | 482 项 | `oa/` + `ted/`（MIT，支持源码包） | [指南](pdks/mini/README.md) · [MD 手册](pdks/mini/PDK.md) · [PDF 手册](pdks/mini/PDK.pdf) |
| `mock180` | 1.8 V | 0.18 µm | 17 / 4M / 8 / 3 / 44 | 481 项 | `oa/` + `ted/`（MIT） | [说明](pdks/mock180/README.md) · [MD 手册](pdks/mock180/PDK.md) · [PDF 手册](pdks/mock180/PDK.pdf) |
| `mock130` | 1.2 V | 0.13 µm | 17 / 4M / 8 / 3 / 44 | 481 项 | `oa/` + `ted/`（MIT） | [说明](pdks/mock130/README.md) · [MD 手册](pdks/mock130/PDK.md) · [PDF 手册](pdks/mock130/PDK.pdf) |
| `mock90` | 1.2 V | 0.09 µm | 17 / 4M / 8 / 3 / 44 | 481 项 | `oa/` + `ted/`（MIT） | [说明](pdks/mock90/README.md) · [MD 手册](pdks/mock90/PDK.md) · [PDF 手册](pdks/mock90/PDK.pdf) |
| `mock65` | 1.2 V | 0.06 µm | 17 / 4M / 8 / 3 / 44 | 481 项 | `oa/` + `ted/`（MIT） | [说明](pdks/mock65/README.md) · [MD 手册](pdks/mock65/PDK.md) · [PDF 手册](pdks/mock65/PDK.pdf) |
| `mock40` | 1.1 V | 0.04 µm | 17 / 4M / 8 / 3 / 44 | 481 项 | `oa/` + `ted/`（MIT） | [说明](pdks/mock40/README.md) · [MD 手册](pdks/mock40/PDK.md) · [PDF 手册](pdks/mock40/PDK.pdf) |
| `mock28` | 0.9 V | 0.028 µm | 17 / 4M / 8 / 3 / 44 | 481 项 | `oa/` + `ted/`（MIT） | [说明](pdks/mock28/README.md) · [MD 手册](pdks/mock28/PDK.md) · [PDF 手册](pdks/mock28/PDK.pdf) |

> `mock*` 合成库均不包含在 `mini` 的 MIT 源码分发包中，对标数据见 [平面 CMOS 电路对标](docs/planar-benchmarks.md) 与 [mock180 说明](pdks/mock180/README.md)。

---

## 一、使用本项目提供的 PDK

完整教程（含 Virtuoso 接入、器件参数单位、Spectre 仿真、Calibre 规则、随库 QA 与 OTA/环振示例）请阅读 **[PDK 使用指南](docs/using-pdk.md)**。

### 1. 直接在 Virtuoso / TED 中使用或导出独立运行库

在独立设计工作区的 `cds.lib` 中 `INCLUDE` 目标 PDK 的 `oa/cds.lib` 绝对路径（以 `mini` 为例，其它节点将 `mini` 替换为 `mock180` 等），打开器件库时 `oa/mini/libInit.il` 会自动加载同级 `oa/display.drf` 与交互回调 `oa/skill/callbacks.il`：

```text
INCLUDE /path/to/openpdk/pdks/mini/oa/cds.lib
```

也可直接查阅 [OA PCell](pdks/mini/oa/skill/pcell/)、[CDF](pdks/mini/oa/skill/cdf/)、[Symbol](pdks/mini/oa/skill/symbol/)、[模型](pdks/mini/oa/models/)、[Calibre 规则](pdks/mini/oa/Calibre/) 与 [TED TPDK](pdks/mini/ted/)。SDK 直接生成 TED 产物（免去耗时工艺适配流程），并支持离线审计与真实 TED 运行时全套测试验证：

```bash
python3 -m sdk ted mini --check     # 免 EDA，离线核对 ted/ 文件清单与 tpdk.json SHA-256 摘要
python3 -m sdk ted mini --verify    # 挂载真实 TED 运行时执行单管/反相器/LVT/OA PCell OTA5 与 Spectre 实机验证
python3 -m sdk deliver mini --oa    # 导出包含 oa/ + ted/ + qa/ 的独立交付树，编译 OA 并重开校验；省略 --oa 仅导出文本源码
python3 -m sdk reproduce mini       # 仅需 Python 3.9+，从 pdk.json 离线展开并逐字节核对 oa/、ted/、qa/ 与手册
python3 -m sdk reproduce mini --oa  # 额外在独立目录用 Virtuoso 编译并校验 OA 器件库
python3 -m sdk paths mini           # 查看本机运行、构建与验收状态目录（~/.ted/openpdk/<工作区标识>/mini）
```

### 2. 运行随库 QA 与端到端电路例

所有内置 PDK 均随库交付 [qa/](pdks/mini/qa/README.md) 验收套件。以 `mini` 为例，17 个图层、4 层金属、8 种器件、3 个工艺角、44 条 DRC 规则及 TED TPDK 展开为 15 个模块、482 项检查（`mock*` 为 481 项，不含 MIT 源码包项）：

```bash
python3 pdks/mini/qa/run.py --list  # 免 EDA，列出全部测例计划
python3 pdks/mini/qa/run.py         # 运行完整门禁并核对全部结果
python3 -m sdk qa mini --missing    # 严格核对当前版本的验收记录，缺测或过期返回非零
python3 -m sdk qa mini --json       # 以 JSON 输出逐项结果
```

移动到其他路径的独立运行库需指定包含同版节点定义的 SDK 根目录：`python3 qa/run.py --sdk /path/to/openpdk`。

内置两套端到端电路基准（`mini` 及全部 `mock*` 均提供，MOS 均采用 BSIM4 4.8.1 Level 54）：
- **五级反相器环振**（[mini/qa/e2e/ring5](pdks/mini/qa/e2e/ring5/README.md)）：在三角和 5 fF / 20 fF 两种负载下校验频率、延迟、占空比、周期稳定性与摆幅。仅需 Python 3 + Spectre：`python3 pdks/mini/qa/e2e/ring5/verify.py`。版图采用连续共扩散五级反相器阵列 + 双极性闭合标准 M1 保护环（默认 TED 生成，无 `ted/` 时退化为同等规格 Virtuoso OA 绘制）。
- **五管单级 OTA**（[mini/qa/e2e/ota5t](pdks/mini/qa/e2e/ota5t/README.md)）：在独立库 `<pdk>_ota` 构建 `ota5` 原理图与专业模拟版图（共扩散 ABBA 电流镜 + 外侧 Dummy + 2D 共质心差分对 + 四边闭合标准 M1 保护环 + 双过孔；默认 `--backend auto` 优先 TED，无 `ted/` 或显式 `--backend oa` 时退化为同等规格 Virtuoso OA 绘制），验证 44 条 Calibre DRC、无 `VIRTUAL CONNECT` LVS、无 `Vtie` 物理体端 xRC、三角前后仿及 5 项故障/敏感性对照实验：`python3 pdks/mini/qa/e2e/ota5t/verify.py`（可追加 `--backend ted`、`--backend oa` 或 `--saved`）。

### 3. 逐层帮助与只读查询

从总览进入模块，再查具体条目；也可将 `help query model` 写成 `query model -h`。查询纯只读，忽略大小写，退出码 `0` 表示匹配、`1` 表示无匹配、`2` 表示参数或配置错误；加 `--verified` 读取最近一次通过回归的归档版本：

```bash
python3 -m sdk help
python3 -m sdk help query
python3 -m sdk query all mini MOM电容
python3 -m sdk query symbol mini mom --exact --verified
python3 -m sdk query pcell mini mom --exact --json
python3 -m sdk query model mini pch_lvt --corner ff --json
python3 -m sdk query drc mini M1.ENC.CT --exact
python3 -m sdk query lvs mini mom --verified
python3 -m sdk query corner mini
python3 -m sdk query layer mini M2 --exact --json
python3 -m sdk query tech mini VIA12 --exact --verified
```

---

## 二、使用 SDK 开发 PDK

完整开发步骤、JSON Schema 字段约束、模块架构与代码扩展清单请阅读 **[SDK 开发 PDK 指南](docs/developing-pdk.md)**。

### 1. 增量开发快速流程

新工艺从 `init` 建立双管 SVT 基线，按递增数字前缀通过 `add`（或内置 `ensure`）追加模块，同步维护 `manual/` 文档与插图，最后经离线检查、实机门禁并导出交付库：

```bash
# 1) 初始化基线（pdks/demo/requests/00-base.json 与基础手册）
python3 -m sdk init demo

# 2) 按顺序导入自定义请求（电阻、规则、工艺角、Technology、Schematic 等）或补齐内置 MOM
python3 -m sdk add demo /path/to/10-rpoly.json
python3 -m sdk ensure demo mom
python3 -m sdk add demo /path/to/30-tech.json
python3 -m sdk add demo /path/to/40-schematic.json

# 3) 补齐 manual/ 下的说明与 SVG 后校验并汇总 PDK.md
python3 -m sdk doc demo --check --json
python3 -m sdk doc demo

# 4) 离线校验、预览与静态体检（免 EDA）
python3 -m sdk check demo
python3 -m sdk build demo
python3 -m sdk consistency demo --missing
python3 -m sdk audit demo --missing

# 5) 实机表征、回归、验收门禁与独立交付（需本地 EDA / vlink / Calibre）
python3 -m sdk characterize demo
python3 -m sdk test demo            # 批处理回归，更新 verified/LATEST
tools/accept-pdk.sh demo            # 完整门禁（等价 python3 -m sdk gate demo），更新 verified/ACCEPTED
python3 -m sdk deliver demo --oa    # 导出可独立移动的 OA 运行库
```

在本机展开 `mini` 的全部独立请求作为参照，可执行 `python3 -m sdk reproduce mini`，查看 `PASS` 输出路径内的 `requests/` 目录。

### 2. 检查完整性、一致性与覆盖率

```bash
python3 -m sdk audit mini --missing
python3 -m sdk consistency mini
python3 -m sdk coverage mini --device mom --json
python3 -m sdk coverage mini --drc
python3 -m sdk coverage mini --gate
```

三个命令均在临时目录重新生成当前配置，不启动 EDA，不修改已验收版本：
- `audit`：汇总静态契约、手册说明与 SVG、实机验收证据和显式能力缺口（`gap`）。
- `consistency`：将器件声明与生成的 SKILL、技术文件、CDF/视图及各角模型进行静态比对。
- `coverage`：按器件、DRC 规则或实机门禁维度筛选查看同一份体检数据。

`--json` 输出包含 `devices`、`rows`（`scope`、`check`、`status`、`detail`、`category`）和 `summary`（在应用 `--missing` 前计算）。存在 `fail` 退出码 `1`，配置或参数错误退出码 `2`；实机证据仅认可与当前输入摘要完全匹配的 `ACCEPTED`，未执行、普通 `test` 或过期记录均计为 `untested`。

### 3. vlink 实机验收门禁

```bash
tools/accept-pdk.sh mini
state=$(python3 -m sdk paths mini)
cat "$state/verified/$(cat "$state/verified/ACCEPTED")/report.json"
```

详见 [门禁说明与排障](docs/vlink-acceptance.md) 与 [门禁实现](sdk/gate.py)。门禁包含全部单元测试、静态与手册预检、源码分发重建（`mini`）或本地复建（`mock*`）、OA 器件库独立重开、Spectre QA、`ring5` 与 `ota5t`（`mini` 与 `mock*`）、vlink 独立会话的 PCell 阵列三阶段编辑恢复及原理图导出、Stream/KLayout 往返、OCEAN/SI 网表、Calibre DRC/LVS/xRC、命名实例连通图与跨库电流镜以及 27 °C 器件表征。

### 4. 器件表征、跨库设计与源码分发

```bash
python3 -m sdk characterize mini
state=$(python3 -m sdk paths mini)
python3 -m sdk package mini "$state/mini-source.zip"
python3 -m sdk install "$state/mini-source.zip" "$state/clean-mini"
```

- **器件表征**（[docs/characterization.md](docs/characterization.md)）：27 °C 下运行各角 Spectre 扫描；BSIM4 MOS 校验单调性、中心差分 `gm`/`gds` 导数及 `Ion` 回归基准，电阻与 MOM 校验解析公式，产出 CSV、SVG 与 JSON。
- **跨库电流镜与连通图**（[sdk/mirror.py](sdk/mirror.py) · [docs/connectivity.md](docs/connectivity.md)）：在独立 OA 库 `<pdk>_design` 中实例化 `mirror12`，运行 SI 导出、DRC、命名实例连通图 LVS 与分段 RC、开短路/错体端故障注入及各角直流扫描。
- **MIT 源码分发**（[docs/distribution.md](docs/distribution.md)）：SDK、全部七套内置工艺库及原创文档统一采用 [MIT 许可](LICENSE)。复制或再分发时请保留版权和许可声明。`mini` 另提供可独立安装复建的源码 ZIP。

---

## 三、核心模块说明

### Schematic 模块

启用 `schematic: {"enabled": true}` 后（依赖 `cds_root`、Cadence `basic` 库、`ocean`、`si`、`spectre`）：
- [sdk/schematic.py](sdk/schematic.py) 生成 OA 引脚、符号轮廓、实例与参数标签、统一 CDF 与交互回调（`skill/callbacks.il`：`opdkMosCB`/`opdkResCB`/`opdkMomCB`，支持总宽/单指宽/指数联动、网格对齐与下限钳位，Layout XL 就绪）、`spectre` / `auCdl` / `auLvs` 三个停止视图及同名测试电路原理图。MOS 与电阻在原理图 CDF 和版图 PCell 中统一使用带单位字符串（如 `"1u"`、`"0.2u"`，PCell 同时兼容 µm 浮点）；MOM 支持 `l`、`m`、`botLayer`、`topLayer` 与自动计算的 `nlayer`。
- [sdk/netlist.py](sdk/netlist.py) 比对 OA 实例连接、CDF 端口顺序与三份导出网表（OCEAN 生成 `.scs`，SI `auCdl` 引擎分别按 `auCdl` 和 `auLvs` 停止视图生成 `.cdl` 与 `.lvs`）。本机不要求独立 `auLvs` 后端参与回归。
- 更新 `mini` 符号后可运行 `python3 -m tools.illustrate_symbols` 同步符号 SVG。

### Technology 模块与独立显示资源

启用 `technology` 后，`build` 生成 `tech.tf`、`layermap` 和 `display.drf`（`deliver` 导出时重命名为 `techfile` 与 `mapfile`）；`test`/`gate` 编译 OA `tech.db`、实例化全部 7 个标准通孔（`M1_OD`/`M1_PO`/`M1_NW`/`M1_SUB` 与 `VIA12`/`VIA23`/`VIA34`）并注册 `NTAP_RING`/`PTAP_RING` 保护环模板，通过 `strmout`、`strmin` 与 KLayout Python（实测 0.30.2）做逐层 GDS 往返比对。

- `technology.display` 按层名保存 `[GDS层号, datatype]`（兼容 `[GDS层号, datatype, "#rrggbb", fill]`），OA 层号沿用 `layers` 顺序，`mapfile` 自动为 `PO` 与所有布线金属（`M1`–`M4`）额外映射 `pin`（datatype 1）和 `label`（datatype 2），各 GDS 二元组须唯一。
- `technology.dbu` 与 `grid_um` 定义制造网格；`routes` 按自下而上声明布线方向与间距，宽度引用 `<层>.W`；`vias` 引用 `<切孔>.W`、`<切孔>.S` 及上下金属包围规则。

#### 独立生成显示资源

[sdk/display.py](sdk/display.py) 仅依赖 Python 标准库，可单文件复制到空目录使用，无需 DRF 或 EDA 环境：

```bash
python3 sdk/display.py --name demo --layers NW OD PO CT M1 M1/pin V1 M2
python3 sdk/display.py --name demo --layermap pdks/mini/oa/mapfile --theme light
python3 -m sdk display mini
python3 -m sdk help display
```

输出 `display.drf`、`techDisplays.tf`、`preview.svg`（示例见 [mini 图例](pdks/mini/manual/display.svg)）与 `display.json`。默认深色主题，可用 `--theme light` 切换并用 `--overrides styles.json` 局部覆盖样式；`fill` 支持 `hatch`、`backhatch`、`grain`、`checker`、`solid`、`outline`、`horizontal`、`vertical`、`stripe`、`reverse`、`dots`、`cross`，`line` 支持 `solid`、`bold`、`dash`。

### Calibre SVRF 规则生成

[sdk/calibre.py](sdk/calibre.py) 离线生成 [DRC](pdks/mini/oa/Calibre/drc/mini.drc)、[LVS](pdks/mini/oa/Calibre/lvs/mini.lvs)（含 `devices.cdl`）和 [xRC](pdks/mini/oa/Calibre/rcx/mini.pex)：

```bash
python3 -m sdk help calibre
python3 -m sdk calibre mini --top inv_svt
python3 -m sdk calibre mini --kind drc --top stream_check
python3 -m sdk calibre mini --verify "$RUN"   # 在新目录对已有 test/gate 运行目录复验
```

规则约定 `layout.gds` 和 `source.cdl`，实际运行前请查阅 [顶层、端口及体网约定](pdks/mini/README.md#calibre-规则) 与 [门禁说明](docs/vlink-acceptance.md#独立检查-calibre-结果)。

### PDK 同源文档（Markdown · 交互式 Web · PDF）与 E2E 实测截图

[格式规范与开发清单](docs/pdk-manual.md) · [阅读 mini MD 手册](pdks/mini/PDK.md) · [阅读 mini PDF 手册](pdks/mini/PDK.pdf)

Markdown (`PDK.md`)、本地交互式 Web 文档 (`sdk serve`) 与可打印矢量 PDF (`PDK.pdf`) 全部由 [sdk/manual.py](sdk/manual.py) 的单一规范文档模型 `document()` 与 [sdk/portal.py](sdk/portal.py) 同源渲染，确保图层、模型、器件、44 条 DRC、LVS/PEX 说明及 E2E 实测截图完全一致：

```bash
python3 -m sdk serve mini               # 启动本地 Web 服务器并自动打开浏览器（含全文检索、DRC 筛选、工艺角对比、器件尺寸计算器、大图缩放与 /PDK.pdf）
python3 -m sdk serve mini --port 8080 --no-browser
python3 -m sdk doc mini --check         # 仅检查全部说明、SVG 与 E2E PNG 截图
python3 -m sdk doc mini --pdf           # 同源生成 PDK.md 与 PDK.pdf（调用无头 Chromium 渲染）
python3 -m sdk doc mini --html out.html # 导出同源交互式 HTML 文件
python3 -m sdk capture mini             # 调用 Virtuoso/TED 与 Spectre 重新采集 OTA5 与 Ring5 的 6 张真实截图（支持 --backend auto|ted|oa）
```

增量开发库在 `manual/` 维护各条目 Markdown 与 SVG；紧凑示例（`mini` 与 `mock*`）将正文保留在 `PDK.md` 的 `<!-- pdk:... -->` 标记中，并将 OTA5 与 Ring5 的真实 Virtuoso 原理图、版图及 Spectre 波形截图保存在 `manual/e2e/`。更新 `mini` 的 PCell/DRC/显示图例可执行 `python3 -m tools.illustrate_mini <本机通过的运行目录>`，更新符号图可执行 `python3 -m tools.illustrate_symbols`。

### MOM 插指电容参数约定

支持单层或跨层叠层（`M1`–`M4` 任意连续子集）插指 MOM 电容，跨层时自动在上下母线间填充对应 `V1`/`V2`/`V3` 通孔阵列（指宽、侧向间距及指尖至对侧母线间距按工艺金属规则自动缩放，`mini` 为 `0.4 µm`）：

| 参数 | 定义 | 默认值 | 范围 |
| --- | --- | --- | --- |
| `l` | 从所属母线内沿到指尖的实际指长（µm） | `4` | `> mom_fw` |
| `m` | A、B 两端金属指合计数量 | `4` | 整数，`>= 2` |
| `botLayer` / `topLayer` | 起始与终止金属层号（1–4） | `2` / `2` | `1 <= botLayer <= topLayer <= 4` |
| `nlayer` | 叠层金属数（由 `opdkMomCB` 自动同步） | `1` | `topLayer - botLayer + 1` |

SPICE/Spectre 调用形如 `X1 (a b) mom l_um=4 nfinger=4 nlayer=3`（OA 的 `m` 映射到 `nfinger`）。电容公式 `C(fF) = nlayer * (nfinger - 1) * (l_um - mom_fw) * edge_ff_um`，各角共用同一系数。

### 需求模块与产物归档

| 模块 | 定义与单位 | 自动检查 |
| --- | --- | --- |
| `mos` | `svt`/`lvt`/`hvt` 生成多指多孔 n/p 对（自动排布源漏 `CT` 阵列与 `NP`/`PP`/`NW`），`vto` 为阈值绝对值（V） | OA 图形识别极性/阈值/多指归并、物理 `PTAP`/`NTAP` 校验、删衬底接触/错宽/删标记反例、双向传播延迟 |
| `resistors` | 独立标记层、`sheet` 方阻（Ω/□），多孔多晶条形电阻（`RES` 与 `CT` 满足 `RES.S.CT`） | 两种长宽比几何比对与各角 1 V 直流阻值 |
| `capacitors` | `M2` 依赖、MOM 标记层与 `edge_ff_um`（fF/µm），支持单层及多层叠层 | 5 组单层 + `M1`–`M3` 三层几何识别、缺指反例与 1 MHz 交流测容 |
| `rules` | 7 类算子：`width` / `exact_width` / `spacing` / `spacing2` / `enclosure` / `extension` / `disjoint` | 低于、等于、高于限值边界探针（含精确方孔双侧与互斥重叠）及全版图 44 规则 Calibre DRC |
| `corners` | BSIM4 4.8.1 N/P 参数及 Spectre `ion_uA` 回归锚点，`vdd`、`dv`、`cg_p`、`r` | 全角表征与仿真，存在 FF/TT/SS 及 LVT/SVT/HVT 时检查延迟排序 |

核心扩展点：[sdk/spec.py](sdk/spec.py)（校验）、[sdk/geom.py](sdk/geom.py)（规则驱动几何单源真理）、[sdk/build.py](sdk/build.py)（PCell/版图/模型）、[sdk/rules.py](sdk/rules.py)（7 类规则引擎）、[sdk/fixture.py](sdk/fixture.py)（提取与仿真）、[sdk/regress.py](sdk/regress.py)（回归矩阵），详见 [SDK 开发 PDK 指南](docs/developing-pdk.md#6-扩展-sdk-自身能力)。

运行产物统一落在本机 `~/.ted/openpdk/<工作区哈希>/<库名>/`：`builds/` 存放预览，`runs/` 存放单次运行（`cds.lib`、OA 库、日志与 `report.json`，其中 `pre_ps`/`post_ps` 为下降延迟、`rise_*` 为上升延迟），`verified/` 按输入与 SDK 源码 SHA-256 保存通过快照（`generated/manifest.json`、`sdk/`、`report.json` 及证据），失败不切换 `LATEST`/`ACCEPTED`。

---

## 文档索引

| 文档 | 内容 |
| --- | --- |
| [docs/using-pdk.md](docs/using-pdk.md) | 本项目全部内置 PDK 的接入、仿真、Calibre 验证、QA 与端到端示例使用指南 |
| [docs/developing-pdk.md](docs/developing-pdk.md) | 使用 SDK 从零开发 PDK、Schema 字段参考、命令速查与代码扩展指南 |
| [docs/pdk-manual.md](docs/pdk-manual.md) | PDK 手册格式规范 v1、章节职责与 SVG 校验规则 |
| [docs/vlink-acceptance.md](docs/vlink-acceptance.md) | Virtuoso / vlink / Calibre 实机验收门禁说明与排障 |
| [docs/characterization.md](docs/characterization.md) | 27 °C BSIM4 与无源器件 Spectre 曲线表征及判据 |
| [docs/connectivity.md](docs/connectivity.md) | 命名实例连通图 LVS 与 M1/V1/M2 分段 RC 提取 |
| [docs/distribution.md](docs/distribution.md) | `mini` MIT 源码分发、校验安装与审核规则 |
| [docs/planar-benchmarks.md](docs/planar-benchmarks.md) | 130 / 90 / 65 / 40 / 28 nm 简化工艺的电路级对标误差 |

## 范围与免责说明

全部工艺参数、BSIM4 4.8.1 模型卡与几何规则均为教学、流程演示与工具链回归用途，未经晶圆流片标定。xRC 使用合成四层金属方阻、对地面积电容与三级通孔电阻（未标定耦合电容、接触孔电阻或工艺角变化）；未建模器件失配、噪声、全温扫描、统计蒙特卡洛、射频寄生、电迁移或任意几何签核。**本项目产物不可用于流片签核。**
