"""Convert OpenPDK Cadence OA kits into Empyrean Aether ePDK kits (PCM, Tcl, CDF, ALPS, Argus).

This module reads directly from an OpenPDK ``oa/`` directory (``cds.lib``, ``techfile``,
``display.drf``, ``mapfile``, ``skill/``, ``models/``, ``Calibre/``, and compiled OA
symbol views when compiling binaries) and emits a self-contained Empyrean Aether ePDK
directory layout modeled on foundry Aether kits:

    epdk/
      lib.defs
      display.drf
      techfile.tf
      epdk.json
      TF/{display.drf, techfile.tf}
      stream/<lib>.map
      pcell/{__init__.py, common.py, <device>.py}
      tcl/callbacks.tcl
      cdf/<device>.cdf
      models/{spectre/*, hspice/<lib>.lib, hspice/<corner>.sp}
      Argus/{DRC/<lib>.drc, LVS/<lib>.lvs, LVS/empty_subckt.sp}
      <lib>/
        emyLibInit.tcl
        display.drf
        techfile.tf
        <lib>.layermap
        gds.map
        <lib>.TopCat
        mosfets.Cat / resistors.Cat / capacitors.Cat
        (.oalib, tech.db, .pcpcell_<lib>.zip, <device>/data.dm,
         <device>/{layout,symbol,spectre,hspiceD,auCdl,auLvs,ams}/* when compiled)
"""

from __future__ import annotations

from decimal import Decimal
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

from .spec import check, identifier

FORMAT_VERSION = 1
STOP_VIEWS = ("symbol", "spectre", "hspiceD", "auCdl", "auLvs", "ams")
NATIVE_SUFFIXES = (".oa", ".db", ".dm", ".zip", ".table")
NATIVE_FILENAMES = (".oalib", "master.tag")
_PRIVATE_RE = re.compile(
    r"/(?:home|Users|EDA|mnt|data|scratch|root)/|-----BEGIN [ A-Z]*PRIVATE KEY-----",
    re.I,
)


def _fmt_num(val: float) -> str:
    return format(Decimal(str(round(float(val), 9))).normalize(), "f")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def is_native_rel(rel: str) -> bool:
    """Return True if a relative path inside epdk/ is a compiled OA/PCM binary artifact."""
    name = rel.rsplit("/", 1)[-1]
    if name in NATIVE_FILENAMES:
        return True
    if name.startswith(".pcpcell_") and name.endswith(".zip"):
        return True
    return name.endswith(NATIVE_SUFFIXES)


# ---------------------------------------------------------------------------
# 1. OA PDK parsers (read solely from oa_dir; zero dependency on pdk.json)
# ---------------------------------------------------------------------------


def _parse_cds_lib(oa_dir: Path) -> str:
    cds_lib = oa_dir / "cds.lib"
    check(cds_lib.is_file(), f"missing cds.lib in {oa_dir}")
    for line in cds_lib.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\s*DEFINE\s+(\S+)\s+(\S+)", line)
        if m:
            lib = m.group(1)
            identifier(lib)
            return lib
    raise ValueError(f"no DEFINE library entry found in {cds_lib}")


def _extract_paren_block(text: str, name: str) -> str:
    m = re.search(rf"\b{re.escape(name)}\s*\(", text)
    if not m:
        return ""
    start = m.end() - 1
    depth = 0
    in_str = False
    esc = False
    for idx in range(start, len(text)):
        ch = text[idx]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return text[start + 1 : idx]
    raise ValueError(f"unclosed section {name}(")


def _split_top_lists(block: str) -> list[str]:
    """Split a Lisp-like block into top-level '(...)' entries."""
    out = []
    depth = 0
    start = None
    in_str = False
    esc = False
    for idx, ch in enumerate(block):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "(":
            if depth == 0:
                start = idx
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0 and start is not None:
                out.append(block[start : idx + 1])
                start = None
    return out


def _parse_techfile(oa_dir: Path) -> dict:
    tf_path = oa_dir / "techfile"
    if not tf_path.is_file():
        tf_path = oa_dir / "tech.tf"
    check(tf_path.is_file(), f"missing techfile in {oa_dir}")
    text = tf_path.read_text(encoding="utf-8")

    m_dbu = re.search(r'\(maskLayout\s+"?micron"?\s+(\d+)\)', text)
    check(m_dbu, "missing maskLayout viewTypeUnits in techfile")
    dbu = int(m_dbu.group(1))

    m_grid = re.search(r"mfgGridResolution\s*\(\s*\(\s*([0-9.eE+-]+)\s*\)\s*\)", text)
    check(m_grid, "missing mfgGridResolution in techfile")
    grid_um = float(m_grid.group(1))

    layers = []
    for item in _split_top_lists(_extract_paren_block(text, "techLayers")):
        m = re.match(r"^\(\s*(\S+)\s+(\d+)\s+(\S+)\s*\)$", item)
        if m:
            layers.append((m.group(1), int(m.group(2)), m.group(3)))
    check(layers, "no techLayers in techfile")

    lpps = []
    for item in _split_top_lists(_extract_paren_block(text, "techLayerPurposePriorities")):
        m = re.match(r"^\(\s*(\S+)\s+(\S+)\s*\)$", item)
        if m:
            lpps.append((m.group(1), m.group(2)))

    displays = []
    for item in _split_top_lists(_extract_paren_block(text, "techDisplays")):
        toks = item.strip("() ").split()
        if len(toks) >= 8:
            displays.append(tuple(toks[:8]))

    functions = []
    for item in _split_top_lists(_extract_paren_block(text, "functions")):
        m = re.match(r'^\(\s*(\S+)\s+"([^"]+)"\s+(\d+)\s*\)$', item)
        if m:
            functions.append((m.group(1), m.group(2), int(m.group(3))))

    routing_dirs = []
    for item in _split_top_lists(_extract_paren_block(text, "routingDirections")):
        m = re.match(r'^\(\s*"?([^"\s]+)"?\s+"([^"]+)"\s*\)$', item)
        if m:
            routing_dirs.append((m.group(1), m.group(2)))

    vias = []
    for item in _split_top_lists(_extract_paren_block(text, "standardViaDefs")):
        m = re.match(
            r'^\(\s*(\S+)\s+(\S+)\s+(\S+)\s+'
            r'\(\s*"?([^"\s]+)"?\s+([0-9.eE+-]+)\s+([0-9.eE+-]+)(?:\s+([0-9.eE+-]+))?\s*\)\s*'
            r'\(\s*(\d+)\s+(\d+)\s+\(\s*([0-9.eE+-]+)\s+([0-9.eE+-]+)\s*\)\s*\)\s*'
            r'\(\s*([0-9.eE+-]+)\s+([0-9.eE+-]+)\s*\)\s*'
            r'\(\s*([0-9.eE+-]+)\s+([0-9.eE+-]+)\s*\)\s*'
            r'\(\s*([0-9.eE+-]+)\s+([0-9.eE+-]+)\s*\)\s*'
            r'\(\s*([0-9.eE+-]+)\s+([0-9.eE+-]+)\s*\)\s*'
            r'\(\s*([0-9.eE+-]+)\s+([0-9.eE+-]+)\s*\)(.*)\)$',
            item,
            re.S,
        )
        check(m, f"unsupported standardViaDef entry: {item}")
        rest = m.group(22).strip()
        implants = [
            (im.group(1), float(im.group(2)), float(im.group(3)))
            for im in re.finditer(
                r"(\S+)\s+\(\s*([0-9.eE+-]+)\s+([0-9.eE+-]+)\s*\)", rest
            )
        ]
        vias.append(
            dict(
                name=m.group(1),
                layer1=m.group(2),
                layer2=m.group(3),
                cut=m.group(4),
                cw=float(m.group(5)),
                ch=float(m.group(6)),
                res=float(m.group(7) or 0),
                rows=int(m.group(8)),
                cols=int(m.group(9)),
                sx=float(m.group(10)),
                sy=float(m.group(11)),
                enc1=(float(m.group(12)), float(m.group(13))),
                enc2=(float(m.group(14)), float(m.group(15))),
                off1=(float(m.group(16)), float(m.group(17))),
                off2=(float(m.group(18)), float(m.group(19))),
                orig=(float(m.group(20)), float(m.group(21))),
                implants=implants,
            )
        )

    spacings = []
    sp_block = _extract_paren_block(text, "spacings")
    for m in re.finditer(
        r'\(\s*(minWidth|minSpacing)\s+"?([^"\s]+)"?\s+([0-9.eE+-]+)\s*\)', sp_block
    ):
        spacings.append((m.group(1), m.group(2), float(m.group(3))))

    inter = _extract_paren_block(text, "interconnect")
    m_vl = re.search(r"\(\s*validLayers\s+\(([^)]+)\)\s*\)", inter)
    m_vv = re.search(r"\(\s*validVias\s+\(([^)]+)\)\s*\)", inter)
    valid_layers = m_vl.group(1).split() if m_vl else [k for k, _ in routing_dirs]
    valid_vias = m_vv.group(1).split() if m_vv else [v["name"] for v in vias]

    # Parse multipartPathTemplates -> Aether guardRing specs
    guardrings = []
    mpp_block = _extract_paren_block(text, "multipartPathTemplates")
    for item in _split_top_lists(mpp_block):
        m_name = re.match(r"^\(\s*(\S+)", item)
        if not m_name:
            continue
        gr_name = m_name.group(1)
        m_master = re.search(r'\(\s*\(\s*"([^"]+)"\s+"([^"]+)"\s*\)\s+([0-9.eE+-]+)\s+(t|nil)\s*\)', item)
        encls = re.findall(
            r'\(\s*\(\s*"([^"]+)"\s+"([^"]+)"\s*\)\s+([+-]?[0-9.eE+-]+)\s+(t|nil)\s*\)',
            item,
        )
        m_ct = re.search(
            r'\(\s*\(\s*"([^"]+)"\s+"([^"]+)"\s*\)\s+([0-9.eE+-]+)\s+([0-9.eE+-]+)\s+(t|nil)\s+'
            r'[0-9.eE+-]+\s+"[^"]+"\s+([0-9.eE+-]+)\s+([0-9.eE+-]+)\s+([0-9.eE+-]+)',
            item,
        )
        if m_master and m_ct:
            metal_layer = (m_master.group(1), m_master.group(2))
            metal_w = float(m_master.group(3))
            ct_layer = (m_ct.group(1), m_ct.group(2))
            ct_w, ct_h = float(m_ct.group(3)), float(m_ct.group(4))
            ct_s = float(m_ct.group(6))
            body_enc = float(m_ct.group(7))
            metal_enc = round(max(0.0, (metal_w - ct_w) / 2.0), 9)
            body_layer = None
            imp_layer = None
            imp_enc = None
            well_layer = None
            well_enc = None
            for lay, purp, val_s, _ in encls:
                if (lay, purp) == metal_layer:
                    continue
                val = abs(float(val_s))
                if lay == "OD":
                    body_layer = (lay, purp)
                elif lay in ("NP", "PP"):
                    imp_layer = (lay, purp)
                    imp_enc = val
                elif lay == "NW":
                    well_layer = (lay, purp)
                    well_enc = val
            if body_layer:
                guardrings.append(
                    dict(
                        name=gr_name,
                        ct_layer=ct_layer,
                        ct_w=ct_w,
                        ct_h=ct_h,
                        ct_s=ct_s,
                        body_layer=body_layer,
                        body_enc=body_enc,
                        imp_layer=imp_layer,
                        imp_enc=imp_enc,
                        metal_layer=metal_layer,
                        metal_enc=metal_enc,
                        well_layer=well_layer,
                        well_enc=well_enc,
                    )
                )

    return dict(
        dbu=dbu,
        grid_um=grid_um,
        layers=layers,
        layer_by_num={num: name for name, num, _ in layers},
        layer_by_name={name: num for name, num, _ in layers},
        lpps=lpps,
        displays=displays,
        functions=functions,
        routing_dirs=routing_dirs,
        vias=vias,
        spacings=spacings,
        valid_layers=valid_layers,
        valid_vias=valid_vias,
        guardrings=guardrings,
    )


def _parse_mapfile(oa_dir: Path) -> list[tuple[str, str, int, int]]:
    mp = oa_dir / "mapfile"
    if not mp.is_file():
        mp = oa_dir / "layermap"
    check(mp.is_file(), f"missing mapfile in {oa_dir}")
    rows = []
    for line in mp.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        toks = s.split()
        check(len(toks) == 4, f"invalid mapfile line: {line}")
        rows.append((toks[0], toks[1], int(toks[2]), int(toks[3])))
    check(rows, f"empty mapfile {mp}")
    return rows


def _parse_pcell_skill(path: Path, layer_by_num: dict[int, str]) -> dict:
    """Parse an OpenPDK SKILL PCell file (MOS, rpoly, or mom) into structured specs."""
    text = path.read_text(encoding="utf-8")
    m_hdr = re.search(
        r'pcDefinePCell\(\s*list\(ddGetObj\("([^"]+)"\)\s+"([^"]+)"\s+"layout"\)\s*\((.*?)\)\s*let\(',
        text,
        re.S,
    )
    check(m_hdr, f"unrecognized pcDefinePCell header in {path}")
    cell = m_hdr.group(2)
    params = [
        (pm.group(1), pm.group(2))
        for pm in re.finditer(r'\(\s*(\w+)\s+"([^"]+)"\s*\)', m_hdr.group(3))
    ]
    m_grid = re.search(r"_q=float\([^)]+\)\s*/\s*([0-9.eE+-]+)", text)
    check(m_grid, f"cannot find grid constant in {path}")
    grid = float(m_grid.group(1))

    # Case 1: MOS PCell
    if "odLen=" in text and 'dbMakeNet(v "G")' in text:
        m_lv = re.search(r"lv>=([0-9.eE+-]+)-1e-9", text)
        m_wf = re.search(r"wf>=([0-9.eE+-]+)-1e-9", text)
        m_od = re.search(
            r"odLen=2\*([0-9.eE+-]+)\s*\+\s*nfv\*lv\s*\+\s*\(nfv-1\)\*([0-9.eE+-]+)",
            text,
        )
        m_od_l = re.search(r'dbCreateRect\(v list\((\d+) "drawing"\) list\(0:0 list\(odLen wf\)\)\)', text)
        m_po = re.search(
            r'fig=dbCreateRect\(v list\((\d+) "drawing"\) list\(list\(gx -([0-9.eE+-]+)\) list\(gx\+lv wf\+([0-9.eE+-]+)\)\)\)',
            text,
        )
        m_nct = re.search(
            r"nct=max\(1 floor\(\(wf - ([0-9.eE+-]+) \+ ([0-9.eE+-]+) \+ 1e-9\) / ([0-9.eE+-]+)\)\)",
            text,
        )
        m_span = re.search(r"span=([0-9.eE+-]+) \+ \(nct - 1\)\*([0-9.eE+-]+)", text)
        m_y0 = re.search(r"when\(y0 < ([0-9.eE+-]+) - 1e-9 y0=([0-9.eE+-]+)\)", text)
        m_m1e = re.search(r"yLo=y0 - ([0-9.eE+-]+)", text)
        m_xc = re.search(r"\(i==0 ([0-9.eE+-]+)\)", text)
        m_bar = re.search(
            r'fig=dbCreateRect\(v list\((\d+) "drawing"\) list\(list\(xc-([0-9.eE+-]+) yLo\) list\(xc\+([0-9.eE+-]+) yHi\)\)\)',
            text,
        )
        m_ct = re.search(
            r'dbCreateRect\(v list\((\d+) "drawing"\) list\(list\(xc-([0-9.eE+-]+) y0\+j\*([0-9.eE+-]+)\) list\(xc\+([0-9.eE+-]+) y0\+j\*([0-9.eE+-]+)\+([0-9.eE+-]+)\)\)\)',
            text,
        )
        check(
            all([m_lv, m_wf, m_od, m_od_l, m_po, m_nct, m_span, m_y0, m_m1e, m_xc, m_bar, m_ct]),
            f"incomplete MOS PCell geometry in {path}",
        )
        enclosures = []
        for em in re.finditer(
            r'dbCreateRect\(v list\((\d+) "drawing"\) list\(list\(-([0-9.eE+-]+) -([0-9.eE+-]+)\) list\(odLen\+([0-9.eE+-]+) wf\+([0-9.eE+-]+)\)\)\)',
            text,
        ):
            lnum = int(em.group(1))
            enc = float(em.group(2))
            is_bulk_pin = f'list({lnum} "drawing")' in text and 'dbMakeNet(v "B")' in text and layer_by_num[lnum] == "NW"
            enclosures.append(
                dict(
                    layer=layer_by_num[lnum],
                    enc=enc,
                    pin="B" if is_bulk_pin else None,
                )
            )
        return dict(
            kind="mos",
            cell=cell,
            params=params,
            grid=grid,
            po_w=float(m_lv.group(1)),
            min_wf=float(m_wf.group(1)),
            sd_end=float(m_od.group(1)),
            sd_mid=float(m_od.group(2)),
            od_layer=layer_by_num[int(m_od_l.group(1))],
            po_layer=layer_by_num[int(m_po.group(1))],
            po_ext_od=float(m_po.group(2)),
            od_enc_ct=float(m_y0.group(1)),
            ct_s=float(m_nct.group(2)),
            ct_pitch=float(m_nct.group(3)),
            ct_w=float(m_span.group(1)),
            m1_enc_ct=float(m_m1e.group(1)),
            ct_end_center=float(m_xc.group(1)),
            m1_layer=layer_by_num[int(m_bar.group(1))],
            half_bar=float(m_bar.group(2)),
            ct_layer=layer_by_num[int(m_ct.group(1))],
            half_ct=float(m_ct.group(2)),
            enclosures=enclosures,
            polarity="p" if any(e["pin"] == "B" for e in enclosures) else "n",
        )

    # Case 2: Resistor PCell
    if "resPad=" in text and 'list("A"' in text:
        m_lim = re.search(r"wv>=([0-9.eE+-]+)-1e-9 && lv>=([0-9.eE+-]+)-1e-9", text)
        m_po = re.search(
            r'dbCreateRect\(v list\((\d+) "drawing"\) list\(list\(-([0-9.eE+-]+) 0\.0\) list\(lv\+([0-9.eE+-]+) wv\)\)\)',
            text,
        )
        m_mk = re.search(
            r'dbCreateRect\(v list\((\d+) "drawing"\) list\(list\(0\.0 -resPad\) list\(lv wv\+resPad\)\)\)',
            text,
        )
        m_nct = re.search(
            r"nct=max\(1 floor\(\(wv - ([0-9.eE+-]+) \+ ([0-9.eE+-]+) \+ 1e-9\) / ([0-9.eE+-]+)\)\)",
            text,
        )
        m_span = re.search(r"span=([0-9.eE+-]+) \+ \(nct - 1\)\*([0-9.eE+-]+)", text)
        m_y0 = re.search(r"when\(y0 < ([0-9.eE+-]+) - 1e-9 y0=([0-9.eE+-]+)\)", text)
        m_m1e = re.search(r"yLo=min\(0\.0 y0 - ([0-9.eE+-]+)\)", text)
        m_off = re.search(r'list\("A" -([0-9.eE+-]+)\)', text)
        m_bar = re.search(
            r'fig=dbCreateRect\(v list\((\d+) "drawing"\) list\(list\(xc-([0-9.eE+-]+) yLo\) list\(xc\+([0-9.eE+-]+) yHi\)\)\)',
            text,
        )
        m_ct = re.search(
            r'dbCreateRect\(v list\((\d+) "drawing"\) list\(list\(xc-([0-9.eE+-]+) y0\+j\*([0-9.eE+-]+)\)',
            text,
        )
        check(
            all([m_lim, m_po, m_mk, m_nct, m_span, m_y0, m_m1e, m_off, m_bar, m_ct]),
            f"incomplete resistor PCell geometry in {path}",
        )
        return dict(
            kind="res",
            cell=cell,
            params=params,
            grid=grid,
            min_res_w=float(m_lim.group(1)),
            res_w=float(m_lim.group(2)),
            po_layer=layer_by_num[int(m_po.group(1))],
            res_head=float(m_po.group(2)),
            marker_layer=layer_by_num[int(m_mk.group(1))],
            po_enc_ct=float(m_y0.group(1)),
            ct_s=float(m_nct.group(2)),
            ct_pitch=float(m_nct.group(3)),
            ct_w=float(m_span.group(1)),
            m1_enc_ct=float(m_m1e.group(1)),
            res_ct_off=float(m_off.group(1)),
            m1_layer=layer_by_num[int(m_bar.group(1))],
            half_bar=float(m_bar.group(2)),
            ct_layer=layer_by_num[int(m_ct.group(1))],
            half_ct=float(m_ct.group(2)),
        )

    # Case 3: Interdigitated MOM Capacitor PCell
    if "metals=list(" in text and "botLayer" in text:
        m_metals = re.search(r"metals=list\(([^)]+)\)", text)
        m_lv = re.search(r"lv>([0-9.eE+-]+)\+1e-9", text)
        m_span = re.search(r"span=([0-9.eE+-]+)\*mv-([0-9.eE+-]+)", text)
        m_mk = re.search(
            r'dbCreateRect\(v list\((\d+) "drawing"\) list\(0:0 list\(span lv\+([0-9.eE+-]+)\)\)\)',
            text,
        )
        check(all([m_metals, m_lv, m_span, m_mk]), f"incomplete MOM PCell geometry in {path}")
        metal_layers = [layer_by_num[int(x)] for x in m_metals.group(1).split()]
        vias = []
        for vm in re.finditer(
            r"when\(ml==(\d+)\s+"
            r"nv=max\(1 floor\(\(span - ([0-9.eE+-]+) \+ ([0-9.eE+-]+) \+ 1e-9\) / ([0-9.eE+-]+)\)\)\s+"
            r"vspan=([0-9.eE+-]+) \+ \(nv - 1\) \* ([0-9.eE+-]+).*?"
            r"when\(vx0 < ([0-9.eE+-]+) - 1e-9 vx0=([0-9.eE+-]+)\).*?"
            r'dbCreateRect\(v list\((\d+) "drawing"\) list\(list\(vx ybase\+([0-9.eE+-]+)\) list\(vx\+([0-9.eE+-]+) ybase\+([0-9.eE+-]+)\)\)\)',
            text,
            re.S,
        ):
            vias.append(
                dict(
                    idx=int(vm.group(1)),
                    layer=layer_by_num[int(vm.group(9))],
                    vw=float(vm.group(5)),
                    vs=float(vm.group(3)),
                    vpitch=float(vm.group(4)),
                    venc=float(vm.group(7)),
                    vy_off=float(vm.group(10)),
                )
            )
        return dict(
            kind="mom",
            cell=cell,
            params=params,
            grid=grid,
            metals=metal_layers,
            fw=float(m_lv.group(1)),
            pitch=float(m_span.group(1)),
            marker_layer=layer_by_num[int(m_mk.group(1))],
            vias=vias,
        )

    # Case 4: Concentric-Ring Vertical BJT (PNP / DNW NPN) PCell
    if 'bjtPol="' in text and 'dbMakeNet(v "E")' in text:
        m_pol = re.search(r'bjtPol="(pnp|npn)"', text)
        m_min = re.search(r"minE=([0-9.eE+-]+)", text)
        m_rw = re.search(r"ringW=([0-9.eE+-]+)", text)
        m_bo = re.search(r"bOut=([0-9.eE+-]+)", text)
        m_co = re.search(r"cOut=([0-9.eE+-]+)", text)
        m_mo = re.search(r"mkOut=([0-9.eE+-]+)", text)
        m_od = re.search(r'dbCreateRect\(v list\((\d+) "drawing"\) list\(0:0 list\(wev lev\)\)\)', text)
        m_nx = re.search(
            r"nx=max\(1 floor\(\(wev - ([0-9.eE+-]+) \+ ([0-9.eE+-]+) \+ 1e-9\) / ([0-9.eE+-]+)\)\)",
            text,
        )
        m_xs = re.search(r"xspan=([0-9.eE+-]+) \+ \(nx - 1\)\*", text)
        m_ct = re.search(r'dbCreateRect\(v list\((\d+) "drawing"\) list\(list\(x0\+i\*', text)
        m_m1 = re.search(
            r'fig=dbCreateRect\(v list\((\d+) "drawing"\) list\(list\(x0-([0-9.eE+-]+) y0-',
            text,
        )
        m_ei = re.search(
            r'dbCreateRect\(v list\((\d+) "drawing"\) list\(list\(-([0-9.eE+-]+) -[0-9.eE+-]+\) list\(wev\+',
            text,
        )
        m_rings = re.search(
            r"foreach\(ring list\(list\(netB bOut (\d+) ([0-9.eE+-]+) ([0-9.eE+-]+)\) "
            r"list\(netC cOut (\d+) ([0-9.eE+-]+) ([0-9.eE+-]+)\)\)",
            text,
        )
        m_mk = re.search(
            r'dbCreateRect\(v list\((\d+) "drawing"\) list\(list\(-mkOut -mkOut\) list\(wev\+mkOut lev\+mkOut\)\)\)',
            text,
        )
        check(
            all(
                [
                    m_pol,
                    m_min,
                    m_rw,
                    m_bo,
                    m_co,
                    m_mo,
                    m_od,
                    m_nx,
                    m_xs,
                    m_ct,
                    m_m1,
                    m_ei,
                    m_rings,
                    m_mk,
                ]
            ),
            f"incomplete BJT PCell geometry in {path}",
        )
        pol = m_pol.group(1)
        tail = text.split("impL=caddr(ring)", 1)[1]
        if pol == "pnp":
            m_nw = re.search(
                r'dbCreateRect\(v list\((\d+) "drawing"\) list\(list\(-([0-9.eE+-]+) -[0-9.eE+-]+\) list\(wev\+',
                tail,
            )
            check(m_nw, f"missing NW rect in PNP PCell {path}")
            well_info = dict(
                nw_layer=layer_by_num[int(m_nw.group(1))],
                nw_out=float(m_nw.group(2)),
                nw_rw=0.0,
                dnw_layer=None,
                dnw_out=0.0,
            )
        else:
            m_nw = re.search(
                r"list\(list\(-([0-9.eE+-]+) -[0-9.eE+-]+\) list\(wev\+[0-9.eE+-]+ -[0-9.eE+-]+\+([0-9.eE+-]+)\)\)"
                r'.*?dbCreateRect\(v list\((\d+) "drawing"\) r\)\)\s*'
                r'dbCreateRect\(v list\((\d+) "drawing"\) list\(list\(-([0-9.eE+-]+)',
                tail,
                re.S,
            )
            check(m_nw, f"missing NW/DNW rects in NPN PCell {path}")
            well_info = dict(
                nw_layer=layer_by_num[int(m_nw.group(3))],
                nw_out=float(m_nw.group(1)),
                nw_rw=float(m_nw.group(2)),
                dnw_layer=layer_by_num[int(m_nw.group(4))],
                dnw_out=float(m_nw.group(5)),
            )
        return dict(
            kind="bjt",
            cell=cell,
            polarity=pol,
            params=params,
            grid=grid,
            min_e=float(m_min.group(1)),
            ring_w=float(m_rw.group(1)),
            b_out=float(m_bo.group(1)),
            c_out=float(m_co.group(1)),
            mk_out=float(m_mo.group(1)),
            od_layer=layer_by_num[int(m_od.group(1))],
            od_enc_ct=round(float(m_nx.group(1)) / 2.0, 9),
            ct_s=float(m_nx.group(2)),
            ct_pitch=float(m_nx.group(3)),
            ct_w=float(m_xs.group(1)),
            ct_layer=layer_by_num[int(m_ct.group(1))],
            m1_layer=layer_by_num[int(m_m1.group(1))],
            em_m1_enc=float(m_m1.group(2)),
            e_imp_layer=layer_by_num[int(m_ei.group(1))],
            e_enc=float(m_ei.group(2)),
            b_imp_layer=layer_by_num[int(m_rings.group(1))],
            b_enc=float(m_rings.group(2)),
            b_imp_w=float(m_rings.group(3)),
            c_imp_layer=layer_by_num[int(m_rings.group(4))],
            c_enc=float(m_rings.group(5)),
            c_imp_w=float(m_rings.group(6)),
            marker_layer=layer_by_num[int(m_mk.group(1))],
            **well_info,
        )

    raise ValueError(f"unsupported PCell structure in {path}")


def _parse_callbacks_skill(oa_dir: Path) -> dict:
    cb_path = oa_dir / "skill" / "callbacks.il"
    check(cb_path.is_file(), f"missing skill/callbacks.il in {oa_dir}")
    text = cb_path.read_text(encoding="utf-8")
    m_grid = re.search(r"procedure\(opdkSnapGrid\(um\).*?/\s*([0-9.eE+-]+)", text, re.S)
    m_mos = re.search(
        r"procedure\(opdkMosCB.*?l=max\(([0-9.eE+-]+).*?wf=max\(([0-9.eE+-]+)",
        text,
        re.S,
    )
    m_res = re.search(
        r"procedure\(opdkResCB.*?w=max\(([0-9.eE+-]+).*?l=max\(([0-9.eE+-]+)",
        text,
        re.S,
    )
    m_mom = re.search(
        r"procedure\(opdkMomCB.*?lv=max\(([0-9.eE+-]+).*?bv=min\((\d+)",
        text,
        re.S,
    )
    m_bjt = re.search(
        r"procedure\(opdkBjtCB.*?wev=max\(([0-9.eE+-]+)",
        text,
        re.S,
    )
    check(all([m_grid, m_mos, m_res, m_mom]), f"cannot parse callbacks.il in {oa_dir}")
    return dict(
        grid=float(m_grid.group(1)),
        mos_min_l=float(m_mos.group(1)),
        mos_min_wf=float(m_mos.group(2)),
        res_min_w=float(m_res.group(1)),
        res_min_l=float(m_res.group(2)),
        mom_min_l=float(m_mom.group(1)),
        mom_max_m=int(m_mom.group(2)),
        bjt_min_e=float(m_bjt.group(1)) if m_bjt else None,
    )


def _parse_cdf_skill(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    m_cell = re.search(r'cdfCreateBaseCellCDF\(ddGetObj\("([^"]+)"\s+"([^"]+)"\)\)', text)
    check(m_cell, f"cannot parse CDF header in {path}")
    cell = m_cell.group(2)
    params = []
    for line in text.splitlines():
        if "cdfCreateParam(" not in line:
            continue
        attrs = {}
        for am in re.finditer(r'\?(\w+)\s+"((?:\\.|[^"\\])*)"', line):
            attrs[am.group(1)] = am.group(2).replace('\\"', '"')
        check("name" in attrs and "defValue" in attrs, f"malformed cdfCreateParam in {path}")
        params.append(attrs)

    sim_info = {}
    for sim_name in ("spectre", "auCdl", "auLvs"):
        m_sim = re.search(rf"\b{sim_name}\s+\(nil\s+(.*?)\)(?=\s*(?:auCdl|auLvs|\)\)))", text, re.S)
        if not m_sim:
            continue
        body = m_sim.group(1)
        info = {}
        m_to = re.search(r"termOrder\s+\(([^)]*)\)", body)
        if m_to:
            info["termOrder"] = " ".join(m_to.group(1).split())
        m_np = re.search(r'namePrefix\s+"([^"]*)"', body)
        if m_np:
            info["namePrefix"] = m_np.group(1)
        m_cn = re.search(r'componentName\s+("([^"]*)"|(\S+))', body)
        if m_cn:
            info["componentName"] = m_cn.group(2) if m_cn.group(2) is not None else m_cn.group(3)
        m_mn = re.search(r'modelName\s+"([^"]*)"', body)
        if m_mn:
            info["modelName"] = m_mn.group(1)
        m_proc = re.search(r'netlistProcedure\s+("([^"]*)"|(\S+))', body)
        if m_proc:
            info["netlistProcedure"] = (
                m_proc.group(2) if m_proc.group(2) is not None else m_proc.group(3)
            )
        m_op = re.search(r"otherParameters\s+\(([^)]*)\)", body)
        if m_op:
            info["otherParameters"] = " ".join(m_op.group(1).split())
        m_ip = re.search(r"instParameters\s+\(([^)]*)\)", body)
        if m_ip:
            info["instParameters"] = " ".join(m_ip.group(1).split())
        m_pm = re.search(r"propMapping\s+(\(nil[^)]*\)|nil)", body)
        if m_pm:
            raw_pm = m_pm.group(1)
            info["propMapping"] = "" if raw_pm == "nil" else raw_pm.strip("()").strip()
        sim_info[sim_name] = info

    m_lbl = re.search(r'paramLabelSet="([^"]*)"', text)
    return dict(
        cell=cell,
        params=params,
        sim_info=sim_info,
        param_label_set=m_lbl.group(1) if m_lbl else "",
    )


def parse_oa_pdk(oa_dir: Path) -> dict:
    """Parse an entire OpenPDK Cadence OA kit directory into a structured model."""
    oa_dir = Path(oa_dir).resolve()
    lib = _parse_cds_lib(oa_dir)
    tech = _parse_techfile(oa_dir)
    layermap = _parse_mapfile(oa_dir)
    drf_path = oa_dir / "display.drf"
    check(drf_path.is_file(), f"missing display.drf in {oa_dir}")
    callbacks = _parse_callbacks_skill(oa_dir)

    pcell_dir = oa_dir / "skill" / "pcell"
    cdf_dir = oa_dir / "skill" / "cdf"
    check(pcell_dir.is_dir() and cdf_dir.is_dir(), f"missing skill/pcell or skill/cdf in {oa_dir}")

    pcells = {}
    for il in sorted(pcell_dir.glob("*.il")):
        pc = _parse_pcell_skill(il, tech["layer_by_num"])
        pcells[pc["cell"]] = pc

    cdfs = {}
    for il in sorted(cdf_dir.glob("*.il")):
        c = _parse_cdf_skill(il)
        cdfs[c["cell"]] = c

    check(set(pcells) == set(cdfs) and pcells, f"PCell/CDF device mismatch in {oa_dir}")

    models_dir = oa_dir / "models" / "spectre"
    check(models_dir.is_dir(), f"missing models/spectre in {oa_dir}")
    spectre_files = {p.name: p.read_text(encoding="utf-8") for p in sorted(models_dir.iterdir()) if p.is_file()}
    check("toplevel.scs" in spectre_files, f"missing models/spectre/toplevel.scs in {oa_dir}")

    calibre_drc = oa_dir / "Calibre" / "drc" / f"{lib}.drc"
    calibre_lvs = oa_dir / "Calibre" / "lvs" / f"{lib}.lvs"
    calibre_pex = oa_dir / "Calibre" / "rcx" / f"{lib}.pex"
    calibre_cdl = oa_dir / "Calibre" / "lvs" / "devices.cdl"
    check(calibre_drc.is_file(), f"missing {calibre_drc}")
    check(calibre_lvs.is_file(), f"missing {calibre_lvs}")

    return dict(
        oa_dir=oa_dir,
        lib=lib,
        tech=tech,
        layermap=layermap,
        drf_text=drf_path.read_text(encoding="utf-8"),
        callbacks=callbacks,
        pcells=pcells,
        cdfs=cdfs,
        spectre_files=spectre_files,
        calibre_drc=calibre_drc.read_text(encoding="utf-8"),
        calibre_lvs=calibre_lvs.read_text(encoding="utf-8"),
        calibre_pex=calibre_pex.read_text(encoding="utf-8") if calibre_pex.is_file() else "",
        calibre_cdl=calibre_cdl.read_text(encoding="utf-8") if calibre_cdl.is_file() else "",
    )


# ---------------------------------------------------------------------------
# 2. Aether ePDK emitters (techfile, mapfile, PCM Python PCells, Tcl, CDF,
#    HSPICE/Spectre models, Argus DRC/LVS, categories, emyLibInit.tcl)
# ---------------------------------------------------------------------------


def _render_aether_techfile(parsed: dict) -> str:
    t = parsed["tech"]
    lines = [
        "; Aether Technology File (converted from OpenPDK Cadence OA techfile)",
        "controls(",
        " viewTypeUnits(",
        f"  ( maskLayout      micron {t['dbu']} )",
        "  ( schematic       inch   160 )",
        "  ( schematicSymbol inch   160 )",
        "  ( netlist         inch   160 )",
        " )",
        " mfgGridResolution(",
        f"  ( {_fmt_num(t['grid_um'])} )",
        " )",
        ")",
        "layerDefinitions(",
        " techLayers(",
    ]
    for name, num, abbr in t["layers"]:
        lines.append(f"  ( {name} {num} {abbr} )")
    lines.append(" )")
    lines.append(" techLayerPurposePriorities(")
    for lay, purp in t["lpps"]:
        lines.append(f"  ( {lay} {purp} )")
    lines.append(" )")
    lines.append(" techDisplays(")
    for row in t["displays"]:
        lines.append("  ( " + " ".join(row) + " )")
    lines.append(" )")
    lines.append(")")

    # layerRules
    lines.append("layerRules(")
    lines.append(" functions(")
    for lay, fn, maskno in t["functions"]:
        lines.append(f'  ( {lay} "{fn}" {maskno} )')
    lines.append(" )")
    lines.append(" routingDirections(")
    for lay, d in t["routing_dirs"]:
        lines.append(f'  ( {lay} "{d}" )')
    lines.append(" )")
    label_layers = [lay for lay, purp in t["lpps"] if purp == "label"]
    if label_layers:
        lines.append(" labelLayer(")
        for lay in label_layers:
            lines.append(f"  ( ( {lay} drawing ) ( {lay} label ) )")
        lines.append(" )")
    lines.append(")")

    # viaDefs
    lines.append("viaDefs(")
    lines.append(" standardViaDefs(")
    for v in t["vias"]:
        extra = ""
        for imp_lay, ix, iy in v["implants"]:
            extra += f" {imp_lay} ( {_fmt_num(ix)} {_fmt_num(iy)} )"
        lines.append(
            f"  ( {v['name']} {v['layer1']} {v['layer2']} "
            f"( {v['cut']} {_fmt_num(v['cw'])} {_fmt_num(v['ch'])} {_fmt_num(v['res'])} ) "
            f"( {v['rows']} {v['cols']} ( {_fmt_num(v['sx'])} {_fmt_num(v['sy'])} ) ) "
            f"( {_fmt_num(v['enc1'][0])} {_fmt_num(v['enc1'][1])} ) "
            f"( {_fmt_num(v['enc2'][0])} {_fmt_num(v['enc2'][1])} ) "
            f"( {_fmt_num(v['off1'][0])} {_fmt_num(v['off1'][1])} ) "
            f"( {_fmt_num(v['off2'][0])} {_fmt_num(v['off2'][1])} ) "
            f"( {_fmt_num(v['orig'][0])} {_fmt_num(v['orig'][1])} ){extra} )"
        )
    lines.append(" )")
    lines.append(")")

    # constraintGroups (foundry + Empyrean HESDefaultSetup / LEFDefaultRouteSpec)
    vl = " ".join(t["valid_layers"])
    vv = " ".join(t["valid_vias"])
    lines.append("constraintGroups(")
    lines.append(' ( "foundry" nil')
    lines.append("  spacings(")
    for kind, lay, val in t["spacings"]:
        lines.append(f'   ( {kind} "{lay}" {_fmt_num(val)} )')
    lines.append("  )")
    lines.append(" )")
    for cg_name in ("HESDefaultSetup", "HESDefaultExtractorSetup", "VLMDefaultSetup", "LEFDefaultRouteSpec"):
        lines.append(f' ( "{cg_name}" nil')
        lines.append("  interconnect(")
        lines.append(f"   ( validLayers ( {vl} ) )")
        lines.append(f"   ( validVias ( {vv} ) )")
        lines.append("  )")
        lines.append(" )")
    lines.append(")")

    # devices: gateRule + Empyrean guardRing (converted from Cadence multipartPathTemplates)
    lines.append("devices(")
    layer_names = {x[0] for x in t["layers"]}
    if {"PO", "OD"} <= layer_names:
        lines.append(" gateRule(")
        lines.append("  ( ( PO drawing ) ( OD drawing ) )")
        lines.append(" )")
    if t["guardrings"]:
        lines.append(" guardRing(")
        for gr in t["guardrings"]:
            ct_l, ct_p = gr["ct_layer"]
            bd_l, bd_p = gr["body_layer"]
            mt_l, mt_p = gr["metal_layer"]
            imp_clause = ""
            if gr["imp_layer"] is not None:
                il, ip = gr["imp_layer"]
                imp_clause = f" ( ( {il} {ip} ) nil nil {_fmt_num(gr['imp_enc'])} )"
            well_clause = ""
            if gr["well_layer"] is not None:
                wl, wp = gr["well_layer"]
                well_clause = f" ( ( {wl} {wp} ) nil nil {_fmt_num(gr['well_enc'])} )"
            lines.extend(
                [
                    f"  ( {gr['name']}",
                    f"   ( ( {ct_l} {ct_p} ) t ( {_fmt_num(gr['ct_w'])} {_fmt_num(gr['ct_h'])} ) ( {_fmt_num(gr['ct_s'])} {_fmt_num(gr['ct_s'])} ) )",
                    f"   ( ( {bd_l} {bd_p} ) nil ( {_fmt_num(gr['body_enc'])} {_fmt_num(gr['body_enc'])} ){imp_clause} )",
                    f"   ( ( {mt_l} {mt_p} ) t ( {_fmt_num(gr['metal_enc'])} {_fmt_num(gr['metal_enc'])} ){well_clause} )",
                    "  )",
                ]
            )
        lines.append(" )")
    lines.append(")")
    return "\n".join(lines) + "\n"


def _render_layermap(rows: list[tuple[str, str, int, int]]) -> str:
    return "\n".join(f"{lay}\t{purp}\t{g}\t{d}" for lay, purp, g, d in rows) + "\n"


def _render_pcm_common(grid: float) -> str:
    return f'''"""Shared numeric parsing, grid snapping, and pin helpers for Empyrean PCM PCells."""
import math
import re

GRID_UM = {_fmt_num(grid)}
_SI_TO_UM = {{
    "a": 1e-12,
    "f": 1e-9,
    "p": 1e-6,
    "n": 1e-3,
    "u": 1.0,
    "m": 1e3,
}}
_NUM_RE = re.compile(
    r"^[+-]?(?:\\d+(?:\\.\\d*)?|\\.\\d+)(?:[eE][+-]?\\d+)?([afpnum])?$"
)


def snap(value, grid=GRID_UM):
    q = float(value) / grid
    n = math.floor(abs(q) + 0.5 + 1e-9)
    return round((n if q >= 0 else -n) * grid, 9)


def parse_um(value):
    if isinstance(value, bool):
        raise ValueError(f"Invalid numeric value: {{value!r}}")
    if isinstance(value, (int, float)):
        v = float(value)
        if not math.isfinite(v):
            raise ValueError(f"Invalid numeric value: {{value!r}}")
        return v * 1e6 if 0 < abs(v) < 1e-2 else v
    s = str(value).strip()
    m = _NUM_RE.match(s)
    if not m:
        raise ValueError(f"Invalid numeric value: {{value!r}}")
    suf = m.group(1)
    if suf is not None:
        v = float(s[:-1]) * _SI_TO_UM[suf]
    else:
        v = float(s)
        if ("e" in s or "E" in s) and 0 < abs(v) < 1e-2:
            v *= 1e6
    if not math.isfinite(v):
        raise ValueError(f"Invalid numeric value: {{value!r}}")
    return v


def parse_int(value):
    s = str(value).strip()
    return int(round(float(s)))


def emit_to_design(design, rects, pins):
    """Draw geometry rectangles and attach OA terminals/pins in a PCM pcDesign."""
    from pcPythonSOS import Box, pcTerm

    pin_objs = {{}}
    for pname in pins:
        net = design.findNet(pname)
        if net is None or not net.isValid():
            net = design.createNet(pname)
        term = design.findTerm(pname)
        if term is None or not term.isValid():
            term = net.createTerm(pname, pcTerm.InputOutput)
        pin = term.findPin(pname)
        if pin is None or not pin.isValid():
            pin = term.createPin(pname)
        pin_objs[pname] = pin

    pin_lookup = {{}}
    for pname, prects in pins.items():
        for r in prects:
            pin_lookup[r] = pname

    for r in rects:
        layer, x1, y1, x2, y2 = r
        fig = design.createRect(layer, "drawing", Box(x1, y1, x2, y2))
        pname = pin_lookup.get(r)
        if pname is not None:
            pin_objs[pname].addShape(fig)
'''


def _render_pcm_device(pc: dict) -> str:
    cell = pc["cell"]
    kind = pc["kind"]
    if kind == "mos":
        def_w = dict(pc["params"]).get("w", "1u")
        def_l = dict(pc["params"]).get("l", "0.2u")
        def_nf = dict(pc["params"]).get("nf", "1")
        enc_repr = repr(
            [(e["layer"], round(e["enc"], 9), e["pin"]) for e in pc["enclosures"]]
        )
        return f'''"""Empyrean PCM Python PCell for {cell} (converted from Cadence OA SKILL PCell)."""
import math
try:
    from .common import emit_to_design, parse_int, parse_um, snap
except ImportError:
    from common import emit_to_design, parse_int, parse_um, snap

GRID = {_fmt_num(pc["grid"])}
PO_W = {_fmt_num(pc["po_w"])}
MIN_WF = {_fmt_num(pc["min_wf"])}
SD_END = {_fmt_num(pc["sd_end"])}
SD_MID = {_fmt_num(pc["sd_mid"])}
PO_EXT_OD = {_fmt_num(pc["po_ext_od"])}
OD_ENC_CT = {_fmt_num(pc["od_enc_ct"])}
CT_S = {_fmt_num(pc["ct_s"])}
CT_PITCH = {_fmt_num(pc["ct_pitch"])}
CT_W = {_fmt_num(pc["ct_w"])}
M1_ENC_CT = {_fmt_num(pc["m1_enc_ct"])}
CT_END_CENTER = {_fmt_num(pc["ct_end_center"])}
HALF_BAR = {_fmt_num(pc["half_bar"])}
HALF_CT = {_fmt_num(pc["half_ct"])}
OD_LAYER = {pc["od_layer"]!r}
PO_LAYER = {pc["po_layer"]!r}
CT_LAYER = {pc["ct_layer"]!r}
M1_LAYER = {pc["m1_layer"]!r}
ENCLOSURES = {enc_repr}


def compute_geometry(w={def_w!r}, l={def_l!r}, nf={def_nf!r}):
    wv = snap(parse_um(w), GRID)
    lv = snap(parse_um(l), GRID)
    nfv = parse_int(nf)
    if nfv < 1 or lv < PO_W - 1e-9:
        raise ValueError(f"MOS invalid l={{l!r}} nf={{nf!r}}")
    wf = snap(wv / nfv, GRID)
    if wf < MIN_WF - 1e-9:
        raise ValueError(f"MOS finger width {{wf:g}} < {{MIN_WF:g}} um")
    od_len = round(2.0 * SD_END + nfv * lv + (nfv - 1) * SD_MID, 9)
    rects = [(OD_LAYER, 0.0, 0.0, od_len, wf)]
    pins = {{"G": [], "S": [], "D": []}}

    for i in range(nfv):
        gx = round(SD_END + i * (lv + SD_MID), 9)
        r = (PO_LAYER, gx, round(-PO_EXT_OD, 9), round(gx + lv, 9), round(wf + PO_EXT_OD, 9))
        rects.append(r)
        pins["G"].append(r)

    nct = max(1, int(math.floor((wf - 2.0 * OD_ENC_CT + CT_S + 1e-9) / CT_PITCH)))
    span = round(CT_W + (nct - 1) * CT_PITCH, 9)
    y0 = snap((wf - span) / 2.0, GRID)
    if y0 < OD_ENC_CT - 1e-9:
        y0 = OD_ENC_CT
    y_lo = round(y0 - M1_ENC_CT, 9)
    y_hi = round(y0 + span + M1_ENC_CT, 9)

    for i in range(nfv + 1):
        if i == 0:
            xc = CT_END_CENTER
        elif i == nfv:
            xc = round(od_len - CT_END_CENTER, 9)
        else:
            xc = round(SD_END + i * lv + (i - 1) * SD_MID + SD_MID / 2.0, 9)
        bar = (M1_LAYER, round(xc - HALF_BAR, 9), y_lo, round(xc + HALF_BAR, 9), y_hi)
        rects.append(bar)
        pins["S" if i % 2 == 0 else "D"].append(bar)
        for j in range(nct):
            yc = round(y0 + j * CT_PITCH, 9)
            rects.append(
                (CT_LAYER, round(xc - HALF_CT, 9), yc, round(xc + HALF_CT, 9), round(yc + CT_W, 9))
            )

    for layer, enc, pin_name in ENCLOSURES:
        r = (layer, round(-enc, 9), round(-enc, 9), round(od_len + enc, 9), round(wf + enc, 9))
        rects.append(r)
        if pin_name:
            pins[pin_name] = [r]

    return rects, pins


class {cell}(object):
    paramTable = [
        ["w", "String", {def_w!r}, "Total Width"],
        ["l", "String", {def_l!r}, "Length"],
        ["nf", "String", {def_nf!r}, "Fingers"],
    ]

    def pcellEval(self, design):
        rects, pins = compute_geometry(
            design.getParam("w"),
            design.getParam("l"),
            design.getParam("nf"),
        )
        emit_to_design(design, rects, pins)
'''

    if kind == "res":
        def_w = dict(pc["params"]).get("w", "1u")
        def_l = dict(pc["params"]).get("l", "4u")
        return f'''"""Empyrean PCM Python PCell for {cell} (converted from Cadence OA SKILL PCell)."""
import math
try:
    from .common import emit_to_design, parse_um, snap
except ImportError:
    from common import emit_to_design, parse_um, snap

GRID = {_fmt_num(pc["grid"])}
MIN_RES_W = {_fmt_num(pc["min_res_w"])}
RES_W = {_fmt_num(pc["res_w"])}
RES_HEAD = {_fmt_num(pc["res_head"])}
PO_ENC_CT = {_fmt_num(pc["po_enc_ct"])}
CT_S = {_fmt_num(pc["ct_s"])}
CT_PITCH = {_fmt_num(pc["ct_pitch"])}
CT_W = {_fmt_num(pc["ct_w"])}
M1_ENC_CT = {_fmt_num(pc["m1_enc_ct"])}
RES_CT_OFF = {_fmt_num(pc["res_ct_off"])}
HALF_BAR = {_fmt_num(pc["half_bar"])}
HALF_CT = {_fmt_num(pc["half_ct"])}
PO_LAYER = {pc["po_layer"]!r}
MARKER_LAYER = {pc["marker_layer"]!r}
CT_LAYER = {pc["ct_layer"]!r}
M1_LAYER = {pc["m1_layer"]!r}


def compute_geometry(w={def_w!r}, l={def_l!r}):
    wv = snap(parse_um(w), GRID)
    lv = snap(parse_um(l), GRID)
    if wv < MIN_RES_W - 1e-9 or lv < RES_W - 1e-9:
        raise ValueError(f"rpoly invalid w={{w!r}} l={{l!r}}")
    res_pad = round(math.ceil(max(0.0, (RES_W - wv) / 2.0) / GRID - 1e-9) * GRID, 9)
    rects = [
        (PO_LAYER, round(-RES_HEAD, 9), 0.0, round(lv + RES_HEAD, 9), wv),
        (MARKER_LAYER, 0.0, round(-res_pad, 9), lv, round(wv + res_pad, 9)),
    ]
    nct = max(1, int(math.floor((wv - 2.0 * PO_ENC_CT + CT_S + 1e-9) / CT_PITCH)))
    span = round(CT_W + (nct - 1) * CT_PITCH, 9)
    y0 = snap((wv - span) / 2.0, GRID)
    if y0 < PO_ENC_CT - 1e-9:
        y0 = PO_ENC_CT
    y_lo = round(min(0.0, y0 - M1_ENC_CT), 9)
    y_hi = round(max(wv, y0 + span + M1_ENC_CT), 9)
    pins = {{}}
    for pname, xc in (("A", round(-RES_CT_OFF, 9)), ("B", round(lv + RES_CT_OFF, 9))):
        bar = (M1_LAYER, round(xc - HALF_BAR, 9), y_lo, round(xc + HALF_BAR, 9), y_hi)
        rects.append(bar)
        pins[pname] = [bar]
        for j in range(nct):
            yc = round(y0 + j * CT_PITCH, 9)
            rects.append(
                (CT_LAYER, round(xc - HALF_CT, 9), yc, round(xc + HALF_CT, 9), round(yc + CT_W, 9))
            )
    return rects, pins


class {cell}(object):
    paramTable = [
        ["w", "String", {def_w!r}, "Width"],
        ["l", "String", {def_l!r}, "Length"],
    ]

    def pcellEval(self, design):
        rects, pins = compute_geometry(
            design.getParam("w"),
            design.getParam("l"),
        )
        emit_to_design(design, rects, pins)
'''

    if kind == "mom":
        pdict = dict(pc["params"])
        def_l = pdict.get("l", "4")
        def_m = pdict.get("m", "4")
        def_b = pdict.get("botLayer", "2")
        def_t = pdict.get("topLayer", "2")
        via_map = {
            v["idx"]: (v["layer"], round(v["vw"], 9), round(v["vs"], 9), round(v["vpitch"], 9), round(v["venc"], 9), round(v["vy_off"], 9))
            for v in pc["vias"]
        }
        return f'''"""Empyrean PCM Python PCell for {cell} (converted from Cadence OA SKILL PCell)."""
import math
try:
    from .common import emit_to_design, parse_int, parse_um, snap
except ImportError:
    from common import emit_to_design, parse_int, parse_um, snap

GRID = {_fmt_num(pc["grid"])}
FW = {_fmt_num(pc["fw"])}
PITCH = {_fmt_num(pc["pitch"])}
METALS = {pc["metals"]!r}
MARKER_LAYER = {pc["marker_layer"]!r}
VIAS = {via_map!r}


def compute_geometry(l={def_l!r}, m={def_m!r}, botLayer={def_b!r}, topLayer={def_t!r}):
    lv = snap(parse_um(l), GRID)
    mv = parse_int(m)
    bv = parse_int(botLayer)
    tv = parse_int(topLayer)
    if mv < 2 or lv <= FW + 1e-9 or bv < 1 or bv > tv or tv > len(METALS):
        raise ValueError(
            f"MOM invalid dimensions l={{l!r}} m={{m!r}} bot={{botLayer!r}} top={{topLayer!r}}"
        )
    span = round(PITCH * mv - FW, 9)
    top_y = round(lv + 3.0 * FW, 9)
    bus_b_lo = round(lv + PITCH, 9)
    rects = []
    pins = {{"A": [], "B": []}}
    for ml in range(bv, tv + 1):
        mname = METALS[ml - 1]
        bus_a = (mname, 0.0, 0.0, span, FW)
        bus_b = (mname, 0.0, bus_b_lo, span, top_y)
        rects.append(bus_a)
        rects.append(bus_b)
        if ml == bv:
            pins["A"].append(bus_a)
            pins["B"].append(bus_b)
        for i in range(mv):
            x = round(PITCH * i, 9)
            y = FW if i % 2 == 0 else PITCH
            rects.append((mname, x, y, round(x + FW, 9), round(y + lv, 9)))
        if ml < tv and ml in VIAS:
            vlayer, vw, vs, vpitch, venc, vy_off = VIAS[ml]
            nv = max(1, int(math.floor((span - 2.0 * venc + vs + 1e-9) / vpitch)))
            vspan = round(vw + (nv - 1) * vpitch, 9)
            vx0 = snap((span - vspan) / 2.0, GRID)
            if vx0 < venc - 1e-9:
                vx0 = venc
            for ybase in (0.0, bus_b_lo):
                vy1 = round(ybase + vy_off, 9)
                vy2 = round(vy1 + vw, 9)
                for j in range(nv):
                    vx1 = round(vx0 + j * vpitch, 9)
                    rects.append((vlayer, vx1, vy1, round(vx1 + vw, 9), vy2))
    rects.append((MARKER_LAYER, 0.0, 0.0, span, top_y))
    return rects, pins


class {cell}(object):
    paramTable = [
        ["l", "String", {def_l!r}, "Finger length (um)"],
        ["m", "String", {def_m!r}, "Finger count"],
        ["botLayer", "String", {def_b!r}, "Bottom Metal (1-4)"],
        ["topLayer", "String", {def_t!r}, "Top Metal (1-4)"],
    ]

    def pcellEval(self, design):
        rects, pins = compute_geometry(
            design.getParam("l"),
            design.getParam("m"),
            design.getParam("botLayer"),
            design.getParam("topLayer"),
        )
        emit_to_design(design, rects, pins)
'''

    if kind == "bjt":
        pdict = dict(pc["params"])
        def_we = pdict.get("we", "2u")
        def_le = pdict.get("le", "2u")
        return f'''"""Empyrean PCM Python PCell for {cell} (converted from Cadence OA SKILL PCell)."""
import math
try:
    from .common import emit_to_design, parse_um, snap
except ImportError:
    from common import emit_to_design, parse_um, snap

POLARITY = {pc["polarity"]!r}
GRID = {_fmt_num(pc["grid"])}
MIN_E = {_fmt_num(pc["min_e"])}
RING_W = {_fmt_num(pc["ring_w"])}
B_OUT = {_fmt_num(pc["b_out"])}
C_OUT = {_fmt_num(pc["c_out"])}
MK_OUT = {_fmt_num(pc["mk_out"])}
OD_ENC_CT = {_fmt_num(pc["od_enc_ct"])}
CT_S = {_fmt_num(pc["ct_s"])}
CT_PITCH = {_fmt_num(pc["ct_pitch"])}
CT_W = {_fmt_num(pc["ct_w"])}
EM_M1_ENC = {_fmt_num(pc["em_m1_enc"])}
E_ENC = {_fmt_num(pc["e_enc"])}
B_ENC = {_fmt_num(pc["b_enc"])}
B_IMP_W = {_fmt_num(pc["b_imp_w"])}
C_ENC = {_fmt_num(pc["c_enc"])}
C_IMP_W = {_fmt_num(pc["c_imp_w"])}
NW_OUT = {_fmt_num(pc["nw_out"])}
NW_RW = {_fmt_num(pc["nw_rw"])}
DNW_OUT = {_fmt_num(pc["dnw_out"])}
OD_LAYER = {pc["od_layer"]!r}
CT_LAYER = {pc["ct_layer"]!r}
M1_LAYER = {pc["m1_layer"]!r}
E_IMP_LAYER = {pc["e_imp_layer"]!r}
B_IMP_LAYER = {pc["b_imp_layer"]!r}
C_IMP_LAYER = {pc["c_imp_layer"]!r}
NW_LAYER = {pc["nw_layer"]!r}
DNW_LAYER = {pc["dnw_layer"]!r}
MARKER_LAYER = {pc["marker_layer"]!r}


def _ring_rects(layer, x0, y0, x1, y1, w):
    return [
        (layer, round(x0, 9), round(y0, 9), round(x1, 9), round(y0 + w, 9)),
        (layer, round(x0, 9), round(y1 - w, 9), round(x1, 9), round(y1, 9)),
        (layer, round(x0, 9), round(y0 + w, 9), round(x0 + w, 9), round(y1 - w, 9)),
        (layer, round(x1 - w, 9), round(y0 + w, 9), round(x1, 9), round(y1 - w, 9)),
    ]


def _contact_array(span, size, spacing, enc):
    pitch = size + spacing
    count = max(1, int(math.floor((span - 2.0 * enc + spacing + 1e-9) / pitch)))
    total = size + (count - 1) * pitch
    start = snap((span - total) / 2.0, GRID)
    if start < enc - 1e-9:
        start = snap(enc, GRID)
    return [(round(start + i * pitch, 9), round(start + i * pitch + size, 9)) for i in range(count)]


def _ring_contacts(x0, y0, x1, y1):
    half_ct = CT_W / 2.0
    half_r = RING_W / 2.0
    xs = _contact_array(round(x1 - x0, 9), CT_W, CT_S, OD_ENC_CT)
    y_bot = round(y0 + half_r, 9)
    y_top = round(y1 - half_r, 9)
    out = []
    for cx1, cx2 in xs:
        rx1, rx2 = round(x0 + cx1, 9), round(x0 + cx2, 9)
        out.append((CT_LAYER, rx1, round(y_bot - half_ct, 9), rx2, round(y_bot + half_ct, 9)))
        out.append((CT_LAYER, rx1, round(y_top - half_ct, 9), rx2, round(y_top + half_ct, 9)))
    y_lo = round(y_bot + half_ct + CT_S, 9)
    y_hi = round(y_top - half_ct - CT_S, 9)
    vspan = round(y_hi - y_lo, 9)
    if vspan >= CT_W - 1e-9:
        ys = _contact_array(vspan, CT_W, CT_S, 0.0)
        xl = round(x0 + half_r, 9)
        xr = round(x1 - half_r, 9)
        for cy1, cy2 in ys:
            ry1, ry2 = round(y_lo + cy1, 9), round(y_lo + cy2, 9)
            out.append((CT_LAYER, round(xl - half_ct, 9), ry1, round(xl + half_ct, 9), ry2))
            out.append((CT_LAYER, round(xr - half_ct, 9), ry1, round(xr + half_ct, 9), ry2))
    return out


def compute_geometry(we={def_we!r}, le={def_le!r}):
    wev = snap(parse_um(we), GRID)
    lev = snap(parse_um(le), GRID)
    if wev < MIN_E - 1e-9 or lev < MIN_E - 1e-9:
        raise ValueError(f"BJT invalid we={{we!r}} le={{le!r}} (min={{MIN_E:g}} um)")
    rects = [(OD_LAYER, 0.0, 0.0, wev, lev)]
    pins = {{"C": [], "B": [], "E": []}}

    exs = _contact_array(wev, CT_W, CT_S, OD_ENC_CT)
    eys = _contact_array(lev, CT_W, CT_S, OD_ENC_CT)
    for x1, x2 in exs:
        for y1, y2 in eys:
            rects.append((CT_LAYER, x1, y1, x2, y2))
    em_m1 = (
        M1_LAYER,
        round(exs[0][0] - EM_M1_ENC, 9),
        round(eys[0][0] - EM_M1_ENC, 9),
        round(exs[-1][1] + EM_M1_ENC, 9),
        round(eys[-1][1] + EM_M1_ENC, 9),
    )
    rects.append(em_m1)
    pins["E"].append(em_m1)
    rects.append((E_IMP_LAYER, round(-E_ENC, 9), round(-E_ENC, 9), round(wev + E_ENC, 9), round(lev + E_ENC, 9)))

    for pname, ro, imp_l, imp_e, imp_w in (
        ("B", B_OUT, B_IMP_LAYER, B_ENC, B_IMP_W),
        ("C", C_OUT, C_IMP_LAYER, C_ENC, C_IMP_W),
    ):
        rx0, ry0 = round(-ro, 9), round(-ro, 9)
        rx1, ry1 = round(wev + ro, 9), round(lev + ro, 9)
        rects.extend(_ring_rects(OD_LAYER, rx0, ry0, rx1, ry1, RING_W))
        m1s = _ring_rects(M1_LAYER, rx0, ry0, rx1, ry1, RING_W)
        rects.extend(m1s)
        pins[pname].extend(m1s)
        rects.extend(_ring_contacts(rx0, ry0, rx1, ry1))
        rects.extend(
            _ring_rects(
                imp_l,
                round(rx0 - imp_e, 9),
                round(ry0 - imp_e, 9),
                round(rx1 + imp_e, 9),
                round(ry1 + imp_e, 9),
                imp_w,
            )
        )

    if POLARITY == "pnp":
        rects.append((NW_LAYER, round(-NW_OUT, 9), round(-NW_OUT, 9), round(wev + NW_OUT, 9), round(lev + NW_OUT, 9)))
    else:
        rects.extend(
            _ring_rects(
                NW_LAYER,
                round(-NW_OUT, 9),
                round(-NW_OUT, 9),
                round(wev + NW_OUT, 9),
                round(lev + NW_OUT, 9),
                NW_RW,
            )
        )
        rects.append((DNW_LAYER, round(-DNW_OUT, 9), round(-DNW_OUT, 9), round(wev + DNW_OUT, 9), round(lev + DNW_OUT, 9)))
    rects.append((MARKER_LAYER, round(-MK_OUT, 9), round(-MK_OUT, 9), round(wev + MK_OUT, 9), round(lev + MK_OUT, 9)))
    return rects, pins


class {cell}(object):
    paramTable = [
        ["we", "String", {def_we!r}, "Emitter Width"],
        ["le", "String", {def_le!r}, "Emitter Length"],
    ]

    def pcellEval(self, design):
        rects, pins = compute_geometry(
            design.getParam("we"),
            design.getParam("le"),
        )
        emit_to_design(design, rects, pins)
'''

    raise ValueError(f"unsupported PCell kind {kind}")


def _render_pcm_init(cells: list[str]) -> str:
    lines = ['"""Empyrean PCM PCell package registry."""', "from pcPythonSOS import pcDesign"]
    for c in cells:
        lines.append(f"from {c} import {c}")
    lines.append("")
    lines.append("def createPCMPcells(libName):")
    for c in cells:
        lines.append(f"    pcDesign.createPythonPcell(libName, {c!r}, {c})")
    return "\n".join(lines) + "\n"


def _render_tcl_callbacks(parsed: dict) -> str:
    cb = parsed["callbacks"]
    return f"""##########################################################################
# OpenPDK Empyrean Aether Tcl CDF Callbacks (converted from skill/callbacks.il)
##########################################################################

proc opdkParseUm {{val}} {{
    set s [string trim $val]
    if {{$s eq ""}} {{
        return 0.0
    }}
    if {{[regexp {{^([+-]?(?:[0-9]+(?:\\.[0-9]*)?|\\.[0-9]+)(?:[eE][+-]?[0-9]+)?)([afpnum])?$}} $s -> num suf]}} {{
        set v [expr {{double($num)}}]
        if {{$suf ne ""}} {{
            switch -- $suf {{
                a {{ return [expr {{$v * 1.0e-12}}] }}
                f {{ return [expr {{$v * 1.0e-9}}] }}
                p {{ return [expr {{$v * 1.0e-6}}] }}
                n {{ return [expr {{$v * 1.0e-3}}] }}
                u {{ return $v }}
                m {{ return [expr {{$v * 1.0e3}}] }}
            }}
        }}
        if {{[string match "*e*" [string tolower $s]] && abs($v) < 1.0e-2 && $v != 0.0}} {{
            return [expr {{$v * 1.0e6}}]
        }}
        return $v
    }}
    set sci [iPDK_engToSci $s]
    set v [expr {{double($sci)}}]
    if {{abs($v) < 1.0e-2 && $v != 0.0}} {{
        return [expr {{$v * 1.0e6}}]
    }}
    return $v
}}

proc opdkSnapGrid {{um}} {{
    set g {_fmt_num(cb["grid"])}
    set q [expr {{double($um) / $g}}]
    if {{$q >= 0.0}} {{
        set n [expr {{int(floor($q + 0.5 + 1.0e-9))}}]
    }} else {{
        set n [expr {{-int(floor(-$q + 0.5 + 1.0e-9))}}]
    }}
    return [expr {{$n * $g}}]
}}

proc opdkFmtUm {{um}} {{
    set v [opdkSnapGrid $um]
    return [format "%.9gu" $v]
}}

proc opdkParseInt {{val defaultVal}} {{
    set s [string trim $val]
    if {{[catch {{ set v [expr {{int(round(double([iPDK_engToSci $s])))}}] }}]}} {{
        return $defaultVal
    }}
    return $v
}}

proc opdkMosCB {{changed}} {{
    set inst [iPDK_getCurrentInst]
    if {{$inst eq "" || $inst eq "0"}} {{ return 1 }}
    set ch [string trimleft $changed "'"]
    set nf [opdkParseInt [iPDK_getParamValue nf $inst] 1]
    if {{$nf < 1}} {{ set nf 1 }}
    set mv [opdkParseInt [iPDK_getParamValue m $inst] 1]
    if {{$mv < 1}} {{ set mv 1 }}
    set l [opdkSnapGrid [opdkParseUm [iPDK_getParamValue l $inst]]]
    if {{$l < {_fmt_num(cb["mos_min_l"])}}} {{ set l {_fmt_num(cb["mos_min_l"])} }}
    set minWf {_fmt_num(cb["mos_min_wf"])}
    if {{$ch eq "wf"}} {{
        set wf [opdkSnapGrid [opdkParseUm [iPDK_getParamValue wf $inst]]]
        if {{$wf < $minWf}} {{ set wf $minWf }}
        set w [opdkSnapGrid [expr {{$wf * $nf}}]]
    }} else {{
        set w [opdkSnapGrid [opdkParseUm [iPDK_getParamValue w $inst]]]
        if {{$w < [expr {{$minWf * $nf}}]}} {{ set w [expr {{$minWf * $nf}}] }}
        set wf [opdkSnapGrid [expr {{$w / double($nf)}}]]
        if {{$wf < $minWf}} {{ set wf $minWf }}
        set w [opdkSnapGrid [expr {{$wf * $nf}}]]
    }}
    iPDK_setParamValue w [opdkFmtUm $w] $inst 0
    iPDK_setParamValue wf [opdkFmtUm $wf] $inst 0
    iPDK_setParamValue l [opdkFmtUm $l] $inst 0
    iPDK_setParamValue nf [format "%d" $nf] $inst 0
    iPDK_setParamValue m [format "%d" $mv] $inst 0
    return 1
}}

proc opdkResCB {{changed}} {{
    set inst [iPDK_getCurrentInst]
    if {{$inst eq "" || $inst eq "0"}} {{ return 1 }}
    set w [opdkSnapGrid [opdkParseUm [iPDK_getParamValue w $inst]]]
    if {{$w < {_fmt_num(cb["res_min_w"])}}} {{ set w {_fmt_num(cb["res_min_w"])} }}
    set l [opdkSnapGrid [opdkParseUm [iPDK_getParamValue l $inst]]]
    if {{$l < {_fmt_num(cb["res_min_l"])}}} {{ set l {_fmt_num(cb["res_min_l"])} }}
    set mv [opdkParseInt [iPDK_getParamValue m $inst] 1]
    if {{$mv < 1}} {{ set mv 1 }}
    iPDK_setParamValue w [opdkFmtUm $w] $inst 0
    iPDK_setParamValue l [opdkFmtUm $l] $inst 0
    iPDK_setParamValue m [format "%d" $mv] $inst 0
    return 1
}}

proc opdkMomCB {{changed}} {{
    set inst [iPDK_getCurrentInst]
    if {{$inst eq "" || $inst eq "0"}} {{ return 1 }}
    set lv [opdkSnapGrid [opdkParseUm [iPDK_getParamValue l $inst]]]
    if {{$lv < {_fmt_num(cb["mom_min_l"])}}} {{ set lv {_fmt_num(cb["mom_min_l"])} }}
    set mv [opdkParseInt [iPDK_getParamValue m $inst] 4]
    if {{$mv < 2}} {{ set mv 2 }}
    set bv [opdkParseInt [iPDK_getParamValue botLayer $inst] 2]
    if {{$bv < 1}} {{ set bv 1 }}
    if {{$bv > {cb["mom_max_m"]}}} {{ set bv {cb["mom_max_m"]} }}
    set tv [opdkParseInt [iPDK_getParamValue topLayer $inst] 2]
    if {{$tv < $bv}} {{ set tv $bv }}
    if {{$tv > {cb["mom_max_m"]}}} {{ set tv {cb["mom_max_m"]} }}
    set nl [expr {{$tv - $bv + 1}}]
    iPDK_setParamValue l [format "%.9g" $lv] $inst 0
    iPDK_setParamValue m [format "%d" $mv] $inst 0
    iPDK_setParamValue botLayer [format "%d" $bv] $inst 0
    iPDK_setParamValue topLayer [format "%d" $tv] $inst 0
    iPDK_setParamValue nlayer [format "%d" $nl] $inst 0
    return 1
}}
""" + (
        f"""
proc opdkBjtCB {{changed}} {{
    set inst [iPDK_getCurrentInst]
    if {{$inst eq "" || $inst eq "0"}} {{ return 1 }}
    set wev [opdkSnapGrid [opdkParseUm [iPDK_getParamValue we $inst]]]
    if {{$wev < {_fmt_num(cb["bjt_min_e"])}}} {{ set wev {_fmt_num(cb["bjt_min_e"])} }}
    set lev [opdkSnapGrid [opdkParseUm [iPDK_getParamValue le $inst]]]
    if {{$lev < {_fmt_num(cb["bjt_min_e"])}}} {{ set lev {_fmt_num(cb["bjt_min_e"])} }}
    set mv [opdkParseInt [iPDK_getParamValue m $inst] 1]
    if {{$mv < 1}} {{ set mv 1 }}
    set eav [expr {{$wev * $lev}}]
    set epv [expr {{2.0 * ($wev + $lev)}}]
    iPDK_setParamValue we [opdkFmtUm $wev] $inst 0
    iPDK_setParamValue le [opdkFmtUm $lev] $inst 0
    iPDK_setParamValue ea [format "%.9g" $eav] $inst 0
    iPDK_setParamValue ep [format "%.9g" $epv] $inst 0
    iPDK_setParamValue m [format "%d" $mv] $inst 0
    return 1
}}
"""
        if cb.get("bjt_min_e") is not None
        else ""
    )


def _cdf_esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


def _render_aether_cdf(cdf: dict, pc: dict) -> str:
    """Render 4-line Aether cdfLoad format with spectre, hspiceD, auCdl, auLvs, and ams simInfo."""
    # Line 1: parameter list (Aether cdfDump stores reverse creation order; cdfLoad accepts list order)
    p_entries = []
    for p in reversed(cdf["params"]):
        name = p["name"]
        ptype = p.get("type", "string")
        defv = p.get("defValue", "")
        prompt = p.get("prompt", name)
        editable = p.get("editable", "t")
        pan = "t" if p.get("parseAsNumber") in ("yes", "t", True) else "nil"
        pac = "t" if p.get("parseAsCEL") in ("yes", "t", True) else "nil"
        sd = "t" if p.get("storeDefault") in ("yes", "t", True) else "nil"
        cb = p.get("callback")
        cb_part = f' callback "{_cdf_esc(cb)}"' if cb else ""
        p_entries.append(
            f'(nil name "{_cdf_esc(name)}" paramType "{ptype}" defValue "{_cdf_esc(defv)}" '
            f'prompt "{_cdf_esc(prompt)}" choices nil parseAsNumber {pan} editable "{_cdf_esc(editable)}"'
            f'{cb_part} storeDefault {sd} parseAsCEL {pac})'
        )
    line1 = "(" + " ".join(p_entries) + ")"

    sp = cdf["sim_info"].get("spectre", {})
    cdl = cdf["sim_info"].get("auCdl", {})
    lvs = cdf["sim_info"].get("auLvs", cdl)
    kind = pc["kind"]

    # Build hspiceD and ams simInfo aligned with Spectre/ALPS models
    if kind == "mos":
        hsp_prefix = "M"
        hsp_comp = ""
        hsp_order = sp.get("termOrder", "D G S B")
        hsp_inst = sp.get("instParameters", "w l nf m")
        hsp_pm = sp.get("propMapping", "")
    elif kind == "res":
        hsp_prefix = "X"
        hsp_comp = ""
        hsp_order = sp.get("termOrder", "A B")
        hsp_inst = sp.get("instParameters", "w l m")
        hsp_pm = sp.get("propMapping", "")
    elif kind == "bjt":
        hsp_prefix = "X"
        hsp_comp = ""
        hsp_order = sp.get("termOrder", "C B E")
        hsp_inst = sp.get("instParameters", "we le m")
        hsp_pm = sp.get("propMapping", "")
    else:
        hsp_prefix = "X"
        hsp_comp = ""
        hsp_order = sp.get("termOrder", "A B")
        hsp_inst = sp.get("instParameters", "l_um nfinger nlayer")
        hsp_pm = sp.get("propMapping", "nil l_um l nfinger m")

    ams_inst = " ".join(
        tok for tok in ("model", sp.get("instParameters", "")) if tok
    ).strip()

    line2 = (
        f'(nil '
        f'hspiceD (nil optParamExprList "" opParamExprList "" '
        f'propMapping "{_cdf_esc(hsp_pm)}" termMapping "" '
        f'termOrder "{_cdf_esc(hsp_order)}" namePrefix "{hsp_prefix}" '
        f'componentName "{_cdf_esc(hsp_comp)}" instParameters "{_cdf_esc(hsp_inst)}" '
        f'otherParameters "model" netlistProcedure "") '
        f'ams (nil isPrimitive "t" extraTerminals "" '
        f'propMapping "{_cdf_esc(sp.get("propMapping", ""))}" termMapping "" '
        f'termOrder "{_cdf_esc(sp.get("termOrder", ""))}" componentName "" '
        f'excludeParameters "" arrayParameters "" stringParameters "" '
        f'referenceParameters "" enumParameters "" '
        f'instParameters "{_cdf_esc(ams_inst)}" otherParameters "model" netlistProcedure "") '
        f'spectre (nil modelParamExprList "" optParamExprList "" opParamExprList "" '
        f'stringParameters "" propMapping "{_cdf_esc(sp.get("propMapping", ""))}" termMapping "" '
        f'termOrder "{_cdf_esc(sp.get("termOrder", ""))}" '
        f'componentName "{_cdf_esc(sp.get("componentName", cdf["cell"]))}" '
        f'instParameters "{_cdf_esc(sp.get("instParameters", ""))}" '
        f'otherParameters "{_cdf_esc(sp.get("otherParameters", "model"))}" '
        f'netlistProcedure "{_cdf_esc(sp.get("netlistProcedure", ""))}") '
        f'auCdl (nil dollarEqualParams "" dollarParams "" '
        f'modelName "{_cdf_esc(cdl.get("modelName", cdf["cell"]))}" '
        f'namePrefix "{_cdf_esc(cdl.get("namePrefix", ""))}" '
        f'propMapping "{_cdf_esc(cdl.get("propMapping", ""))}" '
        f'termOrder "{_cdf_esc(cdl.get("termOrder", ""))}" '
        f'componentName "{_cdf_esc(cdl.get("componentName", ""))}" '
        f'instParameters "{_cdf_esc(cdl.get("instParameters", ""))}" '
        f'otherParameters "" netlistProcedure "{_cdf_esc(cdl.get("netlistProcedure", ""))}") '
        f'auLvs (nil namePrefix "{_cdf_esc(lvs.get("namePrefix", ""))}" '
        f'permuteRule "" propMapping "{_cdf_esc(lvs.get("propMapping", ""))}" '
        f'deviceTerminals "" termOrder "{_cdf_esc(lvs.get("termOrder", ""))}" '
        f'componentName "{_cdf_esc(lvs.get("componentName", ""))}" '
        f'instParameters "{_cdf_esc(lvs.get("instParameters", ""))}" '
        f'otherParameters "" netlistProcedure "{_cdf_esc(lvs.get("netlistProcedure", ""))}"))'
    )
    lbl = cdf["param_label_set"]
    lbl_val = f'"{_cdf_esc(lbl)}"' if lbl else "nil"
    line3 = (
        f'(nil paramLabelSet {lbl_val} opPointLabelSet nil modelLabelSet nil '
        f'paramDisplayMode nil paramEvaluate "nil nil nil nil nil" paramSimType nil '
        f'termDisplayMode nil termSimType nil netNameType nil instDisplayMode nil instNameType nil)'
    )
    line4 = '(nil doneProc "" formInitProc "" promptWidth 175 fieldWidth 350 buttonFieldWidth 340 fieldHeight 35)'
    return "\n".join([line1, line2, line3, line4]) + "\n"


def _render_hspice_models(parsed: dict) -> dict[str, str]:
    """Convert OpenPDK Spectre corner models into HSPICE/ALPS .lib and .sp files."""
    lib = parsed["lib"]
    sp_files = parsed["spectre_files"]
    out = {}
    # Copy all .sp files (BSIM4 Level 54 .model cards are native SPICE/HSPICE syntax)
    for name, text in sp_files.items():
        if name.endswith(".sp"):
            out[name] = text

    # Parse sections from toplevel.scs
    corners = re.findall(r"^section\s+(\w+)", sp_files["toplevel.scs"], re.M)
    lib_lines = [
        f"* OpenPDK HSPICE/ALPS multi-corner library for {lib} (converted from oa/models/spectre)",
        "",
    ]
    for corner in corners:
        scs = sp_files.get(f"{corner}.scs", "")
        if not scs:
            continue
        lib_lines.append(f".lib {corner}")
        if f"{corner}.sp" in out:
            if corner == "mc":
                # Emit nominal BSIM4 models under mc too (ALPS supports Spectre mc.scs for full MC)
                lib_lines.append('.include "tt.sp"')
            else:
                lib_lines.append(f'.include "{corner}.sp"')
        # Translate subckt rpoly and subckt mom from Spectre .scs to HSPICE .subckt
        for sm in re.finditer(
            r"subckt\s+(\w+)\s+\(([^)]+)\)\s*(.*?)\s*ends\s+\1",
            scs,
            re.S,
        ):
            sname = sm.group(1)
            ports = " ".join(sm.group(2).split())
            body = sm.group(3)
            if sname == "rpoly":
                m_r = re.search(r"r=\(([^)]+)\)", body)
                if m_r:
                    expr = m_r.group(1)
                else:
                    m_r2 = re.search(r"r=max\(1,\s*\(([^)]+)\)", body)
                    expr = m_r2.group(1) if m_r2 else "100*l/w"
                lib_lines.extend(
                    [
                        f".subckt {sname} {ports} w=1u l=4u m=1",
                        f"Rpoly {ports} r='({expr})/m'",
                        f".ends {sname}",
                    ]
                )
            elif sname == "mom":
                m_c = re.search(r"c=([^\s]+)", body)
                expr = m_c.group(1) if m_c else "nlayer*(nfinger-1)*(l_um-0.4)*0.2e-15"
                if expr.startswith("max("):
                    # Extract nominal capacitance expression from mc.scs
                    m_c2 = re.search(r"nlayer\*\(nfinger-1\)\*\(l_um-[0-9.]+\)\*[0-9.eE+-]+", body)
                    expr = m_c2.group(0) if m_c2 else "nlayer*(nfinger-1)*(l_um-0.4)*0.2e-15"
                lib_lines.extend(
                    [
                        f".subckt {sname} {ports} l_um=4 nfinger=4 nlayer=1",
                        f"Cmom {ports} c='{expr}'",
                        f".ends {sname}",
                    ]
                )
            elif "Q0" in body:
                m_we = re.search(r"\bwe=(\S+)", body)
                m_le = re.search(r"\ble=(\S+)", body)
                m_ra = re.search(r"\(\(we\*le\)/([0-9.eE+-]+)\)", body)
                def_we = m_we.group(1) if m_we else "2u"
                def_le = m_le.group(1) if m_le else "2u"
                ref_a = m_ra.group(1) if m_ra else "4e-12"
                lib_lines.extend(
                    [
                        f".subckt {sname} {ports} we={def_we} le={def_le} m=1",
                        f"Q0 {ports} {sname}_core '((we*le)/{ref_a})' m='m'",
                        f".ends {sname}",
                    ]
                )
        lib_lines.append(f".endl {corner}")
        lib_lines.append("")
    out[f"{lib}.lib"] = "\n".join(lib_lines)
    return out


def _render_emy_lib_init(parsed: dict) -> str:
    lib = parsed["lib"]
    return f"""##########################################################################
# Empyrean Aether Library Initialization for {lib}
# Converted from OpenPDK Cadence OA kit
##########################################################################

set libName $emy_currentLib
set libPath [oa::getPath [oa::LibFind $libName]]

if {{[catch {{ package require tbcload 1.4 }} err_msg]}} {{
    if {{[info exists env(PANDA_HOME)] && [info exists env(PLATFORM)]}} {{
        set libtbcload_so "$env(PANDA_HOME)/../platform/$env(PLATFORM)/lib/tbcload1.4/libtbcload1.4.so"
        if {{[file exists $libtbcload_so]}} {{
            catch {{ load "$libtbcload_so" tbcload }}
        }}
    }}
}}

if {{[info exists env(PANDA_HOME)]}} {{
    set _netlistProc [file join $env(PANDA_HOME) data netlist_procedure.tbc]
    if {{[file exists $_netlistProc]}} {{
        source $_netlistProc
    }}
    set _ipdkTcl [file join $env(PANDA_HOME) data iPDK_empyrean.tcl]
    if {{[file exists $_ipdkTcl]}} {{
        source $_ipdkTcl
    }}
}}

if {{[file exists "${{libPath}}/../tcl"]}} {{
    foreach f [lsort [glob -nocomplain "${{libPath}}/../tcl/*.tcl"]] {{
        source $f
    }}
}}

proc emp_defineSpectreModelFiles {{ lib }} {{
    global spectreModelFiles
    set fileCount 0
    set modelLibDir [oa::getPath [oa::LibFind $lib]]/../models/spectre
    incr fileCount 1
    set spectreModelFiles($fileCount) [list "$modelLibDir/toplevel.scs" "tt"]
    set spectreModelFiles(0) $fileCount
}}

proc emp_defineHspiceModelFiles {{ lib }} {{
    global hspiceModelFiles
    set fileCount 0
    set modelLibDir [oa::getPath [oa::LibFind $lib]]/../models/hspice
    incr fileCount 1
    set hspiceModelFiles($fileCount) [list "$modelLibDir/{lib}.lib" "tt"]
    set hspiceModelFiles(0) $fileCount
}}

emp_defineSpectreModelFiles $libName
emp_defineHspiceModelFiles $libName
"""


def _render_categories(parsed: dict) -> dict[str, str]:
    lib = parsed["lib"]
    groups = {"mosfets": [], "resistors": [], "capacitors": [], "bipolars": []}
    for name, pc in sorted(parsed["pcells"].items()):
        if pc["kind"] == "mos":
            groups["mosfets"].append(name)
        elif pc["kind"] == "res":
            groups["resistors"].append(name)
        elif pc["kind"] == "bjt":
            groups["bipolars"].append(name)
        else:
            groups["capacitors"].append(name)

    files = {}
    top_lines = ['TDMCHECKPOINT="1.0"']
    for cat, members in groups.items():
        if not members:
            continue
        top_lines.append(f'{lib}/{cat}.Cat type="category"')
        cat_lines = ['TDMCHECKPOINT="1.0"'] + [
            f'{lib}/{m} type="cell"' for m in members
        ]
        files[f"{cat}.Cat"] = "\n".join(cat_lines) + "\n"
    files[f"{lib}.TopCat"] = "\n".join(top_lines) + "\n"
    return files


# ---------------------------------------------------------------------------
# 3. Calibre SVRF -> Empyrean Argus DRC / LVS converters
# ---------------------------------------------------------------------------


def _svrf_expr_to_argus(expr: str) -> str:
    """Translate a Calibre SVRF boolean/geometric expression into Argus syntax."""
    s = expr.strip()
    while s.startswith("(") and s.endswith(")"):
        # Strip outer parens only if they match each other
        depth = 0
        matched = True
        for i, ch in enumerate(s):
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0 and i != len(s) - 1:
                    matched = False
                    break
        if matched:
            s = s[1:-1].strip()
        else:
            break

    # Split top-level binary OR / AND / NOT / NOT INTERACT / INTERACT
    def split_top(text: str, op: str):
        depth = 0
        pat = f" {op} "
        for i in range(len(text) - 1, -1, -1):
            ch = text[i]
            if ch == ")":
                depth += 1
            elif ch == "(":
                depth -= 1
            elif depth == 0 and text[i : i + len(pat)] == pat:
                if op == "NOT" and text[i:].startswith(" NOT INTERACT "):
                    continue
                return text[:i].strip(), text[i + len(pat) :].strip()
        return None

    # Precedence: OR lowest, then NOT INTERACT, then NOT, then AND, then INTERACT
    res = split_top(s, "OR")
    if res:
        return f"geom_or ( {_svrf_expr_to_argus(res[0])} {_svrf_expr_to_argus(res[1])} )"

    res = split_top(s, "NOT INTERACT")
    if res:
        lhs = _svrf_expr_to_argus(res[0])
        rhs = _svrf_expr_to_argus(res[1])
        return f"geom_not ( {lhs} geom_interact ( {lhs} {rhs} ) )"

    res = split_top(s, "NOT")
    if res:
        return f"geom_not ( {_svrf_expr_to_argus(res[0])} {_svrf_expr_to_argus(res[1])} )"

    res = split_top(s, "AND")
    if res:
        return f"geom_and ( {_svrf_expr_to_argus(res[0])} {_svrf_expr_to_argus(res[1])} )"

    # INTERACT with optional count (e.g. "g_MOM INTERACT mom_M1 == 2")
    res = split_top(s, "INTERACT")
    if res:
        lhs = _svrf_expr_to_argus(res[0])
        m_cnt = re.match(r"^(\S+)\s*(==|>=|<=|>|<)\s*(\d+)$", res[1])
        if m_cnt:
            return f"geom_interact ( {lhs} {m_cnt.group(1)} {m_cnt.group(2)} {m_cnt.group(3)} )"
        return f"geom_interact ( {lhs} {_svrf_expr_to_argus(res[1])} )"

    # SIZE layer BY value
    m_sz = re.match(r"^SIZE\s+(.+?)\s+BY\s+([+-]?[0-9.eE+-]+)$", s)
    if m_sz:
        return f"geom_size ( {_svrf_expr_to_argus(m_sz.group(1))} by {m_sz.group(2)} )"

    # NOT RECTANGLE layer == a BY == b
    m_nr = re.match(
        r"^NOT\s+RECTANGLE\s+(\S+)\s*==\s*([0-9.eE+-]+)\s+BY\s*==\s*([0-9.eE+-]+)$", s
    )
    if m_nr:
        return f"~geom_rectangle ( {m_nr.group(1)} == {m_nr.group(2)} by == {m_nr.group(3)} )"

    # EXPAND EDGE (COINCIDENT INSIDE EDGE a b) INSIDE BY e1 EXTEND BY e2
    m_exp = re.match(
        r"^EXPAND\s+EDGE\s+\(COINCIDENT\s+INSIDE\s+EDGE\s+(\S+)\s+(\S+)\)\s+INSIDE\s+BY\s+([0-9.eE+-]+)\s+EXTEND\s+BY\s+([0-9.eE+-]+)$",
        s,
    )
    if m_exp:
        return (
            f"geom_edge_to_rect ( edge_coincident ( inside {m_exp.group(1)} {m_exp.group(2)} ) "
            f"inside {m_exp.group(3)} extend {m_exp.group(4)} )"
        )

    # INTERNAL layer < val
    m_int = re.match(r"^INTERNAL\s+(\S+)\s*<\s*([0-9.eE+-]+)$", s)
    if m_int:
        return f"width ( {m_int.group(1)} < {m_int.group(2)} adjacent < 90 point_touch region )"

    # EXTERNAL layer [layer2] < val [ABUT < 90 SINGULAR [REGION]]
    m_ext = re.match(
        r"^EXTERNAL\s+(\S+)(?:\s+(\S+))?\s*<\s*([0-9.eE+-]+)(.*)$", s
    )
    if m_ext:
        l1 = m_ext.group(1)
        l2 = f" {m_ext.group(2)}" if m_ext.group(2) else ""
        return f"space ( {l1}{l2} < {m_ext.group(3)} adjacent < 90 point_touch region )"

    # ENC a b < val OPPOSITE REGION
    m_enc = re.match(r"^ENC\s+(\S+)\s+(\S+)\s*<\s*([0-9.eE+-]+)\s+OPPOSITE\s+REGION$", s)
    if m_enc:
        return f"extension ( {m_enc.group(1)} {m_enc.group(2)} < {m_enc.group(3)} opposite region )"

    if s == "EXTENT":
        return "geom_get_boundary ( )"

    m_cp = re.match(r"^COPY\s+(\S+)$", s)
    if m_cp:
        return m_cp.group(1)

    return s


def _convert_svrf_drc(svrf_text: str, grid_um: float, dbu: int) -> str:
    """Convert an OpenPDK Calibre SVRF DRC deck into an Empyrean Argus DRC deck."""
    res_db = max(1, int(round(grid_um * dbu)))
    out = [
        "// Synthetic OpenPDK Argus DRC deck (converted from oa/Calibre/drc). Dimensions in um.",
        'layout_input ( path "layout.gds" )',
        'layout_input ( top_cell "TOP" )',
        "layout_input ( format gds )",
        f"precision ( {dbu} )",
        f"resolution ( db {res_db} )",
        'drc_result ( db "drc.rep" text_format )',
        'drc_summary ( "drc.sum" )',
        "drc_max_result ( all )",
        "",
    ]
    for raw in svrf_text.splitlines():
        line = raw.strip()
        if not line or line.startswith("//"):
            continue
        if line.startswith(("LAYOUT ", "PRECISION ", "DRC ")):
            continue
        m_lm = re.match(r"^LAYER MAP\s+(\d+)\s+DATATYPE\s+(\d+)\s+(\d+)$", line)
        if m_lm:
            out.append(f"layer_map ( {m_lm.group(1)} datatype {m_lm.group(2)} {m_lm.group(3)} )")
            continue
        m_l = re.match(r"^LAYER\s+(\S+)\s+(\d+)$", line)
        if m_l:
            out.append(f"layer ( {m_l.group(1)} {m_l.group(2)} )")
            continue
        m_rule = re.match(r"^([A-Za-z][A-Za-z0-9_.]*)\s*\{\s*(.*?)\s*\}$", line)
        if m_rule:
            rname, body = m_rule.group(1), m_rule.group(2)
            # Split top-level OR inside DRC rule blocks into separate check statements
            # (Argus DRC rules allow multiple check statements in one RULE block, including space/extension!)
            parts = []
            depth = 0
            last = 0
            i = 0
            while i < len(body):
                ch = body[i]
                if ch == "(":
                    depth += 1
                elif ch == ")":
                    depth -= 1
                elif depth == 0 and body[i : i + 4] == " OR ":
                    parts.append(body[last:i].strip())
                    last = i + 4
                    i += 3
                i += 1
            parts.append(body[last:].strip())
            out.append(f"RULE {rname} {{")
            for part in parts:
                out.append("  " + _svrf_expr_to_argus(part))
            out.append("}")
            continue
        m_asg = re.match(r"^(\w+)\s*=\s*(.+)$", line)
        if m_asg:
            out.append(f"{m_asg.group(1)} = {_svrf_expr_to_argus(m_asg.group(2))}")
            continue
    return "\n".join(out) + "\n"


def _render_rce_files(parsed: dict) -> dict[str, str]:
    """Generate Empyrean RCExplorer (RCE) .etf, .map, rce.cmd, and table.opt from OA Calibre/tech."""
    lib = parsed["lib"]
    pex = parsed.get("calibre_pex", "")
    drc = parsed["calibre_drc"]

    # Parse metal sheet resistance & via resistance from oa/Calibre/rcx/<lib>.pex
    sheet_r = {
        m.group(1): float(m.group(2))
        for m in re.finditer(r"RESISTANCE\s+SHEET\s+g_(M\d+)\s+\[\s*([0-9.eE+-]+)", pex)
    }
    via_r_area = {
        m.group(1): float(m.group(2))
        for m in re.finditer(
            r"RESISTANCE\s+CONNECTION\s+VIANAME\s+g_(V\d+)\s+\[\s*([0-9.eE+-]+)", pex
        )
    }
    # Parse DRC minimum width/spacing limits from oa/Calibre/drc/<lib>.drc
    drc_w = {
        m.group(1): float(m.group(2))
        for m in re.finditer(
            r"^([A-Za-z0-9]+)\.W\s*\{[^}]*(?:<|==)\s*([0-9.eE+-]+)", drc, re.M
        )
    }
    drc_s = {
        m.group(1): float(m.group(2))
        for m in re.finditer(r"^([A-Za-z0-9]+)\.S\s*\{[^}]*<\s*([0-9.eE+-]+)", drc, re.M)
    }

    metals = sorted(
        (m for m in sheet_r if re.fullmatch(r"M\d+", m)),
        key=lambda x: int(x[1:]),
    )
    if not metals:
        metals = [
            lay
            for lay, _, _ in parsed["tech"]["layers"]
            if re.fullmatch(r"M\d+", lay)
        ]

    # Build physically scaled Empyrean 2.5D Technology File (.etf) top-down
    etf = [
        "$Empyrean_Technology_File",
        "\tBACK_PERM\t1",
        "TEMPERATURE\t25",
        "SCALE_FACTOR\t1",
        f"TECHNOLOGY\tOPENPDK_{lib.upper()}",
        "",
    ]
    top_w = drc_w.get(metals[-1], 0.4)
    etf.extend(
        [
            "DIELECTRIC PASS {",
            f"\tTHICK\t{_fmt_num(round(max(0.2, 2.5 * top_w), 4))}",
            f"\tSIDEWALL_THICK\t{_fmt_num(round(max(0.1, 1.25 * top_w), 4))}",
            f"\tTOPWALL_THICK\t{_fmt_num(round(max(0.1, 1.25 * top_w), 4))}",
            "\tPERM\t4.0",
            "\tREFERENCE_LAYER\tTOP",
            "}",
            "",
        ]
    )
    for idx in range(len(metals) - 1, -1, -1):
        ml = metals[idx]
        mw = drc_w.get(ml, 0.28)
        ms = drc_s.get(ml, mw)
        mt = round(max(0.05, 1.5 * mw), 4)
        rs = sheet_r.get(ml, 1.0)
        etf.extend(
            [
                f"CONDUCTOR g_{ml} {{",
                f"\tMIN_SPACE\t{_fmt_num(ms)}",
                f"\tMIN_WIDTH\t{_fmt_num(mw)}",
                f"\tTHICK\t{_fmt_num(mt)}",
                "\tETCH\t0",
                f"\tSHEETR\t{_fmt_num(rs)}",
                "\tT1\t0",
                "\tT2\t0",
                "}",
                "",
            ]
        )
        if idx > 0:
            imd_t = round(max(0.06, 2.0 * drc_w.get(metals[idx - 1], 0.24)), 4)
            etf.extend(
                [
                    f"DIELECTRIC IMD{idx} {{",
                    f"\tTHICK\t{_fmt_num(imd_t)}",
                    "\tPERM\t4.0",
                    "}",
                    "",
                ]
            )
    m1_w = drc_w.get("M1", 0.24)
    po_w = drc_w.get("PO", 0.18)
    po_s = drc_s.get("PO", 0.25)
    od_w = drc_w.get("OD", 0.22)
    od_s = drc_s.get("OD", 0.28)
    ct_w = drc_w.get("CT", 0.2)
    etf.extend(
        [
            "DIELECTRIC ILD1 {",
            f"\tTHICK\t{_fmt_num(round(max(0.08, 2.5 * m1_w), 4))}",
            "\tPERM\t4.0",
            "}",
            "",
            "CONDUCTOR terminal_po {",
            f"\tMIN_SPACE\t{_fmt_num(po_s)}",
            f"\tMIN_WIDTH\t{_fmt_num(po_w)}",
            f"\tTHICK\t{_fmt_num(round(max(0.04, 1.1 * po_w), 4))}",
            "\tETCH\t0",
            "\tSHEETR\t10.0",
            "\tT1\t0",
            "\tT2\t0",
            "}",
            "",
            "DIELECTRIC tox {",
            f"\tTHICK\t{_fmt_num(round(max(0.002, 0.025 * po_w), 5))}",
            "\tPERM\t4.0",
            "}",
            "",
            "CONDUCTOR nsd {",
            f"\tMIN_SPACE\t{_fmt_num(od_s)}",
            f"\tMIN_WIDTH\t{_fmt_num(od_w)}",
            f"\tTHICK\t{_fmt_num(round(max(0.03, 0.7 * od_w), 4))}",
            "\tETCH\t0",
            "\tSHEETR\t0.0001",
            "\tT1\t0",
            "\tT2\t0",
            "}",
            "",
            "CONDUCTOR psd {",
            f"\tMIN_SPACE\t{_fmt_num(od_s)}",
            f"\tMIN_WIDTH\t{_fmt_num(od_w)}",
            f"\tTHICK\t{_fmt_num(round(max(0.03, 0.7 * od_w), 4))}",
            "\tETCH\t0",
            "\tSHEETR\t0.0001",
            "\tT1\t0",
            "\tT2\t0",
            "}",
            "",
            "DIELECTRIC STI {",
            f"\tTHICK\t{_fmt_num(round(max(0.05, 0.9 * od_w), 4))}",
            "\tPERM\t4.0",
            "}",
            "",
        ]
    )
    for idx in range(len(metals) - 1, 0, -1):
        vl = f"V{idx}"
        vw = drc_w.get(vl, 0.24)
        area = round(vw * vw, 8)
        vr = round(via_r_area.get(vl, area) / area, 6) if area > 0 else 1.0
        etf.extend(
            [
                f"VIA g_{vl} {{",
                f"\tLOWER\tg_{metals[idx - 1]}",
                f"\tUPPER\tg_{metals[idx]}",
                f"\tAREA\t{_fmt_num(area)}",
                f"\tVIAR\t{_fmt_num(vr)}",
                "}",
                "",
            ]
        )
    ct_area = round(ct_w * ct_w, 8)
    for cname, lower in (("ct_po", "terminal_po"), ("ct_nsd", "nsd"), ("ct_psd", "psd")):
        etf.extend(
            [
                f"VIA {cname} {{",
                f"\tLOWER\t{lower}",
                "\tUPPER\tg_M1",
                f"\tAREA\t{_fmt_num(ct_area)}",
                "\tVIAR\t2.0",
                "}",
                "",
            ]
        )
    etf.append("$end")

    # RCE conductor/via layer mapping matching Argus/LVS/<lib>.lvs
    seeds = sorted(
        m.group(1)
        for m in re.finditer(r"^(seed_(?:[np]ch\w*|rpoly))\s*=", parsed["calibre_lvs"], re.M)
    )
    map_lines = ["conductor_layers"]
    for ml in reversed(metals):
        map_lines.append(f"  g_{ml:<12} g_{ml}")
    map_lines.append("  terminal_po   terminal_po")
    for sname in seeds:
        map_lines.append(f"  {sname:<13} terminal_po")
    map_lines.extend(
        [
            "  nsd           nsd           SHEETR=0.0001",
            "  ntap          nsd           SHEETR=0.0001",
            "  psd           psd           SHEETR=0.0001",
            "  ptap          psd           SHEETR=0.0001",
            "  g_NW          SUBSTRATE     precedence = 2",
            "  psub          SUBSTRATE     precedence = 1",
            "",
            "via_layers",
        ]
    )
    for idx in range(len(metals) - 1, 0, -1):
        map_lines.append(f"  g_V{idx:<11} g_V{idx}")
    map_lines.extend(
        [
            "  ct_po         ct_po",
            "  ct_nsd        ct_nsd",
            "  ct_psd        ct_psd",
            "",
        ]
    )

    rce_cmd = f"""# Empyrean RCExplorer (RCE) Extraction Option File for {lib}
TOP_CELL : TOP
OALIB : top_oaLib
VIEW : layout
NAME_FROM_SCHEMATIC : true
SOURCE_NAME_TYPE : all
LAYER_MAP : {lib}.map
TABLE : {lib}.table
NETLIST_FORMAT : dspf
NETLIST_FILE : top.dspf
NETLIST_SUBCKT : true
NETLIST_GROUND_NODE_NAME : 0
RCMODE : RC
COUPLING_TO_GROUND : false
TARGET_NETS : *
SKIP_POWER_NETS : false
HANDLING_BULK_LAYERS : true
THREAD_CNT : 4
"""

    table_opt = f"""# Empyrean RCExplorer 2.5D Table Generation Option File for {lib}
TableTask : true
TECH_FILE : {lib}.etf
TABLE : {lib}.table
TABLE_THREAD_CNT : 16
Overwrite : true
OnlyForFs : false
"""

    return {
        f"RCE/{lib}.etf": "\n".join(etf) + "\n",
        f"RCE/{lib}.map": "\n".join(map_lines),
        "RCE/rce.cmd": rce_cmd,
        "RCE/table.opt": table_opt,
    }


def _convert_svrf_lvs(svrf_text: str) -> str:
    """Convert an OpenPDK Calibre SVRF LVS deck into an Empyrean Argus LVS deck."""
    out = [
        "// Synthetic OpenPDK Argus LVS deck (converted from oa/Calibre/lvs). Dimensions in um.",
        'layout_input ( path "layout.gds" )',
        'layout_input ( top_cell "TOP" )',
        "layout_input ( format gds )",
        'schematic_input ( path "source.cdl" )',
        'schematic_input ( top_cell "TOP" )',
        "schematic_input ( format spice )",
        'lvs_report ( db "lvs.rep" )',
        'lvs_power ( "vdd" "VDD" "_vdd_" "_VDD_" )',
        'lvs_ground ( "vss" "VSS" "_vss_" "_VSS_" )',
        "device_merge ( parallel_mos yes )",
        "device_merge ( series_mos no )",
        "",
    ]
    lines = svrf_text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        i += 1
        if not line or line.startswith("//"):
            continue
        if line.startswith(
            (
                "LAYOUT ",
                "PRECISION ",
                "SOURCE ",
                "LVS REPORT",
                "MASK SVDB",
                "LVS FILTER",
                "LVS POWER",
                "LVS GROUND",
                "LVS RECOGNIZE",
                "LVS REDUCE PARALLEL MOS",
                "LVS REDUCE SERIES MOS",
            )
        ):
            continue
        m_lm = re.match(r"^LAYER MAP\s+(\d+)\s+(DATATYPE|TEXTTYPE)\s+(\d+)\s+(\d+)$", line)
        if m_lm:
            out.append(
                f"layer_map ( {m_lm.group(1)} {m_lm.group(2).lower()} {m_lm.group(3)} {m_lm.group(4)} )"
            )
            continue
        m_l = re.match(r"^LAYER\s+(\S+)\s+(\d+)$", line)
        if m_l:
            out.append(f"layer ( {m_l.group(1)} {m_l.group(2)} )")
            continue
        m_tl = re.match(r"^TEXT LAYER\s+(.+)$", line)
        if m_tl:
            out.append(f"label_layer ( text {m_tl.group(1)} )")
            continue
        m_pl = re.match(r"^PORT LAYER TEXT\s+(.+)$", line)
        if m_pl:
            out.append(f"label_layer ( port {m_pl.group(1)} )")
            continue
        m_cn = re.match(r"^CONNECT\s+(.+?)\s+BY\s+(\S+)$", line)
        if m_cn:
            toks = m_cn.group(1).split()
            via = m_cn.group(2)
            # Split multi-layer contact g_CT into per-lower-layer derived contacts so Argus LVS
            # maps 1-to-1 to Empyrean RCExplorer (RCE) via layers without affecting LVS connectivity.
            if len(toks) == 2:
                out.append(f"connect ( {toks[0]} {toks[1]} by {via} )")
            elif via == "g_CT":
                top_layer = toks[0]
                nsd_like = [t for t in toks[1:] if t in ("nsd", "ntap")]
                psd_like = [t for t in toks[1:] if t in ("psd", "ptap", "ptap_iso")]
                po_like = [t for t in toks[1:] if t == "terminal_po"]
                other_like = [
                    t
                    for t in toks[1:]
                    if t not in ("nsd", "ntap", "psd", "ptap", "ptap_iso", "terminal_po")
                ]
                if nsd_like:
                    expr = (
                        nsd_like[0]
                        if len(nsd_like) == 1
                        else f"geom_or ( {' '.join(nsd_like)} )"
                    )
                    out.append(f"ct_nsd = geom_and ( {via} {expr} )")
                    for t in nsd_like:
                        out.append(f"connect ( {top_layer} {t} by ct_nsd )")
                if psd_like:
                    expr = (
                        psd_like[0]
                        if len(psd_like) == 1
                        else f"geom_or ( {' '.join(psd_like)} )"
                    )
                    out.append(f"ct_psd = geom_and ( {via} {expr} )")
                    for t in psd_like:
                        out.append(f"connect ( {top_layer} {t} by ct_psd )")
                if po_like:
                    out.append(f"ct_po = geom_and ( {via} terminal_po )")
                    out.append(f"connect ( {top_layer} terminal_po by ct_po )")
                for t in other_like:
                    out.append(f"connect ( {top_layer} {t} by {via} )")
            else:
                top_layer = toks[0]
                for other in toks[1:]:
                    out.append(f"connect ( {top_layer} {other} by {via} )")
            continue
        m_cn2 = re.match(r"^CONNECT\s+(\S+)\s+(\S+)$", line)
        if m_cn2:
            out.append(f"connect ( {m_cn2.group(1)} {m_cn2.group(2)} )")
            continue
        m_scn = re.match(r"^SCONNECT\s+(\S+)\s+(\S+)$", line)
        if m_scn:
            out.append(f"uniconnect ( {m_scn.group(1)} {m_scn.group(2)} )")
            continue
        m_att = re.match(r"^ATTACH\s+(\S+)\s+(\S+)$", line)
        if m_att:
            out.append(f"attach ( {m_att.group(1)} {m_att.group(2)} )")
            continue
        # Multi-line DEVICE ... [ ... ]
        if line.startswith("DEVICE "):
            block = [line]
            if line.endswith("["):
                while i < len(lines):
                    nxt = lines[i].strip()
                    i += 1
                    block.append(nxt)
                    if nxt == "]":
                        break
            hdr = block[0]
            body = block[1:-1] if len(block) > 1 else []
            # Normalize Calibre DEVICE syntax -> Argus device ( ... )
            # 1) MOSFET: DEVICE MN(nch) seed terminal_po(G) nsd(S) nsd(D) psub(B) (S D)
            m_mos = re.match(
                r"^DEVICE\s+(M[NP])\((\w+)\)\s+(\S+)\s+(\S+)\(G\)\s+(\S+)\(S\)\s+(\S+)\(D\)\s+(\S+)\(B\)\s+\(S D\)$",
                hdr,
            )
            if m_mos:
                out.append(
                    f"device ( {m_mos.group(1)} ( {m_mos.group(2)} ) {m_mos.group(3)} "
                    f"{m_mos.group(4)} ( G ) {m_mos.group(5)} ( S ) {m_mos.group(6)} ( D ) "
                    f"{m_mos.group(7)} ( B ) ( S D ) )"
                )
                continue
            # 2) Resistor: DEVICE R(rpoly) seed terminal_po(POS) terminal_po(NEG) (POS NEG) [
            m_res = re.match(
                r"^DEVICE\s+R\((\w+)\)\s+(\S+)\s+(\S+)\(POS\)\s+(\S+)\(NEG\)\s+\(POS NEG\)\s*\[$",
                hdr,
            )
            if m_res:
                term_l = m_res.group(3)
                seed_l = m_res.group(2)
                out.extend(
                    [
                        f"device ( R ( {m_res.group(1)} ) {seed_l} {term_l} ( POS ) {term_l} ( NEG ) ( POS NEG ) [",
                        "  PROPERTY W, L",
                        f"  W = common_length ( {term_l}, {seed_l} ) / 2",
                        f"  L = AREA ( {seed_l} ) / W",
                        "] )",
                    ]
                )
                continue
            # 3) MOM: DEVICE mom seed g_M1(A) g_M1(B) <fingers> (A B) [
            m_mom = re.match(
                r"^DEVICE\s+(\w+)\s+(\S+)\s+(\S+)\(A\)\s+(\S+)\(B\)\s+<(\S+)>\s+\(A B\)\s*\[$",
                hdr,
            )
            if m_mom:
                dev, seed_l, m1_l, m2_l, aux_l = m_mom.groups()
                argus_body = []
                for bl in body:
                    bl2 = bl.replace("PERIM(", "PERIMETER(")
                    argus_body.append("  " + bl2)
                out.append(
                    f"device ( {dev} {seed_l} {m1_l} ( A ) {m2_l} ( B ) ( A B ) < {aux_l} > ["
                )
                out.extend(argus_body)
                out.append("] )")
                continue
            # 4) Native BJT (3-terminal C B E): DEVICE Q(pnp) seed psub(C) g_NW(B) psd(E) [
            m_bjt = re.match(
                r"^DEVICE\s+Q\((\w+)\)\s+(\S+)\s+(\S+)\(C\)\s+(\S+)\(B\)\s+(\S+)\(E\)\s*\[$",
                hdr,
            )
            if m_bjt:
                dev, seed_l, c_l, b_l, e_l = m_bjt.groups()
                argus_body = []
                for bl in body:
                    bl2 = re.sub(r"\bAREA\(([^)]+)\)", r"AREA ( \1 )", bl)
                    argus_body.append("  " + bl2)
                out.append(
                    f"device ( Q ( {dev} ) {seed_l} {c_l} ( C ) {b_l} ( B ) {e_l} ( E ) ["
                )
                out.extend(argus_body)
                out.append("] )")
                continue
            raise ValueError(f"unsupported DEVICE statement in Calibre LVS: {hdr}")

        if line == "LVS REDUCE PARALLEL BIPOLAR YES":
            out.append("device_merge ( parallel_bjt yes )")
            continue

        # LVS REDUCE <dev> PARALLEL [ ... ]
        if line.startswith("LVS REDUCE ") and line.endswith("["):
            m_red = re.match(r"^LVS REDUCE\s+(\w+)\s+PARALLEL\s*\[$", line)
            check(m_red, f"unsupported LVS REDUCE header: {line}")
            dev = m_red.group(1)
            body = []
            while i < len(lines):
                nxt = lines[i].strip()
                i += 1
                if nxt == "]":
                    break
                body.append("  " + nxt)
            out.append(f"device_merge ( user_define {dev} parallel yes [")
            out.extend(body)
            out.append("] )")
            continue

        # TRACE PROPERTY
        m_tp = re.match(r"^TRACE PROPERTY\s+(\S+)\s+(\S+)\s+(\S+)\s+([0-9.eE+-]+)$", line)
        if m_tp:
            dev = m_tp.group(1)
            m_dt = re.match(r"^(\w+)\((\w+)\)$", dev)
            dev_arg = f"{m_dt.group(1)} ( {m_dt.group(2)} )" if m_dt else dev
            out.append(
                f"check_property ( {dev_arg} {m_tp.group(2)} {m_tp.group(3)} {m_tp.group(4)} )"
            )
            continue

        # Layer assignments
        m_asg = re.match(r"^(\w+)\s*=\s*(.+)$", line)
        if m_asg:
            out.append(f"{m_asg.group(1)} = {_svrf_expr_to_argus(m_asg.group(2))}")
            continue

    return "\n".join(out) + "\n"


def _render_rce_files(parsed: dict) -> dict[str, str]:
    """Generate Empyrean RCExplorer (RCE) .etf, .map, rce.cmd, and table.opt from OA Calibre/tech."""
    lib = parsed["lib"]
    pex = parsed.get("calibre_pex", "")
    drc = parsed["calibre_drc"]

    # Parse metal sheet resistance & via resistance from oa/Calibre/rcx/<lib>.pex
    sheet_r = {
        m.group(1): float(m.group(2))
        for m in re.finditer(r"RESISTANCE\s+SHEET\s+g_(M\d+)\s+\[\s*([0-9.eE+-]+)", pex)
    }
    via_r_area = {
        m.group(1): float(m.group(2))
        for m in re.finditer(
            r"RESISTANCE\s+CONNECTION\s+VIANAME\s+g_(V\d+)\s+\[\s*([0-9.eE+-]+)", pex
        )
    }
    # Parse DRC minimum width/spacing limits from oa/Calibre/drc/<lib>.drc
    drc_w = {
        m.group(1): float(m.group(2))
        for m in re.finditer(
            r"^([A-Za-z0-9]+)\.W\s*\{[^}]*(?:<|==)\s*([0-9.eE+-]+)", drc, re.M
        )
    }
    drc_s = {
        m.group(1): float(m.group(2))
        for m in re.finditer(r"^([A-Za-z0-9]+)\.S\s*\{[^}]*<\s*([0-9.eE+-]+)", drc, re.M)
    }

    metals = sorted(
        (m for m in sheet_r if re.fullmatch(r"M\d+", m)),
        key=lambda x: int(x[1:]),
    )
    if not metals:
        metals = [
            lay
            for lay, _, _ in parsed["tech"]["layers"]
            if re.fullmatch(r"M\d+", lay)
        ]

    # Build physically scaled Empyrean 2.5D Technology File (.etf) top-down
    etf = [
        "$Empyrean_Technology_File",
        "\tBACK_PERM\t1",
        "TEMPERATURE\t25",
        "SCALE_FACTOR\t1",
        f"TECHNOLOGY\tOPENPDK_{lib.upper()}",
        "",
    ]
    top_w = drc_w.get(metals[-1], 0.4)
    etf.extend(
        [
            "DIELECTRIC PASS {",
            f"\tTHICK\t{_fmt_num(round(max(0.2, 2.5 * top_w), 4))}",
            f"\tSIDEWALL_THICK\t{_fmt_num(round(max(0.1, 1.25 * top_w), 4))}",
            f"\tTOPWALL_THICK\t{_fmt_num(round(max(0.1, 1.25 * top_w), 4))}",
            "\tPERM\t4.0",
            "\tREFERENCE_LAYER\tTOP",
            "}",
            "",
        ]
    )
    for idx in range(len(metals) - 1, -1, -1):
        ml = metals[idx]
        mw = drc_w.get(ml, 0.28)
        ms = drc_s.get(ml, mw)
        mt = round(max(0.05, 1.5 * mw), 4)
        rs = sheet_r.get(ml, 1.0)
        etf.extend(
            [
                f"CONDUCTOR g_{ml} {{",
                f"\tMIN_SPACE\t{_fmt_num(ms)}",
                f"\tMIN_WIDTH\t{_fmt_num(mw)}",
                f"\tTHICK\t{_fmt_num(mt)}",
                "\tETCH\t0",
                f"\tSHEETR\t{_fmt_num(rs)}",
                "\tT1\t0",
                "\tT2\t0",
                "}",
                "",
            ]
        )
        if idx > 0:
            imd_t = round(max(0.06, 2.0 * drc_w.get(metals[idx - 1], 0.24)), 4)
            etf.extend(
                [
                    f"DIELECTRIC IMD{idx} {{",
                    f"\tTHICK\t{_fmt_num(imd_t)}",
                    "\tPERM\t4.0",
                    "}",
                    "",
                ]
            )
    m1_w = drc_w.get("M1", 0.24)
    po_w = drc_w.get("PO", 0.18)
    po_s = drc_s.get("PO", 0.25)
    od_w = drc_w.get("OD", 0.22)
    od_s = drc_s.get("OD", 0.28)
    ct_w = drc_w.get("CT", 0.2)
    etf.extend(
        [
            "DIELECTRIC ILD1 {",
            f"\tTHICK\t{_fmt_num(round(max(0.08, 2.5 * m1_w), 4))}",
            "\tPERM\t4.0",
            "}",
            "",
            "CONDUCTOR terminal_po {",
            f"\tMIN_SPACE\t{_fmt_num(po_s)}",
            f"\tMIN_WIDTH\t{_fmt_num(po_w)}",
            f"\tTHICK\t{_fmt_num(round(max(0.04, 1.1 * po_w), 4))}",
            "\tETCH\t0",
            "\tSHEETR\t10.0",
            "\tT1\t0",
            "\tT2\t0",
            "}",
            "",
            "DIELECTRIC tox {",
            f"\tTHICK\t{_fmt_num(round(max(0.002, 0.025 * po_w), 5))}",
            "\tPERM\t4.0",
            "}",
            "",
            "CONDUCTOR nsd {",
            f"\tMIN_SPACE\t{_fmt_num(od_s)}",
            f"\tMIN_WIDTH\t{_fmt_num(od_w)}",
            f"\tTHICK\t{_fmt_num(round(max(0.03, 0.7 * od_w), 4))}",
            "\tETCH\t0",
            "\tSHEETR\t0.0001",
            "\tT1\t0",
            "\tT2\t0",
            "}",
            "",
            "CONDUCTOR psd {",
            f"\tMIN_SPACE\t{_fmt_num(od_s)}",
            f"\tMIN_WIDTH\t{_fmt_num(od_w)}",
            f"\tTHICK\t{_fmt_num(round(max(0.03, 0.7 * od_w), 4))}",
            "\tETCH\t0",
            "\tSHEETR\t0.0001",
            "\tT1\t0",
            "\tT2\t0",
            "}",
            "",
            "DIELECTRIC STI {",
            f"\tTHICK\t{_fmt_num(round(max(0.05, 0.9 * od_w), 4))}",
            "\tPERM\t4.0",
            "}",
            "",
        ]
    )
    for idx in range(len(metals) - 1, 0, -1):
        vl = f"V{idx}"
        vw = drc_w.get(vl, 0.24)
        area = round(vw * vw, 8)
        vr = round(via_r_area.get(vl, area) / area, 6) if area > 0 else 1.0
        etf.extend(
            [
                f"VIA g_{vl} {{",
                f"\tLOWER\tg_{metals[idx - 1]}",
                f"\tUPPER\tg_{metals[idx]}",
                f"\tAREA\t{_fmt_num(area)}",
                f"\tVIAR\t{_fmt_num(vr)}",
                "}",
                "",
            ]
        )
    ct_area = round(ct_w * ct_w, 8)
    for cname, lower in (("ct_po", "terminal_po"), ("ct_nsd", "nsd"), ("ct_psd", "psd")):
        etf.extend(
            [
                f"VIA {cname} {{",
                f"\tLOWER\t{lower}",
                "\tUPPER\tg_M1",
                f"\tAREA\t{_fmt_num(ct_area)}",
                "\tVIAR\t2.0",
                "}",
                "",
            ]
        )
    etf.append("$end")

    # RCE conductor/via layer mapping matching Argus/LVS/<lib>.lvs
    seeds = sorted(
        m.group(1)
        for m in re.finditer(r"^(seed_(?:[np]ch\w*|rpoly))\s*=", parsed["calibre_lvs"], re.M)
    )
    map_lines = ["conductor_layers"]
    for ml in reversed(metals):
        map_lines.append(f"  g_{ml:<12} g_{ml}")
    map_lines.append("  terminal_po   terminal_po")
    for sname in seeds:
        map_lines.append(f"  {sname:<13} terminal_po")
    has_dnw = "g_DNW" in parsed["calibre_lvs"]
    map_lines.extend(
        [
            "  nsd           nsd           SHEETR=0.0001",
            "  ntap          nsd           SHEETR=0.0001",
            "  psd           psd           SHEETR=0.0001",
            "  ptap          psd           SHEETR=0.0001",
            *(["  ptap_iso      psd           SHEETR=0.0001"] if has_dnw else []),
            *(
                [
                    "  g_NW          SUBSTRATE     precedence = 4",
                    "  pwell_iso     SUBSTRATE     precedence = 3",
                    "  g_DNW         SUBSTRATE     precedence = 2",
                    "  psub          SUBSTRATE     precedence = 1",
                ]
                if has_dnw
                else [
                    "  g_NW          SUBSTRATE     precedence = 2",
                    "  psub          SUBSTRATE     precedence = 1",
                ]
            ),
            "",
            "via_layers",
        ]
    )

    # Note: active _render_rce_files continues below with via_layers
    for idx in range(len(metals) - 1, 0, -1):
        map_lines.append(f"  g_V{idx:<11} g_V{idx}")
    map_lines.extend(
        [
            "  ct_po         ct_po",
            "  ct_nsd        ct_nsd",
            "  ct_psd        ct_psd",
            "",
        ]
    )

    rce_cmd = f"""# Empyrean RCExplorer (RCE) Extraction Option File for {lib}
TOP_CELL : TOP
OALIB : top_oaLib
VIEW : layout
NAME_FROM_SCHEMATIC : true
SOURCE_NAME_TYPE : all
LAYER_MAP : {lib}.map
TABLE : {lib}.table
NETLIST_FORMAT : dspf
NETLIST_FILE : top.dspf
NETLIST_SUBCKT : true
NETLIST_GROUND_NODE_NAME : 0
RCMODE : RC
COUPLING_TO_GROUND : false
TARGET_NETS : *
SKIP_POWER_NETS : false
HANDLING_BULK_LAYERS : true
THREAD_CNT : 4
"""

    table_opt = f"""# Empyrean RCExplorer 2.5D Table Generation Option File for {lib}
TableTask : true
TECH_FILE : {lib}.etf
TABLE : {lib}.table
TABLE_THREAD_CNT : 16
Overwrite : true
OnlyForFs : false
"""

    return {
        f"RCE/{lib}.etf": "\n".join(etf) + "\n",
        f"RCE/{lib}.map": "\n".join(map_lines),
        "RCE/rce.cmd": rce_cmd,
        "RCE/table.opt": table_opt,
    }


# ---------------------------------------------------------------------------
# 4. Portable ePDK generation, manifest & offline audit
# ---------------------------------------------------------------------------


def render_portable(oa_dir: Path) -> tuple[dict, dict[str, str]]:
    """Convert an OA PDK directory into an in-memory map of all portable ePDK text files."""
    parsed = parse_oa_pdk(oa_dir)
    lib = parsed["lib"]
    files: dict[str, str] = {}

    # Top-level Aether configuration
    files["lib.defs"] = f"INCLUDE ${{PANDA_HOME}}/lib/lib.defs\nDEFINE {lib} ./{lib}\n"
    tf_text = _render_aether_techfile(parsed)
    drf_text = parsed["drf_text"]
    map_text = _render_layermap(parsed["layermap"])

    files["techfile.tf"] = tf_text
    files["display.drf"] = drf_text
    files["TF/techfile.tf"] = tf_text
    files["TF/display.drf"] = drf_text
    files[f"stream/{lib}.map"] = map_text

    # Library directory portable files
    files[f"{lib}/techfile.tf"] = tf_text
    files[f"{lib}/display.drf"] = drf_text
    files[f"{lib}/{lib}.layermap"] = map_text
    files[f"{lib}/gds.map"] = map_text
    files[f"{lib}/emyLibInit.tcl"] = _render_emy_lib_init(parsed)
    for cat_name, cat_text in _render_categories(parsed).items():
        files[f"{lib}/{cat_name}"] = cat_text

    # PCM Python PCells (portable open-source sources)
    cell_names = sorted(parsed["pcells"])
    files["pcell/common.py"] = _render_pcm_common(parsed["tech"]["grid_um"])
    for cname in cell_names:
        files[f"pcell/{cname}.py"] = _render_pcm_device(parsed["pcells"][cname])
    files["pcell/__init__.py"] = _render_pcm_init(cell_names)

    # Empyrean Tcl callbacks
    files["tcl/callbacks.tcl"] = _render_tcl_callbacks(parsed)

    # Aether CDF sources (loadable via cdfLoad)
    for cname in cell_names:
        files[f"cdf/{cname}.cdf"] = _render_aether_cdf(
            parsed["cdfs"][cname], parsed["pcells"][cname]
        )

    # Models: Spectre (for Aether MDE + ALPS Spectre mode) + HSPICE (for ALPS HSPICE mode)
    for fname, text in parsed["spectre_files"].items():
        files[f"models/spectre/{fname}"] = text
    for fname, text in _render_hspice_models(parsed).items():
        files[f"models/hspice/{fname}"] = text

    # Empyrean Argus DRC & LVS decks + RCExplorer (RCE) parasitic extraction rules
    files[f"Argus/DRC/{lib}.drc"] = _convert_svrf_drc(
        parsed["calibre_drc"], parsed["tech"]["grid_um"], parsed["tech"]["dbu"]
    )
    files[f"Argus/LVS/{lib}.lvs"] = _convert_svrf_lvs(parsed["calibre_lvs"])
    if parsed["calibre_cdl"]:
        files["Argus/LVS/empty_subckt.sp"] = parsed["calibre_cdl"]
    files.update(_render_rce_files(parsed))

    # Deterministic epdk.json manifest with SHA-256 of every portable source
    manifest = {
        "format": "openpdk-epdk",
        "version": FORMAT_VERSION,
        "lib": lib,
        "target_eda": "Empyrean Aether / PCM / ALPS / Argus / RCE",
        "grid_um": parsed["tech"]["grid_um"],
        "dbu": parsed["tech"]["dbu"],
        "devices": cell_names,
        "views": ["layout", *STOP_VIEWS],
        "files": {
            rel: _sha256_bytes(content.encode("utf-8"))
            for rel, content in sorted(files.items())
        },
    }
    files["epdk.json"] = json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"
    return parsed, files


def native_files(devices: list[str], lib: str) -> list[str]:
    """Return expected compiled OA/PCM/RCE binary relative paths under epdk/."""
    rels = [
        f"{lib}/.oalib",
        f"{lib}/tech.db",
        f"{lib}/.pcpcell_{lib}.zip",
        f"RCE/{lib}.table",
    ]
    for cell in sorted(devices):
        rels.append(f"{lib}/{cell}/data.dm")
        for view in ("layout", *STOP_VIEWS):
            rels.append(f"{lib}/{cell}/{view}/master.tag")
            rels.append(
                f"{lib}/{cell}/{view}/{'layout' if view == 'layout' else 'symbol'}.oa"
            )
    return rels


def find_aether_tools() -> dict[str, str]:
    """Locate Empyrean Aether, PCM, ALPS, Argus, and RCExplorer binaries on PATH."""
    tools = {}
    for name in (
        "pcmCreatePcell",
        "aetherTclsh",
        "gdsOut",
        "emy2netlist",
        "alps",
        "argus",
        "pvdb2oa",
        "empExtract",
    ):
        found = shutil.which(name)
        if found:
            tools[name] = found
    return tools


def compile_oa(oa_dir: Path, epdk_dir: Path, parsed: dict) -> dict:
    """Compile Aether OA tech.db, PCM PCells (.pcpcell_<lib>.zip + layout.oa), stop views, and CDF."""
    tools = find_aether_tools()
    for req in ("pcmCreatePcell", "aetherTclsh"):
        check(req in tools, f"Empyrean tool '{req}' not found on PATH; cannot compile ePDK OA")

    lib = parsed["lib"]
    cells = sorted(parsed["pcells"])
    oa_lib = Path(oa_dir).resolve() / lib
    for c in cells:
        check(
            (oa_lib / c / "symbol" / "symbol.oa").is_file(),
            f"compiled Cadence OA symbol view missing: {oa_lib / c / 'symbol' / 'symbol.oa'}",
        )

    epdk_dir = Path(epdk_dir).resolve()
    lib_dir = epdk_dir / lib

    tmp_root = "/tmp" if Path("/tmp").is_dir() and os.access("/tmp", os.W_OK) else None
    with tempfile.TemporaryDirectory(prefix=f"epdk-build-{lib}-", dir=tmp_root) as tmp:
        stage = Path(tmp)
        shutil.copytree(epdk_dir / "pcell", stage / "pcell")
        shutil.copyfile(epdk_dir / "techfile.tf", stage / "techfile.tf")
        shutil.copyfile(epdk_dir / "display.drf", stage / "display.drf")

        # 1. Compile tech.db + PCM Python PCell superMasters + .pcpcell_<lib>.zip
        proc = subprocess.run(
            [
                tools["pcmCreatePcell"],
                "--create",
                "--bundle",
                "-t",
                "techfile.tf",
                "-l",
                lib,
                "pcell",
            ],
            cwd=stage,
            capture_output=True,
            text=True,
            timeout=180,
        )
        pcm_out = proc.stdout + "\n" + proc.stderr
        check(
            proc.returncode == 0
            and (stage / lib / "tech.db").is_file()
            and (stage / lib / f".pcpcell_{lib}.zip").is_file(),
            f"pcmCreatePcell failed (rc={proc.returncode}):\n{pcm_out[-2000:]}",
        )
        check(
            "*WARNING*" not in pcm_out and "Error:" not in pcm_out,
            f"pcmCreatePcell emitted warnings/errors:\n{pcm_out[-2000:]}",
        )

        # Preserve portable files in stage/<lib> and copy OA symbol/stop views from oa_dir
        for fname in (
            "emyLibInit.tcl",
            "display.drf",
            "techfile.tf",
            f"{lib}.layermap",
            "gds.map",
            f"{lib}.TopCat",
            "mosfets.Cat",
            "resistors.Cat",
            "capacitors.Cat",
            "bipolars.Cat",
        ):
            src = lib_dir / fname
            if src.is_file():
                shutil.copyfile(src, stage / lib / fname)
        shutil.copytree(epdk_dir / "tcl", stage / "tcl")
        shutil.copytree(epdk_dir / "cdf", stage / "cdf")
        shutil.copytree(epdk_dir / "models", stage / "models")
        shutil.copyfile(epdk_dir / "lib.defs", stage / "lib.defs")

        for c in cells:
            for view in ("symbol", "spectre", "auCdl", "auLvs"):
                src_v = oa_lib / c / view
                dst_v = stage / lib / c / view
                dst_v.mkdir(parents=True, exist_ok=True)
                for fn in ("symbol.oa", "master.tag"):
                    shutil.copyfile(src_v / fn, dst_v / fn)

        # 2. Create authentic hspiceD & ams stop views via dbSaveCV and load Aether CDF via cdfLoad
        tcl_lines = [
            f"set tech [techOpenTechLib -lib {lib}]",
            'puts "TECH_GRID=[techGetMfgGrid -tech $tech]"',
            'puts "TECH_VIAS=[techGetAllViaNames -tech $tech]"',
            'puts "TECH_GR=[techGetAllGuardRing -tech $tech]"',
        ]
        for c in cells:
            tcl_lines.extend(
                [
                    f"set sym [dbOpenCV -lib {lib} -cell {c} -view symbol -mode r]",
                    f"dbSaveCV -cv $sym -lib {lib} -cell {c} -view hspiceD",
                    f"dbSaveCV -cv $sym -lib {lib} -cell {c} -view ams",
                    "dbCloseCV -cv $sym",
                    f'set ok [cdfLoad -libName {lib} -cellName {c} -fileName "cdf/{c}.cdf"]',
                    f'if {{!$ok}} {{ error "cdfLoad failed for {c}" }}',
                ]
            )
        tcl_lines.append('puts "EPDK_COMPILE_OK"')
        tcl_lines.append("exit")
        (stage / "compile.tcl").write_text("\n".join(tcl_lines) + "\n", encoding="utf-8")

        proc2 = subprocess.run(
            [tools["aetherTclsh"], "compile.tcl"],
            cwd=stage,
            capture_output=True,
            text=True,
            timeout=120,
        )
        tcl_out = proc2.stdout + "\n" + proc2.stderr
        check(
            proc2.returncode == 0 and "EPDK_COMPILE_OK" in tcl_out,
            f"aetherTclsh compile failed (rc={proc2.returncode}):\n{tcl_out[-2000:]}",
        )

        # 3. Copy ONLY clean final OA/PCM binary files into epdk_dir/<lib>/
        for rel in native_files(cells, lib):
            if rel.startswith("RCE/"):
                continue
            src = stage / rel
            check(src.is_file(), f"missing compiled ePDK artifact: {rel}")
            dst = epdk_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)

    # 4. Build RCExplorer 2.5D lookup table RCE/<lib>.table (reuse if .etf unchanged!)
    rce_table = epdk_dir / "RCE" / f"{lib}.table"
    etf_file = epdk_dir / "RCE" / f"{lib}.etf"
    if "empExtract" in tools and etf_file.is_file():
        need_table = not rce_table.is_file() or rce_table.stat().st_size == 0
        if need_table:
            with tempfile.TemporaryDirectory(prefix=f"rce-tbl-{lib}-") as rtmp:
                rstage = Path(rtmp)
                shutil.copyfile(etf_file, rstage / f"{lib}.etf")
                threads = min(32, max(4, os.cpu_count() or 8))
                (rstage / "table.opt").write_text(
                    f"TableTask : true\nTECH_FILE : {lib}.etf\nTABLE : {lib}.table\n"
                    f"TABLE_THREAD_CNT : {threads}\nOverwrite : true\nOnlyForFs : false\n",
                    encoding="utf-8",
                )
                tp = subprocess.run(
                    [tools["empExtract"], "table.opt"],
                    cwd=rstage,
                    capture_output=True,
                    text=True,
                    timeout=900,
                )
                check(
                    tp.returncode == 0
                    and (rstage / f"{lib}.table").is_file()
                    and (rstage / f"{lib}.table").stat().st_size > 1024,
                    f"empExtract table build failed (rc={tp.returncode}):\n"
                    f"{(tp.stdout + tp.stderr)[-2000:]}",
                )
                shutil.copyfile(rstage / f"{lib}.table", rce_table)

    return {
        "compiled": True,
        "lib": lib,
        "cells": cells,
        "native_count": len(native_files(cells, lib)),
    }


def convert(oa_dir: Path, epdk_dir: Path, *, compile_oa_db: bool = True) -> dict:
    """Convert an OpenPDK Cadence OA directory to an Empyrean Aether ePDK directory."""
    oa_dir = Path(oa_dir).resolve()
    epdk_dir = Path(epdk_dir).resolve()
    parsed, files = render_portable(oa_dir)
    lib = parsed["lib"]

    # Preserve existing RCE/<lib>.table if RCE/<lib>.etf bytes are unchanged
    etf_rel = f"RCE/{lib}.etf"
    tbl_rel = f"RCE/{lib}.table"
    keep_rce_table = (
        (epdk_dir / etf_rel).is_file()
        and (epdk_dir / tbl_rel).is_file()
        and (epdk_dir / etf_rel).read_text(encoding="utf-8") == files.get(etf_rel)
    )

    # Remove stale portable files if rewriting an existing epdk_dir
    if epdk_dir.exists():
        for p in sorted(epdk_dir.rglob("*")):
            if p.is_file():
                rel = p.relative_to(epdk_dir).as_posix()
                if rel == tbl_rel and keep_rce_table:
                    continue
                if rel not in files and (not is_native_rel(rel) or compile_oa_db):
                    p.unlink()
        for p in sorted(epdk_dir.rglob("*"), reverse=True):
            if p.is_dir() and not any(p.iterdir()):
                p.rmdir()

    epdk_dir.mkdir(parents=True, exist_ok=True)
    for rel, content in sorted(files.items()):
        dest = epdk_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8")

    result = {
        "lib": parsed["lib"],
        "oa_dir": str(oa_dir),
        "epdk_dir": str(epdk_dir),
        "portable_files": len(files),
        "devices": sorted(parsed["pcells"]),
        "compiled": False,
    }
    if compile_oa_db:
        comp = compile_oa(oa_dir, epdk_dir, parsed)
        result.update(comp)
    return result


def audit(epdk_dir: Path, oa_dir: Path | None = None, *, require_compiled: bool = False) -> list[str]:
    """Offline fail-closed audit of an ePDK directory (portable sources + optional OA binaries)."""
    epdk_dir = Path(epdk_dir)
    errs: list[str] = []
    mf_path = epdk_dir / "epdk.json"
    if not mf_path.is_file():
        return [f"missing epdk.json in {epdk_dir}"]
    try:
        mf = json.loads(mf_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [f"invalid epdk.json: {exc}"]

    if mf.get("format") != "openpdk-epdk" or mf.get("version") != FORMAT_VERSION:
        errs.append("epdk.json format/version mismatch")
    lib = mf.get("lib", "")
    if not lib:
        errs.append("epdk.json missing lib name")
        return errs
    expected_files = mf.get("files", {})
    if not isinstance(expected_files, dict) or not expected_files:
        errs.append("epdk.json missing files map")
        return errs

    # Verify every expected portable file exists, matches SHA-256, and has no private paths
    for rel, want_sha in sorted(expected_files.items()):
        fp = epdk_dir / rel
        if not fp.is_file():
            errs.append(f"missing {rel}")
            continue
        raw = fp.read_bytes()
        if _sha256_bytes(raw) != want_sha:
            errs.append(f"digest drift in {rel}")
        try:
            txt = raw.decode("utf-8")
        except UnicodeDecodeError:
            errs.append(f"non-UTF8 portable file {rel}")
            continue
        if _PRIVATE_RE.search(txt):
            errs.append(f"private path leaked in {rel}")

    # Check for unexpected stray portable files
    allowed_portable = set(expected_files) | {"epdk.json"}
    allowed_native = set(native_files(mf.get("devices", []), lib))
    for fp in sorted(epdk_dir.rglob("*")):
        if not fp.is_file():
            continue
        rel = fp.relative_to(epdk_dir).as_posix()
        if rel in allowed_portable:
            continue
        if rel in allowed_native:
            continue
        errs.append(f"unexpected file {rel}")

    if require_compiled:
        for rel in sorted(allowed_native):
            if not (epdk_dir / rel).is_file():
                errs.append(f"missing compiled binary {rel}")

    # If oa_dir provided, verify byte-for-byte reproducibility against oa_dir
    if oa_dir is not None:
        try:
            _, fresh = render_portable(Path(oa_dir))
            for rel in sorted(set(fresh) | set(expected_files) | {"epdk.json"}):
                fp = epdk_dir / rel
                if rel not in fresh:
                    errs.append(f"extra file vs oa source: {rel}")
                elif not fp.is_file() or fp.read_text(encoding="utf-8") != fresh[rel]:
                    errs.append(f"out-of-sync with oa source: {rel}")
        except Exception as exc:
            errs.append(f"re-conversion from oa failed: {exc}")

    return errs


# ---------------------------------------------------------------------------
# 5. Live Empyrean Aether / PCM / gdsOut / emy2netlist / ALPS / Argus verifier
# ---------------------------------------------------------------------------


def verify(epdk_dir: Path, oa_dir: Path | None = None, *, work: Path | None = None) -> dict:
    """Run live end-to-end verification in Empyrean Aether, PCM, ALPS, and Argus.

    Copies the ePDK WITHOUT ``pcell/`` source into an isolated temp workspace to prove
    that ``.pcpcell_<lib>.zip`` evaluates completely standalone.
    """
    epdk_dir = Path(epdk_dir).resolve()
    errs = audit(epdk_dir, oa_dir=oa_dir, require_compiled=True)
    check(not errs, "ePDK offline audit failed: " + "; ".join(errs))

    tools = find_aether_tools()
    for req in ("aetherTclsh", "gdsOut", "emy2netlist", "alps", "argus"):
        check(req in tools, f"Empyrean tool '{req}' not found on PATH")

    mf = json.loads((epdk_dir / "epdk.json").read_text(encoding="utf-8"))
    lib = mf["lib"]
    devices = mf["devices"]
    grid_um = float(mf["grid_um"])
    dbu = int(mf["dbu"])

    own_work = work is None
    base = Path(work) if work else Path(tempfile.mkdtemp(prefix=f"epdk-verify-{lib}-"))
    base.mkdir(parents=True, exist_ok=True)
    checks: dict[str, dict] = {}
    try:
        # Relocate ePDK WITHOUT pcell/ source to verify standalone .pcpcell_<lib>.zip!
        kit = base / "kit"
        kit.mkdir()
        for sub in (lib, "tcl", "models", "Argus", "stream", "TF"):
            if (epdk_dir / sub).is_dir():
                shutil.copytree(epdk_dir / sub, kit / sub)
        for fn in ("lib.defs", "display.drf", "techfile.tf"):
            shutil.copyfile(epdk_dir / fn, kit / fn)

        run_dir = base / "run"
        run_dir.mkdir()
        (run_dir / "worklib").mkdir()
        (run_dir / "lib.defs").write_text(
            f"INCLUDE {kit / 'lib.defs'}\n", encoding="utf-8"
        )

        # Load pcell modules purely in Python (from original epdk_dir/pcell) for exact golden boxes
        import importlib.util

        sys.path.insert(0, str(epdk_dir / "pcell"))
        try:
            pcell_mods = {}
            for dev in devices:
                spec_mod = importlib.util.spec_from_file_location(
                    f"_epdk_pc_{lib}_{dev}", epdk_dir / "pcell" / f"{dev}.py"
                )
                mod = importlib.util.module_from_spec(spec_mod)
                spec_mod.loader.exec_module(mod)
                pcell_mods[dev] = mod
        finally:
            sys.path.pop(0)

        # Determine non-default test parameters per device
        mos_l_default = pcell_mods["nch"].nch.paramTable[1][2]
        min_wf = pcell_mods["nch"].MIN_WF
        mos_w_test = f"{round(max(2.0, 2.0 * min_wf), 6):g}u"
        r_w_test = f"{round(max(1.0, pcell_mods['rpoly'].MIN_RES_W), 6):g}u"
        r_l_test = f"{round(max(4.0, pcell_mods['rpoly'].RES_W * 4.0), 6):g}u"

        # 1. Aether Tcl: tech checks + PCM PCell instantiation + Tcl callbacks + Schematic + Check&Save
        tcl_lines = [
            f"set tech [techOpenTechLib -lib {lib}]",
            'puts "VERIFY_GRID=[techGetMfgGrid -tech $tech]"',
            'puts "VERIFY_VIAS=[techGetAllViaNames -tech $tech]"',
            'puts "VERIFY_GR=[techGetAllGuardRing -tech $tech]"',
            f"dbCreateLib -lib worklib -path ./worklib -attachTechLib {lib}",
        ]
        # Layout cell per device with non-default params
        lay_cases = []
        for dev in devices:
            if dev in ("rpoly",):
                params = [("w", r_w_test), ("l", r_l_test)]
                golden_rects, _ = pcell_mods[dev].compute_geometry(r_w_test, r_l_test)
            elif dev == "mom":
                params = [("l", "4"), ("m", "5"), ("botLayer", "1"), ("topLayer", "3")]
                golden_rects, _ = pcell_mods[dev].compute_geometry("4", "5", "1", "3")
            elif hasattr(pcell_mods[dev], "POLARITY"):
                params = [("we", "4u"), ("le", "2u")]
                golden_rects, _ = pcell_mods[dev].compute_geometry("4u", "2u")
            else:
                params = [("w", mos_w_test), ("l", mos_l_default), ("nf", "2")]
                golden_rects, _ = pcell_mods[dev].compute_geometry(mos_w_test, mos_l_default, "2")
            lay_cases.append((dev, params, golden_rects))
            pstr = " ".join(f"{k} {v}" for k, v in params)
            tcl_lines.extend(
                [
                    f"set cv [dbOpenCV -lib worklib -cell lay_{dev} -view layout -viewType layout -mode w]",
                    f"dbCrtInst -cv $cv -lib {lib} -cell {dev} -view layout -inst I0 -point {{0 0}} -orient R0 -params {{{pstr}}}",
                    "dbSaveCV -cv $cv",
                    "dbCloseCV -cv $cv",
                ]
            )

        # Schematic exercising callbacks + all devices + inverter netlist
        tcl_lines.extend(
            [
                "set scv [dbOpenCV -lib worklib -cell test_inv -view schematic -viewType schematic -mode w]",
                f"set mn [dbCrtInst -cv $scv -lib {lib} -cell nch -view symbol -inst Mn -point {{0 0}} -orient R0]",
                f"dbSetInstParam -inst $mn -paramName w -value {mos_w_test} -evalCallback 1",
                "dbSetInstParam -inst $mn -paramName nf -value 2 -evalCallback 1",
                'puts "CB_MOS_WF=[cdfGet -paramId [dbGetInstParam -inst $mn -param wf] -attr value]"',
                'puts "CB_MOS_W=[cdfGet -paramId [dbGetInstParam -inst $mn -param w] -attr value]"',
                f"set mp [dbCrtInst -cv $scv -lib {lib} -cell pch -view symbol -inst Mp -point {{0 1}} -orient R0]",
                f"dbSetInstParam -inst $mp -paramName w -value {mos_w_test} -evalCallback 1",
                f"set r1 [dbCrtInst -cv $scv -lib {lib} -cell rpoly -view symbol -inst R1 -point {{2 0.5}} -orient R0]",
                "dbSetInstParam -inst $r1 -paramName w -value 0.001u -evalCallback 1",
                'puts "CB_RES_W=[cdfGet -paramId [dbGetInstParam -inst $r1 -param w] -attr value]"',
                f"set c1 [dbCrtInst -cv $scv -lib {lib} -cell mom -view symbol -inst C1 -point {{3 0.5}} -orient R0]",
                "dbSetInstParam -inst $c1 -paramName botLayer -value 1 -evalCallback 1",
                "dbSetInstParam -inst $c1 -paramName topLayer -value 3 -evalCallback 1",
                'puts "CB_MOM_NL=[cdfGet -paramId [dbGetInstParam -inst $c1 -param nlayer] -attr value]"',
                "dbCrtSchWire -cv $scv -point {{-0.25 0} {-0.5 0} {-0.5 1} {-0.25 1}}",
                "dbCrtSchWire -cv $scv -point {{0 0.25} {0 0.75}}",
                "dbCrtSchWire -cv $scv -point {{0 0.5} {2 0.5} {2 0.75}}",
                "dbCrtSchWire -cv $scv -point {{2 0.25} {2 0} {3 0} {3 0.25}}",
                "dbCrtSchWire -cv $scv -point {{3 0.75} {3 1} {0 1.5}}",
                "dbCrtSchWire -cv $scv -point {{0 -0.25} {0 -0.5} {0.25 -0.5} {0.25 0}}",
                "dbCrtSchWire -cv $scv -point {{0 1.25} {0 1.5} {0.25 1.5} {0.25 1}}",
                "dbCrtSchPin -cv $scv -name in -point {-0.5 0.5} -direction input",
                "dbCrtSchPin -cv $scv -name out -point {2 0.5} -direction output",
                "dbCrtSchPin -cv $scv -name vdd -point {0 1.5} -direction inputOutput",
                "dbCrtSchPin -cv $scv -name vss -point {0 -0.5} -direction inputOutput",
                "dbCheckAndSaveDesign -cv $scv",
                "dbCloseCV -cv $scv",
                'puts "AETHER_TCL_OK"',
                "exit",
            ]
        )
        (run_dir / "verify.tcl").write_text("\n".join(tcl_lines) + "\n", encoding="utf-8")
        proc = subprocess.run(
            [tools["aetherTclsh"], "verify.tcl"],
            cwd=run_dir,
            capture_output=True,
            text=True,
            timeout=120,
        )
        tout = proc.stdout + "\n" + proc.stderr
        check(proc.returncode == 0 and "AETHER_TCL_OK" in tout, f"aetherTclsh failed:\n{tout[-2000:]}")

        # Parse tech & callback observations
        m_g = re.search(r"VERIFY_GRID=([0-9.eE+-]+)", tout)
        m_v = re.search(r"VERIFY_VIAS=(.*)", tout)
        m_gr = re.search(r"VERIFY_GR=(.*)", tout)
        vias_found = m_v.group(1).strip().split() if m_v else []
        gr_found = m_gr.group(1).strip().split() if m_gr else []
        check(
            m_g and math.isclose(float(m_g.group(1)), grid_um, rel_tol=1e-6)
            and len(vias_found) >= 7
            and set(gr_found) >= {"NTAP_RING", "PTAP_RING"},
            f"Aether tech verification failed: grid={m_g and m_g.group(1)} vias={vias_found} gr={gr_found}",
        )
        checks["aether_tech"] = {
            "ok": True,
            "grid_um": float(m_g.group(1)),
            "vias": vias_found,
            "guardrings": gr_found,
        }

        m_cb_wf = re.search(r"CB_MOS_WF=(\S+)", tout)
        m_cb_rw = re.search(r"CB_RES_W=(\S+)", tout)
        m_cb_nl = re.search(r"CB_MOM_NL=(\S+)", tout)
        parse_um = pcell_mods["nch"].parse_um
        cb_ok = (
            bool(m_cb_wf)
            and math.isclose(
                parse_um(m_cb_wf.group(1)),
                parse_um(mos_w_test) / 2.0,
                rel_tol=1e-5,
            )
            and bool(m_cb_rw)
            and math.isclose(
                parse_um(m_cb_rw.group(1)),
                pcell_mods["rpoly"].MIN_RES_W,
                rel_tol=1e-5,
            )
            and bool(m_cb_nl)
            and m_cb_nl.group(1) == "3"
        )
        check(
            cb_ok,
            f"Tcl callback verification failed: wf={m_cb_wf and m_cb_wf.group(1)} "
            f"res_w={m_cb_rw and m_cb_rw.group(1)} mom_nl={m_cb_nl and m_cb_nl.group(1)}",
        )
        checks["tcl_callbacks"] = {
            "ok": True,
            "mos_wf": m_cb_wf.group(1),
            "res_clamped_w": m_cb_rw.group(1),
            "mom_nlayer": m_cb_nl.group(1),
        }

        # 2. Export GDS for every PCM PCell via gdsOut and check exact geometry vs golden!
        import klayout.db as kdb

        lmap_by_name = {}
        for line in (kit / lib / f"{lib}.layermap").read_text(encoding="utf-8").splitlines():
            toks = line.split()
            if len(toks) == 4 and toks[1] == "drawing":
                lmap_by_name[toks[0]] = (int(toks[2]), int(toks[3]))

        pcell_results = {}
        for dev, _, golden_rects in lay_cases:
            gds_file = run_dir / f"lay_{dev}.gds"
            gp = subprocess.run(
                [
                    tools["gdsOut"],
                    "-lib",
                    "worklib",
                    "-cell",
                    f"lay_{dev}",
                    "-view",
                    "layout",
                    "-gds",
                    str(gds_file),
                    "-layerMap",
                    str(kit / lib / f"{lib}.layermap"),
                    "-libDefFile",
                    str(run_dir / "lib.defs"),
                ],
                cwd=run_dir,
                capture_output=True,
                text=True,
                timeout=60,
            )
            check(
                gp.returncode == 0 and gds_file.is_file(),
                f"gdsOut failed for {dev}:\n{gp.stdout}\n{gp.stderr}",
            )
            ly = kdb.Layout()
            ly.read(str(gds_file))
            top = ly.top_cell()
            got = []
            for li in ly.layer_indices():
                info = ly.get_info(li)
                it = top.begin_shapes_rec(li)
                while not it.at_end():
                    b = it.shape().bbox().transformed(it.trans())
                    got.append(
                        (
                            info.layer,
                            info.datatype,
                            round(b.left * ly.dbu, 6),
                            round(b.bottom * ly.dbu, 6),
                            round(b.right * ly.dbu, 6),
                            round(b.top * ly.dbu, 6),
                        )
                    )
                    it.next()
            want = sorted(
                (
                    lmap_by_name[lay][0],
                    lmap_by_name[lay][1],
                    round(x1, 6),
                    round(y1, 6),
                    round(x2, 6),
                    round(y2, 6),
                )
                for lay, x1, y1, x2, y2 in golden_rects
            )
            check(
                sorted(got) == want,
                f"PCM PCell GDS mismatch for {dev}: got {len(got)} shapes != want {len(want)}",
            )
            pcell_results[dev] = {"ok": True, "shapes": len(got)}
        checks["pcm_pcells"] = {"ok": True, "devices": pcell_results}

        # 3. Schematic netlisting (Spectre, HSPICE, CDL) via emy2netlist
        nl_results = {}
        for fmt, vl, must_contain in (
            ("spectre", "spectre schematic", ["nch", "pch", "rpoly", "mom", "nf=2", "nlayer=3"]),
            ("hspice", "hspiceD schematic", ["nch", "pch", "rpoly", "mom", "nf=2", "nlayer=3"]),
            ("cdl", "auCdl schematic", ["nch", "pch", "rpoly", "mom", "NLAYER=3"]),
        ):
            out_nl = run_dir / f"test_inv.{fmt}"
            np = subprocess.run(
                [
                    tools["emy2netlist"],
                    "worklib",
                    "test_inv",
                    "schematic",
                    "-t",
                    fmt,
                    "-vl",
                    vl,
                    "-o",
                    str(out_nl),
                ],
                cwd=run_dir,
                capture_output=True,
                text=True,
                timeout=60,
            )
            check(
                np.returncode == 0 and out_nl.is_file(),
                f"emy2netlist -t {fmt} failed:\n{np.stdout}\n{np.stderr}",
            )
            nl_txt = out_nl.read_text(encoding="utf-8")
            for tok in must_contain:
                check(tok in nl_txt, f"emy2netlist -t {fmt} missing {tok!r}:\n{nl_txt}")
            nl_results[fmt] = {"ok": True, "bytes": len(nl_txt)}
        checks["emy2netlist"] = {"ok": True, "formats": nl_results}

        # 4. Live Empyrean ALPS simulation (all process corners in both Spectre & HSPICE modes)
        bjt_devs = [d for d in devices if hasattr(pcell_mods[d], "POLARITY")]
        scs_top = (kit / "models/spectre/toplevel.scs").read_text(encoding="utf-8")
        alps_corners = [
            c for c in re.findall(r"^section\s+(\w+)", scs_top, re.M) if c != "mc"
        ]
        alps_results = {}
        for mode in ("spectre", "hspice"):
            corner_ok = []
            for cname in alps_corners:
                if mode == "spectre":
                    bjt_scs = ""
                    for bd in bjt_devs:
                        sign = 1.0 if pcell_mods[bd].POLARITY == "npn" else -1.0
                        bjt_scs += (
                            f"Vc_{bd} (vc_{bd} 0) vsource dc={sign * 0.8:g}\n"
                            f"Vb_{bd} (vb_{bd} 0) vsource dc={sign * 0.7:g}\n"
                            f"Q_{bd} (vc_{bd} vb_{bd} 0) {bd} we=4u le=2u m=1\n"
                        )
                    deck_name = f"sim_scs_{cname}.scs"
                    deck = (
                        f'simulator lang=spectre\n'
                        f'include "{kit / "models/spectre/toplevel.scs"}" section={cname}\n'
                        f"Vdd (vdd 0) vsource dc=1.0\nVin (in 0) vsource dc=0.5\n"
                        f"Mn (out in 0 0) nch w={mos_w_test} l={mos_l_default} nf=2 m=1\n"
                        f"Mp (out in vdd vdd) pch w={mos_w_test} l={mos_l_default} nf=1 m=1\n"
                        f"R1 (out rn) rpoly w={r_w_test} l={r_l_test} m=1\n"
                        f"C1 (rn 0) mom l_um=4 nfinger=5 nlayer=3\n"
                        f"{bjt_scs}dcOp dc\n"
                    )
                else:
                    bjt_hsp = ""
                    for bd in bjt_devs:
                        sign = 1.0 if pcell_mods[bd].POLARITY == "npn" else -1.0
                        bjt_hsp += (
                            f"Vc_{bd} vc_{bd} 0 {sign * 0.8:g}\n"
                            f"Vb_{bd} vb_{bd} 0 {sign * 0.7:g}\n"
                            f"XQ_{bd} vc_{bd} vb_{bd} 0 {bd} we=4u le=2u m=1\n"
                        )
                    deck_name = f"sim_hsp_{cname}.sp"
                    deck = (
                        f'* ALPS HSPICE check ({cname})\n'
                        f'.lib "{kit / "models/hspice" / (lib + ".lib")}" {cname}\n'
                        f"Vdd vdd 0 1.0\nVin in 0 0.5\n"
                        f"Mn out in 0 0 nch w={mos_w_test} l={mos_l_default} nf=2 m=1\n"
                        f"Mp out in vdd vdd pch w={mos_w_test} l={mos_l_default} nf=1 m=1\n"
                        f"XR1 out rn rpoly w={r_w_test} l={r_l_test} m=1\n"
                        f"XC1 rn 0 mom l_um=4 nfinger=5 nlayer=3\n"
                        f"{bjt_hsp}.op\n.end\n"
                    )
                df = run_dir / deck_name
                df.write_text(deck, encoding="utf-8")
                ap = subprocess.run(
                    [tools["alps"], deck_name, "-log", f"alps_{mode}_{cname}.log"],
                    cwd=run_dir,
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
                aout = ap.stdout + "\n" + ap.stderr
                check(
                    ap.returncode == 0 and "0 error(s)" in aout,
                    f"ALPS {mode} ({cname}) simulation failed:\n{aout[-2000:]}",
                )
                corner_ok.append(cname)
            alps_results[mode] = {"ok": True, "corners": corner_ok}
        checks["alps_sim"] = {"ok": True, "modes": alps_results}

        # 5. Live Empyrean Argus DRC (all 44 rules clean + negative control) & LVS (PASS 1V1)
        # Covers rpoly, 3-layer stacked mom, multi-finger nch+PTAP, and multi-finger pch_lvt+NTAP!
        argus_dir = run_dir / "argus_run"
        argus_dir.mkdir()
        drc_src = (kit / "Argus" / "DRC" / f"{lib}.drc").read_text(encoding="utf-8")
        lvs_src = (kit / "Argus" / "LVS" / f"{lib}.lvs").read_text(encoding="utf-8")
        empty_sp = (
            (kit / "Argus" / "LVS" / "empty_subckt.sp").read_text(encoding="utf-8")
            if (kit / "Argus" / "LVS" / "empty_subckt.sp").is_file()
            else ""
        )
        drc_lim = {
            m.group(1): float(m.group(2))
            for m in re.finditer(
                r"RULE\s+([A-Z0-9_.]+)\s*\{[^}]*?(?:<|by)\s*([0-9.]+)", drc_src
            )
        }

        def snap_u(val: float) -> float:
            q = val / grid_um
            return round(math.ceil(q - 1e-9) * grid_um, 9)

        def box_db(x1: float, y1: float, x2: float, y2: float):
            return kdb.Box(
                round(x1 * dbu), round(y1 * dbu), round(x2 * dbu), round(y2 * dbu)
            )

        def add_rect(tc, ly, lname: str, x1: float, y1: float, x2: float, y2: float):
            g, dt = lmap_by_name[lname]
            tc.shapes(ly.layer(g, dt)).insert(box_db(x1, y1, x2, y2))

        def add_label(tc, ly, lname: str, txt: str, x: float, y: float):
            g = lmap_by_name[lname][0]
            tc.shapes(ly.layer(g, 2)).insert(
                kdb.Text(txt, kdb.Trans(round(x * dbu), round(y * dbu)))
            )

        def build_mos_bulk_gds(dev_name: str, is_pmos: bool, out_gds: Path):
            mod = pcell_mods[dev_name]
            lv = mod.parse_um(mos_l_default)
            wf = mod.snap(mod.parse_um(mos_w_test) / 2.0, grid_um)
            od_len = round(2.0 * mod.SD_END + 2.0 * lv + mod.SD_MID, 9)
            nct = max(1, int(math.floor((wf - 2.0 * mod.OD_ENC_CT + mod.CT_S + 1e-9) / mod.CT_PITCH)))
            span = round(mod.CT_W + (nct - 1) * mod.CT_PITCH, 9)
            y0 = mod.snap((wf - span) / 2.0, grid_um)
            if y0 < mod.OD_ENC_CT - 1e-9:
                y0 = mod.OD_ENC_CT
            y_lo = round(y0 - mod.M1_ENC_CT, 9)
            y_hi = round(y0 + span + mod.M1_ENC_CT, 9)

            ly = kdb.Layout()
            ly.read(str(run_dir / f"lay_{dev_name}.gds"))
            tc = ly.top_cell()
            tc.flatten(True)

            m1_w = drc_lim["M1.W"]
            m1_s = drc_lim["M1.S"]
            od_w = drc_lim["OD.W"]
            od_s = drc_lim["OD.S"]
            po_enc_ct = drc_lim["PO.ENC.CT"]
            np_enc = drc_lim["NP.ENC.OD"]
            pp_enc = drc_lim["PP.ENC.OD"]
            np_w = drc_lim["NP.W"]
            pp_w = drc_lim["PP.W"]
            nw_enc = drc_lim["NW.ENC.OD"]
            nw_w = drc_lim["NW.W"]

            # 1) Gate bridge + gate contact on PO -> M1 labeled "g"
            gx0 = round(mod.SD_END, 9)
            gx1 = round(mod.SD_END + lv + mod.SD_MID, 9)
            gxc = mod.snap((gx0 + gx1 + lv) / 2.0, grid_um)
            po_pad_h = snap_u(max(mod.PO_W, mod.CT_W + 2.0 * po_enc_ct))
            m1_pad_h = snap_u(max(m1_w, mod.CT_W + 2.0 * mod.M1_ENC_CT))
            half_po_pad = snap_u(po_pad_h / 2.0)
            half_m1_pad = snap_u(m1_pad_h / 2.0)
            half_ct = round(mod.CT_W / 2.0, 9)
            ct_cy = snap_u(
                max(
                    wf + mod.PO_EXT_OD + half_po_pad,
                    y_hi + m1_s + half_m1_pad + grid_um,
                    y0 + span + mod.CT_S + half_ct + grid_um,
                )
            )
            add_rect(tc, ly, "PO", gx0, wf, gx0 + lv, ct_cy + half_po_pad)
            add_rect(tc, ly, "PO", gx1, wf, gx1 + lv, ct_cy + half_po_pad)
            add_rect(
                tc,
                ly,
                "PO",
                min(gx0, gxc - half_po_pad),
                ct_cy - half_po_pad,
                max(gx1 + lv, gxc + half_po_pad),
                ct_cy + half_po_pad,
            )
            add_rect(tc, ly, "CT", gxc - half_ct, ct_cy - half_ct, gxc + half_ct, ct_cy + half_ct)
            add_rect(
                tc,
                ly,
                "M1",
                gxc - half_m1_pad,
                ct_cy - half_m1_pad,
                gxc + half_m1_pad,
                ct_cy + half_m1_pad,
            )
            add_label(tc, ly, "M1", "g", gxc, ct_cy)

            # 2) Source bridge connecting outer M1 bars (i=0 and i=2) below drain bar (i=1)
            xc0 = mod.CT_END_CENTER
            xc1 = round(mod.SD_END + lv + mod.SD_MID / 2.0, 9)
            xc2 = round(od_len - mod.CT_END_CENTER, 9)
            s_top = round(y_lo - m1_s, 9)
            s_bot = round(s_top - m1_w, 9)
            add_rect(tc, ly, "M1", xc0 - mod.HALF_BAR, s_bot, xc0 + mod.HALF_BAR, y_lo)
            add_rect(tc, ly, "M1", xc2 - mod.HALF_BAR, s_bot, xc2 + mod.HALF_BAR, y_lo)
            add_rect(tc, ly, "M1", xc0 - mod.HALF_BAR, s_bot, xc2 + mod.HALF_BAR, s_top)
            add_label(tc, ly, "M1", "s", xc1, (s_bot + s_top) / 2.0)
            add_label(tc, ly, "M1", "d", xc1, wf / 2.0)

            # 3) Physical substrate/well tap to the left, clearing device implant cleanly
            tap_imp = "NP" if is_pmos else "PP"
            tap_imp_enc = np_enc if is_pmos else pp_enc
            tap_imp_w = np_w if is_pmos else pp_w
            dev_imp_enc = pp_enc if is_pmos else np_enc
            half_tap_od = snap_u(max(od_w, mod.CT_W + 2.0 * mod.OD_ENC_CT) / 2.0)
            half_tap_imp = snap_u(max(tap_imp_w / 2.0, half_tap_od + tap_imp_enc))
            half_tap_m1 = snap_u(max(m1_w, mod.CT_W + 2.0 * mod.M1_ENC_CT) / 2.0)
            gap = snap_u(max(od_s, m1_s, dev_imp_enc + tap_imp_enc) + 2.0 * grid_um)
            x_tap = round(-dev_imp_enc - gap - half_tap_imp, 9)
            y_tap = mod.snap(wf / 2.0, grid_um)
            add_rect(tc, ly, "CT", x_tap - half_ct, y_tap - half_ct, x_tap + half_ct, y_tap + half_ct)
            add_rect(tc, ly, "OD", x_tap - half_tap_od, y_tap - half_tap_od, x_tap + half_tap_od, y_tap + half_tap_od)
            add_rect(tc, ly, "M1", x_tap - half_tap_m1, y_tap - half_tap_m1, x_tap + half_tap_m1, y_tap + half_tap_m1)
            add_rect(tc, ly, tap_imp, x_tap - half_tap_imp, y_tap - half_tap_imp, x_tap + half_tap_imp, y_tap + half_tap_imp)
            if is_pmos:
                # Extend shared NW well cleanly across both pch and its NTAP
                nw_x1 = round(x_tap - max(half_tap_od + nw_enc, nw_w / 2.0), 9)
                nw_y1 = round(min(-nw_enc, y_tap - max(half_tap_od + nw_enc, nw_w / 2.0)), 9)
                nw_y2 = round(max(wf + nw_enc, y_tap + max(half_tap_od + nw_enc, nw_w / 2.0)), 9)
                add_rect(tc, ly, "NW", nw_x1, nw_y1, round(od_len + nw_enc, 9), nw_y2)
            add_label(tc, ly, "M1", "b", x_tap, y_tap)
            ly.write(str(out_gds))

        argus_results = {}
        # Build positive DRC + LVS test cases: rpoly, mom3, multi-finger nch+PTAP, multi-finger pch_lvt+NTAP
        nch_bulk_gds = argus_dir / "lay_nch_bulk.gds"
        build_mos_bulk_gds("nch", False, nch_bulk_gds)
        pch_lvt_bulk_gds = argus_dir / "lay_pch_lvt_bulk.gds"
        build_mos_bulk_gds("pch_lvt", True, pch_lvt_bulk_gds)

        argus_cases = [
            (
                "rpoly",
                run_dir / "lay_rpoly.gds",
                "lay_rpoly",
                [
                    ("a", "M1", -pcell_mods["rpoly"].RES_CT_OFF, float(r_w_test.rstrip("u")) / 2.0),
                    ("b", "M1", float(r_l_test.rstrip("u")) + pcell_mods["rpoly"].RES_CT_OFF, float(r_w_test.rstrip("u")) / 2.0),
                ],
                f".SUBCKT lay_rpoly a b\nRR1 a b $[rpoly] $W={r_w_test} $L={r_l_test} M=1\n.ENDS lay_rpoly\n",
            ),
            (
                "mom3",
                run_dir / "lay_mom.gds",
                "lay_mom",
                [
                    ("a", "M1", pcell_mods["mom"].FW / 2.0, pcell_mods["mom"].FW / 2.0),
                    ("b", "M1", pcell_mods["mom"].FW / 2.0, 4.0 + pcell_mods["mom"].PITCH + pcell_mods["mom"].FW / 2.0),
                ],
                f"{empty_sp}\n.SUBCKT lay_mom a b\nXC1 a b / mom L_UM=4 NFINGER=5 NLAYER=3\n.ENDS lay_mom\n",
            ),
            (
                "nch_bulk_nf2",
                nch_bulk_gds,
                "lay_nch",
                [],
                f".SUBCKT lay_nch d g s b\nMn d g s b nch W={mos_w_test} L={mos_l_default}\n.ENDS lay_nch\n",
            ),
            (
                "pch_lvt_bulk_nf2",
                pch_lvt_bulk_gds,
                "lay_pch_lvt",
                [],
                f".SUBCKT lay_pch_lvt d g s b\nMp d g s b pch_lvt W={mos_w_test} L={mos_l_default}\n.ENDS lay_pch_lvt\n",
            ),
        ]
        for bd in bjt_devs:
            _, bpins = pcell_mods[bd].compute_geometry("4u", "2u")
            blabels = []
            for pname in ("C", "B", "E"):
                _, x1, y1, x2, y2 = bpins[pname][0]
                blabels.append((pname.lower(), "M1", (x1 + x2) / 2.0, (y1 + y2) / 2.0))
            argus_cases.append(
                (
                    f"bjt_{bd}",
                    run_dir / f"lay_{bd}.gds",
                    f"lay_{bd}",
                    blabels,
                    f".SUBCKT lay_{bd} b c e\nQDUT c b e {bd} M=1 $EA=8\n.ENDS lay_{bd}\n",
                )
            )

        for case_name, gds_in, top_name, labels, cdl_body in argus_cases:
            cdir = argus_dir / case_name
            cdir.mkdir()
            ly = kdb.Layout()
            ly.read(str(gds_in))
            tc = ly.top_cell()
            tc.flatten(True)
            for txt, lay, lx, ly_u in labels:
                add_label(tc, ly, lay, txt, lx, ly_u)
            ly.write(str(cdir / "layout.gds"))
            (cdir / "source.cdl").write_text(cdl_body, encoding="utf-8")

            # Run Argus DRC
            (cdir / "run.drc").write_text(
                drc_src.replace('top_cell "TOP"', f'top_cell "{top_name}"'),
                encoding="utf-8",
            )
            dp = subprocess.run(
                [tools["argus"], "-drc", "run.drc"],
                cwd=cdir,
                capture_output=True,
                text=True,
                timeout=60,
            )
            dsum = (cdir / "drc.sum").read_text(encoding="utf-8") if (cdir / "drc.sum").is_file() else ""
            check(
                dp.returncode == 0 and "ALL DRC Results:                 0" in dsum,
                f"Argus DRC failed for {case_name}:\n{dsum}\n{dp.stdout}\n{dp.stderr}",
            )

            # Run Argus LVS
            (cdir / "run.lvs").write_text(
                lvs_src.replace('top_cell "TOP"', f'top_cell "{top_name}"'),
                encoding="utf-8",
            )
            lp = subprocess.run(
                [tools["argus"], "-lvs", "run.lvs"],
                cwd=cdir,
                capture_output=True,
                text=True,
                timeout=60,
            )
            lrep = (cdir / "lvs.rep").read_text(encoding="utf-8") if (cdir / "lvs.rep").is_file() else ""
            check(
                lp.returncode == 0 and "PASS" in lrep and "1V1" in lrep,
                f"Argus LVS failed for {case_name}:\n{lrep[:1500]}\n{lp.stdout}\n{lp.stderr}",
            )
            argus_results[case_name] = {"drc_results": 0, "lvs": "PASS 1V1", "ok": True}

        # Negative DRC control: narrow M1 bar (< M1.W) MUST trigger RULE M1.W
        neg_dir = argus_dir / "drc_neg_m1w"
        neg_dir.mkdir()
        nly = kdb.Layout()
        nly.dbu = 1.0 / dbu
        ntc = nly.create_cell("neg_m1w")
        bad_w = round(drc_lim["M1.W"] - 2.0 * grid_um, 9)
        add_rect(ntc, nly, "M1", 0.0, 0.0, bad_w, round(drc_lim["M1.W"] * 3.0, 9))
        nly.write(str(neg_dir / "layout.gds"))
        (neg_dir / "run.drc").write_text(
            drc_src.replace('top_cell "TOP"', 'top_cell "neg_m1w"'),
            encoding="utf-8",
        )
        ndp = subprocess.run(
            [tools["argus"], "-drc", "run.drc"],
            cwd=neg_dir,
            capture_output=True,
            text=True,
            timeout=60,
        )
        ndsum = (neg_dir / "drc.sum").read_text(encoding="utf-8") if (neg_dir / "drc.sum").is_file() else ""
        check(
            ndp.returncode == 0 and bool(re.search(r"RULE NAME M1\.W\s+-+\s+Result Count = [1-9]", ndsum)),
            f"Argus negative DRC control failed to flag M1.W:\n{ndsum}",
        )
        argus_results["drc_neg_m1w"] = {"m1_w_flagged": True, "ok": True}
        checks["argus_drc_lvs"] = {"ok": True, "cases": argus_results}

        return {
            "lib": lib,
            "ok": True,
            "standalone_pcpcell_zip": True,
            "checks": checks,
        }
    finally:
        if own_work:
            shutil.rmtree(base, ignore_errors=True)


def command(pdk: Path, args) -> None:
    """CLI handler for `python3 -m sdk epdk <pdk> [--out DIR] [--check | --verify | --no-compile] [--json]`."""
    oa_dir = pdk / "oa"
    target = args.out.resolve() if args.out else (pdk / "epdk")
    if args.check:
        errs = audit(target, oa_dir=oa_dir if oa_dir.is_dir() else None)
        res = {"pdk": pdk.name, "epdk_dir": str(target), "ok": not errs, "errors": errs}
        if args.json:
            print(json.dumps(res, indent=2, ensure_ascii=False))
        elif errs:
            print(f"ePDK audit failed ({len(errs)} issues):", *errs, sep="\n")
        else:
            print(f"ePDK offline audit passed ({pdk.name}): {target}")
        if errs:
            raise SystemExit(1)
        return
    if args.verify:
        if not target.is_dir():
            convert(oa_dir, target, compile_oa_db=True)
        res = verify(target, oa_dir=oa_dir)
        if args.json:
            print(json.dumps(res, indent=2, ensure_ascii=False))
        else:
            summary = ", ".join(
                f"{k}={'PASS' if v.get('ok') else 'FAIL'}"
                for k, v in res["checks"].items()
            )
            print(f"ePDK live verification passed ({pdk.name}): {summary}")
        return
    res = convert(oa_dir, target, compile_oa_db=not args.no_compile)
    errs = audit(target, oa_dir=oa_dir, require_compiled=not args.no_compile)
    check(not errs, "ePDK self-check failed: " + "; ".join(errs))
    if args.json:
        print(json.dumps(res, indent=2, ensure_ascii=False))
    else:
        mode = "compiled OA/PCM" if res["compiled"] else "portable sources only"
        print(f"ePDK converted ({pdk.name}, {mode}): {target}")
