"""Single-finger inverter fixture. All geometry in microns."""
from pathlib import Path
from .spec import model
import re
import subprocess


def require(ok, message):
    if not ok:
        raise ValueError(message)


def simulate(stage, netlist, corner):
    Path(stage + ".cir").write_text(
        f"""Mini inverter
.include {corner}.model
{netlist}
Vs vdd 0 1.2
Vin in 0 pulse(0 1.2 1n 20p 20p 2n 5n)
Cl out 0 5f
.tran 1p 5n
.measure tran high find v(out) at=0.9n
.measure tran low find v(out) at=2.9n
.measure tran rise_delay trig v(in) val=0.6 fall=1 targ v(out) val=0.6 rise=1
.measure tran delay trig v(in) val=0.6 rise=1 targ v(out) val=0.6 fall=1
.end
"""
    )
    subprocess.run(
        ["ngspice", "-b", "-o", stage + ".log", stage + ".cir"],
        check=True,
        stdout=subprocess.DEVNULL,
        timeout=20,
    )
    log = Path(stage + ".log").read_text()
    high, low, delay, rise = [
        float(re.search(r"^" + key + r"\s*=\s*(\S+)", log, re.M)[1])
        for key in ("high", "low", "delay", "rise_delay")
    ]
    require(high > 1.08 and low < 0.12 and 0 < delay < 1e-9 and 0 < rise < 1e-9, stage)
    print(stage, "high/low (V)", high, low, "fall delay (ps)", delay * 1e12)
    return delay, rise


def covers(a, b):
    return a[0] <= b[0] and a[1] <= b[1] and a[2] >= b[2] and a[3] >= b[3]


def hit(a, b):
    return all(max(a[i], b[i]) < min(a[i + 2], b[i + 2]) for i in (0, 1))


def only(items):
    (item,) = items
    return item


# Fixture ports are physical probe points on four straight M1 tracks.
ports = {"0": (-0.8, 0.5), "in": (-0.8, 2), "out": (1.7, 2), "vdd": (-0.8, 3.5)}


def extract(layout, spec):
    layers = [layout[k] for k in spec["layers"][:5]]
    od, po, ct, metal, nw = layers
    require(list(map(len, layers)) == [2, 3, 5, 4, 1], "shape count")
    wires = {
        net: only(m for m in metal if covers(m, point * 2))
        for net, point in ports.items()
    }
    require(len(set(wires.values())) == 4, "M1 port short")

    def net(contact):
        return only(n for n, m in wires.items() if covers(m, contact))

    gate_contact = only(c for c in ct if any(covers(p, c) for p in po))
    bridge = only(p for p in po if covers(p, gate_contact))
    devices = []
    for active in od:
        poly = only(p for p in po if hit(p, active))
        require(
            hit(poly, bridge) and poly[1] < active[1] and poly[3] > active[3],
            "gate connection",
        )
        left, right = sorted(c for c in ct if covers(active, c))
        require(left[2] < poly[0] and right[0] > poly[2], "contact placement")
        require(covers(nw[0], active) or not hit(nw[0], active), "partial well")
        kind, body = ("pch", "vdd") if covers(nw[0], active) else ("nch", "0")
        vt = identify(active, layout, spec["mos"], "svt")
        kind = model(kind[0], vt)
        devices.append(
            f"M{kind[0]} {net(right)} {net(gate_contact)} {net(left)} "
            f"{body} {kind} W={active[3]-active[1]:g}u L={poly[2]-poly[0]:g}u"
        )
    return sorted(devices), wires


def compare(devices, ref):
    require(devices == sorted(ref.splitlines()), "LVS mismatch")


def pex(devices, wires):
    # One lumped R and C per straight track. Keep body ties ideal.
    lines = []
    for line in devices:
        fields = line.split()
        fields[1:4] = ["wire_" + n for n in fields[1:4]]
        lines.append(" ".join(fields))
    for n, (x, y, u, v) in wires.items():
        width, length = sorted([u - x, v - y])
        lines += [
            f"R{n} {n} wire_{n} {length/width*2:g}",
            f"C{n} wire_{n} 0 {length*width*0.5:g}f",
        ]
    return "\n".join(lines)


def expect_failure(fn, reason):
    try:
        fn()
    except ValueError as exc:
        require(str(exc) == reason, str(exc))
        print("Detected", reason)
    else:
        raise RuntimeError("missed " + reason)


def identify(active, layout, group, default=None):
    matches = []
    for name, d in group.items():
        if d["marker"]:
            for rect in layout[d["marker"]]:
                if hit(rect, active):
                    require(covers(rect, active), "partial marker")
                    matches.append(name)
    require(len(matches) <= 1, "conflicting markers")
    return matches[0] if matches else default


def read_shapes(name, spec):
    shapes = {k: [] for k in spec["layers"]}
    for line in Path(name + ".txt").read_text().splitlines():
        layer, box = line.split(maxsplit=1)
        require(1 <= int(layer) <= len(shapes), "unknown layer")
        coords = tuple(map(float, box.replace("(", " ").replace(")", " ").split()))
        require(
            len(coords) == 4 and coords[0] < coords[2] and coords[1] < coords[3],
            "invalid rectangle",
        )
        shapes[spec["layers"][int(layer) - 1]].append(coords)
    return shapes


def resistance(layout, spec, expected, length, corner):
    a, b = sorted(layout["CT"])
    poly = only(layout["PO"])
    for ct in (a, b):
        require(covers(poly, ct), "contact outside resistor")
        only(m for m in layout["M1"] if covers(m, ct))
    require(len(layout["M1"]) == 2 and not hit(*layout["M1"]), "resistor short")
    measured_length = (b[0] + b[2]) / 2 - (a[0] + a[2]) / 2
    w = poly[3] - poly[1]
    marker = ((a[0] + a[2]) / 2, poly[1], (b[0] + b[2]) / 2, poly[3])
    device = identify(marker, layout, spec["resistors"])
    require(
        (device, measured_length, w) == (expected, length, 1), "resistor LVS mismatch"
    )
    stage = f"{device}_{length}_{corner}"
    Path(stage + ".cir").write_text(
        f"""Resistor DC
.include {corner}.model
Vtest x 0 1
Rtest x 0 {device} L={measured_length}u W={w}u
.control
op
print -1/i(vtest)
quit
.endc
.end
"""
    )
    subprocess.run(
        ["ngspice", "-b", "-o", stage + ".log", stage + ".cir"],
        check=True,
        timeout=20,
        stdout=subprocess.DEVNULL,
    )
    log = Path(stage + ".log").read_text()
    value = float(re.search(r"(?m)^-1/i\(vtest\)\s*=\s*(\S+)", log)[1])
    target = (
        spec["resistors"][expected]["sheet"] * spec["corners"][corner]["r"] * length
    )
    require(abs(value / target - 1) < 1e-5, stage + " resistance")
    return value
