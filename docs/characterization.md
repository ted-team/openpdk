# 器件表征

表征由 [sdk/characterize.py](../sdk/characterize.py) 执行，支持 `mini` 及任意 SDK 工艺。按器件与工艺角启动 Spectre，使用同目录的 .scs 和 .sp，在 27 °C 读取 PSF ASCII 数据。

## 查看结果

在本次运行目录下打开 `characterization/summary.json`。第一层按器件名索引，第二层按工艺角索引。每条记录的 `points` 是测量点数，`csv` 和 `svg` 是相对运行目录的路径。图中各曲线对应不同工艺角。

| 文件 | 内容 |
| --- | --- |
| `characterization/curves.json` | 所有采样点，依次按器件、工艺角、曲线名索引 |
| `characterization/nch/tt/idvg.csv` | TT 下 nch 各栅压的电流、小信号参数和比值 |
| `characterization/nch/idvg_gm_id_per_V.svg` | 各角的 gm/Id 随栅压变化 |
| `characterization/rpoly/resistance_resistance_ohm.svg` | 定宽、不同长度的阻值 |
| `characterization/mom/cap_l4_cap_fF.svg` | 指长 4 µm 时电容随总指数量变化 |

默认 mini 的 6 种 MOS 各测 2 × 49 点，rpoly 测 5 点，MOM 测 12 点。三个角合计 1,815 点，产生 48 份 CSV 和 22 幅 SVG。局部复现可进入本机运行目录中某一器件、某一角的目录，执行 `spectre test.scs -format psfascii`。原始激励、模型副本和模拟器日志仅供本地排查。失效时须依据本次命令退出码和报告判断，部分曲线文件可能已写入。

## 判据

**MOS** 固定 W = 1 µm，栅长 L 取自工艺规则 `PO.W` 的最小值（例如 `mini` / `mock180` 为 0.18 µm，`mock65` 为 0.06 µm，`mock28` 为 0.028 µm），源体短接至零电位。NMOS 加正偏压，PMOS 加负偏压，输出统一使用电压、电流幅值。Id–Vg 固定 |Vds| = vdd，Id–Vd 固定 |Vgs| = vdd；扫描从 0 到 vdd（由工艺角 `vdd` 决定，支持 0.9 / 1.1 / 1.2 / 1.8 V），步进 25 mV，单条曲线采样 `1 + round(vdd * 40)` 点（1.2 V 为 49 点）。记录漏极电源支路电流以及 Spectre 的 gm 和 gds，取导通端点作为 Ion。阈值字段 `vth_model_abs_V` 来源于模型定义。

门禁检查电流、gm 和 gds 非负（容差 -1e-10）及曲线单调性。在 `min(0.9, 0.75 * vdd)` 至 `1.6 V` 范围内且存在相邻点的采样处（不含端点），用中心差分复核导数，相对容差 12%，绝对容差 0.2 µS。Ion 与本库 BSIM4 回归基准（`bsim4.{n,p}.spectre.ion_uA`）比较。

当 Id 大于 1 nA 且 gm 为正时输出 gm/Id。仅在 gm 与 gds 均为正时输出本征增益 gm/gds。其余点在 JSON 中记为 null，在 CSV 中留空。截止区残余电流受结漏电与数值电导影响，不能解释为真实器件的 Ioff。

**rpoly** 加 1 V 直流，宽 1 µm，长度取 1、2、4、6、8 µm。由 1 V 除以实测电流求阻值，与方阻 × 角系数 × L/W 比较。

**MOM** 加 1 MHz、1 V 交流，指长取 2、4、6 µm，总指数量取 2、4、5、8。由支路电流虚部除以角频率与激励电压求电容。参考值为 (m − 1)(l − 0.4) × 单位长度边缘电容。当前各角共用同一系数，因此曲线重合。

**误差** Ion 和无源测量相对容差为 1e-5。采样数量不符、数据非有限值、测量偏差超限或模拟器未输出数据均终止执行。此基准未覆盖温度扫描、失配、噪声、C–V 或实测数据校准。

## 单独验证实现

从项目根目录执行下列命令。安装 Spectre 后会同时运行全部曲线及三组模型故障注入，分别修改 MOS 迁移率、方阻和电容指数量公式。没有 Spectre 时单测会明确跳过实机部分，直接运行表征仍需模拟器。

```bash
python3 -m unittest discover -s tests -p test_characterize.py -v
```
