"""IEEE/Synopsys Liberty (.lib) Writer, Library Compiler (.db) & ICC2 NDM Builder."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from ..cell_spec import CellSpec
from .char_engine import ArcTable, CellCharResult, ConstraintTable, LibraryCharResult


def _fmt_vec(vals: Sequence[float], prec: int = 5) -> str:
    return ", ".join(f"{v:.{prec}f}" for v in vals)


def _fmt_2d_values(tbl: Sequence[Sequence[float]], indent: str, prec: int = 5) -> List[str]:
    lines = [f"{indent}values ( \\"]
    for idx, row in enumerate(tbl):
        comma = ", \\" if idx + 1 < len(tbl) else " \\"
        lines.append(f'{indent}  "{_fmt_vec(row, prec)}"{comma}')
    lines.append(f"{indent});")
    return lines


def emit_liberty(
    char_res: LibraryCharResult,
    specs: Dict[str, CellSpec],
    out_path: str | Path,
) -> Path:
    """Emit a Synopsys Library Compiler (`lc_shell`) clean NLDM Liberty `.lib` file."""
    c = char_res.corner
    slews = char_res.slews_ns
    loads = char_res.loads_pf
    cslews = char_res.constr_slews_ns
    ns_cnt, nl_cnt, nc_cnt = len(slews), len(loads), len(cslews)

    # Determine nominal inverter area & cap for wire-load scaling
    inv_res = char_res.cells.get("INVD1")
    inv_cap = inv_res.pin_caps_pf["I"][0] if (inv_res and "I" in inv_res.pin_caps_pf) else 0.0003

    lines: List[str] = [
        f"library ({char_res.lib_name}) {{",
        "  delay_model : table_lookup;",
        '  time_unit : "1ns";',
        '  voltage_unit : "1V";',
        '  current_unit : "1mA";',
        '  leakage_power_unit : "1nW";',
        "  capacitive_load_unit (1, pf);",
        '  pulling_resistance_unit : "1kohm";',
        "",
        "  /* Slew and delay measurement thresholds (20% - 80% slew, 50% delay) */",
        "  slew_lower_threshold_pct_rise : 20.0;",
        "  slew_upper_threshold_pct_rise : 80.0;",
        "  slew_lower_threshold_pct_fall : 20.0;",
        "  slew_upper_threshold_pct_fall : 80.0;",
        "  input_threshold_pct_rise : 50.0;",
        "  input_threshold_pct_fall : 50.0;",
        "  output_threshold_pct_rise : 50.0;",
        "  output_threshold_pct_fall : 50.0;",
        "  slew_derate_from_library : 1.0;",
        "",
        f"  nom_process : {c.process_factor:.3f};",
        f"  nom_temperature : {c.temp_c:.1f};",
        f"  nom_voltage : {c.vdd:.3f};",
        f"  voltage_map (VDD, {c.vdd:.3f});",
        "  voltage_map (VSS, 0.000);",
        "",
        f"  operating_conditions ({c.name}) {{",
        f"    process : {c.process_factor:.3f};",
        f"    temperature : {c.temp_c:.1f};",
        f"    voltage : {c.vdd:.3f};",
        "    tree_type : balanced_tree;",
        "  }",
        f"  default_operating_conditions : {c.name};",
        "",
        "  default_cell_leakage_power : 0.0;",
        "  default_fanout_load : 1.0;",
        "  default_inout_pin_cap : 0.0005;",
        "  default_input_pin_cap : 0.0005;",
        "  default_output_pin_cap : 0.0;",
        f"  default_max_transition : {slews[-1]:.4f};",
        "  default_max_fanout : 32.0;",
        "  default_leakage_power_density : 0.0;",
        "",
        "  /* Wire load models for DC pre-layout estimation */",
        f'  wire_load ("{char_res.tech_name}_small") {{',
        "    resistance : 0.0020;",
        "    capacitance : 0.00025;",
        "    area : 0.10;",
        "    slope : 2.5;",
        "    fanout_length (1, 2.0);",
        "    fanout_length (2, 4.5);",
        "    fanout_length (4, 9.0);",
        "    fanout_length (8, 18.0);",
        "  }",
        f'  default_wire_load : "{char_res.tech_name}_small";',
        "  default_wire_load_mode : top;",
        "",
        f"  lu_table_template (delay_template_{ns_cnt}x{nl_cnt}) {{",
        "    variable_1 : input_net_transition;",
        "    variable_2 : total_output_net_capacitance;",
        f'    index_1 ("{_fmt_vec(slews, 4)}");',
        f'    index_2 ("{_fmt_vec(loads, 5)}");',
        "  }",
        f"  power_lut_template (power_template_{ns_cnt}x{nl_cnt}) {{",
        "    variable_1 : input_transition_time;",
        "    variable_2 : total_output_net_capacitance;",
        f'    index_1 ("{_fmt_vec(slews, 4)}");',
        f'    index_2 ("{_fmt_vec(loads, 5)}");',
        "  }",
        f"  lu_table_template (constraint_template_{nc_cnt}x{nc_cnt}) {{",
        "    variable_1 : constrained_pin_transition;",
        "    variable_2 : related_pin_transition;",
        f'    index_1 ("{_fmt_vec(cslews, 4)}");',
        f'    index_2 ("{_fmt_vec(cslews, 4)}");',
        "  }",
        "",
    ]

    d_tpl = f"delay_template_{ns_cnt}x{nl_cnt}"
    p_tpl = f"power_template_{ns_cnt}x{nl_cnt}"
    c_tpl = f"constraint_template_{nc_cnt}x{nc_cnt}"

    for cname, cres in char_res.cells.items():
        sp = specs[cname]
        lines.append(f"  cell ({cname}) {{")
        lines.append(f"    area : {cres.area_um2:.4f};")
        if sp.footprint:
            lines.append(f'    cell_footprint : "{sp.footprint}";')
        if sp.dont_use:
            lines.append("    dont_use : true;")
        if sp.dont_touch:
            lines.append("    dont_touch : true;")
        if sp.is_filler:
            lines.append("    is_filler_cell : true;")
        if sp.is_tapcell:
            lines.append("    is_tap_cell : true;")
        lines.append(f"    cell_leakage_power : {cres.cell_leakage_nw:.6f};")
        for when_expr, p_nw in cres.state_leakages:
            if when_expr:
                lines.append("    leakage_power () {")
                lines.append(f'      when : "{when_expr}";')
                lines.append(f"      value : {p_nw:.6f};")
                lines.append("    }")

        lines.extend([
            "    pg_pin (VDD) {",
            "      pg_type : primary_power;",
            "      voltage_name : VDD;",
            "    }",
            "    pg_pin (VSS) {",
            "      pg_type : primary_ground;",
            "      voltage_name : VSS;",
            "    }",
        ])

        # Sequential state-element header (ff or latch)
        if sp.sequential is not None:
            seq = sp.sequential
            if seq.kind == "ff":
                lines.append(f'    ff ("{seq.iq}", "{seq.iqn}") {{')
                lines.append(f'      clocked_on : "{seq.clocked_on}";')
                lines.append(f'      next_state : "{seq.next_state}";')
                if seq.clear:
                    lines.append(f'      clear : "{seq.clear}";')
                if seq.preset:
                    lines.append(f'      preset : "{seq.preset}";')
                if seq.clear and seq.preset:
                    lines.append(f"      clear_preset_var1 : {seq.clear_preset_var1};")
                    lines.append(f"      clear_preset_var2 : {seq.clear_preset_var2};")
                lines.append("    }")
            elif seq.kind == "latch":
                lines.append(f'    latch ("{seq.iq}", "{seq.iqn}") {{')
                lines.append(f'      enable : "{seq.enable}";')
                lines.append(f'      data_in : "{seq.data_in}";')
                lines.append("    }")

        # Index arcs & constraints by pin
        arcs_by_out: Dict[str, List[ArcTable]] = {}
        for arc in cres.arcs:
            arcs_by_out.setdefault(arc.output_pin, []).append(arc)
        constrs_by_pin: Dict[str, List[ConstraintTable]] = {}
        for ct in cres.constraints:
            constrs_by_pin.setdefault(ct.constrained_pin, []).append(ct)

        # Emit input pins
        for ip in sp.input_pins:
            ps = sp.pins[ip]
            avg_c, r_c, f_c = cres.pin_caps_pf.get(ip, (inv_cap, inv_cap, inv_cap))
            lines.append(f"    pin ({ip}) {{")
            lines.append("      direction : input;")
            lines.append("      related_power_pin : VDD;")
            lines.append("      related_ground_pin : VSS;")
            lines.append(f"      capacitance : {avg_c:.6f};")
            lines.append(f"      rise_capacitance : {r_c:.6f};")
            lines.append(f"      fall_capacitance : {f_c:.6f};")
            if ps.clock:
                lines.append("      clock : true;")
            # Sequential constraints attached to this input pin
            for ct in constrs_by_pin.get(ip, []):
                lines.append("      timing () {")
                lines.append(f'        related_pin : "{ct.related_pin}";')
                lines.append(f"        timing_type : {ct.timing_type};")
                if ct.has_rise and ct.rise_constraint:
                    lines.append(f"        rise_constraint ({c_tpl}) {{")
                    lines.extend(_fmt_2d_values(ct.rise_constraint, "          ", prec=5))
                    lines.append("        }")
                if ct.has_fall and ct.fall_constraint:
                    lines.append(f"        fall_constraint ({c_tpl}) {{")
                    lines.extend(_fmt_2d_values(ct.fall_constraint, "          ", prec=5))
                    lines.append("        }")
                lines.append("      }")
            # Min pulse width constraint if present
            mpw = cres.min_pulse_width_ns.get(ip)
            if mpw and (mpw[0] is not None or mpw[1] is not None):
                lines.append("      timing () {")
                lines.append(f'        related_pin : "{ip}";')
                lines.append("        timing_type : min_pulse_width;")
                if mpw[0] is not None:
                    lines.append("        rise_constraint (scalar) {")
                    lines.append(f'          values ("{mpw[0]:.5f}");')
                    lines.append("        }")
                if mpw[1] is not None:
                    lines.append("        fall_constraint (scalar) {")
                    lines.append(f'          values ("{mpw[1]:.5f}");')
                    lines.append("        }")
                lines.append("      }")
            lines.append("    }")

        # Emit output pins
        max_cap = round(min(0.40, max(0.08, loads[-1] * max(1.0, sp.drive))), 5)
        for op in sp.output_pins:
            ps = sp.pins[op]
            lines.append(f"    pin ({op}) {{")
            lines.append("      direction : output;")
            lines.append("      related_power_pin : VDD;")
            lines.append("      related_ground_pin : VSS;")
            if ps.function:
                lines.append(f'      function : "{ps.function}";')
            lines.append(f"      max_capacitance : {ps.max_capacitance_pf or max_cap:.5f};")
            lines.append(f"      max_transition : {slews[-1]:.4f};")

            # Timing arcs
            for arc in arcs_by_out.get(op, []):
                lines.append("      timing () {")
                lines.append(f'        related_pin : "{arc.related_pin}";')
                if arc.timing_type != "combinational":
                    lines.append(f"        timing_type : {arc.timing_type};")
                lines.append(f"        timing_sense : {arc.timing_sense};")
                if arc.when:
                    lines.append(f'        when : "{arc.when}";')
                if arc.has_rise and arc.cell_rise:
                    lines.append(f"        cell_rise ({d_tpl}) {{")
                    lines.extend(_fmt_2d_values(arc.cell_rise, "          ", prec=5))
                    lines.append("        }")
                    lines.append(f"        rise_transition ({d_tpl}) {{")
                    lines.extend(_fmt_2d_values(arc.rise_transition, "          ", prec=5))
                    lines.append("        }")
                if arc.has_fall and arc.cell_fall:
                    lines.append(f"        cell_fall ({d_tpl}) {{")
                    lines.extend(_fmt_2d_values(arc.cell_fall, "          ", prec=5))
                    lines.append("        }")
                    lines.append(f"        fall_transition ({d_tpl}) {{")
                    lines.extend(_fmt_2d_values(arc.fall_transition, "          ", prec=5))
                    lines.append("        }")
                lines.append("      }")

            # Internal switching power arcs
            for arc in arcs_by_out.get(op, []):
                if not ((arc.has_rise and arc.rise_power) or (arc.has_fall and arc.fall_power)):
                    continue
                lines.append("      internal_power () {")
                lines.append(f'        related_pin : "{arc.related_pin}";')
                if arc.has_rise and arc.rise_power:
                    lines.append(f"        rise_power ({p_tpl}) {{")
                    lines.extend(_fmt_2d_values(arc.rise_power, "          ", prec=6))
                    lines.append("        }")
                if arc.has_fall and arc.fall_power:
                    lines.append(f"        fall_power ({p_tpl}) {{")
                    lines.extend(_fmt_2d_values(arc.fall_power, "          ", prec=6))
                    lines.append("        }")
                lines.append("      }")
            lines.append("    }")

        lines.append("  }")
        lines.append("")

    lines.append("}")
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(lines) + "\n")
    return p


def compile_liberty_db(
    lib_path: str | Path,
    out_db_path: str | Path,
    work_dir: Optional[str | Path] = None,
) -> Tuple[bool, str]:
    """Compile a Liberty `.lib` file into Synopsys `.db` using real `lc_shell`."""
    lc = shutil.which("lc_shell")
    if not lc:
        return False, "lc_shell not found in PATH"
    lib_p = Path(lib_path).resolve()
    db_p = Path(out_db_path).resolve()
    db_p.parent.mkdir(parents=True, exist_ok=True)
    wd = Path(work_dir).resolve() if work_dir else db_p.parent / f"lc_{lib_p.stem}"
    wd.mkdir(parents=True, exist_ok=True)

    tcl = f"""read_lib "{lib_p}"
set lib_name [get_object_name [get_libs *]]
write_lib $lib_name -format db -output "{db_p}"
exit
"""
    tcl_p = wd / "compile.tcl"
    tcl_p.write_text(tcl)
    proc = subprocess.run([lc, "-f", str(tcl_p)], cwd=wd, capture_output=True, text=True, timeout=180)
    log = proc.stdout + "\n" + proc.stderr
    (wd / "lc.log").write_text(log)
    has_err = any(ln.lstrip().startswith("Error:") for ln in log.splitlines())
    ok = (not has_err) and db_p.is_file() and db_p.stat().st_size > 1024
    return ok, log


def build_icc2_ndm(
    tf_path: str | Path,
    lef_paths: Sequence[str | Path],
    db_paths: Sequence[str | Path],
    out_ndm_path: str | Path,
    work_dir: Optional[str | Path] = None,
    ws_name: str = "stdcell_ws",
) -> Tuple[bool, str]:
    """Build a unified ICC2 Reference Library (`.ndm`) with real `icc2_lm_shell`."""
    lm = None
    icc2 = shutil.which("icc2_shell")
    if icc2:
        cand = Path(icc2).resolve().parent / "icc2_lm_shell"
        if cand.is_file():
            lm = str(cand)
    if not lm:
        lm = shutil.which("icc2_lm_shell")
    if not lm:
        return False, "icc2_lm_shell not found in PATH"
    tf_p = Path(tf_path).resolve()
    out_p = Path(out_ndm_path).resolve()
    out_p.parent.mkdir(parents=True, exist_ok=True)
    wd = Path(work_dir).resolve() if work_dir else out_p.parent / "icc2_lm_work"
    if wd.exists():
        shutil.rmtree(wd)
    wd.mkdir(parents=True, exist_ok=True)

    db_cmds = "\n".join(f'read_db "{Path(d).resolve()}"' for d in db_paths)
    lef_cmds = "\n".join(f'read_lef "{Path(l).resolve()}"' for l in lef_paths)
    tcl = f"""set_app_options -name lib.workspace.keep_all_physical_cells -value true
create_workspace -flow normal -technology "{tf_p}" {ws_name}
{db_cmds}
{lef_cmds}
check_workspace
commit_workspace -force -output "{out_p}"
exit
"""
    tcl_p = wd / "build_ndm.tcl"
    tcl_p.write_text(tcl)
    proc = subprocess.run(["/bin/sh", lm, "-f", str(tcl_p)], cwd=wd, capture_output=True, text=True, timeout=300)
    log = proc.stdout + "\n" + proc.stderr
    (wd / "icc2_lm.log").write_text(log)
    ok = ("Workspace check succeeded!" in log) and out_p.exists()
    return ok, log
