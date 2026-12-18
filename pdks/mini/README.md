# mini 复建指南

mini 是一个可随 SDK 复现的合成平面 CMOS 示例。所有命令在含 `pdksdk/` 和 `pdks/mini/` 的项目根目录运行。无需旧工作区、其他工艺库或网络下载。EDA 工具和许可需在本机另行配置。

## BSIM4 电路回归

全部 MOS 使用 BSIM4 4.8.1（Level 54），1.2 V，27 °C。按电路目标调整阈值、迁移率、饱和速度、输出电导及等效栅重叠电容。低高阈值采用 ±80 mV 偏移。参数适用于本例偏置与几何附近的流程测试，未经硅片验证。

- [五级环振](qa/e2e/ring5/README.md) 在 TT 下每级 5 fF 约 1.208 GHz，20 fF 约 0.614 GHz。运行 `python3 pdks/mini/qa/e2e/ring5/verify.py`。
- [五管 OTA](qa/e2e/ota5t/README.md) 的 TT 前仿增益约 35.0 dB，单位增益频率约 8.01 MHz。电源电流约 5.70 µA。

复建时使用 pdk.json 内各角的 bsim4 和 cg_p 字段。benchmarks 记录本库电路检查目标，f5 和 f20 的单位为 GHz。自行改参后应先独立核对电路与器件，再决定是否更新回归目标。旧版 MOS 定义需先迁移。

## 交付内容

- [pdk.json](pdk.json) 保存有序的工艺模块和来源。顺序决定 OA 层号。不要按名字重新排序。
- [cds.lib](cds.lib) 注册同级 [mini](mini/) 器件库。库内有 tech.db、libInit.il、8 个器件的 data.dm 和 layout、symbol、spectre、auCdl、auLvs 视图。源码 ZIP 只带 libInit.il，需先编译。
- [techfile](techfile)、[mapfile](mapfile) 和 [display.drf](display.drf) 分别用于 OA 技术定义、Stream 图层映射和显示。只有一套金属堆叠。
- [skill/pcell](skill/pcell/)、[skill/cdf](skill/cdf/) 和 [skill/symbol](skill/symbol/) 按器件分文件。例如 MOM 的 [版图](skill/pcell/mom.il)、[CDF](skill/cdf/mom.il) 和 [符号](skill/symbol/mom.il) 由 [建库入口](skill/build.il) 载入。
- [models/spectre](models/spectre/) 的每个 .scs 文件需要同目录的 .sp。 支持 TT、SS、FF。
- [Calibre/drc/mini.drc](Calibre/drc/mini.drc)、[Calibre/lvs/mini.lvs](Calibre/lvs/mini.lvs) 和 [Calibre/rcx/mini.pex](Calibre/rcx/mini.pex) 是可执行的 SVRF。LVS 目录还提供 MOM 的 CDL 原语端口声明。
- [设计手册](PDK.md) 及 manual 下的 SVG 给出模型、器件、规则与验证范围。手册中 pdk 标记之间是各条目的说明原文。保留标记可使 SDK 无损还原各段。
- [qa/](qa/README.md) 随运行库和源码 ZIP 发布。用 `python3 pdks/mini/qa/run.py --list` 列出测例，去掉 `--list` 执行门禁，用 `python3 -m pdksdk qa mini --missing` 查缺项。移动运行库后在 qa 目录执行 `python3 run.py --sdk /path/to/openpdk`。
- [来源清单](provenance.json) 记录授权和输入摘要。许可见项目根目录的 LICENSE。

## 直接接入 Virtuoso

从独立设计目录启动 Virtuoso。把下面一行追加到设计目录的 cds.lib，换成实际绝对路径，确保只定义一次 mini。无需加载建库脚本。

```text
INCLUDE /path/to/openpdk/pdks/mini/cds.lib
```

打开 mini/nch/layout 后库内 libInit.il 自动加载同级 PDK 的显示配置。设计单元放到自己的库中。移动时整套目录一起复制。换用其他 OA 版本时优先在本机复建。运行 `python3 -m pdksdk deliver mini --oa` 生成一份可独立移动的运行库，取最后一行路径。省略 --oa 仅导出运行库源码。开发请求、日志和运行时生成的测试库留在本机工作区。交付源码由 pdk.json 和 SDK 模板生成，修改模板后要同步重新导出源码与编译库。

## Calibre 规则

交付规则默认顶层名为 TOP。对其他顶层执行 `python3 -m pdksdk calibre mini --top inv_svt`，使用打印路径下的 Calibre 目录。可用 `--kind drc`、`--kind lvs` 或 `--kind pex` 单独生成。在独立工作目录运行，每种检查使用新目录，避免复用旧数据库。下例中 RULES 指向 Calibre 目录的绝对路径，所有输入由用户自己的设计或 SDK 回归提供。

```bash
# DRC 目录放入 layout.gds
calibre -drc "$RULES/drc/mini.drc"

# LVS 目录放入带端口文字的 layout.gds 及 source.cdl
cp "$RULES/lvs/devices.cdl" .
calibre -lvs -hier -spice extracted.sp "$RULES/lvs/mini.lvs"

# xRC 目录放入带端口文字的 layout.gds，按顺序运行
calibre -xrc -phdb "$RULES/rcx/mini.pex"
calibre -xrc -pdb -rc "$RULES/rcx/mini.pex"
calibre -xrc -fmt -rc "$RULES/rcx/mini.pex"
```

DRC 查看 drc.summary 的违规数与 drc.results。LVS 查看 lvs.report 中的 CORRECT 和属性差异，不能只看退出码。source.cdl 应使用与顶层同名的 .SUBCKT，避免与 devices.cdl 重复定义 mom。xRC 输出 pex.report 和布局命名的 HSPICE 网表 pex.sp，保留其引用的附属文件。

mini 使用 M1、M2 的同层同号文字定义端口。MOS 以 NW 上的 vdd 和衬底区域 250/0 文字 vss 标识体网。mini 缺少实体体接触，规则对同名 vdd、vss 执行虚拟连接，可能掩盖电源开路。测试程序在 Stream 导出的副本上补充这些文字。用户版图需自行提供标注。电阻为直条，MOM 为本库的等间距单层插指结构，测量 l 和 m。xRC 只建模 M1、M2 方阻、对地面积电容和 V1 面积缩放电阻，地网为 VSS。未建模耦合、边缘场、接触孔电阻与工艺角变化。仅供流程验证，不用于制造签核。

单独复验时，运行 `python3 -m pdksdk calibre mini --verify "$RUN"`。RUN 为同一工艺定义下 test 或 gate 打印的 work 目录，应含 manifest.json、out.gds 和各测试单元的 .cdl。结果位于输出目录的 verification 下。完整 gate 自动执行这组检查。

## 显示配置

运行 `python3 -m pdksdk display mini`，在打印的本机目录中查看 preview.svg、display.json、display.drf 和 techDisplays.tf。默认生成结果应与 [图例](manual/display.svg)、display.drf 和 techfile 中的 techDisplays 段一致。最后一项是技术文件片段，单独编译时缺少图层定义。建库时逐项检查 12 个显示包。M1/pin 只在 OA 内使用，单独输入 mapfile 无法恢复该用途。

## 1. 无 EDA 的复建

使用 Python 3.9 或更高版本。以下命令可以在没有历史缓存的新工作区直接执行。每条命令都应退出 0。

```bash
set -eu
python3 -m pdksdk paths mini
python3 -m pdksdk check mini
python3 -m pdksdk consistency mini --missing
python3 -m pdksdk doc mini --check
python3 -m pdksdk reproduce mini
```

最后一条命令在新的本机目录还原开发输入，独立生成 运行库源码、qa 测例及手册并逐字节比较。成功时最后一行是 PASS 和完整路径，目录下有开发输入、手册和运行库源码。失败时先看报出的文件名。不要修改预期文件或重新签署来源清单来绕过差异。

## 2. 仅建立可用的 OA 器件库

在已配置 Virtuoso 的 Linux shell 中执行。实测环境为 IC6.1.8-64b.500.8。

```bash
command -v virtuoso
python3 -m pdksdk reproduce mini --oa
```

命令再次从空目录复建，在输出的 OA 目录内读取 cds.lib 并以无图形模式加载 skill/build.il，编译技术库并核对 8 个 layout 和 32 个 symbol 及停止视图。进入输出中 `OA` 后面的目录再启动 Virtuoso，打开器件库时自动加载显示配置。已有设计工作区可在自己的 cds.lib 中 INCLUDE 该目录下的 cds.lib，避免重复定义 mini。不要在工程源目录或已有库中直接加载建库文件。单独器件库不含测试单元。

## 3. 完整复验

门禁需要 vlink、Cadence 和 Calibre DRC、LVS、xRC 的可执行程序与许可。实测 Spectre 19.1、KLayout Python 0.30.2、vlink 0.1.176。先检查命令和许可，确保 HOME 可写，预留独立工作空间。

```bash
set -eu
for cmd in virtuoso cds_root vlink Xvfb ocean si spectre strmout strmin
do
    command -v "$cmd"
done
python3 -c 'import klayout.db'
tools/accept-pdk.sh mini
python3 -m pdksdk audit mini --missing
state=$(python3 -m pdksdk paths mini)
rev=$(cat "$state/verified/ACCEPTED")
test -s "$state/verified/$rev/report.json"
echo "$state/verified/$rev"
```

门禁包含 SDK 单测、源码包安装重建、器件库核验和带测试单元的 vlink 回归。预期覆盖 8 种器件、3 个工艺角、14 条 DRC 规则、10 个测试电路和独立电流镜。audit 应显示已匹配、无失败、无未测。以本轮退出状态为准。工具缺失时只说明已完成哪一级。失败后查看 work 行的路径及 report.json、unittest.log、rebuild.log、bridge 或 oa.log。不要用旧的 ACCEPTED 代替成功。

## 4. 构建顺序和维护

1. 用 base 定义 OD、PO、CT、M1、NW，SVT 双管和 TT 角。resistor 增加 RES 和 rpoly，enclosure 增加接触孔包围。
2. corners 扩展 FF、SS，vt 引入 LVT 和 HVT，mom 增加 M2 与 MOM 插指电容。
3. technology 增加 V1、图层用途、布线、Via 和 GDS 映射。schematic 启用符号、CDF 与停止视图。
4. SDK 校验模块依赖，生成技术文件、PCell、符号和角模型。测试电路、实例化脚本、仿真输入和报告只在本机生成。手册按条目说明、参数表及 SVG 汇总。
5. 需要逐步开发时，使用 reproduce 输出目录中的独立请求作为参照。对新工艺先执行 `python3 -m pdksdk init demo`，再按顺序 add 所需模块，跳过已有的 00-base.json。新工艺应独立维护说明和授权。

`paths mini` 输出 `~/.ted/openpdk/<工作区标识>/mini` 的绝对路径。标识按项目实际路径计算。build 的预览放 builds，运行及展开的开发材料放 runs，验收快照、表征和源码包放 verified。更换工作区后需要重新验收。目录可长期留在本机，不需要随项目复制。
