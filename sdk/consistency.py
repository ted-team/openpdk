"""Independent contracts for the SDK's generated SKILL, CDF callbacks, technology, and decks."""
import json
import re
from collections import Counter

from . import geom, schematic, technology
from .spec import model, mos_card
from .technology import resolve


def definitions(spec):
    """Expose unified CDF, PCell, and netlist contracts for every declared device."""
    m = geom.metrics(spec)
    result = {}

    def add(name, kind, item):
        cap = kind == "c"
        mos = kind in ("n", "p")
        cdf_defs = dict(schematic.defaults(kind, spec))
        params = {}
        for key, cdf_val in cdf_defs.items():
            is_int = key in ("nf", "m", "botLayer", "topLayer", "nlayer")
            net_key = (
                {"l": "l_um", "m": "nfinger", "nlayer": "nlayer"}.get(key, key)
                if cap
                else key
            )
            params[key] = dict(
                type="int" if is_int else "float",
                default=int(cdf_val) if is_int else geom.parse_um(cdf_val),
                unit="layer" if key in ("botLayer", "topLayer", "nlayer") else ("count" if is_int else "um"),
                cdf=cdf_val,
                netlist=net_key,
            )
        pcell_keys = (
            ("l", "m", "botLayer", "topLayer")
            if cap
            else (("w", "l", "nf") if mos else ("w", "l"))
        )
        pcell_params = {k: cdf_defs[k] for k in pcell_keys}
        layout_terms = (
            (["D", "G", "S", "B"] if kind == "p" else ["D", "G", "S"])
            if mos
            else ["A", "B"]
        )
        result[name] = dict(
            kind=kind,
            terminals=list("DGSB" if mos else "AB"),
            layout_terminals=layout_terms,
            parameters=params,
            pcell_params=pcell_params,
            marker=item["marker"],
            corners=list(spec["corners"]),
            views=["layout"]
            + (["symbol", "spectre", "auCdl", "auLvs"] if spec["schematic"] else []),
            model=item.copy(),
        )

    for vt, item in spec["mos"].items():
        for pol in "np":
            add(model(pol, vt), pol, item)
    for group, kind in (("resistors", "r"), ("capacitors", "c")):
        for name, item in spec[group].items():
            add(name, kind, item)
    return result


def _model(dev, name, c, spice, scs, spec):
    m = geom.metrics(spec)
    kind, d = dev["kind"], dev["model"]
    if kind in ("n", "p"):
        native = mos_card(name, kind, d, c)
    elif kind == "r":
        r = f"{d['sheet'] * c['r']:g}"
        native = f"subckt {name} (a b)\nparameters w=1u l=4u\nRpoly (a b) resistor r=({r}*l/w)\nends {name}"
    else:
        cap = f"nlayer*(nfinger-1)*(l_um-{m['mom_fw']:g})*{d['edge_ff_um']}e-15"
        native = f"subckt {name} (a b)\nparameters l_um=4 nfinger=4 nlayer=1\nCmom (a b) capacitor c={cap}\nends {name}"

    def matches(text, template):
        defs = re.findall(r"(?im)^\s*\.?(?:model|subckt)\s+(\w+)", text)
        return defs.count(name) == 1 and "\n" + template + "\n" in "\n" + text + "\n"

    return matches(spice if kind in ("n", "p") else scs, native)


def _views(dev, name, lib, block):
    terms = dev["terminals"]
    params = dev["parameters"]
    pins = re.findall(r'dbCreateTerm\(net "(\w+)" "inputOutput"\)', block)
    prefix = {"r": "R", "c": "X"}.get(dev["kind"], "M")
    symbol = (
        f'dbOpenCellViewByType("{lib}" "{name}" view "schematicSymbol" "w")' in block
        and 'foreach(view \'("symbol" "spectre" "auCdl" "auLvs")' in block
        and pins == terms == re.findall(r'dbMakeNet\(cv "(\w+)"\)', block)
        and f'dbReplaceProp(cv "instNamePrefix" "string" "{prefix}")' in block
        and block.count("dbCreatePin(net fig)") == len(terms)
        and "dbCreateLine(" in block
    )
    values = re.findall(
        r'cdfCreateParam\(cdf \?name "(\w+)" \?type "string" \?defValue "([^"]+)"',
        block,
    )
    expected = [("model", name)] + [(k, p["cdf"]) for k, p in params.items()]
    cdf = values == expected and "cdfSaveCDF(cdf)" in block and "?callback" in block
    cap = dev["kind"] == "c"
    mos = dev["kind"] in ("n", "p")
    if mos:
        sp_keys, sp_map = "w l nf m", "nil"
        cdl_keys, cdl_map = "L W M", "(nil L l W w M m)"
    elif dev["kind"] == "r":
        sp_keys, sp_map = "w l m", "nil"
        cdl_keys, cdl_map = "L W M", "(nil L l W w M m)"
    else:
        sp_keys, sp_map = "l_um nfinger nlayer", "(nil l_um l nfinger m)"
        cdl_keys, cdl_map = "L_UM NFINGER NLAYER", "(nil L_UM l NFINGER m NLAYER nlayer)"
    valid = "cdf~>simInfo=" in block
    for view in dev["views"][2:]:
        lines = [
            s.strip() for s in block.splitlines() if s.strip().startswith(view + " ")
        ]
        keys, prop = (sp_keys, sp_map) if view == "spectre" else (cdl_keys, cdl_map)
        field = "componentName" if view == "spectre" else "modelName"
        name_prefix = "" if view == "spectre" else prefix
        valid &= len(lines) == 1 and all(
            item in lines[0]
            for item in (
                f'namePrefix "{name_prefix}"',
                "termOrder (" + " ".join(terms) + ")",
                f'{field} "{name}"',
                f"instParameters ({keys}) propMapping {prop})",
            )
        )
    return symbol, cdf, valid


def _tech(spec, lib, read, report):
    tf = read("tech.tf")
    t = spec["technology"]
    layers = spec["layers"]
    entries = re.findall(r"\( (\w+) (\d+) (\w+) \)", tf)
    valid = entries == [(k, str(i), k) for i, k in enumerate(layers, 1)] and all(
        f"( {k} drawing )" in tf for k in layers
    )
    if t:
        routes, vias = resolve(spec)
        valid &= (
            f'(maskLayout "micron" {t["dbu"]})' in tf
            and f'mfgGridResolution( ({t["grid_um"]}) )' in tf
        )
        for k, r in routes.items():
            valid &= all(
                term in tf
                for term in (
                    f'("{k}" "{r["direction"]}")',
                    f'(minWidth "{k}" {r["width"]:g})',
                    f'(minSpacing "{k}" {r["spacing"]:g})',
                )
            )
        for key, v in vias.items():
            w, s, x, y = (v[k] for k in ("width", "spacing", "lower", "upper"))
            valid &= (
                f'({key} {v["bottom"]} {v["top"]} ("{v["cut"]}" {w:g} {w:g}) (1 1 ({s:g} {s:g})) ({x:g} {x:g}) ({y:g} {y:g})'
                in tf
            )
        for cname, _ in technology.contact_vias(spec):
            valid &= f"({cname} " in tf
        from .display import render, from_spec

        pl_layers = set(technology.pin_label_layers(spec))
        mapping = []
        for k in layers:
            g, d = t["display"][k][:2]
            mapping.append(f"{k} drawing {g} {d}")
            if k in pl_layers:
                mapping.append(f"{k} pin {g} 1")
                mapping.append(f"{k} label {g} 2")
        drf, bindings = render(from_spec(spec, lib))
        display_ok = (
            read("display.drf") == drf
            and bindings in tf
            and tf.count("techDisplays(") == 1
        )
        report(
            "@tech",
            "layermap",
            sorted(mapping) == sorted(read("layermap").splitlines()),
            "GDS 层号、datatype 及 pin/label 映射",
        )
        report("@tech", "display", display_ok, "显示包、颜色和填充")
    else:
        for key in ("layermap", "display"):
            report("@tech", key, None, "未启用技术模块")
    report("@tech", "tech", valid, "tech.tf 图层、网格、标准通孔及布线约束")


def inspect(spec, lib, folder):
    """Read only the given directory. Missing or unreadable inputs fail closed."""
    rows = []

    def report(scope, key, ok, desc):
        status = "na" if ok is None else "pass" if ok else "fail"
        rows.append(
            dict(
                scope=scope,
                check=key,
                status=status,
                detail=desc + (" 不匹配或缺失" if status == "fail" else ""),
            )
        )

    def read(name):
        try:
            return (folder / name).read_text()
        except (OSError, UnicodeError):
            return ""

    try:
        manifest = json.loads(read("manifest.json"))
    except ValueError:
        manifest = None
    report("@pdk", "manifest", manifest == spec, "请求与 manifest.json")
    _tech(spec, lib, read, report)
    il = read("build.il")
    cb = read("callbacks.il")
    devices = definitions(spec)
    header = rf'pcDefinePCell\(list\(ddGetObj\("{lib}"\) "(\w+)" "layout"\)'
    cdf_header = rf'cdf=cdfCreateBaseCellCDF\(ddGetObj\("{lib}" "(\w+)"\)\)'
    names = list(devices)
    inventory = (
        il.count("pcDefinePCell(") == len(names)
        and il.count("cdfCreateBaseCellCDF(")
        == (len(names) if spec["schematic"] else 0)
        and all(fn in cb for fn in ("opdkMosCB", "opdkResCB", "opdkMomCB"))
        and all(
            Counter(re.findall(pattern, il)) == Counter(target)
            for pattern, target in (
                (header, names),
                (cdf_header, names if spec["schematic"] else []),
            )
        )
    )
    report("@pdk", "inventory", inventory, "PCell、CDF 与回调清单及重复声明")
    chunks = re.split(cdf_header, il.partition(" close(views)")[0])
    blocks = dict(zip(chunks[1::2], chunks[2::2]))
    for name, dev in devices.items():
        signature = " ".join(
            f'({key} "{val}")' for key, val in dev["pcell_params"].items()
        )
        pcell = (
            f'pcDefinePCell(list(ddGetObj("{lib}") "{name}" "layout")\n   ({signature})'
        )
        report(name, "pcell", il.count(pcell) == 1, "layout 参数名、类型与默认值")
        flags = (
            _views(dev, name, lib, blocks.get(name, ""))
            if spec["schematic"]
            else [None] * 3
        )
        for key, ok, desc in zip(
            ("symbol", "cdf", "views"),
            flags,
            ("符号、网络和引脚", "CDF 默认值、单位与回调", "停止视图端口顺序、模型及参数映射"),
        ):
            report(name, key, ok, desc if ok is not None else "未启用原理图模块")
    for corner, c in spec["corners"].items():
        spice, scs = (read(corner + ext) for ext in (".sp", ".scs"))
        linked = f'include "{corner}.sp"' in scs.splitlines()
        for name, dev in devices.items():
            valid = linked and _model(dev, name, c, spice, scs, spec)
            report(name, "model." + corner, valid, corner + " 角模型定义及已启用的 Spectre 引用")
    return rows
