"""Portable acceptance cases. Derive expected coverage from the specification."""
import csv
import io
import json
import math
import re
import shutil
import statistics
import subprocess
from pathlib import Path

from . import bjt, ring, ota, calibre_check, consistency, display, gate, geom, schematic, technology
from .spec import local_mock, check, model, supply


def bench(spec, corner):
    lines = [
        "simulator lang=spectre",
        f'include "../../oa/models/spectre/{corner}.scs"',
        "simulatorOptions options temp=27 tnom=27",
    ]
    signals = []
    vdd = supply(spec)
    length = spec["rules"]["PO.W"][-1]
    for name, kind in schematic.devices(spec):
        if kind in ("pnp", "npn"):
            d = spec["bjt"][name]
            sign = 1.0 if kind == "npn" else -1.0
            def_w = geom.format_um(float(d["default_w"]))
            def_l = geom.format_um(float(d["default_l"]))
            lines.append(f"Vc_{name} (vc_{name} 0) vsource dc={sign * bjt.VCE_ANCHOR:g}")
            lines.append(f"Vb_{name} (vb_{name} 0) vsource dc={sign * bjt.VBE_ANCHOR:g}")
            lines.append(f"Q_{name} (vc_{name} vb_{name} 0) {name} we={def_w} le={def_l} m=1")
            signals.append(f"Vc_{name}:p")
            continue
        node = "v_" + name
        voltage = {"n": str(vdd), "p": str(-vdd)}.get(kind, "1 mag=1")
        lines.append(f"V_{name} ({node} 0) vsource dc={voltage}")
        if kind in ("n", "p"):
            lines.append(f"M_{name} ({node} {node} 0 0) {name} w=1u l={length}u nf=1 m=1")
        else:
            params = "w=1u l=4u m=1" if kind == "r" else "l_um=4 nfinger=4 nlayer=1"
            lines.append(f"X_{name} ({node} 0) {name} {params}")
        signals.append("V_" + name + ":p")
    return "\n".join(
        lines
        + ["save " + " ".join(signals), "bias dc", "freq ac start=1M stop=2M lin=2", ""]
    )


def reference(dev, corner, spec=None, corner_name="tt"):
    kind, data = dev["kind"], dev["model"]
    if kind in ("n", "p"):
        vt = (data["marker"] or "svt").lower()
        return (
            "A",
            (1 if kind == "n" else -1)
            * corner["bsim4"][kind]["spectre"]["ion_uA"][vt]
            * 1e-6,
        )
    if kind in ("pnp", "npn"):
        sign = 1.0 if kind == "npn" else -1.0
        pt = bjt.dc_point(data, corner_name, corner)
        return "A", sign * pt["ic_A"]
    if kind == "r":
        return "ohm", 4 * data["sheet"] * corner["r"]
    fw = geom.metrics(spec)["mom_fw"] if spec else 0.4
    return "fF", 3 * (4.0 - fw) * data["edge_ff_um"]


def noise_bench(spec):
    vdd = supply(spec)
    length = spec["rules"]["PO.W"][-1]
    lines = [
        "simulator lang=spectre",
        'include "../../oa/models/spectre/tt.scs"',
        "simulatorOptions options temp=27 tnom=27",
        f"V_nch (vn 0) vsource dc={vdd:g}",
        f"M_nch (vn vn 0 0) nch w=1u l={length:g}u nf=1 m=1",
        f"V_pch (vp 0) vsource dc={-vdd:g}",
        f"M_pch (vp vp 0 0) pch w=1u l={length:g}u nf=1 m=1",
    ]
    if "rpoly" in spec["resistors"]:
        lines.extend(
            [
                "V_rpoly (vr 0) vsource dc=0",
                "X_rpoly (vr 0) rpoly w=1u l=4u m=1",
            ]
        )
    lines.extend(
        [
            "save M_nch:gm M_pch:gm",
            "dcop dc",
            "noi_n noise start=100 stop=1G dec=1 oprobe=V_nch",
            "noi_p noise start=100 stop=1G dec=1 oprobe=V_pch",
        ]
    )
    if "rpoly" in spec["resistors"]:
        lines.append("noi_r noise start=1k stop=1M dec=1 oprobe=V_rpoly")
    return "\n".join(lines) + "\n"


def mc_bench(spec):
    vdd = supply(spec)
    length = spec["rules"]["PO.W"][-1]
    l_big = round(4.0 * length, 6)
    lines = [
        "simulator lang=spectre",
        'include "../../oa/models/spectre/mc.scs"',
        "simulatorOptions options temp=27 tnom=27",
        f"V_n1s (n1s 0) vsource dc={vdd:g}",
        f"V_n2s (n2s 0) vsource dc={vdd:g}",
        f"M_n1s (n1s n1s 0 0) nch w=1u l={length:g}u nf=1",
        f"M_n2s (n2s n2s 0 0) nch w=1u l={length:g}u nf=1",
        f"V_n1l (n1l 0) vsource dc={vdd:g}",
        f"V_n2l (n2l 0) vsource dc={vdd:g}",
        f"M_n1l (n1l n1l 0 0) nch w=4u l={l_big:g}u nf=1",
        f"M_n2l (n2l n2l 0 0) nch w=4u l={l_big:g}u nf=1",
        f"V_p1s (p1s 0) vsource dc={-vdd:g}",
        f"V_p2s (p2s 0) vsource dc={-vdd:g}",
        f"M_p1s (p1s p1s 0 0) pch w=1u l={length:g}u nf=1",
        f"M_p2s (p2s p2s 0 0) pch w=1u l={length:g}u nf=1",
    ]
    sigs = ["V_n1s:p", "V_n2s:p", "V_n1l:p", "V_n2l:p", "V_p1s:p", "V_p2s:p"]
    if "rpoly" in spec["resistors"]:
        lines.extend(
            [
                "V_r1 (r1 0) vsource dc=1",
                "V_r2 (r2 0) vsource dc=1",
                "X_r1 (r1 0) rpoly w=1u l=4u",
                "X_r2 (r2 0) rpoly w=1u l=4u",
            ]
        )
        sigs.extend(["V_r1:p", "V_r2:p"])
    lines.extend(
        [
            "save " + " ".join(sigs),
            "nom dc",
            "mc_proc montecarlo numruns=20 variations=process seed=12345 savefamilyplots=yes {",
            "  dcop_p dc",
            "}",
            "mc_mis montecarlo numruns=30 variations=mismatch seed=12345 savefamilyplots=yes {",
            "  dcop_m dc",
            "}",
        ]
    )
    return "\n".join(lines) + "\n"


def _parse_dc_currents(text, names):
    out = {}
    for name in names:
        m = re.search(rf'^"{re.escape(name)}" "I" (\S+)', text, re.M)
        check(m, f"missing DC current {name}")
        out[name] = -float(m[1])
    return out


def _parse_noise_curve(text):
    body = text.partition("\nVALUE\n")[2]
    freqs = [float(x) for x in re.findall(r'^"freq" (\S+)', body, re.M)]
    outs = [float(x) for x in re.findall(r'^"out" (\S+)', body, re.M)]
    check(freqs and len(freqs) == len(outs), "invalid Spectre noise curve")
    return {round(f, 3): o for f, o in zip(freqs, outs)}


def _check_noise(folder, spec):
    raw = folder / "noise.raw"
    log = folder / "noise.log"
    with log.open("w") as out:
        subprocess.run(
            ["spectre", "noise.scs", "-format", "psfascii", "-raw", raw.name],
            cwd=folder,
            stdout=out,
            stderr=subprocess.STDOUT,
            timeout=120,
            check=True,
        )
    dc = (raw / "dcop.dc").read_text()
    kT4 = 4.0 * 1.380649e-23 * 300.15
    ef = spec["noise"]["ef"]
    res = {}
    for dev, fname in (("nch", "noi_n.noise"), ("pch", "noi_p.noise")):
        mgm = re.search(rf'^"M_{dev}:gm" "S" (\S+)', dc, re.M)
        check(mgm, f"missing gm for {dev}")
        gm = float(mgm[1])
        curve = _parse_noise_curve((raw / fname).read_text())
        n100, n10k, n1g = curve[100.0], curve[10000.0], curve[1e9]
        slope_ratio = (n100 / n10k) ** 2
        expected_ratio = 100.0 ** ef
        gamma = (n1g ** 2) / (kT4 * gm)
        ok = (
            gm > 0
            and n100 > n10k > n1g > 0
            and math.isclose(slope_ratio, expected_ratio, rel_tol=0.18)
            and 0.4 <= gamma <= 4.0
        )
        check(
            ok,
            f"noise {dev} failed: n100={n100:.3e} n10k={n10k:.3e} n1G={n1g:.3e} slope={slope_ratio:.2f} gamma={gamma:.2f}",
        )
        res[dev] = dict(
            ok=True,
            gm_S=gm,
            in_100Hz_A_rtHz=n100,
            in_10kHz_A_rtHz=n10k,
            in_1GHz_A_rtHz=n1g,
            vn_1kHz_V_rtHz=curve[1000.0] / gm,
            flicker_slope_ratio=slope_ratio,
            thermal_gamma=gamma,
        )
    if "rpoly" in spec["resistors"]:
        r_ohm = 4.0 * spec["resistors"]["rpoly"]["sheet"] * spec["corners"]["tt"]["r"]
        expected_in = math.sqrt(kT4 / r_ohm)
        curve = _parse_noise_curve((raw / "noi_r.noise").read_text())
        n1k, n1m = curve[1000.0], curve[1e6]
        ok = (
            math.isclose(n1k, expected_in, rel_tol=0.01)
            and math.isclose(n1m, expected_in, rel_tol=0.01)
        )
        check(ok, f"rpoly noise failed: got {n1k:.4e}/{n1m:.4e}, expected {expected_in:.4e}")
        res["rpoly"] = dict(
            ok=True,
            expected_A_rtHz=expected_in,
            actual_1kHz_A_rtHz=n1k,
            actual_1MHz_A_rtHz=n1m,
        )
    return res


def _check_mc(folder, spec, defs):
    raw = folder / "mc.raw"
    log = folder / "mc.log"
    with log.open("w") as out:
        subprocess.run(
            ["spectre", "mc.scs", "-format", "psfascii", "-raw", raw.name],
            cwd=folder,
            stdout=out,
            stderr=subprocess.STDOUT,
            timeout=180,
            check=True,
        )
    has_r = "rpoly" in spec["resistors"]
    sigs = ["V_n1s:p", "V_n2s:p", "V_n1l:p", "V_n2l:p", "V_p1s:p", "V_p2s:p"]
    if has_r:
        sigs.extend(["V_r1:p", "V_r2:p"])
    nom = _parse_dc_currents((raw / "nom.dc").read_text(), sigs)
    tt = spec["corners"]["tt"]
    _, exp_n = reference(defs["nch"], tt, spec)
    _, exp_p = reference(defs["pch"], tt, spec)
    nominal_ok = (
        math.isclose(nom["V_n1s:p"], exp_n, rel_tol=1e-5, abs_tol=3e-12)
        and math.isclose(nom["V_n2s:p"], exp_n, rel_tol=1e-5, abs_tol=3e-12)
        and math.isclose(nom["V_p1s:p"], exp_p, rel_tol=1e-5, abs_tol=3e-12)
        and math.isclose(nom["V_p2s:p"], exp_p, rel_tol=1e-5, abs_tol=3e-12)
    )
    if has_r:
        _, exp_r = reference(defs["rpoly"], tt, spec)
        nominal_ok &= (
            math.isclose(1.0 / nom["V_r1:p"], exp_r, rel_tol=1e-5)
            and math.isclose(1.0 / nom["V_r2:p"], exp_r, rel_tol=1e-5)
        )
    check(nominal_ok, "Monte Carlo nominal run does not match TT reference")

    proc_files = sorted(raw.glob("mc_proc-*_dcop_p.dc"))
    mis_files = sorted(raw.glob("mc_mis-*_dcop_m.dc"))
    check(len(proc_files) == 20 and len(mis_files) == 30, "incomplete Monte Carlo runs")
    proc_rows = [_parse_dc_currents(f.read_text(), sigs) for f in proc_files]
    mis_rows = [_parse_dc_currents(f.read_text(), sigs) for f in mis_files]

    # Process-only: matched pairs track identically, global current spreads across runs
    max_pair_err_n = max(abs(r["V_n1s:p"] - r["V_n2s:p"]) for r in proc_rows)
    max_pair_err_p = max(abs(r["V_p1s:p"] - r["V_p2s:p"]) for r in proc_rows)
    n_proc_cv = statistics.stdev(abs(r["V_n1s:p"]) for r in proc_rows) / abs(exp_n)
    p_proc_cv = statistics.stdev(abs(r["V_p1s:p"]) for r in proc_rows) / abs(exp_p)
    process_ok = (
        max_pair_err_n < 1e-12
        and max_pair_err_p < 1e-12
        and n_proc_cv > 0.005
        and p_proc_cv > 0.005
    )
    r_proc_cv = None
    if has_r:
        r1s = [1.0 / r["V_r1:p"] for r in proc_rows]
        r2s = [1.0 / r["V_r2:p"] for r in proc_rows]
        r_proc_cv = statistics.stdev(r1s) / exp_r
        process_ok &= max(abs(a - b) for a, b in zip(r1s, r2s)) / exp_r < 1e-9 and r_proc_cv > 0.005
    check(process_ok, f"Monte Carlo process check failed: cv=({n_proc_cv:.4f},{p_proc_cv:.4f})")

    # Mismatch-only: independent per-instance spread + Pelgrom 1/sqrt(WL) area scaling
    n_s_mis = statistics.stdev((r["V_n1s:p"] - r["V_n2s:p"]) / abs(exp_n) for r in mis_rows)
    n_l_mis = statistics.stdev(
        (r["V_n1l:p"] - r["V_n2l:p"]) / abs(nom["V_n1l:p"]) for r in mis_rows
    )
    p_s_mis = statistics.stdev((r["V_p1s:p"] - r["V_p2s:p"]) / abs(exp_p) for r in mis_rows)
    mismatch_ok = n_s_mis > 0.002 and p_s_mis > 0.002
    r_mis_std = None
    if has_r:
        r_mis_std = statistics.stdev((1.0 / r["V_r1:p"] - 1.0 / r["V_r2:p"]) / exp_r for r in mis_rows)
        mismatch_ok &= r_mis_std > 0.001
    pelgrom_ratio = n_l_mis / n_s_mis if n_s_mis > 0 else math.inf
    pelgrom_ok = n_l_mis > 0 and pelgrom_ratio < 0.65
    check(mismatch_ok, f"Monte Carlo mismatch check failed: n={n_s_mis:.4f} p={p_s_mis:.4f}")
    check(pelgrom_ok, f"Monte Carlo Pelgrom check failed: large/small={pelgrom_ratio:.3f}")

    return dict(
        nominal_ok=True,
        process_ok=True,
        mismatch_ok=True,
        pelgrom_ok=True,
        process_runs=len(proc_rows),
        mismatch_runs=len(mis_rows),
        n_proc_cv=n_proc_cv,
        p_proc_cv=p_proc_cv,
        r_proc_cv=r_proc_cv,
        n_small_mis_rel=n_s_mis,
        n_large_mis_rel=n_l_mis,
        p_small_mis_rel=p_s_mis,
        r_mis_rel=r_mis_std,
        pelgrom_ratio=pelgrom_ratio,
    )


def spectre(pdk, spec, work):
    """Simulate the actual shipped .scs and .sp pair, without writing beside them."""
    shutil.copytree(pdk / "oa/models/spectre", work / "oa/models/spectre")
    folder = work / "qa/model"
    shutil.copytree(pdk / "qa/model", folder)
    defs = consistency.definitions(spec)
    results = {}
    for corner, params in spec["corners"].items():
        raw = folder / (corner + ".raw")
        log = folder / (corner + ".log")
        with log.open("w") as out:
            subprocess.run(
                ["spectre", corner + ".scs", "-format", "psfascii", "-raw", raw.name],
                cwd=folder,
                stdout=out,
                stderr=subprocess.STDOUT,
                timeout=120,
                check=True,
            )
        dc = (raw / "bias.dc").read_text()
        ac = (raw / "freq.ac").read_text()
        result = {}
        for name, dev in defs.items():
            label = f"{name}/{corner}"
            is_bjt = dev["kind"] in ("pnp", "npn")
            unit, expected = reference(dev, params, spec, corner_name=corner)
            src_sig = f"Vc_{name}:p" if is_bjt else f"V_{name}:p"
            if unit == "fF":
                match = re.search(rf'^"{re.escape(src_sig)}" \(\S+ (\S+)\)', ac, re.M)
                check(match, "missing AC current " + label)
                actual = -float(match[1]) * 1e15 / (2 * math.pi * 1e6)
            else:
                match = re.search(rf'^"{re.escape(src_sig)}" "I" (\S+)', dc, re.M)
                check(match, "missing DC current " + label)
                actual = -float(match[1])
                if unit == "ohm":
                    check(actual > 0, "nonpositive current " + label)
                    actual = 1 / actual
            rtol = 1e-2 if is_bjt else 1e-5
            check(
                math.isfinite(actual)
                and math.isclose(actual, expected, rel_tol=rtol, abs_tol=3e-12),
                f"Spectre {label}: {actual} != {expected} {unit}",
            )
            result[name] = dict(expected=expected, actual=actual, unit=unit)
        results[corner] = result
    if {"tt", "ff", "ss"} <= set(spec["corners"]):
        n_ff, n_tt, n_ss = (results[c]["nch"]["actual"] for c in ("ff", "tt", "ss"))
        p_ff, p_tt, p_ss = (abs(results[c]["pch"]["actual"]) for c in ("ff", "tt", "ss"))
        order_ok = n_ff > n_tt > n_ss and p_ff > p_tt > p_ss
        if "sf" in results:
            order_ok &= (
                math.isclose(results["sf"]["nch"]["actual"], n_ss, rel_tol=1e-5)
                and math.isclose(abs(results["sf"]["pch"]["actual"]), p_ff, rel_tol=1e-5)
            )
        if "fs" in results:
            order_ok &= (
                math.isclose(results["fs"]["nch"]["actual"], n_ff, rel_tol=1e-5)
                and math.isclose(abs(results["fs"]["pch"]["actual"]), p_ss, rel_tol=1e-5)
            )
        check(order_ok, "cross-corner Ion ordering failed")
        results["_corners_order"] = True
    if spec.get("noise"):
        results["_noise"] = _check_noise(folder, spec)
    if spec.get("montecarlo"):
        results["_mc"] = _check_mc(folder, spec, defs)
    return results


def drc_library(spec, lib):
    from .calibre_check import probes

    lines = ["let((cv)"]
    for name, delta in [("below", -1), ("equal", 0), ("above", 1)]:
        lines.append(
            f' cv=dbOpenCellViewByType("{lib}_qa" "drc_{name}" "layout" "maskLayout" "w")'
        )
        boxes = probes(spec, delta)
        for k, x, y, u, v in boxes:
            lines.append(
                f' dbCreateRect(cv list("{k}" "drawing") list({x:g}:{y:g} {u:g}:{v:g}))'
            )
        lines.extend(
            [
                f' unless(length(cv~>shapes)=={len(boxes)} error("DRC panel {name}"))',
                " dbSave(cv) dbClose(cv)",
            ]
        )
    return "\n".join(lines + [" t)", ""])


def manifest(spec, lib, report=None):
    """One stable case ID per independent assertion. Inputs never depend on results."""
    rows = {}
    report = report or {}
    pre = report.get("preflight", {})
    cal = report.get("calibre", {})
    vlink = report.get("vlink", {})
    native = pre.get("native", {})

    def add(module, key, stimulus, expected, ok):
        case = module + "/" + key
        check(case not in rows, "duplicate QA case " + case)
        rows[case] = dict(
            stimulus=stimulus,
            expected=expected,
            status=("pass" if ok else "fail") if report else "untested",
        )

    defs = consistency.definitions(spec)
    for ref, name, idx, params in gate.cases(spec, axes=True):
        inst = native.get(ref, {})
        add(
            "pcell",
            ref,
            " ".join(f"{k}={v}" for k, v in params.items()),
            "OA geometry, bbox and pins; edit and restore default",
            inst.get("cell") == name
            and inst.get("parameters") == params
            and set(inst.get("pins", {})) == set(defs[name]["layout_terminals"])
            and inst.get("shapes") == len(gate.expected_rectangles(spec, name, params)),
        )
    cb_expect = (
        "opdkMosCB, opdkResCB, opdkMomCB, opdkBjtCB"
        if spec.get("bjt")
        else "opdkMosCB, opdkResCB, opdkMomCB"
    )
    add(
        "cdf",
        "callbacks",
        "libInit.il / callbacks.il",
        cb_expect,
        pre.get("callbacks") == "ok",
    )
    for name, dev in defs.items():
        for key, value in [
            ("model", name),
            *((k, d["cdf"]) for k, d in dev["parameters"].items()),
        ]:
            add(
                "cdf",
                name + "." + key,
                "cdfGetBaseCellCDF",
                value,
                pre.get("cdf", {}).get(name, {}).get(key) == value,
            )
        for view in schematic.VIEWS:
            pins = dev["terminals"]
            add(
                "symbol",
                name + "." + view,
                "OA terminals and CDF termOrder",
                " ".join(pins),
                pre.get("pins", {}).get(name, {}).get(view) == sorted(pins),
            )
        for c, params in spec["corners"].items():
            point = report.get("characterization", {}).get(name, {}).get(c, {})
            assets = point.get("csv", []) + point.get("svg", [])
            add(
                "model",
                name + "." + c + ".sweep",
                "27 C; DC or AC sweep",
                "BSIM4 transfer, output, gm, gds, Ion"
                if dev["kind"] in ("n", "p")
                else (
                    "Gummel Ic/Ib/beta and Ic-Vce sweeps"
                    if dev["kind"] in ("pnp", "npn")
                    else "current, gm, gds or passive value vs formula"
                ),
                point.get("temp_C") == 27
                and point.get("points", 0) > 0
                and point.get("csv")
                and point.get("svg")
                and all(f in report.get("artifacts", {}) for f in assets),
            )
            is_bjt = dev["kind"] in ("pnp", "npn")
            rtol = 1e-2 if is_bjt else 1e-5
            rtol_str = "1e-2" if is_bjt else "1e-5"
            unit, expected = reference(dev, params, spec, corner_name=c)
            m = pre.get("spectre", {}).get(c, {}).get(name, {})
            add(
                "model",
                name + "." + c + ".spectre",
                f"model/{c}.scs",
                f"{expected:g} {unit} rel={rtol_str} abs=3e-12",
                m.get("unit") == unit
                and math.isclose(
                    m.get("actual", math.inf), expected, rel_tol=rtol, abs_tol=3e-12
                ),
            )
    if {"tt", "ff", "ss", "sf", "fs"} <= set(spec["corners"]):
        add(
            "model",
            "corners.order",
            "tt/ff/ss/sf/fs Spectre Ion",
            "FF > TT > SS; SF=(SS_n,FF_p); FS=(FF_n,SS_p)",
            pre.get("spectre", {}).get("_corners_order") is True,
        )
    if spec.get("noise"):
        nres = pre.get("spectre", {}).get("_noise", {})
        for dev in ("nch", "pch"):
            add(
                "model",
                f"noise.{dev}",
                "model/noise.scs (100 Hz - 1 GHz)",
                "1/f slope matches ef (±18%), thermal floor 0.4 <= gamma <= 4.0",
                isinstance(nres.get(dev), dict) and nres[dev].get("ok") is True,
            )
        if "rpoly" in spec["resistors"]:
            add(
                "model",
                "noise.rpoly",
                "model/noise.scs (1 kHz - 1 MHz)",
                "flat Johnson thermal noise sqrt(4kT/R) ±1%",
                isinstance(nres.get("rpoly"), dict) and nres["rpoly"].get("ok") is True,
            )
    if spec.get("montecarlo"):
        mcres = pre.get("spectre", {}).get("_mc", {})
        add(
            "model",
            "mc.nominal",
            "model/mc.scs nominal DC",
            "matches TT Ion and rpoly anchors (rel=1e-5)",
            mcres.get("nominal_ok") is True,
        )
        add(
            "model",
            "mc.process",
            "model/mc.scs process (20 runs)",
            "matched pair delta < 1 pA; global CV > 0.5%",
            mcres.get("process_ok") is True,
        )
        add(
            "model",
            "mc.mismatch",
            "model/mc.scs mismatch (30 runs)",
            "independent device mismatch spread > 0.2% (MOS) / > 0.1% (rpoly)",
            mcres.get("mismatch_ok") is True,
        )
        add(
            "model",
            "mc.pelgrom",
            "model/mc.scs 16x area scaling",
            "large-area relative mismatch < 0.65x small-area",
            mcres.get("pelgrom_ok") is True,
        )
    tech = spec["technology"]
    for row in display.from_spec(spec, lib)["entries"]:
        key = row["layer"] + "." + row["purpose"]
        add(
            "display",
            key,
            "libInit.il / drGetPacket",
            row["packet"],
            row["packet"] in pre.get("packets", []),
        )
    for layer in spec["layers"]:
        pair = tech["display"][layer][:2]
        count = report.get("gds", {}).get("rectangles", {}).get(layer, 0)
        add(
            "stream",
            layer,
            "strmout / strmin / strmout",
            f"GDS {pair[0]}/{pair[1]} same geometry",
            count > 0 and count == vlink.get("gds", {}).get(layer),
        )
    add(
        "technology",
        "grid",
        "OA technology and Stream grid",
        f'{tech["dbu"]} DBU/um, {tech["grid_um"]} um',
        pre.get("grid") == [tech["dbu"], tech["grid_um"]]
        and report.get("gds", {}).get("total", 0) > 0,
    )
    routes, vias = technology.resolve(spec)
    all_vias = {**technology.contact_via_specs(spec), **vias}
    for layer, r in routes.items():
        add(
            "technology",
            layer,
            "routing direction / min width / spacing",
            str(r),
            pre.get("routes", {}).get(layer) == r
            and vlink.get("gds", {}).get(layer, 0) > 0,
        )
    for name, v in all_vias.items():
        add(
            "technology",
            name,
            "OA ViaDef + GDS round trip",
            str(v),
            pre.get("vias", {}).get(name) == v
            and vlink.get("gds", {}).get(v["cut"], 0) > 0,
        )
    for key, rule in spec["rules"].items():
        op = rule[0]
        for phase, offset in [
            ("below", -1),
            ("equal", 0),
            ("above", 1),
            ("stream", None),
        ]:
            n = cal.get("violations", {}).get(phase, {}).get(key.upper())
            if offset is None:
                test = "out.gds"
                want_viol = False
            elif op == "disjoint":
                test = {-1: "overlap", 0: "abut", 1: "separate"}[offset]
                want_viol = calibre_check.expected_violation(rule, offset)
            else:
                test = f'{rule[-1]+offset*tech["grid_um"]:g} um'
                want_viol = calibre_check.expected_violation(rule, offset)
            add(
                "drc",
                key + "." + phase,
                test,
                "violation" if want_viol else "clean",
                isinstance(n, int) and (n > 0 if want_viol else n == 0),
            )
    cells = [k for k, _ in technology.placements(spec)]
    for cell in cells:
        add("lvs", cell, "labelled GDS + auCdl", "CORRECT", cell in cal.get("lvs", []))
        add(
            "netlist",
            cell,
            "OA schematic / SI / vlink",
            "Spectre, JSON, CDL, auLvs",
            report.get("schematic", {}).get("tt", {}).get(cell)
            and {"json", "cdl"}
            <= set(vlink.get("schematic_exports", {}).get(cell, [])),
        )
        for c in spec["corners"]:
            if cell.startswith("inv_"):
                metrics = report.get("delay", {}).get(cell[4:], {}).get(c, {})
                ok = all(
                    metrics.get(key, 0) > 0
                    for key in ("pre_ps", "post_ps", "rise_pre_ps", "rise_post_ps")
                )
            else:
                ok = any(
                    report.get(k, {}).get(cell, {}).get(c, 0) > 0
                    for k in ("resistance_ohm", "capacitance_ff", "ic_uA")
                )
            add("design", cell + "." + c, "Spectre", "timing or passive value", ok)
    for cell in ["inv_svt"] + [
        next(x for x in cells if x.startswith(f"test_{n}_"))
        for n in (*spec["resistors"], *spec["capacitors"], *spec.get("bjt", {}))
    ]:
        add(
            "lvs",
            cell + ".bad",
            "alter W, NFINGER, or EA" if spec.get("bjt") else "alter W or NFINGER",
            "property mismatch",
            cell in cal.get("rejected", []),
        )
    if geom.metrics(spec)["has_implants"]:
        add(
            "lvs",
            "inv_svt.notap",
            "delete PTAP OD",
            "missing body tap",
            bool(cal.get("tap_rejected")),
        )
    standalone_mos = cal.get("standalone_mos", {})
    for vt in spec["mos"]:
        for pol in ("n", "p"):
            dev = model(pol, vt)
            bulk = "_vss_" if pol == "n" else "_vdd_"
            rec = standalone_mos.get(dev, {})
            add(
                "lvs",
                f"{dev}.standalone",
                f"standalone OA PCell + mapfile GDS (M1 S/D, PO G, {'250:0' if pol == 'n' else 'NW 5:0'} {bulk}) + 4-pin CDL",
                f"CORRECT, 4/4 ports (D/G/S/{bulk}), 0 unattached labels",
                rec.get("lvs_ok") is True and rec.get("ports") == [4, 4],
            )
    pex_plain = cal.get("pex", {})
    pex_via = cal.get("pex_via", {})
    add(
        "pex",
        "pex.cap_ff",
        "xRC inv_svt physical-tap M1",
        "ground C matches exposed area (rel=0.01) and coupling > 0",
        pex_plain.get("cap_ff", 0) > 0
        and pex_plain.get("coupling_ff", 0) > 0
        and math.isclose(
            pex_plain.get("cap_ff", 0),
            pex_plain.get("area_cap_ff", -1),
            rel_tol=0.01,
        ),
    )
    add(
        "pex",
        "pex.res_ohm",
        "xRC inv_svt physical-tap M1",
        "extracted R > 0 and physical bulk tie",
        pex_plain.get("res_ohm", 0) > 0,
    )
    add(
        "pex",
        "pex_via.cap_ff",
        "xRC inv_svt + V1/M2 spur",
        "ground C matches exposed area (rel=0.01) and > plain and coupling > 0",
        pex_via.get("cap_ff", 0) > pex_plain.get("cap_ff", math.inf)
        and pex_via.get("coupling_ff", 0) > 0
        and math.isclose(
            pex_via.get("cap_ff", 0),
            pex_via.get("area_cap_ff", -1),
            rel_tol=0.01,
        ),
    )
    add(
        "pex",
        "pex_via.res_ohm",
        "xRC inv_svt + V1/M2 spur",
        "extracted R > plain",
        pex_via.get("res_ohm", 0) > pex_plain.get("res_ohm", math.inf),
    )
    for vt in spec["mos"]:
        for pol in ("n", "p"):
            dev = model(pol, vt)
            bulk = "_vss_" if pol == "n" else "_vdd_"
            rec = standalone_mos.get(dev, {})
            add(
                "pex",
                f"{dev}.standalone",
                f"xRC 4-port standalone {dev} pex.sp + Spectre TT DC",
                f"4 extracted ports (D/G/S/{bulk}) and post-layout Ion matches TT anchor (rel=2e-2)",
                rec.get("pex_ok") is True and rec.get("spectre_ok") is True,
            )
    for c in spec["corners"]:
        add(
            "design",
            "mirror." + c,
            "mirror12",
            "pre + post",
            set(report.get("mirror", {}).get("corners", {}).get(c, {}))
            == {"pre", "post"},
        )
    for fault in ["short", "body_error", "gate_open"]:
        add(
            "lvs",
            "mirror." + fault,
            "SDK connectivity",
            "reject",
            fault in report.get("mirror", {}).get("detected", []),
        )
    add(
        "delivery",
        "reopen",
        "cds.lib INCLUDE + libInit.il",
        "all PCells and stop views",
        pre.get("reopened_pcells") == len(defs)
        and pre.get("oa_views") == len(defs) * 4,
    )
    add(
        "delivery",
        "manual",
        "audit manual and SVG",
        "no missing entries",
        pre.get("manual_ok"),
    )
    add(
        "ted",
        "audit",
        "ted/tpdk.json + tree SHA-256",
        "complete TED TPDK files and canonical digest",
        pre.get("ted_audit_ok") is True,
    )
    ev = pre.get("epdk_verify")
    ev_checks = ev.get("checks", {}) if isinstance(ev, dict) and ev.get("ok") is True else {}
    add(
        "epdk",
        "audit",
        "epdk/epdk.json + tree SHA-256",
        "complete Empyrean ePDK portable sources matching oa/",
        pre.get("epdk_audit_ok") is True,
    )
    add(
        "epdk",
        "aether.tech",
        "aetherTclsh techOpenTechLib",
        "grid, 7 std vias, NTAP_RING/PTAP_RING guardrings",
        ev_checks.get("aether_tech", {}).get("ok") is True,
    )
    add(
        "epdk",
        "aether.pcells",
        "standalone .pcpcell_<lib>.zip + gdsOut",
        f"all {len(defs)} PCM PCells exact geometry parity vs sdk/geom.py",
        ev_checks.get("aether_pcells", {}).get("ok") is True,
    )
    add(
        "epdk",
        "aether.callbacks",
        "aetherTclsh -evalCallback 1",
        cb_expect,
        ev_checks.get("aether_callbacks", {}).get("ok") is True,
    )
    add(
        "epdk",
        "aether.netlist",
        "emy2netlist -t spectre/hspice/cdl",
        "clean Spectre, HSPICE, and CDL netlists",
        ev_checks.get("aether_netlist", {}).get("ok") is True,
    )
    add(
        "epdk",
        "alps.models",
        "ALPS HSPICE & Spectre all-corner anchors",
        "all devices x corners rel<=1e-4 + FF/TT/SS/SF/FS and Vt order",
        ev_checks.get("alps_models", {}).get("ok") is True,
    )
    if spec.get("benchmarks"):
        add(
            "epdk",
            "alps.ring5",
            "ALPS Ring5 tt/ff/ss 5fF/20fF",
            "frequency within +-5% of benchmarks + corner/load order",
            ev_checks.get("alps_ring5", {}).get("ok") is True,
        )
    add(
        "epdk",
        "argus.drc",
        "Argus DRC 3-point boundaries + 7 controls",
        f"{len(spec['rules'])} rules x 3 phases + 7 integrity controls + 5 clean circuits",
        ev_checks.get("argus_drc", {}).get("ok") is True,
    )
    add(
        "epdk",
        "argus.lvs",
        "Argus LVS physical-bulk + negative controls",
        "5 circuits PASS 1V1; bad-W, no-PTAP, no-MOM-via rejected",
        ev_checks.get("argus_lvs", {}).get("ok") is True,
    )
    add(
        "epdk",
        "rce.pex",
        "Argus -rcpvdb -> pvdb2oa -> RCExplorer empExtract",
        "DSPF distributed RC + V1/M2 spur cap & res increase",
        ev_checks.get("rce_pex", {}).get("ok") is True,
    )
    add(
        "epdk",
        "rce.post_alps",
        "ALPS pre vs RCE DSPF post-layout (FF/TT/SS)",
        "post > pre delay at all corners + FF < TT < SS",
        ev_checks.get("rce_post_alps", {}).get("ok") is True,
    )
    if lib == "mini" or local_mock(lib):
        ota.checks(add, spec, report.get("ota5t", {}))
        speed = report.get("ring5", {})
        for corner in ("tt", "ss", "ff"):
            target = spec["benchmarks"][corner]
            for load in ("5", "20"):
                key = corner + "_" + load
                freq = target["f" + load]
                add(
                    "e2e",
                    "ring5/" + key,
                    f"{corner} {load} fF/stage",
                    f"{freq} GHz ±5%, duty 35–65%, period spread <2%, swing 10–90% or better",
                    ring.valid(speed.get(key, {}), supply(spec), freq),
                )
        add(
            "e2e",
            "ring5/order",
            "frequency + OA/Calibre DRC/LVS/xRC/post",
            "FF > TT > SS, 5 fF > 20 fF, ERC=(0,0), DRC=0, LVS=CORRECT, xRC 7 nets & physical bulks, 4 negative controls, post < pre",
            ring.ordered(speed) and ring.physical_ok(speed, spec),
        )
    if lib == "mini":
        dist = pre.get("distribution", {})
        add(
            "delivery",
            "source",
            "ZIP install + rebuild",
            "same content",
            dist.get("rebuilt")
            and dist.get("sha256") == report.get("artifacts", {}).get("source.zip"),
        )
    return rows


def tables(spec, lib):
    groups = {}
    for case, values in manifest(spec, lib).items():
        module = (
            case.rsplit("/", 1)[0] if case.startswith("e2e/") else case.split("/")[0]
        )
        groups.setdefault(module, []).append(
            [case, values["stimulus"], values["expected"]]
        )
    for module, records in groups.items():
        stream = io.StringIO()
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["case", "stimulus", "expected"])
        writer.writerows(records)
        yield module + "/cases.csv", stream.getvalue()


def native_skill(spec, lib):
    """Read back the relocated library. Fail on any missing/incorrect OA object."""
    m = geom.metrics(spec)
    po_min = geom.format_um(m["po_w"])
    wf_min = geom.format_um(m["min_wf"])
    w2_min = geom.format_um(geom.snap(2.0 * m["min_wf"], m["grid"]))
    res_w_min = geom.format_um(m["min_res_w"])
    res_l_min = geom.format_um(m["res_w"])
    mom_l_min = f"{geom.snap(m['mom_fw'] + m['grid'], m['grid']):.9g}"
    bot_hi = min(3, max(len(m["metals"]), 2))
    code = ["let((cv cdf tf fp via dirs cdfgData)", ' fp=outfile("facts.tsv")']
    for name, kind in schematic.devices(spec):
        pins = schematic.geometry(kind)[0]
        for view in ("layout", *schematic.VIEWS):
            code.append(f' cv=dbOpenCellViewByType("{lib}" "{name}" "{view}" "" "r")')
            code.append(f' unless(cv error("missing {name}/{view}"))')
            if view == "layout":
                code.append(f' unless(cv~>isParamCell error("static {name}"))')
                code.append(" tf=techGetTechFile(cv)")
            else:
                code.append(
                    f' unless(length(cv~>terminals)=={len(pins)} error("pin count {name}/{view}"))'
                )
                for pin in pins:
                    code.append(
                        f' unless(dbFindTermByName(cv "{pin}")~>pins error("missing {name}/{view}/{pin}"))'
                    )
                code.append(
                    f' fprintf(fp "pins {name} {view} %s\\n" buildString(cv~>terminals~>name))'
                )
            code.append(" dbClose(cv)")
        code.append(f' cdf=cdfGetBaseCellCDF(ddGetObj("{lib}" "{name}"))')
        for key, value in [("model", name), *schematic.defaults(kind, spec, name=name)]:
            param = f'cdfFindParamByName(cdf "{key}")~>defValue'
            code.append(
                f' unless({param}=="{value}" error("wrong default {name}.{key}"))'
            )
            code.append(f' fprintf(fp "cdf {name} {key} %s\\n" {param})')
        for backend in ("spectre", "auCdl", "auLvs"):
            code.append(
                f' unless(equal(cdf->simInfo->{backend}->termOrder \'({" ".join(pins)})) error("wrong order {name}/{backend}"))'
            )
    code.extend(
        [
            " unless(isCallable('opdkMosCB) && isCallable('opdkResCB) && isCallable('opdkMomCB) error(\"missing CDF callbacks\"))",
            ' unless(abs(opdkParseUm("4u") - 4.0) < 1e-6 && abs(opdkParseUm("1000u") - 1000.0) < 1e-6 && abs(opdkParseUm("1m") - 1000.0) < 1e-6 && opdkFmtUm(0.2) == "0.2u" error("bad CDF helper"))',
            " cdfgData=list(nil 'w list(nil 'value \"1000u\") 'wf list(nil 'value \"500u\") 'l list(nil 'value \"0.001u\") 'nf list(nil 'value \"2\") 'm list(nil 'value \"1\"))",
            " opdkMosCB('w)",
            f' unless(cdfgData->w->value=="1000u" && cdfgData->wf->value=="500u" && cdfgData->l->value=="{po_min}" error("bad opdkMosCB 1000u/clamp"))',
            ' cdfgData->w->value="1m"',
            " opdkMosCB('w)",
            ' unless(cdfgData->w->value=="1000u" && cdfgData->wf->value=="500u" error("bad opdkMosCB 1m"))',
            ' cdfgData->wf->value="0.001u"',
            " opdkMosCB('wf)",
            f' unless(cdfgData->wf->value=="{wf_min}" && cdfgData->w->value=="{w2_min}" error("bad opdkMosCB wf clamp"))',
            " cdfgData=list(nil 'w list(nil 'value \"0.001u\") 'l list(nil 'value \"1m\") 'm list(nil 'value \"0\"))",
            " opdkResCB('l)",
            f' unless(cdfgData->w->value=="{res_w_min}" && cdfgData->l->value=="1000u" && cdfgData->m->value=="1" error("bad opdkResCB 1m/clamp"))',
            ' cdfgData->l->value="0.001u"',
            " opdkResCB('l)",
            f' unless(cdfgData->l->value=="{res_l_min}" error("bad opdkResCB l clamp"))',
            f" cdfgData=list(nil 'l list(nil 'value \"4u\") 'm list(nil 'value \"1\") 'botLayer list(nil 'value \"{bot_hi}\") 'topLayer list(nil 'value \"1\") 'nlayer list(nil 'value \"1\"))",
            " opdkMomCB('botLayer)",
            f' unless(cdfgData->l->value=="4" && cdfgData->m->value=="2" && cdfgData->botLayer->value=="{bot_hi}" && cdfgData->topLayer->value=="{bot_hi}" && cdfgData->nlayer->value=="1" error("bad opdkMomCB 4u/layer order"))',
            ' cdfgData->l->value="0.001u"',
            " opdkMomCB('l)",
            f' unless(cdfgData->l->value=="{mom_l_min}" error("bad opdkMomCB l clamp"))',
        ]
    )
    if spec.get("bjt"):
        bjt_min_e = geom.format_um(bjt.metrics(spec)["min_e"])
        code.extend(
            [
                " unless(isCallable('opdkBjtCB) error(\"missing opdkBjtCB\"))",
                " cdfgData=list(nil 'we list(nil 'value \"4u\") 'le list(nil 'value \"2u\") 'ea list(nil 'value \"4\") 'ep list(nil 'value \"8\") 'm list(nil 'value \"0\"))",
                " opdkBjtCB('we)",
                ' unless(cdfgData->we->value=="4u" && cdfgData->le->value=="2u" && cdfgData->ea->value=="8" && cdfgData->ep->value=="12" && cdfgData->m->value=="1" error("bad opdkBjtCB area/perim"))',
                ' cdfgData->we->value="0.01u"',
                " opdkBjtCB('we)",
                f' unless(cdfgData->we->value=="{bjt_min_e}" error("bad opdkBjtCB clamp"))',
            ]
        )
    code.append(' fprintf(fp "callbacks ok\\n")')
    code.append(
        ' fprintf(fp "grid %g %g\\n" techGetDBUPerUU(tf "maskLayout") techGetMfgGridResolution(tf))'
    )
    routes, vias = technology.resolve(spec)
    all_vias = {**technology.contact_via_specs(spec), **vias}
    code.append(" dirs=techGetLayerRoutingDirections(tf)")
    for layer in routes:
        code.append(f' unless(cadr(assoc("{layer}" dirs)) error("missing routingDirection {layer}"))')
        code.append(
            f' fprintf(fp "route {layer} %s %g %g\\n" cadr(assoc("{layer}" dirs)) techGetSpacingRule(tf "minWidth" "{layer}") techGetSpacingRule(tf "minSpacing" "{layer}"))'
        )
    if m["has_implants"]:
        code.extend(
            [
                ' unless(techGetMPPTemplateByName(tf "NTAP_RING") && techGetMPPTemplateByName(tf "PTAP_RING") error("missing guardring MPP templates"))',
                " fprintf(fp \"mpp %s\\n\" buildString(sort(copy(techGetMPPTemplateNames(tf)) 'alphalessp)))",
            ]
        )
    for name in all_vias:
        code.append(f' via=techFindViaDefByName(tf "{name}")~>params')
        code.append(f' unless(via error("missing via {name}"))')
        code.append(
            f' fprintf(fp "via {name} %s %g %g %g %g %g %g %g %g\\n" car(via) cadr(via) caddr(via) car(nth(5 via)) cadr(nth(5 via)) car(nth(6 via)) cadr(nth(6 via)) car(nth(7 via)) cadr(nth(7 via)))'
        )
    data = display.from_spec(spec, lib)
    code.append(display.skill_check(data))
    for row in data["entries"]:
        code.append(
            f' fprintf(fp "packet %s\\n" cadr(drGetPacket("display" "{row["packet"]}")))'
        )
    code.extend(
        [
            " close(fp)",
            ' load("array.il")',
            ' load("probes.il")',
            ' load("fixtures.il")',
            ' printf("NATIVE_%s\\n" "OK")',
            ")",
            "exit()",
        ]
    )
    return "\n".join(code) + "\n"


def facts(spec, work, root):
    data = dict(cdf={}, pins={}, routes={}, vias={}, packets=[])
    routes, vias = technology.resolve(spec)
    all_vias = {**technology.contact_via_specs(spec), **vias}
    for line in (work / "facts.tsv").read_text().splitlines():
        kind, name, *fields = line.split()
        if kind == "grid":
            data["grid"] = list(map(float, [name, *fields]))
        elif kind == "callbacks":
            data["callbacks"] = name
        elif kind == "packet":
            data["packets"].append(name)
        elif kind in ("pins", "cdf"):
            data[kind].setdefault(name, {})[fields[0]] = (
                fields[1] if kind == "cdf" else sorted(fields[1:])
            )
        elif kind == "route":
            direction, width, spacing = fields[0], float(fields[1]), float(fields[2])
            check(
                direction == routes[name]["direction"]
                and f'("{name}" "{direction}")' in (root / "oa/techfile").read_text(),
                "route direction " + name,
            )
            data["routes"][name] = dict(
                width=width, spacing=spacing, direction=direction
            )
        elif kind == "mpp":
            data["mpp"] = [name, *fields]
        elif kind == "via":
            v = all_vias[name]
            check(
                fields[0] == v["cut"]
                and list(map(float, fields[1:]))
                == [
                    v[k]
                    for k in ("width", "spacing", "lower", "upper")
                    for _ in range(2)
                ],
                "bad via " + name,
            )
            data["vias"][name] = v
        else:
            raise ValueError("unexpected OA result " + line)
    if geom.metrics(spec)["has_implants"]:
        check(
            {"NTAP_RING", "PTAP_RING"} <= set(data.get("mpp", ())),
            "missing guardring MPP templates in OA tech.db",
        )
    data["native"] = gate.verify_stages(spec, work, axes=True)
    return data


def fixtures(spec, lib):
    from . import build

    target = lib + "_qa"
    return (
        "let((cv port net fig label inst)\n"
        + build.layouts(spec, target).replace(build.LIB, lib)
        + schematic.circuits(spec, lib, target)
        + " t)\n"
    )


def ring_sources(spec):
    vdd = supply(spec)
    bench = spec["testbench"]
    length = bench.get("ring_l_um", 0.2)
    wn = bench.get("ring_wn_um", 1.0)
    wp = bench.get("ring_wp_um", 2.0)
    config = {"vdd": vdd}
    for c in ("tt", "ss", "ff"):
        for load in ("5", "20"):
            config[c + "_" + load] = spec["benchmarks"][c]["f" + load]
    deck = f"""simulator lang=spectre
include "../../../oa/models/spectre/tt.scs"
simulatorOptions options temp=27 tnom=27 reltol=1e-5
parameters load=5f
Vdd (vdd 0) vsource dc={vdd:g}
subckt inv a y rail
Mn (y a 0 0) nch w={wn:g}u l={length:g}u
Mp (y a rail rail) pch w={wp:g}u l={length:g}u
Cl (y 0) capacitor c=load
ends inv
X0 (x4 x0 vdd) inv
X1 (x0 x1 vdd) inv
X2 (x1 x2 vdd) inv
X3 (x2 x3 vdd) inv
X4 (x3 x4 vdd) inv
ic x0=0 x1={vdd:g} x2=0 x3={vdd:g} x4=0
save x0
tran tran stop=32n maxstep=2p
"""
    doc = f"""# Five-Stage CMOS Ring Oscillator

Run `python3 verify.py` from this directory for full pre-layout and physical verification (0-ERC OA schematic, TED/OA layout, 0-violation Calibre DRC, `CORRECT` Calibre LVS, 7-net Calibre xRC with physical bulk DC path audit, 4 negative controls, and three-corner 5 / 20 fF/stage post-layout simulation). Pass `--backend ted|oa` to enforce a specific layout backend (no silent fallback), `--work <dir>` to keep intermediate layouts and netlists, `--output results.json` to write JSON results, or `--pre-only` to run schematic pre-layout simulation only.

Supply {vdd:g} V, 27 °C, SVT devices, NMOS/PMOS widths {wn:g} / {wp:g} µm (`nf=2`), gate length {length:g} µm. Each stage drives the next plus an explicit 5 fF or 20 fF load (applied identically in pre- and post-layout simulation). 32 ns transient, interpolated at `VDD/2` crossings, averaged over the last 8 complete periods; average per-stage delay is `1 / (10 * f)`. The layout uses continuous top `NTAP` (`VDD`) and bottom `PTAP` (`VSS`) physical substrate rails with no virtual bulk voltage sources.

[Acceptance criteria](cases.csv) verify frequency and waveform quality against [targets.json](targets.json) alongside corner/load ordering, physical DRC/LVS/xRC, and pre-to-post frequency slowdown consistency.
"""
    return {
        "e2e/ring5/" + k: v
        for k, v in {
            "ring5.scs": deck,
            "verify.py": Path(ring.__file__).read_text(),
            "targets.json": json.dumps(config, indent=2) + "\n",
            "README.md": doc,
        }.items()
    }


def sources(spec, lib):
    files = dict(tables(spec, lib))
    if lib == "mini":
        files.update(ota.templates())
    elif local_mock(lib):
        files.update(ota.mock_templates(lib, spec))
    if lib == "mini" or local_mock(lib):
        files.update(ring_sources(spec))
    files["pcell/array.il"] = gate.generate(spec, lib, target=lib + "_qa")
    files["design/fixtures.il"] = fixtures(spec, lib)
    files["drc/probes.il"] = drc_library(spec, lib)
    files["technology/read.il"] = native_skill(spec, lib)
    for c in spec["corners"]:
        files["model/" + c + ".scs"] = bench(spec, c)
    if spec.get("noise"):
        files["model/noise.scs"] = noise_bench(spec)
    if spec.get("montecarlo"):
        files["model/mc.scs"] = mc_bench(spec)
    files["epdk/verify.py"] = f'''"""Run Empyrean Aether / ALPS / Argus / RCExplorer (RCE) QA for {lib}."""
import argparse
import json
from pathlib import Path
import sys

pdk = Path(__file__).resolve().parents[2]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--sdk", type=Path, default=pdk.parent.parent)
parser.add_argument("--work", type=Path, help="Keep intermediate Aether/ALPS/Argus/RCE run directory")
parser.add_argument("--output", type=Path, help="Write JSON results to file")
parser.add_argument("--json", action="store_true", help="Print JSON summary")
args = parser.parse_args()
root = args.sdk.resolve()
if not (root / "sdk/__main__.py").is_file():
    parser.error("use --sdk to select the matching OpenPDK SDK project root")
sys.path.insert(0, str(root))
from sdk import epdk_qa, spec as sp

spec_obj = sp.load(pdk / "requests")
result = epdk_qa.run(pdk, spec_obj, "{lib}", work=args.work)
if args.output:
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\\n", encoding="utf-8")
if args.json:
    print(json.dumps(result, indent=2, ensure_ascii=False))
else:
    summary = ", ".join(f"{{k}}=PASS" for k, v in result["checks"].items() if v.get("ok"))
    print(f"[PASS] {lib} Empyrean QA (Aether/ALPS/Argus/RCE): {{summary}}")
'''
    files[
        "run.py"
    ] = f'''"""Run this PDK's QA with a matching SDK checkout or source installation."""
import argparse
from pathlib import Path
import subprocess
import sys

pdk = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--sdk", type=Path, default=pdk.parent.parent)
mode = parser.add_mutually_exclusive_group()
mode.add_argument("--list", action="store_true", help="list cases without using EDA tools")
mode.add_argument("--empyrean", action="store_true", help="run standalone Empyrean Aether/ALPS/Argus/RCE QA")
args = parser.parse_args()
root = args.sdk.resolve()
if not (root / "sdk/__main__.py").is_file():
    parser.error("use --sdk to select the matching OpenPDK SDK project root")
cmd = [sys.executable, "-m", "sdk", "qa", "{lib}", "--bundle", str(pdk)]
if args.list:
    cmd.append("--list")
elif args.empyrean:
    cmd.append("--empyrean")
else:
    cmd.append("--run")
raise SystemExit(subprocess.call(cmd, cwd=root))
'''
    files[
        "README.md"
    ] = f"""# {lib} Acceptance Suite

This directory ships with the device library. Each module's `cases.csv` specifies case IDs, stimuli, and pass criteria, derived automatically from the process specification ({len(manifest(spec,lib))} cases total). Test data and runner scripts are maintained together with the matching SDK. Do not load library-writing SKILL scripts into an active design workspace.

Run `python3 run.py --list` here to view the test plan, `python3 run.py --empyrean` (or `python3 epdk/verify.py`) to run the Empyrean Aether / ALPS / Argus / RCExplorer (RCE) QA suite, or `python3 run.py` to execute the full acceptance gate. In a relocated standalone delivery tree, run `python3 run.py --sdk /path/to/openpdk` pointing to the matching SDK checkout. The entrypoint audits bundled QA files and kit sources first, verifies local models and any pre-compiled OA database on relocated copies, and then executes the full SDK gate. Source-only archives without pre-compiled OA rebuild from an empty directory.

- `pcell/array.il` instantiates default, joint-modified, and single-axis-modified groups and runs edit, save, and restore checks. `technology/read.il` checks pins, CDF, `termOrder`, display packets, grid, routing metals, and standard vias.
- `model/*.scs` checks per-corner MOS `Ion`, resistor, and MOM anchors across all declared corners (`tt`/`ff`/`ss`/`sf`/`fs`), BSIM4 1/f + thermal and resistor Johnson noise (`model/noise.scs`), and Monte Carlo process/Pelgrom mismatch statistics (`model/mc.scs`); Spectre additionally runs DC, AC, and dimension sweeps.
- `drc/probes.il` shares boundary geometries with Calibre at 25 µm pitch matching `drc/cases.csv`. `lvs` covers passing circuits, standalone 4-port OA MOS PCells (`M1` S/D, `PO` G, `NW`/`250` or physical-tap bulk), wrong-parameter controls, missing substrate tap, and SDK connectivity faults. `pex` compares plain and `V1`/`M2`-spur inverters against area capacitance and physical bulk DC paths, plus standalone 4-port MOS xRC + Spectre post-layout verification.
- `epdk/verify.py` and `epdk/cases.csv` run the full Empyrean toolchain QA (`aetherTclsh`, standalone `.pcpcell_{lib}.zip` + `gdsOut`, `emy2netlist`, all-corner HSPICE/Spectre ALPS anchors + Ring5, 44-rule 3-point Argus DRC + 7 integrity controls, physical-bulk Argus LVS + negative controls, RCExplorer 2.5D DSPF extraction + `V1`/`M2` spur RC delta, and 3-corner ALPS pre/post-layout delay).
- `design/fixtures.il` builds inverter and passive schematics/layouts in an isolated QA library. `netlist`, `design`, `symbol`, `cdf`, `stream`, `display`, and `delivery` cover views, netlists, cross-library designs, layer maps, documentation, and rebuilds. Test circuits, GDS, CDL, and simulation inputs are generated by the SDK at runtime.

Requires Virtuoso, `vlink`, Spectre, OCEAN, SI, Stream, KLayout, Calibre DRC/LVS/xRC (and Empyrean Aether / ALPS / Argus / RCExplorer for `epdk/` checks), and valid licenses. Results are written to `qa-results.json` in the local work directory. After passing, you can launch Virtuoso from `work/reopen` to inspect `{lib}_qa/acceptance_array`, `drc_below`, `drc_equal`, and `drc_above`. Any tool failure, omission, or numeric discrepancy blocks passing.

Scope is limited to the devices, corners, size samples, and tool versions declared in this release. Model checks run at 27 °C, covering deterministic corners, BSIM4/resistor noise, and synthetic Gaussian process/Pelgrom mismatch Monte Carlo statistics. Substrate and N-well use physical contacts (`M1_SUB`/`M1_NW`) with no virtual supply connections; xRC uses a simplified area-capacitance and sheet-resistance interconnect model. Arbitrary parameter combinations, temperature sweeps, and silicon manufacturing signoff are out of scope.
"""
    if lib == "mini" or local_mock(lib):
        files[
            "README.md"
        ] += "\n- [Five-stage CMOS ring oscillator](e2e/ring5/README.md) covering three corners and two loads.\n- [Five-transistor OTA end-to-end acceptance](e2e/ota5t/README.md) covering schematic, layout, DRC, LVS, xRC, three-corner pre/post simulation, and 5 controls. Run standalone via `python3 e2e/ota5t/verify.py`.\n"
    return files


def emit(path, spec, lib):
    for name, text in sources(spec, lib).items():
        dest = path / "qa" / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text)


def validate(pdk, spec, lib, *, detached=False):
    """Reject unclassified files and incomplete suites before executing SKILL."""
    from . import delivery, epdk, ted_pdk

    expected = {
        "oa/cds.lib",
        "oa/display.drf",
        "oa/techfile",
        "oa/mapfile",
        f"oa/{lib}/libInit.il",
        "oa/skill/build.il",
        "oa/skill/callbacks.il",
        f"oa/Calibre/drc/{lib}.drc",
        f"oa/Calibre/lvs/{lib}.lvs",
        f"oa/Calibre/rcx/{lib}.pex",
    }
    if spec["capacitors"]:
        expected.add("oa/Calibre/lvs/devices.cdl")
    for name, _ in schematic.devices(spec):
        expected.update(
            f"oa/skill/{category}/{name}.il" for category in ("pcell", "symbol", "cdf")
        )
    for c in spec["corners"]:
        expected.update(
            (
                f"oa/models/spectre/{c}.scs",
                f"oa/models/spectre/{c}.sp",
            )
        )
    expected.add("oa/models/spectre/toplevel.scs")
    if spec.get("montecarlo"):
        expected.update(
            (
                "oa/models/spectre/mc.scs",
                "oa/models/spectre/mc.sp",
            )
        )
    has_ted = (pdk / "ted").is_dir()
    if has_ted or not detached:
        ted_errs = ted_pdk.audit(pdk / "ted", spec, lib)
        check(not ted_errs, "invalid TED directory: " + "; ".join(ted_errs))
        expected.update(f"ted/{rel}" for rel in ted_pdk.expected_files(spec, lib))
    has_epdk = (pdk / "epdk").is_dir()
    if has_epdk or not detached:
        epdk_errs = epdk.audit(pdk / "epdk")
        check(not epdk_errs, "invalid ePDK directory: " + "; ".join(epdk_errs))
        mf = json.loads((pdk / "epdk/epdk.json").read_text(encoding="utf-8"))
        expected.add("epdk/epdk.json")
        expected.update(f"epdk/{rel}" for rel in mf["files"])
        epdk_native = {f"epdk/{rel}" for rel in epdk.native_files(mf["devices"], lib)}
    else:
        epdk_native = set()
    for key, text in sources(spec, lib).items():
        file = pdk / "qa" / key
        check(
            file.is_file() and file.read_text() == text, "missing or stale QA: " + key
        )
        expected.add("qa/" + key)
    native = {f"oa/{lib}/{f}" for f in delivery.native_files(spec)}
    actual = {
        f.relative_to(pdk).as_posix()
        for f in pdk.rglob("*")
        if f.is_file() or f.is_symlink()
    }
    if lib == "mini" and ota.NATIVE & actual:
        expected.update(ota.NATIVE)
    if native & actual:
        expected.update(native)
    if epdk_native & actual:
        expected.update(epdk_native)
    if not detached:
        from . import manual

        expected.update(
            ("README.md", "PDK.md", "pdk.json", "provenance.json", "manual/display.svg")
        )
        if "PDK.pdf" in actual:
            expected.add("PDK.pdf")
        for fn in manual.e2e_expected(pdk):
            expected.add(f"manual/e2e/{fn}")
        for fn in manual.qa_expected(spec):
            expected.add(f"manual/qa/{fn}")
        for kind, names in [
            ("pcell", consistency.definitions(spec)),
            ("symbol", consistency.definitions(spec)),
            ("drc", spec["rules"]),
        ]:
            expected.update(f"manual/{kind}/{n}.svg" for n in names)
    check(
        actual == expected,
        "QA inventory mismatch: " + ", ".join(sorted(actual ^ expected)),
    )
    if has_epdk or not detached:
        epdk_sync = epdk.audit(pdk / "epdk", oa_dir=pdk / "oa")
        check(not epdk_sync, "ePDK out of sync with oa: " + "; ".join(epdk_sync))
    for name in expected:
        file = pdk / name
        check(file.resolve() == pdk.resolve() / name, "unexpected link " + name)


def compare_fixtures(spec, work):
    """Match geometry, instance parameters and terminal connections across builds."""
    for cell, _ in technology.placements(spec):
        for suffix in (".txt", ".oa"):
            path = work / (cell + suffix)
            lines = path.read_text().splitlines()
            check(
                lines
                and sorted(lines)
                == sorted((work / "reopen" / path.name).read_text().splitlines()),
                "QA fixture mismatch " + path.name,
            )


def evaluate(spec, lib, report):
    rows = manifest(spec, lib, report)
    check(rows and report, "empty QA result")
    failed = [k for k, r in rows.items() if r["status"] != "pass"]
    check(not failed, "QA failed: " + ", ".join(failed))
    return rows


def check_bundle(bundle, pdk, spec, run, *, oa_only=False):
    """A relocated kit must match the SDK definition before any replay."""
    import tempfile
    from . import build, delivery, epdk, example, ted_pdk, workspace

    lib = pdk.name
    detached = not (bundle / "pdk.json").is_file()
    validate(bundle, spec, lib, detached=detached)
    has_ted = (bundle / "ted").is_dir()
    has_epdk = (bundle / "epdk").is_dir()
    if spec["technology"] and spec["schematic"]:
        if not oa_only:
            check(has_ted, f"missing TED directory in bundle (pass --oa-only to allow OA-only): {bundle / 'ted'}")
            check(has_epdk, f"missing ePDK directory in bundle (pass --oa-only to allow OA-only): {bundle / 'epdk'}")
        if has_ted:
            ted_errs = ted_pdk.audit(bundle / "ted", spec, lib)
            check(not ted_errs, "invalid TED directory in bundle: " + "; ".join(ted_errs))
        if has_epdk:
            epdk_errs = epdk.audit(bundle / "epdk", oa_dir=bundle / "oa")
            check(not epdk_errs, "invalid ePDK directory in bundle: " + "; ".join(epdk_errs))
    work = Path(tempfile.mkdtemp(prefix="bundle-", dir=workspace.location(pdk, "runs")))
    expected = work / lib
    build.generate(spec, lib, expected, kit=True)
    for rel, file in delivery.inventory(expected).items():
        if oa_only and not has_ted and rel.startswith("ted/"):
            continue
        if oa_only and not has_epdk and rel.startswith("epdk/"):
            continue
        check(
            (bundle / rel).read_bytes() == file.read_bytes(), f"bundle differs: {rel}"
        )
    if run:
        spectre(bundle, spec, work / "spectre")
        if (bundle / "oa" / lib / "tech.db").is_file():
            check(
                bundle.name == lib,
                "use the original library name for the bundle folder",
            )
            example.verify_native(bundle, spec, work / "reopen")
        print("bundle", work, flush=True)


def empyrean_qa(pdk, spec, lib, *, bundle=None, as_json=False):
    """Run the standalone Empyrean Aether / ALPS / Argus / RCE QA suite and evaluate epdk/* cases."""
    import tempfile
    from . import epdk, epdk_qa, workspace

    target = bundle.resolve() if bundle else pdk.resolve()
    ep_dir = target / "epdk"
    oa_dir = target / "oa"
    errs = epdk.audit(ep_dir, oa_dir=oa_dir if oa_dir.is_dir() else None, require_compiled=True)
    check(not errs, "Empyrean ePDK audit failed: " + "; ".join(errs))

    runs = workspace.location(pdk, "runs")
    work = Path(tempfile.mkdtemp(prefix=f"epdk-qa-{lib}-", dir=runs))
    result = epdk_qa.run(target, spec, lib, epdk_dir=ep_dir, work=work)
    report = {"pdk": lib, "preflight": {"epdk_audit_ok": True, "epdk_verify": result}}
    cases = {
        k: v for k, v in manifest(spec, lib, report).items() if k.startswith("epdk/")
    }
    failed = [k for k, v in cases.items() if v["status"] != "pass"]
    payload = {
        "pdk": lib,
        "work": str(work),
        "status": "PASS" if not failed else "FAIL",
        "passed": sum(1 for v in cases.values() if v["status"] == "pass"),
        "total": len(cases),
        "cases": cases,
        "verification": result,
    }
    (work / "epdk-qa.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    if as_json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(f"Empyrean QA ({lib}): {payload['status']} {payload['passed']}/{payload['total']} ({work})")
        for k, v in cases.items():
            print(f"{v['status']:8} {k:24} {v['expected']}")
    check(not failed, "Empyrean QA failed: " + ", ".join(failed))
    return payload


def summary(pdk, spec, args, root, digest, write):
    import tempfile
    from collections import Counter
    from . import build, health, workspace

    if (pdk / "pdk.json").is_file():
        validate(pdk, spec, pdk.name)
    report = {}
    state = "test plan"
    if not args.list:
        with tempfile.TemporaryDirectory() as folder:
            stage = Path(folder)
            build.generate(spec, pdk.name, stage)
            write(stage / "gate.json", health.gate_inputs(root, pdk))
            rev = digest(stage)
            report, state = health.evidence(pdk, rev, digest)
    rows = manifest(spec, pdk.name, report)
    if report:
        saved = workspace.state(pdk) / "verified" / rev / "qa-results.json"
        if pdk.name == "mini" or local_mock(pdk.name):
            check(
                "ring5.json" in report.get("artifacts", {})
                and json.loads(saved.with_name("ring5.json").read_text())
                == report.get("ring5")
                and "ota5t.json" in report.get("artifacts", {})
                and json.loads(saved.with_name("ota5t.json").read_text())
                == report.get("ota5t"),
                "missing or inconsistent OTA results",
            )
        check(
            report.get("qa_cases") == len(rows)
            and saved.is_file()
            and "qa-results.json" in report.get("artifacts", {})
            and json.loads(saved.read_text()) == rows,
            "missing or inconsistent QA results",
        )
    counts = Counter(r["status"] for r in rows.values())
    visible = {
        k: v for k, v in rows.items() if not args.missing or v["status"] != "pass"
    }
    if args.json:
        print(
            json.dumps(
                dict(evidence=state, summary=counts, cases=visible),
                indent=2,
                ensure_ascii=False,
            )
        )
    else:
        print(pdk.name, state, dict(counts))
        if args.list or args.missing:
            for k, v in visible.items():
                print(k, v["stimulus"], "=>", v["expected"])
    if not args.list and (not report or counts["pass"] != len(rows)):
        raise SystemExit(1)
