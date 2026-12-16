"""Rectangle rules, distances in microns. Spacing uses the max-axis gap."""
from .spec import check

EPS = 1e-9


def _spacing(shapes, bound, merge):
    # A shared edge or overlap joins routing metal. Cuts remain distinct.
    parent = list(range(len(shapes)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    close = []
    for i, a in enumerate(shapes):
        for j, b in enumerate(shapes[:i]):
            dx, dy = (max(a[k], b[k]) - min(a[k + 2], b[k + 2]) for k in (0, 1))
            if max(dx, dy) >= bound:
                continue
            if not merge:
                return False
            if max(dx, dy) <= EPS and min(dx, dy) < -EPS:
                parent[root(i)] = root(j)
            else:
                close.append((i, j))
    # A later rectangle may bridge two earlier ones.
    return all(root(i) == root(j) for i, j in close)


def passes(rule, layout, *, routes=()):
    kind, layer, *args = rule
    shapes = layout[layer]
    bound = args[-1] - EPS
    if kind == "width":
        return all(min(c - a, d - b) >= bound for a, b, c, d in shapes)
    if kind == "spacing":
        return _spacing(shapes, bound, layer in routes)
    if kind == "enclosure":
        return all(
            any(min(x - a, y - b, c - u, d - v) >= bound for a, b, c, d in shapes)
            for x, y, u, v in layout[args[0]]
        )
    raise ValueError(kind)


def drc(spec, layout):
    tech = spec.get("technology", {})
    if tech:
        grid = tech["grid_um"]
        for layer, shapes in layout.items():
            for rect in shapes:
                for coord in rect:
                    check(
                        abs(coord - round(coord / grid) * grid) < EPS,
                        f"DRC off-grid {layer} {rect} coordinate {coord:g} grid {grid:g}",
                    )
    bad = [
        k
        for k, r in spec["rules"].items()
        if not passes(r, layout, routes=tech.get("routes", ()))
    ]
    check(not bad, "DRC " + ",".join(bad))


def boundaries(spec):
    results = {}
    tech = spec.get("technology", {})
    grid = tech.get("grid_um")
    for name, r in spec["rules"].items():
        kind, layer, *args = r
        # Retain numerical probes for pre-technology requests. A zero gap
        # between metal rectangles would join them instead of testing spacing.
        step = grid if grid and grid < args[-1] else 0.0005
        for offset in (-step, 0, step):
            x = args[-1] + offset
            if kind == "width":
                case = {layer: [(0, 0, x, x + 1)]}
            elif kind == "spacing":
                case = {layer: [(0, 0, 1, 1), (1 + x, 0, 2 + x, 1)]}
            else:
                case = {layer: [(-x, -x - 1, 2 + x, 2 + x)], args[0]: [(0, 0, 1, 1)]}
            ok = passes(r, case, routes=tech.get("routes", ()))
            check(ok == (offset >= 0), f"{name} boundary {x:g}")
        results[name] = ["below rejected", "equal accepted", "above accepted"]
    return results
