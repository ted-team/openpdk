"""Assemble pre-authored module documentation. No EDA or image generation."""
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from xml.etree import ElementTree as ET
from .query import catalog
from .spec import load, check

SECTIONS = [
    ("overview", "工艺概览"),
    ("usage", "安装与使用"),
    ("layer", "层定义"),
    ("corner", "模型与工艺角"),
    ("pcell", "原理图符号与参数化版图"),
    ("drc", "设计规则检查（DRC）"),
    ("lvs", "版图与原理图比对（LVS）"),
    ("pex", "寄生提取（PEX）"),
    ("validation", "验证与限制"),
    ("history", "变更与来源"),
]
STATIC = {"overview", "usage", "pex", "validation"}


def inventory(spec):
    for kind, _ in SECTIONS:
        if kind == "pcell" and spec.get("schematic"):
            yield from (("symbol", *row) for row in catalog(spec, "symbol"))
        if kind in STATIC:
            yield kind, "", "", {}
        elif kind != "history":
            yield from ((kind, *row) for row in catalog(spec, kind))
            if kind == "corner":
                yield from (("model", *row) for row in catalog(spec, "model"))


def asset(kind, name):
    check(
        not name or re.fullmatch(r"[A-Za-z0-9_.-]+", name), f"invalid manual ID {name}"
    )
    return f"{kind}/{name}" if name else kind


def svg_check(path, name, rule):
    data = path.read_text()
    check("<!DOCTYPE" not in data, "SVG 禁止外部声明")
    root = ET.fromstring(data)
    ns = "{http://www.w3.org/2000/svg}"
    check(root.tag == ns + "svg" and root.get("data-id") == name, "SVG 条目不匹配")
    box = list(map(float, root.get("viewBox", "").split()))
    check(len(box) == 4 and min(box[2:]) > 0, "无效 viewBox")
    check((root.findtext(ns + "title") or "").strip(), "SVG 缺少标题")
    check(
        any(
            node.tag in {ns + k for k in ("rect", "path", "polygon", "circle")}
            for node in root.iter()
        ),
        "SVG 缺少图形",
    )
    if rule:
        check(json.loads(root.get("data-rule", "null")) == rule, "规则图与当前定义不一致")
        check(any(f"{rule[-1]:g} µm" in t for t in root.itertext()), "图中缺少规则限值")


def sections(base):
    """Read the authored passages, excluding generated tables and links."""
    book = base.parent / "PDK.md"
    if not (base.parent / "pdk.json").exists() or not book.exists():
        return {}
    pairs = re.findall(
        r"<!-- pdk:([A-Za-z0-9_./-]+) -->\n(.*?)\n<!-- /pdk -->", book.read_text(), re.S
    )
    check(len(dict(pairs)) == len(pairs), "duplicate manual section")
    return dict(pairs)


def audit(base, spec):
    passages = sections(base)
    errors = []
    texts = {}
    for kind, name, _, _ in inventory(spec):
        key = asset(kind, name)
        for ext in ["md", "svg"] if kind in ("pcell", "drc", "symbol") else ["md"]:
            rel = f"{key}.{ext}"
            try:
                path = base / rel
                check(path.is_file() or (ext == "md" and key in passages), "缺失")
                if ext == "svg":
                    svg_check(
                        path, name, spec["rules"].get(name) if kind == "drc" else None
                    )
                else:
                    text = (
                        path.read_text() if path.exists() else passages[key]
                    ).strip()
                    check(
                        text
                        and not re.search(r"\b(TODO|TBD|FIXME)\b|待补充|待填写", text, re.I),
                        "空白或占位",
                    )
                    texts[key] = text
            except (OSError, ValueError, ET.ParseError) as exc:
                errors.append(f"{rel} — {exc}")
    return errors, texts


def metadata(kind, info):
    if kind == "corner":
        return f"BSIM4，供电 {info['vdd']} V，NMOS 阈值偏移 {info['dv']:+g} V，方阻倍率 {info['r']:g}。仅使用 Spectre。"
    if kind == "layer":
        text = f"OA 层号 {info['number']}，用途 drawing。"
        if "gds" in info:
            text += f" GDS layer/datatype 为 `{info['gds']}/{info['datatype']}`，颜色 `{info['color']}`，填充 `{info['fill']}`。"
        return text
    if kind == "drc":
        return f"**{' / '.join(info['layers'])}** · {info['operator']} · 最小值 **{info['min_um']:g} µm**"
    if kind == "symbol":
        values = ", ".join(f"{k}={v}" for k, v in info["cdf"].items())
        return f"端口顺序 `{' '.join(info['ports'])}` · CDF 默认值 `{values}` · 视图 `{', '.join(info['views'])}`"
    if kind == "pcell":
        return f"端口 `{info['ports']}` · 标记层 `{info['marker'] or '无'}`"
    if kind == "lvs":
        return info["recognition"] + "。"
    if kind == "model":
        rows = []
        for c, params in info["corners"].items():
            data = "，".join(
                f"{k} = {v:g}" for k, v in params.items() if isinstance(v, (int, float))
            )
            rows.append(f"| {c.upper()} | {data} |")
        return "| 工艺角 | 模型参数 |\n| --- | --- |\n" + "\n".join(rows)
    return ""


def tech_tables(spec):
    from .technology import resolve

    t = spec["technology"]
    routes, vias = resolve(spec)
    lines = [
        "### 制造网格与布线",
        f"制造网格 {t['grid_um']:g} µm，每微米 {t['dbu']} DBU。以下尺寸均以 µm 计。",
        "| 层 | 优先方向 | 最小宽度 | 最小布线间距 |\n| --- | --- | --- | --- |\n"
        + "\n".join(
            f"| {k} | {v['direction']} | {v['width']} | {v['spacing']} |"
            for k, v in routes.items()
        ),
        "### 标准通孔",
    ]
    for k, v in vias.items():
        lines.append(
            f"**{k}**　{v['bottom']} → {v['cut']} → {v['top']}。单个方孔边长 {v['width']}，阵列孔间距 {v['spacing']}，下层包围 {v['lower']}，上层包围 {v['upper']}。"
        )
    return lines


def render(pdk, spec, texts):
    out = [
        f"# {pdk.name} 工艺设计手册",
        f"文档规范 v1 · {len(spec['layers'])} 个图层 · {len(spec['corners'])} 个工艺角 · {len(spec['rules'])} 条 DRC 规则",
    ]
    out.append(
        "　".join(f"[{i} {title}](#sec-{i})" for i, (_, title) in enumerate(SECTIONS, 1))
    )
    entries = list(inventory(spec))
    for i, (section, title) in enumerate(SECTIONS, 1):
        out.extend([f'<a id="sec-{i}"></a>', f"## {i}. {title}"])
        if section == "history":
            for src, req in spec["history"].items():
                out.append(f"**`{src}`**　{req['goal']}。来源为{req['source']}。")
        for kind, name, src, info in entries:
            if section != kind and (section, kind) not in [
                ("corner", "model"),
                ("pcell", "symbol"),
            ]:
                continue
            key = asset(kind, name)
            if name:
                out.append(
                    f"### {name}"
                    + {"symbol": " · symbol", "pcell": " · layout"}.get(kind, "")
                )
            out.append(f"<!-- pdk:{key} -->\n{texts[key]}\n<!-- /pdk -->")
            if name:
                out.append(metadata(kind, info))
            if kind in ("pcell", "drc", "symbol"):
                out.append(f"![{name} 结构与尺寸](manual/{key}.svg)")
        if section == "layer" and spec.get("technology"):
            out.extend(tech_tables(spec))
        if section == "validation":
            out.append(f"本机验收状态可用 `python3 -m pdksdk audit {pdk.name} --missing` 查询。")
    return "\n\n".join(out) + "\n"


def command(pdk, args):
    spec = load(pdk / "requests")
    errors, texts = audit(pdk / "manual", spec)
    output = pdk / "PDK.md"
    if not errors and not args.check:
        content = render(pdk, spec, texts)
        with NamedTemporaryFile(mode="w", encoding="utf-8", delete=False, dir=pdk) as f:
            f.write(content)
        temp = Path(f.name)
        temp.chmod(0o644)
        temp.replace(output)
    result = dict(
        pdk=pdk.name,
        ok=not errors,
        errors=errors,
        output=None if errors or args.check else str(output),
    )
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    elif errors:
        print(f"手册资料有 {len(errors)} 个问题，未写入文档。请补齐 manual 下的文件。")
        print(*errors, sep="\n")
    else:
        print("手册资料完整", result["output"] or "")
    if errors:
        raise SystemExit(1)


def inherit(pdk, template, source):
    """Copy maintained assets for an unchanged built-in request, never overwrite edits."""
    if pdk == template or not (template / "manual").is_dir():
        return
    spec = load(pdk / "requests")
    req = spec["history"][source]
    known = load(template / "requests")
    if req not in known["history"].values():
        return
    passages = sections(template / "manual")
    for kind, name, src, _ in inventory(spec):
        if src != source and not (kind in STATIC and source == "00-base.json"):
            continue
        key = asset(kind, name)
        for ext in ["md", "svg"] if kind in ("pcell", "drc", "symbol") else ["md"]:
            f = template / "manual" / (key + "." + ext)
            target = pdk / "manual" / (key + "." + ext)
            if (
                f.is_file() or (ext == "md" and key in passages)
            ) and not target.exists():
                target.parent.mkdir(exist_ok=True, parents=True)
                text = f.read_text() if f.is_file() else passages[key] + "\n"
                if kind in STATIC:
                    text = re.sub(r"\bmini\b", pdk.name, text)
                target.write_text(text)
