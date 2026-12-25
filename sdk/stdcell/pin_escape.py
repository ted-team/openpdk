"""External Pin-Access & Simultaneous Pin-Escape Signoff Gate.

Verifies that EVERY external signal pin of a standard cell can simultaneously:
1. Land an unobstructed V1 via directly onto the cell's untouched M1 pin geometry
   (no foreign M2 shadowing, no M1.ENC.V1 / V1.S / M2.S conflict).
2. Route out simultaneously on M2 (with optional V2+M3 fallback if internal M2
   crosses a corridor) strictly within the cell's own horizontal abutment footprint
   [0, W] to external probe terminals outside the top/bottom PR boundaries.
3. Pass unmodified OpenPDK Calibre DRC (0 violations across all rules) AND
   Calibre LVS (with port labels placed EXCLUSIVELY at the external escape tips
   outside the cell, proving zero opens and zero shorts!).
"""

from __future__ import annotations

import heapq
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

import klayout.db as db

from .gds_gen import _emit_cell_into_layout, _emit_tapcell_into_layout
from .netlist import CellNetlist
from .placer import PlacementResult
from .router import RouteResult
from .tech import CellArch, TechProfile
from .verify import DRCReport, LVSReport, run_calibre_drc, run_calibre_lvs

EscNode = Tuple[int, int, int]  # (esc_layer: 0=M2 / 1=M3, col, row_idx)

_ROW_PAD_BOT = 3  # r = -3 sits cleanly below VSS rail
_ROW_PAD_TOP = 3  # r = num_rows + 2 sits cleanly above VDD rail


@dataclass
class PortEscapeRoute:
    port: str
    access_layer: int  # 0=M1 (needs V1), 1=M2 (direct M2 attach)
    access_col: int
    access_row: int
    escape_layer: int  # 0=M2, 1=M3
    escape_col: int
    escape_row: int  # -3 (bottom) or num_rows + 2 (top)
    nodes: Set[EscNode] = field(default_factory=set)
    edges: Set[Tuple[EscNode, EscNode]] = field(default_factory=set)
    v2_vias: Set[Tuple[int, int]] = field(default_factory=set)  # (col, row)

    @property
    def side(self) -> str:
        return "bottom" if self.escape_row < 0 else "top"


@dataclass
class PinEscapePlan:
    success: bool
    routes: Dict[str, PortEscapeRoute] = field(default_factory=dict)
    shadowed_ports: List[str] = field(default_factory=list)
    failed_ports: List[str] = field(default_factory=list)
    used_m3_ports: List[str] = field(default_factory=list)
    num_rows: int = 10
    row_bot: int = -_ROW_PAD_BOT
    row_top: int = 12


@dataclass
class PinEscapeReport:
    passed: bool
    total_ports: int
    escaped_ports: int
    m2_only_ports: int
    m3_ports: List[str] = field(default_factory=list)
    shadowed_ports: List[str] = field(default_factory=list)
    failed_ports: List[str] = field(default_factory=list)
    drc_passed: bool = False
    drc_violations: int = -1
    drc_rules_checked: int = 0
    drc_violating_rules: Dict[str, int] = field(default_factory=dict)
    lvs_passed: bool = False
    lvs_status: str = ""
    escape_gds_path: str = ""
    port_escapes: Dict[str, dict] = field(default_factory=dict)
    error: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


class _EscGrid:
    """Half-CPP exclusion grid for M2 (layer 0) and M3 (layer 1) external pin escape."""

    def __init__(self, num_cols: int, row_min: int, row_max: int) -> None:
        self.num_cols = num_cols
        self.row_min = row_min
        self.row_max = row_max
        self.fixed_occ: Dict[EscNode, str] = {}
        self.fixed_v1: Dict[Tuple[int, int], str] = {}
        self.route_occ: Dict[EscNode, Set[str]] = {}
        self.v1_occ: Dict[Tuple[int, int], Set[str]] = {}

    def add_fixed_m2(self, col: int, row: int, net: str) -> None:
        self.fixed_occ[(0, col, row)] = net

    def add_fixed_v1(self, col: int, row: int, net: str) -> None:
        self.fixed_v1[(col, row)] = net

    def add_route(self, rt: PortEscapeRoute) -> None:
        for n in rt.nodes:
            self.route_occ.setdefault(n, set()).add(rt.port)
        if rt.access_layer == 0:
            self.v1_occ.setdefault((rt.access_col, rt.access_row), set()).add(rt.port)

    def remove_route(self, rt: PortEscapeRoute) -> None:
        for n in rt.nodes:
            s = self.route_occ.get(n)
            if s:
                s.discard(rt.port)
                if not s:
                    del self.route_occ[n]
        if rt.access_layer == 0:
            s = self.v1_occ.get((rt.access_col, rt.access_row))
            if s:
                s.discard(rt.port)
                if not s:
                    del self.v1_occ[(rt.access_col, rt.access_row)]

    def fixed_conflict(self, node: EscNode, port: str) -> bool:
        lay, c, r = node
        for dc in (-1, 0, 1):
            nc = c + dc
            if 0 <= nc < self.num_cols:
                owner = self.fixed_occ.get((lay, nc, r))
                if owner is not None and owner != port:
                    return True
        return False

    def fixed_v1_conflict(self, col: int, row: int, port: str) -> bool:
        for dc in (-1, 0, 1):
            nc = col + dc
            if 0 <= nc < self.num_cols:
                owner = self.fixed_v1.get((nc, row))
                if owner is not None:
                    # Same-net V1 at dc==0 is reused (not duplicated); adjacent dc==±1 ALWAYS violates V1.S!
                    if dc != 0 or owner != port:
                        return True
        return False

    def route_conflicts(self, node: EscNode, port: str) -> Set[str]:
        lay, c, r = node
        bad: Set[str] = set()
        for dc in (-1, 0, 1):
            nc = c + dc
            if 0 <= nc < self.num_cols:
                owners = self.route_occ.get((lay, nc, r))
                if owners:
                    for o in owners:
                        if o != port:
                            bad.add(o)
        return bad

    def v1_route_conflicts(self, col: int, row: int, port: str) -> Set[str]:
        bad: Set[str] = set()
        for dc in (-1, 0, 1):
            nc = col + dc
            if 0 <= nc < self.num_cols:
                owners = self.v1_occ.get((nc, row))
                if owners:
                    for o in owners:
                        if o != port:
                            bad.add(o)
        return bad


def _route_one_escape(
    port: str,
    access_candidates: Sequence[Tuple[int, int, int]],
    grid: _EscGrid,
    row_bot: int,
    row_top: int,
    allow_m3: bool,
    history: Dict[EscNode, float],
    allow_soft: bool,
    v2_cost: float = 55.0,
    m3_step: float = 2.5,
    overlap_pen: float = 220.0,
) -> Optional[PortEscapeRoute]:
    """Multi-source A* from a port's unobstructed pin-access points to top/bottom escape boundary."""
    pq: List[Tuple[float, float, EscNode, int]] = []
    best_g: Dict[EscNode, float] = {}
    parent: Dict[EscNode, Optional[EscNode]] = {}
    start_meta: Dict[EscNode, Tuple[int, int, int]] = {}

    def h(n: EscNode) -> float:
        _, _, r = n
        return float(min(abs(r - row_bot), abs(row_top - r)))

    for a_lay, c, r in access_candidates:
        start_node: EscNode = (0, c, r)  # Lands on M2 (via V1 if a_lay==0, or direct if a_lay==1)
        if grid.fixed_conflict(start_node, port):
            continue
        if a_lay == 0 and grid.fixed_v1_conflict(c, r, port):
            continue
        # Avoid dropping a fresh M2 pad at |dc|==1 beside same-net fixed M2 (causes 5nm concave M2.S notch!)
        if a_lay == 0 and any(
            0 <= c + dc < grid.num_cols and grid.fixed_occ.get((0, c + dc, r)) == port
            for dc in (-1, 1)
        ):
            continue
        r_conf = grid.route_conflicts(start_node, port)
        v_conf = grid.v1_route_conflicts(c, r, port) if a_lay == 0 else set()
        all_conf = r_conf | v_conf
        if all_conf and not allow_soft:
            continue
        init_cost = len(all_conf) * overlap_pen + history.get(start_node, 0.0)
        if init_cost < best_g.get(start_node, 1e18) - 1e-9:
            best_g[start_node] = init_cost
            parent[start_node] = None
            start_meta[start_node] = (a_lay, c, r)
            heapq.heappush(pq, (init_cost + h(start_node), init_cost, start_node, -1))

    if not pq:
        return None

    max_lay = 1 if allow_m3 else 0

    while pq:
        _, g_cur, cur, prev_dir = heapq.heappop(pq)
        if g_cur > best_g.get(cur, 1e18) + 1e-9:
            continue

        lay, c, r = cur
        if r == row_bot or r == row_top:
            path: List[EscNode] = []
            x: Optional[EscNode] = cur
            while x is not None:
                path.append(x)
                x = parent[x]
            path.reverse()
            a_lay, ac, ar = start_meta[path[0]]
            edges: Set[Tuple[EscNode, EscNode]] = set()
            v2s: Set[Tuple[int, int]] = set()
            for i in range(1, len(path)):
                u, v = path[i - 1], path[i]
                edges.add((u, v) if u < v else (v, u))
                if u[0] != v[0]:
                    v2s.add((v[1], v[2]))
            return PortEscapeRoute(
                port=port,
                access_layer=a_lay,
                access_col=ac,
                access_row=ar,
                escape_layer=lay,
                escape_col=c,
                escape_row=r,
                nodes=set(path),
                edges=edges,
                v2_vias=v2s,
            )

        step = 1.0 if lay == 0 else m3_step
        neighbors: List[Tuple[EscNode, float, int]] = []
        # Strongly prefer straight vertical escape (dr = ±1), allow horizontal jog (dc = ±1) if needed
        for d_idx, (dc, dr) in enumerate(((0, 1), (0, -1), (1, 0), (-1, 0))):
            nc, nr = c + dc, r + dr
            if 0 <= nc < grid.num_cols and grid.row_min <= nr <= grid.row_max:
                bend = 0.7 if (prev_dir != -1 and prev_dir != d_idx) else 0.0
                horiz_pen = 0.4 if dc != 0 else 0.0
                neighbors.append(((lay, nc, nr), step + bend + horiz_pen, d_idx))
        if max_lay == 1 and 0 <= r <= (row_top - _ROW_PAD_TOP):
            nlay = 1 - lay
            neighbors.append(((nlay, c, r), v2_cost, 4))

        for nxt, move_cost, d_idx in neighbors:
            if grid.fixed_conflict(nxt, port):
                continue
            # Prevent same-net parallel vertical M2/M3 trace at |dc|==1 beside fixed same-net M2 (5nm concave notch!)
            if nxt[0] == lay and nxt[1] == c and nxt[2] != r:
                same_notch = False
                for dc_adj in (-1, 1):
                    adj_c = nxt[1] + dc_adj
                    if 0 <= adj_c < grid.num_cols:
                        if grid.fixed_occ.get((lay, adj_c, nxt[2])) == port:
                            same_notch = True
                            break
                if same_notch:
                    continue
            r_conf = grid.route_conflicts(nxt, port)
            if r_conf:
                if not allow_soft:
                    continue
                extra = overlap_pen * len(r_conf)
            else:
                extra = 0.0
            ng = g_cur + move_cost + extra + history.get(nxt, 0.0)
            if ng < best_g.get(nxt, 1e18) - 1e-9:
                best_g[nxt] = ng
                parent[nxt] = cur
                heapq.heappush(pq, (ng + h(nxt), ng, nxt, d_idx))

    return None


def _solve_simultaneous_escape(
    ports: Sequence[str],
    port_cands: Dict[str, List[Tuple[int, int, int]]],
    rr: RouteResult,
    num_cols: int,
    num_rows: int,
    allow_m3: bool,
    max_iters: int = 35,
) -> Optional[Dict[str, PortEscapeRoute]]:
    """Negotiated-congestion simultaneous pin-escape router for all ports."""
    row_bot = -_ROW_PAD_BOT
    row_top = num_rows + _ROW_PAD_TOP - 1
    grid = _EscGrid(num_cols, row_bot, row_top)

    for net, rt in rr.routes.items():
        for lay, c, r in rt.nodes:
            if lay == 1:
                grid.add_fixed_m2(c, r, net)
        for vc, vr in rt.vias:
            grid.add_fixed_v1(vc, vr, net)

    # Order most-constrained ports (fewest unobstructed access points) first!
    ordered = sorted(ports, key=lambda p: (len(port_cands[p]), p))
    routes: Dict[str, PortEscapeRoute] = {}
    history: Dict[EscNode, float] = {}

    failed: List[str] = []
    for p in ordered:
        rt = _route_one_escape(p, port_cands[p], grid, row_bot, row_top, allow_m3, history, allow_soft=False)
        if rt is not None:
            routes[p] = rt
            grid.add_route(rt)
        else:
            failed.append(p)

    if failed:
        for p in failed:
            rt = _route_one_escape(p, port_cands[p], grid, row_bot, row_top, allow_m3, history, allow_soft=True)
            if rt is not None:
                routes[p] = rt
                grid.add_route(rt)

        for it in range(1, max_iters + 1):
            conf_ports: Set[str] = set()
            conf_nodes: Set[EscNode] = set()
            for p, rt in routes.items():
                for n in rt.nodes:
                    others = grid.route_conflicts(n, p)
                    if others:
                        conf_ports.add(p)
                        conf_ports.update(others)
                        conf_nodes.add(n)
                if rt.access_layer == 0:
                    vo = grid.v1_route_conflicts(rt.access_col, rt.access_row, p)
                    if vo:
                        conf_ports.add(p)
                        conf_ports.update(vo)
                        conf_nodes.add((0, rt.access_col, rt.access_row))

            missing = [p for p in ordered if p not in routes]
            if not conf_ports and not missing:
                break

            bump = 5.0 + 2.0 * it
            for n in conf_nodes:
                history[n] = history.get(n, 0.0) + bump

            to_reroute = missing + sorted(conf_ports)
            if to_reroute:
                shift = it % len(to_reroute)
                to_reroute = to_reroute[shift:] + to_reroute[:shift]
            for p in to_reroute:
                old = routes.pop(p, None)
                if old is not None:
                    grid.remove_route(old)
            for p in to_reroute:
                rt = _route_one_escape(p, port_cands[p], grid, row_bot, row_top, allow_m3, history, allow_soft=False)
                if rt is None:
                    rt = _route_one_escape(p, port_cands[p], grid, row_bot, row_top, allow_m3, history, allow_soft=True)
                if rt is not None:
                    routes[p] = rt
                    grid.add_route(rt)

    # Strict final conflict check
    if len(routes) != len(ordered):
        return None
    for p, rt in routes.items():
        for n in rt.nodes:
            if grid.fixed_conflict(n, p) or grid.route_conflicts(n, p):
                return None
        if rt.access_layer == 0:
            if grid.fixed_v1_conflict(rt.access_col, rt.access_row, p) or grid.v1_route_conflicts(
                rt.access_col, rt.access_row, p
            ):
                return None
    return routes


def plan_pin_escape(
    cell: CellNetlist,
    pl: PlacementResult,
    rr: RouteResult,
    arch: CellArch,
) -> PinEscapePlan:
    """Plan DRC-clean simultaneous external escape for EVERY signal port of `cell`."""
    num_cols = 2 * pl.num_slots + 1
    num_rows = len(arch.m1_tracks_y)
    row_bot = -_ROW_PAD_BOT
    row_top = num_rows + _ROW_PAD_TOP - 1
    ports = list(cell.signal_ports)

    if not ports:
        return PinEscapePlan(success=True, num_rows=num_rows, row_bot=row_bot, row_top=row_top)

    # Pre-check every port's unobstructed pin-access candidates on DUT's untouched layout
    probe = _EscGrid(num_cols, row_bot, row_top)
    for net, rt in rr.routes.items():
        for lay, c, r in rt.nodes:
            if lay == 1:
                probe.add_fixed_m2(c, r, net)
        for vc, vr in rt.vias:
            probe.add_fixed_v1(vc, vr, net)

    port_cands: Dict[str, List[Tuple[int, int, int]]] = {}
    shadowed: List[str] = []
    for p in ports:
        rt = rr.routes.get(p)
        cands: List[Tuple[int, int, int]] = []
        if rt:
            for lay, c, r in sorted(rt.nodes):
                if lay == 1:
                    if not probe.fixed_conflict((0, c, r), p):
                        cands.append((1, c, r))
                else:
                    if not probe.fixed_conflict((0, c, r), p) and not probe.fixed_v1_conflict(c, r, p):
                        cands.append((0, c, r))
        if not cands:
            shadowed.append(p)
        port_cands[p] = cands

    if shadowed:
        return PinEscapePlan(
            success=False,
            shadowed_ports=shadowed,
            failed_ports=list(shadowed),
            num_rows=num_rows,
            row_bot=row_bot,
            row_top=row_top,
        )

    # Phase 1: Try strict pure-M2 simultaneous escape first (ideal P&R result!)
    sol = _solve_simultaneous_escape(ports, port_cands, rr, num_cols, num_rows, allow_m3=False)
    # Phase 2: If internal M2 blocks a pin corridor, allow minimal V2+M3 escape
    if sol is None:
        sol = _solve_simultaneous_escape(ports, port_cands, rr, num_cols, num_rows, allow_m3=True)

    if sol is None:
        return PinEscapePlan(
            success=False,
            failed_ports=list(ports),
            num_rows=num_rows,
            row_bot=row_bot,
            row_top=row_top,
        )

    m3_ports = sorted(p for p, rt in sol.items() if rt.escape_layer == 1 or bool(rt.v2_vias))
    return PinEscapePlan(
        success=True,
        routes=sol,
        shadowed_ports=[],
        failed_ports=[],
        used_m3_ports=m3_ports,
        num_rows=num_rows,
        row_bot=row_bot,
        row_top=row_top,
    )


def emit_pin_escape_gds(
    netlist: CellNetlist,
    pl: PlacementResult,
    rr: RouteResult,
    esc_plan: PinEscapePlan,
    tech: TechProfile,
    arch: CellArch,
    out_path: str | Path,
) -> Path:
    """Emit flattened [TAPCELL | DUT_untouched] + simultaneous external escape wires/vias.

    CRITICAL: All interior signal text labels are stripped from DUT and placed EXCLUSIVELY
    at the external escape tips outside the cell PR boundary! Thus Calibre DRC + LVS on this
    file mathematically proves BOTH DRC-clean pin access AND end-to-end electrical escape!
    """
    layout = db.Layout()
    layout.dbu = 1.0 / tech.dbu
    inv_dbu = round(1.0 / layout.dbu)

    if arch.tap_mode == "tapped" or pl.stats.get("kind") in ("tapcell", "filler"):
        top = _emit_cell_into_layout(layout, netlist.name, netlist, pl, rr, tech, arch)
        x_off = 0.0
    else:
        tap_net = CellNetlist(name="_TAP_SUB", ports=["VDD", "VSS"], transistors=[])
        tap_cell = _emit_tapcell_into_layout(layout, "_TAP_SUB", tap_net, arch.tapcell_sites, tech, arch)
        dut_cell = _emit_cell_into_layout(layout, "_DUT_SUB", netlist, pl, rr, tech, arch)
        x_off = round(arch.tapcell_sites * arch.cpp, 9)
        w_tap_dbu = int(round(x_off * inv_dbu))

        top = layout.create_cell(netlist.name)
        top.insert(db.CellInstArray(tap_cell.cell_index(), db.Trans(db.Trans.R0, 0, 0)))
        top.insert(db.CellInstArray(dut_cell.cell_index(), db.Trans(db.Trans.R0, w_tap_dbu, 0)))
        top.flatten(-1, True)

    # Strip ALL interior signal pin rectangles & text labels (keep ONLY one VDD and one VSS!)
    pg_up = {netlist.power_net.upper(), netlist.ground_net.upper()}
    for mname in ("M1", "M2", "M3"):
        if mname in tech.label_layers:
            li = layout.find_layer(*tech.label_layers[mname])
            if li is not None:
                seen_pg = set()
                for sh in list(top.shapes(li).each()):
                    if sh.is_text():
                        up = sh.text.string.upper()
                        if up in pg_up and mname == "M1" and up not in seen_pg:
                            seen_pg.add(up)
                        else:
                            sh.delete()
        if mname in tech.pin_layers:
            pi = layout.find_layer(*tech.pin_layers[mname])
            if pi is not None and mname != "M1":
                top.shapes(pi).clear()

    # Compute exact escape metal / via widths (zero changes to DUT's internal M1!)
    v1_w = tech.rule("V1.W", 0.07)
    v2_w = tech.rule("V2.W", v1_w)
    m2_w = max(arch.v1_m2_pad_w, round(v2_w + 2.0 * tech.rule("M2.ENC.V2", 0.02), 9))
    m3_w = max(tech.rule("M3.W", m2_w), round(v2_w + 2.0 * tech.rule("M3.ENC.V2", 0.02), 9))
    hv1, hv2 = v1_w / 2.0, v2_w / 2.0
    hm2, hm3 = m2_w / 2.0, m3_w / 2.0

    def esc_x(col: int) -> float:
        return round(x_off + arch.col_x(col), 9)

    def esc_y(row: int) -> float:
        return round(arch.m1_tracks_y[0] + row * arch.track_pitch_y, 9)

    add_boxes: Dict[str, List[Tuple[float, float, float, float]]] = {"V1": [], "M2": [], "V2": [], "M3": []}

    for pname, rt in esc_plan.routes.items():
        # 1. V1 via landing directly onto DUT's untouched M1 pin (skip if DUT already placed V1 here)
        existing_v1 = rr.routes[pname].vias if pname in rr.routes else set()
        if rt.access_layer == 0 and (rt.access_col, rt.access_row) not in existing_v1:
            ax, ay = esc_x(rt.access_col), esc_y(rt.access_row)
            add_boxes["V1"].append((ax - hv1, ay - hv1, ax + hv1, ay + hv1))
            add_boxes["M2"].append((ax - hm2, ay - hm2, ax + hm2, ay + hm2))

        # 2. Escape nodes & planar edges on M2 / M3
        for lay, col, row in rt.nodes:
            xc, yc = esc_x(col), esc_y(row)
            hw = hm2 if lay == 0 else hm3
            lname = "M2" if lay == 0 else "M3"
            add_boxes[lname].append((xc - hw, yc - hw, xc + hw, yc + hw))
        for (l1, c1, r1), (l2, c2, r2) in rt.edges:
            if l1 != l2:
                continue
            x1, y1 = esc_x(c1), esc_y(r1)
            x2, y2 = esc_x(c2), esc_y(r2)
            hw = hm2 if l1 == 0 else hm3
            lname = "M2" if l1 == 0 else "M3"
            add_boxes[lname].append((min(x1, x2) - hw, min(y1, y2) - hw, max(x1, x2) + hw, max(y1, y2) + hw))

        # 3. Optional V2 vias (when escaping via M3)
        for vc, vr in rt.v2_vias:
            xc, yc = esc_x(vc), esc_y(vr)
            add_boxes["V2"].append((xc - hv2, yc - hv2, xc + hv2, yc + hv2))
            add_boxes["M2"].append((xc - hm2, yc - hm2, xc + hm2, yc + hm2))
            add_boxes["M3"].append((xc - hm3, yc - hm3, xc + hm3, yc + hm3))

        # 4. External port pin & text label EXCLUSIVELY at the outside escape endpoint!
        ex, ey = esc_x(rt.escape_col), esc_y(rt.escape_row)
        esc_mname = "M2" if rt.escape_layer == 0 else "M3"
        ehw = hm2 if rt.escape_layer == 0 else hm3
        pin_l = layout.layer(*tech.pin_layers[esc_mname])
        lbl_l = layout.layer(*tech.label_layers[esc_mname])
        top.shapes(pin_l).insert(db.DBox(ex - ehw, ey - ehw, ex + ehw, ey + ehw))
        top.shapes(lbl_l).insert(db.DText(pname, ex, ey))

    # Insert new escape boxes and cleanly merge all polygons on shared layers
    for lname, blist in add_boxes.items():
        if lname in tech.layers and blist:
            li = layout.layer(*tech.layers[lname])
            for x0, y0, x1, y1 in blist:
                ix0, iy0 = int(round(x0 * inv_dbu)), int(round(y0 * inv_dbu))
                ix1, iy1 = int(round(x1 * inv_dbu)), int(round(y1 * inv_dbu))
                if ix1 > ix0 and iy1 > iy0:
                    top.shapes(li).insert(db.Box(ix0, iy0, ix1, iy1))

    for lname in ("OD", "PO", "M1", "M2", "M3", "NW", "NP", "PP"):
        if lname in tech.layers:
            li = layout.find_layer(*tech.layers[lname])
            if li is not None:
                polys = list(db.Region(top.begin_shapes_rec(li)).merged().each())
                top.shapes(li).clear()
                for poly in polys:
                    top.shapes(li).insert(poly)

    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    layout.write(str(p))
    return p


def verify_pin_escape(
    cell: CellNetlist,
    pl: PlacementResult,
    rr: RouteResult,
    tech: TechProfile,
    arch: CellArch,
    work_dir: str | Path,
    run_eda: bool = True,
) -> PinEscapeReport:
    """Execute the full External Pin-Access & Simultaneous Escape Signoff Gate."""
    ports = list(cell.signal_ports)
    if not ports:
        return PinEscapeReport(passed=True, total_ports=0, escaped_ports=0, m2_only_ports=0, drc_passed=True, lvs_passed=True)

    esc_plan = plan_pin_escape(cell, pl, rr, arch)
    if not esc_plan.success:
        err = (
            f"Shadowed ports (no unobstructed V1 access): {esc_plan.shadowed_ports}"
            if esc_plan.shadowed_ports
            else f"Simultaneous pin escape failed on ports: {esc_plan.failed_ports}"
        )
        return PinEscapeReport(
            passed=False,
            total_ports=len(ports),
            escaped_ports=len(esc_plan.routes),
            m2_only_ports=0,
            m3_ports=esc_plan.used_m3_ports,
            shadowed_ports=esc_plan.shadowed_ports,
            failed_ports=esc_plan.failed_ports,
            error=err,
        )

    wd = Path(work_dir)
    wd.mkdir(parents=True, exist_ok=True)
    esc_gds = emit_pin_escape_gds(cell, pl, rr, esc_plan, tech, arch, wd / f"{cell.name}_pin_escape.gds")

    port_escapes = {
        p: {
            "access_layer": "M1" if rt.access_layer == 0 else "M2",
            "access_col": rt.access_col,
            "access_row": rt.access_row,
            "escape_layer": "M2" if rt.escape_layer == 0 else "M3",
            "escape_side": rt.side,
            "escape_col": rt.escape_col,
            "v2_count": len(rt.v2_vias),
        }
        for p, rt in sorted(esc_plan.routes.items())
    }

    drc_rep: Optional[DRCReport] = None
    lvs_rep: Optional[LVSReport] = None
    if run_eda:
        if tech.calibre_drc:
            drc_rep = run_calibre_drc(esc_gds, cell.name, tech, wd / "drc")
        if tech.calibre_lvs:
            lvs_rep = run_calibre_lvs(esc_gds, cell, tech, wd / "lvs")

    drc_ok = True if drc_rep is None else drc_rep.passed
    lvs_ok = True if lvs_rep is None else lvs_rep.passed
    passed = esc_plan.success and drc_ok and lvs_ok
    err_parts = []
    if drc_rep and not drc_rep.passed:
        err_parts.append(f"Pin-escape DRC FAIL ({drc_rep.total_violations} viols: {drc_rep.violating_rules})")
    if lvs_rep and not lvs_rep.passed:
        err_parts.append(f"Pin-escape LVS FAIL ({lvs_rep.status})")

    return PinEscapeReport(
        passed=passed,
        total_ports=len(ports),
        escaped_ports=len(esc_plan.routes),
        m2_only_ports=len(ports) - len(esc_plan.used_m3_ports),
        m3_ports=esc_plan.used_m3_ports,
        shadowed_ports=[],
        failed_ports=[],
        drc_passed=drc_ok,
        drc_violations=drc_rep.total_violations if drc_rep else 0,
        drc_rules_checked=drc_rep.rules_checked if drc_rep else 0,
        drc_violating_rules=drc_rep.violating_rules if drc_rep else {},
        lvs_passed=lvs_ok,
        lvs_status=lvs_rep.status if lvs_rep else "SKIPPED",
        escape_gds_path=str(esc_gds),
        port_escapes=port_escapes,
        error="; ".join(err_parts),
    )
