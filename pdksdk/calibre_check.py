"""Calibre regression on local OA exports. Keep all tool artifacts in the run."""
import math
from pathlib import Path
import re
import shutil
import subprocess
from . import calibre, technology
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
    tech = spec["technology"]
    boxes = []

    def box(k, x, y, u, v):
        boxes.append((k, x + offset, y, u + offset, v))

    for i, (op, k, *args) in enumerate(spec["rules"].values()):
        offset = i * 20
        limit = args[-1] + delta * tech["grid_um"]
        check(limit > 0, "rule threshold too small for a grid-step probe")
        if op == "width":
            box(k, 0, 0, limit, 1 + limit)
        elif op == "spacing":
            box(k, 0, 0, 1, 1)
            box(k, 1 + limit, 0, 2 + limit, 1)
        else:
            box(args[0], 0, 0, 1, 1)
            box(k, -limit, -1, 2, 2)
        # Satisfy other enclosure rules on the same test cut.
        for rule in spec["rules"].values():
            if (
                rule[0] == "enclosure"
                and rule[2] == (args[0] if op == "enclosure" else k)
                and rule[1] != k
            ):
                box(rule[1], -2, -2, 6, 6)
    return boxes


def annotated(layout, spec, cell, db):
    """The mini Stream fixture has no text. Supply only its known external pins."""
    top = layout.cell(cell)
    check(top is not None, f"missing GDS cell {cell}")
    if cell.startswith("inv_"):
        labels = [
            ("in", -0.7, 2, "M1"),
            ("out", 1.7, 2, "M1"),
            ("vdd", -0.6, 3.5, "M1"),
            ("vss", -0.6, 0.5, "M1"),
            ("vdd", -0.25, 4.6, "NW"),
            ("vss", -0.25, 1, None),
        ]
    elif any(cell.startswith(f"test_{r}_") for r in spec["resistors"]):
        length = float(cell.split("_")[-1])
        labels = [("a", 0, 0.5, "M1"), ("b", length, 0.5, "M1")]
    else:
        length = float(cell.split("_")[-2][1:])
        labels = [("a", 0.2, 0.2, "M2"), ("b", 0.2, length + 1, "M2")]
    for n, x, y, k in labels:
        pair = (
            spec["technology"]["display"][k][:2] if k else [calibre.bulk_text(spec), 0]
        )
        top.shapes(layout.layer(*pair)).insert(db.DText(n, x, y))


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
        check(
            set(results) == {k.upper() for k in spec["rules"]}
            and all((n > 0) == (delta == -1) for n in results.values()),
            f"Calibre DRC {case}: {results}, see {folder}",
        )
        counts[case] = len(results)
        violations[case] = results
    layout = db.Layout()
    layout.read(str(run / "out.gds"))
    cells = [c for c, _ in technology.placements(spec)]
    for cell in cells:
        annotated(layout, spec, cell, db)
    gds = work / "labelled.gds"
    layout.write(str(gds))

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
    plain = prepare("pex", "inv_svt", "pex")
    shutil.copyfile(gds, plain / "layout.gds")
    measured = xrc(plain, lib, False)
    # A second fixture moves the output route up one layer, retaining both landings.
    stacked = prepare("pex_via", "inv_svt", "pex")
    via = next(
        v
        for v in technology.resolve(spec)[1].values()
        if (v["bottom"], v["top"]) == ("M1", "M2")
    )
    cell = layout.cell("inv_svt")

    def shapes(k):
        return cell.shapes(layout.layer(*spec["technology"]["display"][k][:2]))

    m1 = shapes("M1")
    for shape in list(m1.each()):
        if (shape.is_text() and shape.text.string == "out") or (
            shape.is_box() and shape.box.left == round(1.5 / layout.dbu)
        ):
            shapes("M2").insert(shape)
            shape.delete()
    h = via["width"] / 2
    for y in (0.5, 3.5):
        shapes(via["cut"]).insert(db.DBox(1.7 - h, y - h, 1.7 + h, y + h))
        m1.insert(db.DBox(1.5, y - 0.2, 1.9, y + 0.2))
    layout.write(str(stacked / "layout.gds"))
    via_rc = xrc(stacked, lib, True)
    return dict(
        drc=counts,
        violations=violations,
        lvs=cells,
        rejected=bad,
        pex=measured,
        pex_via=via_rc,
    )


def xrc(folder, lib, stacked):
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
    check("INV_SVT" in report and (folder / "pex.sp").is_file(), "missing xRC netlist")
    # Independent rectangle areas and route lengths in squares. Sum of
    # resistor elements is a regression metric, not an effective resistance.
    cap = (0.68 + 0.68 + 0.92) * METALS["M1"][1]
    res = (2.75 + 2.75 + 4.5) * METALS["M1"][0]
    if stacked:
        cap += 2 * 0.16 * METALS["M1"][1] + 1.36 * METALS["M2"][1]
        res += 7.5 * METALS["M2"][0] + 2 * VIA_R
    else:
        cap += 1.36 * METALS["M1"][1]
        res += 7.5 * METALS["M1"][0]
    nets = (folder / "pex.sp.pex").read_text()
    measured = {}
    for prefix, unit, expected in [("c", "f", cap), ("r", "", res)]:
        values = re.findall(
            rf"^{prefix}\d+\s+\S+\s+\S+\s+([0-9.eE+-]+){unit}\s*$", nets, re.M | re.I
        )
        total = sum(map(float, values))
        check(
            math.isclose(total, expected, rel_tol=0.001),
            f"xRC {prefix} {total} != {expected}: {folder}",
        )
        measured["cap_ff" if prefix == "c" else "res_ohm"] = total
    return measured
