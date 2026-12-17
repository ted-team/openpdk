# 用 SDK 开发新 PDK 的流程与缺口

本次从 mini 验收版本 `7968f4367323` 的 MIT 源码包 安装到空目录演练。以下演练记录对应当时的 SDK。当前交付布局见 [mini 复建指南](../../pdks/mini/README.md)。所有试验库留在隔离工作区，不加入正式工艺目录。

## 先选开发路径

| 目标 | 当前入口 | 可证明的结果 |
| --- | --- | --- |
| 最小双管实验 | init、check、build、test | SVT、TT、单指反相器的 OA 建库和基础回归 |
| 沿用 mini 架构做派生工艺 | 按依赖 add，修改目标库请求，维护手册，再执行 gate | 在既有层系、模型族和固定设计基准下验证新库 |
| 独立工艺节点 | 先做能力差异分析，必要时扩展 SDK，再走派生工艺流程 | 需另给性能参考、容差、适用范围和来源证据。不能从库名或门禁通过推断真实节点性能 |
| 可分发 PDK | 现有 package 只接受 mini | 新库仍缺独立来源审批、安装和重建路径 |

## 从需求到交付

**1. 先定义节点目标。** 记录节点代号、用途、额定电压与温度范围、模型等级、目标器件表、互连栈、OA 与仿真器版本、典型设计及通过指标。逐项登记原创假设、公开依据、版本、许可与可分发范围。仅用可公开的独立输入。当前请求只强制填写 goal 和 source，其余需在工艺设计说明中维护。

**2. 建立隔离库。** 在完整 SDK 根目录，选择尚未占用的名字。若从源码包开始，先依 [分发说明](../distribution.md) 在空目录安装并核对来源。以下脚本只重放当前 mini 的八份请求，未改动 mini。

```bash
set -e
pdk=trial
result=$(python3 -m pdksdk reproduce mini)
example_dir=${result##*PASS }
test -d "$example_dir/requests"
python3 -m pdksdk init "$pdk"
python3 -m pdksdk check "$pdk"
python3 -m pdksdk build "$pdk"
# 最小基线可独立验证，需要本机 EDA
python3 -m pdksdk test "$pdk"
for request in 10-resistor 20-enclosure 30-corners 40-vt 50-mom 60-technology 70-schematic
do
    python3 -m pdksdk add "$pdk" "$example_dir/requests/$request.json"
done
```

`init` 从 mini 复制 00-base.json 和可继承的手册资源。后续请求按文件名字典序递增。上述顺序来自当前模板，电阻和 MOM 并非所有新节点的必备器件。现有 60-technology.json 引用了前面模块引入的层，裁剪模块时应同步调整技术库映射。新请求不能覆盖已定义的键，修改已有值应编辑新库自己的请求并保留版本差异。不要将同一份请求重复 add。

**3. 把真实差异落到各模块。**

| 工作包 | 需要联动维护的内容 |
| --- | --- |
| 层系与工艺约束 | DBU、制造网格、层名与用途、GDS 映射、显示资源、金属与 Via 规则。新层一并补齐 display 和流片交换测试图形 |
| 器件与模型 | 器件族、阈值标记、尺寸与单位、端口、角模型、工作范围、参考曲线及误差预算 |
| OA 与电路 | PCell、端口、Symbol、CDF、仿真及停止视图、网表映射、合法和非法尺寸样例 |
| DRC、LVS、PEX | 规则正反例、器件识别、连通与开短路、体端、互连参数、手算结构及回标 |
| 文档与证据 | 每个模块的说明，PCell、Symbol 和每条 DRC 的 SVG，适用范围、版本与数据来源 |

现有阈值族、无源器件参数、角倍率和三类矩形规则可按已有格式扩展。新器件族、模型方程、规则算子或不同金属栈须同步扩展 [spec](../../pdksdk/spec.py)、[生成器](../../pdksdk/build.py)、[一致性检查](../../pdksdk/consistency.py)、[验收脚本](../../pdksdk/gate.py)、[回归](../../pdksdk/regress.py)、[表征](../../pdksdk/characterize.py)及相应测试。手册开发约定见 [文档规范](../pdk-manual.md)。

**4. 先做快速检查，再跑实机。** 每次改动先检查工作区与生成物。检查手册文字是否描述了目标节点，尤其是静态章节中继承的功能和授权说明。

```bash
python3 -m pdksdk query all "$pdk" nch
python3 -m pdksdk check "$pdk"
python3 -m pdksdk consistency "$pdk" --missing
python3 -m pdksdk doc "$pdk" --check
python3 -m pdksdk audit "$pdk" --missing
python3 -m pdksdk build "$pdk"
python3 -m pdksdk characterize "$pdk"
tools/accept-pdk.sh "$pdk"
python3 -m pdksdk coverage "$pdk" --gate --missing
python3 -m pdksdk audit "$pdk" --missing
python3 -m pdksdk doc "$pdk"
```

`characterize` 可提前验证各角，也包含在完整门禁内。完整 gate 需要 Technology、Schematic 和 [EDA 环境](../vlink-acceptance.md)。普通 test 更新 LATEST，完整 gate 还更新 ACCEPTED。query --verified 读 LATEST，手册通过本机 audit 查询证据，审查验收版本时同时核对 ACCEPTED。audit 返回 0 仍可能存在 untested。未通过时检查本轮 work 输出目录，避免引用旧通过版本。

**5. 导出器件库。** 对已启用技术和原理图模块的开发库运行 `python3 -m pdksdk deliver trial --oa`。最后一行给出干净目录，根目录含 cds.lib、display.drf、techfile、mapfile，trial/ 存放与库同名的 OA 器件库，skill/ 按器件拆分 PCell、CDF 和符号，models/ 按仿真器分组，Calibre/ 提供 drc、lvs、rcx 三组 SVRF 与配套 CDL。省略 --oa 可先离线审阅源码。设计工作区接入方式见 [分发说明](../distribution.md)。

**6. 单独判定可交付性。** 检查当前版本、未测清单、独立安装、重建结果、回归差异以及分发权属。技术验收和公开分发分别作结论。未完成新节点的授权和重建时，保留为本地实验版本。不要改名为 mini 或复制 mini 的审批清单来绕过检查。

## 隔离演练结果

| 用例 | 实际结果 | 暴露的问题 |
| --- | --- | --- |
| baseonly 仅执行 init | 5 层、2 器件、1 角、6 条规则。普通 test 通过，gate 因缺 Technology 和 Schematic 拒绝 | doc 可以生成，却在使用和验证章节写入 M2、MOM、FF/SS、Symbol 和 MIT 打包。静态章节未随能力裁剪 |
| custom 增加 CT.S | add、check、consistency 成功。doc --check 指出缺少 CT.S.md 和 CT.S.svg，audit 合并为 1 条失败 | 缺件拦截有效，缺少为指定工艺生成资料骨架和规则配图的通用入口 |
| wide 将 PO.W 从 0.18 提至 0.28 µm | check、consistency、build 均通过，默认 MOS L 仍为 0.2 µm。doc 发现旧规则图失配，实际 test 报 DRC PO.W | 静态检查未验证默认几何和测试结构是否满足新规则 |
| later 在完整技术库后追加 ULVT | 单独加标记层被拒，补上同一请求中的 display 映射后 75 项静态检查通过，手册列出 13 个文件缺项 | 依赖检查有效，但提交前缺少变更影响预览、缺项生成和依赖图 |
| trial 重放全部模块，再将 SVT 阈值绝对值由 0.35 V 改为 0.36 V，并修改来源说明 | 49 项 SDK 单测通过，vlink、OA、原生网表、表征、trial_design 电流镜验证通过，TT 的 nch 实测报告中模型阈值为 0.36 V | gate 和 coverage --gate 均通过，完整 audit 仍有 1 项 release 未测，package 拒绝 trial。生成的手册却声称会打包重建 |

trial 验收版本为 `d508b32199930daba8636040cefa35de76ee58d8eeede4cf12b392bae73383d4`。原始记录已迁入本机归档。该示例只验证参数派生，不能证明从零创建了独立节点。复现时在重放全部请求后、执行静态检查前，修改 trial 的 00-base.json 中 mos.svt.vto 和 source。本次 source 为「新库演练，独立假设值，未标定」。

## 缺口与建议验收条件

以下接口为建设建议，尚未作为 CLI 提供。

| 优先级 | 缺口与代码依据 | 怎样才算补齐 |
| --- | --- | --- |
| P0 | **节点定义与模板分离**。[init](../../pdksdk/__main__.py) 直接复制 mini。[spec](../../pdksdk/spec.py) 固定前五层及顺序、TT、SVT 和 1.2 V 阈值上限。模型和测试结构内还有固定尺寸、电源和激励 | 引入版本化的节点清单，明确电源域、尺寸范围、模型族、层角色、互连栈、角与温度、依赖、支持项和基准。没有 mini 工程目录时也能从独立模板初始化。最小库可只验已声明能力 |
| P0 | **提前发现工艺参数冲突**。规则边界、生成物一致性、实际几何现分开检查。M2 来自 MOM 请求，直接在初始基线上导入技术库只报 M2.S | 提交前列出依赖和影响，指出缺层、缺规则、来源请求及关联器件。将 wide 例在启动 EDA 前拒绝，明确报出 PO.W、默认 L 和受影响的结构。无 MOM 也能独立定义 M2 |
| P0 | **文档与能力保持一致**。[inherit](../../pdksdk/manual.py) 对静态章节只替换库名，资料审查侧重文件和 SVG，缺少功能真实性判断 | 基线手册不出现未启用视图、工艺角和发布承诺。每种库可生成针对自身的缺件清单，按目标库生成插图。目前仓库配图工具硬编码 mini，安装包只带验收脚本 |
| P0 | **技术通过与发布资格显式分级**。[health](../../pdksdk/health.py) 把无来源清单的新库 release 放在 gap，gate 筛选看不到该行。[distribution](../../pdksdk/distribution.py) 固定 mini 的路径和审批摘要 | 每库独立审查来源、许可和文件清单，不继承授权。保留本地技术验收，另设发布门禁对必需未测项返回非零。为获批第二库验证空目录安装、重建、重打包和完整回归 |
| P1 | **去掉测试对单个样例的依赖**。全局单测大量读取 mini，部分断言固定器件数。电流镜、RC 和表征使用固定结构、系数和温度 | 分开 SDK 通用测试与节点验收。节点按能力声明选取基准和独立容差，并登记未支持项。双管库和完整库各自运行，互不要求对方的器件集 |
| P1 | **开发闭环与版本追踪**。请求追加靠文件名排序，修改已有值要编辑原请求。缺少变更计划、环境自检、增量选择、破坏性变更报告和跨版本性能比较 | 改一个角可查看影响的模型、器件、测试、说明和历史曲线。区分工具缺失、未执行、失败及超限。工作区、LATEST、ACCEPTED、发布包均可按同一版本明确查询 |
| P1 | **面向使用方的交付**。deliver 已支持独立建库、跨目录打开和参数核验，源码包需本地编译 | 在迁移后的独立设计工作区继续自动验证引用器件、出网表与仿真 |
| P2 | **真实节点与迁移评估**。现有表征验证 Level 1 合成假设，不能代表节点实测性能 | 使用允许公开的独立参考及误差预算验证工作区、PVT 与适用尺寸。相同设计意图跨两个节点复跑，记录性能差异和人工调整量 |

建议下一轮用“双管、双层金属、无 MOM、不同供电和最小栅长”的第二个合成节点作为开发输入。验收时要求默认尺寸及激励随节点配置变化，文档只呈现启用能力，未审批时明确阻断发布。在具备相应授权后再测试该库的独立分发。这样一次演练能覆盖四项 P0，并保留 mini 回归作为兼容性对照。
