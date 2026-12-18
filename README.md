# OpenPDK 开发 SDK

[mini 复建指南](pdks/mini/README.md) · [设计手册](pdks/mini/PDK.md) · [顶层规划](docs/topplan/README.md) · [开发技能](skills/openpdk-dev/SKILL.md)

开发工作区还提供 [mock180](pdks/mock180/README.md) 和 [130 / 90 / 65 / 40 / 28 nm 工艺及电路对标](docs/planar-benchmarks.md)。这些本地评估库均不包含在 mini 源码包中。

## 直接使用

在设计工作区的 cds.lib 中 INCLUDE [pdks/mini/cds.lib](pdks/mini/cds.lib) 的绝对路径即可打开同级 OA 库。查看 [PCell](pdks/mini/skill/pcell/)、[CDF](pdks/mini/skill/cdf/)、[Symbol](pdks/mini/skill/symbol/)、[模型](pdks/mini/models/) 和 [Calibre 规则](pdks/mini/Calibre/)。从源码 ZIP 或开发节点生成可独立使用的目录，运行 `python3 -m pdksdk deliver mini --oa`。命令最后一行给出目录。省略 --oa 可离线导出文本文件。

从项目根目录执行。Python 3.9+ 可离线复建并核对示例文件。加 `--oa` 后需有已授权的 Virtuoso。测试和门禁还需要 Spectre 等工具。完整 gate 还会调用 Calibre DRC、LVS 和 xRC。

```bash
python3 -m pdksdk reproduce mini
python3 -m pdksdk reproduce mini --oa
python3 -m pdksdk paths mini
```

[mini](pdks/mini/) 只保留最终定义、器件库、随库 QA 测例、授权清单和文档。无需从零逐条导入请求。运行时生成的测试库、预览、验证快照和日志都在 `~/.ted/openpdk/<工作区标识>/<库名>/`。每个工作区单独保存。运行下面的命令定位本机验收报告。

```bash
tools/accept-pdk.sh mini
state=$(python3 -m pdksdk paths mini)
cat "$state/verified/$(cat "$state/verified/ACCEPTED")/report.json"
```

## 检查完整性、一致性和覆盖率

```bash
python3 -m pdksdk audit mini --missing
python3 -m pdksdk consistency mini
python3 -m pdksdk coverage mini --device mom --json
python3 -m pdksdk coverage mini --drc
python3 -m pdksdk coverage mini --gate
```

三个命令都在临时目录重新生成当前配置，不启动 EDA，不修改已验收版本。用 `help coverage` 查看筛选参数。

| 命令 | 作用 |
| --- | --- |
| audit | 汇总生成物、模块说明和 SVG、验收证据、已知能力缺口 |
| consistency | 将预期器件定义与实际生成的 SKILL、技术文件和各角模型进行静态比对，适用于 SDK 自身的生成语法 |
| coverage | 查看同一份体检数据，可只看实机证据、DRC 资料与边界，或精确筛选器件 |

`--json` 输出的 devices 按器件列出端口、参数单位与默认值、网表映射、视图及模型。rows 中每行包含 scope、check、status、detail、category。summary 统计筛选范围内的检查项数，在应用 `--missing` 前计算。pass 为通过，fail 为发现错误，untested 为缺少证据，na 为不适用。只要有 fail 就退出 1，参数或配置错误退出 2。未测项单独列出，不会单独触发非零退出。发布自动化应实际运行 gate 并检查返回码。

实机证据只认与本次输入匹配的 ACCEPTED。普通 test、未执行、过期和缺失的验收不会被算作当前通过。gap 行是当前 SDK 显式列出的待建设能力。添加能力时请将对应行替换为实测判据。[评审与下一阶段](docs/topplan/sdk-review.md)记录了开发依据。

## 随 PDK 发布的 QA

[mini/qa](pdks/mini/qa/README.md) 是交付内容。源码 ZIP 和 `deliver` 均保留各模块的 cases.csv、测试输入和统一入口。以 mini 为例，8 个器件、3 个工艺角和 14 条 DRC 规则展开为 14 个模块、302 项检查。

```bash
python3 pdks/mini/qa/run.py --list
python3 pdks/mini/qa/run.py
python3 -m pdksdk qa mini --missing
```

第一条命令列出计划，不需要 EDA 许可。第二条运行完整门禁。第三条检查当前版本的验收记录，缺测或版本不匹配时返回非零。用 `python3 -m pdksdk qa mini --json` 读取每项结果。独立运行库需指定包含相同节点定义的 SDK，在运行库根目录执行 `python3 qa/run.py --sdk /path/to/openpdk`。

### 五管 OTA 端到端测例

所有 MOS 使用 BSIM4 4.8.1（SPICE Level 54）。此前的 Level 1 或 BSIM3 角定义需要迁移并重新标定，不能仅更改 level。参考 mini 的 pdk.json 结构。benchmarks 字段用于保存 OTA 和环振的原理图仿真基准。

[qa/e2e/ring5](pdks/mini/qa/e2e/ring5/README.md) 在三角和两种负载下检查五级反相器环振。可独立运行 `python3 pdks/mini/qa/e2e/ring5/verify.py`，完整门禁把频率、延迟、占空比和摆幅等结果保存为 ring5.json。

[qa/e2e/ota5t](pdks/mini/qa/e2e/ota5t/README.md) 在单独的 mini_ota 库构建 ota5 原理图和版图，验证 DRC、LVS、寄生提取、三角前后仿及四个对照实验。完整门禁自动运行，单独复跑使用下列命令。

```bash
python3 pdks/mini/qa/e2e/ota5t/verify.py
```

如果已有该例的预编译 OA 视图，追加 `--saved` 可直接核验。单独运行的结果保存在本机工作目录，不更新整套工艺的通过记录。

## vlink 验收门禁

```bash
tools/accept-pdk.sh mini
```

[门禁说明与排障](docs/vlink-acceptance.md) · [SKILL 生成与 vlink 调度](pdksdk/gate.py)

脚本覆盖单测、手册完整性、实际 Virtuoso 实例化、网表与 GDS 导出及全回归。单独执行 `python3 -m pdksdk gate mini` 可运行节点门禁。通过后查看 本机 `verified/ACCEPTED` 指向的版本。build 会为启用原理图的节点生成 `acceptance.il`，用于专用临时库。

## 器件表征、跨库设计和源码包

```bash
python3 -m pdksdk characterize mini
state=$(python3 -m pdksdk paths mini)
python3 -m pdksdk package mini "$state/mini-source.zip"
python3 -m pdksdk install "$state/mini-source.zip" "$state/clean-mini"
```

- [器件表征](docs/characterization.md)在 27 °C 运行各角的独立方程校验。单独执行会打印结果目录，完整门禁还将 CSV、SVG 和 JSON 收入验收版本下的 characterization。
- [电流镜](pdksdk/mirror.py)在独立 OA 库 mini_design 中创建 mirror12，使用来自 mini 的 symbol 与 PCell。门禁运行 SI 导出、DRC、[命名实例连通图 LVS 与分段 RC](docs/connectivity.md)、故障注入和各角直流扫描。门禁临时目录中可查看 mirror.il、mirror.txt、mirror12.oa、mirror.cdl 和 mirror_*.scs。
- [源码分发](docs/distribution.md)按[来源清单](pdks/mini/provenance.json)构建带 [MIT 许可](LICENSE) 的本地 ZIP。mini 门禁先安装到空目录，校验重建结果和开发树一致，再用重建文件运行 EDA。第三方工具和许可证需自行配置。验收版本下 source.zip 的摘要见 report.json 的 preflight.distribution。
- 体检结果可用 `python3 -m pdksdk audit mini --json` 复现。验收报告绑定曲线及源码包的 SHA-256。未验证分发来源的其他工艺不会继承 mini 的 MIT 授权。

## Schematic 模块

[mini 的 schematic 模块](pdks/mini/pdk.json) 启用原理图生成。除 Technology 依赖外，需要 cds_root、Cadence basic 引脚库、OCEAN、si 和 Spectre。运行 `python3 -m pdksdk test mini` 后，从打印的工作目录启动 `virtuoso`，打开 mini / inv_svt / schematic。原语使用 symbol 视图，参数见下列查询。

```bash
python3 -m pdksdk query symbol mini
python3 -m pdksdk query symbol mini mom --verified --exact
```

- [符号生成器](pdksdk/schematic.py) 生成真实 OA 引脚、器件轮廓、实例和参数标签、基础 CDF、三个停止视图，以及与测试版图同名的电路原理图。MOS 与电阻的 CDF 长度用带单位字符串，版图采用 µm 数值。MOM 的 l 直接用 µm 数值，m 为总指数量。无回调。未启用原理图到版图自动同步。
- [网表回归](pdksdk/netlist.py) 比对 OA 实例连接、CDF 端口次序与三个导出文件。OCEAN 生成 .scs，SI 的 auCdl 引擎分别选择 auCdl 与 auLvs 停止视图生成 .cdl 和 .lvs，后者是 CDL 格式的 LVS 源网表。本机独立 auLvs 后端未通过，不要求此后端参与 SDK 回归。
- Spectre 使用同目录的 tt.scs 和 tt.sp 做标称角 DC/AC 检查。保留 ff 和 ss 的 Spectre 模型入口。Spectre 使用反相器的 .from_oa.inc 作为三角前仿输入和 LVS 参考。原有 .inc 保留作独立示例。结果见 report.json 的 schematic、delay、resistance_ohm 和 capacitance_ff。
- 每次 test 在独立目录生成。先用 build 检查输入文件时，driver.il 为批处理入口。更新符号后运行 `python3 -m tools.illustrate_symbols` 同步 mini 符号图，并检查对应的手册文字。

## Technology 模块

[mini 技术源](pdks/mini/pdk.json)与各模块的图层、规则一起确定技术库。启用该模块后，build 同时生成 `tech.tf`、`layermap` 和 `display.drf`。test 还会编译 OA tech.db，实例化 VIA12，并通过 Cadence strmout、strmin 和 KLayout Python 模块（已测 0.30.2）进行 GDS 往返比对。只做 build、query、doc 不需要 Stream 工具。

```bash
python3 -m pdksdk query tech mini
python3 -m pdksdk query tech mini VIA12 --exact --verified
python3 -m pdksdk query layer mini M1 --exact --json
python3 -m pdksdk build mini
python3 -m pdksdk test mini
```

- technology.display 按层名保存 `[GDS 层号, datatype]`，程序自动选择配色和纹理。兼容旧的 `[GDS 层号, datatype, "#rrggbb", "stripe"]` 格式，显式样式优先。OA 层号沿用 layers 顺序，仅映射 drawing。各 GDS 二元组必须唯一。新增层与映射可在同一增量请求中追加。
- technology.dbu 为每微米数据库单位数。grid_um 定义制造网格。routes 按自下而上顺序给出方向和间距，间距可引用 spacing 规则或直接写 µm 值。金属宽度取同名 .W 规则。
- technology.vias 连接相邻金属，切孔边长和间距引用切孔层 .W 和 .S 规则，两面包围引用 金属.ENC.切孔 规则。标准 Via 及优先方向和最小布线约束写入 tech.tf。
- 首次启用时需提供全部图层映射。只执行 init 的双管基线仍可使用基本技术库。完整 mini 示例直接使用 reproduce。
- 最近的验证目录由 test 打印。out.gds 和 back.gds 为本地测试结果，持久化的 report.json 记录逐层计数和翻译告警。验证边界见 [mini 手册](pdks/mini/PDK.md)。

### 独立生成显示资源

[display.py](pdksdk/display.py) 只依赖 Python 标准库。可以把单文件复制到空目录，用自定义图层名或自己的四列 layermap 生成资源。无需已有 DRF、商用 PDK 或 EDA 环境。已注册的工艺可直接用 SDK 命令。

```bash
python3 pdksdk/display.py --name demo --layers NW OD PO CT M1 M1/pin V1 M2
python3 pdksdk/display.py --name demo --layermap pdks/mini/mapfile --theme light
python3 -m pdksdk display mini
python3 -m pdksdk help display
```

图层名默认用途为 drawing。layermap 每行形如 `M1 drawing 10 0`，支持 # 和分号注释。程序只处理输入中存在的层和用途，重复组合会报错。mini 的 layermap 只有 11 个 drawing，SDK 还会生成 M1/pin。生成器优先使用工艺中定义的布线层顺序和通孔，识别常见层名，对未知层名按稳定哈希选色。不同库使用不同的 `--name` 避免显示包重名。

每次默认在 `~/.ted/openpdk/` 下新建目录并打印路径。也可用 `--out` 指定目录，已有文件内容不同会拒绝覆盖。

| 文件 | 用途 |
| --- | --- |
| display.drf | Virtuoso 显示资源，CIW 中用 `drLoadDrf("display.drf" nil)` 加载 |
| techDisplays.tf | 将此段放入 tech.tf 的 layerDefinitions 中，替换旧 techDisplays。层与用途需事先定义 |
| preview.svg | [mini 图例](pdks/mini/manual/display.svg)，采用 DRF 同一组纹理位图 |
| display.json | 各层用途的角色、颜色、纹理、线型和显示包名 |

默认深色背景。切换 `--theme light` 或修改资源名称时，需配套使用新生成的 techDisplays 绑定。主题只调整图层显示，不更改编辑器背景。SDK 的 build 默认使用 dark，在 OA 建库时逐包读回并检查填充、线型及颜色引用。

传入 `--overrides styles.json` 可局部覆盖本次输出，例如文件内容为 `{"M1":{"color":"#53acef","fill":"stripe"},"M1/pin":{"line":"bold"}}`。金属层交替使用稀疏斜纹 hatch、backhatch，方向与布线约束相互独立。fill 还支持 grain、checker、solid、outline、horizontal、vertical、stripe、reverse、dots、cross，line 支持 solid、bold、dash。导出命令不会改写工艺源或已安装的库。

## 生成 Calibre 规则

[SVRF 生成器](pdksdk/calibre.py) 从工艺层映射、几何约束、器件定义和 SDK 互连参数生成 [DRC](pdks/mini/Calibre/drc/mini.drc)、[LVS](pdks/mini/Calibre/lvs/mini.lvs) 和 [xRC](pdks/mini/Calibre/rcx/mini.pex)。deliver 和 reproduce 共用该生成器。离线生成只用 Python 标准库。

```bash
python3 -m pdksdk help calibre
python3 -m pdksdk calibre mini --top inv_svt
python3 -m pdksdk calibre mini --kind drc --top stream_check
```

默认导出到本机工作区。提供 `--out` 时使用新目录。规则约定 layout.gds 和 source.cdl，LVS 还需随规则生成的 devices.cdl。实际运行前先阅读 [顶层、端口及体网约定](pdks/mini/README.md#calibre-规则)。`python3 -m pdksdk calibre mini --verify "$RUN"` 在新目录对已有 SDK 测试结果复验，RUN 为 test 或 gate 打印的 work 路径。详见 [门禁说明](docs/vlink-acceptance.md)。

## PDK 手册

[阅读 mini 手册](pdks/mini/PDK.md) · [格式规范与开发清单](docs/pdk-manual.md)

```bash
python3 -m pdksdk doc mini --check
python3 -m pdksdk doc mini --check --json
python3 -m pdksdk doc mini
```

开发库在 manual 目录同步维护文字和图。mini 的正文直接维护在 PDK.md 的 pdk 标记内，manual 只保留插图。init、add、ensure 对与 mini 内置请求完全一致的模块复用其材料，不覆盖已有编辑。新增定义需自行提供资料。doc 根据当前模块清单检查全部必需文件，检查失败返回 1 并保留已有手册。检查成功时仅汇总资料、元数据和本地查询方法，输出到库目录的 PDK.md。无需启动 EDA 工具。转移手册时保留相邻的 manual 目录。

更新 mini 插图时，用 `python3 -m tools.illustrate_mini <本机通过的运行目录>` 从已验证的 OA 回读图形和规则定义重绘，执行前确认会覆盖 mini 的同名图。该工具只支持当前测试结构，新增器件或算子时需要补充绘图逻辑或另行绘图。

## 逐层帮助和查询

从总览进入模块，再查具体参数。也可将 `help query model` 写成 `query model -h`。只输入模块名会显示该层帮助。

```bash
python3 -m pdksdk help
python3 -m pdksdk help query
python3 -m pdksdk help query model
python3 -m pdksdk query pcell mini
python3 -m pdksdk query all mini MOM电容
python3 -m pdksdk query model mini pch_lvt --corner ff --json
python3 -m pdksdk query drc mini M1.ENC.CT --exact
python3 -m pdksdk query lvs mini mom --verified
python3 -m pdksdk query corner mini
python3 -m pdksdk query layer mini M2
```

查询只读，按名称或属性匹配，忽略大小写。每条结果带来源请求文件。默认读取工作区，JSON 的 revision 为 null。加 `--verified` 读取最近一次通过回归的清单。退出码 0 表示有匹配，1 表示无匹配，2 表示命令、配置或读取错误。查询依据 SDK 支持的清单与测试结构，不扫描外部 OA 库。LVS 展示当前结构识别和对比条件，范围为固定测试版图。

### 检查并补齐 MOM 电容

```bash
python3 -m pdksdk query pcell mini mom --exact --json
python3 -m pdksdk ensure mini mom --test
python3 -m pdksdk query model mini mom --verified
```

ensure 目前内置 mom，缺少时添加请求，已有时跳过写入。省略 --test 仅处理请求，加上后始终执行全回归。若测试失败，新增请求保留在工作区，最近通过版本不变。其他器件使用 add 或按技能扩展。

### MOM 插指电容参数

单层 M2 的两条母线分别连接交替排列的金属指。只开放两个 OA 参数。

| 参数 | 定义 | 默认值 | 范围 |
| --- | --- | --- | --- |
| l | 从所属母线内沿到指尖的实际指长，单位 µm | 4 | 大于 0.4 µm |
| m | A、B 两端金属指的合计数量 | 4 | 整数，至少 2 |

mini 示例将指宽、侧向间距和指尖至对侧母线的间距固定为 0.4 µm。相邻两指的交叠长度为 l − 0.4 µm，共 m − 1 对。m 为奇数时下母线多一指。LVS 通过金属矩形读回指长和数量，再校验交替连接与标记。

SPICE 例子为 `X1 a b mom l_um=4 nfinger=5`。将 OA 的 m 映射到 nfinger，避免与并联倍数混淆。示例模型 C(fF) = (m − 1) × (l − 0.4) × edge_ff_um。三个工艺角共用同一假设系数，未标定工艺差异。

旧版固定四指，原 l 表示交叠长度。若需保持旧版默认指宽下的几何尺寸，重建实例时取新 l = 旧 l + 0.4 µm、m = 4，删除 w，并重新出网表。曾使用非默认指宽的版图需另行复核。

### 从基线创建独立 PDK

[新建 PDK 完整流程与缺口](docs/topplan/new-pdk-workflow.md)包括最小基线、完整派生库、实机验收与分发条件。

[从空目录开发新 PDK](docs/topplan/new-pdk-workflow.md) 给出基线、派生工艺和模块追加示例。新库用 init 创建，随后用 add 导入独立请求。在本机展开 mini 的模块可执行 `python3 -m pdksdk reproduce mini`，查看 PASS 路径内的 requests 目录。

## 需求接口与扩展点

每份请求写明 goal 和 source。来源由维护者审查。layers 依次分配 OA 层号，前五层固定，新增层追加。器件和角落名称用小写英文字母开头，允许数字和下划线，层名用大写。已有条目变更应修改原始请求并重跑，保留旧验证版本。

| 模块 | 定义与单位 | 当前自动检查 |
| --- | --- | --- |
| mos | 每个阈值族生成 n/p 对，vto 为阈值绝对值 V，除 svt 外使用独立 marker | 读取 OA 图形识别极性及阈值，错宽、删标记反例，双向传播延迟 |
| capacitors | MOM 标记和 edge_ff_um，单位 fF/µm | 5 组指长与指数量组合的几何识别、缺指反例和 1 MHz 交流测容 |
| resistors | 独立 marker、sheet 方阻 Ω/□，两端矩形电阻 | 两种长宽比的几何比对与各角 1 V 直流阻值 |
| rules | width 或 spacing 加层名与限值，enclosure 依次给外层、内层、限值，单位 µm | 低于、等于和高于阈值的矩形测试，实际版图检查 |
| corners | bsim4 记录 N/P 参数及双引擎电流基准，vdd 为电源电压，dv 为阈值偏移 V，cg_p 为等效 CGSO、CGDO（pF/m），r 为方阻倍率 | 所有角仿真，FF/TT/SS 及 LVT/SVT/HVT 组合存在时检查延迟排序 |

[pdksdk/spec.py](pdksdk/spec.py) 校验配置，[build.py](pdksdk/build.py) 生成技术文件、PCell、版图与模型，[rules.py](pdksdk/rules.py) 实现矩形规则，[fixture.py](pdksdk/fixture.py) 负责提取与仿真，[regress.py](pdksdk/regress.py) 定义测试矩阵及判据。超出已支持族的器件、新规则算子和新电路需要同步扩展代码与测试。

## 产物与证据

- check 只校验请求和规则边界。build 在本机 builds 下生成独立预览。test 从请求重新构建，在本机 runs 下保留本次 cds.lib、实际 OA 库、图形、网表、日志及报告。可从对应运行目录打开库。OA 二进制和本机日志不随源码分发。
- test 全部通过后在本机 verified 下按生成输入和 SDK 源码的 SHA-256 存档，包括包含需求历史的 manifest.json、生成文件、SDK 副本和首次通过报告。LATEST 指向最近通过版本。相同版本重复运行的报告留在各自运行目录。失败不切换指针。
- 恢复某版时，在独立目录复制该版本 pdksdk，按 generated/manifest.json 的 history 将各文件还原到 pdks/原库名/requests，再执行 test。报告的 pre_ps 和 post_ps 为下降延迟，rise 前缀为上升延迟。

## 范围

示例值独立构造，尚未标定。无 callback。版图使用单指反相器、电阻和 MOM 电容测试结构。反相器基准按阱隐式推定体端并做集总 RC 后仿。跨库电流镜通过 M1/pin 连接体端，未建模衬底接触。该 OA 逻辑接入点不输出至 GDS。布线金属的重叠或共享边矩形先归并为导体，同导体凹槽与错误短接需另行检查。不同导体的间距按矩形两轴间隙的较大值判断，包围要求单一外矩形覆盖。连通图支持命名实例及其端口探针和两层矩形金属布线，不从裸 GDS 识别任意器件，不能用于流片签核。
