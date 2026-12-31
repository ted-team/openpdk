from .spec import supply
from . import bjt, geom, mom, stream, netlist
from pathlib import Path
import subprocess
from .spec import check
from .rules import drc, boundaries
from .fixture import (
    read_shapes,
    extract,
    compare,
    pex,
    simulate,
    resistance,
    expect_failure,
)


def run(spec, lib, acceptance=False):
    rules = boundaries(spec)
    Path(lib).mkdir()
    Path("cds.lib").write_text(f"DEFINE {lib} ./{lib}\n")
    if spec["schematic"]:
        root = subprocess.check_output(["cds_root", "virtuoso"], text=True).strip()
        with open("cds.lib", "a") as f:
            f.write(f"DEFINE basic {root}/tools/dfII/etc/cdslib/basic\n")
    technology = {}
    if acceptance:
        from . import gate

        technology["vlink"] = gate.run(spec, lib)
    else:
        with open("console.log", "w") as log:
            subprocess.run(
                [
                    "virtuoso",
                    "-nocdsinit",
                    "-nograph",
                    "-replay",
                    str(Path("driver.il").resolve()),
                    "-log",
                    "oa.log",
                ],
                stdout=log,
                stderr=subprocess.STDOUT,
                check=True,
                timeout=150,
            )
        log = Path("oa.log").read_text()
        check(
            "*Error*" not in log and r"\o BUILD_OK" in log,
            "OA build failed, see oa.log",
        )
        if spec["technology"]:
            check(
                "was not defined" not in log and "BUILD_OK" in log,
                "display resources not loaded",
            )
    if spec["technology"]:
        technology["gds"] = stream.roundtrip(spec, lib)
    if spec["schematic"]:
        technology["schematic"] = netlist.run(spec, lib)
    if acceptance:
        from . import mirror, connectivity, characterize
        from . import calibre_check

        technology["calibre"] = calibre_check.verify(
            spec, lib, Path.cwd(), Path.cwd() / "calibre"
        )
        technology["connectivity"] = connectivity.selftest()
        technology["mirror"] = mirror.run(spec, lib)
        technology["characterization"] = characterize.run(spec)
    delays = {}
    ohms = {}
    for vt, d in spec["mos"].items():
        cell = "inv_" + vt
        layout = read_shapes(cell, spec)
        drc(spec, layout)
        devices, wires = extract(layout, spec)
        ref = Path(cell + ".inc").read_text().strip()
        if spec["schematic"]:
            ref = Path(cell + ".from_oa.inc").read_text().strip()
        compare(devices, ref)
        expect_failure(
            lambda: compare(devices, ref.replace("W=1u", "W=3u")), "LVS mismatch"
        )
        if d["marker"]:
            broken = dict(layout)
            broken[d["marker"]] = []
            expect_failure(
                lambda: compare(extract(broken, spec)[0], ref), "LVS mismatch"
            )
        delays[vt] = {}
        for corner in spec["corners"]:
            stage = cell + "_" + corner
            pre, pre_rise = simulate(stage + "_pre", ref, corner, supply(spec))
            post, post_rise = simulate(
                stage + "_post", pex(devices, wires), corner, supply(spec)
            )
            check(post > pre and post_rise > pre_rise, stage + " expected RC delay")
            delays[vt][corner] = {
                "rise_pre_ps": pre_rise * 1e12,
                "rise_post_ps": post_rise * 1e12,
                "pre_ps": pre * 1e12,
                "post_ps": post * 1e12,
            }
    for field in ("pre_ps", "post_ps", "rise_pre_ps", "rise_post_ps"):
        for vt, row in delays.items():
            if {"ff", "ss"} <= row.keys():
                check(
                    row["ff"][field] < row["tt"][field] < row["ss"][field],
                    vt + " corner order",
                )
        if {"lvt", "hvt"} <= delays.keys():
            for c in spec["corners"]:
                check(
                    delays["lvt"][c][field]
                    < delays["svt"][c][field]
                    < delays["hvt"][c][field],
                    c + " vt order",
                )
    for vt, row in delays.items():
        if "sf" in row:
            check(
                row["sf"]["pre_ps"] > row["tt"]["pre_ps"]
                and row["sf"]["rise_pre_ps"] < row["tt"]["rise_pre_ps"],
                vt + " sf skewed corner order",
            )
        if "fs" in row:
            check(
                row["fs"]["pre_ps"] < row["tt"]["pre_ps"]
                and row["fs"]["rise_pre_ps"] > row["tt"]["rise_pre_ps"],
                vt + " fs skewed corner order",
            )
    for name in spec["resistors"]:
        for length in (2, 4):
            cell = f"test_{name}_{length}"
            layout = read_shapes(cell, spec)
            drc(spec, layout)
            if spec["schematic"]:
                check(
                    netlist.read_oa(cell, spec)
                    == {"DUT": (name, ["a", "b"], dict(w="1u", l=f"{length}u", m="1"))},
                    cell + " resistor schematic mismatch",
                )
            ohms[cell] = {
                c: resistance(layout, spec, name, length, c) for c in spec["corners"]
            }
    caps = {}
    for name, d in spec["capacitors"].items():
        for length, count, bot, top in mom.cases_for(spec):
            suffix = f"_b{bot}t{top}" if (bot, top) != (2, 2) else ""
            cell = f"test_{name}_l{length}_m{count}{suffix}"
            layout = read_shapes(cell, spec)
            drc(spec, layout)
            ml = f"M{bot}"
            ordered = sorted(layout[ml], key=lambda r: r[1])
            broken = dict(layout, **{ml: ordered[:1] + ordered[2:]})
            expect_failure(lambda: mom.extract(broken, spec), "MOM finger count")
            if spec["schematic"]:
                check(
                    netlist.read_oa(cell, spec)
                    == {
                        "DUT": (
                            name,
                            ["a", "b"],
                            dict(
                                l=str(length),
                                m=str(count),
                                botLayer=str(bot),
                                topLayer=str(top),
                                nlayer=str(top - bot + 1),
                            ),
                        )
                    },
                    cell + " capacitor schematic mismatch",
                )
            caps[cell] = {
                c: mom.measure(layout, spec, name, length, count, c, top - bot + 1)
                for c in spec["corners"]
            }
    bjts = {}
    for name, d in spec.get("bjt", {}).items():
        for we, le in bjt.cases_for(spec, name):
            cell = f"test_{name}_{we:g}x{le:g}"
            layout = read_shapes(cell, spec)
            drc(spec, layout)
            broken = dict(layout)
            broken[d["marker"]] = []
            expect_failure(lambda: bjt.extract(broken, spec, name), "BJT marker count")
            if spec["schematic"]:
                ea = round(we * le, 9)
                ep = round(2.0 * (we + le), 9)
                check(
                    netlist.read_oa(cell, spec)
                    == {
                        "DUT": (
                            name,
                            ["c", "b", "e"],
                            dict(
                                we=geom.format_um(we),
                                le=geom.format_um(le),
                                ea=f"{ea:g}",
                                ep=f"{ep:g}",
                                m="1",
                            ),
                        )
                    },
                    cell + " BJT schematic mismatch",
                )
            bjts[cell] = {
                c: bjt.measure(layout, spec, name, we, le, c)
                for c in spec["corners"]
            }
    out = dict(
        **technology,
        rules=rules,
        delay=delays,
        resistance_ohm=ohms,
        capacitance_ff=caps,
    )
    if bjts:
        out["ic_uA"] = bjts
    return out
