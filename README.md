# OpenPDK · 工艺库与 PDK 开发 SDK

[PDK 使用指南](docs/using-pdk.md) · [SDK 开发 PDK 指南](docs/developing-pdk.md) · [mini 复建指南](pdks/mini/README.md) · [mini 设计手册](pdks/mini/PDK.md) · [平面工艺对标](docs/planar-benchmarks.md) · [开发技能](skills/openpdk-dev/SKILL.md)

OpenPDK 是一个用于**构建、验证与交付合成平面 CMOS PDK** 的开发工具链（`sdk/`）及其配套工艺库集合（`pdks/`）。项目支持：

1. **直接使用内置 PDK**：提供 MIT 许可的教学示例 `mini` 及 6 套本地评估节点（`mock180` / `mock130` / `mock90` / `mock65` / `mock40` / `mock28`），开箱包含 Cadence OA 器件库、PCell/CDF/Symbol SKILL、BSIM4 4.8.1 Spectre 模型、Calibre DRC/LVS/xRC 规则、显示配置、工艺手册与随库 QA。
2. **使用 SDK 开发自定义 PDK**：以有序 JSON 请求驱动技术文件、DRF、PCell、原理图符号、停止视图、Spectre 模型、Calibre SVRF、随库 QA 与 `PDK.md` 手册的自动生成，并提供离线一致性和实机 Virtuoso / Spectre / Calibre / vlink 全链路验收门禁。

## 仓库结构与内置 PDK

```text
openpdk/
├── sdk/        # OpenPDK SDK 核心源码（Python 3.9+ 标准库实现，命令行入口 python3 -m sdk）
├── pdks/       # 内置工艺库：mini（MIT）与 mock180/130/90/65/40/28（本地评估）
├── tests/      # 单元测试套件（python3 -m unittest discover -s tests -v）
├── tools/      # 实机门禁入口（accept-pdk.sh）与 mini 插图生成脚本
├── docs/       # 使用、开发、手册规范、表征、连通性、门禁、分发与对标文档
└── skills/     # Agent 开发技能说明（openpdk-dev）
```

| PDK | 供电 | 最小栅长 (`PO.W`) | 器件 / 角 / DRC | 随库 QA | 授权范围 | 文档入口 |
| --- | ---: | ---: | --- | ---: | --- | --- |
| `mini` | 1.2 V | 0.18 µm | 8 / 3 / 14 | 302 项 | MIT（支持源码包分发） | [指南](pdks/mini/README.md) · [手册](pdks/mini/PDK.md) |
| `mock180` | 1.8 V | 0.18 µm | 8 / 3 / 14 | 301 项 | 本地评估 | [说明](pdks/mock180/README.md) · [手册](pdks/mock180/PDK.md) |
| `mock130` | 1.2 V | 0.13 µm | 8 / 3 / 14 | 301 项 | 本地评估 | [说明](pdks/mock130/README.md) · [手册](pdks/mock130/PDK.md) |
| `mock90` | 1.2 V | 0.09 µm | 8 / 3 / 14 | 301 项 | 本地评估 | [说明](pdks/mock90/README.md) · [手册](pdks/mock90/PDK.md) |
| `mock65` | 1.2 V | 0.06 µm | 8 / 3 / 14 | 301 项 | 本地评估 | [说明](pdks/mock65/README.md) · [手册](pdks/mock65/PDK.md) |
| `mock40` | 1.1 V | 0.04 µm | 8 / 3 / 14 | 301 项 | 本地评估 | [说明](pdks/mock40/README.md) · [手册](pdks/mock40/PDK.md) |
| `mock28` | 0.9 V | 0.028 µm | 8 / 3 / 14 | 301 项 | 本地评估 | [说明](pdks/mock28/README.md) · [手册](pdks/mock28/PDK.md) |

> `mock*` 本地评估库均不包含在 `mini` 的 MIT 源码分发包中，对标数据见 [平面 CMOS 电路对标](docs/planar-benchmarks.md) 与 [mock180 说明](pdks/mock180/README.md)。

---

## 一、使用本项目提供的 PDK

完整教程（含 Virtuoso 接入、器件参数单位、Spectre 仿真、Calibre 规则、随库 QA 与 OTA/环振示例）请阅读 **[PDK 使用指南](docs/using-pdk.md)**。

### 1. 直接在 Virtuoso 中使用或导出独立运行库

在独立设计工作区的 `cds.lib` 中 `INCLUDE` 目标 PDK 的绝对路径（以 `mini` 为例，其它节点将 `mini` 替换为 `mock180` 等），打开器件库时 `libInit.il` 会自动加载同级 `display.drf`：

```text
INCLUDE /path/to/openpdk/pdks/mini/cds.lib
```

也可查看 [PCell](pdks/mini/skill/pcell/)、[CDF](pdks/mini/skill/cdf/)、[Symbol](pdks/mini/skill/symbol/)、[模型](pdks/mini/models/) 和 [Calibre 规则](pdks/mini/Calibre/)。需要导出可独立移动的运行库或在新 OA 版本中重新编译时，从项目根目录执行：

```bash
python3 -m sdk deliver mini --oa    # 导出并编译 OA、另起进程重开校验，最后一行输出目标路径；省略 --oa 仅导出文本源码
python3 -m sdk reproduce mini       # 仅需 Python 3.9+，从 pdk.json 离线展开并逐字节核对交付源码、QA 与手册
python3 -m sdk reproduce mini --oa  # 额外在独立目录用 Virtuoso 编译并校验 OA 器件库
python3 -m sdk paths mini           # 查看本机运行、构建与验收状态目录（~/.ted/openpdk/<工作区标识>/mini）
```

### 2. 运行随库 QA 与端到端电路例

所有内置 PDK 均随库交付 [qa/](pdks/mini/qa/README.md) 验收套件。以 `mini` 为例，8 种器件、3 个工艺角和 14 条 DRC 规则展开为 14 个模块、302 项检查（`mock*` 为 301 项，不含 MIT 源码包项）：

```bash
python3 pdks/mini/qa/run.py --list  # 免 EDA，列出全部测例计划
python3 pdks/mini/qa/run.py         # 运行完整门禁并核对全部结果
python3 -m sdk qa mini --missing    # 严格核对当前版本的验收记录，缺测或过期返回非零
python3 -m sdk qa mini --json       # 以 JSON 输出逐项结果
```

移动到其他路径的独立运行库需指定包含同版节点定义的 SDK 根目录：`python3 qa/run.py --sdk /path/to/openpdk`。

内置两套端到端电路基准（`mini` 及全部 `mock*` 均提供，MOS 均采用 BSIM4 4.8.1 Level 54）：
- **五级反相器环振**（[mini/qa/e2e/ring5](pdks/mini/qa/e2e/ring5/README.md)）：在三角和 5 fF / 20 fF 两种负载下校验频率、延迟、占空比、周期稳定性与摆幅。仅需 Python 3 + Spectre：`python3 pdks/mini/qa/e2e/ring5/verify.py`。
- **五管单级 OTA**（[mini/qa/e2e/ota5t](pdks/mini/qa/e2e/ota5t/README.md)）：在独立库 `<pdk>_ota` 构建 `ota5` 原理图与版图，验证 Calibre DRC、LVS、xRC 寄生提取、三角前后仿及 4 项故障/敏感性对照实验：`python3 pdks/mini/qa/e2e/ota5t/verify.py`（若本地已有预编译 OA 视图，可追加 `--saved` 直接核验）。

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
- **MIT 源码分发**（[docs/distribution.md](docs/distribution.md)）：仅 `mini` 经 [来源清单](pdks/mini/provenance.json) 审核并带 [MIT 许可](LICENSE) 打包。门禁会安装到空目录校验重建一致性，再以重建结果运行 EDA；其他工艺不会继承 `mini` 的 MIT 授权。

---

## 三、核心模块说明

### Schematic 模块

启用 `schematic: {"enabled": true}` 后（依赖 `cds_root`、Cadence `basic` 库、`ocean`、`si`、`spectre`）：
- [sdk/schematic.py](sdk/schematic.py) 生成 OA 引脚、符号轮廓、实例与参数标签、基础 CDF、`spectre` / `auCdl` / `auLvs` 三个停止视图及同名测试电路原理图。MOS 与电阻的 CDF 长度使用带 `u` 字符串，版图采用 µm 数值；MOM 的 `l` 为 µm 数值、`m` 为总指数量。无 callback，未启用原理图到版图自动同步。
- [sdk/netlist.py](sdk/netlist.py) 比对 OA 实例连接、CDF 端口顺序与三份导出网表（OCEAN 生成 `.scs`，SI `auCdl` 引擎分别按 `auCdl` 和 `auLvs` 停止视图生成 `.cdl` 与 `.lvs`）。本机不要求独立 `auLvs` 后端参与回归。
- 更新 `mini` 符号后可运行 `python3 -m tools.illustrate_symbols` 同步符号 SVG。

### Technology 模块与独立显示资源

启用 `technology` 后，`build` 生成 `tech.tf`、`layermap` 和 `display.drf`（`deliver` 导出时重命名为 `techfile` 与 `mapfile`）；`test`/`gate` 编译 OA `tech.db`、实例化标准通孔 `VIA12`，并通过 `strmout`、`strmin` 与 KLayout Python（实测 0.30.2）做逐层 GDS 往返比对。

- `technology.display` 按层名保存 `[GDS层号, datatype]`（兼容 `[GDS层号, datatype, "#rrggbb", "fill"]`），OA 层号沿用 `layers` 顺序且仅映射 `drawing`，各 GDS 二元组须唯一。
- `technology.dbu` 与 `grid_um` 定义制造网格；`routes` 按自下而上声明布线方向与间距，宽度引用 `<层>.W`；`vias` 引用 `<切孔>.W`、`<切孔>.S` 及上下金属包围规则。

#### 独立生成显示资源

[sdk/display.py](sdk/display.py) 仅依赖 Python 标准库，可单文件复制到空目录使用，无需 DRF 或 EDA 环境：

```bash
python3 sdk/display.py --name demo --layers NW OD PO CT M1 M1/pin V1 M2
python3 sdk/display.py --name demo --layermap pdks/mini/mapfile --theme light
python3 -m sdk display mini
python3 -m sdk help display
```

输出 `display.drf`、`techDisplays.tf`、`preview.svg`（示例见 [mini 图例](pdks/mini/manual/display.svg)）与 `display.json`。默认深色主题，可用 `--theme light` 切换并用 `--overrides styles.json` 局部覆盖样式；`fill` 支持 `hatch`、`backhatch`、`grain`、`checker`、`solid`、`outline`、`horizontal`、`vertical`、`stripe`、`reverse`、`dots`、`cross`，`line` 支持 `solid`、`bold`、`dash`。

### Calibre SVRF 规则生成

[sdk/calibre.py](sdk/calibre.py) 离线生成 [DRC](pdks/mini/Calibre/drc/mini.drc)、[LVS](pdks/mini/Calibre/lvs/mini.lvs)（含 `devices.cdl`）和 [xRC](pdks/mini/Calibre/rcx/mini.pex)：

```bash
python3 -m sdk help calibre
python3 -m sdk calibre mini --top inv_svt
python3 -m sdk calibre mini --kind drc --top stream_check
python3 -m sdk calibre mini --verify "$RUN"   # 在新目录对已有 test/gate 运行目录复验
```

规则约定 `layout.gds` 和 `source.cdl`，实际运行前请查阅 [顶层、端口及体网约定](pdks/mini/README.md#calibre-规则) 与 [门禁说明](docs/vlink-acceptance.md#独立检查-calibre-结果)。

### PDK 手册与插图

[格式规范与开发清单](docs/pdk-manual.md) · [阅读 mini 手册](pdks/mini/PDK.md)

```bash
python3 -m sdk doc mini --check
python3 -m sdk doc mini --check --json
python3 -m sdk doc mini
```

增量开发库在 `manual/` 维护各条目 Markdown 与 SVG；紧凑示例（`mini` 与 `mock*`）将正文保留在 `PDK.md` 的 `<!-- pdk:... -->` 标记中。更新 `mini` 的 PCell/DRC/显示图例可执行 `python3 -m tools.illustrate_mini <本机通过的运行目录>`，更新符号图可执行 `python3 -m tools.illustrate_symbols`。

### MOM 插指电容参数约定

单层 `M2` 双母线连接交替金属指，开放两个 OA 参数（指宽、侧向间距及指尖至对侧母线间距固定为 `0.4 µm`）：

| 参数 | 定义 | 默认值 | 范围 |
| --- | --- | --- | --- |
| `l` | 从所属母线内沿到指尖的实际指长（µm） | `4` | `> 0.4 µm` |
| `m` | A、B 两端金属指合计数量 | `4` | 整数，`>= 2` |

SPICE/Spectre 调用形如 `X1 (a b) mom l_um=4 nfinger=5`（OA 的 `m` 映射到 `nfinger`）。电容公式 `C(fF) = (m - 1) * (l - 0.4) * edge_ff_um`，各角共用同一系数。旧版固定四指且原 `l` 为交叠长度，若需保持默认指宽下几何一致，迁移时取新 `l = 旧 l + 0.4 µm`、`m = 4` 并移除 `w`。

### 需求模块与产物归档

| 模块 | 定义与单位 | 自动检查 |
| --- | --- | --- |
| `mos` | `svt`/`lvt`/`hvt` 生成 n/p 对，`vto` 为阈值绝对值（V），除 `svt` 外需独占标记层 | OA 图形识别极性与阈值、错宽/删标记反例、双向传播延迟 |
| `resistors` | 独立标记层、`sheet` 方阻（Ω/□），两端矩形条形电阻 | 两种长宽比几何比对与各角 1 V 直流阻值 |
| `capacitors` | `M2` 依赖、MOM 标记层与 `edge_ff_um`（fF/µm） | 5 组 `(l, m)` 几何识别、缺指反例与 1 MHz 交流测容 |
| `rules` | `width` / `spacing` / `enclosure`，单位 µm（`>= 0.001`） | 低于、等于、高于限值矩形探针与实际版图 DRC |
| `corners` | BSIM4 4.8.1 N/P 参数及 Spectre `ion_uA` 回归锚点，`vdd`、`dv`、`cg_p`、`r` | 全角表征与仿真，存在 FF/TT/SS 及 LVT/SVT/HVT 时检查延迟排序 |

核心扩展点：[sdk/spec.py](sdk/spec.py)（校验）、[sdk/build.py](sdk/build.py)（PCell/版图/模型）、[sdk/rules.py](sdk/rules.py)（矩形规则）、[sdk/fixture.py](sdk/fixture.py)（提取与仿真）、[sdk/regress.py](sdk/regress.py)（回归矩阵），详见 [SDK 开发 PDK 指南](docs/developing-pdk.md#6-扩展-sdk-自身能力)。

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

全部工艺参数与几何均为教学、演示或简化流程验证用途，未经硅片验证。无 callback，版图回归采用固定测试结构；反相器基准按阱隐式推定体端并做集总 RC 后仿，跨库电流镜通过 `M1/pin` 逻辑接入体端，不输出至 GDS，未建模物理衬底接触。连通图 LVS 与分段 RC 仅面向命名实例及其端口探针和两层矩形金属布线，不从裸 GDS 识别任意器件。**本项目产物不可用于流片签核。**
