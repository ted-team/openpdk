"""SPICE/CDL netlist parser, automatic transistor folder, and AI Symbolic CellPlan."""

from __future__ import annotations

import json
import math
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .tech import CellArch, TechProfile, snap_nearest

_SI_TO_UM = {
    "a": 1e-12,
    "f": 1e-9,
    "p": 1e-6,
    "n": 1e-3,
    "u": 1.0,
    "m": 1e3,
}
_VAL_RE = re.compile(r"^([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?[0-9]+)?)([afpnum])?$", re.I)


def parse_um(token: str) -> float:
    """Parse SPICE micron/SI dimension token into microns."""
    s = token.strip()
    m = _VAL_RE.match(s)
    if not m:
        raise ValueError(f"Cannot parse SPICE dimension: {token!r}")
    val = float(m.group(1))
    suf = m.group(2)
    if suf:
        return round(val * _SI_TO_UM[suf.lower()], 9)
    if 0 < abs(val) < 1e-2:
        return round(val * 1e6, 9)
    return round(val, 9)


@dataclass
class Transistor:
    """A single MOSFET device (or folded finger)."""

    name: str
    drain: str
    gate: str
    source: str
    bulk: str
    model: str
    pol: str  # "n" or "p"
    vt: str   # "svt", "lvt", "hvt"
    w: float  # microns (single finger width after folding)
    l: float  # microns
    orig_name: str = ""
    finger_idx: int = 0
    num_fingers: int = 1

    def __post_init__(self) -> None:
        if not self.orig_name:
            self.orig_name = self.name


@dataclass
class CellNetlist:
    """Parsed transistor-level subcircuit for a standard cell."""

    name: str
    ports: List[str]
    transistors: List[Transistor]
    power_net: str = "VDD"
    ground_net: str = "VSS"

    @property
    def signal_ports(self) -> List[str]:
        pg = {self.power_net.upper(), self.ground_net.upper()}
        return [p for p in self.ports if p.upper() not in pg]

    def to_cdl(self, tech: TechProfile) -> str:
        """Render clean LVS-compatible CDL subcircuit using target PDK model names."""
        ports = list(self.ports)
        up = {p.upper() for p in ports}
        if self.power_net.upper() not in up:
            ports.append(self.power_net)
        if self.ground_net.upper() not in up:
            ports.append(self.ground_net)
        lines = [f".SUBCKT {self.name} {' '.join(ports)}"]
        for t in self.transistors:
            mod = tech.mos_models.get(t.vt, tech.mos_models["svt"])[t.pol]
            # Format clean micron strings matching OpenPDK Calibre LVS precision
            w_s = f"{round(t.w, 6):g}u"
            l_s = f"{round(t.l, 6):g}u"
            lines.append(f"{t.name} {t.drain} {t.gate} {t.source} {t.bulk} {mod} W={w_s} L={l_s}")
        lines.append(f".ENDS {self.name}")
        return "\n".join(lines) + "\n"


@dataclass
class CellPlan:
    """AI-editable symbolic plan guiding deterministic placement, folding, and routing.

    Inspired by finfet-stdcell-layout-playbook ("Plan on paper first"):
    all high-level topology, folding, staging, and routing policies live here,
    while exact micron coordinates remain 100% rule-driven.
    """

    cell_name: str
    cell_kind: str = "auto"  # "auto", "logic", "filler", "tapcell"
    fixed_sites: int = 0     # Explicit site width for FILL1/FILL2/FILL4/TAPCELL (0 = auto)
    min_slots: int = 1
    extra_slots: int = 0
    allow_m2: bool = False
    max_m2_segments: int = 16
    fold_overrides: Dict[str, int] = field(default_factory=dict)
    groups: List[List[str]] = field(default_factory=list)
    gate_order_hint: List[str] = field(default_factory=list)
    left_ports: List[str] = field(default_factory=list)
    right_ports: List[str] = field(default_factory=list)
    priority_nets: List[str] = field(default_factory=list)
    w_scale_n: float = 1.0
    w_scale_p: float = 1.0
    notes: str = ""

    def resolved_kind(self, cell: CellNetlist) -> str:
        if self.cell_kind != "auto":
            return self.cell_kind
        up = cell.name.upper()
        if "TAP" in up and len(cell.transistors) == 0:
            return "tapcell"
        if "FILL" in up and len(cell.transistors) == 0:
            return "filler"
        return "logic"

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "CellPlan":
        known = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in known}
        return cls(**filtered)


def _infer_pol_vt(model: str) -> Tuple[str, str]:
    m = model.lower()
    pol = "p" if m.startswith("p") else "n"
    if "lvt" in m:
        vt = "lvt"
    elif "hvt" in m:
        vt = "hvt"
    else:
        vt = "svt"
    return pol, vt


def parse_cdl(path: str | Path) -> Dict[str, CellNetlist]:
    """Parse a SPICE/CDL file containing one or more `.SUBCKT ... .ENDS` cells."""
    text = Path(path).read_text(errors="replace")
    # Join continuation lines starting with '+'
    raw_lines = text.splitlines()
    lines: List[str] = []
    for ln in raw_lines:
        s = ln.strip()
        if not s or s.startswith("*"):
            continue
        if s.startswith("+") and lines:
            lines[-1] += " " + s[1:].strip()
        else:
            lines.append(s)

    cells: Dict[str, CellNetlist] = {}
    cur_name: Optional[str] = None
    cur_ports: List[str] = []
    cur_tx: List[Transistor] = []

    for ln in lines:
        low = ln.lower()
        if low.startswith(".subckt"):
            toks = ln.split()
            cur_name = toks[1]
            cur_ports = toks[2:]
            cur_tx = []
        elif low.startswith(".ends"):
            if cur_name is not None:
                cells[cur_name] = CellNetlist(
                    name=cur_name,
                    ports=cur_ports,
                    transistors=cur_tx,
                )
            cur_name = None
        elif cur_name is not None and (ln[0] in ("M", "m")):
            toks = ln.split()
            if len(toks) < 6:
                continue
            name, d, g, s, b, mod = toks[:6]
            params: Dict[str, str] = {}
            for tok in toks[6:]:
                if "=" in tok:
                    k, v = tok.split("=", 1)
                    params[k.lower()] = v
            w = parse_um(params.get("w", "0.6u"))
            l = parse_um(params.get("l", "0.18u"))
            nf = int(round(float(params.get("m", params.get("nf", "1")))))
            pol, vt = _infer_pol_vt(mod)
            for idx in range(max(1, nf)):
                tname = name if nf == 1 else f"{name}_m{idx}"
                cur_tx.append(
                    Transistor(
                        name=tname,
                        drain=d,
                        gate=g,
                        source=s,
                        bulk=b,
                        model=mod,
                        pol=pol,
                        vt=vt,
                        w=w,
                        l=l,
                        orig_name=name,
                        finger_idx=idx,
                        num_fingers=nf,
                    )
                )
    return cells


def load_plans(path: str | Path) -> Dict[str, CellPlan]:
    """Load optional JSON dictionary of cell_name -> CellPlan."""
    p = Path(path)
    if not p.is_file():
        return {}
    raw = json.loads(p.read_text())
    out: Dict[str, CellPlan] = {}
    for cname, cfg in raw.items():
        cfg = dict(cfg)
        cfg.setdefault("cell_name", cname)
        out[cname] = CellPlan.from_dict(cfg)
    return out


def prepare_folded_netlist(
    cell: CellNetlist,
    arch: CellArch,
    plan: Optional[CellPlan] = None,
    scale_to_node: bool = False,
) -> Tuple[CellNetlist, List[Transistor]]:
    """Scale (if porting to another node) and fold transistors to fit `arch`.

    Returns:
        scaled_cell: CellNetlist with original (unfolded) logical devices scaled to target node
                     (for LVS source.cdl — Calibre LVS reduces parallel folded fingers automatically!).
        fingers: List[Transistor] after automatic or plan-guided finger folding.
    """
    plan = plan or CellPlan(cell_name=cell.name)
    g = arch.grid
    # Automatically scale widths/lengths when porting a reference netlist to another OpenPDK node
    if scale_to_node and cell.transistors:
        ref_l = min(t.l for t in cell.transistors)
        scale = (arch.l_min / ref_l) if ref_l > 0 else arch.scale_vs_40
    else:
        scale = 1.0

    scaled_txs: List[Transistor] = []
    fingers: List[Transistor] = []

    for tx in cell.transistors:
        w_scale = plan.w_scale_p if tx.pol == "p" else plan.w_scale_n
        l_target = max(arch.l_min, snap_nearest(tx.l * scale, g))
        w_max = arch.w_p_max if tx.pol == "p" else arch.w_n_max
        w_raw = tx.w * scale * w_scale

        # Determine finger count
        if tx.name in plan.fold_overrides:
            nf = max(1, int(plan.fold_overrides[tx.name]))
        elif tx.orig_name in plan.fold_overrides:
            nf = max(1, int(plan.fold_overrides[tx.orig_name]))
        else:
            nf = max(1, int(math.ceil((w_raw - 1e-9) / w_max)))

        # Snap single-finger width cleanly to manufacturing grid and clamp to [min_wf, w_max]
        wf = snap_nearest(w_raw / nf, g)
        if wf > w_max + 1e-9:
            nf += 1
            wf = snap_nearest(w_raw / nf, g)
        wf = max(arch.min_wf, min(w_max, wf))
        w_total = round(wf * nf, 9)

        scaled_txs.append(
            Transistor(
                name=tx.name,
                drain=tx.drain,
                gate=tx.gate,
                source=tx.source,
                bulk=tx.bulk,
                model=tx.model,
                pol=tx.pol,
                vt=tx.vt,
                w=w_total,
                l=l_target,
                orig_name=tx.orig_name,
                finger_idx=0,
                num_fingers=1,
            )
        )
        for fi in range(nf):
            fname = tx.name if nf == 1 else f"{tx.name}_f{fi}"
            fingers.append(
                Transistor(
                    name=fname,
                    drain=tx.drain,
                    gate=tx.gate,
                    source=tx.source,
                    bulk=tx.bulk,
                    model=tx.model,
                    pol=tx.pol,
                    vt=tx.vt,
                    w=wf,
                    l=l_target,
                    orig_name=tx.orig_name,
                    finger_idx=fi,
                    num_fingers=nf,
                )
            )

    scaled_cell = CellNetlist(
        name=cell.name,
        ports=list(cell.ports),
        transistors=scaled_txs,
        power_net=cell.power_net,
        ground_net=cell.ground_net,
    )
    return scaled_cell, fingers
