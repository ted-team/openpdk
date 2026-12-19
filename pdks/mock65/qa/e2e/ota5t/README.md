# mock65_ota / ota5

从此目录执行 `python3 verify.py`（支持 `--backend auto|ted|oa`）。独立交付树先将 OPENPDK_SDK 指向同版 SDK 根目录。核对 [原理图](schematic.svg)、[版图](layout.svg) 和 [引脚顺序](ota5.sp)。图示沿用同拓扑的 mini 测例，实机按本工艺尺寸重新生成独立 OA 库和 GDS。

晶体管尺寸（全角饱和）：L=0.42 µm，差分对 M1/M2 W=4.8 µm（8×0.6 µm），电流镜 M3/M4 W=3.6 µm（4×0.9 µm），尾源 M5 W=3.6 µm（8×0.45 µm）。

1.2 V 供电，输入共模 0.84 V，尾管偏置 0.57 V，1 pF 负载，27 °C。门禁要求 TT、SS、FF 前后仿满足 [cases.csv](cases.csv)。在工作目录查看 verification.json、layout.gds、ota5.pex.sp 及报告。采用实体 `NTAP`/`PTAP` 衬底接触，xRC 直接提取含实体体端直流通路的寄生网表，无虚拟体端电压源。结果用于流程回归，不代表真实运放增益、相位裕量或制造签核。
