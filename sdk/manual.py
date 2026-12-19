"""Assemble single-source module documentation (Markdown, Interactive HTML, and PDF)."""
import json
import math
from pathlib import Path
import re
import struct
from tempfile import NamedTemporaryFile
from xml.etree import ElementTree as ET
import zlib

from . import display, geom
from .query import catalog
from .spec import check, load, supply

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
    ("qa", "质量保证（QA）与实测结果"),
    ("history", "变更与来源"),
]
STATIC = {"overview", "usage", "pex", "validation"}

E2E_GALLERY = [
    {
        "id": "ota5t",
        "title": "五管单级 OTA（ota5）",
        "description": "共扩散 ABBA 电流镜、二维共质心差分对、外侧 Dummy、紧致 DRC 最小间距四边闭合保护环、全高左侧 M3 VDD / 右侧 M3 VSS 竖向电源轨与双通孔（V1/V2 ≥ 2）直落金属标签（无凸出方耳焊盘，默认 TED 生成，无 ted/ 时退化为同等规格 Virtuoso OA 绘制）；通过全量 Calibre DRC、无虚拟连接实体衬底 LVS、零 Vtie 物理体端 xRC 寄生提取与 TT/FF/SS 前后仿验收。",
        "description_pre": "共扩散 ABBA 电流镜、二维共质心差分对、外侧 Dummy、紧致 DRC 最小间距四边闭合保护环、全高左侧 M3 VDD / 右侧 M3 VSS 竖向电源轨与双通孔（V1/V2 ≥ 2）直落金属标签（无凸出方耳焊盘，默认 TED 生成，无 ted/ 时退化为同等规格 Virtuoso OA 绘制）；门禁覆盖全量 Calibre DRC、无虚拟连接实体衬底 LVS 与零 Vtie 物理体端 xRC 寄生提取，当前实测波形为 TT/FF/SS 原理图前仿。",
        "waveform_file": "ota5_waveforms.png",
        "images": [
            ("ota5_schematic.png", "OTA5 Virtuoso 原理图实景截图（M1–M5 差分输入对、电流镜与尾偏置）", None),
            ("ota5_layout.png", "OTA5 Virtuoso 版图实景截图（共扩散电流镜、2D 共质心差分对、外侧 Dummy、紧致保护环与双侧全高 M3 电源轨）", None),
            (
                "ota5_waveforms.png",
                "OTA5 Spectre 实测波形（TT/FF/SS 前后仿 AC 幅频/相频与 DC 差分传输）",
                "OTA5 Spectre 实测波形（TT/FF/SS 原理图前仿 AC 幅频/相频与 DC 差分传输）",
            ),
        ],
    },
    {
        "id": "ring5",
        "title": "五级 CMOS 环形振荡器（ring5）",
        "description": "连续源漏共扩散五级反相器阵列、外侧 Dummy 与标准数字单元式上下实体 NTAP/PTAP 衬底接触条（默认 TED 生成，无 ted/ 时退化为同等规格 Virtuoso OA 绘制）；通过全量 Calibre DRC、无虚拟连接实体衬底 LVS、零 Vtie 物理体端 xRC 寄生提取与 TT/FF/SS（5 fF / 20 fF 负载）前后仿验收。",
        "description_pre": "连续源漏共扩散五级反相器阵列、外侧 Dummy 与标准数字单元式上下实体 NTAP/PTAP 衬底接触条（默认 TED 生成，无 ted/ 时退化为同等规格 Virtuoso OA 绘制）；支持全量 Calibre DRC、无虚拟连接实体衬底 LVS 与零 Vtie 物理体端 xRC 寄生提取，当前实测波形为 TT/FF/SS（5 fF / 20 fF 负载）原理图前仿。",
        "waveform_file": "ring5_waveforms.png",
        "images": [
            ("ring5_schematic.png", "Ring5 Virtuoso 原理图实景截图（五级反相器级联与反馈环路）", None),
            ("ring5_layout.png", "Ring5 Virtuoso 版图实景截图（共扩散五级反相器阵列与上下实体 NTAP/PTAP 衬底接触条）", None),
            (
                "ring5_waveforms.png",
                "Ring5 Spectre 实测波形（TT/FF/SS 5 fF/级 与 20 fF/级 前后仿瞬态振荡）",
                "Ring5 Spectre 实测波形（TT/FF/SS 5 fF/级 与 20 fF/级 原理图前仿瞬态振荡）",
            ),
        ],
    },
]

QA_VISUALS = [
    ("overview", "overview.svg", "QA 全链路验证体系与各域用例覆盖总览", None),
    ("technology", "technology.svg", "OA 工艺库复开、标准通孔叠层、保护环模板与 CDF 回调验证", "oa_pcell"),
    ("model", "model.svg", "器件模型与 TT/FF/SS 工艺角电学锚点（MOS Ion、rpoly 与 MOM 叠层）", "model"),
    ("drc", "drc.svg", "Calibre DRC 三点边界探针、四大代工盲区反例与规则算子覆盖", "drc_stream"),
    ("lvs", "lvs.svg", "无虚拟连接实体衬底 Calibre LVS 拓扑与反例/隔离对照", "lvs_netlist"),
    ("pex", "pex.svg", "零 Vtie 物理体端 Calibre xRC 寄生增量与 mirror12 三项故障检测", "pex_design"),
    ("ted", "ted.svg", "OA↔TED 同源一致性审计与 6 项 TED 运行时实机验证", "ted"),
    ("e2e_ota5", "e2e_ota5.svg", "OTA5 五管运放端到端量化结果（前后仿增益/UGF、xRC 分布与五项对照）", "e2e"),
    ("e2e_ring5", "e2e_ring5.svg", "Ring5 五级环振端到端量化结果（频率、单级延迟与波形质量）", "e2e"),
]


def node_label(spec):
    """Derive canonical process node label (e.g. '180 nm', '65 nm', '28 nm') from spec."""
    base_req = next(iter(spec.get("history", {}).values()), {})
    match = re.search(r"(\d+)\s*nm", base_req.get("goal", ""), re.I)
    if match:
        return f"{int(match.group(1))} nm"
    po_nm = round(geom.metrics(spec)["po_w"] * 1000)
    return f"{po_nm} nm"


def default_mos_l(spec):
    """Return canonical default MOS gate length string matching build.py and schematic.py."""
    po_w = geom.metrics(spec)["po_w"]
    return geom.format_um(po_w) if po_w < 0.15 else "0.2u"


def inventory(spec):
    for kind, _ in SECTIONS:
        if kind == "pcell" and spec.get("schematic"):
            yield from (("symbol", *row) for row in catalog(spec, "symbol"))
        if kind in STATIC:
            yield kind, "", "", {}
        elif kind not in ("qa", "history"):
            yield from ((kind, *row) for row in catalog(spec, kind))
            if kind == "corner":
                yield from (("model", *row) for row in catalog(spec, "model"))


def asset(kind, name):
    check(
        not name or re.fullmatch(r"[A-Za-z0-9_.-]+", name), f"invalid manual ID {name}"
    )
    return f"{kind}/{name}" if name else kind


def png_metadata(path):
    """Extract standard PNG tEXt/zTXt/iTXt metadata key-value pairs without external deps."""
    try:
        data = path.read_bytes()
    except OSError:
        return {}
    if len(data) <= 8 or data[:8] != b"\x89PNG\r\n\x1a\n":
        return {}
    meta = {}
    pos = 8
    n = len(data)
    while pos + 12 <= n:
        length, ctype = struct.unpack(">I4s", data[pos : pos + 8])
        end = pos + 8 + length
        if end + 4 > n:
            break
        body = data[pos + 8 : end]
        if ctype == b"tEXt" and b"\x00" in body:
            k, v = body.split(b"\x00", 1)
            meta[k.decode("latin1")] = v.decode("latin1", errors="replace")
        elif ctype == b"zTXt" and b"\x00" in body:
            k, rest = body.split(b"\x00", 1)
            if len(rest) >= 1 and rest[0] == 0:
                try:
                    meta[k.decode("latin1")] = zlib.decompress(rest[1:]).decode("latin1", errors="replace")
                except zlib.error:
                    pass
        elif ctype == b"iTXt" and b"\x00" in body:
            parts = body.split(b"\x00", 4)
            if len(parts) == 5:
                k, flag_method, _lang, _trans, text_bytes = parts
                if flag_method[:1] == b"\x01":
                    try:
                        text_bytes = zlib.decompress(text_bytes)
                    except zlib.error:
                        text_bytes = b""
                meta[k.decode("latin1")] = text_bytes.decode("utf-8", errors="replace")
        pos = end + 4
    return meta


def e2e_post_verified(wf_path):
    """Return True only when waveform PNG carries explicit verified pre+post simulation metadata."""
    if not wf_path.is_file():
        return False
    meta = png_metadata(wf_path)
    entries = {k.lower(): v.strip().lower() for k, v in meta.items() if k.lower() != "software"}
    if not entries:
        return False
    combined = " ".join(f"{k}={v}" for k, v in entries.items())
    if any(tok in combined for tok in ("pre_only", "pre-only", "post=false", "post_layout=false", "has_post=false")):
        return False
    sim_val = entries.get("opdk_sim", "")
    if sim_val in ("pre+post", "pre_post", "post"):
        return True
    return any(tok in combined for tok in ("pre+post", "pre_post", "post_layout=true", "post=true", "has_post=true", "前后仿"))


def qa_expected(spec):
    """Return expected QA visualization SVG filenames for a full technology+schematic PDK."""
    if not (spec.get("technology") and spec.get("schematic")):
        return []
    return [fn for _, fn, _, _ in QA_VISUALS]


def qa_assets(pdk, spec):
    """Return available QA visualization metadata records under manual/qa/."""
    if not qa_expected(spec):
        return []
    folder = pdk / "manual/qa"
    return [
        dict(id=vid, file=fn, path=f"manual/qa/{fn}", caption=cap, domain=dom)
        for vid, fn, cap, dom in QA_VISUALS
        if (folder / fn).is_file()
    ]


def generate_qa_svgs(pdk, spec, qa_data=None):
    """Generate and atomically write all data-driven QA SVG visuals under manual/qa/."""
    if not qa_expected(spec):
        return []
    from . import portal

    svgs = portal.render_qa_svgs(pdk, spec, qa_data)
    folder = pdk / "manual/qa"
    folder.mkdir(parents=True, exist_ok=True)
    written = []
    for fn, content in svgs.items():
        target = folder / fn
        with NamedTemporaryFile(mode="w", encoding="utf-8", delete=False, dir=folder) as f:
            f.write(content)
        tmp = Path(f.name)
        tmp.chmod(0o644)
        tmp.replace(target)
        written.append(target)
    return written


def e2e_expected(pdk):
    """Return expected E2E screenshot filenames when E2E fixtures or assets exist."""
    if not ((pdk / "qa/e2e/ota5t").is_dir() or (pdk / "manual/e2e").is_dir()):
        return []
    return [fn for grp in E2E_GALLERY for fn, _, _ in grp["images"]]


def e2e_assets(pdk):
    """Return available E2E screenshot gallery groups; never claim post-layout unless verified."""
    folder = pdk / "manual/e2e"
    if not folder.is_dir():
        return []
    groups = []
    for grp in E2E_GALLERY:
        has_post = e2e_post_verified(folder / grp["waveform_file"])
        present = []
        for fn, cap_post, cap_pre in grp["images"]:
            if (folder / fn).is_file():
                caption = cap_post if (has_post or cap_pre is None) else cap_pre
                present.append(dict(file=fn, path=f"manual/e2e/{fn}", caption=caption))
        if present:
            groups.append(
                dict(
                    id=grp["id"],
                    title=grp["title"],
                    description=grp["description"] if has_post else grp["description_pre"],
                    post_verified=has_post,
                    images=present,
                )
            )
    return groups


def png_check(path):
    data = path.read_bytes()
    check(len(data) > 64 and data[:8] == b"\x89PNG\r\n\x1a\n", "无效或损坏的 PNG 截图")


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
        if rule[0] != "disjoint":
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


def _check_passage(kind, name, text, pdk_name, spec, m):
    """Validate authored passage integrity against the PDK's actual specification."""
    check(
        text and not re.search(r"\b(TODO|TBD|FIXME)\b|待补充|待填写", text, re.I),
        "空白或占位",
    )
    check("。。" not in text, "存在重复句号（。。）")
    if pdk_name != "mini":
        check(
            not re.search(r"\bmini\b", text, re.I),
            f"非 mini 工艺（{pdk_name}）文档残留 mini 引用",
        )
    if m["po_w"] < 0.15:
        check(
            not re.search(r"180\s*nm", text, re.I),
            f"工艺节点 PO.W={m['po_w']:g} µm (< 0.15 µm) 但残留 180 nm 描述",
        )
    if kind == "overview":
        for match in re.finditer(r"标称供电\s*([0-9.]+)\s*V", text):
            val = float(match.group(1))
            check(
                math.isclose(val, supply(spec), abs_tol=1e-6),
                f"标称供电 {val:g} V 与工艺角定义 {supply(spec):g} V 不一致",
            )
        for match in re.finditer(r"PO\.W\s*=\s*([0-9.]+)\s*µm", text):
            val = float(match.group(1))
            check(
                math.isclose(val, m["po_w"], abs_tol=1e-9),
                f"最小栅长 PO.W={val:g} µm 与规则定义 {m['po_w']:g} µm 不一致",
            )
        if spec.get("technology"):
            for match in re.finditer(r"制造网格\s*([0-9.]+)\s*µm", text):
                val = float(match.group(1))
                check(
                    math.isclose(val, m["grid"], abs_tol=1e-9),
                    f"制造网格 {val:g} µm 与技术定义 {m['grid']:g} µm 不一致",
                )
    if kind == "usage" and pdk_name != "mini":
        check(
            not re.search(r"\bsdk\s+package\b", text),
            f"非 mini 工艺（{pdk_name}）不应引用仅支持 mini 的 sdk package 命令",
        )
    if kind == "validation":
        check("四项反例" not in text, "ota5t 实为五项对照实验（含 small_r），不应写为四项反例")
        if pdk_name != "mini":
            check(
                "源码 ZIP 打包" not in text,
                f"非 mini 工艺（{pdk_name}）不执行 mini 专属源码 ZIP 打包，应描述独立复建",
            )
    if kind == "layer":
        rule = spec["rules"].get(f"{name}.W")
        if rule and rule[0] == "exact_width":
            expected = float(rule[-1])
            for match in re.finditer(r"([0-9.]+)\s*[×x]\s*([0-9.]+)\s*µm", text):
                a, b = float(match.group(1)), float(match.group(2))
                check(
                    math.isclose(a, expected, abs_tol=1e-6)
                    and math.isclose(b, expected, abs_tol=1e-6),
                    f"{name} 精确方孔尺寸 {a:g}×{b:g} µm 与规则 {name}.W={expected:g} µm 不一致",
                )
        route = spec.get("technology", {}).get("routes", {}).get(name)
        if route:
            want_cn = "竖向优先布线" if route["direction"] == "vertical" else "横向优先布线"
            wrong_cn = "横向优先布线" if route["direction"] == "vertical" else "竖向优先布线"
            check(
                wrong_cn not in text,
                f"{name} 布线方向描述为「{wrong_cn}」，与工艺定义 {route['direction']}（{want_cn}）不一致",
            )
    if kind == "pcell" and name.startswith(("nch", "pch")):
        expected_l = default_mos_l(spec)
        expected_l_um = geom.parse_um(expected_l)
        for match in re.finditer(r"默认[^）\n]*\bl=([0-9.]+[a-zA-Z]*)", text):
            actual_um = geom.parse_um(match.group(1))
            check(
                math.isclose(actual_um, expected_l_um, abs_tol=1e-6),
                f"{name} 默认栅长 l={match.group(1)} 与 PCell/CDF 默认值 {expected_l} 不一致",
            )
    if kind == "pcell" and name in spec.get("capacitors", {}):
        for match in re.finditer(r"指宽与指距均为\s*([0-9.]+)\s*µm", text):
            val = float(match.group(1))
            check(
                math.isclose(val, m["mom_fw"], abs_tol=1e-6),
                f"{name} 指宽/指距 {val:g} µm 与规则派生值 {m['mom_fw']:g} µm 不一致",
            )
    if kind == "model" and name in spec.get("capacitors", {}):
        edge = float(spec["capacitors"][name]["edge_ff_um"])
        for match in re.finditer(r"l_um\s*[−-]\s*([0-9.]+)", text):
            val = float(match.group(1))
            check(
                math.isclose(val, m["mom_fw"], abs_tol=1e-6),
                f"{name} 电容公式扣减项 {val:g} 与 mom_fw={m['mom_fw']:g} 不一致",
            )
        c1 = 3.0 * (4.0 - m["mom_fw"]) * edge
        c3 = 3.0 * c1
        for match in re.finditer(r"单层默认下例约\s*([0-9.]+)\s*fF", text):
            val = float(match.group(1))
            check(
                math.isclose(val, c1, abs_tol=0.01),
                f"{name} 单层默认电容示例 {val:g} fF 与公式值 {c1:.3f} fF 不一致",
            )
        for match in re.finditer(r"三层叠层约\s*([0-9.]+)\s*fF", text):
            val = float(match.group(1))
            check(
                math.isclose(val, c3, abs_tol=0.01),
                f"{name} 三层叠层电容示例 {val:g} fF 与公式值 {c3:.3f} fF 不一致",
            )


def audit(base, spec, *, _skip_qa_svg=False):
    passages = sections(base)
    pdk = base.parent
    pdk_name = pdk.name
    m = geom.metrics(spec)
    errors = []
    texts = {}
    md_expected = 0
    for kind, name, _, _ in inventory(spec):
        key = asset(kind, name)
        md_expected += 1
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
                    _check_passage(kind, name, text, pdk_name, spec, m)
                    texts[key] = text
            except (OSError, ValueError, ET.ParseError) as exc:
                errors.append(f"{rel} — {exc}")
    for fn in e2e_expected(pdk):
        rel = f"e2e/{fn}"
        try:
            path = base / rel
            check(path.is_file(), "缺失 E2E 实测截图")
            png_check(path)
        except (OSError, ValueError) as exc:
            errors.append(f"{rel} — {exc}")
    if not _skip_qa_svg:
        for fn in qa_expected(spec):
            rel = f"qa/{fn}"
            try:
                path = base / rel
                check(path.is_file(), "缺失 QA 可视化图")
                svg_check(path, f"qa/{Path(fn).stem}", None)
                if pdk_name != "mini":
                    root = ET.fromstring(path.read_text(encoding="utf-8"))
                    title_txt = root.findtext("{http://www.w3.org/2000/svg}title") or ""
                    check(
                        not re.search(r"\bmini\b", title_txt, re.I),
                        f"非 mini 工艺（{pdk_name}）QA 图残留 mini 标题",
                    )
            except (OSError, ValueError, ET.ParseError) as exc:
                errors.append(f"{rel} — {exc}")
    if len(texts) == md_expected:
        rendered = render(pdk, spec, texts)
        if m["po_w"] < 0.15 and re.search(r"180\s*nm", rendered, re.I):
            errors.append(
                f"overview.md — 渲染后的 PDK.md 残留 180 nm 描述（当前 PO.W={m['po_w']:g} µm）"
            )
        if "。。" in rendered:
            errors.append("overview.md — 渲染后的 PDK.md 存在重复句号（。。）")
        tt_c = spec["corners"].get("tt", {})
        tt_n = tt_c.get("dv", 0.0) + tt_c.get("bsim4", {}).get("n", {}).get("offset", 0.0)
        for cname, cdata in spec["corners"].items():
            if cname == "tt":
                continue
            cn = cdata.get("dv", 0.0) + cdata.get("bsim4", {}).get("n", {}).get("offset", 0.0)
            if abs(cn - tt_n) > 1e-6:
                cmeta = metadata("corner", cdata, spec, cname)
                if "NMOS +0 V" in cmeta or "NMOS 阈值偏移 +0 V" in cmeta:
                    errors.append(
                        f"corner/{cname}.md — 工艺角 {cname} 相对 TT 存在有效阈值偏移（{cn - tt_n:+.4g} V），元数据不应显示 +0 V"
                    )
    return errors, texts


def metadata(kind, info, spec=None, name=""):
    if kind == "corner":
        bsim = info.get("bsim4", {})
        eff_n = float(info.get("dv", 0.0)) + float(bsim.get("n", {}).get("offset", 0.0))
        eff_p = float(info.get("dv", 0.0)) + float(bsim.get("p", {}).get("offset", 0.0))
        if spec and "svt" in spec.get("mos", {}) and "tt" in spec.get("corners", {}):
            svt = float(spec["mos"]["svt"]["vto"])
            tt = spec["corners"]["tt"]
            tt_bsim = tt.get("bsim4", {})
            tt_n = float(tt.get("dv", 0.0)) + float(tt_bsim.get("n", {}).get("offset", 0.0))
            tt_p = float(tt.get("dv", 0.0)) + float(tt_bsim.get("p", {}).get("offset", 0.0))
            dn = eff_n - tt_n
            dp = eff_p - tt_p
            vth0_n = svt + eff_n
            vth0_p = -(svt + eff_p)
            if name == "tt" or (abs(dn) <= 1e-9 and abs(dp) <= 1e-9):
                return (
                    f"BSIM4，供电 {info['vdd']:g} V，基准角 SVT vth0 = {vth0_n:.4g} / {vth0_p:.4g} V"
                    f"（相对标称 vto 偏移 N {eff_n:+.4g} V / P {eff_p:+.4g} V），方阻倍率 {info['r']:g}。仅使用 Spectre。"
                )
            return (
                f"BSIM4，供电 {info['vdd']:g} V，有效阈值偏移（相对 TT）NMOS {dn:+.4g} V / PMOS |Vth| {dp:+.4g} V"
                f"（SVT vth0 = {vth0_n:.4g} / {vth0_p:.4g} V），方阻倍率 {info['r']:g}。仅使用 Spectre。"
            )
        return (
            f"BSIM4，供电 {info['vdd']:g} V，有效阈值偏移 NMOS {eff_n:+.4g} V / PMOS |Vth| {eff_p:+.4g} V，"
            f"方阻倍率 {info['r']:g}。仅使用 Spectre。"
        )
    if kind == "layer":
        text = f"OA 层号 {info['number']}，用途 drawing。"
        if "gds" in info:
            text += f" GDS layer/datatype 为 `{info['gds']}/{info['datatype']}`，颜色 `{info['color']}`，填充 `{info['fill']}`。"
        return text
    if kind == "drc":
        if info["operator"] == "disjoint":
            return f"**{' / '.join(info['layers'])}** · disjoint · **禁止重叠**"
        if info["operator"] == "exact_width":
            return f"**{' / '.join(info['layers'])}** · exact_width · 精确边长 **{info['min_um']:g} µm**"
        return f"**{' / '.join(info['layers'])}** · {info['operator']} · 最小值 **{info['min_um']:g} µm**"
    if kind == "symbol":
        values = ", ".join(f"{k}={v}" for k, v in info["cdf"].items())
        return f"端口顺序 `{' '.join(info['ports'])}` · CDF 默认值 `{values}` · 视图 `{', '.join(info['views'])}`"
    if kind == "pcell":
        return f"端口 `{info['ports']}` · 标记层 `{info['marker'] or '无'}`"
    if kind == "lvs":
        return info["recognition"].rstrip("。") + "。"
    if kind == "model":
        rows = []
        for c, params in info["corners"].items():
            data = "，".join(
                f"{k} = {v:g}" for k, v in params.items() if isinstance(v, (int, float))
            )
            rows.append(f"| {c.upper()} | {data} |")
        return "| 工艺角 | 模型参数 |\n| --- | --- |\n" + "\n".join(rows)
    return ""


def tech_info(spec):
    from .technology import contact_via_specs, resolve

    t = spec["technology"]
    routes, vias = resolve(spec)
    all_vias = {**contact_via_specs(spec), **vias}
    return dict(grid_um=t["grid_um"], dbu=t["dbu"], routes=routes, vias=all_vias)


def tech_tables(spec):
    info = tech_info(spec)
    lines = [
        "### 制造网格与布线",
        f"制造网格 {info['grid_um']:g} µm，每微米 {info['dbu']} DBU。以下尺寸均以 µm 计。",
        "| 层 | 优先方向 | 最小宽度 | 最小布线间距 |\n| --- | --- | --- | --- |\n"
        + "\n".join(
            f"| {k} | {v['direction']} | {v['width']} | {v['spacing']} |"
            for k, v in info["routes"].items()
        ),
        "### 标准通孔",
    ]
    for k, v in info["vias"].items():
        extra = (
            "；附加包围 "
            + "、".join(f"{layer} {enc:g}" for layer, enc in v["implants"])
            if v.get("implants")
            else ""
        )
        lines.append(
            f"**{k}**　{v['bottom']} → {v['cut']} → {v['top']}。单个方孔边长 {v['width']}，阵列孔间距 {v['spacing']}，下层包围 {v['lower']}，上层包围 {v['upper']}{extra}。"
        )
    return lines


def _load_live_acceptance(pdk, spec):
    """Inspect local verified/ACCEPTED snapshot honestly (never fabricate PASS for stale revision)."""
    import hashlib
    from tempfile import TemporaryDirectory

    from . import health
    from .build import generate
    from .workspace import state

    base = state(pdk) / "verified"
    pointer = base / "ACCEPTED"
    if not pointer.is_file():
        return dict(state="未验收", revision=None, matched=False, report={})
    acc_rev = pointer.read_text(encoding="utf-8").strip()
    release = base / acc_rev
    rpt_path = release / "report.json"
    if not rpt_path.is_file():
        return dict(state="验收快照损坏", revision=acc_rev, matched=False, report={})
    root = Path(__file__).resolve().parents[1]

    def _digest(folder):
        h = hashlib.sha256()
        for d, pat in [(folder, "*"), (root / "sdk", "*.py")]:
            for f in sorted(d.glob(pat)):
                if f.is_file():
                    h.update(f.name.encode() + b"\0" + f.read_bytes() + b"\0")
        return h.hexdigest()

    try:
        with TemporaryDirectory() as tmp:
            stage = Path(tmp)
            generate(spec, pdk.name, stage)
            (stage / "gate.json").write_text(
                json.dumps(health.gate_inputs(root, pdk), indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            cur_rev = _digest(stage)
        ev_rpt, ev_msg = health.evidence(pdk, cur_rev, _digest)
        if ev_rpt and ev_msg == "已匹配":
            return dict(state="已匹配", revision=cur_rev, matched=True, report=ev_rpt)
        return dict(state=ev_msg, revision=acc_rev, matched=False, report={})
    except (OSError, ValueError, KeyError, TypeError):
        return dict(state="待核验", revision=acc_rev, matched=False, report={})


def _parse_ota5_results(data, source_label, spec):
    """Build structured OTA5 quantitative verification table from a verification.json / gate payload."""
    if not isinstance(data, dict) or not data.get("pre"):
        return None
    drc = data.get("drc") or {}
    drc_total = len(drc) or len(spec["rules"])
    drc_clean = sum(1 for v in drc.values() if v == 0) if drc else 0
    pex = data.get("pex") or {}
    nets = pex.get("nets") or {}
    total_ff = pex.get("total_ff")
    area_ff = pex.get("area_estimate_ff")
    area_err_pct = (
        abs(total_ff - area_ff) / area_ff * 100.0
        if isinstance(total_ff, (int, float))
        and isinstance(area_ff, (int, float))
        and area_ff > 0
        else None
    )
    ctl = data.get("controls") or {}
    small_r_all = (data.get("small_R_tt_vout_V") or {}).get("ALL")
    tt_pre_vout = (data.get("pre") or {}).get("tt", {}).get("vout_V")
    small_r_dv_mv = (
        abs(small_r_all - tt_pre_vout) * 1000.0
        if isinstance(small_r_all, (int, float)) and isinstance(tt_pre_vout, (int, float))
        else None
    )
    extra_m2 = ctl.get("extra_m2_out_delta_ff")
    controls = [
        dict(
            id="narrow",
            label="M1 窄线反例 (0.5×M1.W)",
            passed=ctl.get("m1_width_rejected") is True,
            detail="Calibre DRC 拦截 M1.W 违规" if ctl.get("m1_width_rejected") else "未验证",
        ),
        dict(
            id="wrong_w",
            label="MOS 宽错配反例 (1.5×W1)",
            passed=ctl.get("mos_width_rejected") is True,
            detail="Calibre LVS 拦截属性错配" if ctl.get("mos_width_rejected") else "未验证",
        ),
        dict(
            id="no_tap",
            label="删除 PTAP 实体衬底接触",
            passed=ctl.get("missing_tap_rejected") is True,
            detail="Calibre LVS 拦截缺体接触" if ctl.get("missing_tap_rejected") else "未验证",
        ),
        dict(
            id="extra_m2",
            label="OUT 附加 1 µm M2 支路",
            passed=isinstance(extra_m2, (int, float)) and math.isclose(extra_m2, 0.12, abs_tol=0.0005),
            detail=f"xRC ΔC = +{extra_m2:.4f} fF（理论 +0.1200 fF）"
            if isinstance(extra_m2, (int, float))
            else "未验证",
        ),
        dict(
            id="small_r",
            label="TT 极小互连电阻回归 (0.1 mΩ)",
            passed=small_r_dv_mv is not None and small_r_dv_mv < 1.0,
            detail=f"ΔVout = {small_r_dv_mv:.3f} mV (< 1 mV)"
            if small_r_dv_mv is not None
            else "未验证",
        ),
    ]
    rows = []
    for c in ("tt", "ss", "ff"):
        pre = (data.get("pre") or {}).get(c)
        if not pre:
            continue
        post = (data.get("post") or {}).get(c) or {}
        rows.append(
            dict(
                corner=c.upper(),
                pre_gain_dB=pre.get("gain_dB"),
                post_gain_dB=post.get("gain_dB"),
                pre_ugf_MHz=pre.get("unity_MHz"),
                post_ugf_MHz=post.get("unity_MHz"),
                pre_vout_V=pre.get("vout_V"),
                post_vout_V=post.get("vout_V"),
                pre_idd_uA=pre.get("idd_uA"),
                post_idd_uA=post.get("idd_uA"),
            )
        )
    return dict(
        measured=True,
        source=source_label,
        backend=data.get("layout_backend", "oa"),
        drc_clean=drc_clean,
        drc_total=drc_total,
        lvs=data.get("lvs", "UNKNOWN"),
        pex_nets=len(nets),
        pex_total_ff=total_ff,
        pex_area_ff=area_ff,
        pex_area_err_pct=area_err_pct,
        inp_ff=(nets.get("INP") or {}).get("c_ff"),
        inn_ff=(nets.get("INN") or {}).get("c_ff"),
        controls=controls,
        controls_passed=sum(1 for x in controls if x["passed"]),
        corners=rows,
    )


def _parse_ring5_results(data, source_label, spec):
    """Build structured Ring5 quantitative results supporting both full pre+post and legacy schemas."""
    if not isinstance(data, dict) or not data:
        return None
    has_full = isinstance(data.get("pre"), dict)
    pre_map = data["pre"] if has_full else data
    post_map = data.get("post") if isinstance(data.get("post"), dict) else {}

    def _pick(mapping, corner, load):
        if not isinstance(mapping, dict):
            return {}
        flat = mapping.get(f"{corner}_{load}")
        if isinstance(flat, dict):
            return flat
        nested = mapping.get(corner)
        if isinstance(nested, dict):
            return nested.get(str(load)) or nested.get(f"{load}f") or {}
        return {}

    rows = []
    for c in ("tt", "ss", "ff"):
        for load in ("5", "20"):
            pre = _pick(pre_map, c, load)
            post = _pick(post_map, c, load)
            if not pre and not post:
                continue
            rows.append(
                dict(
                    corner=c.upper(),
                    load_ff=int(load),
                    pre_freq_GHz=pre.get("freq_GHz"),
                    post_freq_GHz=post.get("freq_GHz"),
                    pre_delay_ps=pre.get("delay_ps"),
                    post_delay_ps=post.get("delay_ps"),
                    duty=(post or pre).get("duty"),
                    low_V=(post or pre).get("low_V"),
                    high_V=(post or pre).get("high_V"),
                )
            )
    if not rows:
        return None
    drc = data.get("drc") if isinstance(data.get("drc"), dict) else None
    pex = data.get("pex") if isinstance(data.get("pex"), dict) else None
    ctl = data.get("controls") if isinstance(data.get("controls"), dict) else None
    return dict(
        measured=True,
        source=source_label,
        has_post=bool(post_map),
        drc_clean=sum(1 for v in drc.values() if v == 0) if drc else None,
        drc_total=len(drc) if drc else None,
        lvs=data.get("lvs"),
        pex_total_ff=pex.get("total_ff") if pex else None,
        controls=ctl,
        rows=rows,
    )


def qa_summary(pdk, spec, *, live=False):
    """Build single-source QA overview, domain breakdown, and measured E2E/acceptance results."""
    m = geom.metrics(spec)
    has_full_qa = bool(spec.get("technology") and spec.get("schematic"))
    corners_txt = "/".join(c.upper() for c in spec["corners"])
    n_rules = len(spec["rules"])
    n_layers = len(spec["layers"])
    n_mos = len(spec["mos"]) * 2
    n_res = len(spec["resistors"])
    n_cap = len(spec["capacitors"])

    live_acc = (
        _load_live_acceptance(pdk, spec)
        if live
        else dict(state="以本机实机门禁为准", revision=None, matched=False, report={})
    )
    matched_report = live_acc["report"] if live_acc["matched"] else None

    if not has_full_qa:
        domains = [
            dict(
                id="static",
                title="工艺定义、规则边界与手册一致性",
                modules=["spec", "rules", "manual"],
                what=(
                    f"校验 {n_layers} 个图层、{n_mos} 类 MOS 器件（{corners_txt} 角）及 {n_rules} 条几何规则的 "
                    "Schema、三点边界探针及单源手册完整性。"
                ),
                total=n_rules + len(spec["layers"]),
                passed=n_rules + len(spec["layers"]),
                failed=0,
                untested=0,
                status="静态通过",
                summary=f"{n_rules} 条规则边界模型 + {n_layers} 层定义与手册校验通过",
                cases=[],
            )
        ]
        return dict(
            full_suite=False,
            total_cases=domains[0]["total"],
            passed_cases=domains[0]["passed"],
            failed_cases=0,
            untested_cases=0,
            acceptance_state=live_acc["state"],
            acceptance_revision=live_acc["revision"],
            acceptance_matched=live_acc["matched"],
            static_ok=True,
            ted_digest=None,
            domains=domains,
            ota5=None,
            ring5=None,
            benchmarks=spec.get("benchmarks") or {},
        )

    from . import qa as qa_mod, technology, ted_pdk

    manifest_cases = qa_mod.manifest(spec, pdk.name, matched_report)
    by_mod = {}
    for cid, cinfo in manifest_cases.items():
        mod = cid.rsplit("/", 1)[0] if cid.startswith("e2e/") else cid.split("/")[0]
        by_mod.setdefault(mod, []).append(
            dict(
                id=cid,
                stimulus=cinfo["stimulus"],
                expected=cinfo["expected"],
                status=cinfo["status"],
            )
        )

    n_pkts = len(display.from_spec(spec, pdk.name)["entries"])
    routes, vias = technology.resolve(spec)
    n_vias = len(technology.contact_via_specs(spec)) + len(vias)
    n_circuits = len(technology.placements(spec))
    passive_parts = []
    if n_res:
        passive_parts.append("多晶硅电阻方阻倍率与多支路阻值")
    if n_cap:
        passive_parts.append("单/多层叠层 MOM 电容线性解析公式")
    passive_desc = ("；并核验" + "、".join(passive_parts)) if passive_parts else ""

    def _checked_in_e2e(sub):
        path = pdk / "qa/e2e" / sub / "verification.json"
        if not path.is_file() and not (pdk / "qa").is_dir():
            repo_path = Path(__file__).resolve().parents[1] / "pdks" / pdk.name / "qa/e2e" / sub / "verification.json"
            if repo_path.is_file():
                path = repo_path
        if not path.is_file():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    # Load OTA5 & Ring5 measured evidence honestly (never fabricate)
    ota5_raw, ota5_src = None, ""
    if matched_report and matched_report.get("ota5t"):
        ota5_raw, ota5_src = matched_report["ota5t"], "本机实机门禁实测"
    else:
        ota5_raw = _checked_in_e2e("ota5t")
        if ota5_raw:
            ota5_src = "随库实测基线"
    ota5_res = _parse_ota5_results(ota5_raw, ota5_src, spec)

    ring5_raw, ring5_src = None, ""
    if matched_report and matched_report.get("ring5"):
        ring5_raw, ring5_src = matched_report["ring5"], "本机实机门禁实测"
    else:
        ring5_raw = _checked_in_e2e("ring5")
        if ring5_raw:
            ring5_src = "随库实测基线"
    ring5_res = _parse_ring5_results(ring5_raw, ring5_src, spec)

    ted_live_ok = None
    ted_digest = None
    if live and (pdk / "ted").is_dir():
        ted_errs = ted_pdk.audit(pdk / "ted", spec, pdk.name)
        ted_live_ok = not ted_errs
        if ted_live_ok:
            ted_digest = ted_pdk.tree_digest(pdk / "ted")[0][:12]

    domain_defs = [
        (
            "oa_pcell",
            "OA 工艺库复开、PCell 与 CDF/符号",
            ["technology", "display", "pcell", "cdf", "symbol", "delivery"],
            (
                f"从独立目录 `INCLUDE oa/cds.lib` 复开并验证 `libInit.il` 自动加载全部 {n_pkts} 个显示包、"
                f"制造网格（{m['grid']:g} µm）与 {len(routes)} 层布线约束、{n_vias} 个标准接触/衬底/金属通孔、"
                "全部器件 4 种视图（`symbol`/`spectre`/`auCdl`/`auLvs`）与引脚顺序、"
                "CDF 默认值与交互回调（`opdkMosCB`/`opdkResCB`/`opdkMomCB`），以及 32 个 PCell 轴向实例的三阶段编辑与恢复。"
            ),
            f"{n_pkts} 显示包 · {n_vias} 标准通孔 · 32 PCell 轴向编辑恢复",
        ),
        (
            "model",
            "器件模型与多工艺角电学校验",
            ["model"],
            (
                f"在 27 °C 下覆盖 {corners_txt} 全部工艺角的 Spectre 扫描表征（输出 CSV/SVG）与独立锚点回归："
                f"校验 {n_mos} 类 MOS 的转移/输出/跨导/输出电导曲线与 `Ion` 饱和电流锚点{passive_desc}。"
            ),
            f"27 °C {corners_txt} 扫描曲线 + 独立 Spectre 锚点 (rel ≤ 1e-5)",
        ),
        (
            "drc_stream",
            "Calibre DRC 规则边界与 Stream 往返",
            ["drc", "stream"],
            (
                f"对全部 {n_rules} 条 DRC 规则执行 `below` / `equal` / `above` 三点边界探针"
                "（覆盖 `exact_width` 双侧违规、`disjoint` 重叠/相接/分离与延伸/盲区防护）"
                f"及全器件/全通孔 `stream_check` 版图零违规检查；并经 `strmout`/`strmin`/KLayout 逐层核验 {n_layers} 个图层的 GDS 几何往返。"
            ),
            f"{n_rules} 条规则 × 4 阶段边界探针 + {n_layers} 层 GDS 往返",
        ),
        (
            "lvs_netlist",
            "实体衬底 Calibre LVS 与网表比对",
            ["lvs", "netlist"],
            (
                f"直接使用 `oa/mapfile` 导出的原生端口文字（`datatype 2`），验证全部 {n_circuits} 个基准电路"
                "（含 `inv_lvt` 多指并联归并与三层通孔叠层 MOM）的 OCEAN/SI/vlink 网表一致性及无 `VIRTUAL CONNECT` 实体衬底 `LVS CORRECT`；"
                "并验证尺寸错配、删除 `PTAP` 实体衬底接触及短路/开路/体端误接反例必被拦截。"
            ),
            f"{n_circuits} 电路无虚拟连接 LVS CORRECT + 参数/删 PTAP/连通性反例",
        ),
        (
            "pex_design",
            "Calibre xRC 寄生提取与电路前后仿",
            ["pex", "design"],
            (
                "对实体衬底接触反相器执行三阶段 Calibre xRC（无 `Vtie` 虚拟体端源），校验总寄生电容与 GDS 合并金属面积估算误差 ≤ 1%、"
                "物理体端具备直流通路且叠加 `V1`/`M2` 支路后 RC 严格增大；并在全部工艺角完成基准电路与 `mirror12` 跨库多指电流镜前后仿。"
            ),
            f"零 Vtie 物理体端 xRC（面积比对 ≤ 1%）+ {corners_txt} 电流镜前后仿",
        ),
        (
            "ted",
            "TED TPDK 摘要审计与实机验证",
            ["ted"],
            (
                "离线重算 `ted/` 全量配置、规则、保护环、图层、器件、模型与 Calibre 产物的规范 SHA-256 树摘要并与 `ted/tpdk.json` 核验一致；"
                "本机具备 TED 运行时时，执行真实 TED 挂载、GDS 导出、宿主 KLayout 审计、Calibre DRC/LVS、OA PCell 与 Spectre 实机验证。"
            ),
            f"SHA-256 树摘要 {ted_digest}（离线通过）"
            if ted_digest
            else "离线 SHA-256 树摘要 + OA-TED 同源审计",
        ),
        (
            "e2e",
            "端到端电路全链路验收（OTA5 & Ring5）",
            ["e2e/ota5t", "e2e/ring5"],
            (
                "对 `ota5`（共扩散电流镜、2D 共质心差分对、紧致保护环与双侧全高 M3 电源轨）与 `ring5`（共扩散五级反相器阵列与上下实体 NTAP/PTAP 接触条）"
                "执行双后端（TED 默认 / OA 降级）版图生成、全量 Calibre DRC、实体衬底 LVS、零 `Vtie` xRC、TT/FF/SS 前后仿与对照实验验收。"
            ),
            (
                f"OTA5 随库实测 PASS（{ota5_res['drc_clean']}/{ota5_res['drc_total']} DRC、LVS {ota5_res['lvs']}、"
                f"xRC {ota5_res['pex_total_ff']:.2f} fF、{ota5_res['controls_passed']}/5 对照）"
                if ota5_res and isinstance(ota5_res.get("pex_total_ff"), (int, float))
                else f"OTA5（1 pF 前后仿 + 5 项对照）+ Ring5（5 fF/20 fF 三角验收）"
            ),
        ),
    ]

    domains = []
    for did, title, mods, what, default_summary in domain_defs:
        cases = []
        present_mods = []
        for mod in mods:
            if mod in by_mod:
                present_mods.append(mod)
                cases.extend(by_mod[mod])
        if not cases:
            continue
        n_tot = len(cases)
        n_pass = sum(1 for c in cases if c["status"] == "pass")
        n_fail = sum(1 for c in cases if c["status"] == "fail")
        n_unt = n_tot - n_pass - n_fail
        summary = default_summary
        if live_acc["matched"]:
            status = f"PASS ({n_pass}/{n_tot})" if n_fail == 0 and n_unt == 0 else f"FAIL ({n_fail} 失败)"
            if did == "ted":
                ted_v = (matched_report or {}).get("preflight", {}).get("ted_verify")
                if isinstance(ted_v, dict) and ted_v.get("ok"):
                    summary = f"离线审计 + TED 实机验证 PASS（{len(ted_v.get('checks', {}))} 项）"
        elif did == "ted" and ted_live_ok is True:
            status = "静态审计 PASS · 待实机门禁"
        elif did == "ted" and ted_live_ok is False:
            status = "静态审计 FAIL"
        elif did == "e2e" and ota5_res and ota5_res["lvs"] == "CORRECT" and ota5_res["drc_clean"] == ota5_res["drc_total"]:
            status = "OTA5 随库实测 PASS · 完整门禁待本机核验"
        else:
            status = (
                "静态契约通过 · 本机快照已过期"
                if live and live_acc["revision"] and not live_acc["matched"]
                else "静态契约通过 · 待本机运行门禁"
            )
        domains.append(
            dict(
                id=did,
                title=title,
                modules=present_mods,
                what=what,
                total=n_tot,
                passed=n_pass,
                failed=n_fail,
                untested=n_unt,
                status=status,
                summary=summary,
                cases=cases,
            )
        )

    total_cases = sum(d["total"] for d in domains)
    passed_cases = sum(d["passed"] for d in domains)
    failed_cases = sum(d["failed"] for d in domains)
    untested_cases = sum(d["untested"] for d in domains)
    return dict(
        full_suite=True,
        total_cases=total_cases,
        passed_cases=passed_cases,
        failed_cases=failed_cases,
        untested_cases=untested_cases,
        acceptance_state=live_acc["state"],
        acceptance_revision=live_acc["revision"],
        acceptance_matched=live_acc["matched"],
        static_ok=True,
        ted_digest=ted_digest,
        domains=domains,
        visuals=qa_assets(pdk, spec),
        ota5=ota5_res,
        ring5=ring5_res,
        benchmarks=spec.get("benchmarks") or {},
    )


def _qa_markdown(pdk, qa_data):
    """Render structured QA engineering summary, per-domain SVG diagrams, and quantitative results to Markdown."""
    lines = []
    vis = {v["id"]: v for v in qa_data.get("visuals") or ()}
    if qa_data["full_suite"]:
        if qa_data["acceptance_matched"]:
            ev_txt = f"本机实机门禁 **已匹配 PASS（{qa_data['passed_cases']}/{qa_data['total_cases']} 项）**"
        else:
            ev_txt = f"静态契约与手册审计通过（实机结果请运行 `python3 pdks/{pdk.name}/qa/run.py` 或 `python3 -m sdk qa {pdk.name} --missing` 查验）"
        lines.append(
            f"本工艺随库提供 **{qa_data['total_cases']} 项** 自动推导的 QA 验收用例，覆盖 **{len(qa_data['domains'])} 个工程验证域**。"
            f"离线查看计划可运行 `python3 pdks/{pdk.name}/qa/run.py --list`，完整实机验收运行 `tools/accept-pdk.sh {pdk.name}`。当前状态：{ev_txt}。"
        )
    else:
        lines.append(
            f"当前工艺尚未启用完整 Technology/Schematic 交付套件，离线 QA 覆盖 {qa_data['total_cases']} 项静态规则边界与文档完整性校验。"
        )
    if "overview" in vis:
        lines.append(f"![{vis['overview']['caption']}]({vis['overview']['path']})")

    lines.append("### QA 验证体系与分域汇总")
    tbl = [
        "| 验证域 | 验证内容（QA 做了什么） | 覆盖模块 | 用例数 | 状态与关键结果 |",
        "| --- | --- | --- | ---: | --- |",
    ]
    for d in qa_data["domains"]:
        mods = ", ".join(f"`{x}`" for x in d["modules"])
        tbl.append(
            f"| **{d['title']}** | {d['what']} | {mods} | {d['total']} | **{d['status']}** — {d['summary']} |"
        )
    lines.append("\n".join(tbl))

    dom_vis_map = {
        "oa_pcell": "technology",
        "model": "model",
        "drc_stream": "drc",
        "lvs_netlist": "lvs",
        "pex_design": "pex",
        "ted": "ted",
    }
    dom_visual_blocks = []
    for d in qa_data["domains"]:
        vid = dom_vis_map.get(d["id"])
        if vid and vid in vis:
            v = vis[vid]
            dom_visual_blocks.append(f"#### {d['title']}（{d['total']} 项 · {d['status']}）")
            dom_visual_blocks.append(f"{d['what']}\n\n![{v['caption']}]({v['path']})")
    if dom_visual_blocks:
        lines.append("### QA 分域验证图解")
        lines.extend(dom_visual_blocks)

    ota5 = qa_data.get("ota5")
    ring5 = qa_data.get("ring5")
    bm = qa_data.get("benchmarks") or {}
    if ota5 or ring5 or bm or "e2e_ota5" in vis or "e2e_ring5" in vis:
        lines.append("### 端到端电路量化验收结果")

    if ota5:
        err_txt = f"（相对面积估算偏差 {ota5['pex_area_err_pct']:.3f}%）" if ota5["pex_area_err_pct"] is not None else ""
        inp_txt = (
            f"，差分输入电容匹配 `INP={ota5['inp_ff']:.3f} fF` / `INN={ota5['inn_ff']:.3f} fF`"
            if isinstance(ota5["inp_ff"], (int, float)) and isinstance(ota5["inn_ff"], (int, float))
            else ""
        )
        lines.append(f"#### OTA5 五管单级运放（{ota5['source']} · 后端 `{ota5['backend']}`）")
        if "e2e_ota5" in vis:
            lines.append(f"![{vis['e2e_ota5']['caption']}]({vis['e2e_ota5']['path']})")
        lines.append(
            f"- **物理签核**：Calibre DRC **{ota5['drc_clean']}/{ota5['drc_total']} 零违规**；"
            f"无虚拟连接实体衬底 LVS **`{ota5['lvs']}`**；"
            f"零 `Vtie` Calibre xRC 提取 **{ota5['pex_nets']} 个网络**、总寄生电容 **{ota5['pex_total_ff']:.2f} fF**{err_txt}{inp_txt}。\n"
            f"- **五项对照实验（{ota5['controls_passed']}/5 PASS）**："
            + "；".join(
                f"{'PASS' if c['passed'] else 'PENDING'} `{c['id']}`（{c['detail']}）"
                for c in ota5["controls"]
            )
            + "。"
        )
        if ota5["corners"]:
            otbl = [
                "| 工艺角 | 前仿增益 (dB) | 后仿增益 (dB) | 前仿 UGF (MHz) | 后仿 UGF (MHz) | 前仿 Vout (V) | 后仿 Vout (V) | 前/后仿 Idd (µA) |",
                "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
            ]
            for r in ota5["corners"]:
                def _f(v, fmt):
                    return format(v, fmt) if isinstance(v, (int, float)) else "—"

                otbl.append(
                    f"| **{r['corner']}** | {_f(r['pre_gain_dB'], '.2f')} | {_f(r['post_gain_dB'], '.2f')} "
                    f"| {_f(r['pre_ugf_MHz'], '.2f')} | {_f(r['post_ugf_MHz'], '.2f')} "
                    f"| {_f(r['pre_vout_V'], '.4f')} | {_f(r['post_vout_V'], '.4f')} "
                    f"| {_f(r['pre_idd_uA'], '.2f')} / {_f(r['post_idd_uA'], '.2f')} |"
                )
            lines.append("\n".join(otbl))
    elif bm:
        lines.append("#### OTA5 五管单级运放（验收目标基准）")
        if "e2e_ota5" in vis:
            lines.append(f"![{vis['e2e_ota5']['caption']}]({vis['e2e_ota5']['path']})")
        otbl = [
            "| 工艺角 | 目标增益 (dB) | 目标 UGF (MHz) | 目标 Idd (µA) | 目标 Vout (V) | 门禁前后仿容差判据 |",
            "| --- | ---: | ---: | ---: | ---: | --- |",
        ]
        for c in ("tt", "ss", "ff"):
            if c not in bm:
                continue
            b = bm[c]
            otbl.append(
                f"| **{c.upper()}** | {b['gain_dB']} | {b['unity_MHz']} | {b['idd_uA']} | {b['vout_V']} | 前仿 ±0.5 dB / ±5%；后仿 ΔGain < 1 dB、UGF 降幅 < 5%、ΔVout < 100 mV |"
            )
        lines.append("\n".join(otbl))
    elif "e2e_ota5" in vis:
        lines.append("#### OTA5 五管单级运放")
        lines.append(f"![{vis['e2e_ota5']['caption']}]({vis['e2e_ota5']['path']})")

    if ring5:
        mode_txt = "前后仿" if ring5["has_post"] else "原理图前仿"
        lines.append(f"#### Ring5 五级环形振荡器（{ring5['source']} · {mode_txt}）")
        if "e2e_ring5" in vis:
            lines.append(f"![{vis['e2e_ring5']['caption']}]({vis['e2e_ring5']['path']})")
        if ring5["drc_total"] is not None or ring5["lvs"] or ring5["pex_total_ff"] is not None:
            parts = []
            if ring5["drc_total"] is not None:
                parts.append(f"Calibre DRC **{ring5['drc_clean']}/{ring5['drc_total']} 零违规**")
            if ring5["lvs"]:
                parts.append(f"LVS **`{ring5['lvs']}`**")
            if isinstance(ring5["pex_total_ff"], (int, float)):
                parts.append(f"xRC 总电容 **{ring5['pex_total_ff']:.2f} fF**")
            lines.append("- **物理签核**：" + "；".join(parts) + "。")
        rtbl = [
            "| 工艺角 | 负载 (fF/级) | 前仿频率 (GHz) | 后仿频率 (GHz) | 单级延迟 (ps) | 占空比 | 摆幅 (V) |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
        for r in ring5["rows"]:
            def _f(v, fmt):
                return format(v, fmt) if isinstance(v, (int, float)) else "—"

            delay_v = r["post_delay_ps"] if r["post_delay_ps"] is not None else r["pre_delay_ps"]
            swing = (
                f"{r['low_V']:.3f}–{r['high_V']:.3f}"
                if isinstance(r["low_V"], (int, float)) and isinstance(r["high_V"], (int, float))
                else "—"
            )
            duty = f"{r['duty'] * 100:.1f}%" if isinstance(r["duty"], (int, float)) else "—"
            rtbl.append(
                f"| **{r['corner']}** | {r['load_ff']} | {_f(r['pre_freq_GHz'], '.3f')} | {_f(r['post_freq_GHz'], '.3f')} | {_f(delay_v, '.1f')} | {duty} | {swing} |"
            )
        lines.append("\n".join(rtbl))
    elif bm:
        lines.append("#### Ring5 五级环形振荡器（验收目标基准）")
        if "e2e_ring5" in vis:
            lines.append(f"![{vis['e2e_ring5']['caption']}]({vis['e2e_ring5']['path']})")
        rtbl = [
            "| 工艺角 | 5 fF/级 频率 (GHz) | 5 fF 单级延迟 (ps) | 20 fF/级 频率 (GHz) | 20 fF 单级延迟 (ps) | 波形质量判据 |",
            "| --- | ---: | ---: | ---: | ---: | --- |",
        ]
        for c in ("tt", "ss", "ff"):
            if c not in bm:
                continue
            b = bm[c]
            d5 = 100.0 / b["f5"]
            d20 = 100.0 / b["f20"]
            rtbl.append(
                f"| **{c.upper()}** | {b['f5']} | {d5:.1f} | {b['f20']} | {d20:.1f} | ±5%，FF > TT > SS，5 fF > 20 fF，占空比 35–65%，摆幅 10–90% |"
            )
        lines.append("\n".join(rtbl))
    elif "e2e_ring5" in vis:
        lines.append("#### Ring5 五级环形振荡器")
        lines.append(f"![{vis['e2e_ring5']['caption']}]({vis['e2e_ring5']['path']})")
    return lines


def document(pdk, spec, texts, *, live=False):
    """Build the single canonical structured PDK document shared by Markdown, Web HTML, and PDF."""
    m = geom.metrics(spec)
    entries = list(inventory(spec))
    qa_data = qa_summary(pdk, spec, live=live)
    sec_list = []
    for i, (section, title) in enumerate(SECTIONS, 1):
        sec = dict(
            index=i,
            id=section,
            anchor=f"sec-{i}",
            title=title,
            prose=texts.get(section, "") if section in STATIC else "",
            items=[],
        )
        if section == "qa":
            sec["qa"] = qa_data
        if section == "history":
            sec["history"] = [
                dict(source_file=src, goal=req["goal"], origin=req["source"])
                for src, req in spec["history"].items()
            ]
        for kind, name, src, info in entries:
            if section != kind and (section, kind) not in [
                ("corner", "model"),
                ("pcell", "symbol"),
            ]:
                continue
            key = asset(kind, name)
            if not name:
                continue
            heading = name + {"symbol": " · symbol", "pcell": " · layout"}.get(kind, "")
            sec["items"].append(
                dict(
                    key=key,
                    kind=kind,
                    name=name,
                    heading=heading,
                    source_file=src,
                    prose=texts[key],
                    meta=metadata(kind, info, spec, name),
                    info=info,
                    image=f"manual/{key}.svg" if kind in ("pcell", "drc", "symbol") else None,
                )
            )
        if section == "layer" and spec.get("technology"):
            sec["tech"] = tech_info(spec)
            sec["display_packets"] = len(display.from_spec(spec, pdk.name)["entries"])
            if (pdk / "manual/display.svg").is_file():
                sec["display_svg"] = "manual/display.svg"
        if section == "validation":
            sec["e2e_gallery"] = e2e_assets(pdk)
            if spec.get("benchmarks"):
                sec["benchmarks"] = spec["benchmarks"]
            sec["audit_hint"] = f"本机验收状态可用 `python3 -m sdk audit {pdk.name} --missing` 查询。"
        sec_list.append(sec)

    display_packets = (
        len(display.from_spec(spec, pdk.name)["entries"])
        if spec.get("technology")
        else 0
    )
    stats = dict(
        pdk=pdk.name,
        node=node_label(spec),
        vdd=supply(spec),
        min_l_um=m["po_w"],
        default_l_um=geom.parse_um(default_mos_l(spec)),
        grid_um=m["grid"],
        dbu=spec["technology"].get("dbu", 1000) if spec.get("technology") else 1000,
        layers=len(spec["layers"]),
        display_packets=display_packets,
        metals=len(m["metals"]),
        corners=len(spec["corners"]),
        rules=len(spec["rules"]),
        devices=len(spec["mos"]) * 2 + len(spec["resistors"]) + len(spec["capacitors"]),
        qa_cases=qa_data["total_cases"],
        metrics=m,
        resistors=spec.get("resistors", {}),
        capacitors=spec.get("capacitors", {}),
        corner_r={c: d["r"] for c, d in spec["corners"].items()},
    )
    return dict(
        pdk=pdk.name,
        title=f"{pdk.name} 工艺设计手册",
        subtitle=f"文档规范 v1 · {len(spec['layers'])} 个图层 · {len(spec['corners'])} 个工艺角 · {len(spec['rules'])} 条 DRC 规则",
        stats=stats,
        sections=sec_list,
    )


def render(pdk, spec, texts):
    """Render Markdown PDK.md from the single-source canonical document model."""
    doc = document(pdk, spec, texts, live=False)
    out = [f"# {doc['title']}", doc["subtitle"]]
    out.append(
        "　".join(f"[{s['index']} {s['title']}](#{s['anchor']})" for s in doc["sections"])
    )
    for sec in doc["sections"]:
        out.extend([f'<a id="{sec["anchor"]}"></a>', f"## {sec['index']}. {sec['title']}"])
        if sec["id"] in STATIC:
            out.append(f"<!-- pdk:{sec['id']} -->\n{sec['prose']}\n<!-- /pdk -->")
        if sec["id"] == "qa" and sec.get("qa"):
            out.extend(_qa_markdown(pdk, sec["qa"]))
        if sec["id"] == "history":
            for h in sec.get("history", ()):
                goal_text = h["goal"].strip().rstrip("。.")
                origin_text = h["origin"].strip().rstrip("。.")
                sep = " " if origin_text and origin_text[0].isascii() and origin_text[0].isalnum() else ""
                out.append(f"**`{h['source_file']}`**　{goal_text}。来源为{sep}{origin_text}。")
        for item in sec["items"]:
            out.append(f"### {item['heading']}")
            out.append(f"<!-- pdk:{item['key']} -->\n{item['prose']}\n<!-- /pdk -->")
            out.append(item["meta"])
            if item["image"]:
                out.append(f"![{item['name']} 结构与尺寸]({item['image']})")
        if sec.get("tech"):
            out.extend(tech_tables(spec))
        if sec.get("e2e_gallery"):
            out.append("### 端到端电路实测截图（原理图 · 版图 · 波形）")
            for grp in sec["e2e_gallery"]:
                out.append(f"#### {grp['title']}")
                out.append(grp["description"])
                for img in grp["images"]:
                    out.append(f"![{img['caption']}]({img['path']})")
        if sec.get("audit_hint"):
            out.append(sec["audit_hint"])
    return "\n\n".join(out) + "\n"


def command(pdk, args):
    spec = load(pdk / "requests")
    if args.check:
        errors, texts = audit(pdk / "manual", spec)
    else:
        errors, texts = audit(pdk / "manual", spec, _skip_qa_svg=True)
        if not errors and qa_expected(spec):
            generate_qa_svgs(pdk, spec)
            errors, texts = audit(pdk / "manual", spec)
    output = pdk / "PDK.md"
    pdf_out = None
    html_out = None
    if not errors and not args.check:
        content = render(pdk, spec, texts)
        with NamedTemporaryFile(mode="w", encoding="utf-8", delete=False, dir=pdk) as f:
            f.write(content)
        temp = Path(f.name)
        temp.chmod(0o644)
        temp.replace(output)
        if getattr(args, "pdf", False):
            from . import portal

            pdf_target = args.pdf if isinstance(args.pdf, Path) else (pdk / "PDK.pdf")
            portal.render_pdf(pdk, spec, texts, pdf_target)
            pdf_out = str(pdf_target)
        if getattr(args, "html", None):
            from . import portal

            html_target = Path(args.html).resolve()
            html_target.parent.mkdir(parents=True, exist_ok=True)
            prefix = "" if html_target.parent == pdk.resolve() else (pdk.resolve().as_uri() + "/")
            pdf_ref = "PDK.pdf" if html_target.parent == pdk.resolve() else ((pdk.resolve() / "PDK.pdf").as_uri())
            html_target.write_text(
                portal.render_html(
                    pdk, spec, texts, asset_prefix=prefix, pdf_href=pdf_ref, live=False
                ),
                encoding="utf-8",
            )
            html_out = str(html_target)
    result = dict(
        pdk=pdk.name,
        ok=not errors,
        errors=errors,
        output=None if errors or args.check else str(output),
        pdf=pdf_out,
        html=html_out,
    )
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    elif errors:
        print(f"手册资料有 {len(errors)} 个问题，未写入文档。请补齐 manual 下的文件。")
        print(*errors, sep="\n")
    else:
        extras = " ".join(x for x in (result["output"], pdf_out, html_out) if x)
        print("手册资料完整", extras)
    if errors:
        raise SystemExit(1)


def _adapt_passage(kind, name, text, pdk_name, spec, template_name="mini"):
    """Adapt an inherited passage from template PDK to target PDK name and process metrics."""
    m = geom.metrics(spec)
    node = node_label(spec)
    vdd = supply(spec)
    l_def = default_mos_l(spec)
    if pdk_name != template_name:
        text = re.sub(rf"\b{re.escape(template_name)}\b", pdk_name, text)
    if kind == "overview":
        text = re.sub(r"\b\d+\s*nm\b", node, text)
        text = re.sub(r"标称供电\s*[0-9.]+\s*V", f"标称供电 {vdd:g} V", text)
        text = re.sub(r"PO\.W\s*=\s*[0-9.]+\s*µm", f"PO.W = {m['po_w']:g} µm", text)
        text = re.sub(r"（如\s*`1u`、`[^`]+`）", f"（如 `1u`、`{l_def}`）", text)
        text = re.sub(r"制造网格\s*[0-9.]+\s*µm", f"制造网格 {m['grid']:g} µm", text)
    elif kind == "usage" and pdk_name != "mini":
        text = re.sub(
            r"手工复现源码包时运行\s*`python3 -m sdk package [^`]+`\s*与\s*`python3 -m sdk install`。",
            f"独立空目录重建并核对产物时运行 `python3 -m sdk reproduce {pdk_name} --oa`。",
            text,
        )
    elif kind == "validation" and pdk_name != "mini":
        text = text.replace(
            "**SDK 单元测试与源码包重建**：验证规则引擎、几何生成器、CDF 回调、Calibre SVRF、MIT 源码 ZIP 打包/安装与空目录复建。",
            "**SDK 单元测试与独立复建**：验证规则引擎、几何生成器、CDF 回调、Calibre SVRF、MIT 来源声明摘要校验与空目录独立复建。",
        )
    elif kind == "layer":
        rule = spec["rules"].get(f"{name}.W")
        if rule and rule[0] == "exact_width":
            w_val = f"{float(rule[-1]):g}"
            text = re.sub(r"[0-9.]+\s*[×x]\s*[0-9.]+\s*µm", f"{w_val} × {w_val} µm", text)
        route = spec.get("technology", {}).get("routes", {}).get(name)
        if route:
            want_cn = "竖向优先布线" if route["direction"] == "vertical" else "横向优先布线"
            text = re.sub(r"[横竖]向优先布线", want_cn, text)
    elif kind == "pcell":
        if name.startswith(("nch", "pch")):
            text = re.sub(r"(默认[^）\n]*\bl=)[0-9.]+[a-zA-Z]*", rf"\g<1>{l_def}", text)
        elif name in spec.get("capacitors", {}):
            text = re.sub(r"指宽与指距均为\s*[0-9.]+\s*µm", f"指宽与指距均为 {m['mom_fw']:g} µm", text)
    elif kind == "model" and name in spec.get("capacitors", {}):
        edge = float(spec["capacitors"][name]["edge_ff_um"])
        c1 = round(3.0 * (4.0 - m["mom_fw"]) * edge, 6)
        c3 = round(3.0 * c1, 6)
        text = re.sub(r"l_um\s*[−-]\s*[0-9.]+", f"l_um − {m['mom_fw']:g}", text)
        text = re.sub(r"单层默认下例约\s*[0-9.]+\s*fF", f"单层默认下例约 {c1:g} fF", text)
        text = re.sub(r"三层叠层约\s*[0-9.]+\s*fF", f"三层叠层约 {c3:g} fF", text)
    return text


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
                if ext == "md":
                    text = _adapt_passage(kind, name, text, pdk.name, spec, template.name)
                target.write_text(text)
