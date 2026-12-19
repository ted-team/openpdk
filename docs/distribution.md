# mini 源码分发与独立重建

项目原创 SDK、文档及全部内置 PDK（`mini`、`mock180`、`mock130`、`mock90`、`mock65`、`mock40`、`mock28`）均采用 [MIT 许可](../LICENSE)。复制或再分发时请保留版权和许可声明。商业工具、Cadence basic 库及第三方依赖适用各自许可。

所有节点随仓库分发。下文的独立 ZIP 打包和安装命令仅针对 `mini`。mini 使用原创假设值，未标定到实际制造工艺。

## 在本地创建与重建

从可信的 SDK 项目根目录运行。选择新的包路径，打包会替换已有的同名 ZIP。安装目标须为空目录或尚不存在的目录。

```bash
state=$(python3 -m sdk paths mini)
python3 -m sdk package mini "$state/mini-source.zip"
sha256sum "$state/mini-source.zip"
python3 -m sdk install "$state/mini-source.zip" "$state/clean-mini"
cd "$state/clean-mini"
python3 -m sdk reproduce mini
python3 -m sdk doc mini --check
python3 -m sdk package mini ../rebuilt.zip
cmp ../mini-source.zip ../rebuilt.zip
```

`install` 不导入或运行包内代码。在来源可信、已独立比对 ZIP 的 SHA-256 后才执行包内的构建或测试。包内 `SHA256SUMS` 用于发现文件损坏，不能证明发布者身份。若使用本地 EDA 环境做完整验收，可从安装目录运行 `tools/accept-pdk.sh mini`。外部工具和许可由使用者另行配置。

## 从源码安装到设计工作区

源码 ZIP 在 `pdks/mini/` 下保留 `oa/`（含 `cds.lib`、`display.drf`、`techfile`、`mapfile`、`models/`、`skill/`、`Calibre/` 及 `mini/libInit.il`）、`ted/`（完整 TED TPDK 产物）与 `qa/`。库内的二进制 OA 数据只在本地交付树提供。源码安装后从安装根目录执行以下命令，最后一行是可独立移动的运行库目录。

```bash
python3 -m sdk deliver mini --oa
```

将整个运行库目录复制到选定位置，在设计目录的 cds.lib 中用 INCLUDE 引用其 `oa/cds.lib`。库内 `oa/mini/libInit.il` 按库路径加载显示配置。Spectre 选择 `oa/models/spectre/tt.scs`，保留同目录 `tt.sp`。切换版本前关闭已打开的库，再更新 INCLUDE，避免重复定义。移除引用即可解除绑定。

`deliver` 导出器件库和[qa 目录](../pdks/mini/qa/README.md) 的可移植内容。SDK 本身保留在源码包内。保持目录名 mini 和全部相对路径，在独立交付目录执行以下命令。将示例路径换成已安装的同版 SDK 根目录。

```bash
python3 qa/run.py --sdk /path/to/openpdk --list
python3 qa/run.py --sdk /path/to/openpdk
```

入口逐文件核对随库测例和运行库源码。执行时先验证移动后的 Spectre 模型和已有 OA 库，再用配套 SDK 运行全流程。运行日志、仿真原始数据、QA 生成的 OA 测试库和通过记录均留在本机工作区。

生成 OA 时还会在隔离工作区复制必要文件，用另一进程核对显示资源、PCell、CDF 和所有符号及停止视图。参考 [mini 使用说明](../pdks/mini/README.md)。

五管 OTA 的测试库与 GDS 由 [qa/e2e/ota5t](../pdks/mini/qa/e2e/ota5t/README.md) 下的脚本在本地重建。即使指定 `deliver mini --oa`，也只预编译工艺器件库。单独执行移动后运行库中的 OTA 测例时，使用 `OPENPDK_SDK=/path/to/openpdk python3 qa/e2e/ota5t/verify.py`。

## 审核规则

- [provenance.json](../pdks/mini/provenance.json) 记录合成定义的 MIT 声明和 pdk.json 的 SHA-256。模块来源见该定义各条目的 source。其余允许的源码、测试、脚本、手册素材逐文件列名。包中另含该清单及自动生成的校验文件。返回值 `files` 不计校验文件。
- [distribution.py](../sdk/distribution.py) 固定来源清单及许可证摘要。新增或修改请求时，先独立审查来源、权属和分发许可，再更新清单与对应的策略摘要。不得从未知输入自动重签。新增 SDK 文件、单测或手册文件也需要审查并登记。
- 源码和手册按照文件名授权，内容更新仍须经人工审核。打包器可拦截部分本地绝对路径、私钥标记和非文本内容，无法自动判断所有第三方片段、机密数据或授权状态。发布前逐项核对差异及校验文件。
- 包只包含重建、测试所需的源码、随库测例和手册素材。顶层 README、docs、已验收副本、其他节点、OA 数据库、GDS、临时日志与本机配置不随包分发。外部工具调用代码和接口名称会保留。
- 包按路径排序，以固定时间、权限和无压缩模式生成。安装前校验大小、路径集合、条目类型、权限和摘要。通过后只按允许的名称写入新建目录，再整体移入目标。安装不复制归档中的链接，也不会自动运行安装脚本。
- 本地生成和验收不代表已对外公开发布。
