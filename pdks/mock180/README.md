# mock180 · 1.8 V 平面 CMOS

[工艺手册](PDK.md) · [OA 器件库](oa/mock180/) · [TED TPDK](ted/) · [模型](oa/models/) · [随库验收](qa/README.md) · [五管运放](qa/e2e/ota5t/README.md)

本节点采用 [MIT 许可](../../LICENSE)，再分发时请保留版权及许可声明。几何采用项目自有结构，模型采用独立参数化的 BSIM4 4.8.1。参考工艺只用于本机仿真对照，运行本库无需访问该工艺。不得用于流片或将参数当成任何厂商的设计规则。

在设计目录的 cds.lib 中添加 `INCLUDE /path/to/openpdk/pdks/mock180/oa/cds.lib`，用 Virtuoso 打开 mock180。配置本机 basic 库。原理图选择 nch、pch 或其 _lvt / _hvt 变体，电阻 rpoly、电容 mom。MOS 四端顺序 D G S B，默认 W/L=1/0.2 µm，最小栅长 0.18 µm。原理图与版图统一采用带单位字符串参数并由 `oa/skill/callbacks.il` 自动对齐网格（0.005 µm）；MOS PCell 按单指宽自动排布多颗源漏 CT 并内置注入层，衬底与阱通过 `M1_SUB`/`M1_NW` 标准通孔或 `PTAP_RING`/`NTAP_RING` 保护环物理连接。

从 SDK 根目录执行以下命令。

```bash
python3 -m sdk reproduce mock180
python3 -m sdk ted mock180 --verify
python3 -m sdk deliver mock180 --oa
python3 -m sdk query model mock180 nch --exact
python3 pdks/mock180/qa/run.py --list
python3 pdks/mock180/qa/run.py
python3 -m sdk qa mock180 --missing
```

纯文本复建无需 EDA。OA 复建需要本机 Cadence 环境。完整门禁还需 vlink、Spectre、OCEAN、SI、Stream、KLayout Python 和 Calibre DRC/LVS/xRC。结果用 `python3 -m sdk paths mock180` 定位。本节点随仓库分发，验收时校验来源清单和定义摘要并独立复建。

## 性能对照

使用 [Spectre](oa/models/spectre/tt.scs) 的 BSIM4 模型。Spectre 保留同名 .sp。模型角 tt、ss、ff，不可混用多个角。三角均在 27 °C、VBS=0 下以本机 180 nm 核心标准阈值器件的 Spectre 仿真作对照。单管拟合使用 W/L 为 1/0.18、2/0.4、3/1 µm 的三种尺寸，同时约束五管 OTA 和环振性能。留出集为 1/0.2、4/0.4、2/0.6、1/0.36、5/0.18 µm。这些尺寸的单管曲线未进入拟合目标，部分尺寸也用于电路校准。下表为留出集绝对相对误差的平均值和最大值。

| 指标 | 样本数 | Spectre 均值 / 最大 |
|---|---:|---:|
| 强反型 Id | 3690 | 3.31% / 16.60% |
| Ion | 30 | 2.58% / 8.88% |
| gm | 1200 | 3.41% / 16.61% |
| 输出电导区间斜率 | 1230 | 9.60% / 41.88% |
| 栅压 0.5 V 的 Id | 30 | 9.98% / 20.65% |

电压取绝对值，PMOS 对应反极性。Id 覆盖 VDS=0.05、0.9、1.8 V，VGS=0.8 至 1.8 V，每步 25 mV。Ion 取 VGS=VDS=1.8 V。gm 在 VDS=1.8 V、VGS=0.8 至 1.775 V 用相邻点中心差分。输出电导取 VDS=0.9 至 1.8 V 的割线斜率，不能代替单个工作点的 gds。0.5 V 栅压项固定 VDS=1.8 V。未对深亚阈值漏电作保证。

另测 W/L 为 1.5/0.25、3/0.5、8/0.8 µm 的三种尺寸。强反型 Id 共 2214 点，平均误差 2.75%，最大 13.45%。Ion 平均误差 2.80%，gm 平均误差 2.89%。输出电导区间斜率平均误差 8.61%，最大 31.85%。输出电导和弱反型电流仍可能有较大误差。

### 五管 OTA 和五级环振

在同一 Spectre 环境用相同网表、尺寸、偏置及负载与本地参考工艺作原理图级对照。温度 27 °C，电源 1.8 V。下表记录本库数值及相对参考工艺的偏差。电路参与校准，不能据此推断任意设计的误差。运行随库 QA 仅需本库模型，使用 Spectre 检查合成基准。

[五管 OTA](qa/e2e/ota5t/README.md) 输入共模 1.05 V，尾管栅压 0.65 V，负载 1 pF。差分交流激励 1 V，增益取 10 Hz，单位增益频率取 0 dB 下降交点。

| 角 | 静态电流 µA | 输出偏差 mV | 增益 dB | 单位增益频率 MHz |
|---|---:|---:|---:|---:|
| TT | 20.009 (+0.90%) | +4.36 | 35.417 (-0.017) | 20.038 (+0.82%) |
| SS | 12.665 (+0.54%) | +0.64 | 36.834 (-0.012) | 14.177 (+0.96%) |
| FF | 29.721 (+1.29%) | +6.94 | 34.126 (-0.020) | 26.703 (+0.36%) |

[五级反相器环振](qa/e2e/ring5/README.md) 每级 NMOS 和 PMOS 宽度分别为 1 和 2 µm，栅长 0.2 µm。测量最后 8 个周期。调节沟道调制、迁移率、饱和速度及 CGSO、CGDO 等效参数。运行 `python3 pdks/mock180/qa/e2e/ring5/verify.py`。

| 角 | 5 fF/级 GHz | 20 fF/级 GHz |
|---|---:|---:|
| TT | 2.1474 (+0.13%) | 1.0921 (-0.07%) |
| SS | 1.8475 (+0.45%) | 0.9305 (-0.49%) |
| FF | 2.4986 (-0.16%) | 1.2831 (+0.43%) |

## 适用范围

标准阈值器件之外，LVT/HVT 是人为设定的 ±80 mV 变体。MOM、电阻、层结构、接触、布线和 RC 采用项目原创的合成教学参数。器件仅提供 W、L，不按版图提取结面积和周长。未校准温度、噪声、失配、射频、结电容、其他负载与尺寸的速度和良率，不提供 3.3 V IO。采用 17 层 / 4 层金属（M1–M4）与 44 条按比例缩放规则，支持真实实体衬底与阱接触。

## Calibre 规则

[DRC](oa/Calibre/drc/mock180.drc)、[LVS](oa/Calibre/lvs/mock180.lvs)、[xRC](oa/Calibre/rcx/mock180.pex) 均为项目生成的 SVRF。工作目录内提供 layout.gds、source.cdl 与 devices.cdl，将 TOP 设为实际顶层。推荐直接执行 `python3 pdks/mock180/qa/e2e/ota5t/verify.py`，生成标注后的 GDS、检查报告和后仿网表。LVS 采用 `NP`/`PP` 与 `SCONNECT ntap g_NW`/`ptap psub` 实体衬底连接（无 `VIRTUAL CONNECT`），端口文字经 `mapfile` 原生导出，xRC 直接提取含实体体端直流通路的寄生网表（无 `Vtie`）。
