"""DRC-Clean Half-CPP Multi-Layer Gridded Detailed Router for Standard Cells.

Enforces the exact Half-CPP Exclusion Invariant on M1 (and optional M2):
  Two distinct nets A != B may never occupy (layer, c1, r) and (layer, c2, r)
  with |c1 - c2| <= 1, guaranteeing M1.S, M2.S, V1.S, and diagonal clearance
  by construction across every OpenPDK node (mock180..mock28).

Supports:
- Automatic skipping of uncontacted internal series diffusion nodes
- Multi-candidate gate poly contact selection (centered + legal left/right jogs + split gates)
- Adjacent same-gate horizontal poly jumpers (e.g., folded INVX4 fingers)
- Direct vertical power/ground S/D rail straps
- Negotiated-congestion rip-up-and-reroute A* solver (M1-only primary, optional M2 fallback)
"""

from __future__ import annotations

import heapq
import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set, Tuple

from .netlist import CellNetlist, CellPlan
from .placer import PlacedFinger, PlacementResult
from .tech import CellArch, TechProfile, snap_ceil, snap_floor, snap_nearest

GridNode = Tuple[int, int, int]  # (layer: 0=M1 / 1=M2, col, row)


@dataclass
class SDContactBar:
    """Physical S/D contact array and M1 landing bar at an even column c = 2*sd_idx."""

    net: str
    row_pol: str  # "n" or "p"
    sd_idx: int
    col: int
    ct_ys: List[float]  # Exact center Y of each CT
    bar_y0: float
    bar_y1: float
    tracks: List[int]  # M1 grid tracks r covered/owned by this bar
    is_power_strap: bool = False  # Connects straight to VSS (n) or VDD (p) rail


@dataclass
class GatePolyPin:
    """Chosen physical poly contact (and optional jog) for a gate terminal."""

    net: str
    slot: int
    gate_col: int  # 2*slot + 1
    side: str  # "both", "n", or "p"
    ct_col: int  # gate_col, gate_col-1 (left jog), or gate_col+1 (right jog)
    ct_row: int  # M1 track index r


@dataclass
class PolyJumper:
    """Horizontal poly connection between two adjacent same-net gates on a legal gap track."""

    net: str
    slot_left: int
    slot_right: int
    row: int


@dataclass
class NetRoute:
    """Complete routed shapes for one signal net."""

    net: str
    nodes: Set[GridNode] = field(default_factory=set)
    edges: Set[Tuple[GridNode, GridNode]] = field(default_factory=set)
    vias: Set[Tuple[int, int]] = field(default_factory=set)  # (col, row) for V1
    poly_pins: List[GatePolyPin] = field(default_factory=list)


@dataclass
class RouteResult:
    """Complete detailed routing result ready for GDSII / LEF emission."""

    cell_name: str
    success: bool
    sd_bars: List[SDContactBar]
    poly_jumpers: List[PolyJumper]
    routes: Dict[str, NetRoute]
    port_access: Dict[str, Tuple[int, int, int]]  # port_name -> (layer, col, row) for pin/label
    failed_nets: List[str] = field(default_factory=list)
    diagnostics: Dict[str, object] = field(default_factory=dict)


def _compute_sd_contacts(
    y_od_lo: float,
    y_od_hi: float,
    row_pol: str,
    is_power: bool,
    tech: TechProfile,
    arch: CellArch,
) -> Tuple[List[float], float, float, List[int]]:
    """Compute DRC-clean S/D contact Y centers, M1 bar span, and owned M1 tracks."""
    g = arch.grid
    ct_w = tech.rule("CT.W", 0.20)
    ct_s = tech.rule("CT.S", 0.24)
    od_enc_ct = tech.rule("OD.ENC.CT", 0.08)
    m1_enc_ct = tech.rule("M1.ENC.CT", 0.06)
    m1_s = tech.rule("M1.S", 0.24)
    ct_pitch = round(ct_w + ct_s, 9)

    # Keep signal/power S/D CTs clear of the primary poly-contact track AND keep non-power bars clear of VSS/VDD rails!
    po_y = arch.m1_tracks_y[arch.poly_ct_track_idx]
    m1_route_half = max(arch.m1_pad_w, arch.v1_m1_pad_w) / 2.0
    m1_clear_from_po = m1_route_half + m1_s + m1_enc_ct + ct_w / 2.0
    rail_clear = arch.rail_half + m1_s + m1_enc_ct + ct_w / 2.0

    if row_pol == "n":
        lo_bound = y_od_lo + od_enc_ct + ct_w / 2.0
        if not is_power:
            lo_bound = max(lo_bound, rail_clear)
        c_min = snap_ceil(lo_bound, g)
        c_max = snap_floor(min(y_od_hi - od_enc_ct - ct_w / 2.0, po_y - m1_clear_from_po), g)
        if c_max < c_min - 1e-9:
            c_max = snap_floor(y_od_hi - od_enc_ct - ct_w / 2.0, g)
            c_min = min(c_min, c_max)
    else:
        hi_bound = y_od_hi - od_enc_ct - ct_w / 2.0
        if not is_power:
            hi_bound = min(hi_bound, arch.cell_height - rail_clear)
        c_min = snap_ceil(max(y_od_lo + od_enc_ct + ct_w / 2.0, po_y + m1_clear_from_po), g)
        c_max = snap_floor(hi_bound, g)
        if c_min > c_max + 1e-9:
            c_min = snap_ceil(y_od_lo + od_enc_ct + ct_w / 2.0, g)
            c_max = max(c_max, c_min)

    # Snap preferred contacts onto M1 tracks when feasible for clean routing alignment
    in_tracks = [
        (idx, y)
        for idx, y in enumerate(arch.m1_tracks_y)
        if c_min - 1e-9 <= y <= c_max + 1e-9
    ]

    if is_power:
        # Pack up to 2 contacts tightly against the power rail so interior horizontal M1 tracks stay open!
        span = max(0.0, c_max - c_min)
        cnt = min(2, max(1, int(math.floor((span + 1e-9) / ct_pitch)) + 1))
        if row_pol == "n":
            # Anchor toward bottom (closer to VSS rail) so tracks >= 2 stay free!
            ct_ys = [round(c_min + i * ct_pitch, 9) for i in range(cnt)]
            if cnt == 1 and len(in_tracks) == 1:
                ct_ys = [in_tracks[0][1]]
        else:
            # Anchor toward top (closer to VDD rail) so tracks 5..7 stay free!
            ct_ys = [round(c_max - i * ct_pitch, 9) for i in range(cnt)]
            ct_ys.reverse()
            if cnt == 1 and len(in_tracks) == 1:
                ct_ys = [in_tracks[0][1]]
    else:
        # For signal S/D: compact landing bar so horizontal M1 routing channels stay open!
        span = max(0.0, c_max - c_min)
        if row_pol == "n":
            # On NMOS, prefer snapping 1 contact cleanly onto Track 1 when legal so Track 0 & Track 2 stay open!
            t1_y = arch.m1_tracks_y[1] if len(arch.m1_tracks_y) > 2 else arch.m1_tracks_y[0]
            if c_min - 1e-9 <= t1_y <= c_max + 1e-9:
                ct_ys = [t1_y]
            elif in_tracks:
                mid = 0.5 * (c_min + c_max)
                ct_ys = [min((y for _, y in in_tracks), key=lambda y: abs(y - mid))]
            else:
                ct_ys = [snap_nearest(0.5 * (c_min + c_max), g)]
        else:
            # Prefer snapping PMOS signal contacts strictly onto legal M1 tracks so bar_y0/bar_y1
            # align cleanly with [y_t_lo, y_t_hi] and never create sub-track overhang notches!
            pref_idx = min(len(arch.m1_tracks_y) - 2, arch.poly_ct_track_idx + 2)
            if in_tracks:
                if len(in_tracks) >= 2 and (in_tracks[1][1] - in_tracks[0][1]) >= ct_pitch - 1e-9:
                    # Pick up to 2 tracks anchored near pref_idx (keeps lower gap track open!)
                    eligible = [t for t in in_tracks if t[0] >= pref_idx]
                    if len(eligible) >= 2:
                        ct_ys = [eligible[0][1], eligible[1][1]]
                    elif len(eligible) == 1:
                        ct_ys = [eligible[0][1]]
                    else:
                        ct_ys = [in_tracks[-2][1], in_tracks[-1][1]]
                else:
                    best_t = min(in_tracks, key=lambda t: abs(t[0] - pref_idx))
                    ct_ys = [best_t[1]]
            else:
                ct_ys = [snap_nearest(0.5 * (c_min + c_max), g)]

    bar_y0 = round(ct_ys[0] - ct_w / 2.0 - m1_enc_ct, 9)
    bar_y1 = round(ct_ys[-1] + ct_w / 2.0 + m1_enc_ct, 9)

    if is_power:
        if row_pol == "n":
            bar_y0 = 0.0  # Runs all the way into VSS rail centered at Y=0
        else:
            bar_y1 = arch.cell_height  # Runs all the way into VDD rail centered at Y=H

    # Compute EXACT set of M1 tracks r within M1.S of [bar_y0, bar_y1], and extend the bar
    # cleanly to touch every owned track so there is NEVER a sub-M1.S gap or open circuit!
    pad_half = max(arch.m1_pad_w, arch.v1_m1_pad_w) / 2.0
    guard = pad_half + m1_s - 1e-6
    tracks: List[int] = []
    for r_idx, y in enumerate(arch.m1_tracks_y):
        if bar_y0 - guard <= y <= bar_y1 + guard:
            tracks.append(r_idx)
    if not tracks:
        nearest_r = min(range(len(arch.m1_tracks_y)), key=lambda r: abs(arch.m1_tracks_y[r] - 0.5 * (bar_y0 + bar_y1)))
        tracks = [nearest_r]

    # Extend M1 bar cleanly across all owned tracks (zero opens & zero sub-M1.S gaps!)
    y_t_lo = round(arch.m1_tracks_y[tracks[0]] - pad_half, 9)
    y_t_hi = round(arch.m1_tracks_y[tracks[-1]] + pad_half, 9)
    bar_y0 = min(bar_y0, y_t_lo) if not (is_power and row_pol == "n") else 0.0
    bar_y1 = max(bar_y1, y_t_hi) if not (is_power and row_pol == "p") else arch.cell_height

    return ct_ys, bar_y0, bar_y1, tracks


def _slot_od_bounds(pl: PlacementResult, arch: CellArch, slot: int) -> Tuple[Optional[float], Optional[float]]:
    """Return (nmos_od_top, pmos_od_bot) at gate `slot` (or None if row empty)."""
    nf = pl.nmos_slots[slot]
    pf = pl.pmos_slots[slot]
    y_n_top = round(arch.y_n_bot + nf.tx.w, 9) if nf else None
    y_p_bot = round(arch.y_p_top - pf.tx.w, 9) if pf else None
    return y_n_top, y_p_bot


def _legal_poly_tracks(
    pl: PlacementResult,
    tech: TechProfile,
    arch: CellArch,
    slot: int,
    sd_col_clearance: Optional[int] = None,
) -> List[int]:
    """Return all M1 track indices r where a PO contact pad at `slot` clears both NMOS and PMOS OD."""
    od_s_po = tech.rule("OD.S.PO", 0.10)
    po_s_ct = tech.rule("PO.S.CT", 0.16)
    od_enc_ct = tech.rule("OD.ENC.CT", 0.08)
    po_pad_half = arch.po_pad_w / 2.0
    clear = max(od_s_po, po_s_ct - od_enc_ct)

    # Check local OD at slot AND adjacent slots (protects against stepped wider neighbor OD.S.PO!)
    slots_to_check = [slot]
    for nb in (slot - 1, slot + 1):
        if 0 <= nb < pl.num_slots:
            slots_to_check.append(nb)
    if sd_col_clearance is not None:
        sd_idx = sd_col_clearance // 2
        for nb in (sd_idx - 1, sd_idx):
            if 0 <= nb < pl.num_slots and nb not in slots_to_check:
                slots_to_check.append(nb)

    n_top_max = arch.y_n_bot - 1.0
    p_bot_min = arch.y_p_top + 1.0
    for s in slots_to_check:
        nt, pb = _slot_od_bounds(pl, arch, s)
        if nt is not None:
            n_top_max = max(n_top_max, nt)
        if pb is not None:
            p_bot_min = min(p_bot_min, pb)

    # Also enforce PO.EXT.OD clearance: poly pad must not sit below NMOS bottom or above PMOS top
    out: List[int] = []
    for r_idx, y in enumerate(arch.m1_tracks_y):
        if (y - po_pad_half >= n_top_max + clear - 1e-9) and (y + po_pad_half <= p_bot_min - clear + 1e-9):
            out.append(r_idx)
    if not out:
        out = [arch.poly_ct_track_idx]
    return out


@dataclass
class _PinGroup:
    """A set of equivalent terminal contact candidates belonging to one net."""

    kind: str  # "sd" or "gate"
    net: str
    # For "sd": fixed_nodes are all M1 nodes covered by the S/D bar (already pre-occupied!)
    fixed_nodes: Set[GridNode] = field(default_factory=set)
    # For "gate": list of candidate GatePolyPin options (pick ONE during routing!)
    gate_candidates: List[GatePolyPin] = field(default_factory=list)
    chosen_gate: Optional[GatePolyPin] = None


def _build_terminals(
    cell: CellNetlist,
    pl: PlacementResult,
    tech: TechProfile,
    arch: CellArch,
) -> Tuple[List[SDContactBar], List[PolyJumper], Dict[str, List[_PinGroup]]]:
    """Extract all S/D contact bars, adjacent same-gate poly jumpers, and signal pin-groups."""
    S = pl.num_slots
    pg_upper = {pl.power_net.upper(), pl.ground_net.upper()}
    ext_ports = set(cell.signal_ports)

    # 1. Determine which non-power nets appear in multiple places (so uncontacted series nodes can be skipped!)
    net_occurrences: Dict[str, int] = {}
    for p in ext_ports:
        net_occurrences[p] = net_occurrences.get(p, 0) + 1

    # Count gate occurrences
    for s in range(S):
        pf, nf = pl.pmos_slots[s], pl.nmos_slots[s]
        if pf and nf and pf.gate_net == nf.gate_net:
            net_occurrences[pf.gate_net] = net_occurrences.get(pf.gate_net, 0) + 1
        else:
            if pf:
                net_occurrences[pf.gate_net] = net_occurrences.get(pf.gate_net, 0) + 1
            if nf:
                net_occurrences[nf.gate_net] = net_occurrences.get(nf.gate_net, 0) + 1

    # Count S/D island occurrences
    sd_p = pl.sd_nets_p()
    sd_n = pl.sd_nets_n()
    for k in range(S + 1):
        lp, rp = sd_p[k]
        p_net = lp if lp is not None else rp
        if p_net is not None:
            net_occurrences[p_net] = net_occurrences.get(p_net, 0) + 1
        ln, rn = sd_n[k]
        n_net = ln if ln is not None else rn
        if n_net is not None:
            net_occurrences[n_net] = net_occurrences.get(n_net, 0) + 1

    sd_bars: List[SDContactBar] = []
    net_groups: Dict[str, List[_PinGroup]] = {}

    # 2. Build S/D contact bars (skipping uncontacted internal series nodes!)
    for row_pol, slots, sd_list in (("n", pl.nmos_slots, sd_n), ("p", pl.pmos_slots, sd_p)):
        for k in range(S + 1):
            l_net, r_net = sd_list[k]
            net = l_net if l_net is not None else r_net
            if net is None:
                continue
            is_pwr = net.upper() in pg_upper
            # Skip uncontacted internal series node (only 1 island, not a port, not connected to any gate/other S/D!)
            if (not is_pwr) and net_occurrences.get(net, 0) <= 1:
                continue
            # Local OD height for safe contact placement (min of left/right adjacent fingers if shared)
            ws: List[float] = []
            if k > 0 and slots[k - 1] is not None:
                ws.append(slots[k - 1].tx.w)
            if k < S and slots[k] is not None:
                ws.append(slots[k].tx.w)
            w_eff = min(ws)
            if row_pol == "n":
                y_lo, y_hi = arch.y_n_bot, round(arch.y_n_bot + w_eff, 9)
            else:
                y_lo, y_hi = round(arch.y_p_top - w_eff, 9), arch.y_p_top

            # A power net on the matching row connects directly to that rail!
            is_rail_strap = (row_pol == "n" and net.upper() == pl.ground_net.upper()) or (
                row_pol == "p" and net.upper() == pl.power_net.upper()
            )
            ct_ys, bar_y0, bar_y1, tracks = _compute_sd_contacts(
                y_lo, y_hi, row_pol, is_rail_strap, tech, arch
            )
            col = 2 * k
            bar = SDContactBar(
                net=net,
                row_pol=row_pol,
                sd_idx=k,
                col=col,
                ct_ys=ct_ys,
                bar_y0=bar_y0,
                bar_y1=bar_y1,
                tracks=tracks,
                is_power_strap=is_rail_strap,
            )
            sd_bars.append(bar)
            if not is_rail_strap:
                net_groups.setdefault(net, []).append(
                    _PinGroup(
                        kind="sd",
                        net=net,
                        fixed_nodes={(0, col, r) for r in tracks},
                    )
                )

    # 3. Adjacent same-net aligned gate poly jumpers (ONLY in non-BWP legacy mode;
    #    in strict 1D BWP mode like TSMC40LP, every poly strip is purely 1D vertical and
    #    multi-finger same-net gates connect via a clean horizontal M1 gate bar!)
    poly_jumpers: List[PolyJumper] = []
    merged_gate_slots: Set[int] = set()
    slot_cluster: Dict[int, List[int]] = {}
    if not arch.bwp:
        s = 0
        while s < S:
            pf, nf = pl.pmos_slots[s], pl.nmos_slots[s]
            if pf and nf and pf.gate_net == nf.gate_net:
                gnet = pf.gate_net
                cluster = [s]
                while s + 1 < S:
                    pf2, nf2 = pl.pmos_slots[s + 1], pl.nmos_slots[s + 1]
                    if pf2 and nf2 and pf2.gate_net == gnet and nf2.gate_net == gnet:
                        t1 = set(_legal_poly_tracks(pl, tech, arch, s))
                        t2 = set(_legal_poly_tracks(pl, tech, arch, s + 1))
                        common = sorted(t1 & t2)
                        if common:
                            jr = arch.poly_ct_track_idx if arch.poly_ct_track_idx in common else common[0]
                            poly_jumpers.append(PolyJumper(net=gnet, slot_left=s, slot_right=s + 1, row=jr))
                            s += 1
                            cluster.append(s)
                            continue
                    break
                slot_cluster[cluster[0]] = cluster
                for cs in cluster[1:]:
                    merged_gate_slots.add(cs)
            s += 1

    allow_poly_jog = not arch.bwp

    # Helper to know whether slot `nb` has a poly strip passing through track `r` (of a different net)
    def neighbor_blocks_poly(nb_slot: int, track_r: int, my_net: str) -> bool:
        if nb_slot < 0 or nb_slot >= S:
            return False
        pf_nb, nf_nb = pl.pmos_slots[nb_slot], pl.nmos_slots[nb_slot]
        if pf_nb is None and nf_nb is None:
            return False
        # Conservative: if neighbor has ANY transistor of a different gate net, its vertical poly passes the gap
        # (unless single-sided and strictly above/below track_r)
        if pf_nb and nf_nb:
            if pf_nb.gate_net == my_net and nf_nb.gate_net == my_net:
                return False
            return True
        if pf_nb and pf_nb.gate_net != my_net:
            # PMOS-only poly only needs to reach down to PMOS bottom - PO.EXT.OD, unless its contact is at/below r
            return True
        if nf_nb and nf_nb.gate_net != my_net:
            return True
        return False

    # 4. Build gate poly candidate pin-groups!
    pref_gate_row = arch.poly_ct_track_idx
    for s in range(S):
        if s in merged_gate_slots:
            continue
        pf, nf = pl.pmos_slots[s], pl.nmos_slots[s]
        if pf is None and nf is None:
            continue

        if pf and nf and pf.gate_net == nf.gate_net:
            # Aligned gate (possibly a merged cluster of folded fingers!)
            gnet = pf.gate_net
            cluster = slot_cluster.get(s, [s])
            cands: List[GatePolyPin] = []
            for cs in cluster:
                gc = 2 * cs + 1
                tracks_c = _legal_poly_tracks(pl, tech, arch, cs)
                # Prefer canonical center poly track (keeps Track 3 below AND Track 5 above open!)
                tracks_c.sort(key=lambda r: (abs(r - pref_gate_row), r))
                for r in tracks_c:
                    # Centered on gate column (always 1D poly-DRC-clean!)
                    cands.append(GatePolyPin(net=gnet, slot=cs, gate_col=gc, side="both", ct_col=gc, ct_row=r))
                    if allow_poly_jog:
                        if not neighbor_blocks_poly(cs - 1, r, gnet):
                            if r in _legal_poly_tracks(pl, tech, arch, cs, sd_col_clearance=gc - 1):
                                cands.append(
                                    GatePolyPin(net=gnet, slot=cs, gate_col=gc, side="both", ct_col=gc - 1, ct_row=r)
                                )
                        if not neighbor_blocks_poly(cs + 1, r, gnet):
                            if r in _legal_poly_tracks(pl, tech, arch, cs, sd_col_clearance=gc + 1):
                                cands.append(
                                    GatePolyPin(net=gnet, slot=cs, gate_col=gc, side="both", ct_col=gc + 1, ct_row=r)
                                )
            net_groups.setdefault(gnet, []).append(_PinGroup(kind="gate", net=gnet, gate_candidates=cands))

        elif pf and nf and pf.gate_net != nf.gate_net:
            # Split gate! NMOS gets lower tracks, PMOS gets strictly higher tracks (r_p >= r_n + 1)!
            gc = 2 * s + 1
            tracks_all = sorted(_legal_poly_tracks(pl, tech, arch, s))
            if len(tracks_all) < 2:
                raise RuntimeError(
                    f"Split gate at slot {s} ({nf.gate_net}/{pf.gate_net}) needs >= 2 legal gap tracks, got {tracks_all}"
                )
            # Split cleanly: lower half for NMOS, upper half for PMOS (guaranteeing r_n < r_p -> PO.S clean!)
            mid_idx = len(tracks_all) // 2
            n_tracks = tracks_all[:mid_idx]
            p_tracks = tracks_all[mid_idx:]

            n_cands: List[GatePolyPin] = []
            for r in reversed(n_tracks):  # Prefer closer to center
                n_cands.append(GatePolyPin(net=nf.gate_net, slot=s, gate_col=gc, side="n", ct_col=gc, ct_row=r))
                if allow_poly_jog:
                    if not neighbor_blocks_poly(s - 1, r, nf.gate_net):
                        if r in _legal_poly_tracks(pl, tech, arch, s, sd_col_clearance=gc - 1):
                            n_cands.append(
                                GatePolyPin(net=nf.gate_net, slot=s, gate_col=gc, side="n", ct_col=gc - 1, ct_row=r)
                            )
                    if not neighbor_blocks_poly(s + 1, r, nf.gate_net):
                        if r in _legal_poly_tracks(pl, tech, arch, s, sd_col_clearance=gc + 1):
                            n_cands.append(
                                GatePolyPin(net=nf.gate_net, slot=s, gate_col=gc, side="n", ct_col=gc + 1, ct_row=r)
                            )

            p_cands: List[GatePolyPin] = []
            for r in p_tracks:
                p_cands.append(GatePolyPin(net=pf.gate_net, slot=s, gate_col=gc, side="p", ct_col=gc, ct_row=r))
                if allow_poly_jog:
                    if not neighbor_blocks_poly(s - 1, r, pf.gate_net):
                        if r in _legal_poly_tracks(pl, tech, arch, s, sd_col_clearance=gc - 1):
                            p_cands.append(
                                GatePolyPin(net=pf.gate_net, slot=s, gate_col=gc, side="p", ct_col=gc - 1, ct_row=r)
                            )
                    if not neighbor_blocks_poly(s + 1, r, pf.gate_net):
                        if r in _legal_poly_tracks(pl, tech, arch, s, sd_col_clearance=gc + 1):
                            p_cands.append(
                                GatePolyPin(net=pf.gate_net, slot=s, gate_col=gc, side="p", ct_col=gc + 1, ct_row=r)
                            )

            net_groups.setdefault(nf.gate_net, []).append(_PinGroup(kind="gate", net=nf.gate_net, gate_candidates=n_cands))
            net_groups.setdefault(pf.gate_net, []).append(_PinGroup(kind="gate", net=pf.gate_net, gate_candidates=p_cands))

        else:
            # Single-sided gate (only PMOS or only NMOS present at slot s)
            f_only = pf if pf is not None else nf
            side = "p" if pf is not None else "n"
            assert f_only is not None
            gc = 2 * s + 1
            tracks_c = sorted(
                _legal_poly_tracks(pl, tech, arch, s),
                key=lambda r: (abs(r - arch.poly_ct_track_idx), r),
            )
            cands = []
            for r in tracks_c:
                cands.append(GatePolyPin(net=f_only.gate_net, slot=s, gate_col=gc, side=side, ct_col=gc, ct_row=r))
                if allow_poly_jog:
                    if not neighbor_blocks_poly(s - 1, r, f_only.gate_net):
                        if r in _legal_poly_tracks(pl, tech, arch, s, sd_col_clearance=gc - 1):
                            cands.append(
                                GatePolyPin(net=f_only.gate_net, slot=s, gate_col=gc, side=side, ct_col=gc - 1, ct_row=r)
                            )
                    if not neighbor_blocks_poly(s + 1, r, f_only.gate_net):
                        if r in _legal_poly_tracks(pl, tech, arch, s, sd_col_clearance=gc + 1):
                            cands.append(
                                GatePolyPin(net=f_only.gate_net, slot=s, gate_col=gc, side=side, ct_col=gc + 1, ct_row=r)
                            )
            net_groups.setdefault(f_only.gate_net, []).append(
                _PinGroup(kind="gate", net=f_only.gate_net, gate_candidates=cands)
            )

    return sd_bars, poly_jumpers, net_groups


class _OccupancyGrid:
    """Tracks hard/soft occupancy on M1, optional M2, and Poly contact/jog grid."""

    def __init__(
        self,
        num_cols: int,
        num_rows: int,
        ext_ports: Optional[Set[str]] = None,
        single_pin_ext_ports: Optional[Set[str]] = None,
    ) -> None:
        self.num_cols = num_cols
        self.num_rows = num_rows
        self.ext_ports: Set[str] = set(ext_ports) if ext_ports else set()
        self.single_pin_ext_ports: Set[str] = set(single_pin_ext_ports) if single_pin_ext_ports else set()
        # fixed_occ[(layer, c, r)] = net (permanently owned by power straps or S/D bars)
        self.fixed_occ: Dict[GridNode, str] = {}
        # route_occ[(layer, c, r)] = set of routed nets currently using this node
        self.route_occ: Dict[GridNode, Set[str]] = {}
        # pin_m2_keepout[(c, r)] = external ports reserving unobstructed V1/M2 pin access at (c, r)
        self.pin_m2_keepout: Dict[Tuple[int, int], Set[str]] = {}
        self.port_keepout_pos: Dict[str, Tuple[int, int]] = {}
        # poly_occ[(c, r)] = set of nets placing poly contact/jog here
        self.poly_occ: Dict[Tuple[int, int], Set[str]] = {}

    def add_fixed(self, node: GridNode, net: str) -> None:
        self.fixed_occ[node] = net

    def set_port_m2_keepout(self, port: str, col: int, row: int) -> None:
        self.clear_port_m2_keepout(port)
        self.port_keepout_pos[port] = (col, row)
        self.pin_m2_keepout.setdefault((col, row), set()).add(port)

    def clear_port_m2_keepout(self, port: str) -> None:
        old = self.port_keepout_pos.pop(port, None)
        if old is not None:
            kp = self.pin_m2_keepout.get(old)
            if kp:
                kp.discard(port)
                if not kp:
                    del self.pin_m2_keepout[old]

    def add_route_node(self, node: GridNode, net: str) -> None:
        self.route_occ.setdefault(node, set()).add(net)
        if node[0] == 0 and net in self.single_pin_ext_ports and net not in self.port_keepout_pos:
            self.set_port_m2_keepout(net, node[1], node[2])

    def remove_route_node(self, node: GridNode, net: str) -> None:
        s = self.route_occ.get(node)
        if s:
            s.discard(net)
            if not s:
                del self.route_occ[node]
        if node[0] == 0 and self.port_keepout_pos.get(net) == (node[1], node[2]):
            self.clear_port_m2_keepout(net)

    def add_poly_pin(self, pin: GatePolyPin) -> None:
        self.poly_occ.setdefault((pin.ct_col, pin.ct_row), set()).add(pin.net)
        if pin.ct_col != pin.gate_col:
            self.poly_occ.setdefault((pin.gate_col, pin.ct_row), set()).add(pin.net)

    def remove_poly_pin(self, pin: GatePolyPin) -> None:
        for col in (pin.ct_col, pin.gate_col):
            s = self.poly_occ.get((col, pin.ct_row))
            if s:
                s.discard(pin.net)
                if not s:
                    del self.poly_occ[(col, pin.ct_row)]

    def fixed_conflict(self, node: GridNode, net: str) -> bool:
        """Check if `node` violates the Half-CPP exclusion rule against any FIXED obstacle."""
        lay, c, r = node
        for dc in (-1, 0, 1):
            nc = c + dc
            if 0 <= nc < self.num_cols:
                owner = self.fixed_occ.get((lay, nc, r))
                if owner is not None and owner != net:
                    return True
        return False

    def route_conflicts(self, node: GridNode, net: str) -> Set[str]:
        """Return set of OTHER routed nets conflicting with `net` at `node` (Half-CPP + pin-access rule)."""
        lay, c, r = node
        bad: Set[str] = set()
        for dc in (-1, 0, 1):
            nc = c + dc
            if 0 <= nc < self.num_cols:
                owners = self.route_occ.get((lay, nc, r))
                if owners:
                    for o in owners:
                        if o != net:
                            bad.add(o)
                # Pin-access keepout: foreign M2 may NEVER shadow a single-pin external M1 port!
                if lay == 1:
                    kps = self.pin_m2_keepout.get((nc, r))
                    if kps:
                        for o in kps:
                            if o != net:
                                bad.add(o)
                elif lay == 0 and net in self.single_pin_ext_ports:
                    kp_pos = self.port_keepout_pos.get(net)
                    if kp_pos is None or (c, r) == kp_pos:
                        m2_owners = self.route_occ.get((1, nc, r))
                        if m2_owners:
                            for o in m2_owners:
                                if o != net:
                                    bad.add(o)
        return bad

    def shadows_ext_port(self, node: GridNode, net: str) -> bool:
        """Return True if an M2 node sits directly over another external signal port's M1 geometry."""
        lay, c, r = node
        if lay != 1 or not self.ext_ports:
            return False
        for dc in (-1, 0, 1):
            nc = c + dc
            if 0 <= nc < self.num_cols:
                owners = self.route_occ.get((0, nc, r))
                if owners and any(o != net and o in self.ext_ports for o in owners):
                    return True
                f_owner = self.fixed_occ.get((0, nc, r))
                if f_owner is not None and f_owner != net and f_owner in self.ext_ports:
                    return True
        return False

    def poly_conflict(self, pin: GatePolyPin) -> bool:
        """Check if placing `pin` violates PO.S against any other net's poly contact/jog."""
        cols_used = {pin.ct_col, pin.gate_col}
        for c in cols_used:
            for dc in (-1, 0, 1):
                nc = c + dc
                if 0 <= nc < self.num_cols:
                    owners = self.poly_occ.get((nc, pin.ct_row))
                    if owners and any(o != pin.net for o in owners):
                        return True
        return False


def _astar_connect(
    net: str,
    sources: Set[GridNode],
    targets: Dict[GridNode, Optional[GatePolyPin]],
    grid: _OccupancyGrid,
    allow_m2: bool,
    history: Dict[GridNode, float],
    allow_soft_overlap: bool,
    via_cost: float = 45.0,
    m2_cost: float = 5.0,
    overlap_penalty: float = 250.0,
) -> Optional[Tuple[List[GridNode], Optional[GatePolyPin]]]:
    """3D Multi-Source A* from `sources` to any node in `targets`."""
    if not sources or not targets:
        return None

    # Quick check if any target already in sources
    for tnode, tpin in sorted(targets.items()):
        if tnode in sources:
            if tpin is None or not grid.poly_conflict(tpin):
                return [tnode], tpin

    target_coords = sorted(targets.keys())
    all_term_cols = [n[1] for n in sources] + [n[1] for n in target_coords]
    bbox_c_min = min(all_term_cols)
    bbox_c_max = max(all_term_cols)

    def h(n: GridNode) -> float:
        lay, c, r = n
        best = 1e9
        for tl, tc, tr in target_coords:
            d = abs(c - tc) * 0.6 + abs(r - tr) * 1.0 + (via_cost if lay != tl else 0.0)
            if d < best:
                best = d
        return best

    # State in heap: (f, g, node, prev_dir)
    pq: List[Tuple[float, float, GridNode, int]] = []
    best_g: Dict[GridNode, float] = {}
    parent: Dict[GridNode, Optional[GridNode]] = {}

    for s in sorted(sources):
        best_g[s] = 0.0
        parent[s] = None
        heapq.heappush(pq, (h(s), 0.0, s, -1))

    max_layer = 1 if allow_m2 else 0

    while pq:
        _, g_cur, cur, prev_dir = heapq.heappop(pq)
        if g_cur > best_g.get(cur, 1e18) + 1e-9:
            continue

        if cur in targets:
            tpin = targets[cur]
            if tpin is None or not grid.poly_conflict(tpin):
                # Reconstruct path
                path: List[GridNode] = []
                x: Optional[GridNode] = cur
                while x is not None:
                    path.append(x)
                    x = parent[x]
                path.reverse()
                return path, tpin

        lay, c, r = cur
        # Generate neighbors: 4 planar directions + optional via
        neighbors: List[Tuple[GridNode, float, int]] = []
        step_base = 1.0 if lay == 0 else m2_cost
        for d_idx, (dc, dr) in enumerate(((1, 0), (-1, 0), (0, 1), (0, -1))):
            nc, nr = c + dc, r + dr
            if 0 <= nc < grid.num_cols and 0 <= nr < grid.num_rows:
                # Prefer clean L/C paths over staircases without causing extra detours
                bend = 0.6 if (prev_dir != -1 and prev_dir != d_idx) else 0.0
                # Gentle penalty for extending outside terminal column bounding box (keeps C-bends & M2 tight!)
                overshoot = (0.35 if lay == 0 else 1.5) if (nc < bbox_c_min or nc > bbox_c_max) else 0.0
                neighbors.append(((lay, nc, nr), step_base + bend + overshoot, d_idx))
        if max_layer == 1:
            nlay = 1 - lay
            neighbors.append(((nlay, c, r), via_cost, 4))

        for nxt, move_cost, d_idx in neighbors:
            # Hard check against fixed obstacles (never overlap fixed S/D bars or power rails!)
            if grid.fixed_conflict(nxt, net):
                continue
            # Check dynamic routed-net conflicts
            r_conf = grid.route_conflicts(nxt, net)
            if r_conf:
                if not allow_soft_overlap:
                    continue
                extra = overlap_penalty * len(r_conf)
            else:
                extra = 0.0
            # Add PathFinder history cost (encourages spreading out away from hotspots)
            hist = history.get(nxt, 0.0)
            # Discourage internal M2 from shadowing external multi-pin M1 signal ports
            shadow_pen = 16.0 if grid.shadows_ext_port(nxt, net) else 0.0
            # Zero cost for reusing nodes already belonging to `net` (Steiner sharing!)
            if nxt in sources:
                move_cost = 0.05
                hist = 0.0
                shadow_pen = 0.0
            ng = g_cur + move_cost + extra + hist + shadow_pen
            if ng < best_g.get(nxt, 1e18) - 1e-9:
                best_g[nxt] = ng
                parent[nxt] = cur
                heapq.heappush(pq, (ng + h(nxt), ng, nxt, d_idx))

    return None


def _prune_dead_stubs(route: NetRoute, groups: List[_PinGroup], grid: _OccupancyGrid) -> None:
    """Remove any degree-1 non-terminal leaf edges/nodes from a routed Steiner tree."""
    if not route.edges:
        return
    term_nodes: Set[GridNode] = set()
    for grp in groups:
        if grp.kind == "sd":
            term_nodes.update(grp.fixed_nodes)
    for pp in route.poly_pins:
        term_nodes.add((0, pp.ct_col, pp.ct_row))

    adj: Dict[GridNode, Set[GridNode]] = {}
    for a, b in route.edges:
        adj.setdefault(a, set()).add(b)
        adj.setdefault(b, set()).add(a)

    changed = True
    while changed:
        changed = False
        leaves = [n for n, nbs in adj.items() if len(nbs) == 1 and n not in term_nodes]
        for leaf in leaves:
            nb = next(iter(adj[leaf]))
            edge = (leaf, nb) if leaf < nb else (nb, leaf)
            route.edges.discard(edge)
            adj[nb].discard(leaf)
            del adj[leaf]
            if leaf not in term_nodes:
                route.nodes.discard(leaf)
                grid.remove_route_node(leaf, route.net)
            changed = True

    # Recompute vias strictly from surviving inter-layer edges
    route.vias = {(a[1], a[2]) for a, b in route.edges if a[0] != b[0]}


def _route_quality(route: NetRoute, groups: List[_PinGroup]) -> Tuple[int, int, int, int, int]:
    """Lexicographic routing quality tuple (smaller is strictly better):
    (num_vias, m2_edges, total_planar_edges, num_bends, col_overshoot).
    """
    m2_edges = sum(1 for a, b in route.edges if a[0] == 1 and b[0] == 1)
    planar_edges = sum(1 for a, b in route.edges if a[0] == b[0])

    # Count bends (nodes with 2 orthogonal planar incident edges, or junctions)
    adj: Dict[GridNode, List[GridNode]] = {}
    for a, b in route.edges:
        if a[0] == b[0]:
            adj.setdefault(a, []).append(b)
            adj.setdefault(b, []).append(a)
    bends = 0
    for n, nbs in adj.items():
        if len(nbs) == 2:
            d1 = (nbs[0][1] - n[1], nbs[0][2] - n[2])
            d2 = (nbs[1][1] - n[1], nbs[1][2] - n[2])
            if d1[0] + d2[0] != 0 or d1[1] + d2[1] != 0:
                bends += 1
        elif len(nbs) > 2:
            bends += len(nbs) - 2

    term_cols: List[int] = []
    for grp in groups:
        if grp.kind == "sd":
            term_cols.extend(n[1] for n in grp.fixed_nodes)
    for pp in route.poly_pins:
        term_cols.append(pp.ct_col)
    if term_cols and route.nodes:
        c_lo, c_hi = min(term_cols), max(term_cols)
        overshoot = max(0, c_lo - min(n[1] for n in route.nodes)) + max(0, max(n[1] for n in route.nodes) - c_hi)
    else:
        overshoot = 0

    return (len(route.vias), m2_edges, planar_edges, bends, overshoot)


def _route_single_net(
    net: str,
    groups: List[_PinGroup],
    grid: _OccupancyGrid,
    allow_m2: bool,
    history: Dict[GridNode, float],
    allow_soft_overlap: bool,
    seed_sd_idx: int = 0,
) -> Optional[NetRoute]:
    """Route one net across all its pin-groups using iterative Steiner A*."""
    route = NetRoute(net=net)
    # Track poly pins chosen tentatively during this net's routing (rollback on failure)
    chosen_pins: List[GatePolyPin] = []

    def rollback() -> None:
        for n in route.nodes:
            grid.remove_route_node(n, net)
        for pp in chosen_pins:
            grid.remove_poly_pin(pp)

    # Seed tree with an S/D pin-group first (they are already physically present!)
    sd_groups = [g for g in groups if g.kind == "sd"]
    gate_groups = [g for g in groups if g.kind == "gate"]

    remaining: List[_PinGroup] = []
    if sd_groups:
        s_idx = seed_sd_idx % len(sd_groups)
        seed = sd_groups[s_idx]
        for n in seed.fixed_nodes:
            route.nodes.add(n)
            grid.add_route_node(n, net)
        remaining.extend(sd_groups[:s_idx] + sd_groups[s_idx + 1 :])
        remaining.extend(gate_groups)
    elif gate_groups:
        # Gate-only net (e.g., input A of INVX1/NAND2X1/AOI21X1!)
        # Choose best conflict-free candidate from first gate group (preserving candidate preference order!)
        g0 = gate_groups[0]
        best_cand: Optional[GatePolyPin] = None
        best_score = 1e18
        for idx_c, cand in enumerate(g0.gate_candidates):
            node = (0, cand.ct_col, cand.ct_row)
            if grid.fixed_conflict(node, net) or grid.poly_conflict(cand):
                continue
            r_conf = grid.route_conflicts(node, net)
            if r_conf and not allow_soft_overlap:
                continue
            pref_pen = idx_c * 0.25
            score = len(r_conf) * 250.0 + history.get(node, 0.0) + pref_pen
            if score < best_score:
                best_score = score
                best_cand = cand
        if best_cand is None:
            rollback()
            return None
        node0 = (0, best_cand.ct_col, best_cand.ct_row)
        route.nodes.add(node0)
        grid.add_route_node(node0, net)
        grid.add_poly_pin(best_cand)
        chosen_pins.append(best_cand)
        route.poly_pins.append(best_cand)
        remaining.extend(gate_groups[1:])
    else:
        return route

    # Order remaining groups nearest-first to current tree
    while remaining:
        # Pick remaining group with smallest Manhattan distance to route.nodes
        def grp_dist(grp: _PinGroup) -> float:
            pts = (
                list(grp.fixed_nodes)
                if grp.kind == "sd"
                else [(0, c.ct_col, c.ct_row) for c in grp.gate_candidates]
            )
            if not pts or not route.nodes:
                return 0.0
            return min(
                abs(a[1] - b[1]) + abs(a[2] - b[2])
                for a in route.nodes
                for b in pts
            )

        remaining.sort(key=grp_dist)
        grp = remaining.pop(0)

        targets: Dict[GridNode, Optional[GatePolyPin]] = {}
        if grp.kind == "sd":
            for n in grp.fixed_nodes:
                targets[n] = None
        else:
            for cand in grp.gate_candidates:
                node = (0, cand.ct_col, cand.ct_row)
                if grid.fixed_conflict(node, net) or grid.poly_conflict(cand):
                    continue
                # Keep best candidate per grid node (prefer centered over jog if same node)
                if node not in targets:
                    targets[node] = cand

        res = _astar_connect(
            net=net,
            sources=route.nodes,
            targets=targets,
            grid=grid,
            allow_m2=allow_m2,
            history=history,
            allow_soft_overlap=allow_soft_overlap,
        )
        if res is None:
            rollback()
            return None
        path, chosen_pin = res
        for i, n in enumerate(path):
            route.nodes.add(n)
            grid.add_route_node(n, net)
            if i > 0:
                prev = path[i - 1]
                edge = (prev, n) if prev < n else (n, prev)
                route.edges.add(edge)
                if prev[0] != n[0]:
                    route.vias.add((n[1], n[2]))
        if grp.kind == "sd":
            # Also register all nodes of this S/D bar in route.nodes for future Steiner sharing
            for n in grp.fixed_nodes:
                route.nodes.add(n)
                grid.add_route_node(n, net)
        elif chosen_pin is not None:
            grid.add_poly_pin(chosen_pin)
            chosen_pins.append(chosen_pin)
            route.poly_pins.append(chosen_pin)

    _prune_dead_stubs(route, groups, grid)
    return route


def route_cell(
    cell: CellNetlist,
    pl: PlacementResult,
    tech: TechProfile,
    arch: CellArch,
    plan: Optional[CellPlan] = None,
    max_iters: int = 80,
) -> RouteResult:
    """Route all signal nets of `cell` with DRC-clean Half-CPP PathFinder rip-up-and-reroute."""
    plan = plan or CellPlan(cell_name=cell.name)
    num_cols = 2 * pl.num_slots + 1
    num_rows = len(arch.m1_tracks_y)

    sd_bars, poly_jumpers, net_groups = _build_terminals(cell, pl, tech, arch)

    # Empty cell (e.g. FILL2)
    if not net_groups:
        return RouteResult(
            cell_name=cell.name,
            success=True,
            sd_bars=sd_bars,
            poly_jumpers=poly_jumpers,
            routes={},
            port_access={},
            failed_nets=[],
            diagnostics={"m2_nodes": 0, "vias": 0, "wire_segments": 0, "iterations": 0, "allow_m2": plan.allow_m2},
        )

    ext_port_set = set(cell.signal_ports)
    # Protect EVERY gate-only external signal port (single-pin AND multi-pin inputs like S/A1)
    # with an unobstructed M2 pin-access keepout so internal M2 can never shadow all its M1 access points!
    gate_only_ext_ports = {
        p for p in ext_port_set if p in net_groups and all(g.kind == "gate" for g in net_groups[p])
    }
    grid = _OccupancyGrid(
        num_cols, num_rows, ext_ports=ext_port_set, single_pin_ext_ports=gate_only_ext_ports
    )
    # Pre-populate fixed obstacles (power straps + signal S/D bars)
    for bar in sd_bars:
        for r in bar.tracks:
            grid.add_fixed((0, bar.col, r), bar.net)

    # Pre-populate horizontal poly jumpers in poly occupancy grid
    for pj in poly_jumpers:
        for c in range(2 * pj.slot_left + 1, 2 * pj.slot_right + 2):
            grid.poly_occ.setdefault((c, pj.row), set()).add(pj.net)

    # Order nets: priority_nets first, then single-pin gate contacts (most constrained, aligns inputs!),
    # then external signal ports (e.g. clean M1 output Z/ZN/Q), then internal nets by ascending HPWL!

    def net_sort_key(net: str) -> Tuple[int, int, int, float, str]:
        prio = 0 if net in plan.priority_nets else 1
        grps = net_groups[net]
        is_single_gate = 0 if (len(grps) == 1 and grps[0].kind == "gate") else 1
        is_ext_port = 0 if net in ext_port_set else 1
        cols = []
        for g in grps:
            if g.kind == "sd":
                cols.extend(n[1] for n in g.fixed_nodes)
            else:
                cols.extend(c.gate_col for c in g.gate_candidates[:1])
        span = (max(cols) - min(cols)) if cols else 0
        return (prio, is_single_gate, is_ext_port, float(span), net)

    all_nets = sorted(net_groups.keys(), key=net_sort_key)
    routes: Dict[str, NetRoute] = {}
    history: Dict[GridNode, float] = {}

    def rip_up(net: str) -> None:
        old = routes.pop(net, None)
        if old is None:
            return
        for n in old.nodes:
            grid.remove_route_node(n, net)
        for pp in old.poly_pins:
            grid.remove_poly_pin(pp)
        grid.clear_port_m2_keepout(net)

    # Phase 1: Try strict conflict-free routing first
    failed: List[str] = []
    for net in all_nets:
        r = _route_single_net(net, net_groups[net], grid, plan.allow_m2, history, allow_soft_overlap=False)
        if r is not None:
            routes[net] = r
        else:
            failed.append(net)

    # Phase 2: PathFinder negotiated-congestion rip-up-and-reroute!
    iters_used = 0
    if failed:
        # Initially route failed nets with soft overlap so we detect exact conflict hotspots
        for net in list(failed):
            r = _route_single_net(net, net_groups[net], grid, plan.allow_m2, history, allow_soft_overlap=True)
            if r is not None:
                routes[net] = r

        for it in range(1, max_iters + 1):
            iters_used = it
            # Find all conflicting nodes & nets
            conflicting_nets: Set[str] = set()
            conflict_nodes: Set[GridNode] = set()
            for net, rt in routes.items():
                for n in rt.nodes:
                    others = grid.route_conflicts(n, net)
                    if others or grid.fixed_conflict(n, net):
                        conflicting_nets.add(net)
                        conflicting_nets.update(others)
                        conflict_nodes.add(n)
            # Also include any completely unrouted nets
            missing = [n for n in all_nets if n not in routes]
            if not conflicting_nets and not missing:
                break

            # Bump history ONLY on actual contested nodes (avoid polluting clean adjacent columns!)
            bump = 4.0 + 1.5 * it
            for n in conflict_nodes:
                history[n] = history.get(n, 0.0) + bump
            for cnet in conflicting_nets:
                rt_c = routes.get(cnet)
                if rt_c:
                    for gp in rt_c.poly_pins:
                        gn = (0, gp.ct_col, gp.ct_row)
                        history[gn] = history.get(gn, 0.0) + 2.5

            # Rip up all conflicting & missing nets, rotate their order, and reroute!
            to_reroute = list(missing) + sorted(conflicting_nets)
            # Rotate order slightly across iterations to break symmetries
            if to_reroute:
                shift = it % len(to_reroute)
                to_reroute = to_reroute[shift:] + to_reroute[:shift]

            for net in to_reroute:
                rip_up(net)

            # On later iterations, keep soft overlap until last pass tries strict
            for net in to_reroute:
                r_strict = _route_single_net(
                    net, net_groups[net], grid, plan.allow_m2, history, allow_soft_overlap=False
                )
                if r_strict is not None:
                    routes[net] = r_strict
                else:
                    r_soft = _route_single_net(
                        net, net_groups[net], grid, plan.allow_m2, history, allow_soft_overlap=True
                    )
                    if r_soft is not None:
                        routes[net] = r_soft

            # Check if completely clean now!
            still_bad = any(
                grid.fixed_conflict(n, net) or grid.route_conflicts(n, net)
                for net, rt in routes.items()
                for n in rt.nodes
            ) or (len(routes) < len(all_nets))
            if not still_bad:
                break

    def install(rt: NetRoute) -> None:
        routes[rt.net] = rt
        for n in rt.nodes:
            grid.add_route_node(n, rt.net)
        for pp in rt.poly_pins:
            grid.add_poly_pin(pp)
        if rt.net in grid.single_pin_ext_ports and rt.poly_pins:
            grid.set_port_m2_keepout(rt.net, rt.poly_pins[0].ct_col, rt.poly_pins[0].ct_row)

    # Phase 3: Zero-history rip-up-and-polish pass!
    # Eliminates stale PathFinder detours, unnecessary column overshoot, extra bends, and avoidable M2 vias.
    clean_now = (len(routes) == len(all_nets)) and not any(
        grid.fixed_conflict(n, net) or grid.route_conflicts(n, net)
        for net, rt in routes.items()
        for n in rt.nodes
    )
    if clean_now:
        empty_hist: Dict[GridNode, float] = {}
        for _sweep in range(4):
            improved = False
            # Polish multi-pin nets worst-first (most vias/M2/edges first)
            multi_nets = [n for n in all_nets if len(net_groups[n]) > 1]
            multi_nets.sort(key=lambda n: _route_quality(routes[n], net_groups[n]), reverse=True)
            for net in multi_nets:
                old_rt = routes[net]
                old_q = _route_quality(old_rt, net_groups[net])
                grps = net_groups[net]
                sd_cnt = sum(1 for g in grps if g.kind == "sd")
                seed_indices = range(max(1, sd_cnt))
                rip_up(net)

                best_rt: Optional[NetRoute] = None
                best_q = old_q
                # Try M1-only first whenever current route uses M2!
                m2_modes = [False, True] if (plan.allow_m2 and old_q[0] > 0) else [plan.allow_m2]
                for try_m2 in m2_modes:
                    for s_idx in seed_indices:
                        cand_rt = _route_single_net(
                            net, grps, grid, try_m2, empty_hist, allow_soft_overlap=False, seed_sd_idx=s_idx
                        )
                        if cand_rt is None:
                            continue
                        cand_q = _route_quality(cand_rt, grps)
                        # Remove tentative cand from grid before testing next seed
                        for n in cand_rt.nodes:
                            grid.remove_route_node(n, net)
                        for pp in cand_rt.poly_pins:
                            grid.remove_poly_pin(pp)
                        grid.clear_port_m2_keepout(net)
                        if cand_q < best_q:
                            best_q = cand_q
                            best_rt = cand_rt
                    if best_rt is not None and not try_m2 and old_q[0] > 0:
                        break  # Successfully eliminated M2!

                if best_rt is not None:
                    install(best_rt)
                    improved = True
                else:
                    install(old_rt)

            # Also try snapping any single-pin gate net displaced during Phase 2 back to a cleaner track
            single_gate_nets = [
                n for n in all_nets if len(net_groups[n]) == 1 and net_groups[n][0].kind == "gate"
            ]
            for net in single_gate_nets:
                old_rt = routes[net]
                g0 = net_groups[net][0]
                old_pin = old_rt.poly_pins[0] if old_rt.poly_pins else None
                old_rank = g0.gate_candidates.index(old_pin) if (old_pin in g0.gate_candidates) else 999
                if old_rank == 0:
                    continue
                rip_up(net)
                cand_rt = _route_single_net(net, [g0], grid, False, empty_hist, allow_soft_overlap=False)
                if cand_rt is not None and cand_rt.poly_pins:
                    new_rank = g0.gate_candidates.index(cand_rt.poly_pins[0]) if (cand_rt.poly_pins[0] in g0.gate_candidates) else 999
                    if new_rank < old_rank:
                        routes[net] = cand_rt
                        improved = True
                        continue
                    # Rollback tentative cand
                    for n in cand_rt.nodes:
                        grid.remove_route_node(n, net)
                    for pp in cand_rt.poly_pins:
                        grid.remove_poly_pin(pp)
                    grid.clear_port_m2_keepout(net)
                install(old_rt)

            if not improved:
                break

    # Final verification of zero conflicts & complete net coverage
    final_failed: Set[str] = set()
    for net in all_nets:
        if net not in routes:
            final_failed.add(net)
            continue
        for n in routes[net].nodes:
            if grid.fixed_conflict(n, net) or grid.route_conflicts(n, net):
                final_failed.add(net)
                break

    # Choose clean PnR port access coordinates for every external signal port
    # (Playbook rule: avoid choosing an M1 pin location shadowed by foreign M2!)
    foreign_m2_by_net: Dict[str, Set[Tuple[int, int]]] = {}
    all_m2_pos: Dict[Tuple[int, int], Set[str]] = {}
    for net, rt in routes.items():
        for lay, col, row in rt.nodes:
            if lay == 1:
                all_m2_pos.setdefault((col, row), set()).add(net)

    port_access: Dict[str, Tuple[int, int, int]] = {}
    for pname in cell.signal_ports:
        rt = routes.get(pname)
        if rt and rt.nodes:
            m1_nodes = [n for n in rt.nodes if n[0] == 0]
            # Prefer unobstructed M1 nodes (no foreign M2 overhead) near middle tracks
            clear_m1 = [
                n for n in m1_nodes
                if not any(o != pname for o in all_m2_pos.get((n[1], n[2]), ()))
            ]
            pool = clear_m1 if clear_m1 else (m1_nodes if m1_nodes else list(rt.nodes))
            mid_r = len(arch.m1_tracks_y) / 2.0
            best_node = min(pool, key=lambda n: (abs(n[2] - mid_r), n[1]))
            port_access[pname] = best_node

    m2_nodes = sum(1 for rt in routes.values() for n in rt.nodes if n[0] == 1)
    total_vias = sum(len(rt.vias) for rt in routes.values())
    total_edges = sum(len(rt.edges) for rt in routes.values())

    return RouteResult(
        cell_name=cell.name,
        success=(len(final_failed) == 0),
        sd_bars=sd_bars,
        poly_jumpers=poly_jumpers,
        routes=routes,
        port_access=port_access,
        failed_nets=sorted(final_failed),
        diagnostics={
            "m2_nodes": m2_nodes,
            "vias": total_vias,
            "wire_segments": total_edges,
            "iterations": iters_used,
            "allow_m2": plan.allow_m2,
        },
    )
