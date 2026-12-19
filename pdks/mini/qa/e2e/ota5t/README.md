# mini_ota / ota5

从此目录执行 `python3 verify.py`（默认 `--backend auto`：存在 `ted/` 目录且本机具备 TED 运行时则用 TED 生成版图，否则自动退化为纯 Virtuoso OA 绘制）。也可显式指定 `--backend ted`、`--backend oa` 或 `--saved`（直接验证随库预建的 `mini_ota`）。独立交付树请先将 `OPENPDK_SDK` 指向同版 SDK 根目录。

## 版图结构

两条后端均按真实模拟 IC 版图标准构建：

- **顶部 PMOS 电流镜（M3/M4，W=6 µm，4×1.5 µm，L=0.54 µm）**：ABBA 共质心、连续源漏共扩散（`D | M4a | M3a | M3b | M4b | D`）、双过孔 M2 总线；外侧 Dummy 栅朝上方贴近顶部 `NTAP` 保护环，有效器件栅朝下方面向中部差分对信号流向；四边闭合标准 M1 `NTAP` + 连续 `NW` 保护环。
- **中部 NMOS 差分输入对（M1/M2，W=8 µm，8×1.0 µm，L=0.54 µm）**：二维共质心对称结构（TED 路径使用 `DifferentialPair(type="type3")`；OA 退化路径使用双行共享 `tail` 扩散 + 镜像 M2/M3 交叉互连 + 独立外侧 Dummy），四边闭合标准 M1 `PTAP` 保护环。
- **底部 NMOS 尾电流源（M5，W=6 µm，8×0.75 µm，L=0.54 µm）**：8 指连续共扩散 + 外侧 Dummy + 双过孔 `tail` 互连，四边闭合标准 M1 `PTAP` 保护环。
- **供电、紧排与互联规范**：左右两侧贯穿全高的竖直 `M3` 电源轨分别提供 `VDD`（左）与 `VSS`（右），三个保护环按 DRC 最小安全间距紧密排布且保护环间无 M1 跨接桥，所有供电节点经双孔 `M1→V1→M2→V2→M3` 就近接入左右 `M3` 轨；全版图所有 `V1`/`V2` 均保证双孔及以上（零单孔过孔），所有端口直接以标签落在既有金属上，无外凸方块 Pin。

## 验收条件

1.2 V 供电，输入共模 0.85 V，尾管偏置 0.59 V，1 pF 负载，27 °C。验证涵盖 44 条 Calibre DRC（0 违规）、对标 5 管原理图的无虚拟连接 Calibre LVS（`CORRECT`）、Calibre xRC 8 网表对称寄生与零 `Vtie` 物理体端直流通路、TT/SS/FF 前后仿以及 5 项注入对照实验（见 [cases.csv](cases.csv)、[原理图](schematic.svg)、[版图](layout.svg) 与 [网表](ota5.sp)）。结果用于流程回归，不代表真实运放增益、相位裕量或制造签核。
