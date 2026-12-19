# mock40 · 1.1 V 平面 CMOS

[工艺手册](PDK.md) · [OA 器件库](oa/mock40/) · [TED TPDK](ted/) · [模型](oa/models/) · [随库验收](qa/README.md) · [五管运放](qa/e2e/ota5t/README.md)

本节点采用 [MIT 许可](../../LICENSE)，再分发时请保留版权及许可声明。几何采用项目自有结构，模型采用独立参数化的 BSIM4 4.8.1。参考工艺只用于本机仿真对照，运行本库无需访问该工艺。不得用于流片或将参数当成任何厂商的设计规则。

在设计目录的 cds.lib 中添加 `INCLUDE /path/to/openpdk/pdks/mock40/oa/cds.lib`，用 Virtuoso 打开 mock40。配置本机 basic 库。原理图选择 nch、pch 或其 _lvt / _hvt 变体，电阻 rpoly、电容 mom。MOS 四端顺序 D G S B，默认 W/L=1/0.04 µm，最小栅长 0.04 µm。原理图与版图统一采用带单位字符串参数并由 `oa/skill/callbacks.il` 自动对齐网格（0.005 µm）；MOS PCell 按单指宽自动排布多颗源漏 CT 并内置注入层，衬底与阱通过 `M1_SUB`/`M1_NW` 标准通孔或 `PTAP_RING`/`NTAP_RING` 保护环物理连接。

从 SDK 根目录执行以下命令。

```bash
python3 -m sdk reproduce mock40
python3 -m sdk ted mock40 --verify
python3 -m sdk deliver mock40 --oa
python3 -m sdk query model mock40 nch --exact
python3 pdks/mock40/qa/run.py --list
python3 pdks/mock40/qa/run.py
python3 -m sdk qa mock40 --missing
```

纯文本复建无需 EDA。OA 复建需要本机 Cadence 环境。完整门禁还需 vlink、Spectre、OCEAN、SI、Stream、KLayout Python 和 Calibre DRC/LVS/xRC。结果用 `python3 -m sdk paths mock40` 定位。本节点随仓库分发，验收时校验来源清单和定义摘要并独立复建。

## 性能对照

以本机 40 nm ULP 工艺 SVT 为参照，Spectre，27 °C，VDD=1.1 V。五管 OTA 输入对及尾管 W/L=2/0.4 µm，镜像负载 4/0.4 µm，输入共模 0.78 V，尾栅偏置 0.52 V，输出负载 1 pF。五级[反相器环振](qa/e2e/ring5/README.md)各级 Wn/Wp=1/2 µm，L=0.04 µm。

表中为简化库仿真值，括号内为相对参考的偏差。输出电压和增益给出差值，其余按 (简化值/参考值 − 1) 计算。OTA 和每级 5、20 fF 环振参与拟合，10 fF 用于独立负载插值检查。回归目标取简化库自身仿真结果。

| 角 | Vout V (ΔmV) | Idd µA | 增益 dB (ΔdB) | 单位增益频率 MHz | 5 fF GHz | 10 fF GHz | 20 fF GHz |
|---|---:|---:|---:|---:|---:|---:|---:|
| TT | 0.58293 (-0.128) | 13.817 (-0.007%) | 22.765 (+0.015) | 16.151 (-0.065%) | 5.9182 (-0.108%) | 3.6495 (-0.067%) | 2.0656 (-0.058%) |
| SS | 0.58372 (-0.171) | 8.898 (+0.019%) | 23.184 (+0.023) | 11.774 (-0.161%) | 5.0143 (-0.353%) | 3.0888 (-0.038%) | 1.7469 (+0.169%) |
| FF | 0.58392 (-0.154) | 20.31 (-0.022%) | 22.239 (+0.012) | 21.034 (-0.052%) | 7.0052 (-0.052%) | 4.3388 (-0.024%) | 2.4634 (-0.032%) |

仅 SVT 在以上工作点做过对标。LVT/HVT 为阈值偏移示例。四层金属互连（M1–M4）、17 层 / 44 条按比例缩放规则与合成 RC 寄生模型，未校准到参考工艺。其它尺寸、温度、电压、噪声、失配和可靠性需要另行验证。

## Calibre 规则

[DRC](oa/Calibre/drc/mock40.drc)、[LVS](oa/Calibre/lvs/mock40.lvs)、[xRC](oa/Calibre/rcx/mock40.pex) 均为项目生成的 SVRF。工作目录内提供 layout.gds、source.cdl 与 devices.cdl，将 TOP 设为实际顶层。推荐直接执行 `python3 pdks/mock40/qa/e2e/ota5t/verify.py`，生成标注后的 GDS、检查报告和后仿网表。LVS 采用 `NP`/`PP` 与 `SCONNECT ntap g_NW`/`ptap psub` 实体衬底连接（无 `VIRTUAL CONNECT`），端口文字经 `mapfile` 原生导出，xRC 直接提取含实体体端直流通路的寄生网表（无 `Vtie`）。
