# mini 源码分发与独立重建

本轮 MIT 授权覆盖项目原创 SDK、mini 工艺数据和原创文档。保留 [LICENSE](../LICENSE)。其他工艺节点、商业工具、Cadence basic 库、第三方依赖及本机运行资料均不在本次授权和分发范围内。mini 使用原创假设值，未标定到实际制造工艺。

## 在本地创建与重建

从可信的 SDK 项目根目录运行。选择新的包路径，打包会替换已有的同名 ZIP。安装目标须为空目录或尚不存在的目录。

```bash
python3 -m pdksdk package mini .runs/mini-source.zip
sha256sum .runs/mini-source.zip
python3 -m pdksdk install .runs/mini-source.zip .runs/clean-mini
cd .runs/clean-mini
python3 -m pdksdk build mini
python3 -m pdksdk doc mini --check
python3 -m pdksdk package mini ../rebuilt.zip
cmp ../mini-source.zip ../rebuilt.zip
```

`install` 不导入或运行包内代码。在来源可信、已独立比对 ZIP 的 SHA-256 后才执行包内的构建或测试。包内 `SHA256SUMS` 用于发现文件损坏，不能证明发布者身份。若使用本地 EDA 环境做完整验收，可从安装目录运行 `tools/accept-pdk.sh mini`。外部工具和许可由使用者另行配置。

## 审核规则

- [provenance.json](../pdks/mini/provenance.json) 记录每个请求的来源、MIT 声明和完整文件 SHA-256。其余允许的源码、测试、脚本、手册素材逐文件列名。包中另含该清单及自动生成的校验文件。返回值 `files` 不计校验文件。
- [distribution.py](../pdksdk/distribution.py) 固定来源清单及许可证摘要。新增或修改请求时，先独立审查来源、权属和分发许可，再更新清单与对应的策略摘要。不得从未知输入自动重签。新增 SDK 文件、单测或手册文件也需要审查并登记。
- 源码和手册按照文件名授权，内容更新仍须经人工审核。打包器可拦截部分本地绝对路径、私钥标记和非文本内容，无法自动判断所有第三方片段、机密数据或授权状态。发布前逐项核对差异及校验文件。
- 包只包含重建所需的源码和手册素材。顶层 README、docs、已验收副本、其他节点、OA 数据库、GDS、临时日志与本机配置不随包分发。外部工具调用代码和接口名称会保留。
- 包按路径排序，以固定时间、权限和无压缩模式生成。安装前校验大小、路径集合、条目类型、权限和摘要。通过后只按允许的名称写入新建目录，再整体移入目标。安装不复制归档中的链接，也不会自动运行安装脚本。
- 本地生成和验收不代表已对外公开发布。
