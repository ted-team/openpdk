"""Rectangle rules, distances in microns. Spacing uses the max-axis gap."""
from .spec import check

EPS = 1e-9


def passes(rule, layout):
    kind, layer, *args = rule
    shapes = layout[layer]
    bound = args[-1] - EPS
    if kind == "width":
        return all(min(c - a, d - b) >= bound for a, b, c, d in shapes)
    if kind == "spacing":
        return all(
            max(max(a[k], b[k]) - min(a[k + 2], b[k + 2]) for k in (0, 1)) >= bound
            for i, a in enumerate(shapes)
            for b in shapes[:i]
        )
    if kind == "enclosure":
        return all(
            any(min(x - a, y - b, c - u, d - v) >= bound for a, b, c, d in shapes)
            for x, y, u, v in layout[args[0]]
        )
    raise ValueError(kind)


def drc(spec, layout):
    bad = [k for k, r in spec["rules"].items() if not passes(r, layout)]
    check(not bad, "DRC " + ",".join(bad))


def boundaries(spec):
    results = {}
    for name, r in spec["rules"].items():
        kind, layer, *args = r
        for offset in (-0.0005, 0, 0.0005):
            x = args[-1] + offset
            if kind == "width":
                case = {layer: [(0, 0, x, x + 1)]}
            elif kind == "spacing":
                case = {layer: [(0, 0, 1, 1), (1 + x, 0, 2 + x, 1)]}
            else:
                case = {layer: [(-x, -x - 1, 2 + x, 2 + x)], args[0]: [(0, 0, 1, 1)]}
            check(passes(r, case) == (offset >= 0), name + " boundary")
        results[name] = ["below rejected", "equal accepted", "above accepted"]
    return results
