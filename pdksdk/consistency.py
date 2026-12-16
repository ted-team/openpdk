"""Independent contracts for the SDK's generated SKILL and deck dialects.

Static checks concern the emitted source. OA evaluation is verified separately.
"""
import json
import re
from collections import Counter

from .spec import model
from .technology import resolve


def definitions(spec):
    """Expose layout defaults (um or count) alongside CDF and netlist values."""
    result = {}

    def add(name, kind, item):
        cap = kind == "c"
        mos = kind in ("n", "p")
        params = {}
        dims = {"l": 4.0, "m": 4} if cap else {"w": 1.0, "l": 0.2 if mos else 4.0}
        for key, value in dims.items():
            params[key] = dict(
                type="int" if key == "m" else "float",
                default=value,
                unit="count" if key == "m" else "um",
                cdf=f"{value:g}" + ("" if cap else "u"),
                netlist={"l": "l_um", "m": "nfinger"}[key] if cap else key,
            )
        result[name] = dict(
            kind=kind,
            terminals=list("DGSB" if mos else "AB"),
            parameters=params,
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


def _model(dev, name, c, deck, spice, scs):
    kind, d = dev["kind"], dev["model"]
    if kind in ("n", "p"):
        v = (d["vto"] + c["dv"]) * (1 if kind == "n" else -1)
        kp = c["kp"] * (100 if kind == "n" else 50)
        expected = f".model {name} {kind}mos level=1 vto={v:g} kp={kp:g}u lambda=0.02"
        native = expected
    elif kind == "r":
        r = f"{d['sheet'] * c['r']:g}"
        expected = f".model {name} R rsh={r}"
        native = f"subckt {name} (a b)\nparameters w=1u l=4u\nRpoly (a b) resistor r={r}*l/w\nends {name}"
    else:
        cap = f"(nfinger-1)*(l_um-0.4)*{d['edge_ff_um']}e-15"
        expected = f".subckt {name} a b params: l_um=4 nfinger=4\nCmom a b {{{cap}}}\n.ends {name}"
        native = f"subckt {name} (a b)\nparameters l_um=4 nfinger=4\nCmom (a b) capacitor c={cap}\nends {name}"

    def matches(text, template):
        definitions = re.findall(r"(?im)^\s*\.?(?:model|subckt)\s+(\w+)", text)
        return (
            definitions.count(name) == 1
            and "\n" + template + "\n" in "\n" + text + "\n"
        )

    return matches(deck, expected) and (
        "symbol" not in dev["views"]
        or matches(spice if kind in ("n", "p") else scs, native)
    )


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
    cdf = values == expected and "cdfSaveCDF(cdf)" in block
    cap = dev["kind"] == "c"
    netkeys = " ".join(p["netlist"] for p in params.values())
    mapping = "(nil l_um l nfinger m)" if cap else "nil"
    valid = "cdf~>simInfo=" in block
    for view in dev["views"][2:]:
        lines = [
            s.strip() for s in block.splitlines() if s.strip().startswith(view + " ")
        ]
        keys, prop = netkeys, mapping
        if view == "auCdl":
            keys = "L_UM NFINGER" if cap else "L W"
            prop = "(nil L_UM l NFINGER m)" if cap else "(nil L l W w)"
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


def _tech(spec, read, report):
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
                    f'(minWidth "{k}" {r["width"]})',
                    f'(minSpacing "{k}" {r["spacing"]})',
                )
            )
        for key, v in vias.items():
            w, s, x, y = (v[k] for k in ("width", "spacing", "lower", "upper"))
            valid &= (
                f'({key} {v["bottom"]} {v["top"]} ("{v["cut"]}" {w} {w}) (1 1 ({s} {s})) ({x} {x}) ({y} {y})'
                in tf
            )
        mapping, drf = [], read("display.drf")
        display = True
        for k, (layer, dt, color, pattern) in t["display"].items():
            mapping.append(f"{k} drawing {layer} {dt}")
            rgb = " ".join(map(str, bytes.fromhex(color[1:])))
            fill = dict(stripe="opdkStripe", solid="solid", outline="opdkEmpty")[
                pattern
            ]
            display &= (
                f"(display opdk_{k} {rgb})" in drf
                and f"(display opdk_{k} {fill} solid opdk_{k} opdk_{k})" in drf
                and f"({k} drawing opdk_{k} " in tf
            )
        report(
            "@tech",
            "layermap",
            sorted(mapping) == sorted(read("layermap").splitlines()),
            "GDS 层号和 datatype",
        )
        report("@tech", "display", display, "显示包、颜色和填充")
    else:
        for key in ("layermap", "display"):
            report("@tech", key, None, "未启用技术模块")
    report("@tech", "tech", valid, "tech.tf 图层、网格及已启用的布线和通孔约束")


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
    _tech(spec, read, report)
    il = read("build.il")
    devices = definitions(spec)
    header = rf'pcDefinePCell\(list\(ddGetObj\("{lib}"\) "(\w+)" "layout"\)'
    cdf_header = rf'cdf=cdfCreateBaseCellCDF\(ddGetObj\("{lib}" "(\w+)"\)\)'
    names = list(devices)
    inventory = (
        il.count("pcDefinePCell(") == len(names)
        and il.count("cdfCreateBaseCellCDF(")
        == (len(names) if spec["schematic"] else 0)
        and all(
            Counter(re.findall(pattern, il)) == Counter(target)
            for pattern, target in (
                (header, names),
                (cdf_header, names if spec["schematic"] else []),
            )
        )
    )
    report("@pdk", "inventory", inventory, "PCell 和 CDF 清单及重复声明")
    chunks = re.split(cdf_header, il.partition(" close(views)")[0])
    blocks = dict(zip(chunks[1::2], chunks[2::2]))
    for name, dev in devices.items():
        signature = " ".join(
            f"({key} {p['default']})" for key, p in dev["parameters"].items()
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
            ("符号、网络和引脚", "CDF 默认值及单位", "停止视图端口顺序、模型及参数映射"),
        ):
            report(name, key, ok, desc if ok is not None else "未启用原理图模块")
    for corner, c in spec["corners"].items():
        deck, spice, scs = (read(corner + ext) for ext in (".model", ".sp", ".scs"))
        linked = not spec["schematic"] or f'include "{corner}.sp"' in scs.splitlines()
        for name, dev in devices.items():
            valid = linked and _model(dev, name, c, deck, spice, scs)
            report(name, "model." + corner, valid, corner + " 角模型定义及已启用的 Spectre 引用")
    return rows
