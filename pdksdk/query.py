"""Read-only inventory from a request set or a verified manifest."""
import argparse
import json
from pathlib import Path
import sys
from .workspace import state
from .spec import model, load, check

MODULES = {
    "symbol": "原理图符号、CDF 参数与停止视图",
    "pcell": "器件、端口、参数和标记层",
    "model": "模型参数和工艺角",
    "drc": "矩形规则、层和限值（µm）",
    "lvs": "测试结构的器件识别和比对条件",
    "corner": "工艺角倍率和阈值偏移",
    "layer": "OA 层号、GDS 映射与显示",
    "tech": "制造网格、布线约束与标准 Via",
    "all": "跨模块搜索",
}


def parse():
    parser = argparse.ArgumentParser(
        prog="python3 -m pdksdk",
        description="OpenPDK 开发与验证",
        epilog="逐层查看帮助：query -h → query pcell -h → query pcell mini mom",
    )
    from . import display

    sub = parser.add_subparsers(dest="action", required=True)
    display.arguments(sub.add_parser("display", help="自动生成 DRF、techDisplays 和 SVG 图例"))
    suite = sub.add_parser("qa", help="查看随库测例、运行门禁或严格核对当前验收")
    suite.add_argument("pdk")
    suite.add_argument("--bundle", type=Path, help="先核对独立导出的运行库及其测例")
    suite.add_argument("--json", action="store_true")
    actions = suite.add_mutually_exclusive_group()
    actions.add_argument("--list", action="store_true", help="仅列出计划，免 EDA")
    actions.add_argument("--run", action="store_true", help="运行完整门禁并核对所有测例")
    actions.add_argument("--missing", action="store_true", help="仅显示未通过项，缺失或过期时失败")
    cal = sub.add_parser("calibre", help="生成 Calibre SVRF，或验证 OA 回归目录")
    cal.add_argument("pdk")
    cal.add_argument(
        "--kind",
        choices=("all", "drc", "lvs", "pex"),
        default="all",
        help="只导出某一类规则，默认全部",
    )
    cal.add_argument("--top", default="TOP", help="GDS 和 CDL 顶层名，默认 TOP")
    cal.add_argument("--out", type=Path, help="导出到新目录，默认在 ~/.ted 下")
    cal.add_argument(
        "--verify",
        type=Path,
        metavar="RUN",
        help="用指定 SDK 回归目录的 out.gds 和 CDL 运行完整 Calibre 验证",
    )
    for cmd, desc in dict(
        paths="显示本机运行、构建和验证目录",
        deliver="导出按 Cadence 目录组织的器件库源码，可选编译 OA",
        reproduce="从示例定义独立重建并比对 PDK 和手册",
        init="从双管基线建库",
        add="导入新 JSON 请求",
        check="校验配置与规则边界",
        build="生成预览",
        characterize="用 ngspice 扫描所有器件和工艺角并生成曲线",
        gate="通过独立 vlink 会话运行 PCell、网表和完整回归门禁",
        test="完整 OA 与仿真回归，保存通过版本",
        ensure="已有则跳过，缺少时导入内置器件请求",
    ).items():
        p = sub.add_parser(cmd, help=desc, description=desc)
        p.add_argument("pdk", help="目标库，例如 mini")
        if cmd in ("reproduce", "deliver"):
            p.add_argument(
                "--oa", action="store_true", help="在独立目录用 Virtuoso 建立器件库并核对视图"
            )
        if cmd == "add":
            p.add_argument("request", type=Path, help="带递增数字前缀的 JSON 文件")
        if cmd == "ensure":
            p.add_argument(
                "device", choices=["mom"], type=str.lower, help="单层插指 MOM 电容"
            )
            p.add_argument("--test", action="store_true", help="无论是否新增都执行完整回归")
    for action, desc in {
        "audit": "检查当前生成物和资料，列出能力缺口与验收证据",
        "coverage": "按器件、规则或实机门禁查看覆盖，过期证据按未测处理",
        "consistency": "比对器件声明、技术库、模型、PCell 和原理图生成物",
    }.items():
        cmd = sub.add_parser(action, help=desc, description=desc)
        cmd.add_argument("pdk", help="目标库名")
        cmd.add_argument("--json", action="store_true", help="输出机器可读结果")
        cmd.add_argument("--missing", action="store_true", help="仅列出失败和未测项")
        group = cmd.add_mutually_exclusive_group()
        group.add_argument("--device", help="精确器件名，如 nch")
        if action == "coverage":
            group.add_argument("--gate", action="store_true", help="仅显示完整验收的实测记录")
            group.add_argument("--drc", action="store_true", help="仅显示规则资料与边界测试")
    pack = sub.add_parser("package", help="按来源白名单制作可重建源码包")
    pack.add_argument("pdk")
    pack.add_argument("destination", type=Path, help="新的 ZIP 文件路径")
    install = sub.add_parser("install", help="校验可信来源的源码包并解包到空目录")
    install.add_argument("archive", type=Path)
    install.add_argument("destination", type=Path)
    doc = sub.add_parser("doc", help="检查模块资料并汇总 PDK.md")
    doc.add_argument("pdk", help="目标库名")
    doc.add_argument("--check", action="store_true", help="仅检查说明和插图")
    doc.add_argument("--json", action="store_true", help="输出 JSON 诊断")
    q = sub.add_parser("query", help="只读查询模块", description="选择模块，用 query 模块 -h 查看参数和示例")
    kinds = q.add_subparsers(dest="module", required=True)
    for name, desc in MODULES.items():
        example = dict(drc="M1", corner="tt", layer="M1", tech="VIA12").get(name, "mom")
        k = kinds.add_parser(
            name,
            help=desc,
            description=desc,
            epilog=f"示例：python3 -m pdksdk query {name} mini {example} --json。无匹配退出 1，参数或配置错误退出 2。",
        )
        k.add_argument("pdk", help="库名，如 mini")
        k.add_argument("term", nargs="?", default="", help="名称或属性子串，忽略大小写；省略列出全部")
        k.add_argument("--exact", action="store_true", help="只匹配完整条目名")
        k.add_argument("--verified", action="store_true", help="读取最近通过的版本，默认读取工作区")
        k.add_argument("--json", action="store_true", help="输出机器可读结果")
        if name == "model":
            k.add_argument("--corner", type=str.lower, help="只查指定工艺角，如 ff")
    argv = sys.argv[1:]
    if argv[:1] == ["help"]:
        argv = argv[1:] + ["-h"]
    if (
        not argv
        or argv in (["query"], ["display"], ["calibre"], ["qa"])
        or (len(argv) == 2 and argv[0] == "query" and argv[1] in MODULES)
    ):
        argv += ["-h"]
    return parser.parse_args(argv)


def catalog(spec, kind, corner=None):
    if kind == "layer" and spec.get("technology"):
        from .display import from_spec

        styles = {
            r["layer"]: r
            for r in from_spec(spec, "query")["entries"]
            if r["purpose"] == "drawing"
        }
    for src, req in spec["history"].items():
        if kind == "symbol" and req.get("schematic"):
            from .schematic import devices, defaults, geometry, VIEWS

            for name, family in devices(spec):
                yield name, src, dict(
                    ports=list(geometry(family)[0]),
                    views=VIEWS,
                    cdf=dict(defaults(family)),
                    model=name,
                )
        if kind == "layer":
            for layer in req.get("layers", []):
                info = dict(number=spec["layers"].index(layer) + 1)
                if spec.get("technology"):
                    gds, datatype = spec["technology"]["display"][layer][:2]
                    color, fill = styles[layer]["color"], styles[layer]["fill"]
                    info.update(
                        mapping_request=next(
                            f
                            for f, r in spec["history"].items()
                            if layer in r.get("technology", {}).get("display", {})
                        ),
                        purpose="drawing",
                        gds=gds,
                        datatype=datatype,
                        color=color,
                        fill=fill,
                    )
                yield layer, src, info
        if kind == "tech" and req.get("technology"):
            from .technology import resolve

            t = spec["technology"]
            change = req["technology"]
            if "grid_um" in change:
                yield "grid", src, dict(grid_um=t["grid_um"], dbu=t["dbu"])
            routes, vias = resolve(spec)
            for k in change.get("routes", {}):
                v = routes[k]
                yield k, src, dict(type="route", unit="um", **v)
            for k in change.get("vias", {}):
                v = vias[k]
                yield k, src, dict(type="via", unit="um", **v)
        if kind == "corner":
            for key, c in req.get("corners", {}).items():
                yield key, src, c
        if kind == "drc":
            for key, r in req.get("rules", {}).items():
                yield key, src, dict(operator=r[0], layers=r[1:-1], min_um=r[-1])
        if kind not in ("model", "lvs", "pcell"):
            continue
        for group, family, ports, recognition in [
            ("mos", "MOS", "D G S B", "OD × PO，NW 判极性，阈值标记，CT/M1 连通，体端隐式，比较 W/L 与固定端口"),
            ("resistors", "电阻 resistor", "A B", "PO 宽度、两个 CT 中心距、M1 分离及标记，比较 W/L"),
            (
                "capacitors",
                "MOM 电容 capacitor",
                "A B",
                "M2 双母线与交错金属指，标记覆盖，比较实际指长 l 与总指数量 m",
            ),
        ]:
            for key, d in req.get(group, {}).items():
                for name in (
                    [model(pol, key) for pol in "np"] if group == "mos" else [key]
                ):
                    item = dict(family=family, marker=d["marker"])
                    if kind == "pcell":
                        if group == "capacitors":
                            item.update(
                                ports=ports,
                                params_um=["l"],
                                params_int=["m"],
                                parameters={
                                    "l": "母线内沿到指尖的长度，单位 µm，> 0.4，默认 4",
                                    "m": "两端合计指数量，整数 >= 2，默认 4",
                                },
                            )
                        else:
                            item.update(ports=ports, params_um=["w", "l"])
                    elif kind == "lvs":
                        item.update(recognition=recognition, scope="fixture")
                    else:
                        values = {}
                        for cname, c in spec["corners"].items():
                            if corner and corner != cname:
                                continue
                            if group == "mos":
                                n = name[0] == "n"
                                values[cname] = dict(
                                    level=1,
                                    vto_V=(1 if n else -1) * (d["vto"] + c["dv"]),
                                    kp_u=(100 if n else 50) * c["kp"],
                                    lambda_per_V=0.02,
                                )
                            elif group == "resistors":
                                values[cname] = dict(rsh_ohm=d["sheet"] * c["r"])
                            else:
                                values[cname] = dict(
                                    edge_ff_um=d["edge_ff_um"],
                                    formula="C_fF = (m-1) * (l-0.4) * edge_ff_um",
                                    spice={"l": "l_um", "m": "nfinger"},
                                )
                        item.update(corners=values)
                    yield name, src, item


def query(pdk, args):
    revision = None
    if args.verified:
        base = state(pdk) / "verified"
        revision = (base / "LATEST").read_text().strip()
        spec = json.loads((base / revision / "generated/manifest.json").read_text())
    else:
        spec = load(pdk / "requests")
    corner = getattr(args, "corner", None)
    check(not corner or corner in spec["corners"], "unknown corner")
    check(not args.exact or args.term, "--exact requires a name")
    matches = []
    term = args.term.casefold()
    for kind in MODULES:
        if kind == "all" or args.module not in ("all", kind):
            continue
        for name, src, info in catalog(spec, kind, corner):
            record = dict(module=kind, name=name, request=src, **info)
            if (
                not term
                or term == name.casefold()
                or (
                    not args.exact
                    and term.replace(" ", "")
                    in json.dumps([name, info], ensure_ascii=False)
                    .casefold()
                    .replace(" ", "")
                )
            ):
                matches.append(record)
    if args.json:
        print(
            json.dumps(
                dict(pdk=pdk.name, revision=revision, matches=matches),
                ensure_ascii=False,
            )
        )
    else:
        print(pdk.name, revision or "工作区", len(matches), "条")
        for item in matches:
            print(
                item.pop("module"),
                item.pop("name"),
                json.dumps(item, ensure_ascii=False),
            )
        if not matches:
            print("未找到匹配项。可用 query all 跨模块查询，或用 ensure -h 查看可添加项。")
    if not matches:
        raise SystemExit(1)
