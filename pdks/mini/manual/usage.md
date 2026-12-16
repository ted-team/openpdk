在项目根目录使用 Python 3.9 或更高版本。构建预览无需商业工具。完整回归需要可用的 Virtuoso 授权和 ngspice，已使用 IC6.1.8 与 ngspice 39 验证。

```bash
python3 -m pdksdk check mini
python3 -m pdksdk build mini
python3 -m pdksdk test mini
```

1. 在 build 输出中查看技术文件 `tech.tf`、PCell 定义 `build.il` 和各角的模型文件。
2. 从 test 打印的工作目录启动 Virtuoso，由其中的 `cds.lib` 绑定 mini 库。打开 `inv_svt/layout`。修改参数后重新求值，检查接触位置和顶层连接。本库无 callback。
3. 在同一目录用 `ngspice -b inv_svt_tt_pre.cir` 复跑标称角。自建测试台时只包含一个模型角，例如 `.include tt.model`。模型名与版图单元名一致。

启用 Technology 模块的库还需要 `strmout`、`strmin` 和 KLayout 的 Python 模块 `klayout.db`。使用与库同版本的 `layermap` 和 `display.drf`。在构建目录启动 Virtuoso 时可在 CIW 执行 `drLoadDrf("display.drf" nil)` 加载显示资源。批处理已加载该文件。

技术库优先布线方向和最小尺寸约束分别由 layerRules 和 foundry 约束组提供，virtuosoDefaultSetup 指定可用金属及通孔。M1、M2 布线间距与矩形 DRC 共用规则。独立 DRC 检查所有输入矩形的坐标是否落在制造网格上。MOM 测试结构另按指形检查。

启用原理图模块后，运行目录的 cds.lib 同时引用本机 Cadence basic 库。需要 cds_root、virtuoso、ocean、si 和 spectre。用 Virtuoso 打开 inv_svt 的 schematic 视图，检查 Mn 和 Mp 的栅极是否同接 in、漏极是否同接 out。上管源极和体端接 vdd，下管接 vss。电路顶层供电为 1.2 V。选择 Create → Instance，库名选当前库，视图选 symbol，即可放置器件。用实例属性窗口修改参数并执行 Check and Save。

原语提供 symbol 与三个停止视图。测试电路提供 schematic 和同名 layout。Spectre 使用 tt.scs、ff.scs 或 ss.scs 角落文件，保留旁边的同名 .sp 文件。使用 ngspice 时选 .model 文件。原理图的 MOS 和电阻长度带单位，版图使用 µm 数字。MOM 的 l 直接输入 µm 数字。修改原理图不会自动修改独立生成的版图，须对应调整参数并重新核验。

完整门禁会先按来源清单制作 MIT 源码包，在独立空目录重建，并对重建结果进行实机测试。包内不含第三方工具和授权资源。手工复现时运行 `python3 -m pdksdk package mini mini-source.zip`，再用 `python3 -m pdksdk install mini-source.zip fresh` 安装到空目录。在 fresh 中执行 `python3 -m pdksdk build mini`。运行下载的代码前应核对可信的 SHA256。
