"""Generalized 54-cell BWP12T Standard Cell Library Source Generator for any OpenPDK node.

Generates consistent, node-sized library sources from an OpenPDK `TechProfile` and `CellArch`:
  - `<tech>_cells.cdl`  (54 subcircuits: physical, tie, inv/buf/clk/delay, basic, AOI/OAI, XOR/MUX, arithmetic, sequential)
  - `<tech>_plans.json` (symbolic placement/grouping plans)
  - `<tech>_spec.json`  (unified Liberty / LEF / Verilog / Spectre characterization catalog)
"""

from __future__ import annotations

import itertools
import json
from pathlib import Path
from typing import Callable, Dict, List, Sequence, Tuple

from .tech import CellArch, TechProfile, snap_floor, snap_nearest


def _clamp_w(val: float, lo: float, hi: float, grid: float) -> str:
    w = snap_nearest(max(lo, min(hi, val)), grid)
    if w < lo - 1e-12:
        w = snap_nearest(lo, grid)
    if w > hi + 1e-12:
        w = snap_nearest(hi, grid)
    return f"{w:.4f}".rstrip("0").rstrip(".") + "u"


def _fmt_l(val: float, grid: float) -> str:
    v = snap_nearest(val, grid)
    return f"{v:.4f}".rstrip("0").rstrip(".") + "u"


def _tt(inputs: Sequence[str], fn: Callable[..., int]) -> List[list]:
    rows = []
    for bits in itertools.product((0, 1), repeat=len(inputs)):
        rows.append([list(bits), int(fn(*bits))])
    return rows


def _tt_multi(inputs: Sequence[str], fn: Callable[..., Tuple[int, ...]]) -> List[list]:
    rows = []
    for bits in itertools.product((0, 1), repeat=len(inputs)):
        rows.append([list(bits), [int(x) for x in fn(*bits)]])
    return rows


def generate_library_sources(
    tech: TechProfile,
    arch: CellArch,
    out_dir: str | Path,
) -> Tuple[Path, Path, Path]:
    """Generate `<tech>_cells.cdl`, `<tech>_plans.json`, and `<tech>_spec.json` in `out_dir`."""
    g = arch.grid
    min_wf = arch.min_wf
    wn_max = arch.w_n_max
    wp_max = arch.w_p_max

    L = _fmt_l(arch.l_min, g)
    # Rule-derived maximum DRC-clean gate length inside a single half_cpp slot (half-L on grid!)
    ct_w = tech.rule("CT.W", 0.06)
    po_s_ct = tech.rule("PO.S.CT", 0.04)
    od_ext_po = tech.rule("OD.EXT.PO", 0.11)
    od_s_po = tech.rule("OD.S.PO", 0.03)
    po_s = tech.rule("PO.S", 0.08)
    max_l_dly = min(
        2.0 * arch.l_min,
        2.0 * (arch.half_cpp - po_s_ct) - ct_w,
        2.0 * (arch.half_cpp + arch.od_endcap_from_ct - od_ext_po),
        2.0 * (arch.cpp - po_s) - arch.l_min,
        2.0 * arch.half_cpp - od_ext_po - od_s_po,
    )
    l_dly_val = max(arch.l_min, snap_floor(max_l_dly, 2.0 * g))
    L_DLY = _fmt_l(l_dly_val, g)

    # Mild PMOS width boost on higher-beta nodes (180nm..40nm) to keep rise/fall balanced inside 12T
    p_boost = min(1.22, max(1.0, tech.beta_ratio / 1.45))

    WN_DLY = _clamp_w(0.22 * wn_max, min_wf, wn_max, g)
    WP_DLY = _clamp_w(0.22 * wp_max, min_wf, wp_max, g)
    WN_FB = _clamp_w(0.28 * wn_max, min_wf, wn_max, g)
    WP_FB = _clamp_w(0.28 * wp_max, min_wf, wp_max, g)
    WN_SM = _clamp_w(0.37 * wn_max, min_wf, wn_max, g)
    WP_SM = _clamp_w(0.35 * p_boost * wp_max, min_wf, 0.72 * wp_max, g)
    WN_MD = _clamp_w(0.50 * wn_max, min_wf, wn_max, g)
    WP_MD = _clamp_w(0.48 * p_boost * wp_max, min_wf, 0.80 * wp_max, g)
    WN = _clamp_w(0.65 * wn_max, min_wf, wn_max, g)
    WP = _clamp_w(0.58 * p_boost * wp_max, min_wf, 0.86 * wp_max, g)
    WN_ST2 = _clamp_w(0.74 * wn_max, min_wf, wn_max, g)
    WP_ST2 = _clamp_w(0.74 * wp_max, min_wf, wp_max, g)
    WN_ST3 = _clamp_w(0.82 * wn_max, min_wf, wn_max, g)
    WP_ST3 = _clamp_w(0.82 * wp_max, min_wf, wp_max, g)
    WN_ST4 = _clamp_w(0.90 * wn_max, min_wf, wn_max, g)
    WP_ST4 = _clamp_w(0.90 * wp_max, min_wf, wp_max, g)

    lib_tag = f"{tech.name}_bwp{arch.num_tracks}t" if arch.bwp else f"{tech.name}_{arch.num_tracks}t"

    cdl_blocks: List[str] = [
        f"* Native 54-Cell Standard Cell Library for OpenPDK {tech.name} "
        f"(L={L}, VDD={tech.vdd:.2f}V, {arch.num_tracks}T BWP Tapless)",
        f"* Node-derived sizing: Wn={WN}, Wp={WP}, Wn_fb={WN_FB}, Wp_fb={WP_FB}, beta_ratio={tech.beta_ratio:.2f}.",
        "",
    ]
    plans: Dict[str, dict] = {}
    specs: Dict[str, dict] = {}

    def add_cell(
        name: str,
        ports: Sequence[str],
        tx_lines: Sequence[str],
        plan: dict,
        spec: dict,
    ) -> None:
        blk = [f".SUBCKT {name} {' '.join(ports)} VDD VSS"]
        blk.extend(tx_lines)
        blk.append(f".ENDS {name}")
        blk.append("")
        cdl_blocks.append("\n".join(blk))
        plans[name] = plan
        specs[name] = spec

    # =========================================================================
    # 1. Physical & Tie Cells (7)
    # =========================================================================
    for sites in (1, 2, 4, 8):
        cname = f"FILL{sites}"
        add_cell(
            cname, [], [],
            plan={"cell_kind": "filler", "fixed_sites": sites, "notes": f"{sites}-site BWP physical filler cell."},
            spec={
                "category": "physical", "lef_class": "CORE SPACER", "footprint": "fill",
                "drive": 0.0, "dont_use": True, "dont_touch": True, "is_filler": True,
                "pins": {},
            },
        )

    add_cell(
        "TAPCELL", [], [],
        plan={
            "cell_kind": "tapcell",
            "fixed_sites": arch.tapcell_sites,
            "notes": f"{arch.tapcell_sites}-site BWP physical P+/N+ well/substrate tap cell.",
        },
        spec={
            "category": "physical", "lef_class": "CORE WELLTAP", "footprint": "tapcell",
            "drive": 0.0, "dont_use": True, "dont_touch": True, "is_tapcell": True,
            "pins": {},
        },
    )

    add_cell(
        "TIEH", ["Z"],
        [
            f"MN0 net_g net_g VSS VSS nch W={WN} L={L}",
            f"MP0 Z net_g VDD VDD pch W={WP} L={L}",
        ],
        plan={"extra_slots": 1, "notes": "3-site constant-1 tie cell."},
        spec={
            "category": "physical", "lef_class": "CORE TIEHIGH", "footprint": "tieh",
            "drive": 1.0, "dont_use": False,
            "pins": {"Z": {"direction": "output", "function": "1"}},
            "test_spec": {"kind": "const", "inputs": [], "output": "Z", "expected": 1},
        },
    )

    add_cell(
        "TIEL", ["ZN"],
        [
            f"MN0 ZN net_g VSS VSS nch W={WN} L={L}",
            f"MP0 net_g net_g VDD VDD pch W={WP} L={L}",
        ],
        plan={"extra_slots": 1, "notes": "3-site constant-0 tie cell."},
        spec={
            "category": "physical", "lef_class": "CORE TIELOW", "footprint": "tiel",
            "drive": 1.0, "dont_use": False,
            "pins": {"ZN": {"direction": "output", "function": "0"}},
            "test_spec": {"kind": "const", "inputs": [], "output": "ZN", "expected": 0},
        },
    )

    # =========================================================================
    # 2. Inverters, Buffers, Clock Tree & Delay Cells (11)
    # =========================================================================
    for d in (1, 2, 4, 8):
        cname = f"INVD{d}"
        msuf = "" if d == 1 else f" M={d}"
        add_cell(
            cname, ["I", "ZN"],
            [
                f"MN0 ZN I VSS VSS nch W={WN} L={L}{msuf}",
                f"MP0 ZN I VDD VDD pch W={WP} L={L}{msuf}",
            ],
            plan={"extra_slots": 1, "notes": f"{d}x inverter ({d} fingers)."},
            spec={
                "category": "inverter", "lef_class": "CORE", "footprint": "inv",
                "drive": float(d),
                "pins": {
                    "I": {"direction": "input"},
                    "ZN": {"direction": "output", "function": "!I"},
                },
                "test_spec": {"kind": "comb", "inputs": ["I"], "output": "ZN", "truth_table": _tt(["I"], lambda a: 1 - a)},
            },
        )

    buf_cfgs = [
        ("BUFFD1", 1.0, WN_SM, WP_SM, 1, WN, WP, 1, "buffer", False, "buff"),
        ("BUFFD2", 2.0, WN,    WP,    1, WN, WP, 2, "buffer", False, "buff"),
        ("BUFFD4", 4.0, WN,    WP,    2, WN, WP, 4, "buffer", False, "buff"),
        ("BUFFD8", 8.0, WN,    WP,    2, WN, WP, 8, "buffer", False, "buff"),
        ("CKBD2",  2.0, WN,    WP,    1, WN, WP, 2, "clock",  True,  "ckb"),
        ("CKBD4",  4.0, WN,    WP,    2, WN, WP, 4, "clock",  True,  "ckb"),
    ]
    for cname, drv, wn1, wp1, m1, wn2, wp2, m2, cat, is_clk, fp in buf_cfgs:
        s1 = "" if m1 == 1 else f" M={m1}"
        s2 = "" if m2 == 1 else f" M={m2}"
        pl: dict = {
            "groups": [["MN0", "MP0"], ["MN1", "MP1"]] if (m1 + m2 > 5) else [],
            "extra_slots": 1,
            "notes": f"{cname} 2-stage buffer ({m1}+{m2} fingers).",
        }
        if not pl["groups"]:
            pl.pop("groups")
        add_cell(
            cname, ["I", "Z"],
            [
                f"MN0 n1 I VSS VSS nch W={wn1} L={L}{s1}",
                f"MP0 n1 I VDD VDD pch W={wp1} L={L}{s1}",
                f"MN1 Z n1 VSS VSS nch W={wn2} L={L}{s2}",
                f"MP1 Z n1 VDD VDD pch W={wp2} L={L}{s2}",
            ],
            plan=pl,
            spec={
                "category": cat, "lef_class": "CORE", "footprint": fp,
                "drive": drv, "is_clock_cell": is_clk,
                "pins": {
                    "I": {"direction": "input"},
                    "Z": {"direction": "output", "function": "I"},
                },
                "test_spec": {"kind": "comb", "inputs": ["I"], "output": "Z", "truth_table": _tt(["I"], lambda a: a)},
            },
        )

    add_cell(
        "DLY1D1", ["I", "Z"],
        [
            f"MN0 n1 I  VSS VSS nch W={WN_SM} L={L}",
            f"MP0 n1 I  VDD VDD pch W={WP_SM} L={L}",
            f"MN1 n2 n1 VSS VSS nch W={WN_DLY} L={L_DLY}",
            f"MP1 n2 n1 VDD VDD pch W={WP_DLY} L={L_DLY}",
            f"MN2 n3 n2 VSS VSS nch W={WN_DLY} L={L_DLY}",
            f"MP2 n3 n2 VDD VDD pch W={WP_DLY} L={L_DLY}",
            f"MN3 Z  n3 VSS VSS nch W={WN}    L={L}",
            f"MP3 Z  n3 VDD VDD pch W={WP}    L={L}",
        ],
        plan={
            "groups": [["MN0", "MP0", "MN1", "MP1"], ["MN2", "MP2", "MN3", "MP3"]],
            "extra_slots": 1,
            "notes": "4-stage hold-fixing delay cell (2 long-L inner stages).",
        },
        spec={
            "category": "delay", "lef_class": "CORE", "footprint": "dly1",
            "drive": 1.0,
            "pins": {
                "I": {"direction": "input"},
                "Z": {"direction": "output", "function": "I"},
            },
            "test_spec": {"kind": "comb", "inputs": ["I"], "output": "Z", "truth_table": _tt(["I"], lambda a: a)},
        },
    )

    # =========================================================================
    # 3. Basic 2/3/4-Input Static CMOS Gates (16)
    # =========================================================================
    def _add_nand(n_in: int, drv: int = 1) -> None:
        cname = f"ND{n_in}D{drv}"
        ins = [f"A{i+1}" for i in range(n_in)]
        wn = {2: WN_ST2, 3: WN_ST3, 4: WN_ST4}[n_in]
        msuf = "" if drv == 1 else f" M={drv}"
        txs: List[str] = []
        for i in range(n_in):
            src = "VSS" if i == 0 else f"nn{i}"
            drn = "ZN" if i == n_in - 1 else f"nn{i+1}"
            txs.append(f"MN{i} {drn} {ins[n_in - 1 - i]} {src} VSS nch W={wn} L={L}{msuf}")
        for i in range(n_in):
            txs.append(f"MP{i} ZN {ins[n_in - 1 - i]} VDD VDD pch W={WP} L={L}{msuf}")
        expr = "!(" + " * ".join(ins) + ")"
        add_cell(
            cname, ins + ["ZN"], txs,
            plan={"extra_slots": 1, "notes": f"{n_in}-input NAND D{drv}."},
            spec={
                "category": "basic_gate", "lef_class": "CORE", "footprint": f"nd{n_in}",
                "drive": float(drv),
                "pins": {
                    **{p: {"direction": "input"} for p in ins},
                    "ZN": {"direction": "output", "function": expr},
                },
                "test_spec": {
                    "kind": "comb", "inputs": ins, "output": "ZN",
                    "truth_table": _tt(ins, lambda *xs: 0 if all(xs) else 1),
                },
            },
        )

    def _add_nor(n_in: int, drv: int = 1) -> None:
        cname = f"NR{n_in}D{drv}"
        ins = [f"A{i+1}" for i in range(n_in)]
        wp = {2: WP_ST2, 3: WP_ST3, 4: WP_ST4}[n_in]
        msuf = "" if drv == 1 else f" M={drv}"
        txs: List[str] = []
        for i in range(n_in):
            txs.append(f"MN{i} ZN {ins[i]} VSS VSS nch W={WN} L={L}{msuf}")
        for i in range(n_in):
            src = "VDD" if i == 0 else f"np{i}"
            drn = "ZN" if i == n_in - 1 else f"np{i+1}"
            txs.append(f"MP{i} {drn} {ins[n_in - 1 - i]} {src} VDD pch W={wp} L={L}{msuf}")
        expr = "!(" + " + ".join(ins) + ")"
        add_cell(
            cname, ins + ["ZN"], txs,
            plan={"extra_slots": 1, "notes": f"{n_in}-input NOR D{drv}."},
            spec={
                "category": "basic_gate", "lef_class": "CORE", "footprint": f"nr{n_in}",
                "drive": float(drv),
                "pins": {
                    **{p: {"direction": "input"} for p in ins},
                    "ZN": {"direction": "output", "function": expr},
                },
                "test_spec": {
                    "kind": "comb", "inputs": ins, "output": "ZN",
                    "truth_table": _tt(ins, lambda *xs: 1 if not any(xs) else 0),
                },
            },
        )

    def _add_and(n_in: int, drv: int = 1) -> None:
        cname = f"AN{n_in}D{drv}"
        ins = [f"A{i+1}" for i in range(n_in)]
        wn_in = WN_MD if drv == 1 else WN
        wp_in = WP_SM if drv == 1 else WP_MD
        msuf = "" if drv == 1 else f" M={drv}"
        txs: List[str] = []
        for i in range(n_in):
            src = "VSS" if i == 0 else f"nn{i}"
            drn = "n_int" if i == n_in - 1 else f"nn{i+1}"
            txs.append(f"MN{i} {drn} {ins[n_in - 1 - i]} {src} VSS nch W={wn_in} L={L}")
        for i in range(n_in):
            txs.append(f"MP{i} n_int {ins[n_in - 1 - i]} VDD VDD pch W={wp_in} L={L}")
        txs.append(f"MN_out Z n_int VSS VSS nch W={WN} L={L}{msuf}")
        txs.append(f"MP_out Z n_int VDD VDD pch W={WP} L={L}{msuf}")
        expr = "(" + " * ".join(ins) + ")"
        pl: dict = {"extra_slots": 1, "notes": f"{n_in}-input AND D{drv} (NAND{n_in}+INV)."}
        if n_in >= 3 or drv >= 2:
            pl["groups"] = [
                [f"MN{i}" for i in range(n_in)] + [f"MP{i}" for i in range(n_in)],
                ["MN_out", "MP_out"],
            ]
        add_cell(
            cname, ins + ["Z"], txs, plan=pl,
            spec={
                "category": "basic_gate", "lef_class": "CORE", "footprint": f"an{n_in}",
                "drive": float(drv),
                "pins": {
                    **{p: {"direction": "input"} for p in ins},
                    "Z": {"direction": "output", "function": expr},
                },
                "test_spec": {
                    "kind": "comb", "inputs": ins, "output": "Z",
                    "truth_table": _tt(ins, lambda *xs: 1 if all(xs) else 0),
                },
            },
        )

    def _add_or(n_in: int, drv: int = 1) -> None:
        cname = f"OR{n_in}D{drv}"
        ins = [f"A{i+1}" for i in range(n_in)]
        wn_in = WN_SM if drv == 1 else WN_MD
        wp_in = WP_MD if drv == 1 else WP
        msuf = "" if drv == 1 else f" M={drv}"
        txs: List[str] = []
        for i in range(n_in):
            txs.append(f"MN{i} n_int {ins[i]} VSS VSS nch W={wn_in} L={L}")
        for i in range(n_in):
            src = "VDD" if i == 0 else f"np{i}"
            drn = "n_int" if i == n_in - 1 else f"np{i+1}"
            txs.append(f"MP{i} {drn} {ins[n_in - 1 - i]} {src} VDD pch W={wp_in} L={L}")
        txs.append(f"MN_out Z n_int VSS VSS nch W={WN} L={L}{msuf}")
        txs.append(f"MP_out Z n_int VDD VDD pch W={WP} L={L}{msuf}")
        expr = "(" + " + ".join(ins) + ")"
        pl: dict = {"extra_slots": 1, "notes": f"{n_in}-input OR D{drv} (NOR{n_in}+INV)."}
        if n_in >= 3 or drv >= 2:
            pl["groups"] = [
                [f"MN{i}" for i in range(n_in)] + [f"MP{i}" for i in range(n_in)],
                ["MN_out", "MP_out"],
            ]
        add_cell(
            cname, ins + ["Z"], txs, plan=pl,
            spec={
                "category": "basic_gate", "lef_class": "CORE", "footprint": f"or{n_in}",
                "drive": float(drv),
                "pins": {
                    **{p: {"direction": "input"} for p in ins},
                    "Z": {"direction": "output", "function": expr},
                },
                "test_spec": {
                    "kind": "comb", "inputs": ins, "output": "Z",
                    "truth_table": _tt(ins, lambda *xs: 1 if any(xs) else 0),
                },
            },
        )

    for n_in, drv in [(2, 1), (2, 2), (3, 1), (4, 1)]:
        _add_nand(n_in, drv)
    for n_in, drv in [(2, 1), (2, 2), (3, 1), (4, 1)]:
        _add_nor(n_in, drv)
    for n_in, drv in [(2, 1), (2, 2), (3, 1), (4, 1)]:
        _add_and(n_in, drv)
    for n_in, drv in [(2, 1), (2, 2), (3, 1), (4, 1)]:
        _add_or(n_in, drv)

    # =========================================================================
    # 4. Compound AOI / OAI Gates (6)
    # =========================================================================
    add_cell(
        "AOI21D1", ["A1", "A2", "B", "ZN"],
        [
            f"MN0 n_a A2 VSS VSS nch W={WN_ST2} L={L}",
            f"MN1 ZN  A1 n_a VSS nch W={WN_ST2} L={L}",
            f"MN2 ZN  B  VSS VSS nch W={WN} L={L}",
            f"MP0 n_p B  VDD VDD pch W={WP_ST2} L={L}",
            f"MP1 ZN  A2 n_p VDD pch W={WP_ST2} L={L}",
            f"MP2 ZN  A1 n_p VDD pch W={WP_ST2} L={L}",
        ],
        plan={"extra_slots": 1, "notes": "AOI21 compound static CMOS gate."},
        spec={
            "category": "aoi_oai", "lef_class": "CORE", "footprint": "aoi21", "drive": 1.0,
            "pins": {
                "A1": {"direction": "input"}, "A2": {"direction": "input"}, "B": {"direction": "input"},
                "ZN": {"direction": "output", "function": "!((A1 * A2) + B)"},
            },
            "test_spec": {
                "kind": "comb", "inputs": ["A1", "A2", "B"], "output": "ZN",
                "truth_table": _tt(["A1", "A2", "B"], lambda a1, a2, b: 0 if ((a1 and a2) or b) else 1),
            },
        },
    )

    add_cell(
        "AOI22D1", ["A1", "A2", "B1", "B2", "ZN"],
        [
            f"MN0 n_a A2 VSS VSS nch W={WN_ST2} L={L}",
            f"MN1 ZN  A1 n_a VSS nch W={WN_ST2} L={L}",
            f"MN2 n_b B2 VSS VSS nch W={WN_ST2} L={L}",
            f"MN3 ZN  B1 n_b VSS nch W={WN_ST2} L={L}",
            f"MP0 n_p A1 VDD VDD pch W={WP_ST2} L={L}",
            f"MP1 n_p A2 VDD VDD pch W={WP_ST2} L={L}",
            f"MP2 ZN  B1 n_p VDD pch W={WP_ST2} L={L}",
            f"MP3 ZN  B2 n_p VDD pch W={WP_ST2} L={L}",
        ],
        plan={"extra_slots": 1, "notes": "AOI22 compound static CMOS gate."},
        spec={
            "category": "aoi_oai", "lef_class": "CORE", "footprint": "aoi22", "drive": 1.0,
            "pins": {
                "A1": {"direction": "input"}, "A2": {"direction": "input"},
                "B1": {"direction": "input"}, "B2": {"direction": "input"},
                "ZN": {"direction": "output", "function": "!((A1 * A2) + (B1 * B2))"},
            },
            "test_spec": {
                "kind": "comb", "inputs": ["A1", "A2", "B1", "B2"], "output": "ZN",
                "truth_table": _tt(["A1", "A2", "B1", "B2"], lambda a1, a2, b1, b2: 0 if ((a1 and a2) or (b1 and b2)) else 1),
            },
        },
    )

    add_cell(
        "AOI211D1", ["A1", "A2", "B", "C", "ZN"],
        [
            f"MN0 n_a A2 VSS VSS nch W={WN_ST2} L={L}",
            f"MN1 ZN  A1 n_a VSS nch W={WN_ST2} L={L}",
            f"MN2 ZN  B  VSS VSS nch W={WN} L={L}",
            f"MN3 ZN  C  VSS VSS nch W={WN} L={L}",
            f"MP0 np1 C  VDD VDD pch W={WP_ST3} L={L}",
            f"MP1 np2 B  np1 VDD pch W={WP_ST3} L={L}",
            f"MP2 ZN  A1 np2 VDD pch W={WP_ST3} L={L}",
            f"MP3 ZN  A2 np2 VDD pch W={WP_ST3} L={L}",
        ],
        plan={"extra_slots": 1, "notes": "AOI211 compound static CMOS gate."},
        spec={
            "category": "aoi_oai", "lef_class": "CORE", "footprint": "aoi211", "drive": 1.0,
            "pins": {
                "A1": {"direction": "input"}, "A2": {"direction": "input"},
                "B": {"direction": "input"}, "C": {"direction": "input"},
                "ZN": {"direction": "output", "function": "!((A1 * A2) + B + C)"},
            },
            "test_spec": {
                "kind": "comb", "inputs": ["A1", "A2", "B", "C"], "output": "ZN",
                "truth_table": _tt(["A1", "A2", "B", "C"], lambda a1, a2, b, c: 0 if ((a1 and a2) or b or c) else 1),
            },
        },
    )

    add_cell(
        "OAI21D1", ["A1", "A2", "B", "ZN"],
        [
            f"MN0 n_n B  VSS VSS nch W={WN_ST2} L={L}",
            f"MN1 ZN  A1 n_n VSS nch W={WN_ST2} L={L}",
            f"MN2 ZN  A2 n_n VSS nch W={WN_ST2} L={L}",
            f"MP0 ZN  B  VDD VDD pch W={WP} L={L}",
            f"MP1 n_p A2 VDD VDD pch W={WP_ST2} L={L}",
            f"MP2 ZN  A1 n_p VDD pch W={WP_ST2} L={L}",
        ],
        plan={"extra_slots": 1, "notes": "OAI21 compound static CMOS gate."},
        spec={
            "category": "aoi_oai", "lef_class": "CORE", "footprint": "oai21", "drive": 1.0,
            "pins": {
                "A1": {"direction": "input"}, "A2": {"direction": "input"}, "B": {"direction": "input"},
                "ZN": {"direction": "output", "function": "!((A1 + A2) * B)"},
            },
            "test_spec": {
                "kind": "comb", "inputs": ["A1", "A2", "B"], "output": "ZN",
                "truth_table": _tt(["A1", "A2", "B"], lambda a1, a2, b: 0 if ((a1 or a2) and b) else 1),
            },
        },
    )

    add_cell(
        "OAI22D1", ["A1", "A2", "B1", "B2", "ZN"],
        [
            f"MN0 n_n B1 VSS VSS nch W={WN_ST2} L={L}",
            f"MN1 n_n B2 VSS VSS nch W={WN_ST2} L={L}",
            f"MN2 ZN  A1 n_n VSS nch W={WN_ST2} L={L}",
            f"MN3 ZN  A2 n_n VSS nch W={WN_ST2} L={L}",
            f"MP0 np1 A2 VDD VDD pch W={WP_ST2} L={L}",
            f"MP1 ZN  A1 np1 VDD pch W={WP_ST2} L={L}",
            f"MP2 np2 B2 VDD VDD pch W={WP_ST2} L={L}",
            f"MP3 ZN  B1 np2 VDD pch W={WP_ST2} L={L}",
        ],
        plan={"extra_slots": 1, "notes": "OAI22 compound static CMOS gate."},
        spec={
            "category": "aoi_oai", "lef_class": "CORE", "footprint": "oai22", "drive": 1.0,
            "pins": {
                "A1": {"direction": "input"}, "A2": {"direction": "input"},
                "B1": {"direction": "input"}, "B2": {"direction": "input"},
                "ZN": {"direction": "output", "function": "!((A1 + A2) * (B1 + B2))"},
            },
            "test_spec": {
                "kind": "comb", "inputs": ["A1", "A2", "B1", "B2"], "output": "ZN",
                "truth_table": _tt(["A1", "A2", "B1", "B2"], lambda a1, a2, b1, b2: 0 if ((a1 or a2) and (b1 or b2)) else 1),
            },
        },
    )

    add_cell(
        "OAI211D1", ["A1", "A2", "B", "C", "ZN"],
        [
            f"MN0 nn1 C  VSS VSS nch W={WN_ST3} L={L}",
            f"MN1 nn2 B  nn1 VSS nch W={WN_ST3} L={L}",
            f"MN2 ZN  A1 nn2 VSS nch W={WN_ST3} L={L}",
            f"MN3 ZN  A2 nn2 VSS nch W={WN_ST3} L={L}",
            f"MP0 np1 A2 VDD VDD pch W={WP_ST2} L={L}",
            f"MP1 ZN  A1 np1 VDD pch W={WP_ST2} L={L}",
            f"MP2 ZN  B  VDD VDD pch W={WP} L={L}",
            f"MP3 ZN  C  VDD VDD pch W={WP} L={L}",
        ],
        plan={"extra_slots": 1, "notes": "OAI211 compound static CMOS gate."},
        spec={
            "category": "aoi_oai", "lef_class": "CORE", "footprint": "oai211", "drive": 1.0,
            "pins": {
                "A1": {"direction": "input"}, "A2": {"direction": "input"},
                "B": {"direction": "input"}, "C": {"direction": "input"},
                "ZN": {"direction": "output", "function": "!((A1 + A2) * B * C)"},
            },
            "test_spec": {
                "kind": "comb", "inputs": ["A1", "A2", "B", "C"], "output": "ZN",
                "truth_table": _tt(["A1", "A2", "B", "C"], lambda a1, a2, b, c: 0 if ((a1 or a2) and b and c) else 1),
            },
        },
    )

    # =========================================================================
    # 5. XOR / XNOR / MUX2 Cells (6)
    # =========================================================================
    for drv in (1, 2):
        cname = f"XOR2D{drv}"
        msuf = "" if drv == 1 else f" M={drv}"
        add_cell(
            cname, ["A1", "A2", "Z"],
            [
                f"MN_a1 a1n A1 VSS VSS nch W={WN_SM} L={L}",
                f"MP_a1 a1n A1 VDD VDD pch W={WP_SM} L={L}",
                f"MN_a2 a2n A2 VSS VSS nch W={WN_MD} L={L}",
                f"MP_a2 a2n A2 VDD VDD pch W={WP_MD} L={L}",
                f"MN_a2b a2b a2n VSS VSS nch W={WN_SM} L={L}",
                f"MP_a2b a2b a2n VDD VDD pch W={WP_SM} L={L}",
                f"MN_tg0 n_x a1n a2n VSS nch W={WN_MD} L={L}",
                f"MP_tg0 n_x A1  a2n VDD pch W={WP_MD} L={L}",
                f"MN_tg1 n_x A1  a2b VSS nch W={WN_MD} L={L}",
                f"MP_tg1 n_x a1n a2b VDD pch W={WP_MD} L={L}",
                f"MN_out Z n_x VSS VSS nch W={WN} L={L}{msuf}",
                f"MP_out Z n_x VDD VDD pch W={WP} L={L}{msuf}",
            ],
            plan={
                "groups": [
                    ["MN_a1", "MP_a1", "MN_a2", "MP_a2", "MN_a2b", "MP_a2b"],
                    ["MN_tg0", "MP_tg0", "MN_tg1", "MP_tg1"],
                    ["MN_out", "MP_out"],
                ],
                "notes": f"3-stage TG XOR2 D{drv}.",
            },
            spec={
                "category": "xor_mux", "lef_class": "CORE", "footprint": "xor2", "drive": float(drv),
                "pins": {
                    "A1": {"direction": "input"}, "A2": {"direction": "input"},
                    "Z": {"direction": "output", "function": "(A1 ^ A2)"},
                },
                "test_spec": {
                    "kind": "comb", "inputs": ["A1", "A2"], "output": "Z",
                    "truth_table": _tt(["A1", "A2"], lambda a, b: a ^ b),
                },
            },
        )

    add_cell(
        "XNOR2D1", ["A1", "A2", "ZN"],
        [
            f"MN_a1 a1n A1 VSS VSS nch W={WN_SM} L={L}",
            f"MP_a1 a1n A1 VDD VDD pch W={WP_SM} L={L}",
            f"MN_a2 a2n A2 VSS VSS nch W={WN_MD} L={L}",
            f"MP_a2 a2n A2 VDD VDD pch W={WP_MD} L={L}",
            f"MN_a2b a2b a2n VSS VSS nch W={WN_SM} L={L}",
            f"MP_a2b a2b a2n VDD VDD pch W={WP_SM} L={L}",
            f"MN_tg0 n_x a1n a2b VSS nch W={WN_MD} L={L}",
            f"MP_tg0 n_x A1  a2b VDD pch W={WP_MD} L={L}",
            f"MN_tg1 n_x A1  a2n VSS nch W={WN_MD} L={L}",
            f"MP_tg1 n_x a1n a2n VDD pch W={WP_MD} L={L}",
            f"MN_out ZN n_x VSS VSS nch W={WN} L={L}",
            f"MP_out ZN n_x VDD VDD pch W={WP} L={L}",
        ],
        plan={
            "groups": [
                ["MN_a1", "MP_a1", "MN_a2", "MP_a2", "MN_a2b", "MP_a2b"],
                ["MN_tg0", "MP_tg0", "MN_tg1", "MP_tg1"],
                ["MN_out", "MP_out"],
            ],
            "notes": "3-stage TG XNOR2 D1.",
        },
        spec={
            "category": "xor_mux", "lef_class": "CORE", "footprint": "xnor2", "drive": 1.0,
            "pins": {
                "A1": {"direction": "input"}, "A2": {"direction": "input"},
                "ZN": {"direction": "output", "function": "!(A1 ^ A2)"},
            },
            "test_spec": {
                "kind": "comb", "inputs": ["A1", "A2"], "output": "ZN",
                "truth_table": _tt(["A1", "A2"], lambda a, b: 1 - (a ^ b)),
            },
        },
    )

    for drv in (1, 2):
        cname = f"MUX2D{drv}"
        msuf = "" if drv == 1 else f" M={drv}"
        add_cell(
            cname, ["I0", "I1", "S", "Z"],
            [
                f"MN_s sn S VSS VSS nch W={WN_SM} L={L}",
                f"MP_s sn S VDD VDD pch W={WP_SM} L={L}",
                f"MN_i0 i0n I0 VSS VSS nch W={WN_SM} L={L}",
                f"MP_i0 i0n I0 VDD VDD pch W={WP_SM} L={L}",
                f"MN_i1 i1n I1 VSS VSS nch W={WN_SM} L={L}",
                f"MP_i1 i1n I1 VDD VDD pch W={WP_SM} L={L}",
                f"MN_tg0 n_m sn i0n VSS nch W={WN_MD} L={L}",
                f"MP_tg0 n_m S  i0n VDD pch W={WP_MD} L={L}",
                f"MN_tg1 n_m S  i1n VSS nch W={WN_MD} L={L}",
                f"MP_tg1 n_m sn i1n VDD pch W={WP_MD} L={L}",
                f"MN_out Z n_m VSS VSS nch W={WN} L={L}{msuf}",
                f"MP_out Z n_m VDD VDD pch W={WP} L={L}{msuf}",
            ],
            plan={
                "groups": [
                    ["MN_s", "MP_s", "MN_i0", "MP_i0", "MN_i1", "MP_i1"],
                    ["MN_tg0", "MP_tg0", "MN_tg1", "MP_tg1"],
                    ["MN_out", "MP_out"],
                ],
                "left_ports": ["I0", "I1", "S"],
                "right_ports": ["Z"],
                "gate_order_hint": ["I0", "I1", "S", "sn", "n_m"],
                "notes": f"3-stage TG MUX2 D{drv}.",
            },
            spec={
                "category": "xor_mux", "lef_class": "CORE", "footprint": "mux2", "drive": float(drv),
                "pins": {
                    "I0": {"direction": "input"}, "I1": {"direction": "input"}, "S": {"direction": "input"},
                    "Z": {"direction": "output", "function": "((!S * I0) + (S * I1))"},
                },
                "test_spec": {
                    "kind": "comb", "inputs": ["I0", "I1", "S"], "output": "Z",
                    "truth_table": _tt(["I0", "I1", "S"], lambda i0, i1, s: i1 if s else i0),
                },
            },
        )

    add_cell(
        "MUX2ND1", ["I0", "I1", "S", "ZN"],
        [
            f"MN_s sn S VSS VSS nch W={WN_SM} L={L}",
            f"MP_s sn S VDD VDD pch W={WP_SM} L={L}",
            f"MN_0a n0n sn VSS VSS nch W={WN_ST2} L={L}",
            f"MN_0b ZN  I0 n0n VSS nch W={WN_ST2} L={L}",
            f"MP_0a n0p S  VDD VDD pch W={WP_ST2} L={L}",
            f"MP_0b ZN  I0 n0p VDD pch W={WP_ST2} L={L}",
            f"MN_1a n1n S  VSS VSS nch W={WN_ST2} L={L}",
            f"MN_1b ZN  I1 n1n VSS nch W={WN_ST2} L={L}",
            f"MP_1a n1p sn VDD VDD pch W={WP_ST2} L={L}",
            f"MP_1b ZN  I1 n1p VDD pch W={WP_ST2} L={L}",
        ],
        plan={
            "groups": [
                ["MN_s", "MP_s"],
                ["MN_0a", "MN_0b", "MP_0a", "MP_0b", "MN_1a", "MN_1b", "MP_1a", "MP_1b"],
            ],
            "left_ports": ["I0", "I1", "S"],
            "right_ports": ["ZN"],
            "notes": "Compact 10T inverting 2:1 MUX.",
        },
        spec={
            "category": "xor_mux", "lef_class": "CORE", "footprint": "mux2n", "drive": 1.0,
            "pins": {
                "I0": {"direction": "input"}, "I1": {"direction": "input"}, "S": {"direction": "input"},
                "ZN": {"direction": "output", "function": "!((!S * I0) + (S * I1))"},
            },
            "test_spec": {
                "kind": "comb", "inputs": ["I0", "I1", "S"], "output": "ZN",
                "truth_table": _tt(["I0", "I1", "S"], lambda i0, i1, s: 1 - (i1 if s else i0)),
            },
        },
    )

    # =========================================================================
    # 6. Arithmetic Cells (2): HA1D1 (14T) & FA1D1 (28T Mirror Static CMOS)
    # =========================================================================
    add_cell(
        "HA1D1", ["A", "B", "S", "CO"],
        [
            f"MN_c0 nc0 B VSS VSS nch W={WN_MD} L={L}",
            f"MN_c1 ab_n A nc0 VSS nch W={WN_MD} L={L}",
            f"MP_c0 ab_n B VDD VDD pch W={WP_MD} L={L}",
            f"MP_c1 ab_n A VDD VDD pch W={WP_MD} L={L}",
            f"MN_co CO ab_n VSS VSS nch W={WN} L={L}",
            f"MP_co CO ab_n VDD VDD pch W={WP} L={L}",
            f"MN_s0 ns0 ab_n VSS VSS nch W={WN_MD} L={L}",
            f"MN_s1 sn A ns0 VSS nch W={WN_MD} L={L}",
            f"MN_s2 sn B ns0 VSS nch W={WN_MD} L={L}",
            f"MP_s0 sn ab_n VDD VDD pch W={WP_MD} L={L}",
            f"MP_s1 nsp B VDD VDD pch W={WP_MD} L={L}",
            f"MP_s2 sn A nsp VDD pch W={WP_MD} L={L}",
            f"MN_so S sn VSS VSS nch W={WN} L={L}",
            f"MP_so S sn VDD VDD pch W={WP} L={L}",
        ],
        plan={
            "groups": [
                ["MN_c0", "MN_c1", "MP_c0", "MP_c1", "MN_co", "MP_co"],
                ["MN_s0", "MN_s1", "MN_s2", "MP_s0", "MP_s1", "MP_s2"],
                ["MN_so", "MP_so"],
            ],
            "left_ports": ["A", "B"],
            "right_ports": ["S", "CO"],
            "notes": "14T static CMOS Half Adder.",
        },
        spec={
            "category": "arithmetic", "lef_class": "CORE", "footprint": "ha1", "drive": 1.0,
            "pins": {
                "A": {"direction": "input"}, "B": {"direction": "input"},
                "S": {"direction": "output", "function": "(A ^ B)"},
                "CO": {"direction": "output", "function": "(A * B)"},
            },
            "test_spec": {
                "kind": "comb", "inputs": ["A", "B"], "outputs": ["S", "CO"],
                "truth_table": _tt_multi(["A", "B"], lambda a, b: ((a ^ b), (a & b))),
            },
        },
    )

    add_cell(
        "FA1D1", ["A", "B", "CI", "S", "CO"],
        [
            f"MN_ca nca B  VSS VSS nch W={WN_MD} L={L}",
            f"MN_cb con A  nca VSS nch W={WN_MD} L={L}",
            f"MN_cc ncc A  VSS VSS nch W={WN_MD} L={L}",
            f"MN_cd ncc B  VSS VSS nch W={WN_MD} L={L}",
            f"MN_ce con CI ncc VSS nch W={WN_MD} L={L}",
            f"MP_ca pca B  VDD VDD pch W={WP_MD} L={L}",
            f"MP_cb con A  pca VDD pch W={WP_MD} L={L}",
            f"MP_cc pcc A  VDD VDD pch W={WP_MD} L={L}",
            f"MP_cd pcc B  VDD VDD pch W={WP_MD} L={L}",
            f"MP_ce con CI pcc VDD pch W={WP_MD} L={L}",
            f"MN_co CO con VSS VSS nch W={WN} L={L}",
            f"MP_co CO con VDD VDD pch W={WP} L={L}",
            f"MN_sa nsa A   VSS VSS nch W={WN_MD} L={L}",
            f"MN_sb nsb B   nsa VSS nch W={WN_MD} L={L}",
            f"MN_sc sn  CI  nsb VSS nch W={WN_MD} L={L}",
            f"MN_sd nsd A   VSS VSS nch W={WN_MD} L={L}",
            f"MN_se nsd B   VSS VSS nch W={WN_MD} L={L}",
            f"MN_sf nsd CI  VSS VSS nch W={WN_MD} L={L}",
            f"MN_sg sn  con nsd VSS nch W={WN_MD} L={L}",
            f"MP_sa psa A   VDD VDD pch W={WP_MD} L={L}",
            f"MP_sb psb B   psa VDD pch W={WP_MD} L={L}",
            f"MP_sc sn  CI  psb VDD pch W={WP_MD} L={L}",
            f"MP_sd psd A   VDD VDD pch W={WP_MD} L={L}",
            f"MP_se psd B   VDD VDD pch W={WP_MD} L={L}",
            f"MP_sf psd CI  VDD VDD pch W={WP_MD} L={L}",
            f"MP_sg sn  con psd VDD pch W={WP_MD} L={L}",
            f"MN_so S sn VSS VSS nch W={WN} L={L}",
            f"MP_so S sn VDD VDD pch W={WP} L={L}",
        ],
        plan={
            "groups": [
                ["MN_ca", "MN_cb", "MN_cc", "MN_cd", "MN_ce", "MP_ca", "MP_cb", "MP_cc", "MP_cd", "MP_ce"],
                ["MN_co", "MP_co"],
                ["MN_sa", "MN_sb", "MN_sc", "MP_sa", "MP_sb", "MP_sc"],
                ["MN_sd", "MN_se", "MN_sf", "MN_sg", "MP_sd", "MP_se", "MP_sf", "MP_sg"],
                ["MN_so", "MP_so"],
            ],
            "left_ports": ["A", "B", "CI"],
            "right_ports": ["S", "CO"],
            "notes": "28T Mirror Static CMOS Full Adder.",
        },
        spec={
            "category": "arithmetic", "lef_class": "CORE", "footprint": "fa1", "drive": 1.0,
            "pins": {
                "A": {"direction": "input"}, "B": {"direction": "input"}, "CI": {"direction": "input"},
                "S": {"direction": "output", "function": "(A ^ B ^ CI)"},
                "CO": {"direction": "output", "function": "((A * B) + (CI * (A + B)))"},
            },
            "test_spec": {
                "kind": "comb", "inputs": ["A", "B", "CI"], "outputs": ["S", "CO"],
                "truth_table": _tt_multi(["A", "B", "CI"], lambda a, b, ci: ((a ^ b ^ ci), (1 if (a + b + ci) >= 2 else 0))),
            },
        },
    )

    # =========================================================================
    # 7. Sequential Cells (6): DFQD1, DFQD2, DFCNQD1, DFSNQD1, DFCND1, LHQD1
    # =========================================================================
    for drv in (1, 2):
        cname = f"DFQD{drv}"
        msuf = "" if drv == 1 else f" M={drv}"
        add_cell(
            cname, ["D", "CP", "Q"],
            [
                f"MN_c1 INCPB CP VSS VSS nch W={WN_SM} L={L}",
                f"MP_c1 INCPB CP VDD VDD pch W={WP_SM} L={L}",
                f"MN_c2 INCP INCPB VSS VSS nch W={WN_SM} L={L}",
                f"MP_c2 INCP INCPB VDD VDD pch W={WP_SM} L={L}",
                f"MP_m1 pm1 INCP VDD VDD pch W={WP_MD} L={L}",
                f"MP_m2 d0  D    pm1 VDD pch W={WP_MD} L={L}",
                f"MN_m1 nm1 INCPB VSS VSS nch W={WN_MD} L={L}",
                f"MN_m2 d0  D     nm1 VSS nch W={WN_MD} L={L}",
                f"MN_mi d1 d0 VSS VSS nch W={WN_SM} L={L}",
                f"MP_mi d1 d0 VDD VDD pch W={WP_SM} L={L}",
                f"MP_mf1 pmf d1    VDD VDD pch W={WP_FB} L={L}",
                f"MP_mf2 d0  INCPB pmf VDD pch W={WP_FB} L={L}",
                f"MN_mf1 nmf d1    VSS VSS nch W={WN_FB} L={L}",
                f"MN_mf2 d0  INCP  nmf VSS nch W={WN_FB} L={L}",
                f"MP_tg d2 INCPB d1 VDD pch W={WP_MD} L={L}",
                f"MN_tg d2 INCP  d1 VSS nch W={WN_MD} L={L}",
                f"MN_si n_slv d2 VSS VSS nch W={WN_MD} L={L}",
                f"MP_si n_slv d2 VDD VDD pch W={WP_MD} L={L}",
                f"MP_sf1 psf n_slv VDD VDD pch W={WP_FB} L={L}",
                f"MP_sf2 d2  INCP  psf VDD pch W={WP_FB} L={L}",
                f"MN_sf1 nsf n_slv VSS VSS nch W={WN_FB} L={L}",
                f"MN_sf2 d2  INCPB nsf VSS nch W={WN_FB} L={L}",
                f"MN_out Q n_slv VSS VSS nch W={WN} L={L}{msuf}",
                f"MP_out Q n_slv VDD VDD pch W={WP} L={L}{msuf}",
            ],
            plan={
                "groups": [
                    ["MN_c1", "MP_c1", "MN_c2", "MP_c2"],
                    ["MP_m1", "MP_m2", "MN_m1", "MN_m2", "MN_mi", "MP_mi", "MP_mf1", "MP_mf2", "MN_mf1", "MN_mf2"],
                    ["MP_tg", "MN_tg"],
                    ["MN_si", "MP_si", "MP_sf1", "MP_sf2", "MN_sf1", "MN_sf2", "MN_out", "MP_out"],
                ],
                "left_ports": ["D", "CP"],
                "right_ports": ["Q"],
                "notes": f"4-stage positive-edge DFF D{drv}.",
            },
            spec={
                "category": "sequential", "lef_class": "CORE", "footprint": "dfq", "drive": float(drv),
                "pins": {
                    "D": {"direction": "input"},
                    "CP": {"direction": "input", "clock": True},
                    "Q": {"direction": "output", "function": "IQ"},
                },
                "sequential": {"kind": "ff", "iq": "IQ", "iqn": "IQN", "clocked_on": "CP", "next_state": "D"},
                "test_spec": {"kind": "dff", "clk": "CP", "data": "D", "output": "Q", "sequence": [1, 0, 1, 0]},
            },
        )

    dfcn_txs = [
        f"MN_c1 INCPB CP VSS VSS nch W={WN_SM} L={L}",
        f"MP_c1 INCPB CP VDD VDD pch W={WP_SM} L={L}",
        f"MN_c2 INCP INCPB VSS VSS nch W={WN_SM} L={L}",
        f"MP_c2 INCP INCPB VDD VDD pch W={WP_SM} L={L}",
        f"MP_m1 pm1 INCP VDD VDD pch W={WP_MD} L={L}",
        f"MP_m2 d0  D    pm1 VDD pch W={WP_MD} L={L}",
        f"MP_mr d0  CDN  VDD VDD pch W={WP_MD} L={L}",
        f"MN_m0 nm0 CDN   VSS VSS nch W={WN_MD} L={L}",
        f"MN_m1 nm1 INCPB nm0 VSS nch W={WN_MD} L={L}",
        f"MN_m2 d0  D     nm1 VSS nch W={WN_MD} L={L}",
        f"MN_mi d1 d0 VSS VSS nch W={WN_SM} L={L}",
        f"MP_mi d1 d0 VDD VDD pch W={WP_SM} L={L}",
        f"MP_mf1 pmf d1    VDD VDD pch W={WP_FB} L={L}",
        f"MP_mf2 d0  INCPB pmf VDD pch W={WP_FB} L={L}",
        f"MN_mf1 nmf d1    nm0 VSS nch W={WN_FB} L={L}",
        f"MN_mf2 d0  INCP  nmf VSS nch W={WN_FB} L={L}",
        f"MP_tg d2 INCPB d1 VDD pch W={WP_MD} L={L}",
        f"MN_tg d2 INCP  d1 VSS nch W={WN_MD} L={L}",
        f"MN_si0 nsi CDN VSS VSS nch W={WN_MD} L={L}",
        f"MN_si1 n_slv d2 nsi VSS nch W={WN_MD} L={L}",
        f"MP_si0 n_slv CDN VDD VDD pch W={WP_MD} L={L}",
        f"MP_si1 n_slv d2  VDD VDD pch W={WP_MD} L={L}",
        f"MP_sf1 psf n_slv VDD VDD pch W={WP_FB} L={L}",
        f"MP_sf2 d2  INCP  psf VDD pch W={WP_FB} L={L}",
        f"MN_sf1 nsf n_slv VSS VSS nch W={WN_FB} L={L}",
        f"MN_sf2 d2  INCPB nsf VSS nch W={WN_FB} L={L}",
        f"MN_out Q n_slv VSS VSS nch W={WN} L={L}",
        f"MP_out Q n_slv VDD VDD pch W={WP} L={L}",
    ]

    add_cell(
        "DFCNQD1", ["D", "CP", "CDN", "Q"], dfcn_txs,
        plan={
            "groups": [
                ["MN_c1", "MP_c1", "MN_c2", "MP_c2"],
                ["MP_m1", "MP_m2", "MP_mr", "MN_m0", "MN_m1", "MN_m2"],
                ["MN_mi", "MP_mi", "MP_mf1", "MP_mf2", "MN_mf1", "MN_mf2"],
                ["MP_tg", "MN_tg"],
                ["MN_si0", "MN_si1", "MP_si0", "MP_si1", "MP_sf1", "MP_sf2", "MN_sf1", "MN_sf2"],
                ["MN_out", "MP_out"],
            ],
            "left_ports": ["D", "CP", "CDN"],
            "right_ports": ["Q"],
            "notes": "28T positive-edge DFF with async active-low Clear CDN.",
        },
        spec={
            "category": "sequential", "lef_class": "CORE", "footprint": "dfcnq", "drive": 1.0,
            "pins": {
                "D": {"direction": "input"},
                "CP": {"direction": "input", "clock": True},
                "CDN": {"direction": "input", "async_clear": True},
                "Q": {"direction": "output", "function": "IQ"},
            },
            "sequential": {
                "kind": "ff", "iq": "IQ", "iqn": "IQN",
                "clocked_on": "CP", "next_state": "D", "clear": "!CDN",
            },
            "test_spec": {
                "kind": "dff", "clk": "CP", "data": "D", "cdn": "CDN", "output": "Q", "sequence": [1, 0, 1, 0],
            },
        },
    )

    add_cell(
        "DFCND1", ["D", "CP", "CDN", "Q", "QN"],
        dfcn_txs + [
            f"MN_qn QN Q VSS VSS nch W={WN} L={L}",
            f"MP_qn QN Q VDD VDD pch W={WP} L={L}",
        ],
        plan={
            "groups": [
                ["MN_c1", "MP_c1", "MN_c2", "MP_c2"],
                ["MP_m1", "MP_m2", "MP_mr", "MN_m0", "MN_m1", "MN_m2"],
                ["MN_mi", "MP_mi", "MP_mf1", "MP_mf2", "MN_mf1", "MN_mf2"],
                ["MP_tg", "MN_tg"],
                ["MN_si0", "MN_si1", "MP_si0", "MP_si1", "MP_sf1", "MP_sf2", "MN_sf1", "MN_sf2"],
                ["MN_out", "MP_out", "MN_qn", "MP_qn"],
            ],
            "left_ports": ["D", "CP", "CDN"],
            "right_ports": ["Q", "QN"],
            "notes": "30T positive-edge DFF with async active-low Clear CDN and complementary Q/QN outputs.",
        },
        spec={
            "category": "sequential", "lef_class": "CORE", "footprint": "dfcnd", "drive": 1.0,
            "pins": {
                "D": {"direction": "input"},
                "CP": {"direction": "input", "clock": True},
                "CDN": {"direction": "input", "async_clear": True},
                "Q": {"direction": "output", "function": "IQ"},
                "QN": {"direction": "output", "function": "IQN"},
            },
            "sequential": {
                "kind": "ff", "iq": "IQ", "iqn": "IQN",
                "clocked_on": "CP", "next_state": "D", "clear": "!CDN",
            },
            "test_spec": {
                "kind": "dff", "clk": "CP", "data": "D", "cdn": "CDN", "output": "Q", "qn": "QN", "sequence": [1, 0, 1, 0],
            },
        },
    )

    add_cell(
        "DFSNQD1", ["D", "CP", "SDN", "Q"],
        [
            f"MN_c1 INCPB CP VSS VSS nch W={WN_SM} L={L}",
            f"MP_c1 INCPB CP VDD VDD pch W={WP_SM} L={L}",
            f"MN_c2 INCP INCPB VSS VSS nch W={WN_SM} L={L}",
            f"MP_c2 INCP INCPB VDD VDD pch W={WP_SM} L={L}",
            f"MP_m1 pm1 INCP VDD VDD pch W={WP_MD} L={L}",
            f"MP_m2 d0  D    pm1 VDD pch W={WP_MD} L={L}",
            f"MN_m1 nm1 INCPB VSS VSS nch W={WN_MD} L={L}",
            f"MN_m2 d0  D     nm1 VSS nch W={WN_MD} L={L}",
            f"MN_mi0 nmi SDN VSS VSS nch W={WN_SM} L={L}",
            f"MN_mi1 d1  d0  nmi VSS nch W={WN_SM} L={L}",
            f"MP_mi0 d1  SDN VDD VDD pch W={WP_SM} L={L}",
            f"MP_mi1 d1  d0  VDD VDD pch W={WP_SM} L={L}",
            f"MP_mf1 pmf d1    VDD VDD pch W={WP_FB} L={L}",
            f"MP_mf2 d0  INCPB pmf VDD pch W={WP_FB} L={L}",
            f"MN_mf1 nmf d1    VSS VSS nch W={WN_FB} L={L}",
            f"MN_mf2 d0  INCP  nmf VSS nch W={WN_FB} L={L}",
            f"MP_tg d2 INCPB d1 VDD pch W={WP_MD} L={L}",
            f"MN_tg d2 INCP  d1 VSS nch W={WN_MD} L={L}",
            f"MP_sr d2 SDN VDD VDD pch W={WP_MD} L={L}",
            f"MN_si n_slv d2 VSS VSS nch W={WN_MD} L={L}",
            f"MP_si n_slv d2 VDD VDD pch W={WP_MD} L={L}",
            f"MP_sf1 psf n_slv VDD VDD pch W={WP_FB} L={L}",
            f"MP_sf2 d2  INCP  psf VDD pch W={WP_FB} L={L}",
            f"MN_sf0 nsf0 SDN   VSS  VSS nch W={WN_FB} L={L}",
            f"MN_sf1 nsf  n_slv nsf0 VSS nch W={WN_FB} L={L}",
            f"MN_sf2 d2   INCPB nsf  VSS nch W={WN_FB} L={L}",
            f"MN_out Q n_slv VSS VSS nch W={WN} L={L}",
            f"MP_out Q n_slv VDD VDD pch W={WP} L={L}",
        ],
        plan={
            "groups": [
                ["MN_c1", "MP_c1", "MN_c2", "MP_c2"],
                ["MP_m1", "MP_m2", "MN_m1", "MN_m2", "MN_mi0", "MN_mi1", "MP_mi0", "MP_mi1"],
                ["MP_mf1", "MP_mf2", "MN_mf1", "MN_mf2"],
                ["MP_tg", "MN_tg"],
                ["MP_sr", "MN_si", "MP_si", "MP_sf1", "MP_sf2", "MN_sf0", "MN_sf1", "MN_sf2"],
                ["MN_out", "MP_out"],
            ],
            "left_ports": ["D", "CP", "SDN"],
            "right_ports": ["Q"],
            "notes": "28T positive-edge DFF with async active-low Preset SDN.",
        },
        spec={
            "category": "sequential", "lef_class": "CORE", "footprint": "dfsnq", "drive": 1.0,
            "pins": {
                "D": {"direction": "input"},
                "CP": {"direction": "input", "clock": True},
                "SDN": {"direction": "input", "async_preset": True},
                "Q": {"direction": "output", "function": "IQ"},
            },
            "sequential": {
                "kind": "ff", "iq": "IQ", "iqn": "IQN",
                "clocked_on": "CP", "next_state": "D", "preset": "!SDN",
            },
            "test_spec": {
                "kind": "dff", "clk": "CP", "data": "D", "sdn": "SDN", "output": "Q", "sequence": [0, 1, 0, 1],
            },
        },
    )

    add_cell(
        "LHQD1", ["D", "E", "Q"],
        [
            f"MN_e1 ENB E   VSS VSS nch W={WN_SM} L={L}",
            f"MP_e1 ENB E   VDD VDD pch W={WP_SM} L={L}",
            f"MN_e2 EN  ENB VSS VSS nch W={WN_SM} L={L}",
            f"MP_e2 EN  ENB VDD VDD pch W={WP_SM} L={L}",
            f"MN_tg d0  EN  D   VSS nch W={WN_MD} L={L}",
            f"MP_tg d0  ENB D   VDD pch W={WP_MD} L={L}",
            f"MN_i1 n_slv d0  VSS VSS nch W={WN_MD} L={L}",
            f"MP_i1 n_slv d0  VDD VDD pch W={WP_MD} L={L}",
            f"MP_fb1 pfb n_slv VDD VDD pch W={WP_FB} L={L}",
            f"MP_fb2 d0  EN    pfb VDD pch W={WP_FB} L={L}",
            f"MN_fb1 nfb n_slv VSS VSS nch W={WN_FB} L={L}",
            f"MN_fb2 d0  ENB   nfb VSS nch W={WN_FB} L={L}",
            f"MN_out Q n_slv VSS VSS nch W={WN} L={L}",
            f"MP_out Q n_slv VDD VDD pch W={WP} L={L}",
        ],
        plan={
            "groups": [
                ["MN_e1", "MP_e1", "MN_e2", "MP_e2"],
                ["MN_tg", "MP_tg", "MN_i1", "MP_i1", "MP_fb1", "MP_fb2", "MN_fb1", "MN_fb2"],
                ["MN_out", "MP_out"],
            ],
            "left_ports": ["D", "E"],
            "right_ports": ["Q"],
            "notes": "14T positive-level-sensitive D latch.",
        },
        spec={
            "category": "sequential", "lef_class": "CORE", "footprint": "lhq", "drive": 1.0,
            "pins": {
                "D": {"direction": "input"},
                "E": {"direction": "input", "enable": True},
                "Q": {"direction": "output", "function": "IQ"},
            },
            "sequential": {
                "kind": "latch", "iq": "IQ", "iqn": "IQN", "enable": "E", "data_in": "D",
            },
            "test_spec": {
                "kind": "latch", "enable": "E", "data": "D", "output": "Q",
            },
        },
    )

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    cdl_p = out / f"{tech.name}_cells.cdl"
    plans_p = out / f"{tech.name}_plans.json"
    spec_p = out / f"{tech.name}_spec.json"
    cdl_p.write_text("\n".join(cdl_blocks) + "\n")
    plans_p.write_text(json.dumps(plans, indent=2) + "\n")
    spec_p.write_text(json.dumps({"library": lib_tag, "total_cells": len(specs), "cells": specs}, indent=2) + "\n")
    return cdl_p, plans_p, spec_p
