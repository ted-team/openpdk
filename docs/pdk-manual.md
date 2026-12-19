# PDK 手册格式规范 v1

每个 PDK 的手册以单一规范文档模型（`sdk/manual.py` 的 `document()`）为唯一内容源，同步产出三种形态：
1. **Markdown (`pdks/<库>/PDK.md`)**：版本控制友好，插图使用相对路径，分发时一并保留同级 `manual/` 目录。
2. **交互式 Web 文档 (`python3 -m sdk serve <库>`)**：由 `sdk/portal.py` 启动本地多线程 HTTP 服务并打开浏览器，提供全局即时检索、DRC 按算子/图层筛选、工艺角参数对照、MOS/rpoly/MOM 实时几何与电学计算器、全屏图例/截图缩放查看器及深浅色主题切换。
3. **同源矢量 PDF (`python3 -m sdk doc <库> --pdf`)**：通过无头 Chromium 对同一 HTML DOM 与 `@media print` 样式直接导出 A4 分页 PDF（`pdks/<库>/PDK.pdf`），与 `PDK.md` 及 Web 文档严格同源。

汇总器负责目录、编号、查询清单中的字段、来源索引及本机验收查询方法。设计者负责各项说明和图，禁止以汇总时生成的占位文字或空白图代替。

紧凑示例（含 `pdk.json` 的 `mini` 及各 `mock*`）把说明正文保存在 `PDK.md` 的 HTML 注释标记（`<!-- pdk:<key> --> ... <!-- /pdk -->`）之间，仅保留一套正文，下表中的逐项 Markdown 由 `python3 -m sdk reproduce <库>` 还原到本机工作区；编辑紧凑示例正文时保留成对的 `pdk` 标记和条目名。增量开发库（使用 `requests/*.json`）则将各条目 `.md` 与 `.svg` 直接存放在 `pdks/<库>/manual/` 目录下。

## 章节与责任

| 顺序 | 章节 | 开发时提交的内容，路径相对于 manual |
| --- | --- | --- |
| 1 | 工艺概览 | overview.md 说明工艺特点、适用范围、能力边界和单位 |
| 2 | 安装与使用 | usage.md 说明工具依赖、构建、库绑定和仿真入口 |
| 3 | 层定义 | layer/层名.md 说明物理用途，层号取自技术定义 |
| 4 | 模型与工艺角 | model/器件名.md 说明模型行为和调用示例，corner/角名.md 说明变化含义，参数取自对应角 |
| 5 | 原理图符号与参数化版图 | 启用 schematic 时需提供 symbol/器件名.md 与同名 SVG，标明引脚、CDF 单位和默认值。pcell/器件名.md 说明参数单位、默认值、约束与实例用法，同名 SVG 标出结构和关键尺寸 |
| 6 | 设计规则检查（DRC） | drc/规则号.md 说明测量方式和修正建议，每条规则独立配同名 SVG，含层名、限值、尺寸线和合规与违规对照 |
| 7 | 版图与原理图比对（LVS） | lvs/器件名.md 记录识别、参数比较与典型错误 |
| 8 | 寄生提取（PEX） | pex.md 说明提取对象、单位、假设、回标方法和限制 |
| 9 | 验证与限制 | validation.md 说明测试流程、判据和缺口；含 E2E 测例的工艺须同步提供 `manual/e2e/` 下的 6 张实机截图（OTA5 与 Ring5 的 Virtuoso 原理图/版图与 Spectre 仿真波形 PNG，由 `python3 -m sdk capture <库>` 采集）。波形 PNG 须通过标准 `tEXt` 元数据（`opdk_sim=pre+post`）声明已验证后仿，否则 `manual.e2e_assets()` 严格降级标注为“原理图前仿”，绝不静默宣称“前后仿”。用本机 audit 查询与当前版本一致的证据 |
| 10 | 质量保证（QA）与实测结果 | 由 `sdk/manual.py` 从 `qa.manifest()`、实测 `verification.json`、`spec["benchmarks"]` 及本机验收快照自动汇总生成，按验证域阐明 QA 执行内容并给出量化实测表（Web 端另提供可折叠明细） |
| 11 | 变更与来源 | 汇总各请求文件的目标和来源，修改旧项时同步更新对应说明 |

## 开发和校验

先写模块及其测试，再随改动提交上述资料。器件由同名 model、pcell、lvs 三个条目覆盖。插图文件采用自包含 SVG，禁止 `<!DOCTYPE` 外部声明，根元素须带有效 `viewBox` 和 `data-id`（条目名称），须有 `<title>` 和实际图形元素。DRC 图还需 `data-rule`（原规则数组的紧凑 JSON）且图中文字包含 `{限值:g} µm` 字样，修改数字或图层后需重新出图。`mini` 的 PCell / DRC / 显示图例由 `python3 -m tools.illustrate_mini <本机通过运行目录>` 生成，符号图由 `python3 -m tools.illustrate_symbols` 生成，两者均独立于 `doc` 汇总命令。

在项目根运行 `python3 -m sdk doc mini --check` 查看全部缺项（含全部 SVG 校验、`manual/e2e/*.png` PNG 头校验，以及反泄漏与数值自洽校验：子 180 nm 节点禁止残留 `180 nm`、非 `mini` 工艺禁止残留 `mini`/`sdk package`、全文禁止 `。。`、精确方孔边长/MOS 默认 `l`/MOM 示例电容/有效工艺角 `Vth` 偏移与工艺定义一致），加 `--json` 供自动化读取。按报告修复后执行 `python3 -m sdk doc mini`（或追加 `--pdf` / `--html` 同源生成 PDF 与 HTML），运行 `python3 -m sdk serve mini` 启动本地浏览器交互查看。缺失、空白、占位说明、数值失配、损坏或不对应的图均阻止覆盖已有手册。新增工具、模型族或算子时还需人工复核单位、图意、对照数值及适用边界（详见 [PDK 工程红线与避坑清单](developing-pdk.md#63-pdk-工程红线与避坑清单永久防回归规范)）。自动检查不能判断任意自然语言描述是否正确。
