"""Calibre regression on local OA exports (DRC probes, physical-tap LVS, multi-metal xRC)."""
import math
from pathlib import Path
import re
import shutil
import subprocess
from . import build, calibre, geom, technology
from .spec import check
from .connectivity import METALS, VIA_R


def execute(folder, log, *args):
    path = folder / (log + ".log")
    with path.open("w") as stream:
        status = subprocess.run(
            ["calibre", *args],
            cwd=folder,
            stdout=stream,
            stderr=subprocess.STDOUT,
            timeout=180,
        )
    text = path.read_text(errors="replace")
    check(
        status.returncode == 0 and not re.search(r"^ERROR:", text, re.M),
        f"Calibre failed: {path}",
    )
    return text


def panels(spec, db, delta):
    """Put one independent probe per rule on a common GDS top."""
    layout = db.Layout()
    tech = spec["technology"]
    layout.dbu = 1 / tech["dbu"]
    top = layout.create_cell("TOP")

    for k, x, y, u, v in probes(spec, delta):
        layer = layout.layer(*tech["display"][k][:2])
        top.shapes(layer).insert(db.DBox(x, y, u, v))
    return layout


def probes(spec, delta):
    """Generate clean isolated DRC boundary probes for every rule operator."""
    tech = spec["technology"]
    m = geom.metrics(spec)
    grid = tech["grid_um"]
    boxes = []

    def box(k, x, y, u, v):
        boxes.append((k, round(x + offset, 9), round(y, 9), round(u + offset, 9), round(v, 9)))

    def safe_w(k):
        return max(geom.rule_val(spec, k + ".W", 0.5), 1.0)

    def cover_od_implant(x, y, u, v):
        """Wrap isolated OD test probes with NP so unimplanted-OD checks do not cross-fire."""
        if m["has_implants"]:
            pad = geom.snap(max(m["np_enc_od"] + 0.1, safe_w("NP") / 2.0), grid)
            box("NP", x - pad, y - pad, u + pad, v + pad)

    def cover_enclosures(inner_k, x, y, u, v, skip_outer=None):
        """Satisfy all OTHER enclosure rules on inner_k so only the tested rule fires."""
        for rule in spec["rules"].values():
            if rule[0] == "enclosure" and rule[2] == inner_k and rule[1] != skip_outer:
                if inner_k == "CT" and rule[1] in ("OD", "PO"):
                    continue
                if inner_k == "OD" and rule[1] in ("NW", "NP", "PP"):
                    continue
                pad = max(rule[-1] + 0.1, safe_w(rule[1]) / 2)
                box(rule[1], x - pad, y - pad, u + pad, v + pad)

    for i, (rname, rule) in enumerate(spec["rules"].items()):
        offset = i * 25.0
        op, k, *args = rule
        if op == "disjoint":
            # delta=-1: overlap; delta=0: abut; delta=+1: separate
            other = args[0]
            w1, w2 = safe_w(k), safe_w(other)
            shift = -0.1 if delta == -1 else (0.0 if delta == 0 else 0.5)
            box(k, 0, 0, w1, w1)
            box(other, w1 + shift, 0, w1 + shift + w2, w2)
            continue
        limit = round(args[-1] + delta * grid, 9)
        check(limit > 0, f"rule {rname} threshold too small for a grid-step probe")
        if op == "width":
            h = max(2.0, limit + 1.0)
            box(k, 0, 0, limit, h)
            if k == "OD":
                cover_od_implant(0, 0, limit, h)
        elif op == "exact_width":
            box(k, 0, 0, limit, limit)
            cover_enclosures(k, 0, 0, limit, limit)
            if k == "CT":
                p = max(m["od_enc_ct"] + 0.1, safe_w("OD") / 2)
                box("OD", -p, -p, limit + p, limit + p)
                cover_od_implant(-p, -p, limit + p, limit + p)
        elif op == "spacing":
            if k in ("CT", "V1", "V2", "V3"):
                sz = geom.rule_val(spec, k + ".W", 0.2)
                box(k, 0, 0, sz, sz)
                box(k, sz + limit, 0, 2 * sz + limit, sz)
                cover_enclosures(k, 0, 0, 2 * sz + limit, sz)
                if k == "CT":
                    p = max(m["od_enc_ct"] + 0.1, safe_w("OD") / 2)
                    box("OD", -p, -p, 2 * sz + limit + p, sz + p)
                    cover_od_implant(-p, -p, 2 * sz + limit + p, sz + p)
            else:
                sz = max(safe_w(k), 1.0)
                box(k, 0, 0, sz, sz)
                box(k, sz + limit, 0, 2 * sz + limit, sz)
                if k == "OD":
                    cover_od_implant(0, 0, 2 * sz + limit, sz)
        elif op == "spacing2":
            other = args[0]
            if k == "PO" and other == "CT":
                # Poly gate next to CT sitting on OD (clear of all other rules)
                cw = m["ct_w"]
                pe = m["po_ext_od"] + 0.1
                oe = m["od_enc_ct"] + 0.1
                gw = max(m["po_w"], 0.2)
                # Put OD under both gate and CT with ample extension
                od_left = -m["od_ext_po"] - 0.2
                od_right = gw + limit + cw + oe + 0.5
                box("OD", od_left, 0, od_right, 1.0)
                cover_od_implant(od_left, 0, od_right, 1.0)
                box("PO", 0, -pe, gw, 1.0 + pe)
                box("CT", gw + limit, 0.4, gw + limit + cw, 0.4 + cw)
                cover_enclosures("CT", gw + limit, 0.4, gw + limit + cw, 0.4 + cw)
            elif k == "NW" and other == "OD":
                sz = max(safe_w("NW"), 1.0)
                odw = max(safe_w("OD"), 1.0)
                box("NW", 0, 0, sz, sz)
                box("OD", sz + limit, 0, sz + limit + odw, odw)
                cover_od_implant(sz + limit, 0, sz + limit + odw, odw)
            elif k == "RES" and other == "CT":
                cw = m["ct_w"]
                rw = max(safe_w("RES"), 1.0)
                box("RES", 0, 0, rw, rw)
                box("CT", rw + limit, 0.4, rw + limit + cw, 0.4 + cw)
                cover_enclosures("CT", rw + limit, 0.4, rw + limit + cw, 0.4 + cw)
                p = max(m["po_enc_ct"] + 0.1, 0.3)
                box("PO", rw + limit - p, 0.4 - p, rw + limit + cw + p, 0.4 + cw + p)
            else:
                s1, s2 = safe_w(k), safe_w(other)
                box(k, 0, 0, s1, s1)
                box(other, s1 + limit, 0, s1 + limit + s2, s2)
                if k == "OD":
                    cover_od_implant(0, 0, s1, s1)
                if other == "OD":
                    cover_od_implant(s1 + limit, 0, s1 + limit + s2, s2)
        elif op == "enclosure":
            inner = args[0]
            if inner in ("CT", "V1", "V2", "V3"):
                sz = geom.rule_val(spec, inner + ".W", 0.2)
                box(inner, 0, 0, sz, sz)
                # Left side at exactly `limit`, other 3 sides generous to guarantee clean single-edge test
                pad = max(limit + 0.2, safe_w(k))
                box(k, -limit, -pad, sz + pad, sz + pad)
                cover_enclosures(inner, 0, 0, sz, sz, skip_outer=k)
                if k == "OD":
                    cover_od_implant(-limit, -pad, sz + pad, sz + pad)
                elif inner == "CT" and k == "M1":
                    p = max(m["od_enc_ct"] + 0.2, 0.5)
                    box("OD", -p, -p, sz + p, sz + p)
                    cover_od_implant(-p, -p, sz + p, sz + p)
            else:
                sz = max(safe_w(inner), 0.6)
                pad = max(limit + 0.2, safe_w(k))
                box(inner, 0, 0, sz, sz)
                box(k, -limit, -pad, sz + pad, sz + pad)
                if inner == "OD" and k not in ("NP", "PP"):
                    cover_od_implant(0, 0, sz, sz)
                elif k == "OD":
                    cover_od_implant(-limit, -pad, sz + pad, sz + pad)
        elif op == "extension":
            inner = args[0]
            if k == "PO" and inner == "OD":
                gw = max(m["po_w"], 0.2)
                sd = max(m["od_ext_po"] + 0.2, 0.6)
                od_h = max(safe_w("OD"), 1.0)
                box("OD", -sd, 0, gw + sd, od_h)
                cover_od_implant(-sd, 0, gw + sd, od_h)
                box("PO", 0, -limit, gw, od_h + limit)
            elif k == "OD" and inner == "PO":
                gw = max(m["po_w"], 0.2)
                pe = max(m["po_ext_od"] + 0.2, 0.5)
                od_h = max(safe_w("OD"), 1.0)
                box("OD", -limit, 0, gw + limit, od_h)
                cover_od_implant(-limit, 0, gw + limit, od_h)
                box("PO", 0, -pe, gw, od_h + pe)
            else:
                box(inner, -1, 0, 2, 1)
                box(k, 0, -limit, 1, 1 + limit)
    return boxes


def expected_violation(rule, delta):
    op = rule[0]
    if op == "exact_width":
        return delta != 0
    return delta == -1


def verify(spec, lib, run, work):
    import klayout.db as db

    check((run / "out.gds").is_file(), f"missing OA Stream export in {run}")
    work.mkdir(parents=True, exist_ok=False)

    def prepare(key, top, kind):
        folder = work / key
        folder.mkdir()
        for name, text in calibre.render(spec, lib, top, kind).items():
            (folder / Path(name).name).write_text(text)
        return folder

    counts = {}
    violations = {}
    for case, delta in (("below", -1), ("equal", 0), ("above", 1), ("stream", None)):
        folder = prepare(case, "TOP" if delta is not None else "stream_check", "drc")
        if delta is None:
            shutil.copyfile(run / "out.gds", folder / "layout.gds")
        else:
            panels(spec, db, delta).write(str(folder / "layout.gds"))
        execute(folder, "drc", "-drc", lib + ".drc")
        text = (folder / "drc.summary").read_text()
        results = {
            k.upper(): int(n)
            for k, n in re.findall(
                r"RULECHECK\s+(\S+)\s+.*?TOTAL Result Count\s*=\s*(\d+)", text
            )
        }
        if delta is None:
            ok = set(results) == {k.upper() for k in spec["rules"]} and all(
                n == 0 for n in results.values()
            )
        else:
            ok = set(results) == {k.upper() for k in spec["rules"]} and all(
                (results[k.upper()] > 0) == expected_violation(rule, delta)
                for k, rule in spec["rules"].items()
            )
        check(ok, f"Calibre DRC {case}: {results}, see {folder}")
        counts[case] = len(results)
        violations[case] = results

    # Zero-extension & foundry integrity negative DRC probes (AUDIT-003 / AUDIT-004).
    m = geom.metrics(spec)
    grid = spec["technology"]["grid_um"]

    def run_drc_boxes(case, boxes):
        folder = prepare(case, "TOP", "drc")
        lay = db.Layout()
        lay.dbu = 1 / spec["technology"]["dbu"]
        top_c = lay.create_cell("TOP")
        for k, x0, y0, x1, y1 in boxes:
            top_c.shapes(lay.layer(*spec["technology"]["display"][k][:2])).insert(
                db.DBox(x0, y0, x1, y1)
            )
        lay.write(str(folder / "layout.gds"))
        execute(folder, "drc", "-drc", lib + ".drc")
        txt = (folder / "drc.summary").read_text()
        return {
            k.upper(): int(n)
            for k, n in re.findall(
                r"RULECHECK\s+(\S+)\s+.*?TOTAL Result Count\s*=\s*(\d+)", txt
            )
        }

    gw = max(m["po_w"], 0.2)
    sd = geom.snap(max(m["od_ext_po"] + 0.2, 0.6), grid)
    pe = geom.snap(max(m["po_ext_od"] + 0.2, 0.5), grid)
    od_h = max(m["od_w"], 1.0)
    imp_pad = geom.snap(max(m["np_enc_od"] + 0.1, geom.rule_val(spec, "NP.W", 0.44) / 2.0), grid)

    def with_np(x0, y0, x1, y1):
        return [("NP", x0 - imp_pad, y0 - imp_pad, x1 + imp_pad, y1 + imp_pad)] if m["has_implants"] else []

    if "PO.EXT.OD" in spec["rules"]:
        for tag, po_y0, po_y1 in (("drc_zero_po_both", 0.0, od_h), ("drc_zero_po_one", 0.0, od_h + pe)):
            res = run_drc_boxes(
                tag,
                [("OD", -sd, 0.0, gw + sd, od_h), ("PO", 0.0, po_y0, gw, po_y1)]
                + with_np(-sd, 0.0, gw + sd, od_h),
            )
            check(
                res.get("PO.EXT.OD", 0) > 0 and res.get("OD.EXT.PO", 0) == 0,
                f"Calibre DRC missed zero PO extension ({tag}): {res}",
            )
    if "OD.EXT.PO" in spec["rules"]:
        res = run_drc_boxes(
            "drc_zero_od_one",
            [("OD", -sd, 0.0, gw, od_h), ("PO", 0.0, -pe, gw, od_h + pe)]
            + with_np(-sd, 0.0, gw, od_h),
        )
        check(
            res.get("OD.EXT.PO", 0) > 0 and res.get("PO.EXT.OD", 0) == 0,
            f"Calibre DRC missed zero OD extension: {res}",
        )
    if "PO.S.CT" in spec["rules"]:
        cw = m["ct_w"]
        wide_g = geom.snap(max(gw, cw + 2 * m["po_enc_ct"] + 0.1), grid)
        cx0 = geom.snap((wide_g - cw) / 2.0, grid)
        cy0 = geom.snap((od_h - cw) / 2.0, grid)
        m1p = m["m1_enc_ct"] + 0.05
        res = run_drc_boxes(
            "drc_ct_on_gate",
            [
                ("OD", -sd, 0.0, wide_g + sd, od_h),
                ("PO", 0.0, -pe, wide_g, od_h + pe),
                ("CT", cx0, cy0, cx0 + cw, cy0 + cw),
                ("M1", cx0 - m1p, cy0 - m1p, cx0 + cw + m1p, cy0 + cw + m1p),
            ]
            + with_np(-sd, 0.0, wide_g + sd, od_h),
        )
        check(res.get("PO.S.CT", 0) > 0, f"Calibre DRC missed CT on gate: {res}")
    if "OD.ENC.CT" in spec["rules"] and "PO" in spec["layers"]:
        cw = m["ct_w"]
        m1p = max(m["m1_enc_ct"] + 0.1, m["m1_w"] / 2.0)
        res = run_drc_boxes(
            "drc_float_ct",
            [("CT", 0.0, 0.0, cw, cw), ("M1", -m1p, -m1p, cw + m1p, cw + m1p)],
        )
        check(res.get("OD.ENC.CT", 0) > 0, f"Calibre DRC missed floating CT: {res}")
    vt_markers = [d["marker"] for d in spec["mos"].values() if d["marker"]]
    if "NP.DISJOINT.PP" in spec["rules"] and len(vt_markers) >= 2:
        res = run_drc_boxes(
            "drc_lvt_hvt",
            [(vt_markers[0], 0.0, 0.0, 1.0, 1.0), (vt_markers[1], 0.5, 0.0, 1.5, 1.0)],
        )
        check(res.get("NP.DISJOINT.PP", 0) > 0, f"Calibre DRC missed LVT/HVT overlap: {res}")
    if "NP.ENC.OD" in spec["rules"] and m["has_implants"]:
        res = run_drc_boxes("drc_unimp_od", [("OD", 0.0, 0.0, 1.0, 1.0)])
        check(res.get("NP.ENC.OD", 0) > 0, f"Calibre DRC missed unimplanted OD: {res}")

    # out.gds already has real OA M1..M4/label text exported via mapfile (TEXTTYPE 2)!
    gds = run / "out.gds"
    cells = [c for c, _ in technology.placements(spec)]

    def lvs(cell, negative=False):
        folder = prepare(cell + ("_bad" if negative else ""), cell, "lvs")
        shutil.copyfile(gds, folder / "layout.gds")
        source = (run / (cell + ".cdl")).read_text()
        if negative:
            source, n = re.subn(r"(?i)\b(W|NFINGER)=[^\s]+", r"\1=7", source, count=1)
            check(n == 1, "negative test parameter absent")
        (folder / "source.cdl").write_text(source)
        log = execute(
            folder, "lvs", "-lvs", "-hier", "-spice", "extracted.sp", lib + ".lvs"
        )
        report = (folder / "lvs.report").read_text()
        check(
            ("LVS completed. INCORRECT." in log and "Property errors" in report)
            if negative
            else "LVS completed. CORRECT." in log,
            f"Calibre LVS: see {folder}/lvs.report",
        )

    for cell in cells:
        lvs(cell)
    bad = ["inv_svt"] + [
        next(c for c in cells if c.startswith(f"test_{k}_"))
        for k in (*spec["resistors"], *spec["capacitors"])
    ]
    for cell in bad:
        lvs(cell, True)

    # MOM cross-layer via-integrity & overflying-metal isolation checks (AUDIT-002).
    mom_novia_rejected = False
    mom_overfly_clean = False
    for cname in spec["capacitors"]:
        multi_cell = next(
            (c for c in cells if c.startswith(f"test_{cname}_") and "_b" in c), None
        )
        if multi_cell:
            nv_folder = prepare(multi_cell + "_novia", multi_cell, "lvs")
            layout = db.Layout()
            layout.read(str(gds))
            cell = layout.cell(multi_cell)
            cell.flatten(-1, True)
            for vk in ("V1", "V2", "V3"):
                if vk in spec["layers"]:
                    cell.shapes(
                        layout.layer(*spec["technology"]["display"][vk][:2])
                    ).clear()
            layout.write(str(nv_folder / "layout.gds"))
            shutil.copyfile(run / (multi_cell + ".cdl"), nv_folder / "source.cdl")
            log = execute(
                nv_folder, "lvs", "-lvs", "-hier", "-spice", "extracted.sp", lib + ".lvs"
            )
            check(
                "LVS completed. INCORRECT." in log,
                f"Calibre LVS missed deleted MOM vias: {nv_folder}/lvs.report",
            )
            mom_novia_rejected = True
        single_cell = next(
            (c for c in cells if c.startswith(f"test_{cname}_") and "_b" not in c), None
        )
        if single_cell and "M4" in spec["layers"]:
            of_folder = prepare(single_cell + "_overfly", single_cell, "lvs")
            layout = db.Layout()
            layout.read(str(gds))
            cell = layout.cell(single_cell)
            bb = cell.bbox()
            cy = (bb.bottom + bb.top) * layout.dbu / 2.0
            hw = geom.rule_val(spec, "M4.W", 0.4) / 2.0
            m4_l = layout.layer(*spec["technology"]["display"]["M4"][:2])
            cell.shapes(m4_l).insert(
                db.DBox(
                    bb.left * layout.dbu - 1.0,
                    cy - hw,
                    bb.right * layout.dbu + 1.0,
                    cy + hw,
                )
            )
            layout.write(str(of_folder / "layout.gds"))
            shutil.copyfile(run / (single_cell + ".cdl"), of_folder / "source.cdl")
            log = execute(
                of_folder, "lvs", "-lvs", "-hier", "-spice", "extracted.sp", lib + ".lvs"
            )
            check(
                "LVS completed. CORRECT." in log,
                f"Calibre LVS shorted or mis-extracted M4 overfly on MOM: {of_folder}/lvs.report",
            )
            mom_overfly_clean = True

    # Physical bulk-tap negative LVS test: deleting PTAP OD must cause LVS INCORRECT!
    if geom.metrics(spec)["has_implants"]:
        tap_folder = prepare("inv_svt_notap", "inv_svt", "lvs")
        layout = db.Layout()
        layout.read(str(gds))
        cell = layout.cell("inv_svt")
        od_layer = layout.layer(*spec["technology"]["display"]["OD"][:2])
        for shape in list(cell.shapes(od_layer).each()):
            if shape.is_box() and shape.box.bottom * layout.dbu < -0.1:
                shape.delete()
        layout.write(str(tap_folder / "layout.gds"))
        shutil.copyfile(run / "inv_svt.cdl", tap_folder / "source.cdl")
        log = execute(
            tap_folder, "lvs", "-lvs", "-hier", "-spice", "extracted.sp", lib + ".lvs"
        )
        check(
            "LVS completed. INCORRECT." in log,
            f"Calibre LVS missed missing body tap: {tap_folder}/lvs.report",
        )

    # xRC checks on real physical-tap inv_svt (M1) and stacked M1->V1->M2 variant.
    plain = prepare("pex", "inv_svt", "pex")
    shutil.copyfile(gds, plain / "layout.gds")
    measured = xrc(plain, spec, lib, db)

    stacked = prepare("pex_via", "inv_svt", "pex")
    layout = db.Layout()
    layout.read(str(gds))
    inv = build.inverter_geometry(spec, "svt")
    cell = layout.cell("inv_svt")
    m1_g = spec["technology"]["display"]["M1"][0]
    m2_g, m2_d = spec["technology"]["display"]["M2"][:2]
    m2_l = layout.layer(m2_g, m2_d)
    m2_lbl = layout.layer(m2_g, 2)
    v1_l = layout.layer(*spec["technology"]["display"]["V1"][:2])
    via = next(
        v
        for v in technology.resolve(spec)[1].values()
        if (v["bottom"], v["top"]) == ("M1", "M2")
    )
    # Move OUT port onto an M2 spur fed through V1 so both C and R increase across M1->V1->M2.
    ox = inv["labels"][1][2]
    oy = inv["labels"][1][3]
    for dt in (0, 2):
        lbl = layout.find_layer(m1_g, dt)
        if lbl is not None:
            for sh in list(cell.shapes(lbl).each()):
                if sh.is_text() and sh.text.string.lower() == "out":
                    sh.delete()
    hv = via["width"] / 2.0
    m2_h = max(geom.rule_val(spec, "M2.W", 0.28) / 2.0, hv + via["upper"])
    cell.shapes(v1_l).insert(db.DBox(ox - hv, oy - hv, ox + hv, oy + hv))
    cell.shapes(m2_l).insert(db.DBox(ox - m2_h, oy - m2_h, ox + 1.8 + m2_h, oy + m2_h))
    cell.shapes(m2_lbl).insert(db.DText("out", ox + 1.6, oy))
    layout.write(str(stacked / "layout.gds"))
    via_rc = xrc(stacked, spec, lib, db)
    check(
        via_rc["cap_ff"] > measured["cap_ff"] and via_rc["res_ohm"] > measured["res_ohm"],
        "xRC via/M2 spur did not increase RC",
    )
    return dict(
        drc=counts,
        violations=violations,
        lvs=cells,
        rejected=bad,
        tap_rejected=geom.metrics(spec)["has_implants"],
        zero_ext_rejected=True,
        integrity_rejected=True,
        mom_novia_rejected=mom_novia_rejected,
        mom_overfly_clean=mom_overfly_clean,
        pex=measured,
        pex_via=via_rc,
    )


_CAP_TO_FF = {
    "a": 1e-3,
    "af": 1e-3,
    "f": 1.0,
    "ff": 1.0,
    "p": 1e3,
    "pf": 1e3,
    "n": 1e6,
    "nf": 1e6,
    "u": 1e9,
    "uf": 1e9,
    "m": 1e12,
    "mf": 1e12,
    "": 1e15,
}

_CAP_VAL_RE = re.compile(
    r"^([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)(af|ff|pf|nf|uf|mf|[afpnum]?)$",
    re.I,
)


def parse_caps_ff(text, name_re=r"c_?\d+"):
    """Parse SPICE/xRC capacitor lines with full SI suffixes or bare Farads into fF."""
    vals = []
    line_re = re.compile(rf"^{name_re}\s+\S+\s+\S+\s+(\S+)\s*$", re.M | re.I)
    for token in line_re.findall(text):
        match = _CAP_VAL_RE.fullmatch(token)
        check(match is not None, f"unsupported capacitance value {token!r}")
        num, unit = match.groups()
        vals.append(float(num) * _CAP_TO_FF[unit.lower()])
    return vals


def xrc(folder, spec, lib, db):
    for step in ("phdb", "pdb", "fmt"):
        execute(
            folder,
            step,
            "-xrc",
            "-" + step,
            *(() if step == "phdb" else ("-rc",)),
            lib + ".pex",
        )
    report = (folder / "pex.report").read_text()
    top_sp = (folder / "pex.sp").read_text()
    check("INV_SVT" in report and (folder / "pex.sp").is_file(), "missing xRC netlist")
    # Verify physical bulk ties: every extracted MOS bulk must have a real DC resistor path to VSS/VDD!
    nets = (folder / "pex.sp.pex").read_text()
    if geom.metrics(spec)["has_implants"]:
        mos_lines = [s.split() for s in top_sp.splitlines() if re.match(r"^M\d+\s", s)]
        check(len(mos_lines) >= 2, "missing extracted MOS in pex.sp")
        pxi_files = list(folder.glob("pex.sp.*.pxi"))
        check(len(pxi_files) == 1, "missing xRC pxi file")
        pxi_text = pxi_files[0].read_text()
        sub_defs = {}
        for sname, header_pins, body in re.findall(
            r"^\.subckt\s+(\S+)\s+(.*?)\n(.*?)^\.ends", nets, re.M | re.S | re.I
        ):
            edges = re.findall(r"^r\d+\s+(\S+)\s+(\S+)\s+[0-9.eE+-]+\s*$", body, re.M | re.I)
            sub_defs[sname.upper()] = (header_pins.split(), edges)
        adj = {}
        for line in pxi_text.splitlines():
            parts = line.split()
            if len(parts) >= 3 and parts[0].lower().startswith("x_pm_"):
                sname = parts[-1].upper()
                actuals = parts[1:-1]
                formals, edges = sub_defs[sname]
                fmap = dict(zip(formals, actuals))
                for u, v in edges:
                    a = fmap.get(u, f"{sname}:{u}")
                    b = fmap.get(v, f"{sname}:{v}")
                    adj.setdefault(a, set()).add(b)
                    adj.setdefault(b, set()).add(a)
        for parts in mos_lines:
            bulk, mod = parts[4], parts[5].upper()
            target_rail = "VSS" if mod.startswith("N") else "VDD"
            seen, stack = {bulk}, [bulk]
            while stack:
                cur = stack.pop()
                for nxt in adj.get(cur, ()):
                    if nxt not in seen:
                        seen.add(nxt)
                        stack.append(nxt)
            check(
                target_rail in seen,
                f"floating bulk {bulk} (no DC path to {target_rail}) in xRC netlist: {parts}",
            )
    # Cross-check total extracted capacitance against merged GDS metal areas (within 1%).
    g = db.Layout()
    g.read(str(folder / "layout.gds"))
    c_expected = 0.0
    for ml in spec["technology"]["routes"]:
        gl, gd = spec["technology"]["display"][ml][:2]
        area = (
            db.Region(g.cell("inv_svt").begin_shapes_rec(g.layer(gl, gd)))
            .merged()
            .area()
            * g.dbu**2
        )
        c_expected += area * METALS[ml][1]
    c_vals = parse_caps_ff(nets, r"c\d+")
    r_vals = list(map(float, re.findall(r"^r\d+\s+\S+\s+\S+\s+([0-9.eE+-]+)\s*$", nets, re.M | re.I)))
    # Also include lumped capacitors written directly into top pex.sp (for single-node nets like IN).
    c_top = parse_caps_ff(top_sp, r"c_\d+")
    c_total = sum(c_vals) + sum(c_top)
    r_total = sum(r_vals)
    check(
        c_total > 0 and r_total > 0 and math.isclose(c_total, c_expected, rel_tol=0.01),
        f"xRC C {c_total} != area estimate {c_expected} fF (R={r_total}): {folder}",
    )
    return dict(cap_ff=c_total, res_ohm=r_total, area_cap_ff=c_expected)
