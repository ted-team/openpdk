"""Fold ordered, additive requests into one validated PDK definition."""
import json
import math
import re


def check(condition, message):
    if not condition:
        raise ValueError(message)


def identifier(s):
    check(
        isinstance(s, str) and re.fullmatch("[A-Za-z][A-Za-z0-9_]{0,39}", s),
        f"invalid identifier {s!r}",
    )
    return s


def number(v):
    check(type(v) in (float, int) and math.isfinite(v), f"invalid number {v!r}")
    return v


def model(polarity, vt):
    return polarity + "ch" + ("" if vt == "svt" else "_" + vt)


def inputs(folder):
    """An example ships one ordered definition. Development trees use separate files."""
    definition = folder.parent / "pdk.json"
    if definition.is_file():
        modules = json.loads(definition.read_text())
        check(isinstance(modules, dict), "expected a map of PDK modules")
        for i, (name, body) in enumerate(modules.items()):
            yield folder / f"{10*i:02}-{identifier(name)}.json", body
    for path in sorted(folder.glob("*.json")):
        yield path, json.loads(path.read_text())


def load(folder):
    spec = dict(
        schematic={},
        technology={},
        layers=[],
        rules={},
        corners={},
        mos={},
        resistors={},
        capacitors={},
    )
    history = {}
    for f, req in inputs(folder):
        check(f.name not in history, "duplicate module " + f.name)
        history[f.name] = req
        check(
            all(
                isinstance(req.get(k), str) and req[k].strip()
                for k in ("goal", "source")
            ),
            f"{f}: goal/source required",
        )
        for group, items in req.items():
            if group in ("goal", "source"):
                continue
            check(group in spec, f"unknown module {group}")
            if group == "layers":
                check(isinstance(items, list), "expected layer list")
                spec[group].extend(items)
            else:
                check(isinstance(items, dict), group)
                for name, item in items.items():
                    if group == "technology" and name in ("display", "routes", "vias"):
                        check(isinstance(item, dict), name)
                        rows = spec[group].setdefault(name, {})
                        check(
                            not rows.keys() & item.keys(),
                            f"duplicate technology.{name}",
                        )
                        rows.update(item)
                        continue
                    check(name not in spec[group], f"duplicate {group}.{name}")
                    spec[group][name] = item
    layers = spec["layers"]
    check(layers[:5] == ["OD", "PO", "CT", "M1", "NW"], "base layer order")
    check(
        len(set(layers)) == len(layers) and len(layers) <= 100,
        "layer collision or limit",
    )
    for layer in layers:
        check(identifier(layer).isupper(), layer)
    check("tt" in spec["corners"] and "svt" in spec["mos"], "tt and svt required")
    names = set()
    markers = set(layers[:5])
    for group in ("mos", "resistors", "capacitors", "corners"):
        for key, d in spec[group].items():
            check(identifier(key).islower(), key)
            if group == "corners":
                check(
                    set(d) == {"kp", "dv", "r"}
                    and number(d["kp"]) > 0
                    and number(d["r"]) > 0,
                    key,
                )
                number(d["dv"])
                continue
            is_mos = group == "mos"
            field = "vto" if is_mos else "sheet"
            if group == "capacitors":
                field = "edge_ff_um"
                check(
                    "M2" in layers and d["marker"] != "M2",
                    "MOM requires M2 and a marker",
                )
            check(set(d) == {"marker", field} and number(d[field]) > 0, key)
            marker = d["marker"]
            if is_mos and key == "svt":
                check(marker is None, "svt must be unmarked")
            else:
                check(
                    marker in layers and marker not in markers, f"bad marker {marker}"
                )
                markers.add(marker)
            if is_mos:
                for c in spec["corners"].values():
                    check(0 < d[field] + number(c["dv"]) < 1.2, "Vt outside supply")
            for name in [model(p, key) for p in "np"] if is_mos else [key]:
                check(
                    name not in names and not name.startswith(("inv_", "test_")),
                    f"cell collision {name}",
                )
                names.add(name)
    for key, r in spec["rules"].items():
        check(
            isinstance(r, list)
            and len(r) >= 3
            and r[0] in ("width", "spacing", "enclosure"),
            key,
        )
        check(
            len(r) == (4 if r[0] == "enclosure" else 3)
            and all(layer in layers for layer in r[1:-1])
            and number(r[-1]) >= 0.001,
            key,
        )
        check(r[0] != "enclosure" or r[1] != r[2], key)
    if spec["schematic"]:
        check(
            list(spec["schematic"]) == ["enabled"]
            and spec["schematic"]["enabled"] is True,
            "schematic requires enabled=true",
        )
    if spec["technology"]:
        from .technology import resolve

        resolve(spec)
    return dict(spec, history=history)
