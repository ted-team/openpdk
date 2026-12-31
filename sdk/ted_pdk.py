"""Direct TED TPDK synthesis from OpenPDK spec + real TED runtime verification."""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from . import bjt, build, calibre, display, geom, schematic, technology
from .connectivity import METALS
from .spec import check, identifier, load, model, mos_card, supply
from .workspace import location


def _nm(um):
    return int(round(float(um) * 1000.0))


def _yaml_scalar(val):
    if val is None:
        return "null"
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, int):
        return str(val)
    if isinstance(val, float):
        if val == 0.0:
            return "0"
        return repr(val)
    s = str(val)
    if (
        s == ""
        or s.lower() in ("null", "true", "false", "yes", "no", "on", "off", "~")
        or re.search(r"[:#{}\[\],&*?|>!%@`\"'\n]", s)
        or s[0] in ("-", " ", "?")
        or s[-1] == " "
        or re.fullmatch(r"[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?", s)
    ):
        return json.dumps(s, ensure_ascii=False)
    return s


def _dump_yaml(obj, indent=0):
    pad = " " * indent
    if isinstance(obj, dict):
        if not obj:
            return "{}"
        lines = []
        for k, v in obj.items():
            key = _yaml_scalar(str(k))
            if isinstance(v, dict) and v:
                lines.append(f"{pad}{key}:")
                lines.append(_dump_yaml(v, indent + 2))
            elif isinstance(v, list) and v:
                lines.append(f"{pad}{key}:")
                lines.append(_dump_yaml(v, indent + 2))
            else:
                lines.append(f"{pad}{key}: {_yaml_scalar(v) if not isinstance(v, (dict, list)) else ('{}' if isinstance(v, dict) else '[]')}")
        return "\n".join(lines)
    if isinstance(obj, list):
        if not obj:
            return "[]"
        lines = []
        for item in obj:
            if isinstance(item, dict) and item:
                sub = _dump_yaml(item, indent + 2).splitlines()
                lines.append(f"{pad}- {sub[0].lstrip()}")
                lines.extend(sub[1:])
            elif isinstance(item, list) and item:
                sub = _dump_yaml(item, indent + 2).splitlines()
                lines.append(f"{pad}- {sub[0].lstrip()}")
                lines.extend(sub[1:])
            else:
                lines.append(f"{pad}- {_yaml_scalar(item) if not isinstance(item, (dict, list)) else ('{}' if isinstance(item, dict) else '[]')}")
        return "\n".join(lines)
    return pad + _yaml_scalar(obj)


def _write_yaml(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_dump_yaml(data) + "\n", encoding="utf-8")


def _rule_nm(spec, key, default_um):
    r = spec["rules"].get(key)
    return _nm(r[-1]) if r and r[0] != "disjoint" else _nm(default_um)


def _layer_yaml_data(spec, layer, purpose="drawing"):
    tech = spec["technology"]
    gds, dtype = tech["display"][layer][:2]
    if purpose == "pin":
        dtype = 1
    elif purpose == "label":
        dtype = 2
    rules = spec["rules"]
    min_w = None
    max_w = None
    min_s = None
    min_s_to = {}
    en = {}
    en_to = {}
    if purpose == "drawing":
        for rname, r in rules.items():
            op = r[0]
            if op == "width" and r[1] == layer:
                min_w = _nm(r[-1])
            elif op == "exact_width" and r[1] == layer:
                min_w = _nm(r[-1])
                max_w = min_w
            elif op == "spacing" and r[1] == layer:
                min_s = _nm(r[-1])
            elif op == "spacing2":
                a, b, val = r[1], r[2], _nm(r[3])
                if a == layer:
                    min_s_to[f"{b}-drawing"] = val
                elif b == layer:
                    min_s_to[f"{a}-drawing"] = val
            elif op == "enclosure":
                outer, inner, val = r[1], r[2], _nm(r[3])
                if inner == layer and layer in ("CT", "V1", "V2", "V3"):
                    en[f"{outer}-drawing"] = [[val, val]]
                elif inner == layer:
                    en_to[f"{outer}-drawing"] = val
    r0 = None
    c0 = None
    max_j = None
    if purpose == "drawing" and layer in METALS:
        rsq, carea_ff_um2 = METALS[layer]
        # r0: sheet resistance ohm/sq; c0: [area_cap F/nm^2, fringe_cap F/nm] (zero fringe matching OA Calibre xRC)
        r0 = float(rsq)
        c0 = [float(carea_ff_um2) * 1e-21, 0.0]
        max_j = 0.1
    elif purpose == "drawing" and layer == "PO":
        max_j = 0.1
    return {
        "layer_name": layer,
        "layer_purpose": purpose,
        "layer": int(gds),
        "datatype": int(dtype),
        "min_width": min_w,
        "max_width": max_w,
        "min_spacing": min_s,
        "min_spacing_to": min_s_to or None,
        "min_area": (min_w * min_w) if purpose == "drawing" and min_w else None,
        "en": en or None,
        "en_to": en_to or None,
        "spacing_table_size": [],
        "spacing_table_parallel": [],
        "max_current_density": max_j,
        "thick_metal": False,
        "r0": r0,
        "c0": c0,
    }


def _route_json(spec):
    routes, vias = technology.resolve(spec)
    m = geom.metrics(spec)
    metals = {
        "PO": {
            "direction": "horizontal",
            "width": _nm(m["po_w"]),
            "spacing": _nm(m["po_s"]),
            "route": True,
            "priority": 1,
            "name": "PO",
        }
    }
    for name, info in routes.items():
        metals[name] = {
            "direction": info["direction"],
            "width": _nm(info["width"]),
            "spacing": _nm(info["spacing"]),
            "route": True,
            "priority": 1,
            "name": name,
        }
    ct_enc = _nm(max(m["m1_enc_ct"], m["od_enc_ct"], m["po_enc_ct"]))
    via_entries = {
        "CO": [
            {
                "left": ct_enc,
                "top": ct_enc,
                "right": ct_enc,
                "bottom": ct_enc,
                "width": _nm(m["ct_w"]),
                "spacing": _nm(m["ct_s"]),
            }
        ]
    }
    via_alias = {"V1": "VIA1", "V2": "VIA2", "V3": "VIA3"}
    for vinfo in vias.values():
        tname = via_alias.get(vinfo["cut"], vinfo["cut"])
        enc = max(_nm(vinfo["lower"]), _nm(vinfo["upper"]))
        via_entries[tname] = [
            {
                "left": enc,
                "top": enc,
                "right": enc,
                "bottom": enc,
                "width": _nm(vinfo["width"]),
                "spacing": _nm(vinfo["spacing"]),
            }
        ]
    return {"metals": metals, "vias": via_entries}


def _pcell_params_py(has_bjt=False):
    bjt_block = (
        """    bjt=PCellRules(
        mappings=[
            ParamMapping("we"),
            ParamMapping("le"),
            ParamMapping("m"),
        ],
        defaults=[],
    ),
"""
        if has_bjt
        else ""
    )
    return f"""from ted_pdk_adapter import ParamMapping, PCellRules, PCellRulesRegistry

pcell_rules_registry = PCellRulesRegistry(
    mosfet=PCellRules(
        mappings=[
            ParamMapping("l"),
            ParamMapping("w", "wf"),
            ParamMapping("total_w", "w"),
            ParamMapping("nf"),
            ParamMapping("m"),
        ],
        defaults=[],
    ),
    resistor=PCellRules(
        mappings=[
            ParamMapping("l"),
            ParamMapping("w"),
            ParamMapping("m"),
        ],
        defaults=[],
    ),
    momcap=PCellRules(
        mappings=[
            ParamMapping("finger_l", "l"),
            ParamMapping("finger_num", "m"),
            ParamMapping("bottom_layer", "botLayer").set_value(lambda p: str(p)[1:]),
            ParamMapping("top_layer", "topLayer").set_value(lambda p: str(p)[1:]),
        ],
        defaults=[],
    ),
{bjt_block})
"""


def _mos_cell_yaml(name, pol):
    return {
        "view": ["auCdl", "auLvs", "layout", "spectre", "symbol"],
        "category": "Mosfets",
        "model_map": {name: {"lvs": name, "sim": name}},
        "cdf_map": None,
        "initial": {"lvs": "m", "spectre": "m", "hspice": "m", "hsim": "m"},
        "module_name": "NMOS" if pol == "n" else "PMOS",
        "terminal_map": {"D": "D", "G": "G", "S": "S", "B": "B"},
        "sim_to_cdf_map": {"l": "l", "w": "w", "nf": "nf", "m": "m"},
        "lvs_to_cdf_map": {"l": "l", "w": "w", "m": "m"},
        "nf_even": False,
        "finger_num_even": None,
    }


def _mos_cell_map(name, pol):
    return {
        name: {
            "type": "NMOS" if pol == "n" else "PMOS",
            "termOrder": {"D": 1, "G": 2, "S": 3, "B": 4},
            "cellName": name,
            "modelName": name,
            "prefix": "M",
            "paramMapping": {
                "l": {"sch": "l", "sim": "l", "valType": "string"},
                "nf": {"sch": "nf", "sim": "nf", "valType": "string"},
                "w": {"sch": "w", "sim": "w", "valType": "string"},
                "fw": {"sch": "wf", "sim": None, "valType": "string"},
                "m": {"sch": "m", "sim": "m", "valType": "string"},
            },
        }
    }


def _res_cell_yaml(name):
    return {
        "view": ["auCdl", "auLvs", "layout", "spectre", "symbol"],
        "category": "Resistors",
        "model_map": {name: {"lvs": name, "sim": name}},
        "cdf_map": None,
        "initial": {"lvs": "r", "spectre": "x", "hspice": "x", "hsim": "x"},
        "module_name": "RpolySingle",
        "terminal_map": {"PLUS": "A", "MINUS": "B"},
        "sim_to_cdf_map": {"l": "l", "w": "w", "m": "m"},
        "lvs_to_cdf_map": {"l": "l", "w": "w", "m": "m"},
        "nf_even": None,
        "finger_num_even": None,
    }


def _mom_cell_yaml(name):
    return {
        "view": ["auCdl", "auLvs", "layout", "spectre", "symbol"],
        "category": "Capacitors",
        "model_map": {name: {"lvs": name, "sim": name}},
        "cdf_map": None,
        "initial": {"lvs": "x", "spectre": "x", "hspice": "x", "hsim": "x"},
        "module_name": "MomCap",
        "terminal_map": {"PLUS": "A", "MINUS": "B"},
        "sim_to_cdf_map": {"l_um": "l", "nfinger": "m", "nlayer": "nlayer"},
        "lvs_to_cdf_map": {"l_um": "l", "nfinger": "m", "nlayer": "nlayer"},
        "nf_even": None,
        "finger_num_even": False,
    }


def _bjt_cell_yaml(name, pol):
    return {
        "view": ["auCdl", "auLvs", "layout", "spectre", "symbol"],
        "category": "Bipolars",
        "model_map": {name: {"lvs": name, "sim": name}},
        "cdf_map": None,
        "initial": {"lvs": "q", "spectre": "q", "hspice": "x", "hsim": "x"},
        "module_name": "VerticalPNP" if pol == "pnp" else "VerticalNPN",
        "terminal_map": {"C": "C", "B": "B", "E": "E"},
        "sim_to_cdf_map": {"we": "we", "le": "le", "m": "m"},
        "lvs_to_cdf_map": {"ea": "ea", "m": "m"},
        "nf_even": None,
        "finger_num_even": None,
    }


def _toplevel_scs(spec, lib):
    return schematic.toplevel_scs(spec, lib)


def tree_digest(folder):
    """Canonical SHA-256 over all files in a TED PDK directory except tpdk.json."""
    folder = Path(folder)
    entries = []
    for path in sorted(folder.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(folder).as_posix()
        if rel == "tpdk.json":
            continue
        entries.append(
            {
                "name": rel,
                "size": path.stat().st_size,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
        )
    payload = json.dumps(entries, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest(), len(entries)


def emit(spec, lib, dest, *, oa_rel="../oa"):
    """Synthesize a complete, self-contained TED TPDK directly from OpenPDK spec."""
    identifier(lib)
    check(
        spec["technology"] and spec["schematic"],
        "TED TPDK emission requires technology and schematic modules",
    )
    dest = Path(dest)
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)

    m = geom.metrics(spec)
    routes, _ = technology.resolve(spec)
    metal_layers = [k for k in routes if k.startswith("M")]
    via_map_pairs = [("CO", "CT"), ("VIA1", "V1"), ("VIA2", "V2"), ("VIA3", "V3")]

    layer_map = {
        "PO": "PO",
        "PO-pin": "PO-pin",
        "PO-label": "PO-label",
        "OD": "OD",
        "TAP": "OD",
        "NW": "NW",
        "TEXT": "M1-label",
    }
    for ml in metal_layers:
        layer_map[ml] = ml
        layer_map[f"{ml}-pin"] = f"{ml}-pin"
        layer_map[f"{ml}-label"] = f"{ml}-label"
    for ted_v, pdk_v in via_map_pairs:
        if pdk_v in spec["layers"]:
            layer_map[ted_v] = pdk_v
    if "NP" in spec["layers"]:
        layer_map["NP"] = "NP"
    if "PP" in spec["layers"]:
        layer_map["PP"] = "PP"
    if "RES" in spec["layers"]:
        layer_map["RPDMY"] = "RES"
        layer_map["RPO"] = "RES"
    if "LVT" in spec["layers"]:
        layer_map["VTL_N"] = "LVT"
        layer_map["VTL_P"] = "LVT"
    if "HVT" in spec["layers"]:
        layer_map["VTH_N"] = "HVT"
        layer_map["VTH_P"] = "HVT"
    if "MOM" in spec["layers"]:
        layer_map["MOMDMY"] = "MOM"
    if "DNW" in spec["layers"]:
        layer_map["DNW"] = "DNW"
    if "PNP" in spec["layers"]:
        layer_map["PNPDMY"] = "PNP"
    if "NPN" in spec["layers"]:
        layer_map["NPNDMY"] = "NPN"

    cell_map = {}
    for vt in spec["mos"]:
        for pol in ("n", "p"):
            dev = model(pol, vt)
            cell_map[dev] = dev
            if vt == "svt":
                cell_map[f"{pol}ch_svt"] = dev
    for rname in spec["resistors"]:
        cell_map[rname] = rname
        cell_map["rppo"] = rname
    for cname in spec["capacitors"]:
        cell_map[cname] = cname
        cell_map["momcap"] = cname
    for bname in spec.get("bjt", {}):
        cell_map[bname] = bname

    default_res = next(iter(spec["resistors"]), None)
    default_cap = next(iter(spec["capacitors"]), None)
    model_map = {}
    for vt in spec["mos"]:
        for pol in ("n", "p"):
            dev = model(pol, vt)
            model_map[dev] = dev
    for rname in spec["resistors"]:
        model_map[rname] = rname
    if default_res:
        model_map["rppo"] = default_res
    for cname in spec["capacitors"]:
        model_map[cname] = cname
    if default_cap:
        model_map["momcap"] = default_cap
    for bname in spec.get("bjt", {}):
        model_map[bname] = bname
    pdk_ref = f"${{PDKS_FOLDER}}/{lib}"
    main_yaml = {
        "file": {
            "root": pdk_ref,
            "spectre_model": f"{pdk_ref}/models/toplevel.scs",
            "hspice_model": "",
            "layermap": f"{pdk_ref}/foundry/{lib}.layermap",
            "tf": f"{pdk_ref}/foundry/techfile",
            "pcell": f"{pdk_ref}/{oa_rel}/{lib}",
            "display": f"{pdk_ref}/foundry/display.drf",
            "cds_lib": f"{pdk_ref}/foundry/cds.lib",
            "pv": {
                "config": {},
                "lvs_rule": f"{pdk_ref}/calibre/{lib}.lvs",
                "drc_rule": f"{pdk_ref}/calibre/{lib}.drc",
                "pex_rule": f"{pdk_ref}/calibre/{lib}.pex",
                "subckts": f"{pdk_ref}/calibre/devices.cdl" if spec["capacitors"] else "",
            },
        },
        "foundry": "OPEN",
        "device_arch": "planar",
        "library": lib,
        "toolchain": "calibre",
        "metal_num": len(metal_layers),
        # TED `corners` is the default set of simultaneously-included Spectre library sections;
        # all available PVT corners (and optional mc section) are declared in `corner_map` below.
        "corners": ["tt"],
        "corner_map": {
            **{c: [c] for c in spec["corners"]},
            **({"mc": ["mc"]} if spec.get("montecarlo") else {}),
        },
        "settings": {"global_supplies": False},
        "layer_map": layer_map,
        "cell_map": cell_map,
        "model_map": model_map,
    }
    _write_yaml(dest / f"{lib}.yaml", main_yaml)

    # drc.yaml
    drc_yaml = {
        "grid_size": _nm(m["grid"]),
        "gds_precision": int(spec["technology"]["dbu"]),
        "tap": {
            "np_margin": _nm(m["np_enc_od"]),
            "pp_margin": _nm(m["pp_enc_od"]),
        },
        "rpoly": {"network": {"fused_layer": ["RES"]}} if "RES" in spec["layers"] else {},
        "fin": {
            "enable_fin_alignment": False,
            "auto_add_text": False,
            "fin_pitch": 0,
            "fin_width": 0,
        },
    }
    _write_yaml(dest / "drc.yaml", drc_yaml)

    # drc_name_mapping.yaml (derived directly from spec["rules"])
    drc_map = {"width": {}, "spacing": {}, "en": {}, "area": {}}
    ted_alias = {"CT": "CO", "V1": "VIA1", "V2": "VIA2", "V3": "VIA3"}
    for rname, rule in spec["rules"].items():
        op = rule[0]
        if op in ("width", "exact_width"):
            ly = ted_alias.get(rule[1], rule[1])
            drc_map["width"].setdefault(ly, []).append(rname)
        elif op == "spacing":
            ly = ted_alias.get(rule[1], rule[1])
            drc_map["spacing"].setdefault(ly, []).append(rname)
        elif op in ("spacing2", "disjoint"):
            a = ted_alias.get(rule[1], rule[1])
            b = ted_alias.get(rule[2], rule[2])
            drc_map["spacing"].setdefault(f"{a}<=>{b}", []).append(rname)
        elif op in ("enclosure", "extension"):
            inner = ted_alias.get(rule[2], rule[2])
            drc_map["en"].setdefault(inner, []).append(rname)
    _write_yaml(dest / "drc_name_mapping.yaml", drc_map)

    # guardring_types.yaml
    np_enc = _nm(m["np_enc_od"])
    pp_enc = _nm(m["pp_enc_od"])
    nw_enc = _nm(m["nw_enc_od"])
    _write_yaml(
        dest / "guardring_types.yaml",
        {
            "p": {"belong_to": "p", "ring": {"NP": np_enc}, "rect": {"NW": nw_enc}},
            "n": {"belong_to": "n", "ring": {"PP": pp_enc}},
            "p_nw_ring": {"belong_to": "p", "ring": {"NP": np_enc, "NW": nw_enc}},
            "p_without_nw": {"belong_to": "p", "ring": {"NP": np_enc}},
            "p_empty": {"belong_to": "p"},
            "n_empty": {"belong_to": "n"},
        },
    )

    # layers/*.yaml
    for layer in spec["layers"]:
        _write_yaml(dest / "layers" / f"{layer}-drawing.yaml", _layer_yaml_data(spec, layer, "drawing"))
    for pin_layer in technology.pin_label_layers(spec):
        _write_yaml(dest / "layers" / f"{pin_layer}-pin.yaml", _layer_yaml_data(spec, pin_layer, "pin"))
        _write_yaml(dest / "layers" / f"{pin_layer}-label.yaml", _layer_yaml_data(spec, pin_layer, "label"))

    # cells/*.yaml, cell_map/*.yaml, mos_bounds, mos_fields, netlist/*, initial/*
    nmos_cells, pmos_cells, res_cells, mom_cells, pnp_cells, npn_cells = [], [], [], [], [], []
    mos_bounds = {}
    mos_fields_gen = {}
    model_cell_map = {}
    initial_spectre = {}
    initial_lvs = {}
    initial_hspice = {}

    min_l_nm = _nm(m["po_w"])
    min_w_nm = _nm(m["min_wf"])
    max_l_nm = 100_000
    max_w_nm = 500_000

    for vt, d in spec["mos"].items():
        for pol in ("n", "p"):
            dev = model(pol, vt)
            _write_yaml(dest / "cells" / f"{dev}.yaml", _mos_cell_yaml(dev, pol))
            _write_yaml(dest / "cell_map" / f"{dev}.yaml", _mos_cell_map(dev, pol))
            (nmos_cells if pol == "n" else pmos_cells).append(dev)
            mos_bounds[dev] = {
                "min_l": min_l_nm,
                "max_l": max_l_nm,
                "min_w": min_w_nm,
                "max_w": max_w_nm,
            }
            outer = ["NP-drawing"] if pol == "n" else ["NW-drawing", "PP-drawing"]
            if d["marker"]:
                outer.append(f"{d['marker']}-drawing")
            mos_fields_gen[dev] = {
                "min_l": min_l_nm,
                "max_l": max_l_nm,
                "min_w": min_w_nm,
                "max_w": max_w_nm,
                "ring_layer": {"inner": {}, "outer": outer},
            }
            model_cell_map[dev] = dev
            initial_spectre[dev] = "m"
            initial_lvs[dev] = "m"
            initial_hspice[dev] = "m"

    for rname in spec["resistors"]:
        _write_yaml(dest / "cells" / f"{rname}.yaml", _res_cell_yaml(rname))
        res_cells.append(rname)
        model_cell_map[rname] = rname
        initial_spectre[rname] = "x"
        initial_lvs[rname] = "r"
        initial_hspice[rname] = "x"

    for cname in spec["capacitors"]:
        _write_yaml(dest / "cells" / f"{cname}.yaml", _mom_cell_yaml(cname))
        mom_cells.append(cname)
        model_cell_map[cname] = cname
        initial_spectre[cname] = "x"
        initial_lvs[cname] = "x"
        initial_hspice[cname] = "x"

    for bname, bd in spec.get("bjt", {}).items():
        pol = bd["polarity"]
        _write_yaml(dest / "cells" / f"{bname}.yaml", _bjt_cell_yaml(bname, pol))
        (pnp_cells if pol == "pnp" else npn_cells).append(bname)
        model_cell_map[bname] = bname
        initial_spectre[bname] = "q"
        initial_lvs[bname] = "x"
        initial_hspice[bname] = "x"

    _write_yaml(dest / "mos_bounds" / "virtuoso_generated.yaml", mos_bounds)
    _write_yaml(dest / "mos_fields" / "virtuoso_generated.yaml", mos_fields_gen)
    # Manual geometric offsets matching sdk/geom.py exactly (in nm)
    sd_aa_sp = _nm(max(m["od_enc_ct"] - m["m1_enc_ct"], 0.0))
    sd_gate_sp = _nm(max(m["po_s_ct"] - m["m1_enc_ct"], m["grid"]))
    _write_yaml(
        dest / "mos_fields" / "manual.yaml",
        {
            "default_value": {
                "drain_aa_spacing": sd_aa_sp,
                "source_aa_spacing": sd_aa_sp,
                "drain_gate_spacing": sd_gate_sp,
                "source_gate_spacing": sd_gate_sp,
                "drain_width": _nm(m["bar_w"]),
                "source_width": _nm(m["bar_w"]),
                "gate_extrude_height": _nm(m["po_ext_od"]),
            }
        },
    )

    # virtuoso/
    (dest / "virtuoso").mkdir(parents=True, exist_ok=True)
    (dest / "virtuoso" / "route.json").write_text(
        json.dumps(_route_json(spec), indent=4, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    has_bjt = bool(spec.get("bjt"))
    cell_params_data = {
        "Mosfet": {"map": {"l": "l", "w": "w", "fw": "wf", "nf": "nf", "m": "m"}, "default": None},
        "Resistor": {"map": {"l": "l", "w": "w", "m": "m"}, "default": None},
        "Momcap": {
            "map": {
                "finger_l": "l",
                "finger_num": "m",
                "bottom_layer": "botLayer",
                "top_layer": "topLayer",
            },
            "default": None,
        },
    }
    if has_bjt:
        cell_params_data["Bipolar"] = {"map": {"we": "we", "le": "le", "m": "m"}, "default": None}
    _write_yaml(dest / "virtuoso" / "cell_params.yaml", cell_params_data)
    (dest / "virtuoso" / "pcell_params.py").write_text(
        _pcell_params_py(has_bjt=has_bjt), encoding="utf-8"
    )

    # netlist/
    _write_yaml(dest / "netlist" / "model_cell_mapping.yaml", model_cell_map)
    mod_cell_map = {
        "NMOS": nmos_cells,
        "PMOS": pmos_cells,
        "RpolySingle": res_cells,
        "MomCap": mom_cells,
    }
    if has_bjt:
        mod_cell_map["VerticalPNP"] = pnp_cells
        mod_cell_map["VerticalNPN"] = npn_cells
    _write_yaml(dest / "netlist" / "module_cell_mapping.yaml", mod_cell_map)
    params_map = {
        "aucdl": {
            "Mosfet": {"l": "l", "w": "w", "m": "m"},
            "RpolySingle": {"l": "l", "w": "w", "m": "m"},
            "MomCap": {"l": "l_um", "m": "nfinger", "nlayer": "nlayer"},
        },
        "scs": {
            "Mosfet": {"l": "l", "w": "w", "nf": "nf", "finger": "nf", "m": "m"},
            "RpolySingle": {"l": "l", "w": "w", "m": "m"},
            "MomCap": {"l": "l_um", "m": "nfinger", "nlayer": "nlayer"},
        },
        "json": {
            "Mosfet": {"l": "l", "w": "w", "nf": "nf", "m": "m"},
            "RpolySingle": {"l": "l", "w": "w", "m": "m"},
            "MomCap": {"l": "l_um", "m": "nfinger", "nlayer": "nlayer"},
        },
    }
    if has_bjt:
        params_map["aucdl"]["Bipolar"] = {"ea": "ea", "ep": "ep", "m": "m"}
        params_map["scs"]["Bipolar"] = {"we": "we", "le": "le", "m": "m"}
        params_map["json"]["Bipolar"] = {"we": "we", "le": "le", "m": "m"}
    _write_yaml(dest / "netlist" / "parameters_mapping.yaml", params_map)

    # initial/
    _write_yaml(dest / "initial" / "spectre.yaml", initial_spectre)
    _write_yaml(dest / "initial" / "lvs.yaml", initial_lvs)
    _write_yaml(dest / "initial" / "hspice.yaml", initial_hspice)
    _write_yaml(dest / "initial" / "hsim.yaml", initial_hspice)

    # models/
    models_dir = dest / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    noise = spec.get("noise") or None
    for corner, c in spec["corners"].items():
        deck = "* Synthetic test models only\n"
        for vt, d in spec["mos"].items():
            for pol in "np":
                deck += mos_card(model(pol, vt), pol, d, c, noise) + "\n"
        for bname, bd in spec.get("bjt", {}).items():
            deck += bjt.spice_card(bname + "_core", bd, corner, c, noise) + "\n"
        schematic.models(models_dir, spec, corner, c, deck)
    if spec.get("montecarlo"):
        schematic.mc_models(models_dir, spec)
    (models_dir / "toplevel.scs").write_text(_toplevel_scs(spec, lib), encoding="utf-8")
    (models_dir / "model_spectre.scs").write_text(
        f'include "${{PDKS_FOLDER}}/{lib}/models/toplevel.scs" section=tt\n',
        encoding="utf-8",
    )
    (models_dir / "model_spectre.inc").write_text(
        f'include "${{PDKS_FOLDER}}/{lib}/models/toplevel.scs" section=tt\n',
        encoding="utf-8",
    )

    # foundry/ (reuse exact single-source technology.emit)
    foundry_dir = dest / "foundry"
    foundry_dir.mkdir(parents=True, exist_ok=True)
    layers_idx = {name: i for i, name in enumerate(spec["layers"], 1)}
    pl_layers = technology.pin_label_layers(spec)
    tf_head = (
        "layerDefinitions(\n techLayers(\n"
        + "".join(f"  ( {k} {i} {k} )\n" for k, i in layers_idx.items())
        + ")\n techLayerPurposePriorities(\n"
        + "".join(f"  ( {k} drawing )\n" for k in layers_idx)
        + "".join(f"  ( {k} pin )\n  ( {k} label )\n" for k in pl_layers)
        + ")\n"
    )
    tf_full = technology.emit(spec, foundry_dir, tf_head, lib)
    (foundry_dir / "techfile").write_text(tf_full, encoding="utf-8")
    (foundry_dir / "layermap").rename(foundry_dir / f"{lib}.layermap")
    (foundry_dir / "cds.lib").write_text(
        f"SOFTINCLUDE $CDS_INST_DIR/share/cdssetup/cds.lib\nDEFINE {lib} ../{oa_rel}/{lib}\n",
        encoding="utf-8",
    )

    # calibre/ (TED INCLUDE-compatible SVRF decks)
    cal_dir = dest / "calibre"
    cal_dir.mkdir(parents=True, exist_ok=True)
    (cal_dir / f"{lib}.drc").write_text(
        "\n".join(calibre.drc(spec, "TOP", embed=True)) + "\n", encoding="utf-8"
    )
    (cal_dir / f"{lib}.lvs").write_text(
        "\n".join(calibre.extraction(spec, "TOP", False, embed=True)) + "\n", encoding="utf-8"
    )
    (cal_dir / f"{lib}.pex").write_text(
        "\n".join(calibre.extraction(spec, "TOP", True, embed=True)) + "\n", encoding="utf-8"
    )
    if spec["capacitors"]:
        (cal_dir / "devices.cdl").write_text(
            "* Primitive pin order for auCdl MOM instances\n"
            + "".join(f".SUBCKT {n} A B\n.ENDS {n}\n" for n in spec["capacitors"]),
            encoding="utf-8",
        )

    # tpdk.json (canonical receipt & tree digest)
    digest, file_count = tree_digest(dest)
    tpdk_meta = {
        "alias": lib,
        "origin": "openpdk_sdk",
        "schema_version": 1,
        "source_file_count": file_count,
        "source_manifest_digest": digest,
        "tpdk_id": lib,
        "version": None,
    }
    (dest / "tpdk.json").write_text(
        json.dumps(tpdk_meta, indent=4, sort_keys=True) + "\n", encoding="utf-8"
    )
    return dest


def expected_files(spec, lib):
    """Exact relative file set produced by emit(spec, lib, dest)."""
    files = {
        f"{lib}.yaml",
        "drc.yaml",
        "drc_name_mapping.yaml",
        "guardring_types.yaml",
        "tpdk.json",
        f"foundry/{lib}.layermap",
        "foundry/display.drf",
        "foundry/techfile",
        "foundry/cds.lib",
        "models/toplevel.scs",
        "models/model_spectre.scs",
        "models/model_spectre.inc",
        "virtuoso/route.json",
        "virtuoso/cell_params.yaml",
        "virtuoso/pcell_params.py",
        "mos_bounds/virtuoso_generated.yaml",
        "mos_fields/manual.yaml",
        "mos_fields/virtuoso_generated.yaml",
        "netlist/model_cell_mapping.yaml",
        "netlist/module_cell_mapping.yaml",
        "netlist/parameters_mapping.yaml",
        "initial/spectre.yaml",
        "initial/lvs.yaml",
        "initial/hspice.yaml",
        "initial/hsim.yaml",
        f"calibre/{lib}.drc",
        f"calibre/{lib}.lvs",
        f"calibre/{lib}.pex",
    }
    if spec["capacitors"]:
        files.add("calibre/devices.cdl")
    for c in spec["corners"]:
        files.add(f"models/{c}.scs")
        files.add(f"models/{c}.sp")
    if spec.get("montecarlo"):
        files.add("models/mc.scs")
        files.add("models/mc.sp")
    for name, kind in schematic.devices(spec):
        files.add(f"cells/{name}.yaml")
        if kind in ("n", "p"):
            files.add(f"cell_map/{name}.yaml")
    for layer in spec["layers"]:
        files.add(f"layers/{layer}-drawing.yaml")
    for pl in technology.pin_label_layers(spec):
        files.add(f"layers/{pl}-pin.yaml")
        files.add(f"layers/{pl}-label.yaml")
    return files


def _audit_route_vias(ted_dir, spec):
    """Verify every via enclosure/size in virtuoso/route.json satisfies DRC rules."""
    errors = []
    rj_path = ted_dir / "virtuoso/route.json"
    if not rj_path.is_file():
        return errors
    try:
        rj = json.loads(rj_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [f"invalid virtuoso/route.json: {exc}"]
    vias_cfg = rj.get("vias", {})
    m = geom.metrics(spec)
    # Check CO enclosure against M1.ENC.CT, OD.ENC.CT, PO.ENC.CT
    req_co = _nm(max(m["m1_enc_ct"], m["od_enc_ct"], m["po_enc_ct"]))
    co_list = vias_cfg.get("CO") or []
    if not co_list:
        errors.append("route.json missing CO via entry")
    else:
        co = co_list[0]
        for side in ("left", "right", "top", "bottom"):
            if int(co.get(side, -1)) < req_co:
                errors.append(f"route.json CO.{side}={co.get(side)} < required {req_co} nm")
        if int(co.get("width", -1)) != _nm(m["ct_w"]):
            errors.append(f"route.json CO.width={co.get('width')} != {_nm(m['ct_w'])}")
        if int(co.get("spacing", -1)) != _nm(m["ct_s"]):
            errors.append(f"route.json CO.spacing={co.get('spacing')} != {_nm(m['ct_s'])}")
    routes, tech_vias = technology.resolve(spec)
    metals_cfg = rj.get("metals", {})
    tf_path = ted_dir / "foundry/techfile"
    tf_text = tf_path.read_text(encoding="utf-8") if tf_path.is_file() else ""
    for mname, minfo in routes.items():
        ment = metals_cfg.get(mname)
        if not isinstance(ment, dict):
            errors.append(f"route.json missing {mname} metal entry")
            continue
        if ment.get("direction") != minfo["direction"]:
            errors.append(
                f"route.json {mname}.direction={ment.get('direction')} != {minfo['direction']}"
            )
        if int(ment.get("width", -1)) != _nm(minfo["width"]):
            errors.append(
                f"route.json {mname}.width={ment.get('width')} != {_nm(minfo['width'])}"
            )
        if int(ment.get("spacing", -1)) != _nm(minfo["spacing"]):
            errors.append(
                f"route.json {mname}.spacing={ment.get('spacing')} != {_nm(minfo['spacing'])}"
            )
        if tf_text and f'("{mname}" "{minfo["direction"]}")' not in tf_text:
            errors.append(
                f"foundry/techfile missing routingDirection ({mname} {minfo['direction']})"
            )
    via_alias = {"V1": "VIA1", "V2": "VIA2", "V3": "VIA3"}
    for vinfo in tech_vias.values():
        tname = via_alias.get(vinfo["cut"], vinfo["cut"])
        req_enc = max(_nm(vinfo["lower"]), _nm(vinfo["upper"]))
        entries = vias_cfg.get(tname) or []
        if not entries:
            errors.append(f"route.json missing {tname} via entry")
            continue
        ent = entries[0]
        for side in ("left", "right", "top", "bottom"):
            if int(ent.get(side, -1)) < req_enc:
                errors.append(f"route.json {tname}.{side}={ent.get(side)} < required {req_enc} nm")
        if int(ent.get("width", -1)) != _nm(vinfo["width"]):
            errors.append(f"route.json {tname}.width={ent.get('width')} != {_nm(vinfo['width'])}")
        if int(ent.get("spacing", -1)) != _nm(vinfo["spacing"]):
            errors.append(f"route.json {tname}.spacing={ent.get('spacing')} != {_nm(vinfo['spacing'])}")
    # Verify TED layer YAML r0 / c0 parity against OA Calibre xRC METALS (AUDIT-010)
    for mname in routes:
        if mname not in METALS:
            continue
        ly_path = ted_dir / "layers" / f"{mname}-drawing.yaml"
        if not ly_path.is_file():
            continue
        ly_text = ly_path.read_text(encoding="utf-8")
        exp_r0, exp_carea = METALS[mname]
        mr = re.search(r"(?m)^r0:\s*(\S+)\s*$", ly_text)
        mc = re.search(r"(?ms)^c0:\n\s*-\s*(\S+)\n\s*-\s*(\S+)\s*$", ly_text)
        if not mr or not math.isclose(float(mr.group(1)), float(exp_r0), rel_tol=1e-9):
            errors.append(f"layers/{mname}-drawing.yaml r0 mismatch vs METALS ({exp_r0})")
        if not mc:
            errors.append(f"layers/{mname}-drawing.yaml missing c0 [area, fringe] list")
        else:
            c_area, c_fringe = float(mc.group(1)), float(mc.group(2))
            if not math.isclose(c_area, float(exp_carea) * 1e-21, rel_tol=1e-9):
                errors.append(
                    f"layers/{mname}-drawing.yaml c0[0]={c_area} != {float(exp_carea) * 1e-21}"
                )
            if c_fringe != 0.0:
                errors.append(
                    f"layers/{mname}-drawing.yaml c0[1]={c_fringe} != 0.0 (fringe cap drift vs OA xRC)"
                )
    return errors


def audit(ted_dir, spec, lib, *, oa_rel="../oa"):
    """Offline structural, route.json DRC-enclosure, and fresh re-emit parity audit of a TED TPDK directory."""
    ted_dir = Path(ted_dir)
    errors = []
    if not ted_dir.is_dir():
        return [f"missing TED directory: {ted_dir}"]
    expected = expected_files(spec, lib)
    actual = {
        p.relative_to(ted_dir).as_posix()
        for p in ted_dir.rglob("*")
        if p.is_file() or p.is_symlink()
    }
    for rel in sorted(expected - actual):
        errors.append(f"missing {rel}")
    for rel in sorted(actual - expected):
        errors.append(f"unexpected {rel}")
    errors.extend(_audit_route_vias(ted_dir, spec))
    tpdk_file = ted_dir / "tpdk.json"
    if tpdk_file.is_file():
        try:
            meta = json.loads(tpdk_file.read_text(encoding="utf-8"))
            digest, count = tree_digest(ted_dir)
            if meta.get("alias") != lib or meta.get("tpdk_id") != lib:
                errors.append("tpdk.json alias mismatch")
            if meta.get("source_manifest_digest") != digest:
                errors.append("tpdk.json source_manifest_digest drift")
            if meta.get("source_file_count") != count:
                errors.append("tpdk.json source_file_count drift")
        except (OSError, ValueError) as exc:
            errors.append(f"invalid tpdk.json: {exc}")
    # Fresh re-emit parity check: reject stale ted/ trees even if tpdk.json was manually re-hashed
    if not errors:
        with tempfile.TemporaryDirectory(prefix=f"ted-audit-{lib}-") as tmp:
            fresh = Path(tmp) / "ted"
            emit(spec, lib, fresh, oa_rel=oa_rel)
            fresh_digest, fresh_count = tree_digest(fresh)
            cur_digest, cur_count = tree_digest(ted_dir)
            if cur_digest != fresh_digest or cur_count != fresh_count:
                drifted = []
                for rel in sorted(expected):
                    if (ted_dir / rel).read_bytes() != (fresh / rel).read_bytes():
                        drifted.append(rel)
                errors.append(
                    f"stale TED tree vs current SDK emit ({len(drifted)} drifted: {', '.join(drifted[:8])})"
                )
    return errors


def ota5_ted_params(spec):
    """Derive DRC-clean, tightly-packed TED & OA layout + sizing parameters for 5T OTA from PDK rules & testbench."""
    m = geom.metrics(spec)
    g_nm = _nm(m["grid"])
    od_s_po = geom.rule_val(spec, "OD.S.PO", 0.1)

    def _ceil_g(nm_val):
        return ((int(nm_val) + g_nm - 1) // g_nm) * g_nm

    # Gate horizontal PO/M1 bottom sits at wf + po_ext_od + gate_sp;
    # guarantee >= OD.S.PO above OD and >= M1.S above S/D M1 (<= wf).
    gate_sp_nm = _ceil_g(max(0, _nm(max(od_s_po, m["m1_s"]) - m["po_ext_od"])))
    # When layout_mos promotes gate strap up to M2 (gate_top_layer=Layer.M2),
    # also guarantee >= M2.S clearance from S/D M2 buses.
    m2_s = geom.rule_val(spec, "M2.S", m["m1_s"])
    inv_gate_sp_nm = _ceil_g(max(0, _nm(max(od_s_po, m["m1_s"], m2_s) - m["po_ext_od"])))
    # Tightest DRC-clean guardring packing:
    # pm_gr.box includes NW; dp_gr.box & tail_gr.box include PP.
    sp_pm_dp_nm = _ceil_g(
        max(
            g_nm,
            _nm(
                max(
                    m["nw_s_od"] - m["pp_enc_od"],
                    m["od_s"] - m["nw_enc_od"] - m["pp_enc_od"],
                    m["m1_s"] - m["nw_enc_od"] - m["pp_enc_od"],
                    m["grid"] - (m["nw_enc_od"] - m["np_enc_od"]),
                )
            ),
        )
    )
    sp_dp_tail_nm = _ceil_g(
        max(
            g_nm,
            _nm(max(m["od_s"], m["m1_s"]) - 2.0 * m["pp_enc_od"]) + g_nm,
        )
    )
    bench = spec.get("testbench") or {}
    ota_l_um = float(bench.get("ota_l_um", max(m["po_w"], 0.4)))
    if "ota_dp_wf_um" in bench:
        dp_wf_um = float(bench["ota_dp_wf_um"])
        dp_nf = int(bench.get("ota_dp_nf", 2))
    else:
        # DifferentialPair type3 DiagonalSolver places gate M1 at gate_top unless diagonal binds;
        # choose 2 fingers (wf=0.25u) when po_ext_od + (wf - y_bar_hi) < M1.S so M1.S is clean by construction.
        _, _, info_dp = geom.mos_layout(spec, "n", None, 0.5, ota_l_um, 1)
        d_dp = round(0.5 - info_dp["y_bar_hi"], 6)
        if m["po_ext_od"] + d_dp < m["m1_s"] - 1e-9 and 0.25 >= m["min_wf"] - 1e-9:
            dp_wf_um, dp_nf = 0.25, 2
        else:
            dp_wf_um, dp_nf = 0.5, 1
    dp_m = int(bench.get("ota_dp_m", 4))
    pm_wf_um = float(bench.get("ota_pm_wf_um", 1.0))
    pm_nf = int(bench.get("ota_pm_nf", 2))
    tail_wf_um = float(bench.get("ota_tail_wf_um", 0.5))
    tail_nf = int(bench.get("ota_tail_nf", 4))
    return {
        "gate_sp_nm": gate_sp_nm,
        "inv_gate_sp_nm": inv_gate_sp_nm,
        "sp_pm_dp_nm": sp_pm_dp_nm,
        "sp_dp_tail_nm": sp_dp_tail_nm,
        "ota_l_um": ota_l_um,
        "dp_wf_um": dp_wf_um,
        "dp_nf": dp_nf,
        "dp_m": dp_m,
        "pm_wf_um": pm_wf_um,
        "pm_nf": pm_nf,
        "tail_wf_um": tail_wf_um,
        "tail_nf": tail_nf,
        "dp_w_um": round(dp_wf_um * dp_nf * dp_m, 6),
        "pm_w_um": round(pm_wf_um * pm_nf * 2, 6),
        "tail_w_um": round(tail_wf_um * tail_nf, 6),
    }


OTA5_TED_MODULE_SRC = r"""
def _opdk_snap_up(v, g):
    return ((int(v) + g - 1) // g) * g

def _opdk_snap_down(v, g):
    return (int(v) // g) * g

def _opdk_m3_rail_tap(gr_box, rail_x1, rail_x2, side, v_align, node):
    '''Shortest horizontal M1->2x2 V1->M2->2x2 V2->M3 tap from guardring outer edge into vertical M3 power rail.'''
    from tedcore import Layer, Rect, VArea
    from tedcore.pdk import PDK

    g = PDK().get_grid_size()
    v1_arr = VArea.custom_via(Layer.VIA1, Layer.M1, Layer.M2, via_pattern=[2, 2], node=node)[0]
    v2_arr = VArea.custom_via(Layer.VIA2, Layer.M2, Layer.M3, via_pattern=[2, 2], node=node)[0]
    tap_h = _opdk_snap_up(
        max(v1_arr.box.h, v2_arr.box.h, Layer.M1.get_min_width(), Layer.M2.get_min_width()),
        2 * g,
    )
    if v_align == "top":
        y1 = _opdk_snap_down(gr_box.y2 - tap_h, g)
    elif v_align == "bottom":
        y1 = _opdk_snap_up(gr_box.y1, g)
    else:
        yc0 = _opdk_snap_down((gr_box.y1 + gr_box.y2) // 2, g)
        y1 = _opdk_snap_down(yc0 - tap_h // 2, g)
    y1 = max(gr_box.y1, min(y1, gr_box.y2 - tap_h))
    yc = y1 + tap_h // 2
    rail_cx = (rail_x1 + rail_x2) // 2
    ov = max(Layer.M1.get_min_width(), g * 4)
    if side == "left":
        m1_x1 = min(rail_x1, _opdk_snap_down(rail_cx - v1_arr.box.w // 2, g))
        m1_x2 = gr_box.x1 + ov
    else:
        m1_x1 = gr_box.x2 - ov
        m1_x2 = max(rail_x2, _opdk_snap_up(rail_cx + v1_arr.box.w // 2, g))
    shapes = [Rect(Layer.M1, m1_x2 - m1_x1, tap_h, node).move_to(m1_x1, y1)]
    v1_arr.move_to(
        _opdk_snap_down(rail_cx - v1_arr.box.w // 2, g),
        _opdk_snap_down(yc - v1_arr.box.h // 2, g),
    )
    shapes.extend(v1_arr.to_real_shape(check_width=False, ensure_rect=False))
    v2_arr.move_to(
        _opdk_snap_down(rail_cx - v2_arr.box.w // 2, g),
        _opdk_snap_down(yc - v2_arr.box.h // 2, g),
    )
    shapes.extend(v2_arr.to_real_shape(check_width=False, ensure_rect=False))
    m2_x1 = min(v1_arr.box.x1, v2_arr.box.x1, rail_x1)
    m2_x2 = max(v1_arr.box.x2, v2_arr.box.x2, rail_x2)
    m2_y1 = min(v1_arr.box.y1, v2_arr.box.y1, y1)
    m2_y2 = max(v1_arr.box.y2, v2_arr.box.y2, y1 + tap_h)
    shapes.append(Rect(Layer.M2, m2_x2 - m2_x1, m2_y2 - m2_y1, node).move_to(m2_x1, m2_y1))
    return shapes

def _opdk_build_ota5_body(
    INP,
    INN,
    VBIAS,
    OUT,
    *,
    l_ota,
    gate_sp_nm,
    sp_pm_dp_nm,
    sp_dp_tail_nm,
    dp_wf_m,
    dp_nf,
    dp_m=4,
    pm_wf_m=1.0e-6,
    pm_nf=2,
    tail_wf_m=0.5e-6,
    tail_nf=4,
    dp_dummy_m=0,
):
    from pyted import Node, CENTER, col, lay, place, route, setenv
    from tedcore import Layer, Rect, VArea
    from tedcore.pdk import PDK
    from ted_pcell import NMOS as PcellNMOS, PMOS as PcellPMOS, DifferentialPair, MosPlacer, MosRouter
    from ted_device import Vdd, Vss, guardring

    vdd, vss = Vdd(), Vss()
    n1, tail = Node(2)
    with setenv(nch="nch", pch="pch"):
        # Top: Common-centroid ABBA PMOS current mirror, vertically flipped so dummy gates point UP
        # toward top NTAP guardring and active mirror gates (n1) point DOWN toward diff-pair signal flow.
        m4a = PcellPMOS(w=pm_wf_m, l=l_ota, nf=pm_nf, m=1, swap_ds=True).connect_terminal(d=OUT, g=n1, s=vdd, b1=vdd)
        m3a = PcellPMOS(w=pm_wf_m, l=l_ota, nf=pm_nf, m=1, swap_ds=True).connect_terminal(d=n1,  g=n1, s=vdd, b1=vdd)
        m3b = PcellPMOS(w=pm_wf_m, l=l_ota, nf=pm_nf, m=1, swap_ds=True).connect_terminal(d=n1,  g=n1, s=vdd, b1=vdd)
        m4b = PcellPMOS(w=pm_wf_m, l=l_ota, nf=pm_nf, m=1, swap_ds=True).connect_terminal(d=OUT, g=n1, s=vdd, b1=vdd)
        pm_placed = MosPlacer([m4a, m3a, m3b, m4b]).set_share_ds(True).set_outer_dummy(m=1).build()
        pm_routed = MosRouter(pm_placed).set_ds(via=2).set_supply(via=1).set_gate(via=1, spacing=gate_sp_nm).build()
        pm_routed.flipx()
        pm_gr = guardring(pm_routed, connectTo=vdd, type="p", vias=2)
        pm_gr.route(nets=[vdd], via=2)

        # Mid: 2D Common-Centroid ABBA/BAAB NMOS differential pair (M1/M2) + M1 PTAP guardring
        dp_gr = DifferentialPair(
            cellname="nch", l=l_ota, w=dp_wf_m, nf=dp_nf, m=dp_m,
            type="type3", dummy_m=dp_dummy_m, add_guardring=True,
        ).connect_terminal(d1=n1, d2=OUT, g1=INP, g2=INN, s=tail, b1=vss)

        # Bot: Shared-diffusion multi-finger NMOS tail source (M5) + outer dummies + M1 PTAP guardring
        # Active VBIAS gate points UP toward diff-pair; outer dummy gates point DOWN into bottom PTAP guardring.
        m5 = PcellNMOS(w=tail_wf_m, l=l_ota, nf=tail_nf, m=1, swap_ds=True).connect_terminal(d=tail, g=VBIAS, s=vss, b1=vss)
        tail_placed = MosPlacer([m5]).set_share_ds(True).set_outer_dummy(m=1).build()
        tail_routed = MosRouter(tail_placed).set_ds(via=2).set_supply(via=1).set_gate(via=1, spacing=gate_sp_nm).build()
        tail_gr = guardring(tail_routed, connectTo=vss, type="n", vias=2)
        tail_gr.route(nets=[vss], via=2)

        # Tightest DRC-clean packing between the 3 guardrings (no wasted space!)
        bot_pair = col(dp_gr, tail_gr, spacing=sp_dp_tail_nm, align=CENTER)
        col(pm_gr, bot_pair, spacing=sp_pm_dp_nm, align=CENTER)
        with setenv(via_min_number=2):
            place()

        # Symmetric full-height Left M3 VDD rail & Right M3 VSS rail + shortest local guardring taps (zero M1 bridge!)
        g = PDK().get_grid_size()
        pm_m1 = pm_gr.get_layer_boundary()[Layer.M1]
        dp_m1 = dp_gr.get_layer_boundary()[Layer.M1]
        tail_m1 = tail_gr.get_layer_boundary()[Layer.M1]
        all_b = [pm_gr.box, dp_gr.box, tail_gr.box]
        x_min = min(b.x1 for b in all_b)
        x_max = max(b.x2 for b in all_b)
        y_min = min(b.y1 for b in all_b)
        y_max = max(b.y2 for b in all_b)
        cx = (x_min + x_max) // 2
        half_span = max(cx - x_min, x_max - cx)

        v1_probe = VArea.custom_via(Layer.VIA1, Layer.M1, Layer.M2, via_pattern=[2, 2], node=vdd)[0]
        v2_probe = VArea.custom_via(Layer.VIA2, Layer.M2, Layer.M3, via_pattern=[2, 2], node=vdd)[0]
        rail_w = _opdk_snap_up(max(3 * Layer.M3.get_min_width(), v1_probe.box.w, v2_probe.box.w), 2 * g)
        clr = _opdk_snap_up(max(Layer.M3.get_min_spacing(), Layer.M2.get_min_spacing(), Layer.M1.get_min_spacing()) * 2, g)
        x_vdd_r = _opdk_snap_down(cx - half_span - clr, g)
        x_vdd_l = x_vdd_r - rail_w
        x_vss_l = _opdk_snap_up(cx + half_span + clr, g)
        x_vss_r = x_vss_l + rail_w

        # Create rails and taps directly in current_module() coordinates after place()
        # (do NOT wrap in lay(), which re-normalizes only the rails/taps to (0, 0) and shifts them off the guardrings!)
        Rect(Layer.M3, rail_w, y_max - y_min, vdd).move_to(x_vdd_l, y_min)
        Rect(Layer.M3, rail_w, y_max - y_min, vss).move_to(x_vss_l, y_min)
        _opdk_m3_rail_tap(pm_m1, x_vdd_l, x_vdd_r, "left", "top", vdd)
        _opdk_m3_rail_tap(dp_m1, x_vss_l, x_vss_r, "right", "bottom", vss)
        _opdk_m3_rail_tap(tail_m1, x_vss_l, x_vss_r, "right", "bottom", vss)
        # Route ONLY signal nets so top-level router NEVER bridges guardrings on M1!
        route(via=2, exclude_nets=[vdd, vss])
"""


def find_ted_runtime():
    """Locate modern local TED Python source (with LayerManager + PdkResolver) and native rsted runtime."""
    candidates = []
    if os.environ.get("OPENPDK_TED_PATH"):
        candidates.append(Path(os.environ["OPENPDK_TED_PATH"]))
    candidates.append(Path.home() / ".ted/lytartist/origin/ted")
    if os.environ.get("TED_PATH"):
        candidates.append(Path(os.environ["TED_PATH"]))
    native_rt = Path(
        os.environ.get("NATIVE_RT") or (Path.home() / ".ted/lytartist/runtime/native")
    )
    if not (native_rt / "rsted").is_dir():
        return None
    for ted_path in candidates:
        init_file = ted_path / "tedcore/__init__.py"
        if (
            (ted_path / "pyted").is_dir()
            and (ted_path / "tedcore/pdk/version/resolver.py").is_file()
            and init_file.is_file()
            and "LayerManager" in init_file.read_text(encoding="utf-8", errors="ignore")
        ):
            return {
                "ted_path": str(ted_path.resolve()),
                "native_rt": str(native_rt.resolve()),
                "lytartist": str((ted_path / "develop/lytartist").resolve()),
            }
    return None


def mount_ted_env(ted_dir, lib, work_dir, *, oa_dir=None, runtime=None):
    """Mount a TED TPDK directory into an isolated PDKS_ROOT/pdks/<lib> workspace."""
    rt = runtime or find_ted_runtime()
    check(rt, "local TED runtime not found (requires TED_PATH and NATIVE_RT)")
    work_dir = Path(work_dir).resolve()
    pdks_root = work_dir / "ted_pdks"
    mounted = pdks_root / "pdks" / lib
    mounted.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(Path(ted_dir).resolve(), mounted)
    if oa_dir and (Path(oa_dir) / lib).is_dir():
        oa_abs = Path(oa_dir).resolve()
        cds_lines = ["SOFTINCLUDE $CDS_INST_DIR/share/cdssetup/cds.lib"]
        if shutil.which("cds_root"):
            cds_home = subprocess.check_output(["cds_root", "virtuoso"], text=True).strip()
            cds_lines.append(f"DEFINE basic {cds_home}/tools/dfII/etc/cdslib/basic")
        cds_lines.append(f"DEFINE {lib} {oa_abs / lib}")
        (mounted / "foundry/cds.lib").write_text("\n".join(cds_lines) + "\n", encoding="utf-8")
        # Keep pcell relative or absolute resolvable
        yml_path = mounted / f"{lib}.yaml"
        text = yml_path.read_text(encoding="utf-8")
        text = re.sub(
            r"(?m)^(\s*pcell:\s*).*$",
            rf"\1{oa_abs / lib}",
            text,
        )
        yml_path.write_text(text, encoding="utf-8")
    env = dict(os.environ)
    pp = [rt["ted_path"], rt["lytartist"], rt["native_rt"]]
    env.update(
        {
            "TED_PATH": rt["ted_path"],
            "NATIVE_RT": rt["native_rt"],
            "PYTHONPATH": ":".join(pp),
            "PDKS_ROOT": str(pdks_root),
            "PDKS_FOLDER": str(pdks_root / "pdks"),
            "PDK": lib,
            "TED_PDK": lib,
            "TED_EDA_MODE": "1",
            "TED_DATA": str(work_dir / "ted_data"),
            "TED_WORK": str(work_dir / "ted_work"),
            "TED_PCELL_CACHE_ROOT": str(work_dir / "pcell_cache"),
            "PYTHONDONTWRITEBYTECODE": "1",
        }
    )
    for d in ("ted_data", "ted_work", "pcell_cache"):
        (work_dir / d).mkdir(parents=True, exist_ok=True)
    return env, mounted


_VERIFY_SCRIPT = r"""
import json, os, sys
from pathlib import Path

from pyted import *
from tedcore import Layer
from tedcore.pdk import PDK
from tedcore.pdk.version.resolver import PdkResolver
from ted_device import NMOS as DevNMOS, PMOS as DevPMOS, Vdd, Vss, guardring
from ted_device import layout_mos
from ted_builtins import V

lib = os.environ["PDK"]
vdd_v = float(os.environ["OPDK_VDD"])
min_l_m = float(os.environ["OPDK_MIN_L_M"])
extra_vts = [v for v in os.environ.get("OPDK_EXTRA_VTS", "").split(",") if v]
has_oa_pcell = os.environ.get("OPDK_HAS_OA_PCELL") == "1"
out_dir = Path(os.environ["OPDK_VERIFY_OUT"])
out_dir.mkdir(parents=True, exist_ok=True)

report = {"pdk": lib, "checks": {}}

# 1. PDK Resolution & Metadata
resolved = PdkResolver.resolve(selection_source="environment")
pdk = PDK()
assert str(resolved.name) == lib, f"resolved {resolved.name} != {lib}"
assert pdk.get_library() == lib
assert pdk.get_toolchain() == "calibre"
lmin = pdk.lmin("nch", unit="m")
assert abs(lmin - min_l_m) < 1e-12, f"lmin {lmin} != {min_l_m}"
report["checks"]["resolve"] = {
    "ok": True,
    "library": pdk.get_library(),
    "lmin_um": round(lmin * 1e6, 6),
    "grid_nm": pdk.get_grid_size(),
    "guardring_types": sorted(pdk.guardring_types.keys()),
}

l_val = max(min_l_m, 0.2e-6)
l_ota = float(os.environ.get("OPDK_OTA_L_M", str(max(min_l_m, 0.4e-6))))
gate_sp_nm = int(os.environ["OPDK_INV_GATE_SPACING_NM"])

# 2. Pure-TED Device Layouts (Shared Diffusion + Standard M1 GuardRing + DRC + LVS)
@module
def TedSingleNmos(D, G, S):
    vss = Vss()
    m1 = DevNMOS(l=l_val, w=1.0e-6, nf=2, model="nch", from_virtuoso=False)
    D >> (m1 % G) >> S
    m1 = layout_mos(mosfets=[m1], supply=0, tap=0, connect_single_ds=True, gate_top_layer=Layer.M2, gate_spacing=gate_sp_nm)
    guardring(m1, connectTo=vss, type="n", vias=2)
    with setenv(via_min_number=2):
        place()
    route(via=2)

@module
def TedInverter(A, Y):
    vdd, vss = Vdd(), Vss()
    mp = DevPMOS(l=l_val, w=2.0e-6, nf=2, model="pch", from_virtuoso=False)
    mn = DevNMOS(l=l_val, w=1.0e-6, nf=2, model="nch", from_virtuoso=False)
    Y >> (mp % A) >> vdd
    Y >> (mn % A) >> vss
    pm = layout_mos(mosfets=[mp], supply=0, tap=0, connect_single_ds=True, gate_top_layer=Layer.M2, gate_spacing=gate_sp_nm)
    nm = layout_mos(mosfets=[mn], supply=0, tap=0, connect_single_ds=True, gate_top_layer=Layer.M2, gate_spacing=gate_sp_nm)
    pg = guardring(pm, connectTo=vdd, type="p", vias=2)
    ng = guardring(nm, connectTo=vss, type="n", vias=2)
    col(pg, ng, spacing=800, align=CENTER)
    with setenv(via_min_number=2):
        place()
    route(via=2)

layout_cases = [
    ("single_nmos", TedSingleNmos, ["D", "G", "S", "vss"]),
    ("inverter", TedInverter, ["A", "Y", "vdd", "vss"]),
]

if extra_vts:
    vt = extra_vts[0]
    @module
    def TedVtInverter(A, Y):
        vdd, vss = Vdd(), Vss()
        mp = DevPMOS(l=l_val, w=2.0e-6, nf=2, model=f"pch_{vt}", from_virtuoso=False)
        mn = DevNMOS(l=l_val, w=1.0e-6, nf=2, model=f"nch_{vt}", from_virtuoso=False)
        Y >> (mp % A) >> vdd
        Y >> (mn % A) >> vss
        pm = layout_mos(mosfets=[mp], supply=0, tap=0, connect_single_ds=True, gate_top_layer=Layer.M2, gate_spacing=gate_sp_nm)
        nm = layout_mos(mosfets=[mn], supply=0, tap=0, connect_single_ds=True, gate_top_layer=Layer.M2, gate_spacing=gate_sp_nm)
        pg = guardring(pm, connectTo=vdd, type="p", vias=2)
        ng = guardring(nm, connectTo=vss, type="n", vias=2)
        col(pg, ng, spacing=800, align=CENTER)
        with setenv(via_min_number=2):
            place()
        route(via=2)
    layout_cases.append((f"inverter_{vt}", TedVtInverter, ["A", "Y", "vdd", "vss"]))

if has_oa_pcell:
__OTA5_MODULE_SRC__

    @module
    def TedOta5OaPcell(INP: Input, INN: Input, VBIAS: Input, OUT: Output):
        _opdk_build_ota5_body(
            INP,
            INN,
            VBIAS,
            OUT,
            l_ota=l_ota,
            gate_sp_nm=int(os.environ["OPDK_GATE_SPACING_NM"]),
            sp_pm_dp_nm=int(os.environ["OPDK_SP_PM_DP_NM"]),
            sp_dp_tail_nm=int(os.environ["OPDK_SP_DP_TAIL_NM"]),
            dp_wf_m=float(os.environ["OPDK_DP_WF_M"]),
            dp_nf=int(os.environ["OPDK_DP_NF"]),
            dp_m=int(os.environ.get("OPDK_DP_M", "4")),
            pm_wf_m=float(os.environ.get("OPDK_PM_WF_M", "1.0e-6")),
            pm_nf=int(os.environ.get("OPDK_PM_NF", "2")),
            tail_wf_m=float(os.environ.get("OPDK_TAIL_WF_M", "0.5e-6")),
            tail_nf=int(os.environ.get("OPDK_TAIL_NF", "4")),
            dp_dummy_m=0,
        )

    layout_cases.append(("oa_pcell_ota5", TedOta5OaPcell, ["INP", "INN", "VBIAS", "OUT", "vdd", "vss"]))

@testbench
def LayoutChecks():
    for name, fn, expected_ports in layout_cases:
        dut = fn()
        gds_path = str(out_dir / f"{name}.gds")
        dut.to_gds(filepath=gds_path)
        assert Path(gds_path).stat().st_size > 0
        drc_ok, drc_rpt = dut.drc(locate=False)
        lvs_ok = bool(dut.lvs(interrupt=False))
        report["checks"][name] = {
            "ok": bool(drc_ok and lvs_ok),
            "gds_path": gds_path,
            "gds_bytes": Path(gds_path).stat().st_size,
            "expected_ports": expected_ports,
            "drc_ok": bool(drc_ok),
            "drc_report": str(drc_rpt),
            "lvs_ok": bool(lvs_ok),
        }
        dut.kill()

LayoutChecks()

# 3. Spectre Transient Simulation via TED
@testbench
def SimCheck():
    a, z = Node(2)
    mp = DevPMOS(l=l_val, w=2.0e-6, model="pch", from_virtuoso=False)
    mn = DevNMOS(l=l_val, w=1.0e-6, model="nch", from_virtuoso=False)
    z >> (mp % a) >> Vdd()
    z >> (mn % a) >> Vss()
    V(Vdd(), Vss(), dc=vdd_v)
    V(a, Vss(), mode="pulse", val0=0.0, val1=vdd_v, period=2e-8, delay=1e-8)
    watch(a, z)
    raw = tran(stop=4e-8)
    a_lo = float(raw.get_signal("a", pos=5e-9))
    a_hi = float(raw.get_signal("a", pos=15e-9))
    z_at_hi = float(raw.get_signal("z", pos=15e-9))
    z_at_lo = float(raw.get_signal("z", pos=25e-9))
    sim_ok = (a_lo < 0.05 * vdd_v and a_hi > 0.95 * vdd_v and z_at_hi < 0.1 * vdd_v and z_at_lo > 0.9 * vdd_v)
    report["checks"]["spectre_inverter"] = {
        "ok": sim_ok,
        "a_lo": a_lo,
        "a_hi": a_hi,
        "z_at_hi": z_at_hi,
        "z_at_lo": z_at_lo,
    }

SimCheck()
report["ok"] = all(c.get("ok") for c in report["checks"].values())
(out_dir / "ted_verify.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
print("TED_VERIFY_RESULT:", json.dumps(report, ensure_ascii=False))
if not report["ok"]:
    sys.exit(1)
"""


def _allowed_gds_pairs(spec):
    """All legal (gds_layer, datatype) pairs defined by the PDK spec (drawing + pin + label)."""
    tech = spec["technology"]
    allowed = set()
    pl_layers = set(technology.pin_label_layers(spec))
    for layer in spec["layers"]:
        gl, gd = tech["display"][layer][:2]
        allowed.add((int(gl), int(gd)))
        if layer in pl_layers:
            allowed.add((int(gl), 1))
            allowed.add((int(gl), 2))
    return allowed


def _host_audit_gds(gds_path, spec, expected_ports):
    """Independent host-side KLayout physical audit of a TED-generated GDS."""
    import klayout.db as db

    layout = db.Layout()
    layout.read(str(gds_path))
    tops = list(layout.top_cells())
    check(len(tops) == 1, f"GDS must have a single top cell, got {len(tops)}: {gds_path}")
    top = tops[0]
    allowed = _allowed_gds_pairs(spec)
    present = set()
    labels = set()
    for li in layout.layer_indices():
        info = layout.get_info(li)
        if int(info.layer) == 1000:
            # TED internal debug annotation layers (1000/400..404)
            continue
        pair = (int(info.layer), int(info.datatype))
        rec = top.begin_shapes_rec(li)
        if not rec.at_end():
            present.add(pair)
        while not rec.at_end():
            sh = rec.shape()
            if sh.is_text():
                labels.add(sh.text.string.lower())
            rec.next()
    unknown = sorted(present - allowed)
    check(not unknown, f"GDS contains undeclared layers {unknown}: {gds_path}")
    tech = spec["technology"]["display"]
    for req_layer in ("OD", "PO", "CT", "M1"):
        pair = (int(tech[req_layer][0]), int(tech[req_layer][1]))
        check(pair in present, f"GDS missing required physical layer {req_layer} ({pair}): {gds_path}")
    missing_ports = [
        p for p in expected_ports
        if p.lower() not in labels and f"_{p.lower()}_" not in labels
    ]
    check(not missing_ports, f"GDS missing port labels {missing_ports} (found {sorted(labels)}): {gds_path}")
    return {
        "top_cell": top.name,
        "layer_count": len(present),
        "labels": sorted(labels),
        "sha256": hashlib.sha256(Path(gds_path).read_bytes()).hexdigest(),
    }


def verify(ted_dir, spec, lib, *, oa_dir=None, work=None):
    """Run full offline + real TED runtime verification (resolve, GDS, host KLayout audit, DRC, LVS, OA PCell OTA5, Spectre)."""
    errs = audit(ted_dir, spec, lib)
    check(not errs, "TED offline audit failed: " + "; ".join(errs))
    rt = find_ted_runtime()
    check(rt, "local TED runtime not found; cannot run TED hardware verification")
    own_work = work is None
    base = Path(work) if work else Path(tempfile.mkdtemp(prefix=f"ted-verify-{lib}-", dir=Path.home() / ".ted"))
    base.mkdir(parents=True, exist_ok=True)
    try:
        if oa_dir is not None:
            tech_db = Path(oa_dir) / lib / "tech.db"
            check(tech_db.is_file(), f"OA directory provided but compiled tech.db is missing: {tech_db}")
        has_oa = oa_dir is not None
        env, _ = mount_ted_env(ted_dir, lib, base, oa_dir=oa_dir if has_oa else None, runtime=rt)
        out_dir = base / "verify_out"
        m = geom.metrics(spec)
        ota_p = ota5_ted_params(spec)
        extra_vts = [vt for vt in spec["mos"] if vt != "svt"]
        env["OPDK_VDD"] = str(supply(spec))
        env["OPDK_MIN_L_M"] = str(m["po_w"] * 1e-6)
        env["OPDK_EXTRA_VTS"] = ",".join(extra_vts)
        env["OPDK_HAS_OA_PCELL"] = "1" if has_oa else "0"
        env["OPDK_VERIFY_OUT"] = str(out_dir)
        env["OPDK_GATE_SPACING_NM"] = str(ota_p["gate_sp_nm"])
        env["OPDK_INV_GATE_SPACING_NM"] = str(ota_p["inv_gate_sp_nm"])
        env["OPDK_SP_PM_DP_NM"] = str(ota_p["sp_pm_dp_nm"])
        env["OPDK_SP_DP_TAIL_NM"] = str(ota_p["sp_dp_tail_nm"])
        env["OPDK_OTA_L_M"] = str(ota_p["ota_l_um"] * 1e-6)
        env["OPDK_DP_WF_M"] = str(ota_p["dp_wf_um"] * 1e-6)
        env["OPDK_DP_NF"] = str(ota_p["dp_nf"])
        env["OPDK_DP_M"] = str(ota_p["dp_m"])
        env["OPDK_PM_WF_M"] = str(ota_p["pm_wf_um"] * 1e-6)
        env["OPDK_PM_NF"] = str(ota_p["pm_nf"])
        env["OPDK_TAIL_WF_M"] = str(ota_p["tail_wf_um"] * 1e-6)
        env["OPDK_TAIL_NF"] = str(ota_p["tail_nf"])
        indented_ota = "\n".join(
            ("    " + line) if line else "" for line in OTA5_TED_MODULE_SRC.strip().splitlines()
        )
        script = base / "verify_ted.py"
        script.write_text(
            _VERIFY_SCRIPT.replace("__OTA5_MODULE_SRC__", indented_ota),
            encoding="utf-8",
        )
        proc = subprocess.run(
            [sys.executable, "-B", str(script)],
            cwd=base,
            env=env,
            capture_output=True,
            text=True,
            timeout=360,
        )
        rpt_file = out_dir / "ted_verify.json"
        if proc.returncode != 0 or not rpt_file.is_file():
            detail = (proc.stdout + "\n" + proc.stderr)[-2500:]
            raise ValueError(f"TED hardware verification failed (rc={proc.returncode}):\n{detail}")
        report = json.loads(rpt_file.read_text(encoding="utf-8"))
        # Independent host-side physical GDS audit
        for name, item in report.get("checks", {}).items():
            gds_p = item.get("gds_path")
            if gds_p:
                item["host_gds_audit"] = _host_audit_gds(
                    gds_p, spec, item.get("expected_ports", [])
                )
        report["tpdk_digest"] = tree_digest(ted_dir)[0]
        report["oa_pcell_verified"] = has_oa
        check(report.get("ok") is True, f"TED hardware verification did not pass all checks: {report}")
        return report
    finally:
        if own_work:
            shutil.rmtree(base, ignore_errors=True)


def command(pdk, args):
    """CLI handler for `python3 -m sdk ted <pdk> [--out DIR] [--check] [--verify] [--json]`."""
    spec = load(pdk / "requests")
    lib = pdk.name
    target = args.out.resolve() if args.out else (pdk / "ted")
    oa_dir = (pdk / "oa") if (pdk / "oa").is_dir() else pdk
    if not args.check and not args.verify:
        emit(spec, lib, target, oa_rel="../oa")
        errs = audit(target, spec, lib)
        check(not errs, "TED artifact self-check failed: " + "; ".join(errs))
        result = {"pdk": lib, "ted_dir": str(target), "ok": True, "tpdk_digest": tree_digest(target)[0]}
    elif args.check:
        errs = audit(target, spec, lib)
        result = {"pdk": lib, "ted_dir": str(target), "ok": not errs, "errors": errs}
        if errs:
            if args.json:
                print(json.dumps(result, indent=2, ensure_ascii=False))
            else:
                print(f"TED audit failed ({len(errs)} issues):", *errs, sep="\n")
            raise SystemExit(1)
    else:
        if not target.is_dir():
            emit(spec, lib, target, oa_rel="../oa")
        result = verify(target, spec, lib, oa_dir=oa_dir)
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        if args.verify:
            summary = ", ".join(
                f"{k}={'PASS' if v.get('ok') else 'FAIL'}"
                for k, v in result.get("checks", {}).items()
            )
            print(f"TED hardware verification passed ({lib}): {summary}")
        elif args.check:
            print(f"TED offline audit passed ({lib}): {target}")
        else:
            print(f"TED TPDK generated ({lib}): {target}")
