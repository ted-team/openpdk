# 使用 SDK 开发 PDK 指南

本文面向工艺与 PDK 开发者，全面介绍如何使用 `sdk` 从零定义、迭代、文档化、校验、实机验收并交付一套自定义 PDK，以及如何扩展 SDK 本身的器件族、规则算子和测试能力。

## 1. 开发理念与目录规范

OpenPDK SDK 采用 **“可编辑增量请求 + 不可变验收快照”** 模型：

- **增量开发库**（新创建的 PDK）：源文件位于 `pdks/<库名>/requests/*.json`（按数字前缀有序叠加）与 `pdks/<库名>/manual/`（各条目 Markdown 与 SVG）。汇总后生成 `pdks/<库名>/PDK.md`。
- **紧凑交付示例**（如 `mini` 与各 `mock*`）：将有序模块合并保存为单个 `pdks/<库名>/pdk.json`，手册正文内嵌于 `PDK.md` 的 `<!-- pdk:... -->` 注释标记之间，同时保留多格式交付目录：`oa/`（`cds.lib`、`techfile`、`mapfile`、`display.drf`、`<库名>/`、`skill/`、`models/`、`Calibre/`）、`ted/`（直接生成的 TED TPDK 完整产物）与 `qa/`。开发或修改紧凑示例时，先用 `python3 -m sdk reproduce <库名>` 展开到本机工作区查看独立 `requests/`。
- **本机运行态完全隔离**：构建预览、OA 测试库、仿真日志、表征曲线、导出库与通过快照统一存放在 `~/.ted/openpdk/<工作区哈希>/<库名>/` 下，由 `python3 -m sdk paths <库名>` 查询：
  - `builds/`：`build` 生成的独立预览目录（按输入与 SDK 摘要命名）
  - `runs/`：`test`、`gate`、`reproduce`、`characterize` 的独立工作目录
  - `verified/`：测试/门禁通过后的不可变归档（`LATEST` 指向最近 `test`/`gate` 通过版，`ACCEPTED` 仅在完整 `gate` 通过后更新）
  - `delivery/`：`deliver` 导出的可独立移动运行库
  - `display/`、`calibre/`：`display` 与 `calibre` 命令的默认导出目录

> [!IMPORTANT]
> 切勿将 `builds/`、`runs/`、`verified/`、临时 OA 测试库或本机日志复制回项目源码树。不要手动修改 `verified/` 中的归档文件。

## 2. 环境依赖分级

根据开发阶段，工具依赖分三级：

| 阶段 | 所需环境 | 可执行命令 |
| --- | --- | --- |
| 离线定义、文档与静态校验 | Python 3.9+（仅标准库） | `init`、`add`、`ensure`、`check`、`build`、`doc`、`serve`、`ted` / `ted --check`、`query`、`display`、`calibre`、`consistency`、`audit`、`coverage`、`reproduce`、`deliver`、`qa --list`、`package`、`install` |
| OA / TED 构建与单机回归 | 上述 + Cadence Virtuoso (`virtuoso`、`cds_root`、`ocean`、`si`、`strmout`、`strmin`) + Spectre (`spectre`) + KLayout Python (`klayout.db`)（`ted --verify` 另需本机 TED 运行时与 Calibre） | `reproduce --oa`、`deliver --oa`、`characterize`、`capture`、`ted --verify`、`test` |
| 完整实机验收门禁 | 上述 + `vlink` + `Xvfb` + Mentor/Siemens Calibre (`calibre` DRC/LVS/xRC) 及有效许可 | `gate`、`tools/accept-pdk.sh`、`qa --run`、`calibre --verify` |

## 3. 从零开发一套新 PDK 的完整步骤

以下演示如何在项目根目录从零开发一套名为 `demo` 的自定义 PDK。

### 步骤 1：初始化双管基线（`init`）

```bash
python3 -m sdk init demo
```

该命令会：
1. 创建 `pdks/demo/requests/00-base.json`（复制 `mini` 的双管 SVT 基线，包含基础七层 `OD/PO/CT/M1/NW/NP/PP`、SVT `nch`/`pch`、`tt` 角 BSIM4 定义与 18 条前段基础 DRC 规则）。
2. 自动从 `mini` 继承与 `00-base.json` 对应的基础说明与 SVG 到 `pdks/demo/manual/`（不会覆盖已有编辑）。

### 步骤 2：按数字顺序增量添加模块（`add` / `ensure`）

所有增量请求文件必须采用**递增数字前缀 + `.json`**（例如 `10-rpoly.json`、`20-mom.json`、`30-tech.json`、`40-schematic.json`），且**每份请求必须写明非空的 `goal` 和 `source`**。

1. **导入自定义请求（示例：添加 250 Ω/□ 多晶电阻与接触孔包围规则）**：

```json
{
  "goal": "添加 250 Ω/□ 多晶条形电阻与接触孔包围规则",
  "source": "原创测试工艺参数，用于流程验证",
  "layers": ["RES"],
  "resistors": {
    "rpoly": {"marker": "RES", "sheet": 250}
  },
  "rules": {
    "RES.W": ["width", "RES", 0.45],
    "M1.ENC.CT": ["enclosure", "M1", "CT", 0.08]
  }
}
```

保存为临时文件（例如 `/tmp/10-rpoly.json`）后导入，SDK 会在导入前校验 Schema 与规则边界，失败时不会写入：

```bash
python3 -m sdk add demo /tmp/10-rpoly.json
```

2. **使用内置命令补齐 MOM 电容（`ensure`）**：

```bash
python3 -m sdk ensure demo mom
```

若工艺尚未定义 `mom`，SDK 自动生成下一个数字前缀的 `*-mom.json`（添加 `M2`、`MOM`、`mom` 电容与 `M2.W` 规则）并继承对应手册素材；重复执行会跳过写入。附加 `--test` 会随后运行一次完整 `test`。

3. **启用 Technology 模块（制造网格、GDS 映射、布线层与标准 Via）**：

首次启用 `technology` 时，`display` 必须覆盖当前所有已声明图层，且每个 `[gds_layer, datatype]` 二元组必须全局唯一：

```json
{
  "goal": "定义制造网格、自定义 GDS 映射、双层布线与 VIA12",
  "source": "原创测试工艺技术定义",
  "layers": ["V1"],
  "rules": {
    "M2.S": ["spacing", "M2", 0.2],
    "V1.W": ["width", "V1", 0.2],
    "V1.S": ["spacing", "V1", 0.2],
    "M1.ENC.V1": ["enclosure", "M1", "V1", 0.1],
    "M2.ENC.V1": ["enclosure", "M2", "V1", 0.1]
  },
  "technology": {
    "dbu": 1000,
    "grid_um": 0.005,
    "display": {
      "OD": [10, 0],
      "PO": [20, 0],
      "CT": [30, 0],
      "M1": [40, 0],
      "NW": [50, 0],
      "RES": [60, 1],
      "M2": [70, 0],
      "MOM": [80, 1],
      "V1": [90, 0]
    },
    "routes": {
      "M1": {"direction": "horizontal", "spacing": "M1.S"},
      "M2": {"direction": "vertical", "spacing": "M2.S"}
    },
    "vias": {
      "VIA12": {"bottom": "M1", "cut": "V1", "top": "M2"}
    }
  }
}
```

4. **启用 Schematic 模块（符号、CDF 与停止视图）**：

```json
{
  "goal": "启用全部器件的 OA 原理图符号、CDF 与 spectre/auCdl/auLvs 停止视图",
  "source": "原创测试工艺原理图配置",
  "schematic": {"enabled": true}
}
```

依次通过 `python3 -m sdk add demo <file.json>` 导入上述两份请求。若需要快慢角或低/高阈值器件，可仿照 `python3 -m sdk reproduce mini` 展开目录中的 `30-corners.json`、`40-vt.json` 继续追加。

### 步骤 3：补齐模块手册与插图（`doc`）

每增加新的图层、器件、工艺角、DRC 规则或启用原理图符号，均需在 `pdks/demo/manual/` 下维护对应的 `.md` 与自包含 `.svg`（详见 [PDK 手册格式规范](pdk-manual.md)）。先检查缺项：

```bash
python3 -m sdk doc demo --check --json
```

`doc --check` 会校验：
- 每个必需条目（`overview`、`usage`、`pex`、`validation`、`layer/*`、`corner/*`、`model/*`、`symbol/*`、`pcell/*`、`drc/*`、`lvs/*`）是否存在且无 `TODO` / `TBD` / `FIXME` / `待补充` / `待填写` 占位词。
- 所有 SVG 是否无 `<!DOCTYPE`、含有效 `viewBox`、`<title>`、图形元素及匹配的 `data-id`。
- 每条 DRC SVG 是否携带与当前规则数组完全一致的 `data-rule` 属性，且图中文字包含 `{limit:g} µm` 限值。
- 数值与反泄漏自洽：`PO.W < 0.15 µm` 节点全文禁止残留 `180 nm`、非 `mini` 工艺禁止残留 `mini` / `sdk package` / `源码 ZIP 打包`、全文禁止重复句号 `。。`、`overview` 中 `VDD`/`PO.W`/制造网格、`layer/{CT,V1,V2,V3}` 精确方孔边长、MOS PCell 默认栅长 `l`、MOM `mom_fw` 与示例电容、以及非 TT 工艺角有效 `Vth` 偏移（相对 TT 存在偏移时不得显示 `+0 V`）均须与工艺定义严格一致。

补齐全部缺项后汇总生成 `pdks/demo/PDK.md`：

```bash
python3 -m sdk doc demo --check
python3 -m sdk doc demo
```

### 步骤 4：离线检查与预览生成物

在不启动任何 EDA 工具的情况下，先完成全部离线验证：

```bash
python3 -m sdk check demo                  # 校验请求 Schema 与规则边界计算
python3 -m sdk build demo                  # 生成预览文件到 ~/.ted/openpdk/.../builds/<hash>
python3 -m sdk consistency demo --missing  # 静态比对 SKILL、技术文件、CDF、视图与各角模型
python3 -m sdk audit demo --missing        # 汇总静态、手册、门禁证据与能力缺口
python3 -m sdk coverage demo --device rpoly --json
python3 -m sdk display demo                # 核对自动生成的 DRF、techDisplays.tf 与 preview.svg
python3 -m sdk calibre demo --top inv_svt  # 核对生成的 DRC/LVS/xRC SVRF
python3 -m sdk qa demo --list              # 列出 SDK 按当前工艺自动推导的 QA 测例计划
```

### 步骤 5：实机回归与完整门禁验收

配置好本地 EDA 环境后，按需执行表征、批处理回归与完整验收门禁：

```bash
# 1) 独立运行 27 °C 全器件全角 Spectre 表征（输出 CSV / SVG / JSON）
python3 -m sdk characterize demo

# 2) 批处理回归（Virtuoso OA 建库 + 固定结构 DRC/LVS/PEX + Spectre + GDS 往返 + OCEAN/SI）
#    通过后更新 verified/LATEST，不更新 ACCEPTED
python3 -m sdk test demo

# 3) 完整实机门禁（运行全部单元测试 + 静态与手册预检 + OA 器件库复建与重开 + Spectre QA
#    + vlink PCell 阵列三阶段编辑恢复与原理图导出 + Stream/KLayout + OCEAN/SI
#    + Calibre DRC/LVS/xRC + 连通图与跨库电流镜 + 器件表征 + QA 核验）
#    通过后同时更新 verified/LATEST 与 verified/ACCEPTED
tools/accept-pdk.sh demo
# 等价于：python3 -m sdk gate demo

# 4) 核对当前版本的实机验收状态
python3 -m sdk qa demo --missing
python3 -m sdk audit demo --missing
```

> [!NOTE]
> 对于自定义新工艺（七套内置库以外），`audit` 中的 `@pdk release` 会以 `gap`（`untested`）显式标注“此工艺尚未声明分发来源”，不会阻断 `gate` 或 `qa --missing` 通过；只有 `mini` 启用 MIT 源码包白名单分发校验。门禁详细判据见 [Virtuoso PDK 验收门禁](vlink-acceptance.md)。

### 步骤 6：导出可独立交付的运行库（`deliver`）

```bash
python3 -m sdk deliver demo --oa
```

命令会在 `~/.ted/openpdk/.../delivery/` 下导出自包含的 `demo/` 交付目录（包含 `oa/`、`ted/` 与 `qa/`），并自动另起 Virtuoso 进程通过 `oa/cds.lib` 的 `INCLUDE` 重开校验。同时可用 `python3 -m sdk ted demo --verify` 在真实 TED 运行时上执行全套实机验证。

## 4. 请求 Schema 完整参考

所有校验逻辑定义在 [sdk/spec.py](../sdk/spec.py) 与 [sdk/technology.py](../sdk/technology.py)。

| 字段 | 约束与格式 |
| --- | --- |
| `goal`、`source` | 每份请求必填的非空字符串；修改既有条目时应编辑原请求并更新依据 |
| `layers` | 字符串数组；合法标识符（`[A-Za-z][A-Za-z0-9_]{0,39}`）且**全大写**；前五层必须为 `["OD", "PO", "CT", "M1", "NW"]`，新增层顺次追加，总数 `<= 100`，顺序决定 OA 层号 |
| `mos` | 键名限定 `{"svt", "lvt", "hvt"}`（必含 `svt`）；值为 `{"marker": null 或唯一层名, "vto": 正数(V)}`；`svt` 的 `marker` 必须为 `null`，其余变体需独占标记层，且各角 `0 < vto + dv + offset < vdd` |
| `resistors` | 键名全小写；值为 `{"marker": 唯一层名, "sheet": 正数(Ω/□)}` |
| `capacitors` | 键名全小写；需已定义 `M2` 层；值为 `{"marker": 唯一层名且不为 M2, "edge_ff_um": 正数(fF/µm)}` |
| `rules` | 键名须匹配 SVRF 规则名且不区分大小写唯一；支持 7 类算子：`["width", 层, 限值]`、`["exact_width", 切孔层, 限值]`、`["spacing", 层, 限值]`、`["spacing2", 层A, 层B, 限值]`、`["enclosure", 外层, 内层, 限值]`、`["extension", 外层, 内层, 限值]` 及 `["disjoint", 层A, 层B]`；数值限值单位 µm 且 `>= 0.001` |
| `corners` | 键名全小写（必含 `tt`）；必含字段：`vdd`（仅支持 `0.9 / 1.1 / 1.2 / 1.8`，所有角须同供电）、`dv`（V）、`r`（方阻倍率 `> 0`）、`cg_p`（`0 < cg_p < 10000`，单位 pF/m）、`bsim4`；可选 `toxe_nm`（`0.5 ~ 10`，默认 `4.2`）、`dlc_nm`（`0 <= dlc_nm < 500 * PO.W`） |
| `corners.<c>.bsim4` | 必须同时包含 `"n"` 和 `"p"`；每极含 `offset`（`|offset| < 0.2`）、`params`（15 个精确字段：`u0`、`vsat`、`ua_nm`、`ub_e18`、`rdsw`、`lint_nm`、`voff`、`nfactor`、`eta0`、`dsub`、`pclm`、`pdiblc2`、`lvth0`、`delta`、`pvag`，其中 `0 <= lint_nm < 90` 且 `u0/vsat/nfactor/pclm/delta > 0`）与 `spectre.ion_uA`（含 `svt`/`lvt`/`hvt` 三个正数回归锚点） |
| `technology` | 启用时须同时包含 `dbu`（正整数）、`grid_um`（正数且 `grid_um * dbu` 为整数）、`display`（覆盖全部层、格式 `[gds, datatype]` 或兼容旧式 `[gds, datatype, "#rrggbb", fill]`、GDS 二元组全局唯一）、`routes`（层名顺序自下而上，含 `direction: horizontal|vertical` 与 `spacing`，金属宽度自动引用 `<层>.W` 规则）、`vias`（`bottom`/`cut`/`top`，引用 `<cut>.W`、`<cut>.S`、`<metal>.ENC.<cut>` 规则，且切孔中心在制造网格上、孔宽 + 2×包围 >= 金属宽） |
| `schematic` | 启用时固定为 `{"enabled": true}` |
| `testbench`（可选） | 供 `mini` / `mock*` 调整低电压或小栅长端到端基准：`{"ring_l_um": PO.W..0.2, "bias_V": ..., "cm_V": ...}`，满足 `0 < bias_V < cm_V < vdd` |
| `benchmarks`（可选） | 供 `mini` / `mock*` 的环振与 OTA 校验，按工艺角提供 `f5`、`f20`（GHz 且 `f5 > f20`）、`gain_dB`、`unity_MHz`、`idd_uA`、`vout_V` |

## 5. 从归档快照恢复历史版本

每次 `test` 或 `gate` 通过后，会在 `~/.ted/openpdk/<工作区哈希>/<库名>/verified/<revision>/` 保存：
- `generated/`（含完整合并配置 `manifest.json`，其中 `history` 保存每份原始请求内容）
- `sdk/`（该次通过时使用的 SDK Python 源码副本）
- `report.json`（及门禁模式下的 `preflight.json`、`coverage.json`、`qa-results.json`、`characterization/`、以及 `mini`/`mock*` 的 `ota5t.json`、`ring5.json` 与 `mini` 的 `source.zip`）

恢复某一历史版本时，可在独立目录中复制该快照的 `sdk/`，将 `generated/manifest.json` 的 `history` 逐文件写回 `pdks/<原库名>/requests/`，补齐手册素材后再执行 `python3 -m sdk test <原库名>` 或 `gate`。

## 6. 扩展 SDK 自身能力

当新需求超出当前内置的器件族（MOS / `rpoly` / `mom`）、7 类规则算子或测试电路时，需同步扩展 SDK 代码与单元测试。

### 6.1 SDK 模块架构

| 分层 | 核心模块 | 职责 |
| --- | --- | --- |
| 入口与状态 | [__main__.py](../sdk/__main__.py)、[query.py](../sdk/query.py)、[workspace.py](../sdk/workspace.py) | CLI 路由、参数解析、只读查询、本机状态目录与快照归档 |
| 规范与规则 | [spec.py](../sdk/spec.py)、[geom.py](../sdk/geom.py)、[rules.py](../sdk/rules.py)、[technology.py](../sdk/technology.py)、[display.py](../sdk/display.py) | 请求折合并校验、规则驱动几何单源真理、7 类 DRC 算子、技术库（含接触/衬底通孔与保护环 MPP）及 DRF 生成 |
| 版图与原理图生成 | [build.py](../sdk/build.py)、[pins.py](../sdk/pins.py)、[mom.py](../sdk/mom.py)、[schematic.py](../sdk/schematic.py) | OA PCell SKILL、测试结构、Symbol/CDF/停止视图、Spectre `.scs`/`.sp` |
| 网表、Stream 与 Calibre | [netlist.py](../sdk/netlist.py)、[stream.py](../sdk/stream.py)、[calibre.py](../sdk/calibre.py)、[calibre_check.py](../sdk/calibre_check.py) | OCEAN/SI 网表比对、strmout/strmin/KLayout GDS 往返、SVRF 生成与实机复验 |
| 连通性、仿真与表征 | [fixture.py](../sdk/fixture.py)、[connectivity.py](../sdk/connectivity.py)、[mirror.py](../sdk/mirror.py)、[characterize.py](../sdk/characterize.py)、[spectre.py](../sdk/spectre.py) | 反相器/无源仿真、命名实例连通图 LVS/分段 RC、跨库电流镜、27 °C 曲线表征 |
| 验收、QA、TED、文档与交付 | [regress.py](../sdk/regress.py)、[gate.py](../sdk/gate.py)、[consistency.py](../sdk/consistency.py)、[health.py](../sdk/health.py)、[manual.py](../sdk/manual.py)、[portal.py](../sdk/portal.py)、[capture.py](../sdk/capture.py)、[ted_pdk.py](../sdk/ted_pdk.py)、[qa.py](../sdk/qa.py)、[ota.py](../sdk/ota.py)、[ring.py](../sdk/ring.py)、[delivery.py](../sdk/delivery.py)、[example.py](../sdk/example.py)、[distribution.py](../sdk/distribution.py) | 批处理与 vlink 门禁、静态契约、体检覆盖率、同源 MD/Web/PDF 手册与 E2E 截图采集、TED TPDK 直出与实机验证、随库 QA、多格式独立导出与 MIT 源码分发 |

### 6.2 常见扩展检查清单

- **新增器件族**：
  1. [sdk/spec.py](../sdk/spec.py)：新增配置结构与合法性校验。
  2. [sdk/build.py](../sdk/build.py) 与 [sdk/schematic.py](../sdk/schematic.py)：实现 PCell 几何、端子、符号图形、CDF、停止视图与模型模板。
  3. [sdk/consistency.py](../sdk/consistency.py) 与 [sdk/gate.py](../sdk/gate.py)：补充 `definitions`、`expected_rectangles`、`expected_pins`、`cases` 改参样例及三阶段读回校验。
  4. [sdk/technology.py](../sdk/technology.py)（`placements`）、[sdk/netlist.py](../sdk/netlist.py)、[sdk/fixture.py](../sdk/fixture.py)、[sdk/regress.py](../sdk/regress.py)、[sdk/characterize.py](../sdk/characterize.py)：加入测试电路、网表校验、提取/仿真与表征。
  5. [sdk/calibre.py](../sdk/calibre.py) 与 [sdk/calibre_check.py](../sdk/calibre_check.py)：补充 SVRF 器件识别、属性比对及故障反例。
  6. [sdk/query.py](../sdk/query.py)、[sdk/manual.py](../sdk/manual.py)、[sdk/qa.py](../sdk/qa.py)：补充查询目录、手册元数据及 QA 测例展开。
- **新增 DRC 规则算子**：同步更新 [sdk/spec.py](../sdk/spec.py)、[sdk/rules.py](../sdk/rules.py)、[sdk/calibre.py](../sdk/calibre.py)、[sdk/calibre_check.py](../sdk/calibre_check.py)（`probes`）与 [sdk/qa.py](../sdk/qa.py)。
- **修改 `mini` 交付或源码清单**：若增删 `sdk/*.py`、`tests/test*.py` 或修改 `pdks/mini/` 中受审文件，须经来源与授权审核后同步更新 [pdks/mini/provenance.json](../pdks/mini/provenance.json) 及 [sdk/distribution.py](../sdk/distribution.py) 的 `POLICY_HASH`；修改 `pdks/mini/qa/e2e/ota5t/` 内受控输入后须同步更新 [sdk/ota.py](../sdk/ota.py) 的 `DIGEST`（详见 [源码分发与独立重建](distribution.md)）。
- **回归测试要求**：任何 SDK 修改后，至少运行全部单元测试与目标工艺门禁：

```bash
python3 -m unittest discover -s tests -v
tools/accept-pdk.sh mini
```

### 6.3 PDK 工程红线与避坑清单（永久防回归规范）

开发新工艺节点、调整规则缩放或扩展 PCell / Calibre / TED / E2E 流程时，必须逐项核对以下 7 条工程红线，避免重复历史上已定位并修复的典型缺陷：

1. **制造网格整除性与 SKILL `round()` / Python 取整对齐**
   - 切孔方边（`CT.W`、`V1.W`、`V2.W`、`V3.W`）必须满足 `w / (2 * grid)` 为整数，保证切孔中心与四角同时落在制造网格上。
   - 多指居中接触与对称间距（如 `sd_mid / 2`、`bar_w / 2`、器件外框偏移）须显式检查半格对齐；不得混用无舍入保护的浮点除法。
   - **SKILL vs Python 舍入差异**：Cadence SKILL 的 `round()` 在半格边界（`k + 0.5`）采用远离零（`ROUND_HALF_UP`）取整，而 Python 内置 `round()` 采用银行家舍入（round-half-to-even）。临界坐标（如接触孔起始位置、最小包围边界、通孔阵列居中）在 Python 单源几何（`sdk/geom.py`）与 SKILL 生成器中必须统一采用确定性规则（`ROUND_HALF_UP` 或向上 `ceil` 到安全网格），严禁因单格漂移造成 DRC 违例或 OA/Python 几何失配。

2. **符合代工厂物理规律的金属 W/S 与通孔包围缩放**
   - 工艺节点微缩时（180 nm → 130/90/65/40/28 nm），各层金属最小宽/距（`M1`–`M4`）与切孔尺寸（`CT`、`V1`–`V3`）须遵循单调缩放规律，且顶层/厚金属（如 `M4`、`V3`）尺寸须大于等于底层细金属。
   - 每个标准通孔必须严格满足单孔焊盘约束 `via_w + 2 * enc >= metal_w`（下层与上层均须检查），并保证 `mom_fw` 同时满足全部叠层金属宽/距与跨层通孔包围 `via_w + 2 * max(enc)`。
   - `standardViaDefs` 中的 `M1_NW` / `M1_SUB` 与 `NTAP_RING` / `PTAP_RING` 保护环模板须注意 OA 语义：`implant1` 包围 `layer1`（`OD`），`implant2` 包围 `layer2`（`M1`），须确保派生后的 `NW` 对 `OD` 实际包围量满足 `NW.ENC.OD`。

3. **OA 与 TED 布线方向及 TPDK 严格同源（Parity）**
   - `oa/techfile`（`routingDirections`、`minWidth`、`minSpacing`、`standardViaDefs`）与 `ted/` 下的 `<pdk>.yaml`、`drc.yaml`、`layers/*.yaml`、`guardring_types.yaml`、`virtuoso/route.json`、`cells/*.yaml` 必须从同一 `spec` 单源派生，禁止手写分叉。
   - 各金属层优先布线方向（例如 `M1` horizontal、`M2` vertical、`M3` horizontal、`M4` vertical）、GDS layer/datatype（含 `PO` 与 `M1`–`M4` 的 `drawing=0` / `pin=1` / `label=2`）及器件默认参数须同时通过 `python3 -m sdk ted <pdk> --check` 与 `--verify` 核验。
   - `health.runtime()` 会显式追踪 `ted.verify` 实机证据（与 `ted-verify.json` 摘要绑定），未运行 TED 实机验证时必须显式标记为 `gap`，绝不默许为通过。

4. **`rpoly` 子电路并联倍数 `m` 规则（严禁在 Spectre 子电路内二次除以 `m`）**
   - 在 Spectre 与 CDL 网表中，实例参数 `m` 是仿真器原生并联倍率（仿真器自动将子电路端口电流乘以 `m`、等效电阻缩小为 `1/m`）。
   - **严禁**在 `subckt rpoly` 内部电阻表达式中再次 `/ m`（否则 `m > 1` 时等效阻值会错误地二次缩放为 `R / m²`）；子电路内部只应按单支路几何 `R_unit = rsh * (l / w)` 建模，将并联缩放统一交由实例级 `m` 或无冲突自定义参数处理，并在 QA/表征中覆盖 `m > 1` 回归用例。

5. **Calibre DRC / LVS 盲区防护**
   - **零延伸（Zero-extension）盲区**：`PO.EXT.OD`、`OD.EXT.PO` 必须使用 `ENC gate g_PO < limit OPPOSITE` / `ENC gate g_OD < limit OPPOSITE`，并在探针中验证零延伸与单侧短缺必报错，避免 `gate` 与 `OD`/`PO` 共边时逃逸检查。
   - **栅上打孔（CT-on-gate）盲区**：DRC 必须区分有源区接触孔 `ct_od` 与多晶接触孔 `ct_po`，并显式拦截落在沟道 `gate = OD AND PO` 上方的接触孔。
   - **跨层通孔连通的 MOM 提取**：多层 MOM 电容的叠层母线必须经实际 `V1`/`V2`/`V3` 通孔阵列互联并在 LVS SVRF 中完整声明 `CONNECT` 关系，通过辅助探测层确保单层与任意多层子集均精确提取 `NFINGER`、`L_UM` 与 `NLAYER`。
   - **纯物理衬底/阱接触（Physical Body Taps）**：LVS 与 xRC **严禁**使用 `VIRTUAL CONNECT`、`250/0` 假衬底文字或 `Vtie` 虚拟体端电压源；必须通过 `NP`/`PP` 识别 `ntap`/`ptap` 并以 `SCONNECT ntap g_NW` / `SCONNECT ptap psub` 实现真实体端直流通路，且保留“删除 `PTAP` 必报 LVS 错”的反例回归。

6. **E2E 双后端（TED 优先 + OA 降级）与全链路零静默吞错规范**
   - **零静默吞错（Fail-Closed）**：仅在 `--backend auto` 且 `ted/` 目录缺失或本机无 TED 运行时时，才允许退化为同等规格 Virtuoso OA 版图后端；显式 `--backend ted` 或 TED 运行期任何失败（非零退出、缺少 GDS/端口）必须立即失败报错，严禁静默吞错回退。
   - **0-ERC 原理图**：`ota5`、`ring5` 原理图经 `schCheck` 必须零错误零警告（格点对齐、引脚方向与端口顺序准确、无悬空节点）。
   - **规范模拟/数字版图拓扑**：
     - `ota5`（模拟）：共扩散 ABBA 电流镜、2D 共质心差分对、外侧 Dummy、紧致 DRC 最小间距四边闭合保护环、全高左侧 `M3` `VDD` / 右侧 `M3` `VSS` 竖向电源轨与保证双通孔（`V1/V2 >= 2`）；端口标签直接落在既有金属上，无凸出方耳焊盘。
     - `ring5`（数字）：连续源漏共扩散五级反相器阵列、外侧 Dummy 与标准数字单元式上下实体 `NTAP`/`PTAP` 衬底接触条（不使用四边保护环）。
   - **全套 DRC / LVS / xRC / 前后仿 Spectre + PNG 元数据门禁**：`ota5` 与 `ring5` 均须通过全量 Calibre DRC、实体衬底 LVS、零 `Vtie` xRC 提取与 TT/FF/SS 前后仿验收；`sdk/capture.py` 导出波形 PNG 时须按实测结果写入标准 PNG `tEXt` 元数据（`opdk_sim=pre+post` 或 `opdk_sim=pre_only`），`sdk/manual.py::e2e_assets()` 严格按该元数据门控，未验证前绝不宣称“前后仿”。

7. **手册反泄漏、数值自洽与静态体检防吞错规范**
   - `sdk/manual.py::audit()` 强制拦截：非 `mini` 工艺残留 `\bmini\b` / `sdk package` / `源码 ZIP 打包`、`PO.W < 0.15 µm` 节点残留 `180 nm`、渲染全文出现 `。。`、`overview` 参数（`VDD`/`PO.W`/网格）与 `spec` 漂移、`layer/{CT,V1,V2,V3}` 方孔边长漂移、MOS PCell 默认 `l` 漂移、MOM `mom_fw` 与示例电容漂移、非 TT 工艺角有效 `Vth` 偏移误报 `+0 V`、以及过时对照项数（如 `四项反例`）。
   - `sdk/portal.py` 交互式计算器不得硬编码 `180 nm` 常量（如 `0.2` 栅长、`0.01` 步进、`27 个显示包` 或固定器件名 `rpoly`/`mom`），外框高度须计入 `Math.max(pad, po_ext_od)`，并与 `sdk/geom.py` 逐节点数值对齐。
   - `sdk/health.py::static()` 须保留未匹配手工错误兜底行（`@docs/other`），确保 `manual.audit()` 任何报错都不会被静默丢弃；`gate_inputs()` 绑定 `PDK.pdf` 及 `tools/illustrate_*.py`，`distribution.package()` 覆盖 `pdks/mini/oa/*` 顶层文件，杜绝旁路漂移。

## 7. SDK CLI 命令速查

可通过 `python3 -m sdk help`、`python3 -m sdk help <命令>` 或 `<命令> -h` 逐层查看帮助。

| 命令 | 作用 | 是否需要 EDA |
| --- | --- | --- |
| `paths <pdk>` | 打印该工艺的本机状态目录 | 否 |
| `init <pdk>` | 从 `mini` 的双管 SVT 基线新建增量开发库 | 否 |
| `add <pdk> <file.json>` | 导入递增数字前缀的 JSON 请求 | 否 |
| `ensure <pdk> mom [--test]` | 缺少时导入内置 MOM 电容请求，已有跳过 | 否（加 `--test` 需 EDA） |
| `check <pdk>` | 校验请求定义与规则边界 | 否 |
| `build <pdk>` | 生成预览产物到本机 `builds/` | 否 |
| `doc <pdk> [--check] [--json] [--pdf [PATH]] [--html PATH]` | 检查手册资料、SVG 与 E2E PNG，或同源汇总生成 `PDK.md`、`PDK.pdf` 及交互式 HTML | 否（`--pdf` 需 Chromium） |
| `serve <pdk> [--host IP] [--port N] [--no-browser]` | 启动本地 Web 服务器并打开浏览器查看同源交互式手册与 `/PDK.pdf` | 否 |
| `capture <pdk> [--out DIR] [--backend auto\|ted\|oa]` | 调用 Virtuoso/TED 与 Spectre 采集 OTA5 / Ring5 的真实原理图、版图与仿真波形截图 | 需 Virtuoso + Spectre（`ted` 另需 TED 运行时） |
| `ted <pdk> [--out DIR] [--check \| --verify] [--json]` | 免适配流程直接生成 `ted/` TPDK、离线校验摘要或运行真实 TED 实机验证 | 生成/`--check` 免 EDA；`--verify` 需 TED + Calibre + Spectre |
| `query <模块> <pdk> [词] [--exact] [--verified] [--json] [--corner 角]` | 只读查询 `symbol`/`pcell`/`model`/`drc`/`lvs`/`corner`/`layer`/`tech`/`all` | 否 |
| `display [<pdk> \| --layers ... \| --layermap ...] [--theme ...] [--overrides ...] [--out ...]` | 生成 `display.drf`、`techDisplays.tf`、`preview.svg`、`display.json` | 否 |
| `calibre <pdk> [--kind all\|drc\|lvs\|pex] [--top TOP] [--out DIR] [--verify RUN]` | 导出 Calibre SVRF，或对已有运行目录复验 | 导出免 EDA；`--verify` 需 Calibre + KLayout |
| `consistency <pdk> [--device DEV] [--missing] [--json]` | 静态核对器件声明与生成源码契约 | 否 |
| `audit <pdk> [--device DEV] [--missing] [--json]` | 汇总静态、手册、门禁证据与能力缺口 | 否 |
| `coverage <pdk> [--device DEV \| --gate \| --drc] [--missing] [--json]` | 按维度筛选查看覆盖与实机证据 | 否 |
| `qa <pdk> [--bundle DIR] [--list \| --run \| --missing] [--json]` | 查看随库 QA 计划、运行完整门禁或核对当前版本证据 | `--list`/`--missing` 免 EDA；`--run` 需完整 EDA |
| `reproduce <pdk> [--oa]` | 离线展开并逐字节核对紧凑示例；`--oa` 另编译 OA | `--oa` 需 Virtuoso |
| `deliver <pdk> [--oa]` | 导出独立可移动运行库目录；`--oa` 另编译并重开核验 OA | `--oa` 需 Virtuoso |
| `characterize <pdk>` | 27 °C 全器件全角 Spectre 曲线表征 | 需 Spectre |
| `test <pdk>` | 批处理 OA + 仿真 + Stream + 网表回归，更新 `LATEST` | 需 Virtuoso + Spectre + KLayout |
| `gate <pdk>` | 完整实机门禁（含单测、vlink、Calibre、电流镜、表征、QA），更新 `ACCEPTED` | 需完整 EDA + vlink + Calibre |
| `package <pdk> <dest.zip>` | 按 `provenance.json` 白名单打 `mini` MIT 源码包 | 否 |
| `install <zip> <dest>` | 校验归档完整性并解包到空目录 | 否 |
