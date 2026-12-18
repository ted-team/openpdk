# mock180_ota / ota5

从此目录执行 `python3 verify.py`。独立交付树先将 OPENPDK_SDK 指向同版 SDK 根目录。核对 [原理图](schematic.svg)、[版图](layout.svg) 和 [引脚顺序](ota5.sp)。图示沿用同几何的 mini 测例，实机重新生成独立 OA 库和 GDS。

1.8 V 供电，输入共模 1.05 V，尾管偏置 0.65 V，1 pF 负载，27 °C。门禁要求 TT、SS、FF 前后仿满足 [cases.csv](cases.csv)。在工作目录查看 verification.json、layout.gds、ota5.pex.sp 及报告。xRC 仅覆盖互连，在仿真副本显式补接虚拟体端。结果用于流程回归，不代表真实运放增益、相位裕量或制造签核。
