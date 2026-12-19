# mock130 验收测例

此目录随器件库一起发布。每个模块的 cases.csv 指定测例 ID、输入和预期结果。生成新工艺时由 SDK 按定义展开。共 481 项。测试数据与执行器由配套 SDK 共同维护。请勿单独加载会写库的 SKILL 到已有设计。

在此目录执行 `python3 run.py --list` 查看清单，执行 `python3 run.py` 运行完整验收。独立移动后的交付目录用 `python3 run.py --sdk /path/to/openpdk`，需要包含该节点定义的同版本 SDK。入口核对随库测例和运行文件，独立副本会先验证其模型及已有 OA 数据，再执行配套 SDK 的全流程。没有预编译 OA 的源码包会从空目录复建。

- pcell/array.il 构建默认、联合改参、单参数变化四组实例，并执行修改、保存和恢复。technology/read.il 检查引脚、CDF、端口顺序、显示包、网格、金属和通孔。
- model/*.scs 按角检查 MOS 饱和电流、电阻和 MOM。Spectre 另做 DC、AC 和尺寸扫描。
- drc/probes.il 和 Calibre 共用边界几何，间隔 25 µm，顺序与 drc/cases.csv 一致。lvs 包括正常、参数错误、缺失衬底接触和 SDK 连通性反例。pex 对比原反相器和叠层 V1/M2 分支网表，并校验面积电容和物理衬底节点。
- design/fixtures.il 在独立 QA 库中生成反相器和无源器件的原理图与版图。netlist、design、symbol、cdf、stream、display 和 delivery 覆盖视图、网表、跨库设计、层映射、文档及重建。运行时由 SDK 生成测试电路、GDS、CDL 和仿真输入。

需要 Virtuoso、vlink、Spectre、OCEAN、SI、Stream、KLayout、Calibre DRC/LVS/xRC 及相应许可。结果写在本机 work 目录的 qa-results.json。通过后可从 work/reopen 启动 Virtuoso，查看 mock130_qa/acceptance_array 和 drc_below、drc_equal、drc_above。工具失败、遗漏或数值异常均阻止通过。

范围限于本版声明的器件、角、尺寸样本和验证环境。模型检查在 27 °C 进行。衬底与阱采用物理接触（M1_SUB/M1_NW）连接，无虚拟电源连接；xRC 采用简化面积电容与方块电阻互连模型。未覆盖任意参数组合、全温、统计失配或制造签核。

- [五级反相器环振](e2e/ring5/README.md) 覆盖三个角和两种负载。
- [五管 OTA 端到端验收](e2e/ota5t/README.md) 覆盖原理图、版图、DRC、LVS、xRC、三角前后仿和对照实验。单独执行 `python3 e2e/ota5t/verify.py`。
