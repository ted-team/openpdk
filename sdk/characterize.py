"""Characterize the SDK BSIM4 and passive decks with isolated spectre sweeps."""
import csv
import json
import math
from pathlib import Path
from . import bjt, geom, spectre

from .consistency import definitions
from .spec import check, mos_values


def _expect(value, expected, label, absolute=0.0):
    check(
        math.isfinite(value)
        and math.isclose(value, expected, rel_tol=1e-5, abs_tol=absolute),
        f"{label}: measured {value:g}, expected {expected:g}",
    )


def _mos(path, name, device, c, length):
    sign = 1 if device["kind"] == "n" else -1
    vdd = c["vdd"]
    bias = sign * vdd
    step = sign * 0.025
    deck = (
        spectre.header("models.scs")
        + f"""Vd (d 0) vsource dc={bias}
Vg (g 0) vsource dc={bias}
M1 (d g 0 0) {name} w=1u l={length}u
save Vd:p M1:gm M1:gds
idvg dc dev=Vg param=dc start=0 stop={bias} step={step}
idvd dc dev=Vd param=dc start=0 stop={bias} step={step}
"""
    )
    data = spectre.run(
        path / "test",
        deck,
        {k + ".dc": ["dc", "Vd:p", "M1:gm", "M1:gds"] for k in ("idvg", "idvd")},
    )
    raw = {k.split(".")[0]: rows for k, rows in data.items()}
    check(
        all(len(rows) == 1 + round(vdd * 40) for rows in raw.values()),
        "incomplete MOS sweep",
    )
    vt = abs(mos_values(device["kind"], device["model"], c)["vth0_V"])
    curves = {}
    for key, sweep in raw.items():
        rows = []
        for i, (x, branch, gm, gds) in enumerate(sweep):
            vg, vd = (i / 40, vdd) if key == "idvg" else (vdd, i / 40)
            label = f"{path} {key} sample {i}"
            _expect(x, i * step, label + " bias")
            current = -sign * branch
            check(
                current >= -1e-10 and gm >= -1e-10 and gds >= -1e-10,
                label + " sign",
            )
            if i:
                check(
                    current >= rows[-1]["id_abs_A"] - 1e-10,
                    label + " non-monotonic",
                )
            if i + 1 < len(sweep) and min(0.9, 0.75 * vdd) <= i / 40 <= 1.6:
                slope = sign * (sweep[i - 1][1] - sweep[i + 1][1]) / 0.05
                check(
                    math.isclose(
                        slope,
                        gm if key == "idvg" else gds,
                        rel_tol=0.12,
                        abs_tol=2e-7,
                    ),
                    label + " derivative",
                )
            rows.append(
                dict(
                    vgs_abs_V=vg,
                    vds_abs_V=vd,
                    id_abs_A=current,
                    gm_S=gm,
                    gds_S=gds,
                    gm_id_per_V=gm / current if current > 1e-9 and gm > 0 else None,
                    intrinsic_gain=gm / gds if gds > 0 and gm > 0 else None,
                )
            )
        curves[key] = rows
    on = curves["idvg"][-1]
    variant = name.split("_", 1)[1] if "_" in name else "svt"
    target = c["bsim4"][device["kind"]]["spectre"]["ion_uA"][variant] * 1e-6
    _expect(on["id_abs_A"], target, name + " Ion")
    return curves, dict(
        w_um=1,
        l_um=length,
        vth_model_abs_V=vt,
        ion_A=on["id_abs_A"],
        gm_on_S=on["gm_S"],
        gds_on_S=on["gds_S"],
        gm_id_on_per_V=on["gm_id_per_V"],
        intrinsic_gain_on=on["intrinsic_gain"],
    )


def _passive(path, name, device, c, spec):
    m = geom.metrics(spec)
    cap = device["kind"] == "c"
    sizes = (
        [(length, cnt) for length in (2, 4, 6) for cnt in (2, 4, 5, 8)]
        if cap
        else [(length, 1) for length in (1, 2, 4, 6, 8)]
    )
    lines = [spectre.header("models.scs")]
    signals = []
    for i, (length, other) in enumerate(sizes, 1):
        args = (
            f"l_um={length} nfinger={other} nlayer=1"
            if cap
            else f"l={length}u w={other}u m=1"
        )
        lines.extend(
            [f"V{i} (x{i} 0) vsource dc=1 mag=1", f"X{i} (x{i} 0) {name} {args}"]
        )
        signals.append(f"V{i}:p")
    extra_res = []
    if not cap:
        extra_res = [
            ("Xm2", "xm2", "X", 4, 1, 2),
            ("Rm2", "rm2", "R", 4, 1, 2),
        ]
        for tag, node, prefix, length, width, mult in extra_res:
            lines.extend(
                [
                    f"V_{tag} ({node} 0) vsource dc=1 mag=1",
                    f"{prefix}_{tag} ({node} 0) {name} l={length}u w={width}u m={mult}",
                ]
            )
            signals.append(f"V_{tag}:p")
    lines.extend(
        [
            "save " + " ".join(signals),
            "ac ac start=1M stop=2M lin=2" if cap else "bias dc",
        ]
    )
    key = "ac.ac" if cap else "bias.dc"
    data = spectre.run(
        path / "test", "\n".join(lines), {key: (["freq"] if cap else []) + signals}
    )[key][0]
    if cap:
        scale = data[0]
        _expect(scale, 1e6, str(path) + " frequency")
        currents = [z.imag for z in data[1:]]
        extra_currents = []
    else:
        currents = data[: len(sizes)]
        extra_currents = data[len(sizes) :]
    curves = {}
    for (length, other), current in zip(sizes, currents):
        label = f"{path} l={length}, {'m' if cap else 'w'}={other}"
        check(current < 0, label + " current sign")
        if cap:
            value = -current * 1e15 / (2 * math.pi * scale)
            _expect(
                value,
                (other - 1) * (length - m["mom_fw"]) * device["model"]["edge_ff_um"],
                label + " fF",
            )
            curves.setdefault(f"cap_l{length}", []).append(
                dict(m=other, cap_fF=value, l_um=length)
            )
        else:
            value = -1 / current
            _expect(
                value,
                device["model"]["sheet"] * c["r"] * length / other,
                label + " ohm",
            )
            curves.setdefault("resistance", []).append(
                dict(l_um=length, resistance_ohm=value, w_um=other)
            )
    m2_ohms = None
    for (tag, _, _, length, width, mult), current in zip(extra_res, extra_currents):
        label = f"{path} {tag} l={length}, w={width}, m={mult}"
        check(current < 0, label + " current sign")
        value = -1 / current
        _expect(
            value,
            device["model"]["sheet"] * c["r"] * length / (width * mult),
            label + " ohm",
        )
        m2_ohms = value
    return curves, (
        dict(frequency_Hz=1e6, cap_l4_m4_fF=curves["cap_l4"][1]["cap_fF"])
        if cap
        else dict(
            voltage_V=1,
            sheet_ohm=curves["resistance"][0]["resistance_ohm"],
            r_l4_w1_m2_ohm=m2_ohms,
        )
    )


def _bjt(path, name, device, c, corner, spec):
    d = device["model"]
    sign = 1.0 if device["kind"] == "npn" else -1.0
    vdd = c["vdd"]
    vbe_start = 0.40
    vbe_stop = min(0.85, round(vdd - 0.15, 2))
    vbe_step = 0.025
    vce_bias = min(bjt.VCE_ANCHOR, round(vdd - 0.1, 2))
    def_w = geom.format_um(float(d["default_w"]))
    def_l = geom.format_um(float(d["default_l"]))
    deck = (
        spectre.header("models.scs")
        + f"""Vc (c 0) vsource dc={sign * vce_bias:g}
Vb (b 0) vsource dc={sign * bjt.VBE_ANCHOR:g}
Q1 (c b 0) {name} we={def_w} le={def_l} m=1
save Vc:p Vb:p
gummel dc dev=Vb param=dc start={sign * vbe_start:g} stop={sign * vbe_stop:g} step={sign * vbe_step:g}
icvce dc dev=Vc param=dc start=0 stop={sign * vdd:g} step={sign * 0.025:g}
"""
    )
    data = spectre.run(
        path / "test",
        deck,
        {k + ".dc": ["dc", "Vc:p", "Vb:p"] for k in ("gummel", "icvce")},
    )
    raw = {k.split(".")[0]: rows for k, rows in data.items()}
    curves = {}
    anchor_ic = None
    anchor_beta = None
    for key, sweep in raw.items():
        rows = []
        for i, (x, ic_br, ib_br) in enumerate(sweep):
            ic = -sign * ic_br
            ib = -sign * ib_br
            v_abs = abs(x)
            beta = ic / ib if ib > 1e-15 and ic > 0 else None
            if key == "gummel":
                check(ic >= -1e-12 and ib >= -1e-12, f"{path} gummel sign at {i}")
                if i:
                    check(ic >= rows[-1]["ic_abs_A"] - 1e-12, f"{path} gummel non-monotonic")
                if math.isclose(v_abs, bjt.VBE_ANCHOR, abs_tol=1e-6):
                    anchor_ic = ic
                    anchor_beta = beta
                rows.append(dict(vbe_abs_V=v_abs, vce_abs_V=vce_bias, ic_abs_A=ic, ib_abs_A=ib, beta=beta))
            else:
                if i > 2:
                    check(ic >= rows[-1]["ic_abs_A"] - 1e-10, f"{path} icvce non-monotonic")
                rows.append(dict(vbe_abs_V=bjt.VBE_ANCHOR, vce_abs_V=v_abs, ic_abs_A=ic, ib_abs_A=ib, beta=beta))
        curves[key] = rows
    target = bjt.dc_point(d, corner, c, bjt.VBE_ANCHOR, vce_bias, area=1.0, mult=1)
    check(
        anchor_ic is not None
        and anchor_ic > 0
        and anchor_beta is not None
        and anchor_beta > 0
        and math.isclose(anchor_ic, target["ic_A"], rel_tol=1e-2),
        f"{name}/{corner} BJT anchor ic={anchor_ic} != {target['ic_A']}",
    )
    return curves, dict(
        we_um=float(d["default_w"]),
        le_um=float(d["default_l"]),
        ic_anchor_A=anchor_ic,
        beta_anchor=anchor_beta,
    )


def _plot(file, title, series, x, y):
    points = {
        corner: [(p[x], p[y]) for p in rows if p[y] is not None]
        for corner, rows in series.items()
    }
    xmax = max(p[x] for rows in series.values() for p in rows)
    ymax = max((b for pts in points.values() for a, b in pts), default=0) or 1
    height = 365 + 22 * len(series)
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="700" height="{height}" font-family="sans-serif" font-size="13" fill="#203550">',
        '<rect width="100%" height="100%" fill="white"/>',
        f'<text x="25" y="28" font-size="18" font-weight="bold">{title}</text>',
        f'<text x="25" y="53">{y}</text><text x="350" y="345">{x}</text>',
    ]
    for i in range(5):
        yp = 300 - 60 * i
        svg.extend(
            [
                f'<path d="M115 {yp}h540" stroke="#dbe4ee"/>',
                f'<text x="103" y="{yp+5}" text-anchor="end">{ymax*i/4:.3g}</text>',
                f'<text x="{115+135*i}" y="321" text-anchor="middle">{xmax*i/4:g}</text>',
            ]
        )
    for j, (corner, pts) in enumerate(points.items()):
        color = ("#0166ba", "#ca6110", "#078775", "#743caf", "#b73237")[j % 5]
        dash = ("", "7 4", "2 4", "5 2 1 2", "10 3")[j % 5]
        style = f'stroke="{color}" stroke-width="2" fill="none"'
        if dash:
            style += f' stroke-dasharray="{dash}"'
        coords = " ".join(f"{115+540*a/xmax:.2f},{300-240*b/ymax:.2f}" for a, b in pts)
        dy = 365 + 22 * j
        if pts:
            svg.append(f'<polyline points="{coords}" {style}/>')
        else:
            corner += " (no valid samples)"
        svg.append(
            f'<path d="M115 {dy}h45" {style}/><text x="170" y="{dy+4}">{corner}</text>'
        )
    file.write_text("\n".join(svg + ["</svg>"]) + "\n")


def run(spec):
    """Run in a generated build directory. summary.json marks completed sweeps."""
    root = Path("characterization")
    (root / "summary.json").unlink(missing_ok=True)
    summary, all_curves = {}, {}
    for name, device in definitions(spec).items():
        mos = device["kind"] in ("n", "p")
        is_bjt = device["kind"] in ("pnp", "npn")
        summary[name] = {}
        all_curves[name] = {}
        for corner, c in spec["corners"].items():
            path = root / name / corner
            path.mkdir(parents=True, exist_ok=True)
            (path / "models.scs").write_bytes(Path(corner + ".scs").read_bytes())
            (path / (corner + ".sp")).write_bytes(Path(corner + ".sp").read_bytes())
            if mos:
                curves, metrics = _mos(path, name, device, c, spec["rules"]["PO.W"][-1])
            elif is_bjt:
                curves, metrics = _bjt(path, name, device, c, corner, spec)
            else:
                curves, metrics = _passive(path, name, device, c, spec)
            all_curves[name][corner] = curves
            csvs = []
            for key, rows in curves.items():
                dest = path / (key + ".csv")
                with dest.open("w", newline="") as f:
                    writer = csv.DictWriter(f, fieldnames=list(rows[0]))
                    writer.writeheader()
                    writer.writerows(rows)
                csvs.append(dest.as_posix())
            summary[name][corner] = dict(
                temp_C=27, points=sum(map(len, curves.values())), csv=csvs, **metrics
            )
        plots = []
        for key, rows in next(iter(all_curves[name].values())).items():
            if mos:
                x = "vgs_abs_V" if key == "idvg" else "vds_abs_V"
                ys = ["id_abs_A", "gm_id_per_V"] if key == "idvg" else ["id_abs_A"]
            elif is_bjt:
                x = "vbe_abs_V" if key == "gummel" else "vce_abs_V"
                ys = ["ic_abs_A", "beta"] if key == "gummel" else ["ic_abs_A"]
            else:
                x, y, *_ = rows[0]
                ys = [y]
            for y in ys:
                file = root / name / f"{key}_{y}.svg"
                _plot(
                    file,
                    f"{name} / {key} / 27 C",
                    {k: v[key] for k, v in all_curves[name].items()},
                    x,
                    y,
                )
                plots.append(file.as_posix())
        for metrics in summary[name].values():
            metrics["svg"] = plots
    for key, data in (("curves", all_curves), ("summary", summary)):
        (root / (key + ".json")).write_text(
            json.dumps(data, allow_nan=False, indent=2) + "\n"
        )
    return summary
