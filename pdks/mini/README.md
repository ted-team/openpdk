# mini 复建指南

mini 是可随 SDK 复现的 180 nm 级开源平面 CMOS PDK 示例：包含 17 个图层（含 `NP`/`PP` 注入与四层金属 `M1`–`M4` + `V1`–`V3`）、44 条自洽 DRC 规则、多指多孔 MOS / 多孔多晶硅电阻 / 可配置多层 MOM 电容 PCell、标准接触/衬底/金属通孔（`M1_OD`/`M1_PO`/`M1_NW`/`M1_SUB`/`VIA12`/`VIA23`/`VIA34`）与保护环模板（`NTAP_RING`/`PTAP_RING`）、CDF 交互回调（Layout XL 就绪）以及无 `VIRTUAL CONNECT` / 无 `Vtie` 的实体衬底 Calibre LVS/xRC。

所有命令在含 `sdk/` 和 `pdks/mini/` 的项目根目录运行。无需旧工作区、其他工艺库或网络下载。EDA 工具和许可需在本机另行配置。

## BSIM4 电路回归

全部 MOS 使用 BSIM4 4.8.1（Level 54），1.2 V，27 °C。按电路目标调整阈值、迁移率、饱和速度、输出电导及等效栅重叠电容。低高阈值采用 ±80 mV 偏移。参数适用于本例偏置与几何附近的流程测试，未经硅片验证。

- [五级环振](qa/e2e/ring5/README.md) 在 TT 下每级 5 fF 约 1.208 GHz，20 fF 约 0.614 GHz。运行 `python3 pdks/mini/qa/e2e/ring5/verify.py`。
- [五管 OTA](qa/e2e/ota5t/README.md) 采用共扩散 ABBA 电流镜、二维共质心差分对、外侧 Dummy 与四边闭合标准 M1 保护环（默认 TED 生成，无 `ted/` 时退化为同等规格 Virtuoso OA 绘制）；TT 前仿增益约 35.0 dB，单位增益频率约 8.01 MHz，电源电流约 5.70 µA；44 条 DRC 零违规，LVS `CORRECT`，无 `Vtie` 物理体端 xRC 后仿静态偏移仅 +0.1 mV。

复建时使用 `pdk.json` 内各角的 `bsim4` 和 `cg_p` 字段。`benchmarks` 记录本库电路检查目标，`f5` 和 `f20` 的单位为 GHz。自行改参后应先独立核对电路与器件，再决定是否更新回归目标。

## 交付内容

- [pdk.json](pdk.json) 保存有序的工艺模块和来源。顺序决定 OA 层号。不要按名字重新排序。
- [oa/cds.lib](oa/cds.lib) 注册同级 [oa/mini](oa/mini/) 器件库。库内有 `tech.db`、`libInit.il`、8 个器件的 `data.dm` 和 `layout`、`symbol`、`spectre`、`auCdl`、`auLvs` 视图。源码 ZIP 只带 `libInit.il`，需先编译。
- [oa/techfile](oa/techfile)、[oa/mapfile](oa/mapfile) 和 [oa/display.drf](oa/display.drf) 分别用于 OA 技术定义（含 7 个标准通孔与 `NTAP_RING`/`PTAP_RING` 保护环模板）、Stream 图层映射（含 `PO` 与 `M1`–`M4` 的 `drawing`/`pin`/`label`）和显示资源（27 个显示包）。
- [oa/skill/pcell](oa/skill/pcell/)、[oa/skill/cdf](oa/skill/cdf/)、[oa/skill/symbol](oa/skill/symbol/) 按器件分文件，配合统一交互回调 [oa/skill/callbacks.il](oa/skill/callbacks.il) 由 [建库入口](oa/skill/build.il) 载入。
- [oa/models/spectre](oa/models/spectre/) 的每个 `.scs` 文件需要同目录的 `.sp`。支持 TT、SS、FF。
- [oa/Calibre/drc/mini.drc](oa/Calibre/drc/mini.drc)、[oa/Calibre/lvs/mini.lvs](oa/Calibre/lvs/mini.lvs) 和 [oa/Calibre/rcx/mini.pex](oa/Calibre/rcx/mini.pex) 是可执行的 SVRF。LVS 目录还提供 MOM 的 CDL 原语端口声明。
- [ted/](ted/) 为 SDK 直接生成的完整 TED TPDK（[mini.yaml](ted/mini.yaml)、[tpdk.json](ted/tpdk.json)、`layers/`、`cells/`、`models/`、`calibre/`、`foundry/`），免去耗时适配流程；支持 `python3 -m sdk ted mini --check`（离线审计）与 `python3 -m sdk ted mini --verify`（实机 GDS/DRC/LVS/OA PCell/Spectre 验证）。
- [设计手册（Markdown）](PDK.md)、[同源 PDF 手册](PDK.pdf) 及 `manual/` 下的 SVG 与 `manual/e2e/` 实机截图（OTA5 与 Ring5 的 Virtuoso 原理图、版图与 Spectre 波形）给出模型、器件、44 条规则与验证范围。运行 `python3 -m sdk serve mini` 可在浏览器中交互浏览，运行 `python3 -m sdk doc mini --pdf` 可同源重生成 PDF，运行 `python3 -m sdk capture mini` 可重新采集实机截图。手册中 `pdk` 标记之间是各条目的说明原文，保留标记可使 SDK 无损还原各段。
- [qa/](qa/README.md) 随运行库和源码 ZIP 发布。用 `python3 pdks/mini/qa/run.py --list` 列出测例，去掉 `--list` 执行门禁，用 `python3 -m sdk qa mini --missing` 查缺项。移动运行库后在 `qa` 目录执行 `python3 run.py --sdk /path/to/openpdk`。
- [来源清单](provenance.json) 记录授权和输入摘要。许可见项目根目录的 `LICENSE`。

## 直接接入 Virtuoso

从独立设计目录启动 Virtuoso。把下面一行追加到设计目录的 `cds.lib`，换成实际绝对路径，确保只定义一次 `mini`。无需加载建库脚本。

```text
INCLUDE /path/to/openpdk/pdks/mini/oa/cds.lib
```

打开 `mini` 器件时，库内 `oa/mini/libInit.il` 自动加载同级 `oa/display.drf` 与 `oa/skill/callbacks.il`（定义 `opdkMosCB`、`opdkResCB`、`opdkMomCB`）。在版图中使用 Create → Via 可直接放置 `M1_OD`/`M1_PO`/`M1_NW`/`M1_SUB`/`VIA12`/`VIA23`/`VIA34`，使用 Create → Multipart Path 可直接绘制 `NTAP_RING`/`PTAP_RING` 保护环。运行 `python3 -m sdk deliver mini --oa` 可导出包含 `oa/`、`ted/`、`qa/` 的独立完整运行库。

## Calibre 规则

交付规则默认顶层名为 `TOP`。对其他顶层执行 `python3 -m sdk calibre mini --top inv_svt`，使用打印路径下的 Calibre 目录。可用 `--kind drc`、`--kind lvs` 或 `--kind pex` 单独生成。在独立工作目录运行，每种检查使用新目录，避免复用旧数据库。

```bash
# DRC 目录放入 layout.gds
calibre -drc "$RULES/drc/mini.drc"

# LVS 目录放入由 mapfile 导出的 layout.gds 及 source.cdl
cp "$RULES/lvs/devices.cdl" .
calibre -lvs -hier -spice extracted.sp "$RULES/lvs/mini.lvs"

# xRC 目录放入由 mapfile 导出的 layout.gds，按顺序运行
calibre -xrc -phdb "$RULES/rcx/mini.pex"
calibre -xrc -pdb -rc "$RULES/rcx/mini.pex"
calibre -xrc -fmt -rc "$RULES/rcx/mini.pex"
```

DRC 覆盖全部 44 条几何规则（最小宽、精确方孔、间距、异层间距、包围、栅/有源区延伸及 `NP`/`PP` 互斥）。LVS 直接读取 `mapfile` 导出的 `M1`–`M4` 端口文字（`TEXTTYPE 2` 或 `0`），按 `NP`/`PP` 识别 `nsd`/`psd`/`ntap`/`ptap`，通过 `SCONNECT ntap g_NW` 与 `SCONNECT ptap psub` 实现真实实体衬底与阱连接（**无 `VIRTUAL CONNECT`**、无 `250/0` 假衬底文字），并开启 `LVS REDUCE PARALLEL MOS YES` 支持多指并联归并以及多层 MOM 的 `NFINGER`/`L_UM`/`NLAYER` 提取。xRC 建模 `M1`–`M4` 方阻、对地面积电容和 `V1`–`V3` 电阻，地网为 `VSS`，提取网表直接具备实体体端直流通路。

单独复验时，运行 `python3 -m sdk calibre mini --verify "$RUN"`。完整 `gate` 自动执行这组检查。

## 显示配置

运行 `python3 -m sdk display mini`，在打印的本机目录中查看 `preview.svg`、`display.json`、`display.drf` 和 `techDisplays.tf`。默认生成结果应与 [图例](manual/display.svg)、`display.drf` 和 `techfile` 中的 `techDisplays` 段一致。建库与复开时逐项检查全部 27 个显示包（17 层 `drawing` + `PO`/`M1`–`M4` 的 `pin` 与 `label`）。

## 1. 无 EDA 的复建

使用 Python 3.9 或更高版本。以下命令可以在没有历史缓存的新工作区直接执行。每条命令都应退出 0。

```bash
set -eu
python3 -m sdk paths mini
python3 -m sdk check mini
python3 -m sdk consistency mini --missing
python3 -m sdk doc mini --check
python3 -m sdk reproduce mini
```

最后一条命令在新的本机目录还原开发输入，独立生成运行库源码、`qa` 测例及手册并逐字节比较。成功时最后一行是 `PASS` 和完整路径。

## 2. 仅建立可用的 OA 器件库

在已配置 Virtuoso 的 Linux shell 中执行。实测环境为 IC6.1.8-64b.500.8。

```bash
command -v virtuoso
python3 -m sdk reproduce mini --oa
```

命令再次从空目录复建，在输出的 OA 目录内读取 `cds.lib` 并以无图形模式加载 `skill/build.il`，编译技术库并核对 8 个 `layout` 和 32 个 `symbol` 及停止视图。

## 3. 完整复验

门禁需要 `vlink`、Cadence 和 Calibre DRC、LVS、xRC 的可执行程序与许可。实测 Spectre 19.1、KLayout Python 0.30.2、Calibre 2023.2、vlink 0.1.176。

```bash
set -eu
for cmd in virtuoso cds_root vlink Xvfb ocean si spectre strmout strmin calibre
do
    command -v "$cmd"
done
python3 -c 'import klayout.db'
tools/accept-pdk.sh mini
python3 -m sdk audit mini --missing
state=$(python3 -m sdk paths mini)
rev=$(cat "$state/verified/ACCEPTED")
test -s "$state/verified/$rev/report.json"
echo "$state/verified/$rev"
```

门禁包含 SDK 单测、源码包安装重建、器件库核验和带测试单元的 vlink 回归，覆盖 8 种器件、3 个工艺角、44 条 DRC 规则、11 个测试电路、实体衬底 LVS/xRC、跨库多指电流镜、五级环振与物理衬底五管 OTA。

## 4. 构建顺序和维护

1. `00-base.json` 定义 `OD`/`PO`/`CT`/`M1`/`NW`/`NP`/`PP`、SVT 双管、TT 角与 18 条前段基础规则。
2. `10-resistor.json` 增加 `RES`、`rpoly` 与 `RES.W`/`RES.S.CT`；`20-enclosure.json` 定义 6 条接触/有源区/阱/注入包围规则。
3. `30-corners.json` 扩展 FF/SS 与电路基准，`40-vt.json` 引入 `LVT`/`HVT`，`50-mom.json` 增加 `M2`/`MOM` 电容。
4. `60-technology.json` 增加 `V1`/`M3`/`V2`/`M4`/`V3`、四层布线、7 个标准通孔、保护环模板与 `pin`/`label` GDS 映射；`70-schematic.json` 启用符号、CDF 回调与停止视图。

`paths mini` 输出 `~/.ted/openpdk/<工作区标识>/mini` 的绝对路径。标识按项目实际路径计算。`build` 的预览放 `builds`，运行及展开的开发材料放 `runs`，验收快照、表征和源码包放 `verified`。
