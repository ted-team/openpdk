"""Unified Standard Cell Functional & Library Metadata Specification.

Single source of truth driving:
- LEF pin directions and MACRO CLASS (CORE / SPACER / WELLTAP / TIEHIGH / TIELOW)
- Spectre post-layout functional verification (const / comb / multi-out / dff / async-reset/set / latch)
- K-Lib Liberty (.lib) characterization arcs, boolean functions, sequential equations & constraints
- Behavioral Verilog (.v) standard cell simulation library generation
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from .netlist import CellNetlist


@dataclass
class PinSpec:
    """Electrical and logical metadata for one signal pin of a standard cell."""

    name: str
    direction: str  # "input" or "output"
    function: str = ""  # Liberty boolean function (for output pins)
    clock: bool = False
    async_clear: bool = False   # Active-low CDN
    async_preset: bool = False  # Active-low SDN
    enable: bool = False        # Latch enable E
    max_capacitance_pf: Optional[float] = None

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, name: str, data: dict) -> "PinSpec":
        return cls(
            name=name,
            direction=str(data.get("direction", "input")).lower(),
            function=str(data.get("function", "")),
            clock=bool(data.get("clock", False)),
            async_clear=bool(data.get("async_clear", False)),
            async_preset=bool(data.get("async_preset", False)),
            enable=bool(data.get("enable", False)),
            max_capacitance_pf=data.get("max_capacitance_pf"),
        )


@dataclass
class SequentialSpec:
    """Sequential state-element specification for Liberty ff()/latch() and K-lib char."""

    kind: str  # "ff" or "latch"
    iq: str = "IQ"
    iqn: str = "IQN"
    clocked_on: str = ""    # e.g., "CP"
    next_state: str = ""    # e.g., "D"
    enable: str = ""        # e.g., "E" (for latch)
    data_in: str = ""       # e.g., "D" (for latch)
    clear: str = ""         # e.g., "!CDN"
    preset: str = ""        # e.g., "!SDN"
    clear_preset_var1: str = "L"
    clear_preset_var2: str = "L"

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "SequentialSpec":
        return cls(
            kind=str(data["kind"]).lower(),
            iq=str(data.get("iq", "IQ")),
            iqn=str(data.get("iqn", "IQN")),
            clocked_on=str(data.get("clocked_on", "")),
            next_state=str(data.get("next_state", "")),
            enable=str(data.get("enable", "")),
            data_in=str(data.get("data_in", "")),
            clear=str(data.get("clear", "")),
            preset=str(data.get("preset", "")),
            clear_preset_var1=str(data.get("clear_preset_var1", "L")),
            clear_preset_var2=str(data.get("clear_preset_var2", "L")),
        )


@dataclass
class CellSpec:
    """Complete functional, physical-class, and characterization metadata for a cell."""

    name: str
    category: str = "combinational"
    lef_class: str = "CORE"  # CORE | CORE SPACER | CORE WELLTAP | CORE TIEHIGH | CORE TIELOW
    footprint: str = ""
    drive: float = 1.0
    dont_use: bool = False
    dont_touch: bool = False
    is_clock_cell: bool = False
    is_filler: bool = False
    is_tapcell: bool = False
    pins: Dict[str, PinSpec] = field(default_factory=dict)
    sequential: Optional[SequentialSpec] = None
    test_spec: Optional[dict] = None
    verilog_expr: Dict[str, str] = field(default_factory=dict)  # Optional explicit Verilog RHS per output
    notes: str = ""

    @property
    def input_pins(self) -> List[str]:
        return [p.name for p in self.pins.values() if p.direction == "input"]

    @property
    def output_pins(self) -> List[str]:
        return [p.name for p in self.pins.values() if p.direction == "output"]

    def pin_direction(self, pname: str) -> Optional[str]:
        ps = self.pins.get(pname)
        if ps is None:
            for k, v in self.pins.items():
                if k.upper() == pname.upper():
                    ps = v
                    break
        return ps.direction.upper() if ps else None

    def to_dict(self) -> dict:
        d = asdict(self)
        d["pins"] = {k: v.to_dict() for k, v in self.pins.items()}
        d["sequential"] = self.sequential.to_dict() if self.sequential else None
        return d

    @classmethod
    def from_dict(cls, name: str, data: dict) -> "CellSpec":
        pins = {
            pn: PinSpec.from_dict(pn, pd)
            for pn, pd in data.get("pins", {}).items()
        }
        seq_raw = data.get("sequential")
        seq = SequentialSpec.from_dict(seq_raw) if isinstance(seq_raw, dict) else None
        return cls(
            name=name,
            category=str(data.get("category", "combinational")),
            lef_class=str(data.get("lef_class", "CORE")),
            footprint=str(data.get("footprint", "")),
            drive=float(data.get("drive", 1.0)),
            dont_use=bool(data.get("dont_use", False)),
            dont_touch=bool(data.get("dont_touch", False)),
            is_clock_cell=bool(data.get("is_clock_cell", False)),
            is_filler=bool(data.get("is_filler", False)),
            is_tapcell=bool(data.get("is_tapcell", False)),
            pins=pins,
            sequential=seq,
            test_spec=data.get("test_spec"),
            verilog_expr=dict(data.get("verilog_expr", {})),
            notes=str(data.get("notes", "")),
        )


def load_cell_specs(path: str | Path) -> Dict[str, CellSpec]:
    """Load cell specifications from a JSON catalog file."""
    p = Path(path)
    if not p.is_file():
        return {}
    raw = json.loads(p.read_text())
    entries = raw.get("cells", raw) if isinstance(raw, dict) else {}
    return {cname: CellSpec.from_dict(cname, cfg) for cname, cfg in entries.items()}


def infer_cell_spec(cell: CellNetlist, kind: str = "logic", test_spec: Optional[dict] = None) -> CellSpec:
    """Fallback heuristic CellSpec when no explicit spec catalog entry is provided."""
    up = cell.name.upper()
    if kind == "tapcell" or ("TAP" in up and not cell.transistors):
        return CellSpec(
            name=cell.name, category="physical", lef_class="CORE WELLTAP",
            footprint="tapcell", drive=0.0, dont_use=True, dont_touch=True, is_tapcell=True,
        )
    if kind == "filler" or ("FILL" in up and not cell.transistors):
        return CellSpec(
            name=cell.name, category="physical", lef_class="CORE SPACER",
            footprint="fill", drive=0.0, dont_use=True, dont_touch=True, is_filler=True,
        )
    lef_class = "CORE"
    if up.startswith("TIEH"):
        lef_class = "CORE TIEHIGH"
    elif up.startswith("TIEL"):
        lef_class = "CORE TIELOW"

    # Determine output pins cleanly using test_spec first (avoids MUX 'S' ambiguity!)
    out_set = set()
    if test_spec:
        if "outputs" in test_spec:
            out_set.update(p.upper() for p in test_spec["outputs"])
        elif "output" in test_spec:
            out_set.add(str(test_spec["output"]).upper())
        if test_spec.get("qn"):
            out_set.add(str(test_spec["qn"]).upper())
    else:
        default_outs = {"Y", "Q", "QN", "Z", "ZN", "OUT", "CO", "SO"}
        for p in cell.signal_ports:
            if p.upper() in default_outs:
                out_set.add(p.upper())

    pins: Dict[str, PinSpec] = {}
    for p in cell.signal_ports:
        d = "output" if p.upper() in out_set else "input"
        pins[p] = PinSpec(name=p, direction=d, clock=(p.upper() in ("CP", "CLK", "CK")))
    return CellSpec(
        name=cell.name,
        category="physical" if lef_class != "CORE" else "combinational",
        lef_class=lef_class,
        footprint=cell.name.lower(),
        drive=1.0,
        dont_use=(lef_class != "CORE"),
        pins=pins,
        test_spec=test_spec,
    )
