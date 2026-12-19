"""Flat, instance-keyed LVS and first-order RC on rectangular mini routing."""
from collections import defaultdict
import math
import re

from .spec import check

METALS = {"M1": (2.0, 0.5), "M2": (1.0, 0.3), "M3": (0.8, 0.25), "M4": (0.4, 0.2)}  # ohm/square, fF/um^2
VIAS = {"V1": ("M1", "M2"), "V2": ("M2", "M3"), "V3": ("M3", "M4")}
VIA_R = 1.0
PREFIX = "__opdk_"


def _um(x):
    check(math.isfinite(x), "non-finite geometry")
    return round(x, 9)


def _rect(raw):
    a, b, c, d = map(_um, raw)
    check(a < c and b < d, f"invalid rectangle {raw}")
    return (a, b, c, d)


def _tiles(rectangles):
    """Union by vertical slabs. Rejoin equivalent adjacent spans."""
    boxes = [_rect(r) for r in rectangles]
    cuts = sorted({x for a, _, c, _ in boxes for x in (a, c)})
    result = []
    previous = {}
    for a, c in zip(cuts, cuts[1:]):
        spans = []
        for b, d in sorted((b, d) for left, b, r, d in boxes if left <= a and c <= r):
            if spans and b <= spans[-1][1]:
                spans[-1] = (spans[-1][0], max(d, spans[-1][1]))
            else:
                spans.append((b, d))
        current = {}
        for b, d in spans:
            i = previous.get((b, d))
            if i is None:
                i = len(result)
                result.append((a, b, c, d))
            else:
                result[i] = (result[i][0], b, c, d)
            current[b, d] = i
        previous = current
    return result


class _Groups:
    def __init__(self):
        self.parents = {}

    def root(self, x):
        while x in self.parents:
            x = self.parents[x]
        return x

    def join(self, x, y):
        a, b = self.root(x), self.root(y)
        if a != b:
            self.parents[b] = a


def _overlap(r, s):
    return (max(r[0], s[0]), max(r[1], s[1]), min(r[2], s[2]), min(r[3], s[3]))


def _center(r):
    return ((r[0] + r[2]) / 2, (r[1] + r[3]) / 2)


def _area(r):
    return max(0, r[2] - r[0]) * max(0, r[3] - r[1])


class _Graph:
    def __init__(self, layout, devices, ports):
        self.tiles = [
            (metal, r) for metal in METALS for r in _tiles(layout.get(metal, []))
        ]
        self.devices = devices
        self.nets = _Groups()
        self.junctions = _Groups()
        self.taps = defaultdict(set)
        self.vias = []
        self.couplings = []
        self.centers = []
        for i, (layer, r) in enumerate(self.tiles):
            self.centers.append(self.tap(i, _center(r)))
            for j, (other, s) in enumerate(self.tiles[:i]):
                overlap = _overlap(r, s)
                a, b, c, d = overlap
                if layer != other:
                    if _area(overlap) > 0:
                        self.couplings.append((i, j, 0.1 * _area(overlap)))
                    continue
                if min(c - a, d - b) == 0 and max(c - a, d - b) > 0:
                    p = _center(overlap)
                    self.nets.join(i, j)
                    self.junctions.join(self.tap(i, p), self.tap(j, p))
                elif min(c - a, d - b) < 0 and max(c - a, d - b) > 0:
                    self.couplings.append(
                        (i, j, 0.05 * max(c - a, d - b) / -min(c - a, d - b))
                    )
        for vlayer, (bot_m, top_m) in VIAS.items():
            for raw in layout.get(vlayer, []):
                v = _rect(raw)
                ends = []
                for layer in (bot_m, top_m):
                    covered = sum(
                        _area(_overlap(r, v)) for metal, r in self.tiles if layer == metal
                    )
                    check(math.isclose(covered, _area(v)), f"open {vlayer} {v} on {layer}")
                    ends.append(self.locate((layer, *_center(v))))
                self.vias.append(ends)
                self.nets.join(ends[0][0], ends[1][0])
        self.ports = {}
        self.external = {}
        check(len(set(k.lower() for k in ports)) == len(ports), "duplicate SPICE port")
        for name, pos in ports.items():
            check(
                re.fullmatch("[a-zA-Z0-9_]+", name)
                and not name.lower().startswith(PREFIX),
                f"bad port {name}",
            )
            t = self.locate(pos)
            n = self.nets.root(t[0])
            check(n not in self.external, f"short {name} to {self.external.get(n)}")
            self.external[n] = name
            self.ports[name] = t
        self.pins = {
            ref: {pin: self.locate(point) for pin, point in row["pins"].items()}
            for ref, row in devices.items()
        }

    def tap(self, i, p):
        _, (a, b, c, d) = self.tiles[i]
        t = _um(p[0] if _um(c - a) >= _um(d - b) else p[1])
        self.taps[i].add(t)
        return (i, t)

    def locate(self, point):
        layer, x, y = point
        x, y = _um(x), _um(y)
        hits = [
            i
            for i, (metal, (a, b, c, d)) in enumerate(self.tiles)
            if layer == metal and a <= x <= c and b <= y <= d
        ]
        check(hits, f"open terminal {point}")
        check(
            len({self.nets.root(i) for i in hits}) == 1, f"ambiguous terminal {point}"
        )
        return self.tap(hits[0], (x, y))

    def bind(self, net):
        return {
            ref: dict(row, pins={k: net(t) for k, t in self.pins[ref].items()})
            for ref, row in self.devices.items()
        }

    def net(self, t):
        i = self.nets.root(t[0])
        return self.external.get(i, PREFIX + str(i))


class Netlist(dict):
    """Instance mapping retaining the external port set for open detection."""


def extract(layout, devices, ports):
    graph = _Graph(layout, devices, ports)
    result = Netlist(graph.bind(graph.net))
    result.ports = set(ports)
    return result


def compare(actual, reference, *, ports=None):
    """Preserve external labels and named terminals, permit internal net renaming."""
    check(actual.keys() == reference.keys(), "LVS instance mismatch")
    if ports is None:
        ports = getattr(actual, "ports", None)
    check(ports is not None, "LVS missing external ports, pass ports after JSON reload")
    used = {net for row in reference.values() for net in row["pins"].values()}
    check(set(ports) <= used, f"LVS extra port {set(ports)-used}")
    forward, reverse = {}, {}
    for ref, expected in reference.items():
        row = actual[ref]
        for field in ("model", "params"):
            check(row[field] == expected[field], f"LVS {ref} {field} mismatch")
        check(row["pins"].keys() == expected["pins"].keys(), f"LVS {ref} terminals")
        for pin, gold in expected["pins"].items():
            value = row["pins"][pin]
            key = f"{ref}.{pin} expected {gold} got {value}"
            check(forward.setdefault(gold, value) == value, "LVS open " + key)
            check(reverse.setdefault(value, gold) == gold, "LVS short " + key)
            if gold in ports:
                check(gold == value, "LVS open or wrong port " + key)
            if not value.startswith(PREFIX):
                check(gold == value, "LVS port " + key)
    return True


def pex(layout, devices, ports):
    g = _Graph(layout, devices, ports)
    names = {g.junctions.root(t): k for k, t in g.ports.items()}

    def node(t):
        return names.setdefault(g.junctions.root(t), PREFIX + "rc" + str(len(names)))

    lines = []
    totals = dict(r_ohm=0.0, cg_ff=0.0, cc_ff=0.0)

    def add(kind, a, b, value):
        if a == b:
            return
        totals[kind] += value
        letter, suffix = ("R", "") if kind == "r_ohm" else ("C", "f")
        lines.append(f"{letter}opdk{len(lines)} {a} {b} {value:.12g}{suffix}")

    for i, (layer, r) in enumerate(g.tiles):
        rs, cap = METALS[layer]
        width = min(r[2] - r[0], r[3] - r[1])
        taps = sorted(g.taps[i])
        for x, y in zip(taps, taps[1:]):
            add("r_ohm", node((i, x)), node((i, y)), rs * (y - x) / width)
        add("cg_ff", node(g.centers[i]), "0", cap * _area(r))
    for x, y in g.vias:
        add("r_ohm", node(x), node(y), VIA_R)
    for i, j, c in g.couplings:
        a, b = g.centers[i], g.centers[j]
        if g.net(a) != g.net(b):
            add("cc_ff", node(a), node(b), c)
    return dict(**totals, devices=g.bind(node), spice="\n".join(lines) + "\n")


def selftest():
    """Hand-computed test with a 4 um lower run, 6 um upper run and parallel victim."""
    layout = {
        "M1": [(0, 0, 5, 1), (0, 2, 5, 3)],
        "V1": [(4.4, 0.4, 4.6, 0.6)],
        "M2": [(4, 0, 5, 7)],
    }
    ports = {"in": ("M1", 0.5, 0.5), "victim": ("M1", 0.5, 2.5)}
    devices = {
        "R1": dict(
            model="rpoly",
            params={"w": 1, "l": 2},
            pins={"A": ("M2", 4.5, 6.5), "B": ports["victim"]},
        )
    }
    ref = {"R1": dict(devices["R1"], pins={"A": "in", "B": "victim"})}
    compare(extract(layout, devices, ports), ref)
    # Victim also includes a 2 um stub between its source and lumped capacitor.
    expected = {"r_ohm": 8 + 1 + 6 + 4, "cg_ff": 5 + 2.1, "cc_ff": 0.25 + 0.1}
    rc = pex(layout, devices, ports)
    for k, v in expected.items():
        check(math.isclose(rc[k], v), f"RC benchmark {k} {rc[k]} expected {v}")
    for fault, broken in [
        ("open", dict(layout, V1=[])),
        ("short", dict(layout, M1=layout["M1"] + [(0, 1, 1, 2)])),
    ]:
        try:
            compare(extract(broken, devices, ports), ref)
        except ValueError as e:
            check(fault in str(e), str(e))
        else:
            raise ValueError("undetected " + fault)
    return dict(**{k: rc[k] for k in expected}, lvs="PASS", detected=["open", "short"])
