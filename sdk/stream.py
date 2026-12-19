"""Independent comparison of the OA fixture dump and both translated GDS files."""
from collections import Counter
from pathlib import Path
import subprocess
from . import geom
from .spec import check
from .technology import contact_vias, pin_label_layers, placements, resolve
from .fixture import read_shapes
from .rules import drc


def reference(spec):
    t = spec["technology"]
    m = geom.metrics(spec)
    result = {k: Counter() for k in spec["layers"]}

    def record(k, rect):
        coords = []
        for v in rect:
            grid = v / t["grid_um"]
            check(abs(grid - round(grid)) < 1e-7, f"off-grid {k} coordinate {v}")
            coords.append(round(v * t["dbu"]))
        result[k][tuple(coords)] += 1

    for cell, x in placements(spec):
        for k, rows in read_shapes(cell, spec).items():
            for a, b, c, d in rows:
                record(k, (a + x, b, c + x, d))
    via_layout = {k: [] for k in result}
    cw, od_e, po_e, m1_e = m["ct_w"], m["od_enc_ct"], m["po_enc_ct"], m["m1_enc_ct"]
    cvias = [name for name, _ in contact_vias(spec)]
    all_vias = cvias + list(t["vias"])
    _, resolved_vias = resolve(spec)
    for i, name in enumerate(all_vias):
        cx, cy = i * 6.0, -8.0
        if name in ("M1_OD", "M1_PO", "M1_NW", "M1_SUB"):
            bot = "PO" if name == "M1_PO" else "OD"
            be = po_e if name == "M1_PO" else od_e
            entries = [("CT", 0.0), (bot, be), ("M1", m1_e)]
            if name == "M1_OD" and m["has_implants"]:
                entries.append(("NP", be + m["np_enc_od"]))
            elif name == "M1_NW":
                entries.append(("NP", be + m["np_enc_od"]))
                entries.append(("NW", max(be, m1_e) + m["nw_enc_od"]))
            elif name == "M1_SUB":
                entries.append(("PP", be + m["pp_enc_od"]))
            for layer, enc in entries:
                h = round(cw / 2.0 + enc, 9)
                box = (round(cx - h, 9), round(cy - h, 9), round(cx + h, 9), round(cy + h, 9))
                record(layer, box)
                via_layout[layer].append(box)
        else:
            v = resolved_vias[name]
            for key, enc in [("cut", 0.0), ("bottom", v["lower"]), ("top", v["upper"])]:
                h = round(v["width"] / 2.0 + enc, 9)
                box = (round(cx - h, 9), round(cy - h, 9), round(cx + h, 9), round(cy + h, 9))
                record(v[key], box)
                via_layout[v[key]].append(box)
    drc(spec, via_layout)
    return result


def compare_gds(path, spec, expected):
    import klayout.db as db

    layout = db.Layout()
    layout.read(str(path))
    t = spec["technology"]
    check(abs(layout.dbu * t["dbu"] - 1) < 1e-8, f"{path} DBU mismatch")
    tops = layout.top_cells()
    check(len(tops) == 1 and tops[0].name == "stream_check", "unexpected GDS root")
    mapping = {tuple(v[:2]): k for k, v in t["display"].items()}
    pl_pairs = {
        (t["display"][k][0], dt)
        for k in pin_label_layers(spec)
        for dt in (1, 2)
    }
    actual = {k: Counter() for k in expected}
    for idx in layout.layer_indexes():
        info = layout.get_info(idx)
        key = (info.layer, info.datatype)
        if key in pl_pairs:
            continue
        check(key in mapping, f"{path} unmapped GDS layer {key}")
        for poly in db.Region(tops[0].begin_shapes_rec(idx)).each():
            check(poly.is_box(), f"{path} non-rectangular geometry")
            b = poly.bbox()
            actual[mapping[key]][(b.left, b.bottom, b.right, b.top)] += 1
    for k, counts in expected.items():
        check(
            actual[k] == counts,
            f"{path} geometry mismatch {k}: missing {counts-actual[k]}, extra {actual[k]-counts}",
        )
    return {k: sum(rows.values()) for k, rows in actual.items()}


def roundtrip(spec, lib):
    import klayout.db as db

    expected = reference(spec)
    dest = lib + "_stream"
    warnings = []
    for stage, source in [("out", lib), ("in", None), ("back", dest)]:
        log = stage + ".log"
        if source:
            args = [
                "strmout",
                "-library",
                source,
                "-view",
                "layout",
                "-topCell",
                "stream_check",
                "-strmFile",
                stage + ".gds",
                "-flattenPcells",
                "-flattenVias",
            ]
        else:
            args = [
                "strmin",
                "-library",
                dest,
                "-strmFile",
                "out.gds",
                "-attachTechFileOfLib",
                lib,
            ]
        with open(stage + ".console", "w") as f:
            subprocess.run(
                args + ["-layerMap", "layermap", "-logFile", log],
                stdout=f,
                stderr=subprocess.STDOUT,
                check=True,
                timeout=120,
            )
        lines = Path(log).read_text().splitlines()
        check(
            any("Translation completed. '0' error" in s for s in lines),
            log + " translation failure",
        )
        warnings.extend(s for s in lines if s.startswith("WARNING"))
        if source:
            counts = compare_gds(stage + ".gds", spec, expected)
    return dict(
        klayout=db.__version__,
        files=["out.gds", "back.gds"],
        rectangles=counts,
        total=sum(counts.values()),
        warnings=warnings,
    )
