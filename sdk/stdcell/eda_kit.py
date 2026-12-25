"""Industrial EDA Frontend/Backend Kit Generators for OpenPDK Standard Cell Libraries.

Generates Synopsys & Mentor-compatible physical/logical kit collateral directly from
OpenPDK `TechProfile`, `CellArch`, and `CellSpec`:
- Behavioral Verilog-2001 standard cell library (`*.v`) with `specify` blocks for VCS & SDF
- Synopsys ICC2 Technology File (`*.tf`) strictly mirroring OpenPDK DRC & GDS layers
- StarRC Interconnect Technology File (`*.itf`), Layer Map (`*.layermap`), and `grdgenxo` `.tluplus`
- ICC2 GDS Stream-Out Layer Map (`*_gds.map`)
- KLayout Full-Chip GDS Merger (`merge_chip_gds`) & Post-PnR Verilog-to-CDL Converter (`verilog_to_cdl`)
  for independent full-chip Mentor Calibre DRC & LVS signoff
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import klayout.db as db

from .cell_spec import CellSpec
from .lef_gen import _metal_stack_params
from .tech import CellArch, TechProfile


def _liberty_expr_to_verilog(expr: str) -> str:
    """Convert a Liberty boolean expression (`!(A1 * A2)`, `(A ^ B)`) to Verilog syntax."""
    s = expr.strip()
    if s in ("0", "1"):
        return f"1'b{s}"
    # Liberty operators: ! (not), * / & (and), + / | (or), ^ (xor), ' (postfix invert)
    # Handle postfix prime like (A & B)' or A'
    while "'" in s:
        s = re.sub(r"(\([^()]+\)|[A-Za-z_][A-Za-z0-9_]*)'", r"(~\1)", s)
    s = s.replace("!", "~").replace("*", "&").replace("+", "|")
    return s


def emit_verilog_lib(
    cell_specs: Sequence[CellSpec],
    out_path: str | Path,
) -> Path:
    """Emit a simulation & SDF-ready behavioral Verilog-2001 standard cell library."""
    lines: List[str] = [
        "`timescale 1ns/1ps",
        "`celldefine",
        "",
        "// Auto-generated behavioral Verilog library for VCS zero-delay & SDF gate-level simulation",
        "",
    ]

    for spec in cell_specs:
        ports = list(spec.pins.keys())
        if not ports:
            # Physical-only cells (FILL*, TAPCELL): empty modules for structural netlist compatibility
            lines.extend([
                f"module {spec.name} ();",
                "endmodule",
                "",
            ])
            continue

        in_pins = spec.input_pins
        out_pins = spec.output_pins
        lines.append(f"module {spec.name} ({', '.join(ports)});")
        for p in out_pins:
            lines.append(f"  output {p};")
        for p in in_pins:
            lines.append(f"  input  {p};")

        if spec.sequential is None:
            # Combinational or Tie cell
            for op in out_pins:
                rhs = spec.verilog_expr.get(op)
                if not rhs:
                    fn = spec.pins[op].function
                    rhs = _liberty_expr_to_verilog(fn) if fn else "1'b0"
                lines.append(f"  assign {op} = {rhs};")
            # Specify block for SDF back-annotation on all combinational input -> output paths
            if in_pins and out_pins:
                lines.append("  specify")
                for ip in in_pins:
                    for op in out_pins:
                        lines.append(f"    ({ip} => {op}) = (0.010, 0.010);")
                lines.append("  endspecify")
        elif spec.sequential.kind == "ff":
            seq = spec.sequential
            clk = seq.clocked_on
            d_pin = seq.next_state
            cdn = seq.clear.lstrip("!~").strip() if seq.clear else ""
            sdn = seq.preset.lstrip("!~").strip() if seq.preset else ""

            lines.append("  reg iq;")
            sens = [f"posedge {clk}"]
            if cdn:
                sens.append(f"negedge {cdn}")
            if sdn:
                sens.append(f"negedge {sdn}")
            lines.append(f"  always @({' or '.join(sens)}) begin")
            if cdn and sdn:
                lines.append(f"    if (!{cdn}) iq <= 1'b0;")
                lines.append(f"    else if (!{sdn}) iq <= 1'b1;")
                lines.append(f"    else iq <= {d_pin};")
            elif cdn:
                lines.append(f"    if (!{cdn}) iq <= 1'b0;")
                lines.append(f"    else iq <= {d_pin};")
            elif sdn:
                lines.append(f"    if (!{sdn}) iq <= 1'b1;")
                lines.append(f"    else iq <= {d_pin};")
            else:
                lines.append(f"    iq <= {d_pin};")
            lines.append("  end")
            for op in out_pins:
                fn = spec.pins[op].function.strip().upper()
                if fn in ("IQN", "!IQ", "~IQ") or op.upper() == "QN":
                    lines.append(f"  assign {op} = ~iq;")
                else:
                    lines.append(f"  assign {op} = iq;")
            lines.append("  specify")
            for op in out_pins:
                lines.append(f"    (posedge {clk} => ({op} +: {d_pin})) = (0.040, 0.040);")
                if cdn:
                    lines.append(f"    (negedge {cdn} => ({op} +: 1'b0)) = (0.030, 0.030);")
                if sdn:
                    lines.append(f"    (negedge {sdn} => ({op} +: 1'b1)) = (0.030, 0.030);")
            lines.append("  endspecify")
        elif spec.sequential.kind == "latch":
            seq = spec.sequential
            en = seq.enable
            d_pin = seq.data_in
            lines.append("  reg iq;")
            lines.append(f"  always @({en} or {d_pin}) begin")
            lines.append(f"    if ({en}) iq = {d_pin};")
            lines.append("  end")
            for op in out_pins:
                fn = spec.pins[op].function.strip().upper()
                if fn in ("IQN", "!IQ", "~IQ") or op.upper() == "QN":
                    lines.append(f"  assign {op} = ~iq;")
                else:
                    lines.append(f"  assign {op} = iq;")
            lines.append("  specify")
            for op in out_pins:
                lines.append(f"    ({d_pin} => {op}) = (0.030, 0.030);")
                lines.append(f"    ({en} => {op}) = (0.030, 0.030);")
            lines.append("  endspecify")

        lines.append("endmodule")
        lines.append("")

    lines.append("`endcelldefine")
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(lines) + "\n")
    return p


def emit_icc2_techfile(
    tech: TechProfile,
    arch: CellArch,
    out_path: str | Path,
    site_name: str = "core_site",
) -> Path:
    """Emit a Synopsys ICC2 / Milkyway Technology File (`.tf`) mirroring OpenPDK rules & GDS layers."""
    stack = _metal_stack_params(tech, arch)
    grid_dbu = max(1, int(round(tech.grid * tech.dbu)))

    # Color & pattern palette for clean ICC2 GUI / inspection
    m_colors = {"M1": "cyan", "M2": "yellow", "M3": "green", "M4": "magenta"}
    v_colors = {"V1": "purple", "V2": "orange", "V3": "red"}
    th_scale = min(4.0, max(1.0, arch.l_min / 0.028))
    m_thick = {
        "M1": round(0.12 * th_scale, 4),
        "M2": round(0.14 * th_scale, 4),
        "M3": round(0.16 * th_scale, 4),
        "M4": round(0.30 * th_scale, 4),
    }
    max_metal_w = round(max(20.0, 20.0 * th_scale), 1)

    lines: List[str] = [
        f"/* Synopsys ICC2 Technology File auto-generated for OpenPDK {tech.name} */",
        "",
        "Technology {",
        f'  name                  = "{tech.name}_bwp{arch.num_tracks}t"',
        '  date                  = "2026-12-19"',
        "  dielectric            = 3.45e-05",
        '  unitTimeName          = "ns"',
        "  timePrecision         = 1000",
        '  unitLengthName        = "micron"',
        f"  lengthPrecision       = {tech.dbu}",
        f"  gridResolution        = {grid_dbu}",
        '  unitResistanceName    = "ohm"',
        "  resistancePrecision   = 1000000",
        '  unitCapacitanceName   = "pf"',
        "  capacitancePrecision  = 1000000",
        '  unitVoltageName       = "v"',
        "  voltagePrecision      = 1000000",
        '  unitCurrentName       = "ma"',
        "  currentPrecision      = 1000000",
        '  unitPowerName         = "nw"',
        "  powerPrecision        = 1000000",
        '  unitInductanceName    = "nh"',
        "  inductancePrecision   = 1000000",
        "  minBaselineTemperature = 25",
        "  nomBaselineTemperature = 25",
        "  maxBaselineTemperature = 25",
        "}",
        "",
        f'Tile "{site_name}" {{',
        f"  width                 = {arch.cpp:.4f}",
        f"  height                = {arch.cell_height:.4f}",
        "}",
        "",
    ]

    # Front-end non-routing reference layers (matching OpenPDK GDS layer numbers)
    fe_layers = [
        ("OD", tech.layers.get("OD", (1, 0))[0], "diff", "green"),
        ("PO", tech.layers.get("PO", (2, 0))[0], "poly", "red"),
        ("CT", tech.layers.get("CT", (3, 0))[0], "polyCont", "white"),
        ("NW", tech.layers.get("NW", (5, 0))[0], "nwell", "tan"),
        ("NP", tech.layers.get("NP", (6, 0))[0], "nimp", "blue"),
        ("PP", tech.layers.get("PP", (7, 0))[0], "pimp", "pink"),
    ]
    for lname, lnum, mask, col in fe_layers:
        lines.extend([
            f'Layer "{lname}" {{',
            f"  layerNumber           = {lnum}",
            f'  maskName              = "{mask}"',
            "  isDefaultLayer        = 1",
            "  visible               = 1",
            "  selectable            = 1",
            "  blink                 = 0",
            f'  color                 = "{col}"',
            '  lineStyle             = "solid"',
            '  pattern               = "solid"',
            "  pitch                 = 0",
            "  defaultWidth          = 0",
            "  minWidth              = 0",
            "  minSpacing            = 0",
            "}",
            "",
        ])

    # Routing metal layers (M1..M4)
    for idx, m in enumerate(stack["metals"], start=1):
        lname = m["name"]
        lnum = tech.layers.get(lname, (10 + 2 * (idx - 1), 0))[0]
        th = m_thick.get(lname, 0.15)
        lines.extend([
            f'Layer "{lname}" {{',
            f"  layerNumber           = {lnum}",
            f'  maskName              = "metal{idx}"',
            "  isDefaultLayer        = 1",
            "  visible               = 1",
            "  selectable            = 1",
            "  blink                 = 0",
            f'  color                 = "{m_colors.get(lname, "cyan")}"',
            '  lineStyle             = "solid"',
            '  pattern               = "dot"',
            f"  pitch                 = {m['pitch']:.4f}",
            f"  defaultWidth          = {m['w']:.4f}",
            f"  minWidth              = {m['w']:.4f}",
            f"  minSpacing            = {m['s']:.4f}",
            f"  minArea               = {round(max(m['w'] * m['w'] * 2.0, 0.005), 5):.5f}",
            f"  maxWidth              = {max_metal_w:.1f}",
            f"  unitMinThickness      = {th:.4f}",
            f"  unitNomThickness      = {th:.4f}",
            f"  unitMaxThickness      = {th:.4f}",
            f"  unitMinResistance     = {m['r_sq'] * 0.9:.6f}",
            f"  unitNomResistance     = {m['r_sq']:.6f}",
            f"  unitMaxResistance     = {m['r_sq'] * 1.1:.6f}",
            f"  unitMinCapacitance    = {m['c_area'] * 0.9:.7f}",
            f"  unitNomCapacitance    = {m['c_area']:.7f}",
            f"  unitMaxCapacitance    = {m['c_area'] * 1.1:.7f}",
            "}",
            "",
        ])

    # Via cut layers (V1..V3)
    for idx, v in enumerate(stack["vias"], start=1):
        vname = v["name"]
        lnum = tech.layers.get(vname, (11 + 2 * (idx - 1), 0))[0]
        lines.extend([
            f'Layer "{vname}" {{',
            f"  layerNumber           = {lnum}",
            f'  maskName              = "via{idx}"',
            "  isDefaultLayer        = 1",
            "  visible               = 1",
            "  selectable            = 1",
            "  blink                 = 0",
            f'  color                 = "{v_colors.get(vname, "purple")}"',
            '  lineStyle             = "solid"',
            '  pattern               = "solid"',
            "  pitch                 = 0",
            f"  defaultWidth          = {v['w']:.4f}",
            f"  minWidth              = {v['w']:.4f}",
            f"  minSpacing            = {v['s']:.4f}",
            f"  unitMinResistance     = {v['res'] * 0.9:.4f}",
            f"  unitNomResistance     = {v['res']:.4f}",
            f"  unitMaxResistance     = {v['res'] * 1.1:.4f}",
            "}",
            "",
        ])

    # ContactCode definitions (exact 4-sided enclosure matching OpenPDK Calibre DRC!)
    cc_num = 1
    for v in stack["vias"]:
        vname = v["name"]
        bot = v["bot"]
        top = v["top"]
        # 1-cut default via
        lines.extend([
            f'ContactCode "VIA_{bot}_{top}" {{',
            f"  contactCodeNumber     = {cc_num}",
            f'  cutLayer              = "{vname}"',
            f'  lowerLayer            = "{bot}"',
            f'  upperLayer            = "{top}"',
            "  isDefaultContact      = 1",
            f"  cutWidth              = {v['w']:.4f}",
            f"  cutHeight             = {v['w']:.4f}",
            f"  lowerLayerEncWidth    = {v['enc_bot']:.4f}",
            f"  lowerLayerEncHeight   = {v['enc_bot']:.4f}",
            f"  upperLayerEncWidth    = {v['enc_top']:.4f}",
            f"  upperLayerEncHeight   = {v['enc_top']:.4f}",
            f"  minCutSpacing         = {v['s']:.4f}",
            f"  unitMinResistance     = {v['res'] * 0.9:.4f}",
            f"  unitNomResistance     = {v['res']:.4f}",
            f"  unitMaxResistance     = {v['res'] * 1.1:.4f}",
            "}",
            "",
        ])
        cc_num += 1

    # Separate DesignRule block per (metal, via) pair for zero ICC2 warnings
    for v in stack["vias"]:
        lines.extend([
            "DesignRule {",
            f'  layer1                = "{v["bot"]}"',
            f'  layer2                = "{v["name"]}"',
            f"  minEnclosure          = {v['enc_bot']:.4f}",
            "}",
            "",
            "DesignRule {",
            f'  layer1                = "{v["top"]}"',
            f'  layer2                = "{v["name"]}"',
            f"  minEnclosure          = {v['enc_top']:.4f}",
            "}",
            "",
        ])

    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(lines) + "\n")
    return p


def emit_starrc_itf_and_map(
    tech: TechProfile,
    arch: CellArch,
    out_dir: str | Path,
    lib_name: str,
) -> Tuple[Path, Path]:
    """Emit StarRC ITF (calibrated to OpenPDK `pex` sheet R & intrinsic C) and ICC2-to-ITF layermap."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stack = _metal_stack_params(tech, arch)
    metals = stack["metals"]
    vias = stack["vias"]

    # Non-overlapping dielectric + conductor stackup for StarRC grdgenxo 3D solver
    th_scale = min(4.0, max(1.0, arch.l_min / 0.028))
    m_thick = [round(x * th_scale, 4) for x in (0.120, 0.140, 0.160, 0.300)]
    d_below = [round(x * th_scale, 4) for x in (0.220, 0.280, 0.320, 0.500)]

    po_w = tech.rule("PO.W", 0.028)
    po_s = tech.rule("PO.S", 0.080)
    ct_w = tech.rule("CT.W", 0.040)

    itf_lines: List[str] = [
        f"TECHNOLOGY = {lib_name}",
        "GLOBAL_TEMPERATURE = 25.0",
        "DIELECTRIC PASSIVATION { THICKNESS=0.500 ER=3.9 }",
    ]
    for idx in reversed(range(len(metals))):
        m = metals[idx]
        th = m_thick[idx]
        itf_lines.append(
            f"CONDUCTOR metal{idx+1} {{ THICKNESS={th:.4f} WMIN={m['w']:.4f} SMIN={m['s']:.4f} RPSQ={m['r_sq']:.4f} }}"
        )
        dname = f"IMD{idx}" if idx > 0 else "PMD"
        itf_lines.append(f"DIELECTRIC {dname} {{ THICKNESS={d_below[idx]:.4f} ER=3.9 }}")
    itf_lines.append(
        f"CONDUCTOR poly {{ THICKNESS=0.080 WMIN={po_w:.4f} SMIN={po_s:.4f} RPSQ=10.0000 }}"
    )
    itf_lines.append("DIELECTRIC GOX { THICKNESS=0.010 ER=3.9 }")

    for idx, v in enumerate(vias, start=1):
        area = round(v["w"] * v["w"], 6)
        itf_lines.append(
            f"VIA via{idx} {{ FROM=metal{idx} TO=metal{idx+1} AREA={area:.6f} RPV={v['res']:.4f} }}"
        )
    itf_lines.append(
        f"VIA polyCont {{ FROM=poly TO=metal1 AREA={round(ct_w * ct_w, 6):.6f} RPV=15.0000 }}"
    )

    itf_path = out / f"{lib_name}.itf"
    itf_path.write_text("\n".join(itf_lines) + "\n")

    map_lines = [
        "conducting_layers",
        "poly   poly",
        "metal1 metal1",
        "metal2 metal2",
        "metal3 metal3",
        "metal4 metal4",
        "via_layers",
        "polyCont polyCont",
        "via1 via1",
        "via2 via2",
        "via3 via3",
    ]
    map_path = out / f"{lib_name}.layermap"
    map_path.write_text("\n".join(map_lines) + "\n")
    return itf_path, map_path


def compile_tluplus(
    itf_path: str | Path,
    out_tluplus: str | Path,
    work_dir: Optional[str | Path] = None,
) -> Tuple[bool, str]:
    """Compile a StarRC `.itf` file into a binary `.tluplus` model via `grdgenxo`."""
    grdgenxo = shutil.which("grdgenxo")
    if not grdgenxo:
        return False, "grdgenxo not found in PATH"

    itf = Path(itf_path).resolve()
    out_p = Path(out_tluplus).resolve()
    out_p.parent.mkdir(parents=True, exist_ok=True)
    wd = Path(work_dir).resolve() if work_dir else out_p.parent / "grdgenxo_work"
    wd.mkdir(parents=True, exist_ok=True)

    # Run grdgenxo in batch mode: `grdgenxo -itf2TLUPlus -i <itf> -o <out.tluplus>`
    proc = subprocess.run(
        [grdgenxo, "-itf2TLUPlus", "-i", str(itf), "-o", str(out_p)],
        cwd=wd,
        capture_output=True,
        text=True,
        timeout=300,
    )
    log = proc.stdout + "\n" + proc.stderr
    (wd / "grdgenxo.log").write_text(log)
    ok = out_p.is_file() and out_p.stat().st_size > 1024 and ("ERROR:" not in log)
    return ok, log


def emit_gds_layer_map(
    tech: TechProfile,
    out_path: str | Path,
) -> Path:
    """Emit ICC2 `write_gds -layer_map` mapping file matching OpenPDK GDS layers/datatypes."""
    lines = [
        "# ICC2 write_gds layer map matching OpenPDK GDSII stream numbers",
        "# Format: <ic_layer_name> <purpose> <gds_layer> <gds_datatype>",
    ]
    for lname in ("OD", "PO", "CT", "NW", "NP", "PP", "M1", "V1", "M2", "V2", "M3", "V3", "M4"):
        if lname in tech.layers:
            gl, gd = tech.layers[lname]
            lines.append(f"{lname:<8s} drawing {gl:<4d} {gd}")
        if lname in tech.pin_layers:
            pl, pd = tech.pin_layers[lname]
            lines.append(f"{lname:<8s} pin     {pl:<4d} {pd}")
        if lname in tech.label_layers:
            tl, td = tech.label_layers[lname]
            lines.append(f"{lname:<8s} label   {tl:<4d} {td}")
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(lines) + "\n")
    return p


def merge_chip_gds(
    routed_gds: str | Path,
    stdcell_gds: str | Path,
    top_cell: str,
    tech: TechProfile,
    out_path: str | Path,
    keep_top_labels_only: bool = True,
) -> Path:
    """Merge ICC2 routed top-level GDS with full transistor-level standard cell library GDS.

    Replaces empty/frame standard cell definitions inside `routed_gds` with the real
    transistor-level cells from `stdcell_gds`, strips interior stdcell signal labels
    (leaving top-level IO + VDD/VSS port labels intact for Calibre LVS), and writes a
    clean, tapeout-ready GDSII file ready for full-chip Calibre DRC & LVS.
    """
    chip = db.Layout()
    chip.read(str(routed_gds))

    lib = db.Layout()
    lib.read(str(stdcell_gds))

    # Build map of real stdcell library cell names -> lib cell object
    lib_cells = {c.name: c for c in lib.each_cell()}

    # Normalize DBU if routed_gds (e.g. ICC2 0.0001um) differs from stdcell_gds (0.001um = mock28 PRECISION 1000)
    if abs(chip.dbu - lib.dbu) > 1e-12:
        scale = chip.dbu / lib.dbu
        out_chip = db.Layout()
        out_chip.dbu = lib.dbu
        # Copy all cells and transform every shape & instance placement by `scale` (integer DBU!)
        t_scale = db.ICplxTrans(scale)
        old_to_new: Dict[int, db.Cell] = {}
        for c in chip.each_cell():
            old_to_new[c.cell_index()] = out_chip.create_cell(c.name)
        layer_map_norm = {li: out_chip.layer(chip.get_info(li)) for li in chip.layer_indices()}
        for c in chip.each_cell():
            nc = old_to_new[c.cell_index()]
            for src_li, dst_li in layer_map_norm.items():
                for sh in c.shapes(src_li).each():
                    if sh.is_text():
                        tx = sh.text
                        nc.shapes(dst_li).insert(
                            db.Text(tx.string, db.Trans(int(round(tx.x * scale)), int(round(tx.y * scale))))
                        )
                    elif sh.is_box():
                        b = sh.box
                        nc.shapes(dst_li).insert(
                            db.Box(
                                int(round(b.left * scale)), int(round(b.bottom * scale)),
                                int(round(b.right * scale)), int(round(b.top * scale)),
                            )
                        )
                    elif sh.is_polygon():
                        nc.shapes(dst_li).insert(sh.polygon.transformed(t_scale))
                    elif sh.is_path():
                        nc.shapes(dst_li).insert(sh.path.polygon().transformed(t_scale))
            for inst in c.each_inst():
                tr = inst.trans
                ntr = db.Trans(tr.rot, tr.is_mirror(), int(round(tr.disp.x * scale)), int(round(tr.disp.y * scale)))
                if inst.is_regular_array():
                    va = db.Vector(int(round(inst.a.x * scale)), int(round(inst.a.y * scale)))
                    vb = db.Vector(int(round(inst.b.x * scale)), int(round(inst.b.y * scale)))
                    nc.insert(db.CellInstArray(old_to_new[inst.cell_index].cell_index(), ntr, va, vb, inst.na, inst.nb))
                else:
                    nc.insert(db.CellInstArray(old_to_new[inst.cell_index].cell_index(), ntr))
        chip = out_chip

    # Build layer index mapping from lib -> chip
    lib_to_chip_layer: Dict[int, int] = {}
    for li in lib.layer_indices():
        info = lib.get_info(li)
        lib_to_chip_layer[li] = chip.layer(info)

    # Label layers to strip inside stdcells (avoid floating interior port labels colliding at chip top!)
    label_tuples = set(tech.label_layers.values())

    replaced = 0
    for c in list(chip.each_cell()):
        if c.name == top_cell:
            continue
        src = lib_cells.get(c.name)
        if src is None:
            continue
        # Clear ICC2 frame shapes inside this stdcell and copy exact real transistor-level shapes!
        for li in list(chip.layer_indices()):
            c.shapes(li).clear()
        for src_li, dst_li in lib_to_chip_layer.items():
            info = lib.get_info(src_li)
            if keep_top_labels_only and (info.layer, info.datatype) in label_tuples:
                continue
            c.shapes(dst_li).insert(src.shapes(src_li))
        replaced += 1

    # Also ensure top-level pin texts on M1..M4 exist on OpenPDK label datatype (x/2) for Calibre LVS!
    top = chip.cell(top_cell)
    if top is None:
        top = chip.top_cell()
    if top is not None:
        # ICC2 sometimes writes port text onto drawing (x/0) or pin (x/1); copy texts cleanly onto label (x/2)
        for mname in ("M1", "M2", "M3", "M4"):
            if mname not in tech.layers or mname not in tech.label_layers:
                continue
            gl, _ = tech.layers[mname]
            tl, td = tech.label_layers[mname]
            dst_lbl = chip.layer(tl, td)
            existing = {
                (sh.text.string, sh.text.x, sh.text.y)
                for sh in top.shapes(dst_lbl).each()
                if sh.is_text()
            }
            for src_dt in (0, 1):
                src_li = chip.find_layer(gl, src_dt)
                if src_li is None:
                    continue
                for sh in list(top.shapes(src_li).each()):
                    if sh.is_text():
                        key = (sh.text.string, sh.text.x, sh.text.y)
                        if key not in existing:
                            top.shapes(dst_lbl).insert(sh.text)
                            existing.add(key)

    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    chip.write(str(p))
    return p


def verilog_to_cdl(
    verilog_path: str | Path,
    stdcell_cdl_path: str | Path,
    top_module: str,
    out_cdl_path: str | Path,
    power_net: str = "VDD",
    ground_net: str = "VSS",
) -> Path:
    """Convert a flat post-PnR gate-level structural Verilog netlist into Calibre-LVS CDL.

    Includes `stdcell_cdl_path` subcircuit definitions, skips empty physical cells
    (`FILL*`, `TAPCELL` — which have 0 devices in CDL so Calibre LVS ignores them cleanly),
    and expands bus ports/wires into scalar `<name>[i]` nets matching ICC2 pin labels!
    """
    # Parse stdcell CDL port orders
    cdl_text = Path(stdcell_cdl_path).read_text(errors="replace")
    subckt_ports: Dict[str, List[str]] = {}
    subckt_has_devices: Dict[str, bool] = {}
    cur_sc: Optional[str] = None
    for raw_ln in cdl_text.splitlines():
        ln = raw_ln.strip()
        if not ln or ln.startswith("*"):
            continue
        low = ln.lower()
        if low.startswith(".subckt"):
            toks = ln.split()
            cur_sc = toks[1]
            subckt_ports[cur_sc] = toks[2:]
            subckt_has_devices[cur_sc] = False
        elif low.startswith(".ends"):
            cur_sc = None
        elif cur_sc is not None and ln[0].upper() in ("M", "R", "C", "D", "Q", "X"):
            subckt_has_devices[cur_sc] = True

    # Strip comments from Verilog
    v_txt = Path(verilog_path).read_text(errors="replace")
    v_txt = re.sub(r"//.*", "", v_txt)
    v_txt = re.sub(r"/\*.*?\*/", "", v_txt, flags=re.S)

    # Locate top module block
    m_mod = re.search(
        rf"\bmodule\s+{re.escape(top_module)}\s*\((.*?)\)\s*;(.*?)\bendmodule\b",
        v_txt,
        re.S,
    )
    if not m_mod:
        raise ValueError(f"Module {top_module} not found in {verilog_path}")
    raw_port_list = [tok.strip() for tok in m_mod.group(1).split(",") if tok.strip()]
    body = m_mod.group(2)

    # Parse bus widths of ports and wires
    bus_ranges: Dict[str, Tuple[int, int]] = {}
    for m_decl in re.finditer(r"\b(?:input|output|inout|wire)\s+\[\s*(\d+)\s*:\s*(\d+)\s*\]\s*([^;]+);", body):
        hi, lo = int(m_decl.group(1)), int(m_decl.group(2))
        for nm in m_decl.group(3).split(","):
            nm = nm.strip()
            if nm:
                bus_ranges[nm] = (hi, lo)

    def _expand_sig(sig: str) -> List[str]:
        s = sig.strip()
        if s in ("1'b0", "1'B0"):
            return [ground_net]
        if s in ("1'b1", "1'B1"):
            return [power_net]
        if s in bus_ranges:
            hi, lo = bus_ranges[s]
            step = -1 if hi >= lo else 1
            return [f"{s}[{i}]" for i in range(hi, lo + step, step)]
        return [s]

    top_ports: List[str] = []
    for p in raw_port_list:
        top_ports.extend(_expand_sig(p))
    up_ports = {p.upper() for p in top_ports}
    if power_net.upper() not in up_ports:
        top_ports.append(power_net)
    if ground_net.upper() not in up_ports:
        top_ports.append(ground_net)

    # Resolve any `assign a = b;` aliases (with simple union-find)
    alias: Dict[str, str] = {}
    for m_asg in re.finditer(r"\bassign\s+([^=;]+)=\s*([^;]+);", body):
        lhs = m_asg.group(1).strip()
        rhs = m_asg.group(2).strip()
        if rhs in ("1'b0", "1'B0"):
            rhs = ground_net
        elif rhs in ("1'b1", "1'B1"):
            rhs = power_net
        alias[lhs] = rhs

    top_port_set = set(top_ports)

    def _resolve(net: str) -> str:
        cur = net.strip()
        if cur in ("1'b0", "1'B0"):
            return ground_net
        if cur in ("1'b1", "1'B1"):
            return power_net
        seen = set()
        while cur in alias and cur not in seen:
            seen.add(cur)
            cur = alias[cur]
        if cur not in top_port_set and (cur.startswith("\\") or "/" in cur):
            cur = cur.lstrip("\\").replace("/", "_").replace(".", "_")
        return cur

    # Parse cell instantiations: `<cell_type> <inst_name> ( .P1(N1), .P2(N2), ... );`
    inst_lines: List[str] = []
    inst_re = re.compile(r"\b([A-Za-z_][A-Za-z0-9_$]*)\s+([\\A-Za-z_][^\s(;]*)\s*\(([^;]*?)\)\s*;", re.S)
    for m_inst in inst_re.finditer(body):
        ctype, iname, conns_raw = m_inst.group(1), m_inst.group(2), m_inst.group(3)
        if ctype not in subckt_ports:
            continue
        if not subckt_has_devices.get(ctype, False):
            continue  # Skip empty physical filler / tapcell instances!
        conn_map: Dict[str, str] = {}
        for pm in re.finditer(r"\.\s*([A-Za-z_][A-Za-z0-9_]*)\s*\(\s*([^)]*?)\s*\)", conns_raw):
            pin_n = pm.group(1).strip()
            net_n = pm.group(2).strip()
            if net_n:
                conn_map[pin_n.upper()] = _resolve(net_n)
        actuals: List[str] = []
        for formal in subckt_ports[ctype]:
            fu = formal.upper()
            if fu == power_net.upper():
                actuals.append(conn_map.get(fu, power_net))
            elif fu == ground_net.upper():
                actuals.append(conn_map.get(fu, ground_net))
            elif fu in conn_map:
                actuals.append(conn_map[fu])
            else:
                # Unconnected output pin -> unique floating net
                actuals.append(f"__nc_{iname}_{formal}")
        clean_iname = iname.lstrip("\\").replace("/", "_").replace("[", "_").replace("]", "_")
        inst_lines.append(f"X_{clean_iname} {' '.join(actuals)} {ctype}")

    out_lines: List[str] = [
        f"* Auto-generated Calibre LVS CDL for {top_module}",
        cdl_text.strip(),
        "",
        f".SUBCKT {top_module} {' '.join(top_ports)}",
        *inst_lines,
        f".ENDS {top_module}",
        "",
    ]
    p = Path(out_cdl_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(out_lines))
    return p
