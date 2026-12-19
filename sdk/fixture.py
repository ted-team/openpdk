"""Inverter and resistor geometry-driven extraction, LVS, lumped PEX, and Spectre checks."""
from pathlib import Path
from . import geom, spectre
from .spec import model


def require(ok, message):
    if not ok:
        raise ValueError(message)


def simulate(stage, netlist, corner, vdd=1.2):
    Path(stage + ".sp").write_text(
        "* inverter and optional extracted RC\n" + netlist + "\n"
    )
    deck = (
        spectre.header(corner + ".scs")
        + f"""include "{stage}.sp"
Vs (vdd 0) vsource dc={vdd}
Vin (in 0) vsource type=pulse val0=0 val1={vdd} delay=1n rise=20p fall=20p width=2n period=5n
Cl (out 0) capacitor c=5f
save in out
tran tran stop=5n maxstep=1p
"""
    )
    rows = spectre.run(stage, deck, {"tran.tran.tran": ["time", "in", "out"]})[
        "tran.tran.tran"
    ]
    high, low = [
        min(rows, key=lambda row: abs(row[0] - t))[2] for t in (0.9e-9, 2.9e-9)
    ]
    inp = [(t, x) for t, x, y in rows]
    out = [(t, y) for t, x, y in rows]
    delay = spectre.crossing(out, vdd / 2, False) - spectre.crossing(inp, vdd / 2, True)
    rise = spectre.crossing(out, vdd / 2, True) - spectre.crossing(inp, vdd / 2, False)
    require(
        high > 0.9 * vdd and low < 0.1 * vdd and 0 < delay < 1e-9 and 0 < rise < 1e-9,
        stage,
    )
    print(stage, "high/low (V)", high, low, "fall delay (ps)", delay * 1e12)
    return delay, rise


def covers(a, b):
    return a[0] <= b[0] + 1e-9 and a[1] <= b[1] + 1e-9 and a[2] >= b[2] - 1e-9 and a[3] >= b[3] - 1e-9


def hit(a, b):
    return all(max(a[i], b[i]) < min(a[i + 2], b[i + 2]) - 1e-9 for i in (0, 1))


def touch(a, b):
    dx = max(a[0], b[0]) - min(a[2], b[2])
    dy = max(a[1], b[1]) - min(a[3], b[3])
    return max(dx, dy) <= 1e-9 and min(dx, dy) < -1e-9


def only(items):
    (item,) = items
    return item


def _connected_groups(rects):
    parent = list(range(len(rects)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, a in enumerate(rects):
        for j, b in enumerate(rects[:i]):
            if touch(a, b):
                parent[root(i)] = root(j)
    groups = {}
    for i in range(len(rects)):
        groups.setdefault(root(i), []).append(rects[i])
    return list(groups.values())


def extract(layout, spec):
    """Extract multi-finger MOS devices and verify physical well/substrate taps."""
    m = geom.metrics(spec)
    od = layout["OD"]
    po = layout["PO"]
    ct = layout["CT"]
    metal = layout["M1"]
    nw = layout["NW"]
    np_shapes = layout.get("NP", [])
    pp_shapes = layout.get("PP", [])

    # Partition M1 into connected nets
    m1_nets = _connected_groups(metal)
    require(len(m1_nets) == 4, f"expected 4 M1 nets in inverter, got {len(m1_nets)}")

    def net_of_box(box):
        hits = [idx for idx, grp in enumerate(m1_nets) if any(hit(r, box) for r in grp)]
        require(len(hits) == 1, f"ambiguous or open M1 for {box}")
        return hits[0]

    # Classify OD shapes into active MOS vs physical taps
    mos_ods = [a for a in od if any(hit(a, p) for p in po)]
    tap_ods = [a for a in od if not any(hit(a, p) for p in po)]
    require(len(mos_ods) == 2, f"expected 2 MOS active regions, got {len(mos_ods)}")

    # Verify physical PTAP (PP outside NW) and NTAP (NP inside NW) when implants exist
    vss_net = vdd_net = None
    if m["has_implants"]:
        ntaps = [a for a in tap_ods if any(covers(w, a) for w in nw) and any(covers(n, a) for n in np_shapes)]
        ptaps = [a for a in tap_ods if not any(hit(w, a) for w in nw) and any(covers(p, a) for p in pp_shapes)]
        require(ntaps and ptaps, "missing physical NTAP or PTAP")
        ntap_cts = [c for c in ct if any(covers(t, c) for t in ntaps)]
        ptap_cts = [c for c in ct if any(covers(t, c) for t in ptaps)]
        require(ntap_cts and ptap_cts, "missing tap contacts")
        vdd_net = only({net_of_box(c) for c in ntap_cts})
        vss_net = only({net_of_box(c) for c in ptap_cts})
        require(vdd_net != vss_net, "VDD/VSS tap short")

    # Find gate poly net
    gate_cts = [c for c in ct if any(covers(p, c) for p in po)]
    require(len(gate_cts) >= 1, "missing gate contact")
    in_net = only({net_of_box(c) for c in gate_cts})

    # Extract each MOS (possibly multi-finger)
    devices = []
    pol_nets = {}
    for active in mos_ods:
        gates = sorted([p for p in po if hit(p, active)], key=lambda r: r[0])
        require(gates, "missing gate poly")
        in_nw = any(covers(w, active) for w in nw)
        require(in_nw or not any(hit(w, active) for w in nw), "partial well")
        if m["has_implants"]:
            if in_nw:
                require(any(covers(p, active) for p in pp_shapes), "PMOS missing PP")
            else:
                require(any(covers(n, active) for n in np_shapes), "NMOS missing NP")
        pol = "p" if in_nw else "n"
        vt = identify(active, layout, spec["mos"], "svt")
        dev_name = model(pol, vt)
        nf = len(gates)
        l_um = round(gates[0][2] - gates[0][0], 9)
        wf = round(active[3] - active[1], 9)
        w_tot = round(wf * nf, 9)
        # Partition S/D regions by gate X intervals
        xs = [active[0]] + [x for g_ in gates for x in (g_[0], g_[2])] + [active[2]]
        sd_nets = []
        for idx in range(0, len(xs), 2):
            xlo, xhi = xs[idx], xs[idx + 1]
            region = (xlo, active[1], xhi, active[3])
            cts = [c for c in ct if covers(region, c)]
            require(cts, "missing S/D contact")
            sd_nets.append(only({net_of_box(c) for c in cts}))
        src_net = only(set(sd_nets[0::2]))
        drn_net = only(set(sd_nets[1::2]))
        require(src_net != drn_net, "S/D short")
        if pol == "n":
            if vss_net is None:
                vss_net = src_net
            require(src_net == vss_net, "NMOS source/bulk mismatch")
        else:
            if vdd_net is None:
                vdd_net = src_net
            require(src_net == vdd_net, "PMOS source/bulk mismatch")
        pol_nets[pol] = (drn_net, src_net)
        devices.append((pol, dev_name, w_tot, l_um, nf))

    out_net = only({pol_nets["n"][0], pol_nets["p"][0]})
    require(len({in_net, out_net, vdd_net, vss_net}) == 4, "inverter net short")
    name_map = {in_net: "in", out_net: "out", vdd_net: "vdd", vss_net: "0"}
    wires = {}
    for idx, label in name_map.items():
        grp = m1_nets[idx]
        wires[label] = (
            min(r[0] for r in grp),
            min(r[1] for r in grp),
            max(r[2] for r in grp),
            max(r[3] for r in grp),
        )
    out_lines = []
    for pol, dev_name, w_tot, l_um, nf in devices:
        rail = "vdd" if pol == "p" else "0"
        out_lines.append(
            f"M{pol} out in {rail} {rail} {dev_name} W={w_tot:g}u L={l_um:g}u nf={nf} m=1"
        )
    return sorted(out_lines), wires


def compare(devices, ref):
    require(devices == sorted(ref.splitlines()), "LVS mismatch")


def pex(devices, wires):
    lines = []
    for line in devices:
        fields = line.split()
        fields[1:4] = ["wire_" + n for n in fields[1:4]]
        lines.append(" ".join(fields))
    for n, (x, y, u, v) in wires.items():
        width, length = sorted([u - x, v - y])
        lines += [
            f"R{n} {n} wire_{n} {max(length/max(width,0.1), 0.1)*2:g}",
            f"C{n} wire_{n} 0 {max(length*width*0.5, 0.05):g}f",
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
    poly = only(layout["PO"])
    m1s = sorted(layout["M1"])
    require(len(m1s) == 2 and not hit(*m1s), "resistor short")
    cts = layout["CT"]
    require(len(cts) >= 2, "resistor missing contacts")
    left_cts = [c for c in cts if covers(m1s[0], c)]
    right_cts = [c for c in cts if covers(m1s[1], c)]
    require(
        left_cts and right_cts and len(left_cts) + len(right_cts) == len(cts),
        "contact outside resistor terminal",
    )
    for ct in cts:
        require(covers(poly, ct), "contact outside resistor")
    marker_name = spec["resistors"][expected]["marker"]
    res_box = only(layout[marker_name])
    # Verify RES marker is strictly disjoint from all contacts (real RPO spacing!)
    for ct in cts:
        require(not hit(res_box, ct), "contact overlaps resistor body")
    measured_length = round(res_box[2] - res_box[0], 9)
    w = round(poly[3] - poly[1], 9)
    device = identify((res_box[0], poly[1], res_box[2], poly[3]), layout, spec["resistors"])
    require(
        (device, measured_length, w) == (expected, length, 1), "resistor LVS mismatch"
    )
    stage = f"{device}_{length}_{corner}"
    deck = (
        spectre.header(corner + ".scs")
        + f"""Vtest (x 0) vsource dc=1
Rtest (x 0) {device} l={measured_length}u w={w}u m=1
save Vtest:p
bias dc
"""
    )
    value = -1 / spectre.run(stage, deck, {"bias.dc": ["Vtest:p"]})["bias.dc"][0][0]
    target = (
        spec["resistors"][expected]["sheet"] * spec["corners"][corner]["r"] * length
    )
    require(abs(value / target - 1) < 1e-5, stage + " resistance")
    return value
