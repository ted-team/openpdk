# Virtuoso PDK 验收门禁

在本机已配置 EDA 环境的 shell 中，从项目根目录运行下列命令。脚本直接调用 gate。CLI 和脚本共用请求、规则边界、生成物一致性、模块资料及单元测试预检。任何一步失败均返回非零状态。

```bash
tools/accept-pdk.sh mini
```

仅预览生成文件可用 `python3 -m sdk build mini`。单独运行验收用 `python3 -m sdk gate mini`。普通 `test` 沿用批处理路径，不更新 ACCEPTED。门禁适用于启用 Technology 和 Schematic 的节点。需要本机 vlink、Xvfb、Virtuoso、cds_root、strmout、strmin、OCEAN、si、Spectre、KLayout Python 模块、Calibre DRC/LVS/xRC 和对应许可。

## 从随库测例验收

`python3 pdks/mini/qa/run.py` 与 `python3 -m sdk qa mini --run` 均触发完整门禁，并在结束时核对已保存结果。加 `--list` 只读计划时，每一项都显示 untested。读取最近一次匹配的通过记录用 `python3 -m sdk qa mini --json`。失败时先看本轮 work 下的 report.json，若中途退出，可能尚未生成逐项结果。以前的通过记录不能替代本轮退出状态。

每个 [QA 模块](../pdks/mini/qa/) 的 cases.csv 按 ID 给出输入和预期。安装后不要在 PDK 内放置日志或增加未登记文件。SDK 会核对交付清单、重算测例，并比较当前版本与已有记录。测试库在 work/reopen 下创建，启动 Virtuoso 后可在 mini_qa 中检查实例阵列、三组 DRC 边界图形和十组测试电路。生产器件库与测试库分开注册。

### 端到端电路例（五管运放与五级环振）

完整门禁对 `mini` 以及全部 6 个 MIT 开源合成节点（`mock180` / `mock130` / `mock90` / `mock65` / `mock40` / `mock28`）均自动执行 [五级反相器环振](../sdk/ring.py)（`ring5`，7 项检查）与 [五管单级 OTA](../sdk/ota.py)（`ota5t`，11 项检查）。以 `mini` 为例，门禁通过 [ota5t/verify.py](../pdks/mini/qa/e2e/ota5t/verify.py) 运行 [11 个检查项](../pdks/mini/qa/e2e/ota5t/cases.csv)：本地存在预编译 `mini_ota` 视图时直接复验已有视图，纯源码包与各 `mock*` 节点则从脚本重建 OA。实测数据保存在本次工作目录的 `ota5t/verification.json`，成功后另存 `ota5t.json` 与 `ring5.json` 并纳入快照校验。随库的 `verification.json` 仅记录参考基准，不能替代本次执行。失败时查 `ota5t.log` 及 `ota5t/` 下的 DRC、LVS、xRC 与仿真日志。

OTA 测例采用真实实体 `NTAP`/`PTAP` 衬底接触（无 `VIRTUAL CONNECT`，无 `Vtie` 虚拟体端电压源），基于四层金属合成 RC 检查输入对称匹配、输出寄生、体端直流通路和供电电阻敏感性。门禁要求窄 M1 线、器件宽度错误和删除 `PTAP` 衬底接触反例全部被检出，延长输出 M2 时电容增量符合面积模型。自建增量工艺（非 `mini` 且非 `mock*`）默认不启用 `ota5t` 和 `ring5`。修改 `pdks/mini/qa/e2e/ota5t/` 下的脚本或基准后，须在复核变更与分发授权后同步更新 [sdk/ota.py](../sdk/ota.py) 中的 `DIGEST` 摘要及对应测试。

## 会话与证据

用 `python3 -m sdk paths mini` 查询本机状态根目录。每次执行使用其中 runs 下的新工作目录。桥接进程使用独立 HOME、独立会话 ID，并显式指定工作区。门禁只向本轮启动的会话发送操作，最后按 ID 停止。许可和可执行文件路径需经环境变量或系统配置提供。不要在设计人员打开的库中直接加载建库文件，它会写入技术库与测试单元。

| 检查 | 通过条件 | 本地证据 |
| --- | --- | --- |
| 随库测试 | 每个 ID 均通过，结果与验收摘要匹配 | qa-results.json |
| 独立加载 | 阵列逐参数回读、CDF 回调加载、7 个标准通孔与 11 组版图几何及原理图连接与回归一致 | reopen/observations.json、reopen/mini_qa |
| 模型 | Spectre 三角单点回归及器件曲线扫描 | spectre_qa/qa/model、characterization |
| 五级环振 | `mini` 及 `mock*`：三角 × 两档负载（5 / 20 fF）频率、占空比、周期稳定性、摆幅及角/负载排序均通过 | ring5.json |
| 五管 OTA | `mini` 及 `mock*`：11 项均通过（含实体衬底接触缺失反例），前后仿和对照实验均有实测结果 | ota5t.json、ota5t.log |
| 预检 | 生成物和资料无失败，单元测试非空且全部执行通过 | preflight.json、unittest.log |
| 来源和重建 | `mini` 按白名单打 MIT 源码包、安装、独立重建并核对输入摘要、交付文件及手册，验收使用重建后的输入；`mock*` 核对本地 `provenance.json` 并运行 `reproduce` 复建；自建增量库直接生成交付源码树 | source.zip、rebuild.log、installed/regenerated、reproduction |
| mini 交付库 | 安装源码包后复建独立库，另起进程通过 INCLUDE 重开交付库，逐个检查 layout 参数化属性、CDF 字段与回调、符号和停止视图、显示包与标准通孔 | reproduction、reopen/read.log、report.json 的 preflight.reopened_pcells |
| Calibre DRC | 实际 GDS 全部 44 条规则通过，边界探针按算子验证（`exact_width` 双侧违规、`disjoint` 重叠违规） | calibre/{below,equal,above,stream}/drc.summary |
| Calibre LVS | 全部 11 组测试单元（含多指 `inv_lvt` 与三层 MOM）与同名 auCdl 网表匹配；篡改宽/指条数及删除 `PTAP` 衬底接触均报 `INCORRECT` | calibre/单元名/lvs.report，反例目录带 _bad / _notap |
| Calibre xRC | phdb、pdb -rc 和 fmt -rc 均成功，验证全部 MOS 体端直流通路及 `pex`/`pex_via` 面积电容与电阻增量 | calibre/pex、calibre/pex_via 的 pex.sp、pex.sp.pex、pex.report |
| SKILL 建库 | vlink load 运行 build.il，技术库、器件视图和测试结构均就绪 | bridge/build.json、.vlink 下的 Virtuoso 日志 |
| PCell 求值 | acceptance.il 在 acceptance_array 放置每种器件的默认和改参实例。修改每种器件的默认实例并恢复显式默认值，三个阶段均保存重开，检查 superMaster、参数、每层矩形坐标与数量、端子方向、引脚位置、外框和实例总数 | acceptance.tsv、edited.tsv、restored.tsv、bridge/array.json |
| 原理图检查 | vlink sch check 后显式保存，从磁盘导出。JSON 的器件、引脚、CDF 参数及模型与 OA 读回一致，全部器件均被测试电路引用 | bridge 下各单元的 .json 和 .cdl |
| 网表交叉验证 | vlink 对所有测试电路导出 JSON 与 CDL，对 inv_svt 另做一次磁盘 Spectre 导出。OCEAN 和 SI 分别对全部电路导出 Spectre、CDL 与 LVS 源网表 | bridge/inv_svt.spectre、根目录各单元的 .scs、.cdl、.lvs |
| GDS | vlink 导出 stream_check，逐层比较矩形，要求图层均有覆盖。独立 strmout、strmin 回归继续检查 GDS 往返 | bridge/acceptance.gds、out.gds、back.gds |
| 器件表征 | 逐角检查 BSIM4 导数、导通电流和无源器件公式 | characterization 下的 CSV、SVG、JSON |
| 跨库电流镜 | 在新会话创建独立设计库并复用已保存的原语。验证 CDL、连通图、分段 RC、开短路及错体端反例、各角前后仿电流比 | mirror.il、mirror.log、mirror.cdl、mirror.txt、report.json |
| 设计验证 | 沿用既有 DRC、固定测试结构 LVS、反相器集总 RC 提取、三角前后仿和 TT 原生电气检查 | report.json、网表与仿真日志 |

`primitives.inc` 仅声明无外部宏，供 vlink 的 CDL 导出指定 include 入口。器件参数由 CDF 提供。vlink 导出的中间目录 netlist 移至 bridge/netlist，避免占用 SI 所需的同名文件路径。LVS 源文件由 SI 的 auCdl 引擎使用 auLvs 停止视图生成。实际比对由 SDK 完成。验收阵列检查参数求值，DRC/LVS 和 GDS 使用独立布线测试结构。门禁尚不覆盖任意设计签核和所有合法尺寸。

## 接入自动化

使用脚本退出状态判断本轮结果。失败时先查看终端最后一条错误和本轮工作目录里的 report.json，桥接层保留逐命令 JSON 及错误流。预检失败时可能尚未创建运行目录。以前的 ACCEPTED 即使存在也不能证明本轮成功。

通过后将本次版本写入本机 verified/ACCEPTED。可按以下方式定位通过版本及可复现的 SKILL 文件。

```bash
state=$(python3 -m sdk paths mini)
release="$state/verified/$(cat "$state/verified/ACCEPTED")"
cat "$release/report.json"
ls "$release/generated/"{build,acceptance}.il
```

`mapfile` 为 `PO` 和 `M1`–`M4` 同时映射 `drawing`（datatype 0）、`pin`（datatype 1）和 `label`（datatype 2），Stream 往返严格核对全部 `drawing` 矩形并保留原生端口文字供 Calibre LVS/xRC 直接使用。

版本摘要涵盖许可证、来源清单、生成输入、SDK Python 源码以及 gate.json 中的测试源码、验收脚本和手册源文件摘要。工具版本在报告中另记。coverage.json 记录本轮实机检查，缺失必需证据会阻止更新 ACCEPTED。同版本通过记录保留首次快照，重跑细节看新生成的工作目录。桥接会话的原始日志、OA 库和带本地路径的网表留在本机。

## 新增器件

先更新 sdk/consistency.py 的 definitions 和独立校验规则，同步 sdk/gate.py 的 expected_rectangles。再在 sdk/schematic.py 的 devices 和 geometry 中登记器件及端口，在 sdk/gate.py 的 cases 中给出两组合法参数。当前改参例要求两个外框尺寸都增大。其他变化规律应补专用判据。扩展测试电路时同步更新 placements、网表格式检查、仿真判据和手册资料。新增工艺层必须在 stream_check 中产生可比对的测试图形。


## 独立检查 Calibre 结果

门禁使用 [SVRF 规则生成器](../sdk/calibre.py) 和 [回归程序](../sdk/calibre_check.py)，实测版本为 Calibre 2023.2。每种检查都使用独立工作目录。Calibre 的进程退出码可能为零且报告为 INCORRECT，验收同时检查结果文本。使用 `python3 -m sdk calibre mini --verify "$RUN"` 可重放已完成的 test 或 gate 目录。该命令不改写 ACCEPTED。

DRC 直接检查 Stream 输出的 `stream_check`（含全部 11 组测试电路及 7 个标准通孔）。LVS 直接读取 `out.gds` 中由 `mapfile` 导出的原生端口文字，依据 `NP`/`PP` 与 `SCONNECT ntap g_NW`/`ptap psub` 实现真实实体衬底连接（无 `VIRTUAL CONNECT`），缺失衬底接触会直接失败。MOM 从标记层、内部指条及多金属探测层提取 `L_UM`、`NFINGER` 与 `NLAYER`，器件声明见 [devices.cdl](../pdks/mini/oa/Calibre/lvs/devices.cdl)。

xRC 对实体衬底接触反相器及添加 `V1`/`M2` 走线并将 `out` 端口移至 `M2` 末端的副本提取分布 RC：一方面沿 `pex.sp.pex` 电阻网络图搜索验证全部 MOS 体端直通 `VSS`/`VDD`（无悬空体端），另一方面核对总提取电容与 GDS 合并金属面积估算偏差在 1% 内且 `pex_via` 同时增加电容与电阻。交付的互连模型省略侧壁、耦合、器件内部及温度变化。首轮 mini 范围见 [使用说明](../pdks/mini/README.md#calibre-规则)。
