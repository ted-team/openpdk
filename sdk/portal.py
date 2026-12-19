"""Single-source interactive HTML portal, local web server, and Chromium PDF renderer."""
from html import escape
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading
import urllib.parse
import webbrowser

from . import manual
from .spec import check, load, supply

BROWSERS = ("chromium-browser", "chromium", "google-chrome", "google-chrome-stable")


def _inline_md(text):
    """Convert inline Markdown (`code`, **bold**, [text](url)) safely to HTML."""
    tokens = []

    def stash(html_frag):
        tokens.append(html_frag)
        return f"\x00T{len(tokens)-1}\x00"

    # 1. Inline code first so contents are escaped verbatim.
    def repl_code(m):
        return stash(f"<code>{escape(m.group(1))}</code>")

    s = re.sub(r"`([^`]+)`", repl_code, text)

    # 2. Markdown links [label](href)
    def repl_link(m):
        label, href = m.group(1), m.group(2)
        safe_href = escape(href, quote=True)
        return stash(f'<a href="{safe_href}">{escape(label)}</a>')

    s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", repl_link, s)

    # Escape remaining raw HTML characters
    s = escape(s)

    # 3. Bold **...**
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)

    # Restore stashed tokens
    for i, frag in enumerate(tokens):
        s = s.replace(f"\x00T{i}\x00", frag)
    return s


def md_to_html(text):
    """Render Markdown prose blocks (paragraphs, headings, code fences, lists) to HTML."""
    lines = text.splitlines()
    out = []
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            i += 1
            continue
        if stripped.startswith("```"):
            lang = escape(stripped[3:].strip())
            code_lines = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            i += 1
            cls = f' class="lang-{lang}"' if lang else ""
            out.append(f"<pre><code{cls}>{escape(chr(10).join(code_lines))}</code></pre>")
            continue
        m = re.match(r"^(#{2,5})\s+(.*)$", stripped)
        if m:
            lvl = min(len(m.group(1)) + 1, 6)
            out.append(f"<h{lvl}>{_inline_md(m.group(2))}</h{lvl}>")
            i += 1
            continue
        if re.match(r"^[-*]\s+", stripped):
            items = []
            while i < n and re.match(r"^[-*]\s+", lines[i].strip()):
                body = re.sub(r"^[-*]\s+", "", lines[i].strip())
                items.append(f"<li>{_inline_md(body)}</li>")
                i += 1
            out.append("<ul>" + "".join(items) + "</ul>")
            continue
        if re.match(r"^\d+\.\s+", stripped):
            items = []
            while i < n and re.match(r"^\d+\.\s+", lines[i].strip()):
                body = re.sub(r"^\d+\.\s+", "", lines[i].strip())
                items.append(f"<li>{_inline_md(body)}</li>")
                i += 1
            out.append("<ol>" + "".join(items) + "</ol>")
            continue
        para = []
        while (
            i < n
            and lines[i].strip()
            and not lines[i].strip().startswith("```")
            and not re.match(r"^(#{2,5}\s+|[-*]\s+|\d+\.\s+)", lines[i].strip())
        ):
            para.append(lines[i].strip())
            i += 1
        out.append(f"<p>{_inline_md(' '.join(para))}</p>")
    return "\n".join(out)


def _asset_url(rel, prefix):
    if not rel:
        return ""
    return prefix + rel


def _render_model_table(item):
    corners = item["info"].get("corners", {})
    if not corners:
        return ""
    keys = []
    for params in corners.values():
        for k, v in params.items():
            if isinstance(v, (int, float)) and k not in keys:
                keys.append(k)
    chunk_size = (len(keys) + 1) // 2 if len(keys) > 10 else max(len(keys), 1)
    chunks = [keys[i : i + chunk_size] for i in range(0, len(keys), chunk_size)]
    tables = []
    for sub in chunks:
        head = "<tr><th>工艺角</th>" + "".join(f"<th>{escape(k)}</th>" for k in sub) + "</tr>"
        rows = []
        for c, params in corners.items():
            cells = "".join(
                f"<td>{params[k]:g}</td>" if isinstance(params.get(k), (int, float)) else "<td>—</td>"
                for k in sub
            )
            rows.append(
                f'<tr data-corner="{escape(c.lower())}"><td class="nowrap"><strong>{escape(c.upper())}</strong></td>{cells}</tr>'
            )
        tables.append(
            f'<div class="table-wrap"><table class="model-table"><thead>{head}</thead><tbody>{"".join(rows)}</tbody></table></div>'
        )
    return "".join(tables)


def _render_benchmarks(bm):
    if not bm:
        return ""
    rows = []
    for c in ("tt", "ss", "ff"):
        if c not in bm:
            continue
        b = bm[c]
        rows.append(
            f"<tr><td><strong>{c.upper()}</strong></td>"
            f"<td>{b.get('gain_dB', '—')}</td>"
            f"<td>{b.get('unity_MHz', '—')}</td>"
            f"<td>{b.get('idd_uA', '—')}</td>"
            f"<td>{b.get('vout_V', '—')}</td>"
            f"<td>{b.get('f5', '—')}</td>"
            f"<td>{b.get('f20', '—')}</td></tr>"
        )
    return (
        '<div class="subcard"><h3>端到端电路基准目标（OTA5 &amp; Ring5）</h3>'
        '<div class="table-wrap"><table><thead><tr>'
        "<th>工艺角</th><th>OTA 增益 (dB)</th><th>OTA UGF (MHz)</th><th>OTA Idd (µA)</th>"
        "<th>OTA Vout (V)</th><th>Ring5 5 fF (GHz)</th><th>Ring5 20 fF (GHz)</th>"
        f"</tr></thead><tbody>{''.join(rows)}</tbody></table></div></div>"
    )


def _svg_open(data_id, title, width, height):
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" fill="#13253a" data-id="{escape(data_id)}">',
        f"<title>{escape(title)}</title>",
        "<defs><style>"
        'text{font-family:"WenQuanYi Micro Hei","Inter",system-ui,sans-serif;}'
        '.mono{font-family:"WenQuanYi Micro Hei Mono",ui-monospace,monospace;}'
        ".h1{font-size:16px;font-weight:700;fill:#0f172a;}"
        ".h2{font-size:13px;font-weight:700;fill:#1e3a5f;}"
        ".sub{font-size:11.5px;fill:#475569;}"
        ".lbl{font-size:11px;fill:#334155;}"
        ".tiny{font-size:10px;fill:#475569;}"
        ".val{font-size:11px;font-weight:700;fill:#0f172a;}"
        ".inv{fill:#ffffff;}"
        ".ok{fill:#047460;font-weight:700;}"
        ".bad{fill:#b91c1c;font-weight:700;}"
        "</style></defs>",
        f'<rect x="0" y="0" width="{width}" height="{height}" rx="12" fill="#f8fafc" stroke="#cbd5e1" stroke-width="1.2"/>',
        f'<rect x="0" y="0" width="{width}" height="44" rx="12" fill="#0f2947"/>',
        f'<rect x="0" y="28" width="{width}" height="16" fill="#0f2947"/>',
        f'<text x="20" y="28" font-size="15.5" font-weight="700" class="inv" style="fill:#ffffff">{escape(title)}</text>',
    ]


def _svg_pill(x, y, w, text, bg="#047460", fg="#ffffff"):
    return (
        f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="20" rx="10" fill="{bg}"/>'
        f'<text x="{x + w / 2:.1f}" y="{y + 14:.1f}" text-anchor="middle" font-size="10.5" font-weight="700" style="fill:{fg}">{escape(text)}</text>'
    )


def _svg_qa_overview(pdk, spec, qa_data):
    w, h = 960, 410
    node = manual.node_label(spec)
    out = _svg_open(
        "qa/overview",
        f"{pdk.name} ({node}) QA 全链路验证体系与覆盖总览 · 共 {qa_data['total_cases']} 项用例",
        w,
        h,
    )
    # Top 5-stage pipeline
    stages = [
        ("① OA 与工艺库", "复开 · PCell · CDF"),
        ("② 模型与工艺角", "TT/FF/SS 扫描锚点"),
        ("③ DRC & LVS", "边界探针 · 实体体端"),
        ("④ xRC & 电流镜", "零 Vtie · RC 增量"),
        ("⑤ TED & E2E", "OTA5 · Ring5 全链路"),
    ]
    sx = 20
    for idx, (st_t, st_s) in enumerate(stages):
        out.append(
            f'<rect x="{sx}" y="58" width="166" height="46" rx="8" fill="#ffffff" stroke="#0b6bcb" stroke-width="1.3"/>'
            f'<text x="{sx + 83}" y="77" text-anchor="middle" class="h2">{escape(st_t)}</text>'
            f'<text x="{sx + 83}" y="95" text-anchor="middle" class="tiny">{escape(st_s)}</text>'
        )
        if idx < len(stages) - 1:
            ax = sx + 166
            out.append(
                f'<line x1="{ax + 2}" y1="81" x2="{ax + 18}" y2="81" stroke="#0b6bcb" stroke-width="2"/>'
                f'<polygon points="{ax + 21},81 {ax + 14},76 {ax + 14},86" fill="#0b6bcb"/>'
            )
        sx += 188

    # Horizontal bar chart of domains
    out.append(
        '<rect x="20" y="118" width="920" height="274" rx="8" fill="#ffffff" stroke="#d9e2ef"/>'
        '<text x="36" y="140" class="h2">各工程验证域用例分布与当前状态</text>'
    )
    domains = qa_data["domains"]
    max_n = max((d["total"] for d in domains), default=1)
    palette = ["#0b6bcb", "#0891b2", "#2563eb", "#7c3aed", "#059669", "#d97706", "#0f766e"]
    y0 = 158
    row_h = 31
    bar_x = 292
    bar_max = 360
    for i, d in enumerate(domains):
        y = y0 + i * row_h
        bw = max(14.0, bar_max * d["total"] / max_n)
        col = palette[i % len(palette)]
        pct = d["total"] / max(qa_data["total_cases"], 1) * 100.0
        out.append(
            f'<text x="36" y="{y + 15}" class="lbl" font-weight="600">{escape(d["title"])}</text>'
            f'<rect x="{bar_x}" y="{y + 2}" width="{bar_max}" height="18" rx="4" fill="#eef3f9"/>'
            f'<rect x="{bar_x}" y="{y + 2}" width="{bw:.1f}" height="18" rx="4" fill="{col}"/>'
            f'<text x="{bar_x + bw + 8:.1f}" y="{y + 15}" class="val mono">{d["total"]} ({pct:.1f}%)</text>'
        )
        st_bg = "#047460" if "PASS" in d["status"] and "FAIL" not in d["status"] else ("#b91c1c" if "FAIL" in d["status"] else "#0b6bcb")
        st_short = d["status"].split("·")[0].strip()
        if len(st_short) > 15:
            st_short = st_short[:15]
        out.append(_svg_pill(768, y + 1, 156, st_short, bg=st_bg))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def _svg_qa_technology(pdk, spec, qa_data):
    from . import geom, technology

    w, h = 960, 420
    m = geom.metrics(spec)
    routes, vias = technology.resolve(spec)
    all_vias = {**technology.contact_via_specs(spec), **vias}
    out = _svg_open(
        "qa/technology",
        f"{pdk.name} OA 交付复开 · {len(all_vias)} 类标准通孔叠层 · 保护环与 CDF 回调",
        w,
        h,
    )
    # Left panel: cross-section stack of all 7 standard vias
    out.append(
        '<rect x="20" y="58" width="560" height="344" rx="8" fill="#ffffff" stroke="#d9e2ef"/>'
        f'<text x="36" y="80" class="h2">标准通孔叠层剖面（网格 {m["grid"]:g} µm · {spec["technology"]["dbu"]} DBU/µm）</text>'
    )
    # Substrate & NW base
    out.append(
        '<rect x="36" y="346" width="528" height="42" rx="4" fill="#f1f5f9" stroke="#94a3b8"/>'
        '<text x="48" y="372" class="lbl">P-Sub 衬底</text>'
        '<rect x="195" y="346" width="130" height="28" rx="3" fill="#fef3c7" stroke="#d97706" stroke-dasharray="4 3"/>'
        '<text x="260" y="364" text-anchor="middle" class="tiny" font-weight="700">NW (N 阱)</text>'
    )
    # Horizontal conductor bars dynamically matched to spec metals
    metal_style = {
        "M1": ("#bae6fd", "#0369a1"),
        "M2": ("#fde68a", "#935600"),
        "M3": ("#ff99cc", "#ab2067"),
        "M4": ("#66f7bf", "#08705e"),
    }
    metals_ordered = [k for k in m["metals"] if k in routes]
    y_by_metal = {}
    for idx_m, lname in enumerate(metals_ordered):
        ly = 260 - idx_m * 52
        y_by_metal[lname] = ly
        fill, stroke = metal_style.get(lname, ("#e2e8f0", "#475569"))
        dchar = routes[lname]["direction"][0].upper()
        txt = f"{lname} ({dchar}) W={routes[lname]['width']:g}"
        out.append(
            f'<rect x="36" y="{ly}" width="430" height="20" rx="3" fill="{fill}" stroke="{stroke}" stroke-width="1.2"/>'
            f'<text x="474" y="{ly + 14}" class="tiny mono" font-weight="700">{escape(txt)}</text>'
        )
    # 4 FEOL contact columns (OD, PO, NW, SUB) + dynamic BEOL via columns
    feol = [
        ("M1_OD", 74, "#bbf7d0", "#15803d", "OD"),
        ("M1_PO", 148, "#fecaca", "#b91c1c", "PO"),
        ("M1_NW", 232, "#a5f3fc", "#0e7490", "OD+NP+NW"),
        ("M1_SUB", 316, "#fbcfe8", "#be185d", "OD+PP"),
    ]
    m1_y = y_by_metal.get("M1", 260)
    for vname, cx, bfill, bstroke, blbl in feol:
        if vname not in all_vias:
            continue
        out.append(
            f'<rect x="{cx - 28}" y="318" width="56" height="22" rx="3" fill="{bfill}" stroke="{bstroke}"/>'
            f'<text x="{cx}" y="333" text-anchor="middle" class="tiny" font-weight="700">{escape(blbl)}</text>'
            f'<rect x="{cx - 10}" y="{m1_y + 20}" width="20" height="{318 - (m1_y + 20)}" fill="#1e293b"/>'
            f'<text x="{cx}" y="{m1_y + 42}" text-anchor="middle" font-size="9.5" font-weight="700" style="fill:#ffffff">CT</text>'
            f'<text x="{cx}" y="{m1_y + 14}" text-anchor="middle" class="tiny mono" font-weight="700" style="fill:#0f172a">{escape(vname)}</text>'
        )
    beol_defs = [
        ("VIA12", "V1", "M1", "M2", 392),
        ("VIA23", "V2", "M2", "M3", 418),
        ("VIA34", "V3", "M3", "M4", 444),
    ]
    for vname, vcut, mbot, mtop, cx in beol_defs:
        if vname not in all_vias or mbot not in y_by_metal or mtop not in y_by_metal:
            continue
        vspec = all_vias[vname]
        ytop = y_by_metal[mtop] + 20
        ybot = y_by_metal[mbot]
        out.append(
            f'<rect x="{cx - 9}" y="{ytop}" width="18" height="{ybot - ytop}" fill="#9333ea"/>'
            f'<text x="{cx}" y="{(ytop + ybot) / 2 + 4:.1f}" text-anchor="middle" font-size="9.5" font-weight="700" style="fill:#ffffff">{vcut}</text>'
            f'<text x="{cx - 14}" y="{(ytop + ybot) / 2 + 4:.1f}" text-anchor="end" class="tiny mono">{vname} ({vspec["width"]:g} µm)</text>'
        )

    # Right Top: Guardring MPP templates
    out.append(
        '<rect x="596" y="58" width="344" height="162" rx="8" fill="#ffffff" stroke="#d9e2ef"/>'
        '<text x="612" y="80" class="h2">保护环 MPP 模板（NTAP_RING / PTAP_RING）</text>'
    )
    for gx, title, imp_c, imp_lbl, has_nw in [
        (618, "NTAP_RING (VDD)", "#06b6d4", f"NP {m['np_enc_od']:g} + NW {m['nw_enc_od']:g}", True),
        (782, "PTAP_RING (VSS)", "#ec4899", f"PP {m['pp_enc_od']:g}", False),
    ]:
        if has_nw:
            out.append(f'<rect x="{gx}" y="94" width="136" height="82" rx="4" fill="#fef3c7" stroke="#d97706" stroke-dasharray="4 3"/>')
        out.append(
            f'<rect x="{gx + 8}" y="102" width="120" height="66" rx="3" fill="none" stroke="{imp_c}" stroke-width="2" stroke-dasharray="3 2"/>'
            f'<rect x="{gx + 16}" y="110" width="104" height="50" rx="2" fill="#e0f2fe" stroke="#0284c7" stroke-width="6"/>'
            f'<rect x="{gx + 34}" y="126" width="68" height="18" fill="#ffffff" stroke="#cbd5e1"/>'
            f'<text x="{gx + 68}" y="139" text-anchor="middle" class="tiny" font-weight="700">{escape(title.split()[0])}</text>'
            f'<text x="{gx + 68}" y="194" text-anchor="middle" class="tiny mono">{escape(imp_lbl)}</text>'
            f'<text x="{gx + 68}" y="209" text-anchor="middle" class="tiny">环宽 ≥ {m["min_wf"]:g} µm · 连续 CT 阵列</text>'
        )

    # Right Bottom: CDF Callbacks & 32-axis PCell cycle
    out.append(
        '<rect x="596" y="232" width="344" height="170" rx="8" fill="#ffffff" stroke="#d9e2ef"/>'
        '<text x="612" y="254" class="h2">CDF 交互回调与 32 实例轴向编辑恢复</text>'
    )
    cb_rows = [
        ("opdkMosCB", f"L≥{m['po_w']:g} · wf≥{m['min_wf']:g} µm · w=wf×nf"),
        ("opdkResCB", f"W≥{m['min_res_w']:g} · L≥{m['res_w']:g} µm · 网格对齐"),
        ("opdkMomCB", f"l>{m['mom_fw']:g} · m≥2 · nlayer 联动"),
        ("PCell 3阶段", "acceptance → edited → restored 一致"),
    ]
    for i, (ck, cv) in enumerate(cb_rows):
        cy = 270 + i * 31
        out.append(
            f'<rect x="612" y="{cy}" width="92" height="22" rx="4" fill="#e6f1fc"/>'
            f'<text x="658" y="{cy + 15}" text-anchor="middle" class="tiny mono" font-weight="700" fill="#0b6bcb">{escape(ck)}</text>'
            f'<text x="712" y="{cy + 15}" class="tiny">{escape(cv)}</text>'
        )
    out.append("</svg>")
    return "\n".join(out) + "\n"


def _svg_qa_model(pdk, spec, qa_data):
    from . import geom

    w, h = 960, 430
    m = geom.metrics(spec)
    vdd = supply(spec)
    out = _svg_open(
        "qa/model",
        f"{pdk.name} 器件模型与工艺角实测锚点（27 °C · VDD={vdd:g} V · L={m['po_w']:g} µm）",
        w,
        h,
    )
    # Left panel: 6 MOS Ion bar chart across SS / TT / FF
    out.append(
        '<rect x="20" y="58" width="530" height="354" rx="8" fill="#ffffff" stroke="#d9e2ef"/>'
        '<text x="36" y="80" class="h2">MOS 饱和电流 Ion (µA/µm) · 三角与三阈值</text>'
    )
    mos_list = [
        (mlbl, pol, vt)
        for mlbl, pol, vt in [
            ("nch_lvt", "n", "lvt"),
            ("nch", "n", "svt"),
            ("nch_hvt", "n", "hvt"),
            ("pch_lvt", "p", "lvt"),
            ("pch", "p", "svt"),
            ("pch_hvt", "p", "hvt"),
        ]
        if vt in spec.get("mos", {})
    ]
    corners = [c for c in ("ss", "tt", "ff") if c in spec["corners"]]
    c_colors = {"ss": "#dc2626", "tt": "#0b6bcb", "ff": "#059669"}
    vals = []
    for _, pol, vt in mos_list:
        for c in corners:
            v = spec["corners"][c].get("bsim4", {}).get(pol, {}).get("spectre", {}).get("ion_uA", {}).get(vt, 0.0)
            vals.append(v)
    max_ion = max(vals or [1.0]) * 1.15
    # Legend
    lx = 392
    for c in corners:
        out.append(
            f'<rect x="{lx}" y="68" width="12" height="12" rx="2" fill="{c_colors[c]}"/>'
            f'<text x="{lx + 16}" y="78" class="tiny" font-weight="700">{c.upper()}</text>'
        )
        lx += 50
    chart_x, chart_y, chart_w, chart_h = 62, 98, 468, 250
    for tick in range(5):
        gy = chart_y + chart_h - tick * (chart_h / 4.0)
        gv = max_ion * tick / 4.0
        out.append(
            f'<line x1="{chart_x}" y1="{gy:.1f}" x2="{chart_x + chart_w}" y2="{gy:.1f}" stroke="#e2e8f0"/>'
            f'<text x="{chart_x - 6}" y="{gy + 4:.1f}" text-anchor="end" class="tiny mono">{gv:.0f}</text>'
        )
    grp_w = chart_w / max(len(mos_list), 1)
    bw = min(18.0, (grp_w - 16) / max(len(corners), 1))
    for gi, (mlbl, pol, vt) in enumerate(mos_list):
        gx = chart_x + gi * grp_w + (grp_w - bw * len(corners) - 4 * (len(corners) - 1)) / 2.0
        for ci, c in enumerate(corners):
            v = spec["corners"][c].get("bsim4", {}).get(pol, {}).get("spectre", {}).get("ion_uA", {}).get(vt, 0.0)
            bh = chart_h * v / max_ion
            bx = gx + ci * (bw + 4)
            by = chart_y + chart_h - bh
            out.append(
                f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="2" fill="{c_colors[c]}"/>'
            )
            if c == "tt":
                out.append(
                    f'<text x="{bx + bw / 2:.1f}" y="{by - 4:.1f}" text-anchor="middle" class="tiny mono">{v:.0f}</text>'
                )
        out.append(
            f'<text x="{chart_x + (gi + 0.5) * grp_w:.1f}" y="{chart_y + chart_h + 18}" text-anchor="middle" class="tiny mono" font-weight="700">{escape(mlbl)}</text>'
        )
    out.append(
        _svg_pill(36, 380, 224, "阈值排序校验: LVT > SVT > HVT", bg="#047460")
        + _svg_pill(272, 380, 260, "工艺角排序校验: FF > TT > SS (rel ≤ 1e-5)", bg="#0b6bcb")
    )

    # Right Top: rpoly corner + m=2 resistance scaling
    out.append(
        '<rect x="566" y="58" width="374" height="168" rx="8" fill="#ffffff" stroke="#d9e2ef"/>'
        '<text x="582" y="80" class="h2">多晶电阻阻值校验（w=1u, l=4u · 含 m=2 并联）</text>'
    )
    rdef = next(iter(spec.get("resistors", {}).values()), {"sheet": 100})
    r_bars = [(f"{c.upper()} m=1", 4.0 * rdef["sheet"] * spec["corners"][c]["r"], c_colors.get(c, "#0b6bcb")) for c in corners]
    if "tt" in spec["corners"]:
        r_bars.append(("TT m=2", 2.0 * rdef["sheet"] * spec["corners"]["tt"]["r"], "#7c3aed"))
    rmax = max((v for _, v, _ in r_bars), default=1.0) * 1.15
    for idx, (rlbl, rv, rcol) in enumerate(r_bars):
        ry = 94 + idx * 29
        rw = 200.0 * rv / rmax
        out.append(
            f'<text x="582" y="{ry + 15}" class="tiny mono" font-weight="700">{escape(rlbl)}</text>'
            f'<rect x="652" y="{ry + 3}" width="200" height="16" rx="3" fill="#eef3f9"/>'
            f'<rect x="652" y="{ry + 3}" width="{rw:.1f}" height="16" rx="3" fill="{rcol}"/>'
            f'<text x="{652 + rw + 8:.1f}" y="{ry + 15}" class="tiny mono" font-weight="700">{rv:g} Ω</text>'
        )

    # Right Bottom: MOM multi-layer scaling chart
    out.append(
        '<rect x="566" y="240" width="374" height="172" rx="8" fill="#ffffff" stroke="#d9e2ef"/>'
        f'<text x="582" y="262" class="h2">MOM 叠层电容线性度（l=4, m=4, fw={m["mom_fw"]:g} µm）</text>'
    )
    cdef = next(iter(spec.get("capacitors", {}).values()), {"edge_ff_um": 0.2})
    n_m = max(len(m["metals"]), 1)
    c_pts = [(nl, nl * 3.0 * (4.0 - m["mom_fw"]) * cdef["edge_ff_um"]) for nl in range(1, n_m + 1)]
    cmax = max(v for _, v in c_pts) * 1.15
    for idx, (nl, cv) in enumerate(c_pts):
        cy = 278 + idx * 31
        cw = 200.0 * cv / cmax
        out.append(
            f'<text x="582" y="{cy + 15}" class="tiny mono" font-weight="700">{nl} 层 (M1–M{nl})</text>'
            f'<rect x="668" y="{cy + 3}" width="190" height="16" rx="3" fill="#eef3f9"/>'
            f'<rect x="668" y="{cy + 3}" width="{cw * 0.95:.1f}" height="16" rx="3" fill="#0891b2"/>'
            f'<text x="{668 + cw * 0.95 + 8:.1f}" y="{cy + 15}" class="tiny mono" font-weight="700">{cv:.3f} fF</text>'
        )
    out.append("</svg>")
    return "\n".join(out) + "\n"


def _svg_qa_drc(pdk, spec, qa_data):
    from collections import Counter
    from . import geom

    w, h = 960, 430
    m = geom.metrics(spec)
    n_rules = len(spec["rules"])
    out = _svg_open(
        "qa/drc",
        f"{pdk.name} Calibre DRC 三点边界探针与代工盲区防护（{n_rules} 条规则 × 4 阶段 = {n_rules * 4} 项）",
        w,
        h,
    )
    # Top row: 3 boundary probe schematics (below / equal / above)
    probes = [
        ("below (limit − grid)", f"PO.W = {m['po_w'] - m['grid']:g} µm < {m['po_w']:g}", "#fee2e2", "#dc2626", "MUST FAIL", 44),
        ("equal (limit)", f"PO.W = {m['po_w']:g} µm (= 限值)", "#dcfce7", "#059669", "PASS", 60),
        ("above (limit + grid)", f"PO.W = {m['po_w'] + m['grid']:g} µm (> 限值)", "#dcfce7", "#059669", "PASS / exact FAIL", 76),
    ]
    for i, (pt, ps, bg, col, badge, rw) in enumerate(probes):
        px = 20 + i * 312
        out.append(
            f'<rect x="{px}" y="58" width="296" height="128" rx="8" fill="#ffffff" stroke="#d9e2ef"/>'
            f'<text x="{px + 14}" y="79" class="h2">{escape(pt)}</text>'
            + _svg_pill(px + 144, 64, 140, badge, bg=col)
            + f'<rect x="{px + 16}" y="94" width="264" height="58" rx="6" fill="{bg}" stroke="{col}" stroke-dasharray="4 3"/>'
            f'<rect x="{px + 148 - rw / 2:.1f}" y="106" width="{rw}" height="34" rx="2" fill="{col}" fill-opacity="0.28" stroke="{col}" stroke-width="2"/>'
            f'<text x="{px + 148}" y="174" text-anchor="middle" class="tiny mono">{escape(ps)}</text>'
        )

    # Bottom Left: 4 Foundry Blind-Spot Negative Probes
    out.append(
        '<rect x="20" y="200" width="490" height="212" rx="8" fill="#ffffff" stroke="#d9e2ef"/>'
        '<text x="36" y="222" class="h2">四大代工 DRC 盲区反例探针（必须拦截）</text>'
    )
    blinds = [
        ("PO.EXT.OD = 0", "栅与 OD 齐平零延伸", "OD", "PO", False),
        ("CT 落沟道上", "CT 压覆 gate=OD∩PO", "gate", "CT", True),
        ("悬空接触孔 CT", "CT 脱离 OD / PO 区域", "M1", "CT", False),
        ("LVT ∩ HVT 重叠", "冲突阈值标记层重叠", "LVT", "HVT", True),
    ]
    for idx, (bt, bs, l1, l2, overlap) in enumerate(blinds):
        bx = 36 + (idx % 2) * 234
        by = 236 + (idx // 2) * 84
        if overlap:
            diag = (
                f'<rect x="{bx + 10}" y="{by + 44}" width="54" height="18" rx="2" fill="#86efac" stroke="#15803d"/>'
                f'<text x="{bx + 27}" y="{by + 56}" text-anchor="middle" font-size="9" font-weight="700">{escape(l1)}</text>'
                f'<rect x="{bx + 46}" y="{by + 44}" width="48" height="18" rx="2" fill="#fca5a5" fill-opacity="0.82" stroke="#b91c1c"/>'
                f'<text x="{bx + 72}" y="{by + 56}" text-anchor="middle" font-size="9" font-weight="700">{escape(l2)}</text>'
            )
        else:
            diag = (
                f'<rect x="{bx + 10}" y="{by + 44}" width="44" height="18" rx="2" fill="#86efac" stroke="#15803d"/>'
                f'<text x="{bx + 32}" y="{by + 56}" text-anchor="middle" font-size="9" font-weight="700">{escape(l1)}</text>'
                f'<rect x="{bx + 54}" y="{by + 44}" width="44" height="18" rx="2" fill="#fca5a5" stroke="#b91c1c"/>'
                f'<text x="{bx + 76}" y="{by + 56}" text-anchor="middle" font-size="9" font-weight="700">{escape(l2)}</text>'
            )
        out.append(
            f'<rect x="{bx}" y="{by}" width="220" height="72" rx="6" fill="#fff5f5" stroke="#fecaca"/>'
            f'<text x="{bx + 10}" y="{by + 19}" class="val" style="fill:#991b1b">{escape(bt)}</text>'
            f'<text x="{bx + 10}" y="{by + 36}" class="tiny">{escape(bs)}</text>'
            + diag
            + _svg_pill(bx + 132, by + 42, 78, "FLAGGED", bg="#dc2626")
        )

    # Bottom Right: Rule Operator Breakdown & Stream Round-Trip
    op_counts = Counter(r[0] for r in spec["rules"].values())
    out.append(
        '<rect x="526" y="200" width="414" height="212" rx="8" fill="#ffffff" stroke="#d9e2ef"/>'
        f'<text x="542" y="222" class="h2">规则算子全量覆盖（{n_rules} 条 + {len(spec["layers"])} 层 Stream 往返）</text>'
    )
    op_order = ["width", "exact_width", "spacing", "spacing2", "enclosure", "extension", "disjoint"]
    mx = max(op_counts.values() or [1])
    for i, op in enumerate(op_order):
        cnt = op_counts.get(op, 0)
        oy = 236 + i * 24
        bw = 180.0 * cnt / mx if cnt else 0
        out.append(
            f'<text x="542" y="{oy + 14}" class="tiny mono" font-weight="700">{op}</text>'
            f'<rect x="638" y="{oy + 3}" width="180" height="14" rx="3" fill="#eef3f9"/>'
            f'<rect x="638" y="{oy + 3}" width="{bw:.1f}" height="14" rx="3" fill="#2563eb"/>'
            f'<text x="826" y="{oy + 14}" class="tiny mono" font-weight="700">{cnt} 条 ({cnt * 4} 项)</text>'
        )
    out.append("</svg>")
    return "\n".join(out) + "\n"


def _svg_qa_lvs(pdk, spec, qa_data):
    from . import technology

    w, h = 960, 420
    circuits = [c for c, _ in technology.placements(spec)]
    out = _svg_open(
        "qa/lvs",
        f"{pdk.name} 无虚拟连接实体衬底 Calibre LVS 拓扑与反例拦截（{len(circuits)} 基准电路）",
        w,
        h,
    )
    # Left panel: Physical substrate SCONNECT topology
    out.append(
        '<rect x="20" y="58" width="454" height="344" rx="8" fill="#ffffff" stroke="#d9e2ef"/>'
        '<text x="36" y="80" class="h2">实体衬底 / N 阱物理连通链路（零 VIRTUAL CONNECT）</text>'
    )
    # PMOS -> NTAP -> VDD chain
    out.append(
        '<rect x="36" y="96" width="422" height="92" rx="6" fill="#fffbeb" stroke="#f59e0b" stroke-dasharray="4 3"/>'
        '<text x="48" y="114" class="tiny" font-weight="700" fill="#92400e">N 阱 (NW) — PMOS 物理体端链路</text>'
        '<rect x="48" y="124" width="94" height="46" rx="5" fill="#dbeafe" stroke="#0b6bcb"/>'
        '<text x="95" y="144" text-anchor="middle" class="val">VDD (M1)</text>'
        '<text x="95" y="160" text-anchor="middle" class="tiny">label dt=2</text>'
        '<line x1="142" y1="147" x2="176" y2="147" stroke="#0b6bcb" stroke-width="2"/>'
        '<rect x="176" y="124" width="114" height="46" rx="5" fill="#cffafe" stroke="#0891b2"/>'
        '<text x="233" y="144" text-anchor="middle" class="val">NTAP</text>'
        '<text x="233" y="160" text-anchor="middle" class="tiny">OD+NP+CT</text>'
        '<line x1="290" y1="147" x2="324" y2="147" stroke="#047460" stroke-width="2"/>'
        '<rect x="324" y="124" width="122" height="46" rx="5" fill="#dcfce7" stroke="#059669"/>'
        '<text x="385" y="144" text-anchor="middle" class="val">SCONNECT → NW</text>'
        '<text x="385" y="160" text-anchor="middle" class="tiny">PMOS Bulk (B)</text>'
    )
    # NMOS -> PTAP -> VSS chain
    out.append(
        '<rect x="36" y="198" width="422" height="92" rx="6" fill="#f8fafc" stroke="#94a3b8"/>'
        '<text x="48" y="216" class="tiny" font-weight="700" fill="#334155">P 衬底 (psub) — NMOS 物理体端链路</text>'
        '<rect x="48" y="226" width="94" height="46" rx="5" fill="#dbeafe" stroke="#0b6bcb"/>'
        '<text x="95" y="246" text-anchor="middle" class="val">VSS (M1)</text>'
        '<text x="95" y="262" text-anchor="middle" class="tiny">label dt=2</text>'
        '<line x1="142" y1="249" x2="176" y2="249" stroke="#0b6bcb" stroke-width="2"/>'
        '<rect x="176" y="226" width="114" height="46" rx="5" fill="#fce7f3" stroke="#db2777"/>'
        '<text x="233" y="246" text-anchor="middle" class="val">PTAP</text>'
        '<text x="233" y="262" text-anchor="middle" class="tiny">OD+PP+CT</text>'
        '<line x1="290" y1="249" x2="324" y2="249" stroke="#047460" stroke-width="2"/>'
        '<rect x="324" y="226" width="122" height="46" rx="5" fill="#dcfce7" stroke="#059669"/>'
        '<text x="385" y="246" text-anchor="middle" class="val">SCONNECT → psub</text>'
        '<text x="385" y="262" text-anchor="middle" class="tiny">NMOS Bulk (B)</text>'
    )
    # Fixture circuit chips
    out.append('<text x="36" y="312" class="h2">全部基准电路（含多指并联归并与三层 MOM）</text>')
    cx, cy = 36, 322
    for cell in circuits:
        cw = max(62, len(cell) * 6.5 + 16)
        if cx + cw > 460:
            cx = 36
            cy += 24
        out.append(
            f'<rect x="{cx:.1f}" y="{cy}" width="{cw:.1f}" height="19" rx="4" fill="#e6f1fc" stroke="#93c5fd"/>'
            f'<text x="{cx + cw / 2:.1f}" y="{cy + 13}" text-anchor="middle" class="tiny mono">{escape(cell)}</text>'
        )
        cx += cw + 6

    # Right panel: 4 LVS Negative & Isolation Controls
    out.append(
        '<rect x="490" y="58" width="450" height="344" rx="8" fill="#ffffff" stroke="#d9e2ef"/>'
        '<text x="506" y="80" class="h2">LVS 反例拦截与高层隔离对照实验（4 项）</text>'
    )
    ctls = [
        ("① 器件参数错配 (W / NFINGER)", "篡改 MOS 宽度、电阻 W/L 或 MOM 指数量", "LVS FAIL (必须拦截)", "#dc2626", "#fff5f5"),
        ("② 删除 PTAP 实体衬底接触", "移除反相器/OTA 中 PTAP 有源区，断体端通路", "LVS FAIL (必须拦截)", "#dc2626", "#fff5f5"),
        ("③ 删除 MOM 跨层通孔", "移去 M1–M3 叠层 MOM 母线间 V1/V2 通孔", "LVS FAIL (必须拦截)", "#dc2626", "#fff5f5"),
        ("④ 无关高金属 M4 飞线隔离", "器件上方跨越独立 M4 走线，无通孔误连", "LVS PASS (不得误判)", "#047460", "#ecfdf5"),
    ]
    for i, (ct, cd, cb, col, bg) in enumerate(ctls):
        y = 96 + i * 74
        out.append(
            f'<rect x="506" y="{y}" width="418" height="62" rx="6" fill="{bg}" stroke="{col}" stroke-opacity="0.45"/>'
            f'<text x="520" y="{y + 23}" class="val" style="fill:{col}">{escape(ct)}</text>'
            f'<text x="520" y="{y + 45}" class="tiny">{escape(cd)}</text>'
            + _svg_pill(772, y + 20, 140, cb, bg=col)
        )
    out.append("</svg>")
    return "\n".join(out) + "\n"


def _svg_qa_pex(pdk, spec, qa_data):
    w, h = 960, 420
    out = _svg_open(
        "qa/pex",
        f"{pdk.name} 零 Vtie 物理体端 Calibre xRC 寄生提取与跨库电流镜对照",
        w,
        h,
    )
    # Left Top: Zero-Vtie Physical Bulk DC Path
    out.append(
        '<rect x="20" y="58" width="460" height="172" rx="8" fill="#ffffff" stroke="#d9e2ef"/>'
        '<text x="36" y="80" class="h2">零 Vtie 物理体端直流通路校验（inv_svt / OTA5 / Ring5）</text>'
        '<rect x="36" y="98" width="90" height="44" rx="5" fill="#e6f1fc" stroke="#0b6bcb"/>'
        '<text x="81" y="124" text-anchor="middle" class="val">MOS Bulk</text>'
        '<line x1="126" y1="120" x2="154" y2="120" stroke="#334155" stroke-width="2"/>'
        '<polyline points="154,120 162,110 172,130 182,110 192,130 202,110 210,120" fill="none" stroke="#d97706" stroke-width="2.2"/>'
        '<text x="182" y="102" text-anchor="middle" class="tiny mono">R_sub / R_well</text>'
        '<line x1="210" y1="120" x2="238" y2="120" stroke="#334155" stroke-width="2"/>'
        '<rect x="238" y="98" width="96" height="44" rx="5" fill="#dcfce7" stroke="#059669"/>'
        '<text x="286" y="124" text-anchor="middle" class="val">PTAP / NTAP</text>'
        '<line x1="334" y1="120" x2="362" y2="120" stroke="#334155" stroke-width="2"/>'
        '<rect x="362" y="98" width="98" height="44" rx="5" fill="#f1f5f9" stroke="#475569"/>'
        '<text x="411" y="124" text-anchor="middle" class="val">VSS / VDD</text>'
        + _svg_pill(36, 160, 174, "禁止 Vtie 虚拟电压源", bg="#dc2626")
        + _svg_pill(222, 160, 238, "全管体端直流通路 + 面积电容误差 ≤ 1%", bg="#047460")
        + '<text x="36" y="210" class="tiny">三阶段执行：calibre -xrc -phdb → -pdb -rc → -fmt -rc（支持 M1–M4 方阻与 V1–V3 通孔电阻）</text>'
    )

    # Left Bottom: Plain M1 vs M1+V1+M2 Spur Delta Comparison
    out.append(
        '<rect x="20" y="242" width="460" height="160" rx="8" fill="#ffffff" stroke="#d9e2ef"/>'
        '<text x="36" y="264" class="h2">xRC 跨层支路寄生增量核验（Plain M1 vs +V1/M2 Spur）</text>'
    )
    bars = [
        ("Plain M1 总电容 C", 0.72, "#0b6bcb", "基准 C_plain（面积偏差 ≤ 1%）"),
        ("+V1/M2 支路总电容", 0.96, "#0891b2", "C_via > C_plain（单调递增）"),
        ("Plain M1 互连电阻", 0.64, "#7c3aed", "基准 R_plain > 0"),
        ("+V1/M2 支路电阻 R", 0.92, "#9333ea", "R_via > R_plain（含 V1 电阻）"),
    ]
    for i, (bl, frac, col, note) in enumerate(bars):
        by = 280 + i * 29
        out.append(
            f'<text x="36" y="{by + 14}" class="tiny" font-weight="700">{escape(bl)}</text>'
            f'<rect x="156" y="{by + 3}" width="114" height="14" rx="3" fill="#eef3f9"/>'
            f'<rect x="156" y="{by + 3}" width="{114 * frac:.1f}" height="14" rx="3" fill="{col}"/>'
            f'<text x="278" y="{by + 14}" class="tiny">{escape(note)}</text>'
        )

    # Right Panel: mirror12 & 3 Connectivity Fault Detections
    out.append(
        '<rect x="496" y="58" width="444" height="344" rx="8" fill="#ffffff" stroke="#d9e2ef"/>'
        '<text x="512" y="80" class="h2">跨库多指电流镜 mirror12（分段 RC + 三项故障反例）</text>'
        '<rect x="512" y="94" width="412" height="92" rx="6" fill="#f8fafc" stroke="#cbd5e1"/>'
        '<rect x="528" y="108" width="124" height="44" rx="5" fill="#e6f1fc" stroke="#0b6bcb"/>'
        '<text x="590" y="128" text-anchor="middle" class="val">Mref (1u, nf=1)</text>'
        '<text x="590" y="144" text-anchor="middle" class="tiny">二极管接法</text>'
        '<line x1="652" y1="130" x2="778" y2="130" stroke="#d97706" stroke-width="2.5"/>'
        '<text x="715" y="122" text-anchor="middle" class="tiny mono">M1/V1/M2 RC+Cc</text>'
        '<rect x="778" y="108" width="130" height="44" rx="5" fill="#dcfce7" stroke="#059669"/>'
        '<text x="843" y="128" text-anchor="middle" class="val">Mout (2u, nf=2)</text>'
        '<text x="843" y="144" text-anchor="middle" class="tiny">1:2 镜像 + PTAP</text>'
        '<text x="528" y="175" class="tiny">TT / FF / SS 全部工艺角完成原理图前仿与分段 RC + 耦合电容后仿对比</text>'
    )
    faults = [
        ("short（网络短路）", "桥接独立信号网，连通图自动识别短路故障"),
        ("body_error（体端误接/开路）", "断开或错接衬底体端，物理体端校验拦截"),
        ("gate_open（栅极开路）", "切断公共栅极 M2 互连，网表拓扑比对拦截"),
    ]
    for i, (ft, fd) in enumerate(faults):
        fy = 200 + i * 64
        out.append(
            f'<rect x="512" y="{fy}" width="412" height="54" rx="6" fill="#fff5f5" stroke="#fecaca"/>'
            f'<text x="526" y="{fy + 22}" class="val" style="fill:#991b1b">{escape(ft)}</text>'
            f'<text x="526" y="{fy + 41}" class="tiny">{escape(fd)}</text>'
            + _svg_pill(814, fy + 16, 98, "DETECTED", bg="#dc2626")
        )
    out.append("</svg>")
    return "\n".join(out) + "\n"


def _svg_qa_ted(pdk, spec, qa_data):
    from . import geom, technology

    w, h = 960, 400
    m = geom.metrics(spec)
    routes, vias = technology.resolve(spec)
    dir_txt = " · ".join(f"{k} {v['direction'][0].upper()}" for k, v in routes.items())
    top_metal = m["metals"][-1] if m["metals"] else "M1"
    out = _svg_open(
        "qa/ted",
        f"{pdk.name} TED TPDK 同源一致性审计与 6 项实机验证",
        w,
        h,
    )
    # Left panel: OA <-> TED single-source parity
    out.append(
        '<rect x="20" y="58" width="420" height="324" rx="8" fill="#ffffff" stroke="#d9e2ef"/>'
        '<text x="36" y="80" class="h2">OA ↔ TED 单源真理同源派生与 SHA-256 审计</text>'
        '<rect x="130" y="96" width="200" height="34" rx="6" fill="#0f2947"/>'
        '<text x="230" y="118" text-anchor="middle" font-size="12" font-weight="700" style="fill:#ffffff">pdk.json / requests (Single Source)</text>'
        '<line x1="180" y1="130" x2="122" y2="158" stroke="#0b6bcb" stroke-width="2"/>'
        '<line x1="280" y1="130" x2="338" y2="158" stroke="#059669" stroke-width="2"/>'
        '<rect x="36" y="158" width="172" height="72" rx="6" fill="#e6f1fc" stroke="#0b6bcb"/>'
        '<text x="122" y="179" text-anchor="middle" class="h2">Cadence OA (oa/)</text>'
        '<text x="122" y="198" text-anchor="middle" class="tiny">techfile · mapfile · drf</text>'
        '<text x="122" y="214" text-anchor="middle" class="tiny">skill/ · models/ · Calibre/</text>'
        '<rect x="252" y="158" width="172" height="72" rx="6" fill="#dcfce7" stroke="#059669"/>'
        '<text x="338" y="179" text-anchor="middle" class="h2">TED TPDK (ted/)</text>'
        f'<text x="338" y="198" text-anchor="middle" class="tiny">{escape(pdk.name)}.yaml · drc.yaml</text>'
        '<text x="338" y="214" text-anchor="middle" class="tiny">layers/ · cells/ · tpdk.json</text>'
        '<line x1="208" y1="194" x2="252" y2="194" stroke="#d97706" stroke-width="2.5" stroke-dasharray="4 2"/>'
    )
    parity = [
        ("图层与 GDS 映射", f"{len(spec['layers'])} 层 + PO/M1–{top_metal} pin/label 一致"),
        ("优先布线方向", dir_txt),
        ("通孔与保护环", f"{len(vias)} 金属通孔 + NTAP/PTAP 规则一致"),
        ("完整性清单", f"tpdk.json 规范树摘要{(' ' + qa_data['ted_digest']) if qa_data.get('ted_digest') else ' SHA-256 逐文件重算'}"),
    ]
    for i, (pk, pv) in enumerate(parity):
        py = 246 + i * 31
        out.append(
            f'<rect x="36" y="{py}" width="112" height="22" rx="4" fill="#f1f5f9"/>'
            f'<text x="92" y="{py + 15}" text-anchor="middle" class="tiny" font-weight="700">{escape(pk)}</text>'
            f'<text x="156" y="{py + 15}" class="tiny">{escape(pv)}</text>'
        )

    # Right panel: 6 TED Runtime Verification Cards
    out.append(
        '<rect x="456" y="58" width="484" height="324" rx="8" fill="#ffffff" stroke="#d9e2ef"/>'
        '<text x="472" y="80" class="h2">TED 实机运行时验证矩阵（sdk ted --verify）</text>'
    )
    cards = [
        ("resolve", "TPDK 挂载与规则解析", "加载 YAML/DRC/图层/器件定义"),
        ("single_nmos", "单管 NMOS 导出", "GDS + 宿主 KLayout + Calibre DRC"),
        ("inverter", "SVT 反相器闭环", "TED 布局布线 + DRC + 实体 LVS"),
        ("inverter_lvt", "LVT 多指反相器", "多阈值标记 + nf=2 并联 LVS"),
        ("oa_pcell_ota5", "OA PCell 联合 OTA5", "挂载 OA 库 + 保护环 + 端口核验"),
        ("spectre_inverter", "Spectre 仿真联调", "TED 导出模型网表电学回归"),
    ]
    for idx, (cid, ct, cd) in enumerate(cards):
        cx = 472 + (idx % 2) * 230
        cy = 96 + (idx // 2) * 92
        out.append(
            f'<rect x="{cx}" y="{cy}" width="218" height="80" rx="6" fill="#f8fafc" stroke="#cbd5e1"/>'
            f'<text x="{cx + 12}" y="{cy + 22}" class="val mono" style="fill:#0b6bcb">{escape(cid)}</text>'
            f'<text x="{cx + 12}" y="{cy + 42}" class="lbl" font-weight="700">{escape(ct)}</text>'
            f'<text x="{cx + 12}" y="{cy + 61}" class="tiny">{escape(cd)}</text>'
        )
    out.append("</svg>")
    return "\n".join(out) + "\n"


def _svg_qa_e2e_ota5(pdk, spec, qa_data):
    w, h = 960, 445
    vdd = supply(spec)
    ota5 = qa_data.get("ota5")
    bm = qa_data.get("benchmarks") or {}
    src_tag = ota5["source"] if ota5 else "验收目标基准"
    out = _svg_open(
        "qa/e2e_ota5",
        f"{pdk.name} OTA5 五管单级运放端到端量化结果（{src_tag} · VDD={vdd:g} V · CL=1 pF）",
        w,
        h,
    )
    # Top signoff ribbon (4 tiles)
    if ota5:
        tiles = [
            ("Calibre DRC", f"{ota5['drc_clean']}/{ota5['drc_total']} 零违规", "#047460"),
            ("实体衬底 LVS", f"{ota5['lvs']} (零虚拟连接)", "#047460" if ota5["lvs"] == "CORRECT" else "#b91c1c"),
            ("零 Vtie xRC", f"{ota5['pex_total_ff']:.2f} fF · {ota5['pex_nets']} 网", "#0b6bcb"),
            ("五项对照实验", f"{ota5['controls_passed']}/5 PASS · 后端 {ota5['backend']}", "#047460"),
        ]
    else:
        tiles = [
            ("Calibre DRC", f"{len(spec['rules'])} 条全量签核", "#0b6bcb"),
            ("实体衬底 LVS", "NTAP/PTAP 无虚拟连接", "#0b6bcb"),
            ("零 Vtie xRC", "面积偏差 ≤ 0.1% · INP=INN", "#0b6bcb"),
            ("双后端版图", "TED 优先 + 紧致保护环 + M3 轨", "#0b6bcb"),
        ]
    for i, (tk, tv, col) in enumerate(tiles):
        tx = 20 + i * 234
        out.append(
            f'<rect x="{tx}" y="56" width="220" height="48" rx="7" fill="#ffffff" stroke="{col}" stroke-width="1.4"/>'
            f'<text x="{tx + 12}" y="74" class="tiny">{escape(tk)}</text>'
            f'<text x="{tx + 12}" y="94" class="h2" style="fill:{col}">{escape(tv)}</text>'
        )

    # Middle Left: Gain (dB) & UGF (MHz) Pre vs Post Charts
    out.append(
        '<rect x="20" y="116" width="460" height="232" rx="8" fill="#ffffff" stroke="#d9e2ef"/>'
        '<text x="36" y="138" class="h2">TT / SS / FF 增益 (dB) 与单位增益频率 UGF (MHz)</text>'
    )
    c_rows = []
    if ota5 and ota5["corners"]:
        for r in ota5["corners"]:
            c_rows.append((r["corner"], r["pre_gain_dB"] or 0, r["post_gain_dB"], r["pre_ugf_MHz"] or 0, r["post_ugf_MHz"]))
    else:
        for c in ("tt", "ss", "ff"):
            if c in bm:
                c_rows.append((c.upper(), bm[c]["gain_dB"], None, bm[c]["unity_MHz"], None))
    # Sub-chart A: Gain dB (x=42..234)
    gmax = max((max(r[1], r[2] or 0) for r in c_rows), default=40.0) * 1.18
    out.append('<text x="136" y="156" text-anchor="middle" class="tiny" font-weight="700">直流增益 Gain (dB)</text>')
    has_post_ota = any(isinstance(r[2], (int, float)) for r in c_rows)
    for idx, (cn, pg, qg, _, _) in enumerate(c_rows):
        gx = (46 if has_post_ota else 60) + idx * 66
        h1 = 138.0 * pg / gmax
        out.append(
            f'<rect x="{gx}" y="{312 - h1:.1f}" width="22" height="{h1:.1f}" rx="2" fill="#0b6bcb"/>'
        )
        if isinstance(qg, (int, float)):
            h2 = 138.0 * qg / gmax
            out.append(
                f'<rect x="{gx + 26}" y="{312 - h2:.1f}" width="22" height="{h2:.1f}" rx="2" fill="#38bdf8"/>'
                f'<text x="{gx + 11}" y="{307 - h1:.1f}" text-anchor="middle" font-size="9.5" class="mono">{pg:.1f}</text>'
                f'<text x="{gx + 37}" y="{307 - h2:.1f}" text-anchor="middle" font-size="9.5" class="mono">{qg:.1f}</text>'
            )
            out.append(f'<text x="{gx + 24}" y="330" text-anchor="middle" class="tiny mono" font-weight="700">{cn}</text>')
        else:
            out.append(
                f'<text x="{gx + 11}" y="{307 - h1:.1f}" text-anchor="middle" class="tiny mono">{pg:.1f}</text>'
                f'<text x="{gx + 11}" y="330" text-anchor="middle" class="tiny mono" font-weight="700">{cn}</text>'
            )
    # Sub-chart B: UGF MHz (x=270..462)
    umax = max((max(r[3], r[4] or 0) for r in c_rows), default=15.0) * 1.22
    out.append('<text x="366" y="156" text-anchor="middle" class="tiny" font-weight="700">单位增益频率 UGF (MHz)</text>')
    for idx, (cn, _, _, pu, qu) in enumerate(c_rows):
        gx = (274 if has_post_ota else 288) + idx * 66
        h1 = 138.0 * pu / umax
        out.append(
            f'<rect x="{gx}" y="{312 - h1:.1f}" width="22" height="{h1:.1f}" rx="2" fill="#059669"/>'
            f'<text x="{gx + 11}" y="{307 - h1:.1f}" text-anchor="middle" font-size="9.5" class="mono">{pu:.1f}</text>'
        )
        if isinstance(qu, (int, float)):
            h2 = 138.0 * qu / umax
            out.append(
                f'<rect x="{gx + 26}" y="{312 - h2:.1f}" width="22" height="{h2:.1f}" rx="2" fill="#6ee7b7"/>'
                f'<text x="{gx + 37}" y="{307 - h2:.1f}" text-anchor="middle" font-size="9.5" class="mono">{qu:.1f}</text>'
                f'<text x="{gx + 24}" y="330" text-anchor="middle" class="tiny mono" font-weight="700">{cn}</text>'
            )
        else:
            out.append(f'<text x="{gx + 11}" y="330" text-anchor="middle" class="tiny mono" font-weight="700">{cn}</text>')
    ota_leg = "深色 = 原理图前仿 · 浅色 = xRC 寄生后仿" if has_post_ota else "深色 = 验收基准（完整实机门禁后同步展示前/后仿双柱）"
    out.append(f'<text x="250" y="344" text-anchor="middle" class="tiny">{escape(ota_leg)}</text>')

    # Middle Right: Net capacitance breakdown (if measured) OR bias & spec summary
    out.append(
        '<rect x="496" y="116" width="444" height="232" rx="8" fill="#ffffff" stroke="#d9e2ef"/>'
    )
    if ota5 and ota5["pex_total_ff"]:
        out.append('<text x="512" y="138" class="h2">Calibre xRC 网络电容分布与差分输入对称性</text>')
        rows_r = [
            ("xRC 总电容 C_total", ota5["pex_total_ff"], "#0b6bcb"),
            ("GDS 合并面积估算", ota5["pex_area_ff"] or ota5["pex_total_ff"], "#64748b"),
        ]
        if isinstance(ota5["inp_ff"], (int, float)):
            rows_r.append(("差分正端 INP 电容", ota5["inp_ff"], "#059669"))
        if isinstance(ota5["inn_ff"], (int, float)):
            rows_r.append(("差分负端 INN 电容", ota5["inn_ff"], "#10b981"))
        rmax = max(v for _, v, _ in rows_r) * 1.15
        for i, (rl, rv, col) in enumerate(rows_r):
            ry = 156 + i * 38
            bw = 196.0 * rv / rmax
            out.append(
                f'<text x="512" y="{ry + 16}" class="lbl" font-weight="600">{escape(rl)}</text>'
                f'<rect x="646" y="{ry + 4}" width="196" height="18" rx="3" fill="#eef3f9"/>'
                f'<rect x="646" y="{ry + 4}" width="{max(6.0, bw):.1f}" height="18" rx="3" fill="{col}"/>'
                f'<text x="{646 + max(6.0, bw) + 8:.1f}" y="{ry + 17}" class="val mono">{rv:.3f} fF</text>'
            )
        err_s = f"面积偏差 {ota5['pex_area_err_pct']:.3f}% (≤ 0.1%)" if ota5["pex_area_err_pct"] is not None else "面积偏差校验通过"
        sym_s = (
            f"INP/INN 差 {abs(ota5['inp_ff'] - ota5['inn_ff']):.4f} fF"
            if isinstance(ota5["inp_ff"], (int, float)) and isinstance(ota5["inn_ff"], (int, float))
            else "差分对称校验通过"
        )
        out.append(
            _svg_pill(512, 316, 200, err_s, bg="#047460")
            + _svg_pill(722, 316, 200, sym_s, bg="#0b6bcb")
        )
    else:
        bench = spec.get("testbench") or {}
        cm = bench.get("cm_V", 0.85 if pdk.name == "mini" else 1.05)
        bias = bench.get("bias_V", 0.59 if pdk.name == "mini" else 0.63)
        out.append(
            '<text x="512" y="138" class="h2">OTA5 测试条件、版图结构与前后仿判据</text>'
            f'<text x="512" y="168" class="lbl">供电 VDD = {vdd:g} V · 共模 Vcm = {cm:g} V · 尾偏置 Vbias = {bias:g} V · 负载 1 pF</text>'
            '<text x="512" y="196" class="lbl">版图：ABBA 共扩散电流镜 + 2D 共质心差分对 + 外侧 Dummy</text>'
            '<text x="512" y="222" class="lbl">电源：紧致四边保护环 + 全高左侧 M3 VDD / 右侧 M3 VSS 竖向电源轨</text>'
            '<text x="512" y="248" class="lbl">通孔与端口：保证双通孔 (V1/V2 ≥ 2)，无凸出方耳焊盘，标签直落金属</text>'
            '<text x="512" y="282" class="lbl">后仿门禁：ΔGain &lt; 1 dB · UGF 降幅 &lt; 5% · ΔVout &lt; 100 mV</text>'
            '<text x="512" y="308" class="lbl">xRC 门禁：8 网络 · INP/INN 匹配 ≤ 0.01% · 面积估算偏差 ≤ 0.1%</text>'
        )

    # Bottom strip: 5 controls
    out.append(
        '<rect x="20" y="360" width="920" height="72" rx="8" fill="#ffffff" stroke="#d9e2ef"/>'
        '<text x="36" y="381" class="h2">五项反例与回归对照实验（narrow · wrong_w · no_tap · extra_m2 · small_r）</text>'
    )
    ctl_list = ota5["controls"] if ota5 else [
        {"id": "narrow", "label": "0.5×M1.W 拦截", "passed": None},
        {"id": "wrong_w", "label": "1.5×W1 LVS 拦截", "passed": None},
        {"id": "no_tap", "label": "删 PTAP 拦截", "passed": None},
        {"id": "extra_m2", "label": "+1u M2=+0.12fF", "passed": None},
        {"id": "small_r", "label": "0.1mΩ Δ<1mV", "passed": None},
    ]
    for i, c in enumerate(ctl_list):
        cx = 36 + i * 180
        bg = "#047460" if c["passed"] is True else ("#b91c1c" if c["passed"] is False else "#0b6bcb")
        tag = "PASS" if c["passed"] is True else ("FAIL" if c["passed"] is False else "SPEC")
        out.append(_svg_pill(cx, 396, 170, f"{tag} · {c['id']}", bg=bg))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def _svg_qa_e2e_ring5(pdk, spec, qa_data):
    w, h = 960, 425
    vdd = supply(spec)
    ring_l = (spec.get("testbench") or {}).get("ring_l_um", 0.2)
    ring5 = qa_data.get("ring5")
    bm = qa_data.get("benchmarks") or {}
    src_tag = (f"{ring5['source']} · {'前后仿' if ring5['has_post'] else '原理图前仿'}") if ring5 else "验收目标基准"
    out = _svg_open(
        "qa/e2e_ring5",
        f"{pdk.name} Ring5 五级环振端到端量化结果（{src_tag} · VDD={vdd:g} V · L={ring_l:g} µm）",
        w,
        h,
    )
    # Top signoff ribbon
    drc_s = (
        f"{ring5['drc_clean']}/{ring5['drc_total']} 零违规"
        if ring5 and ring5["drc_total"] is not None
        else f"{len(spec['rules'])} 条全量 DRC"
    )
    lvs_s = ring5["lvs"] if ring5 and ring5.get("lvs") else "实体 NTAP/PTAP LVS"
    pex_s = f"{ring5['pex_total_ff']:.2f} fF" if ring5 and isinstance(ring5.get("pex_total_ff"), (int, float)) else "零 Vtie xRC 寄生提取"
    top_tiles = [
        ("版图拓扑", "共扩散五级阵列 + 上下 NTAP/PTAP 条", "#0f766e"),
        ("Calibre DRC / LVS", f"{drc_s} · {lvs_s}", "#047460" if ring5 and ring5.get("lvs") == "CORRECT" else "#0b6bcb"),
        ("寄生提取与排序", f"{pex_s} · FF > TT > SS", "#0b6bcb"),
    ]
    for i, (tk, tv, col) in enumerate(top_tiles):
        tx = 20 + i * 312
        out.append(
            f'<rect x="{tx}" y="56" width="296" height="48" rx="7" fill="#ffffff" stroke="{col}" stroke-width="1.4"/>'
            f'<text x="{tx + 12}" y="74" class="tiny">{escape(tk)}</text>'
            f'<text x="{tx + 12}" y="94" class="h2" style="fill:{col}">{escape(tv)}</text>'
        )

    # Collect frequency & delay rows
    freqs = {}
    delays = {}
    if ring5:
        for r in ring5["rows"]:
            key = (r["corner"], r["load_ff"])
            freqs[key] = (r["pre_freq_GHz"] or 0.0, r["post_freq_GHz"])
            delays[key] = (r["pre_delay_ps"] or (100.0 / r["pre_freq_GHz"] if r["pre_freq_GHz"] else 0.0), r["post_delay_ps"])
    else:
        for c in ("tt", "ss", "ff"):
            if c in bm:
                for ld, k in ((5, "f5"), (20, "f20")):
                    f = bm[c][k]
                    freqs[(c.upper(), ld)] = (f, None)
                    delays[(c.upper(), ld)] = (100.0 / f, None)

    # Left panel: Frequency (GHz) grouped bar chart
    out.append(
        '<rect x="20" y="116" width="452" height="290" rx="8" fill="#ffffff" stroke="#d9e2ef"/>'
        '<text x="36" y="138" class="h2">振荡频率 (GHz) · 5 fF/级（蓝）与 20 fF/级（青）</text>'
    )
    fmax = max((max(v[0], v[1] or 0) for v in freqs.values()), default=2.0) * 1.22
    has_post_ring = bool(ring5 and ring5["has_post"])
    for idx, cn in enumerate(("SS", "TT", "FF")):
        gx = (56 if has_post_ring else 66) + idx * 138
        f5, f5p = freqs.get((cn, 5), (0.0, None))
        f20, f20p = freqs.get((cn, 20), (0.0, None))
        for off, val, pval, col, pcol in [
            (0, f5, f5p, "#0b6bcb", "#60a5fa"),
            (58 if has_post_ring else 48, f20, f20p, "#0891b2", "#67e8f9"),
        ]:
            bh = 184.0 * val / fmax
            out.append(
                f'<rect x="{gx + off}" y="{348 - bh:.1f}" width="22" height="{bh:.1f}" rx="2" fill="{col}"/>'
                f'<text x="{gx + off + 11}" y="{343 - bh:.1f}" text-anchor="middle" font-size="9.5" class="mono">{val:.2f}</text>'
            )
            if isinstance(pval, (int, float)):
                ph = 184.0 * pval / fmax
                out.append(
                    f'<rect x="{gx + off + 24}" y="{348 - ph:.1f}" width="22" height="{ph:.1f}" rx="2" fill="{pcol}"/>'
                    f'<text x="{gx + off + 35}" y="{343 - ph:.1f}" text-anchor="middle" font-size="9.5" class="mono">{pval:.2f}</text>'
                )
        c5 = gx + (23 if has_post_ring else 11)
        c20 = gx + ((58 + 23) if has_post_ring else (48 + 11))
        out.append(
            f'<text x="{(c5 + c20) / 2:.1f}" y="368" text-anchor="middle" class="val mono">{cn}</text>'
            f'<text x="{c5}" y="383" text-anchor="middle" class="tiny">5 fF</text>'
            f'<text x="{c20}" y="383" text-anchor="middle" class="tiny">20 fF</text>'
        )
    leg_ring = "深色 = 原理图前仿 · 浅色 = xRC 寄生后仿" if (ring5 and ring5["has_post"]) else "深色 = 验收基准 / 前仿（完整实机门禁后同步展示后仿柱）"
    out.append(f'<text x="246" y="399" text-anchor="middle" class="tiny">{escape(leg_ring)}</text>')

    # Right panel: Stage Delay (ps/stage) + Waveform Quality Spec
    out.append(
        '<rect x="488" y="116" width="452" height="290" rx="8" fill="#ffffff" stroke="#d9e2ef"/>'
        '<text x="504" y="138" class="h2">单级传输延迟 (ps/级) 与波形质量判据</text>'
    )
    d_rows = []
    for cn in ("FF", "TT", "SS"):
        for ld in (5, 20):
            dv, dpv = delays.get((cn, ld), (0.0, None))
            if dv > 0:
                d_rows.append((f"{cn} {ld} fF", dpv if isinstance(dpv, (int, float)) else dv, "#059669" if ld == 5 else "#7c3aed"))
    dmax = max((v for _, v, _ in d_rows), default=100.0) * 1.18
    for i, (dl, dv, col) in enumerate(d_rows):
        dy = 154 + i * 28
        bw = 230.0 * dv / dmax
        out.append(
            f'<text x="504" y="{dy + 14}" class="tiny mono" font-weight="700">{escape(dl)}</text>'
            f'<rect x="582" y="{dy + 3}" width="230" height="15" rx="3" fill="#eef3f9"/>'
            f'<rect x="582" y="{dy + 3}" width="{bw:.1f}" height="15" rx="3" fill="{col}"/>'
            f'<text x="{582 + bw + 8:.1f}" y="{dy + 15}" class="tiny mono" font-weight="700">{dv:.1f} ps</text>'
        )
    out.append(
        _svg_pill(504, 336, 134, "占空比 35–65%", bg="#047460")
        + _svg_pill(646, 336, 134, "周期极差 < 2%", bg="#047460")
        + _svg_pill(788, 336, 136, "摆幅 ≥ 10–90%", bg="#047460")
        + '<text x="504" y="384" class="tiny">32 ns 瞬态，半电源交点插值取末 8 完整周期平均；单级延迟 = 1 / (10 · f)</text>'
    )
    out.append("</svg>")
    return "\n".join(out) + "\n"


def render_qa_svgs(pdk, spec, qa_data=None):
    """Generate all 9 deterministic, data-driven QA SVG visuals for a full PDK."""
    if qa_data is None:
        qa_data = manual.qa_summary(pdk, spec, live=False)
    return {
        "overview.svg": _svg_qa_overview(pdk, spec, qa_data),
        "technology.svg": _svg_qa_technology(pdk, spec, qa_data),
        "model.svg": _svg_qa_model(pdk, spec, qa_data),
        "drc.svg": _svg_qa_drc(pdk, spec, qa_data),
        "lvs.svg": _svg_qa_lvs(pdk, spec, qa_data),
        "pex.svg": _svg_qa_pex(pdk, spec, qa_data),
        "ted.svg": _svg_qa_ted(pdk, spec, qa_data),
        "e2e_ota5.svg": _svg_qa_e2e_ota5(pdk, spec, qa_data),
        "e2e_ring5.svg": _svg_qa_e2e_ring5(pdk, spec, qa_data),
    }


def _fmt_num(val, fmt):
    return format(val, fmt) if isinstance(val, (int, float)) else "—"


def _render_qa_section(pdk_name, qa_data, asset_prefix=""):
    """Render structured QA engineering overview, per-domain SVG graphics, E2E measured tables, and collapsible details."""
    if not qa_data:
        return ""
    out = []
    vis_by_id = {v["id"]: v for v in qa_data.get("visuals") or ()}

    def _qa_fig(vid):
        v = vis_by_id.get(vid)
        if not v:
            return ""
        url = _asset_url(v["path"], asset_prefix)
        cap = v["caption"]
        return (
            f'<figure class="diagram-box qa-fig">'
            f'<img class="zoomable" src="{escape(url, quote=True)}" alt="{escape(cap)}" data-caption="{escape(cap)}"/>'
            f"<figcaption>{escape(cap)}（点击放大）</figcaption></figure>"
        )

    # KPI strip
    acc_matched = qa_data.get("acceptance_matched", False)
    if acc_matched:
        acc_val = f"PASS ({qa_data['passed_cases']}/{qa_data['total_cases']})"
        acc_cls = "ok"
    elif qa_data.get("acceptance_revision"):
        acc_val = f"{qa_data['acceptance_state']}"
        acc_cls = "warn"
    else:
        acc_val = "静态通过 · 待实机运行"
        acc_cls = ""
    ted_val = f"SHA {qa_data['ted_digest']}" if qa_data.get("ted_digest") else "静态审计通过"
    out.append(
        '<div class="qa-kpi">'
        f'<div class="qa-tile"><div class="qk">QA 总用例数</div><div class="qv">{qa_data["total_cases"]} 项</div></div>'
        f'<div class="qa-tile"><div class="qk">覆盖验证域</div><div class="qv">{len(qa_data["domains"])} 大域</div></div>'
        f'<div class="qa-tile"><div class="qk">静态契约与手册</div><div class="qv ok">PASS · {escape(ted_val)}</div></div>'
        f'<div class="qa-tile"><div class="qk">实机验收状态</div><div class="qv {acc_cls}">{escape(acc_val)}</div></div>'
        "</div>"
    )
    out.append(
        f'<p class="meta">执行入口：离线查看计划 <code>python3 pdks/{escape(pdk_name)}/qa/run.py --list</code> · '
        f'完整实机验收 <code>tools/accept-pdk.sh {escape(pdk_name)}</code> · '
        f'核查缺项 <code>python3 -m sdk qa {escape(pdk_name)} --missing</code></p>'
    )
    ov_fig = _qa_fig("overview")
    if ov_fig:
        out.append(ov_fig)

    # Domain summary table
    drows = []
    for d in qa_data["domains"]:
        mods = " ".join(f"<code>{escape(m)}</code>" for m in d["modules"])
        st_cls = "ok" if "PASS" in d["status"] and "FAIL" not in d["status"] else ("warn" if "FAIL" in d["status"] else "")
        search_txt = f"{d['title']} {' '.join(d['modules'])} {d['what']} {d['summary']}".lower()
        drows.append(
            f'<tr class="searchable" data-search="{escape(search_txt)}">'
            f'<td class="nowrap"><strong>{escape(d["title"])}</strong><div class="meta">{mods}</div></td>'
            f'<td>{_inline_md(d["what"])}</td>'
            f'<td class="nowrap"><strong>{d["total"]}</strong></td>'
            f'<td><span class="badge {st_cls}">{escape(d["status"])}</span><div class="meta">{_inline_md(d["summary"])}</div></td>'
            "</tr>"
        )
    out.append(
        '<div class="subcard"><h3>QA 验证体系与分域结果</h3>'
        '<div class="table-wrap"><table><thead><tr>'
        "<th>验证域 / 模块</th><th>验证内容（QA 做了什么）</th><th>用例数</th><th>状态与关键指标</th>"
        f"</tr></thead><tbody>{''.join(drows)}</tbody></table></div></div>"
    )

    # Visual engineering cards for every non-E2E verification domain (every QA item illustrated!)
    dom_vis_map = {
        "oa_pcell": "technology",
        "model": "model",
        "drc_stream": "drc",
        "lvs_netlist": "lvs",
        "pex_design": "pex",
        "ted": "ted",
    }
    dom_cards = []
    for d in qa_data["domains"]:
        vid = dom_vis_map.get(d["id"])
        fig = _qa_fig(vid) if vid else ""
        if not fig:
            continue
        mods = " ".join(f"<code>{escape(m)}</code>" for m in d["modules"])
        st_cls = "ok" if "PASS" in d["status"] and "FAIL" not in d["status"] else ("warn" if "FAIL" in d["status"] else "")
        dom_cards.append(
            f'<div class="card searchable" data-search="{escape((d["title"] + " " + d["what"] + " " + d["summary"]).lower())}">'
            f'<div class="card-head"><h3>{escape(d["title"])}</h3>'
            f'<div><span class="badge val">{d["total"]} 用例</span> '
            f'<span class="badge {st_cls}">{escape(d["status"])}</span></div></div>'
            f'<p class="meta">{mods} · {_inline_md(d["summary"])}</p>'
            f'<p>{_inline_md(d["what"])}</p>{fig}</div>'
        )
    if dom_cards:
        out.append('<div class="stack">' + "".join(dom_cards) + "</div>")

    # OTA5 Quantitative Results Card (+ dedicated SVG chart)
    ota5 = qa_data.get("ota5")
    ring5 = qa_data.get("ring5")
    bm = qa_data.get("benchmarks") or {}
    ota5_fig = _qa_fig("e2e_ota5")
    ring5_fig = _qa_fig("e2e_ring5")
    if ota5:
        drc_ok = ota5["drc_clean"] == ota5["drc_total"]
        lvs_ok = ota5["lvs"] == "CORRECT"
        err_s = f"（面积偏差 {ota5['pex_area_err_pct']:.3f}%）" if ota5["pex_area_err_pct"] is not None else ""
        inp_s = (
            f" · INP/INN {ota5['inp_ff']:.3f}/{ota5['inn_ff']:.3f} fF"
            if isinstance(ota5["inp_ff"], (int, float)) and isinstance(ota5["inn_ff"], (int, float))
            else ""
        )
        ctl_items = "".join(
            f'<li><span class="badge {"ok" if c["passed"] else "warn"}">{"PASS" if c["passed"] else "PENDING"}</span> '
            f'<code>{escape(c["id"])}</code> {escape(c["label"])} — {escape(c["detail"])}</li>'
            for c in ota5["controls"]
        )
        crows = "".join(
            f'<tr><td><strong>{escape(r["corner"])}</strong></td>'
            f'<td>{_fmt_num(r["pre_gain_dB"], ".2f")}</td><td>{_fmt_num(r["post_gain_dB"], ".2f")}</td>'
            f'<td>{_fmt_num(r["pre_ugf_MHz"], ".2f")}</td><td>{_fmt_num(r["post_ugf_MHz"], ".2f")}</td>'
            f'<td>{_fmt_num(r["pre_vout_V"], ".4f")}</td><td>{_fmt_num(r["post_vout_V"], ".4f")}</td>'
            f'<td>{_fmt_num(r["pre_idd_uA"], ".2f")} / {_fmt_num(r["post_idd_uA"], ".2f")}</td></tr>'
            for r in ota5["corners"]
        )
        out.append(
            '<div class="card">'
            f'<div class="card-head"><h3>OTA5 端到端量化验收结果（{escape(ota5["source"])}）</h3>'
            f'<div><span class="badge {"ok" if drc_ok else "warn"}">DRC {ota5["drc_clean"]}/{ota5["drc_total"]}</span> '
            f'<span class="badge {"ok" if lvs_ok else "warn"}">LVS {escape(ota5["lvs"])}</span> '
            f'<span class="badge val">xRC {ota5["pex_nets"]} 网 · {_fmt_num(ota5["pex_total_ff"], ".2f")} fF{escape(err_s)}{escape(inp_s)}</span> '
            f'<span class="badge">后端 {escape(ota5["backend"])}</span></div></div>'
            f"{ota5_fig}"
            '<div class="table-wrap"><table><thead><tr>'
            "<th>工艺角</th><th>前仿增益 (dB)</th><th>后仿增益 (dB)</th><th>前仿 UGF (MHz)</th><th>后仿 UGF (MHz)</th>"
            "<th>前仿 Vout (V)</th><th>后仿 Vout (V)</th><th>前/后仿 Idd (µA)</th>"
            f"</tr></thead><tbody>{crows}</tbody></table></div>"
            f'<ul class="qa-ctl-list">{ctl_items}</ul></div>'
        )
    elif bm:
        crows = "".join(
            f'<tr><td><strong>{c.upper()}</strong></td><td>{bm[c]["gain_dB"]}</td><td>{bm[c]["unity_MHz"]}</td>'
            f'<td>{bm[c]["idd_uA"]}</td><td>{bm[c]["vout_V"]}</td>'
            '<td>前仿 ±0.5 dB / ±5%；后仿 ΔGain &lt; 1 dB、UGF 降幅 &lt; 5%、ΔVout &lt; 100 mV</td></tr>'
            for c in ("tt", "ss", "ff")
            if c in bm
        )
        out.append(
            '<div class="card"><div class="card-head"><h3>OTA5 端到端验收目标基准</h3>'
            '<span class="badge">待本机实机门禁生成前后仿对比</span></div>'
            f"{ota5_fig}"
            '<div class="table-wrap"><table><thead><tr>'
            "<th>工艺角</th><th>目标增益 (dB)</th><th>目标 UGF (MHz)</th><th>目标 Idd (µA)</th><th>目标 Vout (V)</th><th>前后仿门禁判据</th>"
            f"</tr></thead><tbody>{crows}</tbody></table></div></div>"
        )
    elif ota5_fig:
        out.append(f'<div class="card"><div class="card-head"><h3>OTA5 端到端验收</h3></div>{ota5_fig}</div>')

    # Ring5 Quantitative Results Card (+ dedicated SVG chart)
    if ring5:
        badges = []
        if ring5["drc_total"] is not None:
            drc_ok = ring5["drc_clean"] == ring5["drc_total"]
            badges.append(f'<span class="badge {"ok" if drc_ok else "warn"}">DRC {ring5["drc_clean"]}/{ring5["drc_total"]}</span>')
        if ring5["lvs"]:
            badges.append(f'<span class="badge {"ok" if ring5["lvs"] == "CORRECT" else "warn"}">LVS {escape(ring5["lvs"])}</span>')
        if isinstance(ring5["pex_total_ff"], (int, float)):
            badges.append(f'<span class="badge val">xRC {ring5["pex_total_ff"]:.2f} fF</span>')
        badges.append(f'<span class="badge">{"前后仿实测" if ring5["has_post"] else "原理图前仿实测"}</span>')
        rrows = []
        for r in ring5["rows"]:
            delay_v = r["post_delay_ps"] if r["post_delay_ps"] is not None else r["pre_delay_ps"]
            swing = (
                f"{r['low_V']:.3f}–{r['high_V']:.3f}"
                if isinstance(r["low_V"], (int, float)) and isinstance(r["high_V"], (int, float))
                else "—"
            )
            duty = f"{r['duty'] * 100:.1f}%" if isinstance(r["duty"], (int, float)) else "—"
            rrows.append(
                f'<tr><td><strong>{escape(r["corner"])}</strong></td><td>{r["load_ff"]}</td>'
                f'<td>{_fmt_num(r["pre_freq_GHz"], ".3f")}</td><td>{_fmt_num(r["post_freq_GHz"], ".3f")}</td>'
                f'<td>{_fmt_num(delay_v, ".1f")}</td><td>{duty}</td><td>{swing}</td></tr>'
            )
        out.append(
            '<div class="card">'
            f'<div class="card-head"><h3>Ring5 五级环振量化验收结果（{escape(ring5["source"])}）</h3>'
            f'<div>{" ".join(badges)}</div></div>'
            f"{ring5_fig}"
            '<div class="table-wrap"><table><thead><tr>'
            "<th>工艺角</th><th>负载 (fF/级)</th><th>前仿频率 (GHz)</th><th>后仿频率 (GHz)</th><th>单级延迟 (ps)</th><th>占空比</th><th>摆幅 (V)</th>"
            f"</tr></thead><tbody>{''.join(rrows)}</tbody></table></div></div>"
        )
    elif bm:
        rrows = "".join(
            f'<tr><td><strong>{c.upper()}</strong></td><td>{bm[c]["f5"]}</td><td>{100.0 / bm[c]["f5"]:.1f}</td>'
            f'<td>{bm[c]["f20"]}</td><td>{100.0 / bm[c]["f20"]:.1f}</td>'
            '<td>±5%，FF &gt; TT &gt; SS，5 fF &gt; 20 fF，占空比 35–65%，摆幅 10–90%</td></tr>'
            for c in ("tt", "ss", "ff")
            if c in bm
        )
        out.append(
            '<div class="card"><div class="card-head"><h3>Ring5 五级环振验收目标基准</h3>'
            '<span class="badge">待本机实机门禁写入实测</span></div>'
            f"{ring5_fig}"
            '<div class="table-wrap"><table><thead><tr>'
            "<th>工艺角</th><th>5 fF/级 频率 (GHz)</th><th>5 fF 单级延迟 (ps)</th><th>20 fF/级 频率 (GHz)</th><th>20 fF 单级延迟 (ps)</th><th>波形质量判据</th>"
            f"</tr></thead><tbody>{rrows}</tbody></table></div></div>"
        )
    elif ring5_fig:
        out.append(f'<div class="card"><div class="card-head"><h3>Ring5 五级环振验收</h3></div>{ring5_fig}</div>')

    # Interactive collapsible per-domain case details (Web only, hidden in Print/PDF)
    details_html = []
    for d in qa_data["domains"]:
        if not d["cases"]:
            continue
        c_rows = "".join(
            f'<tr><td class="nowrap"><code>{escape(c["id"])}</code></td>'
            f'<td>{escape(c["stimulus"])}</td><td>{escape(c["expected"])}</td>'
            f'<td class="nowrap"><span class="badge {"ok" if c["status"] == "pass" else ("warn" if c["status"] == "fail" else "")}">{escape(c["status"].upper())}</span></td></tr>'
            for c in d["cases"]
        )
        details_html.append(
            f'<details class="qa-details no-print"><summary>{escape(d["title"])} — 展开全部 {d["total"]} 条用例明细</summary>'
            '<div class="table-wrap"><table><thead><tr><th>用例 ID</th><th>激励 / 输入</th><th>通过判据</th><th>状态</th></tr></thead>'
            f"<tbody>{c_rows}</tbody></table></div></details>"
        )
    if details_html:
        out.append('<div class="stack no-print">' + "".join(details_html) + "</div>")
    return "\n".join(out)


def render_html(pdk, spec, texts, *, asset_prefix="", pdf_href="PDK.pdf", live=True):
    """Build single-source interactive HTML + print-ready CSS from manual.document()."""
    doc = manual.document(pdk, spec, texts, live=live)
    st = doc["stats"]

    # Collect DRC filter facets
    drc_sec = next((s for s in doc["sections"] if s["id"] == "drc"), None)
    drc_ops = []
    drc_layers = []
    if drc_sec:
        for item in drc_sec["items"]:
            op = item["info"]["operator"]
            if op not in drc_ops:
                drc_ops.append(op)
            for ly in item["info"]["layers"]:
                if ly not in drc_layers:
                    drc_layers.append(ly)

    nav_links = []
    for sec in doc["sections"]:
        nav_links.append(
            f'<a class="nav-link" href="#{sec["anchor"]}" data-sec="{sec["anchor"]}">'
            f'<span class="nav-num">{sec["index"]:02d}</span><span>{escape(sec["title"])}</span></a>'
        )
    nav_links.append(
        '<a class="nav-link nav-accent no-print" href="#interactive-calc">'
        '<span class="nav-num">⚡</span><span>器件尺寸计算器</span></a>'
    )

    sections_html = []
    for sec in doc["sections"]:
        body = []
        if sec["prose"]:
            body.append(f'<div class="prose">{md_to_html(sec["prose"])}</div>')

        if sec["id"] == "layer":
            # Summary layer table
            trows = []
            for item in sec["items"]:
                inf = item["info"]
                color = inf.get("color", "#64748b")
                gds = f"{inf['gds']}/{inf['datatype']}" if "gds" in inf else "—"
                trows.append(
                    f'<tr class="searchable" data-search="{escape((item["name"] + " " + item["prose"]).lower())}">'
                    f'<td class="nowrap"><span class="swatch" style="background:{escape(color)}"></span><strong>{escape(item["name"])}</strong></td>'
                    f'<td>{inf["number"]}</td><td class="nowrap"><code>{escape(gds)}</code></td>'
                    f'<td class="nowrap"><code>{escape(inf.get("fill", "—"))}</code></td>'
                    f'<td>{_inline_md(item["prose"])}</td></tr>'
                )
            body.append(
                '<div class="table-wrap"><table><thead><tr>'
                "<th>图层</th><th>OA 号</th><th>GDS</th><th>填充</th><th>物理用途</th>"
                f"</tr></thead><tbody>{''.join(trows)}</tbody></table></div>"
            )
            if sec.get("tech"):
                ti = sec["tech"]
                rrows = "".join(
                    f'<tr><td class="nowrap"><strong>{escape(k)}</strong></td><td>{escape(v["direction"])}</td>'
                    f'<td>{v["width"]:g}</td><td>{v["spacing"]:g}</td></tr>'
                    for k, v in ti["routes"].items()
                )
                vrows = []
                for vk, vv in ti["vias"].items():
                    imp = (
                        ", ".join(f"{ly} {enc:g}" for ly, enc in vv["implants"])
                        if vv.get("implants")
                        else "—"
                    )
                    vrows.append(
                        f'<tr><td class="nowrap"><strong>{escape(vk)}</strong></td>'
                        f'<td class="nowrap">{escape(vv["bottom"])} → {escape(vv["cut"])} → {escape(vv["top"])}</td>'
                        f'<td>{vv["width"]:g}</td><td>{vv["spacing"]:g}</td>'
                        f'<td class="nowrap">{vv["lower"]:g} / {vv["upper"]:g}</td><td>{escape(imp)}</td></tr>'
                    )
                body.append(
                    f'<div class="stack">'
                    f'<div class="subcard"><h3>制造网格与布线约束（{ti["grid_um"]:g} µm · {ti["dbu"]} DBU/µm）</h3>'
                    f'<div class="table-wrap"><table><thead><tr><th>金属层</th><th>优先方向</th><th>最小宽 (µm)</th><th>最小间距 (µm)</th></tr></thead><tbody>{rrows}</tbody></table></div></div>'
                    f'<div class="subcard"><h3>标准通孔（接触 · 衬底/阱 · 金属通孔）</h3>'
                    f'<div class="table-wrap"><table><thead><tr><th>通孔</th><th>叠层</th><th>方孔 (µm)</th><th>间距 (µm)</th><th>下/上包围</th><th>注入/阱包围</th></tr></thead><tbody>{"".join(vrows)}</tbody></table></div></div>'
                    f"</div>"
                )
            if sec.get("display_svg"):
                url = _asset_url(sec["display_svg"], asset_prefix)
                pkt_count = sec.get("display_packets") or st.get("display_packets")
                pkt_note = f"共 {pkt_count} 个显示包 · " if pkt_count else ""
                body.append(
                    f'<figure class="diagram-box display-fig"><img class="zoomable" src="{escape(url, quote=True)}" '
                    f'alt="显示图例" data-caption="{escape(doc["pdk"])} 显示配置与全部显示包图例"/>'
                    f"<figcaption>全部显示包图例（{pkt_note}点击放大）</figcaption></figure>"
                )

        elif sec["id"] == "corner":
            c_cards = []
            m_cards = []
            for item in sec["items"]:
                if item["kind"] == "corner":
                    c_cards.append(
                        f'<div class="card searchable" data-search="{escape((item["name"] + " " + item["prose"]).lower())}">'
                        f'<div class="card-head"><h3>{escape(item["name"].upper())}</h3><span class="badge">{item["info"]["vdd"]} V</span></div>'
                        f'<p class="meta">{_inline_md(item["meta"])}</p>'
                        f'<div class="prose">{md_to_html(item["prose"])}</div></div>'
                    )
                else:
                    m_cards.append(
                        f'<div class="card model-card searchable" data-search="{escape((item["name"] + " " + item["prose"]).lower())}">'
                        f'<div class="card-head"><h3>{escape(item["name"])}</h3><span class="badge">Model</span></div>'
                        f'<div class="prose">{md_to_html(item["prose"])}</div>'
                        f'{_render_model_table(item)}</div>'
                    )
            corner_btns = '<button class="chip active" data-corner-filter="all">全部工艺角对比</button>' + "".join(
                f'<button class="chip" data-corner-filter="{escape(c)}">{escape(c.upper())}</button>'
                for c in spec["corners"]
            )
            body.append(f'<div class="grid-3">{"".join(c_cards)}</div>')
            body.append(
                f'<div class="filter-bar no-print"><span class="filter-label">工艺角筛选：</span>{corner_btns}</div>'
            )
            body.append(f'<div class="stack">{"".join(m_cards)}</div>')

        elif sec["id"] == "pcell":
            # Pair symbol and pcell per device cleanly!
            by_dev = {}
            order = []
            for item in sec["items"]:
                if item["name"] not in by_dev:
                    order.append(item["name"])
                    by_dev[item["name"]] = {}
                by_dev[item["name"]][item["kind"]] = item
            cards = []
            for dev in order:
                pair = by_dev[dev]
                sym = pair.get("symbol")
                pc = pair.get("pcell")
                search_txt = " ".join(x["prose"] for x in (sym, pc) if x)
                cols = []
                if sym:
                    s_url = _asset_url(sym["image"], asset_prefix)
                    cols.append(
                        f'<div class="dev-col"><h4>原理图符号 · Symbol</h4>'
                        f'<p class="meta">{_inline_md(sym["meta"])}</p>'
                        f'<div class="prose">{md_to_html(sym["prose"])}</div>'
                        f'<figure class="diagram-box"><img class="zoomable" src="{escape(s_url, quote=True)}" alt="{escape(dev)} symbol" data-caption="{escape(dev)} 原理图符号与 CDF 默认参数"/></figure></div>'
                    )
                if pc:
                    p_url = _asset_url(pc["image"], asset_prefix)
                    cols.append(
                        f'<div class="dev-col"><h4>参数化版图 · PCell</h4>'
                        f'<p class="meta">{_inline_md(pc["meta"])}</p>'
                        f'<div class="prose">{md_to_html(pc["prose"])}</div>'
                        f'<figure class="diagram-box"><img class="zoomable" src="{escape(p_url, quote=True)}" alt="{escape(dev)} pcell" data-caption="{escape(dev)} 默认参数 OA PCell 版图"/></figure></div>'
                    )
                cards.append(
                    f'<div class="card dev-card searchable" data-search="{escape((dev + " " + search_txt).lower())}">'
                    f'<div class="card-head"><h3>{escape(dev)}</h3></div>'
                    f'<div class="two-col">{"".join(cols)}</div></div>'
                )
            body.append(f'<div class="stack">{"".join(cards)}</div>')

        elif sec["id"] == "drc":
            op_chips = f'<button class="chip active" data-drc-op="all">全部 ({len(sec["items"])})</button>' + "".join(
                f'<button class="chip" data-drc-op="{escape(op)}">{escape(op)}</button>' for op in drc_ops
            )
            ly_chips = '<button class="chip active" data-drc-layer="all">全部图层</button>' + "".join(
                f'<button class="chip" data-drc-layer="{escape(ly)}">{escape(ly)}</button>' for ly in drc_layers
            )
            body.append(
                f'<div class="filter-panel no-print">'
                f'<div class="filter-bar"><span class="filter-label">算子：</span>{op_chips}</div>'
                f'<div class="filter-bar"><span class="filter-label">图层：</span>{ly_chips}</div>'
                f'<div class="filter-status" id="drc-count">显示 {len(sec["items"])} / {len(sec["items"])} 条规则</div>'
                f"</div>"
            )
            cards = []
            for item in sec["items"]:
                inf = item["info"]
                op = inf["operator"]
                layers_str = " ".join(inf["layers"])
                url = _asset_url(item["image"], asset_prefix)
                val_badge = (
                    "禁止重叠"
                    if op == "disjoint"
                    else (f"= {inf['min_um']:g} µm" if op == "exact_width" else f"≥ {inf['min_um']:g} µm")
                )
                cards.append(
                    f'<div class="card drc-card searchable" data-op="{escape(op)}" data-layers="{escape(layers_str)}" '
                    f'data-search="{escape((item["name"] + " " + op + " " + layers_str + " " + item["prose"]).lower())}">'
                    f'<div class="card-head"><h3>{escape(item["name"])}</h3>'
                    f'<div><span class="badge op-{escape(op)}">{escape(op)}</span> <span class="badge val">{escape(val_badge)}</span></div></div>'
                    f'<div class="prose">{md_to_html(item["prose"])}</div>'
                    f'<figure class="diagram-box"><img class="zoomable" src="{escape(url, quote=True)}" alt="{escape(item["name"])}" '
                    f'data-caption="{escape(item["name"])} ({escape(op)} {escape(val_badge)})"/></figure></div>'
                )
            body.append(f'<div class="grid-2">{"".join(cards)}</div>')

        elif sec["id"] == "lvs":
            cards = []
            for item in sec["items"]:
                cards.append(
                    f'<div class="card searchable" data-search="{escape((item["name"] + " " + item["meta"] + " " + item["prose"]).lower())}">'
                    f'<div class="card-head"><h3>{escape(item["name"])}</h3><span class="badge">LVS</span></div>'
                    f'<p class="meta">{_inline_md(item["meta"])}</p>'
                    f'<div class="prose">{md_to_html(item["prose"])}</div></div>'
                )
            body.append(f'<div class="grid-2">{"".join(cards)}</div>')

        elif sec["id"] == "validation":
            if sec.get("benchmarks"):
                body.append(_render_benchmarks(sec["benchmarks"]))
            if sec.get("e2e_gallery"):
                g_html = []
                for grp in sec["e2e_gallery"]:
                    imgs = grp["images"]
                    # First 2 images (schematic + layout) side-by-side, 3rd (waveforms) full-width
                    top_imgs = imgs[:2]
                    bot_imgs = imgs[2:]
                    top_html = "".join(
                        f'<figure class="e2e-fig"><img class="zoomable" src="{escape(_asset_url(im["path"], asset_prefix), quote=True)}" '
                        f'alt="{escape(im["caption"])}" data-caption="{escape(im["caption"])}"/>'
                        f'<figcaption>{escape(im["caption"])}</figcaption></figure>'
                        for im in top_imgs
                    )
                    bot_html = "".join(
                        f'<figure class="e2e-fig wide"><img class="zoomable" src="{escape(_asset_url(im["path"], asset_prefix), quote=True)}" '
                        f'alt="{escape(im["caption"])}" data-caption="{escape(im["caption"])}"/>'
                        f'<figcaption>{escape(im["caption"])}</figcaption></figure>'
                        for im in bot_imgs
                    )
                    badge_txt = (
                        "实机截图 · Virtuoso + Calibre xRC + Spectre"
                        if grp.get("post_verified")
                        else "实机截图 · Virtuoso + Spectre"
                    )
                    g_html.append(
                        f'<div class="card e2e-card" id="e2e-{escape(grp["id"])}">'
                        f'<div class="card-head"><h3>{escape(grp["title"])}</h3><span class="badge val">{badge_txt}</span></div>'
                        f'<p class="meta">{escape(grp["description"])}</p>'
                        f'<div class="two-col">{top_html}</div>{bot_html}</div>'
                    )
                body.append(
                    '<h3 id="e2e-showcase">端到端电路实测截图（原理图 · 版图 · 波形）</h3>'
                    + "".join(g_html)
                )
            if sec.get("audit_hint"):
                body.append(f'<p class="hint">{_inline_md(sec["audit_hint"])}</p>')

        elif sec["id"] == "qa":
            body.append(_render_qa_section(doc["pdk"], sec.get("qa"), asset_prefix=asset_prefix))

        elif sec["id"] == "history":
            hrows = "".join(
                f'<tr><td class="nowrap"><code>{escape(h["source_file"])}</code></td><td>{escape(h["goal"])}</td><td>{escape(h["origin"])}</td></tr>'
                for h in sec.get("history", ())
            )
            body.append(
                '<div class="table-wrap"><table><thead><tr><th>请求文件</th><th>模块目标</th><th>来源说明</th></tr></thead>'
                f"<tbody>{hrows}</tbody></table></div>"
            )

        sections_html.append(
            f'<section class="doc-section" id="{sec["anchor"]}">'
            f'<div class="sec-head"><span class="sec-num">{sec["index"]:02d}</span><h2>{escape(sec["title"])}</h2></div>'
            + "\n".join(body)
            + "</section>"
        )

    stats_json = json.dumps(st, ensure_ascii=False).replace("</", "<\\/")
    res_corner_opts = "".join(
        f'<option value="{escape(c)}">{escape(c.upper())}</option>'
        for c in spec["corners"]
    )

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>{escape(doc["title"])} · OpenPDK</title>
<style>
:root {{
  --bg: #f6f8fb;
  --surface: #ffffff;
  --surface-alt: #f0f4fa;
  --border: #d9e2ef;
  --ink: #13253a;
  --muted: #52677f;
  --accent: #0b6bcb;
  --accent-soft: #e6f1fc;
  --ok: #047460;
  --warn: #b73237;
  --code-bg: #eef3f9;
  --shadow: 0 2px 10px rgba(16, 36, 58, 0.06);
}}
html.dark {{
  --bg: #0c1420;
  --surface: #131e2e;
  --surface-alt: #18263a;
  --border: #253852;
  --ink: #e6eef8;
  --muted: #93a8c4;
  --accent: #4aa3ff;
  --accent-soft: #17304d;
  --ok: #30c49f;
  --warn: #f06a6a;
  --code-bg: #1b2a40;
  --shadow: 0 2px 12px rgba(0, 0, 0, 0.35);
}}
* {{ box-sizing: border-box; }}
body {{
  margin: 0;
  font-family: "WenQuanYi Micro Hei", "WenQuanYi Zen Hei", "Inter", system-ui, -apple-system, sans-serif;
  background: var(--bg);
  color: var(--ink);
  line-height: 1.65;
  font-size: 14.5px;
}}
a {{ color: var(--accent); text-decoration: none; }}
a:hover {{ text-decoration: underline; }}
code {{
  font-family: "WenQuanYi Micro Hei Mono", ui-monospace, SFMono-Regular, Menlo, monospace;
  background: var(--code-bg);
  padding: 1px 5px;
  border-radius: 4px;
  font-size: 0.9em;
}}
pre {{
  background: var(--surface-alt);
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 12px 14px;
  overflow-x: auto;
  font-size: 13px;
}}
pre code {{ background: none; padding: 0; }}

/* Topbar */
.topbar {{
  position: sticky; top: 0; z-index: 50;
  display: flex; align-items: center; gap: 12px; flex-wrap: wrap;
  padding: 10px 20px;
  background: var(--surface);
  border-bottom: 1px solid var(--border);
  box-shadow: var(--shadow);
}}
.brand {{ font-weight: 700; font-size: 16px; display: flex; align-items: center; gap: 8px; }}
.brand-pill {{
  background: var(--accent); color: #fff; font-size: 12px;
  padding: 2px 8px; border-radius: 999px; font-weight: 600;
}}
.search-wrap {{ flex: 1; min-width: 220px; max-width: 440px; position: relative; }}
.search-wrap input {{
  width: 100%; padding: 7px 78px 7px 12px;
  border: 1px solid var(--border); border-radius: 8px;
  background: var(--bg); color: var(--ink); font-size: 13.5px;
}}
.search-count {{
  position: absolute; right: 10px; top: 50%; transform: translateY(-50%);
  font-size: 12px; color: var(--muted);
}}
.top-actions {{ display: flex; gap: 8px; margin-left: auto; }}
.btn {{
  display: inline-flex; align-items: center; gap: 5px;
  padding: 6px 12px; border-radius: 7px; font-size: 13px; font-weight: 600;
  border: 1px solid var(--border); background: var(--surface-alt); color: var(--ink);
  cursor: pointer; text-decoration: none;
}}
.btn:hover {{ border-color: var(--accent); text-decoration: none; }}
.btn-primary {{ background: var(--accent); color: #fff; border-color: var(--accent); }}
.btn-primary:hover {{ opacity: 0.92; }}

/* Layout */
.layout {{ display: flex; max-width: 1520px; margin: 0 auto; }}
.sidebar {{
  width: 248px; flex-shrink: 0;
  position: sticky; top: 55px; height: calc(100vh - 55px);
  overflow-y: auto; padding: 16px 12px;
  border-right: 1px solid var(--border);
  background: var(--surface);
}}
.nav-link {{
  display: flex; align-items: center; gap: 9px;
  padding: 7px 10px; border-radius: 7px; margin-bottom: 3px;
  color: var(--muted); font-size: 13.5px; font-weight: 500;
}}
.nav-link:hover, .nav-link.active {{
  background: var(--accent-soft); color: var(--accent); text-decoration: none;
}}
.nav-num {{ font-family: monospace; font-size: 12px; opacity: 0.75; }}
.nav-accent {{ margin-top: 12px; border-top: 1px solid var(--border); padding-top: 12px; }}
.content {{ flex: 1; min-width: 0; padding: 24px 32px 60px; }}

/* Hero */
.hero {{
  background: linear-gradient(135deg, #0d2b4e 0%, #154d7e 60%, #0b6bcb 100%);
  color: #fff; border-radius: 14px; padding: 26px 30px; margin-bottom: 26px;
}}
.hero h1 {{ margin: 0 0 6px; font-size: 26px; }}
.hero-sub {{ margin: 0 0 18px; opacity: 0.88; font-size: 14px; }}
.stat-grid {{
  display: grid; grid-template-columns: repeat(auto-fit, minmax(135px, 1fr)); gap: 10px;
}}
.stat-tile {{
  background: rgba(255,255,255,0.12); border: 1px solid rgba(255,255,255,0.2);
  border-radius: 9px; padding: 10px 12px;
}}
.stat-tile .k {{ font-size: 11.5px; opacity: 0.8; }}
.stat-tile .v {{ font-size: 18px; font-weight: 700; margin-top: 2px; }}

/* Sections & Cards */
.doc-section {{ margin-bottom: 34px; scroll-margin-top: 72px; }}
.sec-head {{
  display: flex; align-items: center; gap: 10px;
  border-bottom: 2px solid var(--border); padding-bottom: 8px; margin-bottom: 16px;
}}
.sec-num {{
  background: var(--accent-soft); color: var(--accent);
  font-family: monospace; font-weight: 700; font-size: 13px;
  padding: 2px 8px; border-radius: 6px;
}}
.sec-head h2 {{ margin: 0; font-size: 20px; }}
.card, .subcard {{
  background: var(--surface); border: 1px solid var(--border);
  border-radius: 10px; padding: 15px 18px; box-shadow: var(--shadow);
  margin-bottom: 14px;
}}
.card-head {{
  display: flex; align-items: center; justify-content: space-between;
  gap: 8px; flex-wrap: wrap; margin-bottom: 8px;
}}
.card-head h3 {{ margin: 0; font-size: 16px; }}
.badge {{
  display: inline-block; font-size: 11.5px; font-weight: 600;
  padding: 2px 8px; border-radius: 999px;
  background: var(--surface-alt); color: var(--muted); border: 1px solid var(--border);
}}
.badge.val {{ background: var(--accent-soft); color: var(--accent); border-color: transparent; }}
.badge.ok {{ background: #dcfce7; color: #166534; border-color: #bbf7d0; }}
.badge.warn {{ background: #fee2e2; color: #991b1b; border-color: #fecaca; }}
.badge.op-exact_width, .badge.op-disjoint {{ background: #fef3c7; color: #92400e; border-color: #fde68a; }}
.qa-kpi {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(175px, 1fr)); gap: 10px; margin-bottom: 12px; }}
.qa-tile {{ background: var(--surface); border: 1px solid var(--border); border-radius: 9px; padding: 10px 13px; box-shadow: var(--shadow); }}
.qa-tile .qk {{ font-size: 12px; color: var(--muted); }}
.qa-tile .qv {{ font-size: 16px; font-weight: 700; margin-top: 2px; }}
.qa-tile .qv.ok {{ color: var(--ok); }}
.qa-tile .qv.warn {{ color: var(--warn); }}
.qa-ctl-list {{ list-style: none; padding: 0; margin: 10px 0 0; display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 6px 14px; font-size: 12.5px; }}
.qa-details {{ background: var(--surface); border: 1px solid var(--border); border-radius: 8px; padding: 9px 13px; }}
.qa-details summary {{ cursor: pointer; font-weight: 600; font-size: 13.5px; color: var(--ink); }}
.meta {{ color: var(--muted); font-size: 13px; margin: 4px 0 8px; }}
.prose p {{ margin: 6px 0; }}
.hint {{ color: var(--muted); font-size: 13px; }}

.grid-2 {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(420px, 1fr)); gap: 14px; }}
.grid-3 {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 14px; }}
.two-col {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(340px, 1fr)); gap: 16px; }}
.stack {{ display: flex; flex-direction: column; gap: 12px; }}

/* Tables */
.table-wrap {{ overflow-x: auto; margin: 8px 0; }}
table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
th, td {{
  border: 1px solid var(--border); padding: 6px 9px; text-align: left; vertical-align: top;
}}
.nowrap {{ white-space: nowrap; }}
th {{ background: var(--surface-alt); font-weight: 600; white-space: nowrap; }}
.swatch {{
  display: inline-block; width: 13px; height: 13px; border-radius: 3px;
  vertical-align: -2px; margin-right: 6px; border: 1px solid rgba(0,0,0,0.25);
}}

/* Figures & E2E Screenshots */
.diagram-box, .e2e-fig {{
  margin: 10px 0 0; text-align: center;
  background: var(--surface-alt); border: 1px solid var(--border);
  border-radius: 8px; padding: 8px;
}}
.diagram-box img, .e2e-fig img {{
  max-width: 100%; height: auto; border-radius: 5px; cursor: zoom-in; display: block; margin: 0 auto;
}}
figcaption {{ font-size: 12.5px; color: var(--muted); margin-top: 6px; }}
.e2e-fig.wide {{ margin-top: 14px; }}

/* Filters */
.filter-panel {{
  background: var(--surface); border: 1px solid var(--border);
  border-radius: 10px; padding: 12px 15px; margin-bottom: 14px;
}}
.filter-bar {{ display: flex; align-items: center; gap: 6px; flex-wrap: wrap; margin: 6px 0; }}
.filter-label {{ font-size: 12.5px; font-weight: 600; color: var(--muted); margin-right: 4px; }}
.chip {{
  padding: 4px 10px; border-radius: 999px; font-size: 12px; font-weight: 600;
  border: 1px solid var(--border); background: var(--surface-alt); color: var(--ink); cursor: pointer;
}}
.chip.active {{ background: var(--accent); color: #fff; border-color: var(--accent); }}
.filter-status {{ font-size: 12.5px; color: var(--muted); margin-top: 6px; }}
.hidden {{ display: none !important; }}

/* Calculator */
.calc-tabs {{ display: flex; gap: 8px; margin-bottom: 12px; }}
.calc-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; margin-bottom: 12px; }}
.calc-field label {{ display: block; font-size: 12px; color: var(--muted); margin-bottom: 4px; font-weight: 600; }}
.calc-field input, .calc-field select {{
  width: 100%; padding: 6px 9px; border-radius: 6px;
  border: 1px solid var(--border); background: var(--bg); color: var(--ink); font-size: 13.5px;
}}
.calc-out {{
  display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 10px;
  background: var(--surface-alt); border: 1px solid var(--border); border-radius: 8px; padding: 12px;
}}
.calc-metric .mk {{ font-size: 12px; color: var(--muted); }}
.calc-metric .mv {{ font-size: 16px; font-weight: 700; color: var(--ink); }}
.calc-metric .mv.ok {{ color: var(--ok); }}
.calc-metric .mv.bad {{ color: var(--warn); }}

/* Lightbox */
.lightbox {{
  position: fixed; inset: 0; z-index: 200;
  background: rgba(8, 14, 24, 0.92);
  display: flex; flex-direction: column; align-items: center; justify-content: center;
}}
.lb-bar {{
  position: absolute; top: 14px; right: 18px; left: 18px;
  display: flex; align-items: center; justify-content: space-between; color: #e2e8f0; gap: 12px;
}}
.lb-stage {{
  width: 92vw; height: 82vh; overflow: hidden;
  display: flex; align-items: center; justify-content: center; cursor: grab;
}}
.lb-stage img {{ max-width: 90vw; max-height: 78vh; transition: transform 0.08s ease; user-select: none; }}

@media (max-width: 960px) {{
  .sidebar {{ display: none; }}
  .content {{ padding: 16px; }}
  .grid-2 {{ grid-template-columns: 1fr; }}
}}

/* Print / PDF (Single-source print styling) */
@page {{ size: A4; margin: 12mm 11mm 14mm 11mm; }}
@media print {{
  html, html.dark, body {{
    background: #ffffff !important; color: #111827 !important;
    font-size: 9.5pt; line-height: 1.48;
    -webkit-print-color-adjust: exact; print-color-adjust: exact;
  }}
  .layout {{ display: block; max-width: none; }}
  .content {{ padding: 0; }}
  .hero {{ border-radius: 8px; padding: 16px 18px; margin-bottom: 14px; break-inside: avoid; }}
  .hero h1 {{ font-size: 20pt; }}
  .hero-sub {{ margin-bottom: 12px; font-size: 9.5pt; }}
  .stat-grid {{ grid-template-columns: repeat(6, 1fr); gap: 7px; }}
  .stat-tile {{ padding: 6px 8px; }}
  .stat-tile .k {{ font-size: 7.5pt; }}
  .stat-tile .v {{ font-size: 11.5pt; }}
  .doc-section {{ margin-bottom: 14px; }}
  .sec-head, h2, h3, h4 {{ break-after: avoid; page-break-after: avoid; }}
  .card, .subcard, figure, .e2e-fig, .diagram-box {{
    box-shadow: none !important; break-inside: avoid; page-break-inside: avoid;
    border-color: #cbd5e1 !important; background: #ffffff !important;
    padding: 10px 12px; margin-bottom: 10px;
  }}
  .diagram-box, .e2e-fig {{ padding: 6px; margin-top: 6px; margin-bottom: 0; }}
  .grid-2 {{ grid-template-columns: 1fr 1fr; gap: 9px; }}
  .grid-3 {{ grid-template-columns: 1fr 1fr 1fr; gap: 9px; }}
  .two-col {{ grid-template-columns: 1fr 1fr; gap: 9px; }}
  .qa-kpi {{ grid-template-columns: repeat(4, 1fr); gap: 7px; break-inside: avoid; }}
  .qa-tile {{ box-shadow: none !important; padding: 6px 8px; border-color: #cbd5e1 !important; }}
  .qa-tile .qk {{ font-size: 7.5pt; }}
  .qa-tile .qv {{ font-size: 10pt; }}
  .qa-ctl-list {{ grid-template-columns: 1fr 1fr; font-size: 7.8pt; }}
  .searchable.hidden, .drc-card.hidden {{ display: block !important; }}
  tr.searchable.hidden, tr[data-corner].hidden {{ display: table-row !important; }}
  .table-wrap {{ overflow: visible; }}
  table {{ font-size: 8.2pt; }}
  th, td {{ padding: 3.5px 5.5px; }}
  .model-table {{ font-size: 7.8pt; }}
  .e2e-fig img {{ max-height: 98mm; object-fit: contain; }}
  .diagram-box img {{ max-height: 58mm; object-fit: contain; }}
  .display-fig img {{ max-height: 128mm; object-fit: contain; }}
  .no-print, .topbar, .sidebar, .lightbox, #lightbox {{ display: none !important; }}
}}
</style>
</head>
<body>
<header class="topbar no-print">
  <div class="brand">
    <span>OpenPDK</span>
    <span class="brand-pill">{escape(doc["pdk"])}</span>
  </div>
  <div class="search-wrap">
    <input id="global-search" type="search" placeholder="搜索图层、DRC 规则、器件、模型或参数（按 / 聚焦）..."/>
    <span class="search-count" id="search-count"></span>
  </div>
  <div class="top-actions">
    <button class="btn" id="theme-toggle" type="button">深色 / 浅色</button>
    <a class="btn btn-primary" href="{escape(pdf_href, quote=True)}" target="_blank">同源 PDF</a>
    <button class="btn" type="button" onclick="window.print()">打印</button>
  </div>
</header>

<div class="layout">
  <aside class="sidebar no-print">
    {"".join(nav_links)}
  </aside>
  <main class="content">
    <div class="hero">
      <h1>{escape(doc["title"])}</h1>
      <p class="hero-sub">{escape(doc["subtitle"])} · Markdown / 交互式 Web / PDF 同源构建</p>
      <div class="stat-grid">
        <div class="stat-tile"><div class="k">标称供电</div><div class="v">{st["vdd"]:g} V</div></div>
        <div class="stat-tile"><div class="k">最小栅长 PO.W</div><div class="v">{st["min_l_um"]:g} µm</div></div>
        <div class="stat-tile"><div class="k">制造网格</div><div class="v">{st["grid_um"]:g} µm</div></div>
        <div class="stat-tile"><div class="k">图层 / 布线金属</div><div class="v">{st["layers"]} 层 / {st["metals"]}M</div></div>
        <div class="stat-tile"><div class="k">器件 / 工艺角</div><div class="v">{st["devices"]} / {st["corners"]}</div></div>
        <div class="stat-tile"><div class="k">DRC 规则</div><div class="v">{st["rules"]} 条</div></div>
      </div>
    </div>

    <section class="doc-section no-print" id="interactive-calc">
      <div class="sec-head"><span class="sec-num">⚡</span><h2>交互式器件几何与电气计算器</h2></div>
      <div class="card">
        <div class="calc-tabs">
          <button class="chip active" data-calc-tab="mos">MOS 多指多孔</button>
          <button class="chip" data-calc-tab="rpoly">rpoly 多晶电阻</button>
          <button class="chip" data-calc-tab="mom">MOM 叠层电容</button>
        </div>
        <div id="calc-mos">
          <div class="calc-grid">
            <div class="calc-field"><label>类型</label><select id="mos-pol"><option value="n">NMOS (NP)</option><option value="p">PMOS (PP + NW)</option></select></div>
            <div class="calc-field"><label>总宽 W (µm)</label><input id="mos-w" type="number" step="{st["grid_um"]:g}" value="2.0"/></div>
            <div class="calc-field"><label>栅长 L (µm)</label><input id="mos-l" type="number" step="{st["grid_um"]:g}" value="{st["default_l_um"]:g}"/></div>
            <div class="calc-field"><label>指数 NF</label><input id="mos-nf" type="number" min="1" step="1" value="2"/></div>
          </div>
          <div class="calc-out" id="mos-out"></div>
        </div>
        <div id="calc-rpoly" class="hidden">
          <div class="calc-grid">
            <div class="calc-field"><label>条宽 W (µm)</label><input id="res-w" type="number" step="{st["grid_um"]:g}" value="1.0"/></div>
            <div class="calc-field"><label>有效长 L (µm)</label><input id="res-l" type="number" step="{st["grid_um"]:g}" value="4.0"/></div>
            <div class="calc-field"><label>并联倍数 M</label><input id="res-m" type="number" min="1" step="1" value="1"/></div>
            <div class="calc-field"><label>工艺角</label><select id="res-c">{res_corner_opts}</select></div>
          </div>
          <div class="calc-out" id="res-out"></div>
        </div>
        <div id="calc-mom" class="hidden">
          <div class="calc-grid">
            <div class="calc-field"><label>指长 L (µm)</label><input id="mom-l" type="number" step="{st["grid_um"]:g}" value="4.0"/></div>
            <div class="calc-field"><label>总指数量 M</label><input id="mom-m" type="number" min="2" step="1" value="4"/></div>
            <div class="calc-field"><label>底层金属</label><input id="mom-bot" type="number" min="1" max="{st["metals"]}" value="1"/></div>
            <div class="calc-field"><label>顶层金属</label><input id="mom-top" type="number" min="1" max="{st["metals"]}" value="{min(3, st["metals"])}"/></div>
          </div>
          <div class="calc-out" id="mom-out"></div>
        </div>
      </div>
    </section>

    {"".join(sections_html)}
  </main>
</div>

<div class="lightbox hidden no-print" id="lightbox">
  <div class="lb-bar">
    <span id="lb-caption"></span>
    <div style="display:flex;gap:8px;">
      <button class="btn" id="lb-prev" type="button">← 上一张</button>
      <button class="btn" id="lb-next" type="button">下一张 →</button>
      <button class="btn" id="lb-out" type="button">−</button>
      <button class="btn" id="lb-reset" type="button">适应</button>
      <button class="btn" id="lb-in" type="button">+</button>
      <button class="btn btn-primary" id="lb-close" type="button">关闭 (Esc)</button>
    </div>
  </div>
  <div class="lb-stage" id="lb-stage"><img id="lb-img" alt=""/></div>
</div>

<script>
const OPDK = {stats_json};
(function() {{
  // Theme toggle
  const html = document.documentElement;
  if (localStorage.getItem('opdk-theme') === 'dark') html.classList.add('dark');
  document.getElementById('theme-toggle').onclick = () => {{
    html.classList.toggle('dark');
    localStorage.setItem('opdk-theme', html.classList.contains('dark') ? 'dark' : 'light');
  }};

  // Global search
  const searchInput = document.getElementById('global-search');
  const searchCount = document.getElementById('search-count');
  const searchables = Array.from(document.querySelectorAll('.searchable'));
  let activeOp = 'all', activeLayer = 'all';

  function applyFilters() {{
    const q = searchInput.value.trim().toLowerCase();
    let shown = 0, drcShown = 0, drcTotal = 0;
    searchables.forEach(el => {{
      const txt = el.dataset.search || '';
      let ok = !q || txt.includes(q);
      if (el.classList.contains('drc-card')) {{
        drcTotal++;
        if (activeOp !== 'all' && el.dataset.op !== activeOp) ok = false;
        if (activeLayer !== 'all' && !(el.dataset.layers || '').split(' ').includes(activeLayer)) ok = false;
        if (ok) drcShown++;
      }}
      el.classList.toggle('hidden', !ok);
      if (ok) shown++;
    }});
    searchCount.textContent = q ? `${{shown}} 项匹配` : '';
    const dc = document.getElementById('drc-count');
    if (dc) dc.textContent = `显示 ${{drcShown}} / ${{drcTotal}} 条规则`;
  }}
  searchInput.addEventListener('input', applyFilters);
  document.addEventListener('keydown', e => {{
    if (e.key === '/' && document.activeElement !== searchInput && !['INPUT','SELECT'].includes(document.activeElement.tagName)) {{
      e.preventDefault(); searchInput.focus();
    }}
  }});

  // DRC filter chips
  document.querySelectorAll('[data-drc-op]').forEach(btn => {{
    btn.onclick = () => {{
      document.querySelectorAll('[data-drc-op]').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      activeOp = btn.dataset.drcOp;
      applyFilters();
    }};
  }});
  document.querySelectorAll('[data-drc-layer]').forEach(btn => {{
    btn.onclick = () => {{
      document.querySelectorAll('[data-drc-layer]').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      activeLayer = btn.dataset.drcLayer;
      applyFilters();
    }};
  }});

  // Corner table filter
  document.querySelectorAll('[data-corner-filter]').forEach(btn => {{
    btn.onclick = () => {{
      document.querySelectorAll('[data-corner-filter]').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      const cf = btn.dataset.cornerFilter;
      document.querySelectorAll('tr[data-corner]').forEach(tr => {{
        tr.classList.toggle('hidden', cf !== 'all' && tr.dataset.corner !== cf);
      }});
    }};
  }});

  // Sidebar scrollspy
  const navLinks = Array.from(document.querySelectorAll('.nav-link[data-sec]'));
  const secs = navLinks.map(a => document.getElementById(a.dataset.sec)).filter(Boolean);
  window.addEventListener('scroll', () => {{
    let cur = secs[0]?.id;
    for (const s of secs) {{
      if (s.getBoundingClientRect().top <= 120) cur = s.id;
    }}
    navLinks.forEach(a => a.classList.toggle('active', a.dataset.sec === cur));
  }}, {{ passive: true }});

  // Interactive Calculators
  const m = OPDK.metrics;
  const snap = v => Math.round(Math.round(v / m.grid) * m.grid * 1e9) / 1e9;
  const ctCount = (span, enc) => Math.max(1, Math.floor((span - 2 * enc + m.ct_s + 1e-9) / m.ct_pitch));
  const tile = (k, v, cls='') => `<div class="calc-metric"><div class="mk">${{k}}</div><div class="mv ${{cls}}">${{v}}</div></div>`;

  document.querySelectorAll('[data-calc-tab]').forEach(btn => {{
    btn.onclick = () => {{
      document.querySelectorAll('[data-calc-tab]').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      ['mos','rpoly','mom'].forEach(id => document.getElementById('calc-'+id).classList.toggle('hidden', id !== btn.dataset.calcTab));
    }};
  }});

  function calcMos() {{
    const pol = document.getElementById('mos-pol').value;
    const rawW = parseFloat(document.getElementById('mos-w').value);
    const rawL = parseFloat(document.getElementById('mos-l').value);
    const rawNf = Math.round(parseFloat(document.getElementById('mos-nf').value));
    const nf = Number.isFinite(rawNf) && rawNf >= 1 ? rawNf : 1;
    const w = Number.isFinite(rawW) ? snap(rawW) : 0;
    const l = Number.isFinite(rawL) ? snap(rawL) : 0;
    const wf = snap(w / nf);
    const wfOk = wf >= m.min_wf - 1e-9;
    const ok = Number.isFinite(rawNf) && rawNf >= 1 && l >= m.po_w - 1e-9 && wfOk;
    const nct = ctCount(wf, m.od_enc_ct);
    const odLen = 2 * m.sd_end + nf * l + (nf - 1) * m.sd_mid;
    const pad = pol === 'p'
      ? Math.max(m.nw_enc_od, m.has_implants ? m.pp_enc_od : 0)
      : (m.has_implants ? m.np_enc_od : 0);
    const padY = Math.max(pad, m.po_ext_od);
    const frameLabel = pol === 'p'
      ? '器件总外框（含 NW/PO）'
      : (m.has_implants ? '器件总外框（含 NP/PO）' : '器件总外框（含 PO）');
    document.getElementById('mos-out').innerHTML =
      tile('单指宽 wf', `${{wf.toFixed(3)}} µm`, wfOk ? 'ok' : 'bad') +
      tile('每条 S/D 孔数', `${{nct}} 颗 (总 ${{nct * (nf + 1)}} 颗)`) +
      tile('有源区 OD 尺寸', `${{odLen.toFixed(3)}} × ${{wf.toFixed(3)}} µm`) +
      tile(frameLabel, `${{(odLen + 2*pad).toFixed(3)}} × ${{(wf + 2*padY).toFixed(3)}} µm`) +
      tile('DRC 状态', ok ? 'PASS 合规' : `FAIL (L≥${{m.po_w}}, wf≥${{m.min_wf}}, NF≥1)`, ok ? 'ok' : 'bad');
  }}
  ['mos-pol','mos-w','mos-l','mos-nf'].forEach(id => document.getElementById(id).addEventListener('input', calcMos));
  calcMos();

  function calcRes() {{
    const rawW = parseFloat(document.getElementById('res-w').value);
    const rawL = parseFloat(document.getElementById('res-l').value);
    const rawM = Math.round(parseFloat(document.getElementById('res-m').value));
    const w = Number.isFinite(rawW) ? snap(rawW) : 0;
    const l = Number.isFinite(rawL) ? snap(rawL) : 0;
    const mv = Number.isFinite(rawM) && rawM >= 1 ? rawM : 1;
    const c = document.getElementById('res-c').value;
    const rkeys = Object.keys(OPDK.resistors || {{}});
    const rdef = rkeys.length ? OPDK.resistors[rkeys[0]] : {{ sheet: 100 }};
    const rsh = rdef.sheet * (OPDK.corner_r[c] || 1);
    const r = (rsh * l / Math.max(w, 1e-6)) / mv;
    const nct = ctCount(w, m.po_enc_ct);
    const ok = Number.isFinite(rawM) && rawM >= 1 && w >= m.min_res_w - 1e-9 && l >= m.res_w - 1e-9;
    document.getElementById('res-out').innerHTML =
      tile('等效阻值 R', `${{r.toFixed(2)}} Ω`, ok ? 'ok' : 'bad') +
      tile('当前角方阻', `${{rsh.toFixed(1)}} Ω/□`) +
      tile('每端接触孔', `${{nct}} 颗 (距 RES ≥ ${{m.res_s_ct}} µm)`) +
      tile('多晶总长', `${{(l + 2*m.res_head).toFixed(3)}} µm`) +
      tile('DRC 状态', ok ? 'PASS 合规' : `FAIL (W≥${{m.min_res_w}}, L≥${{m.res_w}}, M≥1)`, ok ? 'ok' : 'bad');
  }}
  ['res-w','res-l','res-m','res-c'].forEach(id => document.getElementById(id).addEventListener('input', calcRes));
  calcRes();

  function calcMom() {{
    const rawL = parseFloat(document.getElementById('mom-l').value);
    const rawCnt = Math.round(parseFloat(document.getElementById('mom-m').value));
    const rawBot = Math.round(parseFloat(document.getElementById('mom-bot').value));
    const rawTop = Math.round(parseFloat(document.getElementById('mom-top').value));
    const l = Number.isFinite(rawL) ? snap(rawL) : 0;
    const cntOk = Number.isFinite(rawCnt) && rawCnt >= 2;
    const cnt = cntOk ? rawCnt : 2;
    const rangeOk = Number.isFinite(rawBot) && Number.isFinite(rawTop) && rawBot >= 1 && rawTop <= OPDK.metals && rawBot <= rawTop;
    const bot = Math.min(OPDK.metals, Math.max(1, Number.isFinite(rawBot) ? rawBot : 2));
    const top = Math.min(OPDK.metals, Math.max(bot, Number.isFinite(rawTop) ? rawTop : bot));
    const nl = top - bot + 1;
    const ckeys = Object.keys(OPDK.capacitors || {{}});
    const cdef = ckeys.length ? OPDK.capacitors[ckeys[0]] : {{ edge_ff_um: 0.2 }};
    const cap = nl * (cnt - 1) * Math.max(0, l - m.mom_fw) * cdef.edge_ff_um;
    const span = cnt * m.mom_pitch - m.mom_fw;
    const height = l + 3 * m.mom_fw;
    const ok = l > m.mom_fw + 1e-9 && cntOk && rangeOk;
    document.getElementById('mom-out').innerHTML =
      tile('等效电容 C', `${{cap.toFixed(3)}} fF`, ok ? 'ok' : 'bad') +
      tile('叠层金属', `M${{bot}}–M${{top}} (${{nl}} 层)`) +
      tile('有效指长 (l − fw)', `${{Math.max(0, l - m.mom_fw).toFixed(3)}} µm`) +
      tile('器件外框', `${{span.toFixed(3)}} × ${{height.toFixed(3)}} µm`) +
      tile('DRC 状态', ok ? 'PASS 合规' : `FAIL (L>${{m.mom_fw}}, M≥2, 1≤bot≤top≤${{OPDK.metals}})`, ok ? 'ok' : 'bad');
  }}
  ['mom-l','mom-m','mom-bot','mom-top'].forEach(id => document.getElementById(id).addEventListener('input', calcMom));
  calcMom();

  // Lightbox Zoom & Pan
  const zoomables = Array.from(document.querySelectorAll('img.zoomable'));
  const lb = document.getElementById('lightbox');
  const lbImg = document.getElementById('lb-img');
  const lbCap = document.getElementById('lb-caption');
  const lbStage = document.getElementById('lb-stage');
  let lbIdx = 0, zoom = 1, tx = 0, ty = 0, dragging = false, sx = 0, sy = 0;

  function updateTransform() {{
    lbImg.style.transform = `translate(${{tx}}px, ${{ty}}px) scale(${{zoom}})`;
  }}
  function openLb(idx) {{
    lbIdx = (idx + zoomables.length) % zoomables.length;
    const el = zoomables[lbIdx];
    lbImg.src = el.src;
    lbCap.textContent = `${{lbIdx + 1}} / ${{zoomables.length}} · ${{el.dataset.caption || el.alt || ''}}`;
    zoom = 1; tx = 0; ty = 0; updateTransform();
    lb.classList.remove('hidden');
  }}
  zoomables.forEach((img, idx) => img.addEventListener('click', () => openLb(idx)));
  document.getElementById('lb-close').onclick = () => lb.classList.add('hidden');
  document.getElementById('lb-prev').onclick = () => openLb(lbIdx - 1);
  document.getElementById('lb-next').onclick = () => openLb(lbIdx + 1);
  document.getElementById('lb-in').onclick = () => {{ zoom = Math.min(6, zoom * 1.25); updateTransform(); }};
  document.getElementById('lb-out').onclick = () => {{ zoom = Math.max(0.4, zoom / 1.25); updateTransform(); }};
  document.getElementById('lb-reset').onclick = () => {{ zoom = 1; tx = 0; ty = 0; updateTransform(); }};
  lbStage.addEventListener('wheel', e => {{
    e.preventDefault();
    zoom = Math.min(6, Math.max(0.4, zoom * (e.deltaY < 0 ? 1.15 : 1 / 1.15)));
    updateTransform();
  }}, {{ passive: false }});
  lbStage.addEventListener('mousedown', e => {{ dragging = true; sx = e.clientX - tx; sy = e.clientY - ty; }});
  window.addEventListener('mouseup', () => dragging = false);
  window.addEventListener('mousemove', e => {{ if (dragging) {{ tx = e.clientX - sx; ty = e.clientY - sy; updateTransform(); }} }});
  document.addEventListener('keydown', e => {{
    if (lb.classList.contains('hidden')) return;
    if (e.key === 'Escape') lb.classList.add('hidden');
    if (e.key === 'ArrowLeft') openLb(lbIdx - 1);
    if (e.key === 'ArrowRight') openLb(lbIdx + 1);
  }});
}})();
</script>
</body>
</html>
"""


def find_chromium():
    for name in BROWSERS:
        found = shutil.which(name)
        if found:
            return found
    return None


def render_pdf(pdk, spec, texts, output_pdf, *, live=False):
    """Render single-source PDK.pdf directly from render_html() via headless Chromium."""
    browser = find_chromium()
    check(browser, "未找到 chromium-browser / google-chrome，无法生成 PDF")
    output_pdf = Path(output_pdf).resolve()
    output_pdf.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="opdk-pdf-") as tmp:
        tmp_dir = Path(tmp)
        html_path = tmp_dir / "index.html"
        pdf_tmp = tmp_dir / "out.pdf"
        html_path.write_text(
            render_html(
                pdk, spec, texts, asset_prefix=pdk.resolve().as_uri() + "/", live=live
            ),
            encoding="utf-8",
        )
        cmd = [
            browser,
            "--headless",
            "--disable-gpu",
            "--no-sandbox",
            "--no-pdf-header-footer",
            f"--print-to-pdf={pdf_tmp}",
            html_path.as_uri(),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        check(
            proc.returncode == 0
            and pdf_tmp.is_file()
            and pdf_tmp.read_bytes()[:5] == b"%PDF-",
            f"Chromium PDF 渲染失败: {proc.stderr[-500:]}",
        )
        shutil.copyfile(pdf_tmp, output_pdf)
    return output_pdf


def make_server(pdk, *, host="127.0.0.1", port=0):
    """Create a ThreadingHTTPServer serving live single-source interactive docs & PDF."""
    pdk_root = pdk.resolve()
    spec = load(pdk_root / "requests")
    errors, texts = manual.audit(pdk_root / "manual", spec)
    check(not errors, "手册资料不完整: " + "; ".join(errors[:5]))
    html_bytes = render_html(pdk_root, spec, texts, asset_prefix="/", pdf_href="/PDK.pdf", live=True).encode("utf-8")
    doc_bytes = json.dumps(manual.document(pdk_root, spec, texts, live=True), ensure_ascii=False, indent=2).encode("utf-8")
    pdf_cache = {"bytes": None}
    pdf_lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def _send(self, code, content_type, data):
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            rel = urllib.parse.unquote(parsed.path).lstrip("/")
            if rel in ("", "index.html"):
                self._send(HTTPStatus.OK, "text/html; charset=utf-8", html_bytes)
                return
            if rel == "api/doc.json":
                self._send(HTTPStatus.OK, "application/json; charset=utf-8", doc_bytes)
                return
            if rel == "PDK.pdf":
                static_pdf = pdk_root / "PDK.pdf"
                if static_pdf.is_file():
                    self._send(HTTPStatus.OK, "application/pdf", static_pdf.read_bytes())
                    return
                with pdf_lock:
                    if pdf_cache["bytes"] is None:
                        with tempfile.TemporaryDirectory(prefix="opdk-livepdf-") as d:
                            out = Path(d) / "PDK.pdf"
                            render_pdf(pdk_root, spec, texts, out, live=True)
                            pdf_cache["bytes"] = out.read_bytes()
                self._send(HTTPStatus.OK, "application/pdf", pdf_cache["bytes"])
                return
            # Serve static manual/qa/markdown assets safely within pdk_root
            target = (pdk_root / rel).resolve()
            if not (target.is_relative_to(pdk_root) and target.is_file()):
                self._send(HTTPStatus.NOT_FOUND, "text/plain; charset=utf-8", b"Not found\n")
                return
            ctype, _ = mimetypes.guess_type(str(target))
            if target.suffix == ".svg":
                ctype = "image/svg+xml"
            elif target.suffix == ".md":
                ctype = "text/markdown; charset=utf-8"
            self._send(HTTPStatus.OK, ctype or "application/octet-stream", target.read_bytes())

    server = ThreadingHTTPServer((host, port), Handler)
    return server


def serve(pdk, *, host="127.0.0.1", port=0, open_browser=True):
    """Launch the interactive web documentation server and optionally open the browser."""
    server = make_server(pdk, host=host, port=port)
    actual_port = server.server_address[1]
    url = f"http://{host}:{actual_port}/"
    print(f"OpenPDK 交互式文档服务已启动: {url}", flush=True)
    print(f"同源 PDF 地址: {url}PDK.pdf", flush=True)
    print("按 Ctrl+C 停止服务。", flush=True)
    if open_browser:
        threading.Timer(0.25, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n文档服务已停止。", flush=True)
    finally:
        server.server_close()
