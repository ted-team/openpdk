# 五级反相器环振

在本目录运行 `python3 verify.py` 可执行完整前仿与物理验证（OA 原理图零 ERC、TED/OA 版图、Calibre DRC 零违例、Calibre LVS `CORRECT`、Calibre xRC 7 网表寄生提取与实体衬底直流通路核验、4 项反例门禁及 5/20 fF/级三工艺角后仿）。可加 `--backend ted|oa` 指定版图后端（禁用静默回退），`--work <dir>` 保留中间版图与网表，`--output results.json` 输出 JSON，`--pre-only` 仅运行原理图前仿。

电源 0.9 V，27 °C，SVT，NMOS 和 PMOS 宽度分别为 0.8 和 0.96 µm（nf=2），栅长 0.03 µm。每级驱动下一级并额外挂接 5 或 20 fF（前仿与后仿同口径逐级加载）。32 ns 瞬态，按半电源交点插值，取最后 8 个完整周期平均；单级平均延迟为 1/(10f)。版图采用顶部 NTAP（VDD）与底部 PTAP（VSS）连续实体衬底接触，无虚拟体端电压源。

[门禁](cases.csv) 按 [本库基准](targets.json) 检查频率与波形质量，并校验角/负载排序、物理 DRC/LVS/xRC 与前后仿频降一致性。
