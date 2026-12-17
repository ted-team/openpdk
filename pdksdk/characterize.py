"""Characterize the SDK Level 1 and passive decks with isolated ngspice sweeps."""
import csv
import json
import math
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from .consistency import definitions
from .spec import check


def _expect(value, expected, label, absolute=0.0):
    check(
        math.isfinite(value)
        and math.isclose(value, expected, rel_tol=1e-5, abs_tol=absolute),
        f"{label}: measured {value:g}, expected {expected:g}",
    )


def _simulate(path, circuit, commands, outputs):
    """Do not accept leftover data if ngspice exits 0 after an internal error."""
    with TemporaryDirectory(dir=path) as work:
        wd = Path(work)
        (wd / "model.inc").write_bytes((path / "model.inc").read_bytes())
        (path / "test.cir").write_text(
            f"""OpenPDK device characterization
.include model.inc
.temp 27
{circuit}
.control
set wr_singlescale
set numdgt=15
{commands}
quit
.endc
.end
"""
        )
        with (path / "ngspice.log").open("w") as log:
            proc = subprocess.run(
                ["ngspice", "-n", "-b", "../test.cir"],
                cwd=wd,
                stdout=log,
                stderr=subprocess.STDOUT,
                timeout=20,
            )
        check(
            proc.returncode == 0 and all((wd / k).is_file() for k in outputs),
            f"characterization failed, see {path}/ngspice.log",
        )
        result = {}
        for k, shape in outputs.items():
            rows = [
                list(map(float, line.split()))
                for line in (wd / k).read_text().splitlines()
            ]
            check(
                len(rows) == shape[0]
                and all(
                    len(r) == shape[1] and all(map(math.isfinite, r)) for r in rows
                ),
                f"{path}/{k}: invalid samples",
            )
            result[k] = rows
        return result


def _reference(vg, vd, vt, beta):
    """Zero body bias. The channel length modulation also applies in triode."""
    vov = max(vg - vt, 0.0)
    end = min(vd, vov)
    area = (vov - end / 2) * end
    gain = beta * (1 + 0.02 * vd)
    return gain * area, gain * end, gain * (vov - end) + 0.02 * beta * area


def _mos(path, name, device, c):
    n = device["kind"] == "n"
    sign = 1 if n else -1
    bias = sign * 1.2
    step = sign * 0.025
    circuit = f"""Vd d 0 {bias}
Vg g 0 {bias}
M1 d g 0 0 {name} W=1u L=0.2u"""
    signals = "i(vd) @m1[gm] @m1[gds]"
    commands = f"""save {signals}
dc Vg 0 {bias} {step}
wrdata idvg {signals}
dc Vd 0 {bias} {step}
wrdata idvd {signals}"""
    raw = _simulate(path, circuit, commands, dict(idvg=(49, 4), idvd=(49, 4)))
    beta = (100e-6 if n else 50e-6) * c["kp"] * 5
    vt = device["model"]["vto"] + c["dv"]
    curves = {}
    for key, sweep in raw.items():
        rows = []
        for i, (x, branch, gm, gds) in enumerate(sweep):
            vg, vd = (i / 40, 1.2) if key == "idvg" else (1.2, i / 40)
            label = f"{path} {key} sample {i}"
            _expect(x, i * step, label + " bias")
            current = -sign * branch
            idem, gmref, gdsref = _reference(vg, vd, vt, beta)
            # Drain junction and gmin contribute a few pA to branch current.
            _expect(current, idem, label + " Id", 2e-12)
            _expect(gm, gmref, label + " gm", 1e-14)
            _expect(gds, gdsref, label + " gds", 1e-14)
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
    return curves, dict(
        w_um=1,
        l_um=0.2,
        vth_model_abs_V=vt,
        ion_A=on["id_abs_A"],
        gm_on_S=on["gm_S"],
        gds_on_S=on["gds_S"],
        gm_id_on_per_V=on["gm_id_per_V"],
        intrinsic_gain_on=on["intrinsic_gain"],
    )


def _passive(path, name, device, c):
    cap = device["kind"] == "c"
    sizes = (
        [(length, m) for length in (2, 4, 6) for m in (2, 4, 5, 8)]
        if cap
        else [(length, 1) for length in (1, 2, 4, 6, 8)]
    )
    lines = []
    signals = []
    for i, (length, other) in enumerate(sizes, 1):
        if cap:
            lines.extend(
                [
                    f"V{i} x{i} 0 dc 0 ac 1",
                    f"X{i} x{i} 0 {name} l_um={length} nfinger={other}",
                ]
            )
            signals.append(f"imag(i(v{i}))")
        else:
            lines.extend(
                [f"V{i} x{i} 0 1", f"R{i} x{i} 0 {name} l={length}u w={other}u"]
            )
            signals.append(f"i(v{i})")
    command = "ac lin 1 1Meg 1Meg" if cap else "op"
    data = _simulate(
        path,
        "\n".join(lines),
        command + "\nwrdata values " + " ".join(signals),
        {"values": (1, len(sizes) + 1)},
    )
    scale, *currents = data["values"][0]
    if cap:
        _expect(scale, 1e6, str(path) + " frequency")
    curves = {}
    for (length, other), current in zip(sizes, currents):
        label = f"{path} l={length}, {'m' if cap else 'w'}={other}"
        check(current < 0, label + " current sign")
        if cap:
            value = -current * 1e15 / (2 * math.pi * scale)
            _expect(
                value,
                (other - 1) * (length - 0.4) * device["model"]["edge_ff_um"],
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
    return curves, (
        dict(frequency_Hz=1e6, cap_l4_m4_fF=curves["cap_l4"][1]["cap_fF"])
        if cap
        else dict(voltage_V=1, sheet_ohm=curves["resistance"][0]["resistance_ohm"])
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
        color = ("#0166ba", "#ca6110", "#078775", "#743caf")[j % 4]
        dash = ("", "7 4", "2 4")[j % 3]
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
        summary[name] = {}
        all_curves[name] = {}
        for corner, c in spec["corners"].items():
            path = root / name / corner
            path.mkdir(parents=True, exist_ok=True)
            (path / "model.inc").write_bytes(Path(corner + ".model").read_bytes())
            curves, metrics = (_mos if mos else _passive)(path, name, device, c)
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
