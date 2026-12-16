# Virtuoso PDK 验收门禁

在本机已配置 EDA 环境的 shell 中，从项目根目录运行下列命令。脚本直接调用 gate。CLI 和脚本共用请求、规则边界、生成物一致性、模块资料及单元测试预检。任何一步失败均返回非零状态。

```bash
tools/accept-pdk.sh mini
```

仅预览生成文件可用 `python3 -m pdksdk build mini`。单独运行验收用 `python3 -m pdksdk gate mini`。普通 `test` 沿用批处理路径，不更新 ACCEPTED。门禁适用于启用 Technology 和 Schematic 的节点。需要本机 vlink、Xvfb、Virtuoso、cds_root、strmout、strmin、OCEAN、si、Spectre、ngspice、KLayout Python 模块和对应许可。

## 会话与证据

每次执行使用 .runs 下的新工作目录。桥接进程使用独立 HOME、独立会话 ID，并显式指定工作区。门禁只向本轮启动的会话发送操作，最后按 ID 停止。许可和可执行文件路径需经环境变量或系统配置提供。不要在设计人员打开的库中直接加载建库文件，它会写入技术库与测试单元。

| 检查 | 通过条件 | 本地证据 |
| --- | --- | --- |
| 预检 | 生成物和资料无失败，单元测试非空且全部执行通过 | preflight.json、unittest.log |
| 来源和重建 | mini 按白名单打包、安装、重建，核对输入摘要。验收使用重建后的输入 | source.zip、rebuild.log、installed/regenerated |
| SKILL 建库 | vlink load 运行 build.il，技术库、器件视图和测试结构均就绪 | bridge/build.json、.vlink 下的 Virtuoso 日志 |
| PCell 求值 | acceptance.il 在 acceptance_array 放置每种器件的默认和改参实例。修改每种器件的默认实例并恢复显式默认值，三个阶段均保存重开，检查 superMaster、参数、每层矩形坐标与数量、端子方向、引脚位置、外框和实例总数 | acceptance.tsv、edited.tsv、restored.tsv、bridge/array.json |
| 原理图检查 | vlink sch check 后显式保存，从磁盘导出。JSON 的器件、引脚、CDF 参数及模型与 OA 读回一致，全部器件均被测试电路引用 | bridge 下各单元的 .json 和 .cdl |
| 网表交叉验证 | vlink 对所有测试电路导出 JSON 与 CDL，对 inv_svt 另做一次磁盘 Spectre 导出。OCEAN 和 SI 分别对全部电路导出 Spectre、CDL 与 LVS 源网表 | bridge/inv_svt.spectre、根目录各单元的 .scs、.cdl、.lvs |
| GDS | vlink 导出 stream_check，逐层比较矩形，要求图层均有覆盖。独立 strmout、strmin 回归继续检查 GDS 往返 | bridge/acceptance.gds、out.gds、back.gds |
| 器件表征 | 逐角运行 ngspice，逐点对比独立的合成模型公式 | characterization 下的 CSV、SVG、JSON |
| 跨库电流镜 | 在新会话创建独立设计库并复用已保存的原语。验证 CDL、连通图、分段 RC、开短路及错体端反例、各角前后仿电流比 | mirror.il、mirror.log、mirror.cdl、mirror.txt、report.json |
| 设计验证 | 沿用既有 DRC、固定测试结构 LVS、反相器集总 RC 提取、三角前后仿和 TT 原生电气检查 | report.json、网表与仿真日志 |

`primitives.inc` 仅声明无外部宏，供 vlink 的 CDL 导出指定 include 入口。器件参数由 CDF 提供。vlink 导出的中间目录 netlist 移至 bridge/netlist，避免占用 SI 所需的同名文件路径。LVS 源文件由 SI 的 auCdl 引擎使用 auLvs 停止视图生成。实际比对由 SDK 完成。验收阵列检查参数求值，DRC/LVS 和 GDS 使用独立布线测试结构。门禁尚不覆盖任意设计签核和所有合法尺寸。

## 接入自动化

使用脚本退出状态判断本轮结果。失败时先查看终端最后一条错误和本轮工作目录里的 report.json，桥接层保留逐命令 JSON 及错误流。预检失败时可能尚未创建运行目录。以前的 ACCEPTED 即使存在也不能证明本轮成功。

通过后将本次版本写入 pdks/mini/verified/ACCEPTED。可按以下方式定位通过版本及可复现的 SKILL 文件。

```bash
release="pdks/mini/verified/$(cat pdks/mini/verified/ACCEPTED)"
cat "$release/report.json"
ls "$release/generated/"{build,acceptance}.il
```

M1/pin 是 MOS 体端的 OA 接入标记。Stream 只映射 drawing，XSTRM-35 可能提示忽略该标记，仍须核对所有 drawing 矩形。

版本摘要涵盖许可证、来源清单、生成输入、SDK Python 源码以及 gate.json 中的测试源码、验收脚本和手册源文件摘要。工具版本在报告中另记。coverage.json 记录本轮实机检查，缺失必需证据会阻止更新 ACCEPTED。同版本通过记录保留首次快照，重跑细节看新生成的工作目录。桥接会话的原始日志、OA 库和带本地路径的网表留在本机。

## 新增器件

先更新 pdksdk/consistency.py 的 definitions 和独立校验规则，同步 pdksdk/gate.py 的 expected_rectangles。再在 pdksdk/schematic.py 的 devices 和 geometry 中登记器件及端口，在 pdksdk/gate.py 的 cases 中给出两组合法参数。当前改参例要求两个外框尺寸都增大。其他变化规律应补专用判据。扩展测试电路时同步更新 placements、网表格式检查、仿真判据和手册资料。新增工艺层必须在 stream_check 中产生可比对的测试图形。
