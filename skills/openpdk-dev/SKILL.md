---
name: openpdk-dev
description: 在 OpenPDK SDK 项目中根据需求新增或修改 PDK 器件、OA PCell、版图规则、模型角、阈值选项，维护和汇总 PDK 手册，执行 DRC、LVS、PEX 和仿真回归，并保留通过的节点版本。用于包含 pdksdk 与 pdks 的工程。
---

在项目根目录操作。先读 README.md 和目标开发库的 requests。mini 是交付示例，先读 pdks/mini/README.md 和 pdk.json，使用 `python3 -m pdksdk reproduce mini` 离线重建，带 --oa 可单独实测器件库。用 `python3 -m pdksdk paths mini` 定位 ~/.ted 下的工作区，核对已支持的几何、工艺假设和最近一次 verified/LATEST。用户未指定目标且仅有 mini 时沿用 mini。明确区分流程示例与标定数据，保留来源，不把私有 PDK 数值或脚本引入公开包。

## 先查询现有能力

从 `python3 -m pdksdk help query` 和 `python3 -m pdksdk help query model` 逐层进入。用 `python3 -m pdksdk query all mini MOM电容 --json` 搜索，再用 pcell、model、drc、lvs、corner、layer 结合 --exact 核对名称和来源。区分工作区与 --verified 的最近通过版本。返回 1 才表示没有匹配，2 表示命令或读取错误。纯查询不写入。

用户明确要求缺少时补齐 MOM，可用 `python3 -m pdksdk ensure mini mom --test`。重复运行跳过导入并重新验证。核对 report.json 的 capacitance_ff、M2 指形和 MOM 标记。l 是母线内沿到指尖的物理长度（µm），m 是两端合计指数量，网表映射到 l_um 和 nfinger。检查奇偶指、缺指及短接。旧版 l 为交叠长度，迁移默认指宽时加 0.4 µm。各角共用假设系数。其他未支持的器件按下文扩展。

## 把需求变成可重复的改动

新工艺先用 init 创建开发库。用 `python3 -m pdksdk add <开发库> <文件>` 导入按数字递增的 JSON。mini 只保留最终定义、根目录 cds.lib、techfile、mapfile、display.drf、mini/ OA 库、skill/ 按器件拆分的源码、models/、Calibre/、来源清单、手册和 SVG。修改示例时在本机展开的模块上开发，核对后同步最终定义和交付物，用 `python3 -m pdksdk deliver mini --oa` 导出独立运行库，保留最后一行路径下的内容。切勿将 runs、builds、verified 或开发草稿放回项目。已有条目的变更编辑其原始请求，记录更改依据。保留历史层号。不要手改 verified 中的生成物。

- MOS 阈值变体参考 40-vt.json。检查 n/p 两种极性、独立标记、模型选择和几何识别。用删标记的负例防止 LVS 依赖实例名。
- 条形电阻参考 10-resistor.json。检查两种长度的 OA 读回、识别和各角 DC。PCell 形参 w、l 与实例参数字符串保持一致。新增器件族时同时扩展 spec.py、build.py、fixture.py、regress.py 和独立测试。依次定义端口、单位、模型、几何、提取、正反例和电气判据。
- 规则参考 20-enclosure.json。确认单位为微米、层次序正确。新算子同步扩展 spec.py 和 rules.py。检查界限两侧、恰好等于界限以及实际图形，包围规则分别破坏四边。
- 工艺角参考 30-corners.json。参数必须有来源。新角自动运行全部现有测试结构。按需求补充对照值或排序断言，混合快慢角需要独立的 n/p 参数和双向延迟检查。

## Schematic 开发

启用 schematic 的库用 `python3 -m pdksdk query symbol mini --verified` 查询引脚次序、CDF 和停止视图。新增器件时同步维护 pdksdk/schematic.py 和 netlist.py，对比保存重开的真实 OA 连接、OCEAN 输出和两种停止视图下的 CDL 参数。MOM 的 m 要映射为 nfinger。仅使用 Spectre。每个角的 .scs 入口包含同目录 .sp 中的 BSIM4 模型卡。核实报告的 schematic.tt 结果，并区分 SI auCdl 引擎的 auLvs 停止视图和独立 auLvs 后端。原理图内容随器件提供 manual/symbol 说明和 SVG，mini 使用 python3 -m tools.illustrate_symbols 生成。

## Technology 开发

新增层在 technology.display 中提供 [GDS 层号, datatype] 即可。执行 `python3 -m pdksdk display mini` 核对 preview.svg 和 display.json，尤其确认 drawing、pin 和相邻金属可区分。独立试验用 `python3 pdksdk/display.py --name demo --layers OD PO CT M1 M1/pin V1 M2`，无需外部 DRF。使用不同主题时同步更新 techDisplays 与 DRF。不要把输出目录复制进仓库。

用 `python3 -m pdksdk query tech mini` 核对网格、布线和 Via，用 query layer 查 OA 和 GDS 映射。启用技术模块时新层与 technology.display 同步添加，保留已有 OA 层号，检查 GDS 二元组唯一性。按 README 中的约定复用宽度、孔间距和金属包围规则。用完整 test 核实标准 Via、显示资源及两次 Stream 输出，检查 report.json 的 gds 条目。新增层若计数为零，需补充对应测试图形才能声明该层已有往返实测覆盖。

## 随模块提交手册资料

遵循 docs/pdk-manual.md。在开发对应模块时同步维护 pdks/<名称>/manual 下的说明。新器件补齐 model、pcell 和 lvs 文字与 PCell 图，逐条 DRC 补齐独立说明及同名 SVG，新增工艺角或图层也要写明含义。修改参数时复核插图和示例。mini 现有图可在开发时使用 tools/illustrate_mini.py 结合匹配的 OA 通过记录更新，需复核尺寸线、图层、合规和违规对照。

执行 `python3 -m pdksdk doc mini --check --json` 并按清单补齐缺项。不以占位图文绕过检查。回归完成后用 `python3 -m pdksdk doc mini` 汇总，检查 PDK.md 的图片及报告链接。仅汇总已有资料无需启动仿真。

## vlink 实机验收

开发前运行 `python3 -m pdksdk audit mini --missing`，用 `coverage mini --device mom --json` 核对器件定义、资料与实测状态，按目标库和器件替换。新增器件同步更新 consistency.definitions、静态判据与 gate.expected_rectangles。开发后检查 `consistency mini`、`coverage mini --drc`。实测证据过期须重新验收，untested 不算通过。

增加端子时更新 expected_pins 和三阶段 OA 读回。需要电气表征时读 docs/characterization.md，运行 `python3 -m pdksdk characterize mini`。跨库设计参考 pdksdk/mirror.py 和 docs/connectivity.md，验证连通图的错接反例与提取前后性能。MOS B 使用逻辑接入标记，不能推断真实体接触已经形成。

mini 的源码包及验收重建见 docs/distribution.md。新增文件或修改工艺请求须核对来源与许可后更新分发清单及策略摘要。其他节点不得沿用 mini 授权。不得将第三方库、私有数据或运行日志打入源码包。

需要 Virtuoso 实机门禁时读 docs/vlink-acceptance.md，执行 `tools/accept-pdk.sh mini`，替换为目标库名。此入口已包含单测、文档预检和全回归。检查本次退出状态、report.json 的 vlink.instances、schematic_exports、gds 和原生测试结果，确认 ACCEPTED 对应本轮。若本轮失败，不能以旧 ACCEPTED 或普通 test 成功替代。不要将建库或验收脚本发往用户已有的工作会话。新增器件要同步提供改参样例和对应电路。

## 随库测例

器件、规则、层、角或交付文件变更时，同步更新 pdksdk/qa.py 中的测例展开、输入和证据判定。以工艺定义推导应测集合，检查缺证据、陈旧测例和未登记文件会导致失败。由 deliver 统一生成交付树中的 qa/，保留 cases.csv、执行入口及模型和 SKILL 输入。新增发布文件先审查来源再登记。用 qa <节点> --list 核对范围，qa <节点> --run 运行完整门禁，qa <节点> --missing 核对当前版本。报告工具、尺寸和温度范围。测试库、日志与通过记录留在本机工作区。

## 验收与交付

运行 `python3 -m unittest discover -s tests -v`，再执行 `python3 -m pdksdk check mini` 和 `python3 -m pdksdk test mini`。需要单独审查生成文件时用 build。检查终端打印目录内的 report.json、oa.log、读回图形和仿真日志。缺少授权或工具时列明未跑项目，不能把 check 等同于全流程通过。

检查新需求的实测结果和已有基线是否退化。失败时修正源配置或 SDK，保留诊断记录，避免靠放宽验收阈值消除失败。成功后报告请求文件、通过的版本路径、覆盖范围、关键测量与未验证边界。只有新增能力已在需求中用到时才更新 SDK 和本技能。


## Calibre 规则交付

维护 pdksdk/calibre.py 中的 SVRF 生成逻辑。按节点导出 Calibre/drc、Calibre/lvs、Calibre/rcx，LVS 配套原语声明。用 `python3 -m pdksdk calibre mini --top inv_svt` 检查生成结果。改动层号、器件或规则时同步更新交付树、门禁探针、文档和来源清单。用完整 gate 检查 Calibre 结果。复用同一输入的既有测试目录时用 calibre mini --verify 指向 work 目录，核对 DRC 违规及限值、LVS 正反例、xRC 金属和过孔的数值。分别说明端口标注、虚拟电源、适用的提取模型和缺失的签核能力。
