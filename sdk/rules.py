"""Rectangle rules, distances in microns. Spacing uses Euclidean distance on merged unions."""
import math
from .spec import check

EPS = 1e-9
_CUT_LAYERS = frozenset({"CT", "V1", "V2", "V3"})


def _overlaps(a, b):
    return (
        min(a[2], b[2]) - max(a[0], b[0]) > EPS
        and min(a[3], b[3]) - max(a[1], b[1]) > EPS
    )


def _gap(a, b):
    dx = max(a[0], b[0]) - min(a[2], b[2])
    dy = max(a[1], b[1]) - min(a[3], b[3])
    return math.hypot(max(dx, 0.0), max(dy, 0.0))


def _dedup_coords(values):
    out = []
    for v in sorted(values):
        if not out or v - out[-1] > EPS:
            out.append(v)
    return out


def _dedup_rects(shapes):
    seen = set()
    out = []
    for a, b, c, d in shapes:
        key = (round(a, 7), round(b, 7), round(c, 7), round(d, 7))
        if key not in seen:
            seen.add(key)
            out.append((a, b, c, d))
    return out


def _merge_rects(shapes):
    """Return exact non-overlapping horizontal-strip decomposition of union(shapes)."""
    if len(shapes) <= 1:
        return list(shapes)
    ys = _dedup_coords(v for _, b, _, d in shapes for v in (b, d))
    slabs = []
    for y0, y1 in zip(ys, ys[1:]):
        if y1 - y0 <= EPS:
            continue
        spans = sorted((a, c) for a, b, c, d in shapes if b <= y0 + EPS and d >= y1 - EPS)
        if not spans:
            continue
        merged = []
        lo, hi = spans[0]
        for a, c in spans[1:]:
            if a <= hi + EPS:
                hi = max(hi, c)
            else:
                merged.append((lo, hi))
                lo, hi = a, c
        merged.append((lo, hi))
        slabs.append((y0, y1, merged))
    active = []
    result = []
    for y0, y1, spans in slabs:
        nxt = []
        used = [False] * len(spans)
        for rect in active:
            if abs(rect[3] - y0) <= EPS:
                match = next(
                    (
                        idx
                        for idx, (a, c) in enumerate(spans)
                        if not used[idx] and abs(rect[0] - a) <= EPS and abs(rect[2] - c) <= EPS
                    ),
                    None,
                )
                if match is not None:
                    used[match] = True
                    nxt.append((rect[0], rect[1], rect[2], y1))
                    continue
            result.append(rect)
        for idx, (a, c) in enumerate(spans):
            if not used[idx]:
                nxt.append((a, y0, c, y1))
        active = nxt
    result.extend(active)
    return result


def _point_in_union(x, y, shapes):
    return any(a <= x <= c and b <= y <= d for a, b, c, d in shapes)


def _covers_union(box, shapes):
    """Exact rectangle-union coverage check via vertical slab decomposition."""
    x0, y0, x1, y1 = box
    clipped = []
    for a, b, c, d in shapes:
        ca, cb, cc, cd = max(a, x0), max(b, y0), min(c, x1), min(d, y1)
        if cc - ca > EPS and cd - cb > EPS:
            clipped.append((ca, cb, cc, cd))
    if not clipped:
        return False
    xs = _dedup_coords([x0, x1] + [x for a, _, c, _ in clipped for x in (a, c)])
    covered = 0.0
    for a, c in zip(xs, xs[1:]):
        if c - a <= EPS:
            continue
        spans = sorted((b, d) for l, b, r, d in clipped if l <= a + EPS and r >= c - EPS)
        if not spans:
            return False
        lo, hi = spans[0]
        height = 0.0
        for b, d in spans[1:]:
            if b <= hi + EPS:
                hi = max(hi, d)
            else:
                height += hi - lo
                lo, hi = b, d
        height += hi - lo
        covered += (c - a) * height
    return abs(covered - (x1 - x0) * (y1 - y0)) <= 1e-7 * max(1.0, (x1 - x0) * (y1 - y0))


def _spacing(shapes, bound, merge):
    # A shared edge or overlap joins routing metal/wells. Cuts remain distinct (exact duplicates merge).
    if not merge:
        shapes = _dedup_rects(shapes)
    parent = list(range(len(shapes)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    close = []
    for i, a in enumerate(shapes):
        for j, b in enumerate(shapes[:i]):
            dx = max(a[0], b[0]) - min(a[2], b[2])
            dy = max(a[1], b[1]) - min(a[3], b[3])
            if math.hypot(max(dx, 0.0), max(dy, 0.0)) >= bound:
                continue
            if not merge:
                return False
            if max(dx, dy) <= EPS and min(dx, dy) < -EPS:
                parent[root(i)] = root(j)
            else:
                close.append((i, j))
    return all(root(i) == root(j) for i, j in close)


def _min_width_ok(shapes, bound):
    """Exact orthogonal minimum-width check across a union of rectangles."""
    if not shapes:
        return True
    if len(shapes) == 1:
        a, b, c, d = shapes[0]
        return min(c - a, d - b) >= bound
    xs = _dedup_coords(v for a, _, c, _ in shapes for v in (a, c))
    ys = _dedup_coords(v for _, b, _, d in shapes for v in (b, d))
    nx, ny = len(xs) - 1, len(ys) - 1
    occ = [[False] * ny for _ in range(nx)]
    for a, b, c, d in shapes:
        for i in range(nx):
            if a <= xs[i] + EPS and c >= xs[i + 1] - EPS:
                for j in range(ny):
                    if b <= ys[j] + EPS and d >= ys[j + 1] - EPS:
                        occ[i][j] = True
    for j in range(ny):
        i = 0
        while i < nx:
            if not occ[i][j]:
                i += 1
                continue
            start = i
            while i < nx and occ[i][j]:
                i += 1
            if xs[i] - xs[start] < bound:
                return False
    for i in range(nx):
        j = 0
        while j < ny:
            if not occ[i][j]:
                j += 1
                continue
            start = j
            while j < ny and occ[i][j]:
                j += 1
            if ys[j] - ys[start] < bound:
                return False
    return True


def _extension_ok(outer_shapes, inner_shapes, bound):
    """Exact merged-union extension check including zero-extension coincident edges."""
    outer_m = _merge_rects(outer_shapes)
    inner_m = _merge_rects(inner_shapes)
    gates = [
        (max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3]))
        for a in outer_m
        for b in inner_m
        if _overlaps(a, b)
    ]
    if not gates:
        return True
    gate_m = _merge_rects(gates)
    all_rects = (*gate_m, *outer_m, *inner_m)
    probe = min(1e-5, max(bound / 10.0, 1e-6))

    def in_outer_only(x, y):
        return _point_in_union(x, y, outer_m) and not _point_in_union(x, y, inner_m)

    for gx0, gy0, gx1, gy1 in gate_m:
        # Horizontal edges (bottom: dir=-1, top: dir=+1)
        for coord, d in ((gy0, -1.0), (gy1, 1.0)):
            cuts = _dedup_coords(
                [gx0, gx1]
                + [
                    x
                    for r in all_rects
                    if r[1] <= coord + EPS and r[3] >= coord - EPS
                    for x in (r[0], r[2])
                    if gx0 + EPS < x < gx1 - EPS
                ]
            )
            coinc_segs = []
            for s0, s1 in zip(cuts, cuts[1:]):
                if s1 - s0 <= EPS:
                    continue
                mx = 0.5 * (s0 + s1)
                py = coord + d * probe
                if _point_in_union(mx, py, gate_m):
                    continue
                in_o = _point_in_union(mx, py, outer_m)
                in_i = _point_in_union(mx, py, inner_m)
                if in_o and not in_i:
                    box = (s0, coord, s1, coord + bound) if d > 0 else (s0, coord - bound, s1, coord)
                    if not _covers_union(box, outer_m):
                        return False
                elif not in_o and not in_i:
                    if coinc_segs and abs(coinc_segs[-1][1] - s0) <= EPS:
                        coinc_segs[-1] = (coinc_segs[-1][0], s1)
                    else:
                        coinc_segs.append((s0, s1))
            iy = coord - d * probe
            for c0, c1 in coinc_segs:
                if not (in_outer_only(c0 - probe, iy) or in_outer_only(c1 + probe, iy)):
                    return False

        # Vertical edges (left: dir=-1, right: dir=+1)
        for coord, d in ((gx0, -1.0), (gx1, 1.0)):
            cuts = _dedup_coords(
                [gy0, gy1]
                + [
                    y
                    for r in all_rects
                    if r[0] <= coord + EPS and r[2] >= coord - EPS
                    for y in (r[1], r[3])
                    if gy0 + EPS < y < gy1 - EPS
                ]
            )
            coinc_segs = []
            for s0, s1 in zip(cuts, cuts[1:]):
                if s1 - s0 <= EPS:
                    continue
                my = 0.5 * (s0 + s1)
                px = coord + d * probe
                if _point_in_union(px, my, gate_m):
                    continue
                in_o = _point_in_union(px, my, outer_m)
                in_i = _point_in_union(px, my, inner_m)
                if in_o and not in_i:
                    box = (coord, s0, coord + bound, s1) if d > 0 else (coord - bound, s0, coord, s1)
                    if not _covers_union(box, outer_m):
                        return False
                elif not in_o and not in_i:
                    if coinc_segs and abs(coinc_segs[-1][1] - s0) <= EPS:
                        coinc_segs[-1] = (coinc_segs[-1][0], s1)
                    else:
                        coinc_segs.append((s0, s1))
            ix = coord - d * probe
            for c0, c1 in coinc_segs:
                if not (in_outer_only(ix, c0 - probe) or in_outer_only(ix, c1 + probe)):
                    return False
    return True


def passes(rule, layout, *, routes=()):
    kind, layer, *args = rule
    shapes = layout.get(layer, [])
    if kind == "disjoint":
        other = layout.get(args[0], [])
        if any(_overlaps(a, b) for a in shapes for b in other):
            return False
        if {layer, args[0]} == {"NP", "PP"}:
            lvt = layout.get("LVT", [])
            hvt = layout.get("HVT", [])
            if any(_overlaps(a, b) for a in lvt for b in hvt):
                return False
        return True
    bound = args[-1] - EPS
    if kind == "width":
        if layer in (*routes, "NW", "DNW", "NP", "PP", "PO", "OD"):
            return _min_width_ok(shapes, bound)
        return all(min(c - a, d - b) >= bound for a, b, c, d in shapes)
    if kind == "exact_width":
        target = args[-1]
        merged = _merge_rects(shapes)
        return all(
            abs((c - a) - target) <= 1e-7 and abs((d - b) - target) <= 1e-7
            for a, b, c, d in merged
        )
    if kind == "spacing":
        merge = layer in (*routes, "NW", "DNW", "NP", "PP", "PO", "OD")
        return _spacing(shapes, bound, merge)
    if kind == "spacing2":
        other_layer = args[0]
        other = layout.get(other_layer, [])
        shapes_m = _dedup_rects(shapes) if layer in _CUT_LAYERS else _merge_rects(shapes)
        other_m = _dedup_rects(other) if other_layer in _CUT_LAYERS else _merge_rects(other)
        # Contextual filtering matching real foundry DRC & Calibre SVRF:
        # PO.S.CT checks CT on OD (rejecting CT on gate); NW.S.OD checks OD outside NW.
        if layer == "PO" and other_layer == "CT":
            od_m = _merge_rects(layout.get("OD", []))
            for b in other_m:
                on_po = any(_overlaps(p, b) for p in shapes_m)
                on_od = any(_overlaps(o, b) for o in od_m)
                if on_po and on_od:
                    return False
                if on_po:
                    continue
                for a in shapes_m:
                    if _gap(a, b) < bound:
                        return False
            return True
        for a in shapes_m:
            for b in other_m:
                if _overlaps(a, b):
                    continue
                if layer == "NW" and other_layer == "OD":
                    if any(_overlaps(nw, b) for nw in shapes_m):
                        continue
                if _gap(a, b) < bound:
                    return False
        return True
    if kind == "enclosure":
        inner_layer = args[0]
        inner_raw = layout.get(inner_layer, [])
        inner = _dedup_rects(inner_raw) if inner_layer in _CUT_LAYERS else _merge_rects(inner_raw)
        outer_m = _merge_rects(shapes)
        contextual = (inner_layer == "CT" and layer in ("OD", "PO")) or (
            inner_layer == "OD" and layer in ("NW", "NP", "PP")
        )
        po_m = _merge_rects(layout.get("PO", [])) if (layer == "OD" and inner_layer == "CT") else ()
        pp_m = _merge_rects(layout.get("PP", [])) if (layer == "NP" and inner_layer == "OD") else ()
        for x, y, u, v in inner:
            box = (x, y, u, v)
            if contextual and not any(_overlaps(s, box) for s in outer_m):
                if layer == "OD" and inner_layer == "CT":
                    if not any(_overlaps(p, box) for p in po_m):
                        return False
                elif layer == "NP" and inner_layer == "OD":
                    if not any(_overlaps(p, box) for p in pp_m):
                        return False
                continue
            grown = (x - bound, y - bound, u + bound, v + bound)
            if not _covers_union(grown, outer_m):
                return False
        return True
    if kind == "extension":
        inner_layer = args[0]
        return _extension_ok(shapes, layout.get(inner_layer, []), bound)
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
        if kind == "disjoint":
            check(not passes(r, {layer: [(0, 0, 1, 1)], args[0]: [(0.5, 0, 1.5, 1)]}), f"{name} overlap")
            check(passes(r, {layer: [(0, 0, 1, 1)], args[0]: [(1.0, 0, 2.0, 1)]}), f"{name} abut")
            check(passes(r, {layer: [(0, 0, 1, 1)], args[0]: [(1.5, 0, 2.5, 1)]}), f"{name} separate")
            results[name] = ["overlap rejected", "abut accepted", "separate accepted"]
            continue
        step = grid if grid and grid < args[-1] else 0.0005
        for offset in (-step, 0, step):
            x = args[-1] + offset
            if kind == "width":
                case = {layer: [(0, 0, x, x + 1)]}
                expected = offset >= 0
            elif kind == "exact_width":
                case = {layer: [(0, 0, x, x)]}
                expected = offset == 0
            elif kind == "spacing":
                case = {layer: [(0, 0, 1, 1), (1 + x, 0, 2 + x, 1)]}
                expected = offset >= 0
            elif kind == "spacing2":
                case = {layer: [(0, 0, 1, 1)], args[0]: [(1 + x, 0, 2 + x, 1)]}
                expected = offset >= 0
            elif kind == "extension":
                case = {layer: [(0.5, -x, 1.5, 1 + x)], args[0]: [(0, 0, 2, 1)]}
                expected = offset >= 0
            else:  # enclosure
                case = {layer: [(-x, -x - 1, 2 + x, 2 + x)], args[0]: [(0, 0, 1, 1)]}
                expected = offset >= 0
            ok = passes(r, case, routes=tech.get("routes", ()))
            check(ok == expected, f"{name} boundary {x:g}")
        results[name] = (
            ["below rejected", "equal accepted", "above rejected"]
            if kind == "exact_width"
            else ["below rejected", "equal accepted", "above accepted"]
        )
    return results
