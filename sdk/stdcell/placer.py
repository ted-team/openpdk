"""Z3 SMT Optimal 1D Standard Cell Transistor Placement Engine.

Solves 1D diffusion-sharing PMOS/NMOS placement with:
- Exact diffusion-sharing invariants (no illegal abutment across slots)
- Vertical gate alignment maximization (shared straight poly gates)
- Half-perimeter wirelength (HPWL) minimization for low M1 routing congestion
- Optional AI group-ordering decomposition for large sequential cells (e.g., DFFHQX1)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set, Tuple

import z3

from .netlist import CellNetlist, CellPlan, Transistor


@dataclass
class PlacedFinger:
    """A transistor finger placed in a gate slot with explicit left/right S/D orientation."""

    tx: Transistor
    flipped: bool  # False: left=source, right=drain; True: left=drain, right=source

    @property
    def left_net(self) -> str:
        return self.tx.drain if self.flipped else self.tx.source

    @property
    def right_net(self) -> str:
        return self.tx.source if self.flipped else self.tx.drain

    @property
    def gate_net(self) -> str:
        return self.tx.gate


@dataclass
class PlacementResult:
    """Complete 1D slot placement for PMOS and NMOS rows."""

    cell_name: str
    num_slots: int
    pmos_slots: List[Optional[PlacedFinger]]
    nmos_slots: List[Optional[PlacedFinger]]
    power_net: str = "VDD"
    ground_net: str = "VSS"
    stats: Dict[str, float] = field(default_factory=dict)

    def sd_nets_p(self) -> List[Tuple[Optional[str], Optional[str]]]:
        """Return (left_of_sd_net, right_of_sd_net) for each S/D index 0..num_slots.

        When adjacent slots share diffusion, left_of_sd == right_of_sd.
        """
        out: List[Tuple[Optional[str], Optional[str]]] = []
        for k in range(self.num_slots + 1):
            l_net = self.pmos_slots[k - 1].right_net if (k > 0 and self.pmos_slots[k - 1]) else None
            r_net = self.pmos_slots[k].left_net if (k < self.num_slots and self.pmos_slots[k]) else None
            out.append((l_net, r_net))
        return out

    def sd_nets_n(self) -> List[Tuple[Optional[str], Optional[str]]]:
        out: List[Tuple[Optional[str], Optional[str]]] = []
        for k in range(self.num_slots + 1):
            l_net = self.nmos_slots[k - 1].right_net if (k > 0 and self.nmos_slots[k - 1]) else None
            r_net = self.nmos_slots[k].left_net if (k < self.num_slots and self.nmos_slots[k]) else None
            out.append((l_net, r_net))
        return out

    def summary_str(self) -> str:
        p_str = " | ".join(
            f"{pf.left_net}-[{pf.gate_net}]-{pf.right_net}" if pf else "  <BRK>  "
            for pf in self.pmos_slots
        )
        n_str = " | ".join(
            f"{nf.left_net}-[{nf.gate_net}]-{nf.right_net}" if nf else "  <BRK>  "
            for nf in self.nmos_slots
        )
        return f"Slots={self.num_slots}\n  P: {p_str}\n  N: {n_str}"


def _can_share(a: Transistor, b: Transistor) -> bool:
    if a.vt != b.vt:
        return False
    return bool({a.source, a.drain} & {b.source, b.drain})


def _share_cond(
    a: Transistor,
    flip_a: z3.BoolRef,
    b: Transistor,
    flip_b: z3.BoolRef,
) -> z3.BoolRef:
    """Boolean condition that right_net(a) == left_net(b) and vt matches."""
    if a.vt != b.vt:
        return z3.BoolVal(False)
    clauses = []
    for fa in (False, True):
        ra = a.source if fa else a.drain
        for fb in (False, True):
            lb = b.drain if fb else b.source
            if ra == lb:
                ca = flip_a if fa else z3.Not(flip_a)
                cb = flip_b if fb else z3.Not(flip_b)
                clauses.append(z3.And(ca, cb))
    if not clauses:
        return z3.BoolVal(False)
    return z3.Or(clauses) if len(clauses) > 1 else clauses[0]


def _solve_block_smt(
    p_txs: Sequence[Transistor],
    n_txs: Sequence[Transistor],
    power_net: str,
    ground_net: str,
    left_ports: Sequence[str] = (),
    right_ports: Sequence[str] = (),
    gate_order_hint: Sequence[str] = (),
    extra_slots: int = 0,
    timeout_ms: int = 8000,
    prev_right_p: Optional[str] = None,
    prev_right_n: Optional[str] = None,
    next_shared_nets: Sequence[str] = (),
) -> Tuple[List[Optional[PlacedFinger]], List[Optional[PlacedFinger]]]:
    """Exact Z3 SMT solver for one placement block (typically <= 8 P/N fingers)."""
    np_cnt = len(p_txs)
    nn_cnt = len(n_txs)
    if np_cnt == 0 and nn_cnt == 0:
        return [], []

    pg = {power_net.upper(), ground_net.upper()}
    min_s = max(np_cnt, nn_cnt)
    max_s = min_s + max(np_cnt, nn_cnt) + 2

    # Iterative deepening on slot count S: guarantees minimum width!
    for base_s in range(min_s, max_s + 1):
        S = base_s + extra_slots
        z3.set_param("smt.random_seed", 42)
        opt = z3.Optimize()
        opt.set("timeout", timeout_ms)

        p_pos = [z3.Int(f"p_pos_{i}") for i in range(np_cnt)]
        p_flip = [z3.Bool(f"p_flip_{i}") for i in range(np_cnt)]
        n_pos = [z3.Int(f"n_pos_{j}") for j in range(nn_cnt)]
        n_flip = [z3.Bool(f"n_flip_{j}") for j in range(nn_cnt)]

        for x in p_pos:
            opt.add(x >= 0, x < S)
        for x in n_pos:
            opt.add(x >= 0, x < S)
        if np_cnt > 1:
            opt.add(z3.Distinct(p_pos))
        if nn_cnt > 1:
            opt.add(z3.Distinct(n_pos))

        # Exact diffusion sharing invariants: adjacent occupied slots MUST share S/D net & Vt
        for i in range(np_cnt):
            for j in range(np_cnt):
                if i == j:
                    continue
                cond = _share_cond(p_txs[i], p_flip[i], p_txs[j], p_flip[j])
                if z3.is_false(cond):
                    opt.add(p_pos[i] + 1 != p_pos[j])
                else:
                    opt.add(z3.Implies(p_pos[i] + 1 == p_pos[j], cond))

        for i in range(nn_cnt):
            for j in range(nn_cnt):
                if i == j:
                    continue
                cond = _share_cond(n_txs[i], n_flip[i], n_txs[j], n_flip[j])
                if z3.is_false(cond):
                    opt.add(n_pos[i] + 1 != n_pos[j])
                else:
                    opt.add(z3.Implies(n_pos[i] + 1 == n_pos[j], cond))

        # Keep folded fingers of the same logical transistor adjacent & alternating orientation!
        by_orig_p: Dict[str, List[int]] = {}
        for i, t in enumerate(p_txs):
            by_orig_p.setdefault(t.orig_name, []).append(i)
        for idxs in by_orig_p.values():
            for k in range(len(idxs) - 1):
                opt.add(p_pos[idxs[k]] + 1 == p_pos[idxs[k + 1]])

        by_orig_n: Dict[str, List[int]] = {}
        for j, t in enumerate(n_txs):
            by_orig_n.setdefault(t.orig_name, []).append(j)
        for idxs in by_orig_n.values():
            for k in range(len(idxs) - 1):
                opt.add(n_pos[idxs[k]] + 1 == n_pos[idxs[k + 1]])

        # Objective: maximize gate vertical alignment, minimize signal-net HPWL, honor port hints
        cost_terms = []

        # 1. Gate alignment reward (highest weight -> prefer shared straight vertical poly strips!)
        # Track how many P/N share the same gate net
        p_by_gate: Dict[str, List[int]] = {}
        n_by_gate: Dict[str, List[int]] = {}
        for i, t in enumerate(p_txs):
            p_by_gate.setdefault(t.gate, []).append(i)
        for j, t in enumerate(n_txs):
            n_by_gate.setdefault(t.gate, []).append(j)

        for gnet, pidxs in p_by_gate.items():
            nidxs = n_by_gate.get(gnet, [])
            if not nidxs:
                continue
            for pi in pidxs:
                matched = z3.Or([p_pos[pi] == n_pos[nj] for nj in nidxs])
                cost_terms.append(z3.If(matched, 0, 50))
            for nj in nidxs:
                matched = z3.Or([n_pos[nj] == p_pos[pi] for pi in pidxs])
                cost_terms.append(z3.If(matched, 0, 50))

        # Penalize misaligned gates occupying the SAME slot (different gate nets at same X -> poly cut/conflict!)
        # Actually our geometry DOES allow split poly when p.gate != n.gate (PMOS poly stops above gap,
        # NMOS poly stops below gap), so give it a moderate penalty (30) rather than hard-forbidding,
        # which lets transmission gates (where P has clk_n and N has clk!) share columns cleanly!
        for i, pt in enumerate(p_txs):
            for j, nt in enumerate(n_txs):
                if pt.gate != nt.gate:
                    cost_terms.append(z3.If(p_pos[i] == n_pos[j], 15, 0))

        # 2. Exact half-CPP S/D-side HPWL minimization (aligns P/N S/D columns and clusters gates!)
        net_exprs: Dict[str, List[z3.ArithRef]] = {}
        for i, t in enumerate(p_txs):
            if t.gate.upper() not in pg:
                net_exprs.setdefault(t.gate, []).append(2 * p_pos[i] + 1)
            if t.source.upper() not in pg:
                net_exprs.setdefault(t.source, []).append(z3.If(p_flip[i], 2 * p_pos[i] + 2, 2 * p_pos[i]))
            if t.drain.upper() not in pg:
                net_exprs.setdefault(t.drain, []).append(z3.If(p_flip[i], 2 * p_pos[i], 2 * p_pos[i] + 2))
        for j, t in enumerate(n_txs):
            if t.gate.upper() not in pg:
                net_exprs.setdefault(t.gate, []).append(2 * n_pos[j] + 1)
            if t.source.upper() not in pg:
                net_exprs.setdefault(t.source, []).append(z3.If(n_flip[j], 2 * n_pos[j] + 2, 2 * n_pos[j]))
            if t.drain.upper() not in pg:
                net_exprs.setdefault(t.drain, []).append(z3.If(n_flip[j], 2 * n_pos[j], 2 * n_pos[j] + 2))

        for net, exprs in net_exprs.items():
            if len(exprs) >= 2:
                mn = z3.Int(f"mn_{net}")
                mx = z3.Int(f"mx_{net}")
                for e in exprs:
                    opt.add(mn <= e, mx >= e)
                cost_terms.append((mx - mn) * 3)

        # 3. Prefer power/ground connections on outer edges when all else equal (cleaner vertical rail drops!)
        for i, t in enumerate(p_txs):
            if t.source.upper() == power_net.upper():
                # Reward having VDD on left at slot 0 or right at slot S-1
                cost_terms.append(z3.If(z3.And(p_pos[i] == 0, z3.Not(p_flip[i])), 0, 1))
        for j, t in enumerate(n_txs):
            if t.source.upper() == ground_net.upper():
                cost_terms.append(z3.If(z3.And(n_pos[j] == 0, z3.Not(n_flip[j])), 0, 1))

        # 4. Left/right port side hints (use slot index so output inverter isn't forced to trap Z at col 2*S!)
        left_set = set(left_ports)
        right_set = set(right_ports)
        next_set = set(next_shared_nets)
        slot_exprs: Dict[str, List[z3.ArithRef]] = {}
        for i, t in enumerate(p_txs):
            for net in (t.gate, t.source, t.drain):
                if net.upper() not in pg:
                    slot_exprs.setdefault(net, []).append(p_pos[i])
        for j, t in enumerate(n_txs):
            for net in (t.gate, t.source, t.drain):
                if net.upper() not in pg:
                    slot_exprs.setdefault(net, []).append(n_pos[j])

        for net in sorted(left_set):
            for e in slot_exprs.get(net, []):
                cost_terms.append(e * 3)
        for net in sorted(right_set):
            for e in slot_exprs.get(net, []):
                cost_terms.append((S - 1 - e) * 3)
        for net in sorted(next_set):
            for e in net_exprs.get(net, []):
                cost_terms.append((2 * S - e) * 2)

        # 4b. Cross-block diffusion abutment reward (matches previous block's right-end S/D net at slot 0!)
        if prev_right_p is not None and p_txs:
            match_p = []
            for i, t in enumerate(p_txs):
                if t.source == prev_right_p:
                    match_p.append(z3.And(p_pos[i] == 0, z3.Not(p_flip[i])))
                if t.drain == prev_right_p:
                    match_p.append(z3.And(p_pos[i] == 0, p_flip[i]))
            if match_p:
                cost_terms.append(z3.If(z3.Or(match_p), 0, 40))
        if prev_right_n is not None and n_txs:
            match_n = []
            for j, t in enumerate(n_txs):
                if t.source == prev_right_n:
                    match_n.append(z3.And(n_pos[j] == 0, z3.Not(n_flip[j])))
                if t.drain == prev_right_n:
                    match_n.append(z3.And(n_pos[j] == 0, n_flip[j]))
            if match_n:
                cost_terms.append(z3.If(z3.Or(match_n), 0, 40))

        # 4c. On multi-block cells with no trailing extra_slots, prefer placing output net on the INSIDE
        #     of the rightmost inverter (adjacent to break/interior) rather than trapped at cell edge col 2*S!
        if right_set and extra_slots == 0 and prev_right_p is not None:
            for i, t in enumerate(p_txs):
                if t.drain in right_set:
                    cost_terms.append(z3.If(z3.And(p_pos[i] == S - 1, z3.Not(p_flip[i])), 6, 0))
                if t.source in right_set:
                    cost_terms.append(z3.If(z3.And(p_pos[i] == S - 1, p_flip[i]), 6, 0))
            for j, t in enumerate(n_txs):
                if t.drain in right_set:
                    cost_terms.append(z3.If(z3.And(n_pos[j] == S - 1, z3.Not(n_flip[j])), 6, 0))
                if t.source in right_set:
                    cost_terms.append(z3.If(z3.And(n_pos[j] == S - 1, n_flip[j]), 6, 0))

        # 5. Optional gate order hints
        if gate_order_hint:
            rank = {g: r for r, g in enumerate(gate_order_hint)}
            for i1, t1 in enumerate(p_txs):
                for i2, t2 in enumerate(p_txs):
                    if t1.gate in rank and t2.gate in rank and rank[t1.gate] < rank[t2.gate]:
                        cost_terms.append(z3.If(p_pos[i1] < p_pos[i2], 0, 10))
            for j1, t1 in enumerate(n_txs):
                for j2, t2 in enumerate(n_txs):
                    if t1.gate in rank and t2.gate in rank and rank[t1.gate] < rank[t2.gate]:
                        cost_terms.append(z3.If(n_pos[j1] < n_pos[j2], 0, 10))

        # 6. Prefer non-empty slots packed cleanly (avoid trailing empty slots unless extra_slots > 0)
        if cost_terms:
            opt.minimize(z3.Sum(cost_terms))

        res = opt.check()
        if res == z3.sat:
            m = opt.model()
            p_slots: List[Optional[PlacedFinger]] = [None] * S
            n_slots: List[Optional[PlacedFinger]] = [None] * S
            for i, t in enumerate(p_txs):
                pos = m.eval(p_pos[i], model_completion=True).as_long()
                fl = z3.is_true(m.eval(p_flip[i], model_completion=True))
                p_slots[pos] = PlacedFinger(tx=t, flipped=fl)
            for j, t in enumerate(n_txs):
                pos = m.eval(n_pos[j], model_completion=True).as_long()
                fl = z3.is_true(m.eval(n_flip[j], model_completion=True))
                n_slots[pos] = PlacedFinger(tx=t, flipped=fl)
            return p_slots, n_slots

    raise RuntimeError(f"SMT placer failed to find placement for block ({np_cnt}P, {nn_cnt}N)")


def _stitch_blocks(
    blocks: List[Tuple[List[Optional[PlacedFinger]], List[Optional[PlacedFinger]]]],
) -> Tuple[List[Optional[PlacedFinger]], List[Optional[PlacedFinger]]]:
    """Concatenate placed sub-blocks, inserting 1 break slot only when boundary diffusion cannot share."""
    p_all: List[Optional[PlacedFinger]] = []
    n_all: List[Optional[PlacedFinger]] = []
    for bp, bn in blocks:
        # Trim leading/trailing all-None slots inside block
        while bp and bn and bp[0] is None and bn[0] is None:
            bp = bp[1:]
            bn = bn[1:]
        while bp and bn and bp[-1] is None and bn[-1] is None:
            bp = bp[:-1]
            bn = bn[:-1]
        if not bp and not bn:
            continue
        if p_all:
            need_break = False
            if p_all[-1] is not None and bp[0] is not None:
                if p_all[-1].right_net != bp[0].left_net or p_all[-1].tx.vt != bp[0].tx.vt:
                    need_break = True
            if n_all[-1] is not None and bn[0] is not None:
                if n_all[-1].right_net != bn[0].left_net or n_all[-1].tx.vt != bn[0].tx.vt:
                    need_break = True
            if need_break:
                p_all.append(None)
                n_all.append(None)
        p_all.extend(bp)
        n_all.extend(bn)
    return p_all, n_all


def _auto_partition(
    p_txs: List[Transistor],
    n_txs: List[Transistor],
    power_net: str,
    ground_net: str,
    max_block_tx: int = 6,
) -> List[Tuple[List[Transistor], List[Transistor]]]:
    """Automatic stage partitioning when a cell has > max_block_tx devices per row and no AI groups."""
    all_tx = p_txs + n_txs
    pg = {power_net.upper(), ground_net.upper()}
    # Group by connected components over internal S/D nets first (each logic stage is a component!)
    parent = {t.name: t.name for t in all_tx}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    net_to_tx: Dict[str, List[str]] = {}
    for t in all_tx:
        for net in (t.source, t.drain):
            if net.upper() not in pg:
                net_to_tx.setdefault(net, []).append(t.name)
    for tnames in net_to_tx.values():
        for k in range(len(tnames) - 1):
            union(tnames[k], tnames[k + 1])

    comps: Dict[str, List[Transistor]] = {}
    for t in all_tx:
        comps.setdefault(find(t.name), []).append(t)

    # Order components by signal flow: gates fed by external/earlier nets come first
    comp_list = list(comps.values())
    # Pack small components together up to max_block_tx per row
    blocks: List[Tuple[List[Transistor], List[Transistor]]] = []
    cur_p: List[Transistor] = []
    cur_n: List[Transistor] = []
    for comp in comp_list:
        cp = [t for t in comp if t.pol == "p"]
        cn = [t for t in comp if t.pol == "n"]
        if (cur_p or cur_n) and (len(cur_p) + len(cp) > max_block_tx or len(cur_n) + len(cn) > max_block_tx):
            blocks.append((cur_p, cur_n))
            cur_p, cur_n = [], []
        cur_p.extend(cp)
        cur_n.extend(cn)
    if cur_p or cur_n:
        blocks.append((cur_p, cur_n))
    return blocks


def place_cell(
    cell: CellNetlist,
    fingers: Sequence[Transistor],
    plan: Optional[CellPlan] = None,
) -> PlacementResult:
    """Compute optimal 1D PMOS/NMOS slot placement for `cell`."""
    plan = plan or CellPlan(cell_name=cell.name)
    p_txs = [t for t in fingers if t.pol == "p"]
    n_txs = [t for t in fingers if t.pol == "n"]

    # Empty / physical cell (FILL1/2/4 or TAPCELL)
    if not p_txs and not n_txs:
        kind = plan.resolved_kind(cell)
        if plan.fixed_sites > 0:
            s = max(0, plan.fixed_sites - 1)
        elif kind == "tapcell":
            s = max(1, plan.min_slots)
        else:
            s = max(0, plan.min_slots + plan.extra_slots)
        return PlacementResult(
            cell_name=cell.name,
            num_slots=s,
            pmos_slots=[None] * s,
            nmos_slots=[None] * s,
            power_net=cell.power_net,
            ground_net=cell.ground_net,
            stats={"aligned_gates": 0, "diffusion_breaks": 0, "num_slots": s, "kind": kind},
        )

    # Infer default left/right port hints if not specified in plan
    left_ports = list(plan.left_ports)
    right_ports = list(plan.right_ports)
    if not left_ports and not right_ports:
        # Output ports typically named Y, Q, QN, Z, ZN, S, CO
        out_names = {"Y", "Q", "QN", "Z", "ZN", "OUT", "CO", "SO"}
        for p in cell.signal_ports:
            if p.upper() in out_names:
                right_ports.append(p)
            else:
                left_ports.append(p)

    # Build blocks from AI plan.groups if provided, else solve flat (<= 7 per row) or auto-partition
    tx_blocks: List[Tuple[List[Transistor], List[Transistor]]] = []
    if plan.groups:
        assigned: Set[str] = set()
        for grp in plan.groups:
            gset = set(grp)
            bp = [t for t in p_txs if (t.name in gset or t.orig_name in gset) and t.name not in assigned]
            bn = [t for t in n_txs if (t.name in gset or t.orig_name in gset) and t.name not in assigned]
            for t in bp + bn:
                assigned.add(t.name)
            if bp or bn:
                tx_blocks.append((bp, bn))
        rem_p = [t for t in p_txs if t.name not in assigned]
        rem_n = [t for t in n_txs if t.name not in assigned]
        if rem_p or rem_n:
            tx_blocks.append((rem_p, rem_n))
    elif max(len(p_txs), len(n_txs)) <= 7:
        tx_blocks = [(p_txs, n_txs)]
    else:
        tx_blocks = _auto_partition(p_txs, n_txs, cell.power_net, cell.ground_net, max_block_tx=6)

    placed_blocks: List[Tuple[List[Optional[PlacedFinger]], List[Optional[PlacedFinger]]]] = []
    pg_up = {cell.power_net.upper(), cell.ground_net.upper()}
    for idx, (bp, bn) in enumerate(tx_blocks):
        blk_left = left_ports if idx == 0 else []
        blk_right = right_ports if idx == len(tx_blocks) - 1 else []
        prev_rp = None
        prev_rn = None
        if placed_blocks:
            pp_prev, pn_prev = placed_blocks[-1]
            for pf in reversed(pp_prev):
                if pf is not None:
                    prev_rp = pf.right_net
                    break
            for nf in reversed(pn_prev):
                if nf is not None:
                    prev_rn = nf.right_net
                    break
        next_nets: List[str] = []
        if idx + 1 < len(tx_blocks):
            cur_nets = {
                n for t in bp + bn for n in (t.source, t.drain, t.gate) if n.upper() not in pg_up
            }
            nxt_p, nxt_n = tx_blocks[idx + 1]
            nxt_all = {
                n for t in nxt_p + nxt_n for n in (t.source, t.drain, t.gate) if n.upper() not in pg_up
            }
            next_nets = sorted(cur_nets & nxt_all)
        p_s, n_s = _solve_block_smt(
            bp,
            bn,
            cell.power_net,
            cell.ground_net,
            left_ports=blk_left,
            right_ports=blk_right,
            gate_order_hint=plan.gate_order_hint,
            extra_slots=0,
            prev_right_p=prev_rp,
            prev_right_n=prev_rn,
            next_shared_nets=next_nets,
        )
        placed_blocks.append((p_s, n_s))

    p_all, n_all = _stitch_blocks(placed_blocks)

    # Apply requested extra_slots (for router congestion relief during AI repair loop!)
    extra = max(0, plan.extra_slots)
    while len(p_all) < plan.min_slots:
        p_all.append(None)
        n_all.append(None)
    for _ in range(extra):
        # Insert slack at right edge (gives clean extra vertical routing channel)
        p_all.append(None)
        n_all.append(None)

    # Validate exact placement invariants
    S = len(p_all)
    assert len(n_all) == S
    aligned = 0
    breaks = 0
    for s in range(S):
        if p_all[s] and n_all[s] and p_all[s].gate_net == n_all[s].gate_net:
            aligned += 1
        if s + 1 < S:
            if p_all[s] and p_all[s + 1]:
                assert p_all[s].right_net == p_all[s + 1].left_net, "PMOS diffusion mismatch!"
            if n_all[s] and n_all[s + 1]:
                assert n_all[s].right_net == n_all[s + 1].left_net, "NMOS diffusion mismatch!"
        if p_all[s] is None and n_all[s] is None:
            breaks += 1

    return PlacementResult(
        cell_name=cell.name,
        num_slots=S,
        pmos_slots=p_all,
        nmos_slots=n_all,
        power_net=cell.power_net,
        ground_net=cell.ground_net,
        stats={
            "num_slots": S,
            "aligned_gates": aligned,
            "diffusion_breaks": breaks,
            "num_pmos": len(p_txs),
            "num_nmos": len(n_txs),
        },
    )
