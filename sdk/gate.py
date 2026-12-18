"""Generate and run the isolated vlink/Virtuoso acceptance probe."""
from pathlib import Path
import json
import os
import subprocess
import uuid

from . import netlist, schematic, stream, technology
from .spec import check, model


def cases(spec, *, axes=False):
    for name, kind in schematic.devices(spec):
        if kind == "c":
            pair = [dict(l=4.0, m=4), dict(l=6.0, m=7)]
        elif kind == "r":
            pair = [dict(l=4.0, w=1.0), dict(l=6.0, w=1.5)]
        else:
            pair = [dict(l=0.2, w=1.0), dict(l=0.4, w=2.0)]
        if axes:
            pair.extend([{**pair[0], k: v} for k, v in pair[1].items()])
            if kind in ("n", "p") and "bsim4" in spec["corners"]["tt"]:
                pair[2]["l"] = spec["rules"]["PO.W"][-1]
        for index, params in enumerate(pair):
            yield f"I_{name}_{index}", name, index, params


def generate(spec, lib, *, target=None):
    """Only run in the dedicated, newly built gate library."""
    axes = target is not None
    target = target or lib
    columns = 4 if axes else 2
    code = f'techBindTechFile(ddGetObj("{target}") "{lib}")\n' if axes else ""
    code += f"""procedure(opdkAcceptance()
 let((cv inst)
  cv=dbOpenCellViewByType("{target}" "acceptance_array" "layout" "maskLayout" "w")
"""
    for i, (ref, name, idx, params) in enumerate(cases(spec, axes=axes)):
        overrides = "nil"
        if idx:
            overrides = (
                "list("
                + " ".join(
                    f'list("{k}" "{"int" if k=="m" else "float"}" {v})'
                    for k, v in params.items()
                )
                + ")"
            )
        code += f'  dbCreateParamInstByMasterName(cv "{lib}" "{name}" "layout" "{ref}" {idx*14}:{i//columns*12} "R0" 1 {overrides})\n'
    code += "  dbSave(cv)\n  dbClose(cv)\n"
    for stage, index in (("acceptance", None), ("edited", 1), ("restored", 0)):
        if index is not None:
            code += f'  cv=dbOpenCellViewByType("{target}" "acceptance_array" "layout" "" "a")\n'
            for _, name, idx, params in cases(spec):
                if idx == index:
                    code += f'  inst=dbFindAnyInstByName(cv "I_{name}_0")\n'
                    for k, v in params.items():
                        kind = "int" if k == "m" else "float"
                        code += f'  dbReplaceProp(inst "{k}" "{kind}" {v})\n'
            code += "  dbSave(cv)\n  dbClose(cv)\n"
        code += f'  opdkReadBack("{stage}.tsv")\n'
    return (
        code
        + f"""  t))
procedure(opdkReadBack(file)
 let((cv master port drawing fig)
  cv=dbOpenCellViewByType("{target}" "acceptance_array" "layout" "" "r")
  port=outfile(file)
  foreach(inst cv~>instances
    master=inst~>master
    unless(master~>superMaster && master~>shapes error("No evaluated PCell for %s" inst~>name))
    drawing=setof(s master~>shapes s~>purpose=="drawing")
    fprintf(port "%s %s %d %g %g" inst~>name master~>superMaster~>cellName
      length(drawing) (xCoord(cadr(master~>bBox))-xCoord(car(master~>bBox))) (yCoord(cadr(master~>bBox))-yCoord(car(master~>bBox))))
    foreach(p master~>parameters~>value fprintf(port " %s=%L" p~>name p~>value))
    foreach(s drawing
      unless(s~>objType=="rect" && s~>purpose=="drawing" error("Unexpected shape %L" s))
      fprintf(port "|%s %.9g %.9g %.9g %.9g" s~>layerName
        xCoord(car(s~>bBox)) yCoord(car(s~>bBox)) xCoord(cadr(s~>bBox)) yCoord(cadr(s~>bBox))))
    unless(length(master~>shapes)==length(drawing)+if(length(master~>terminals)==4 then 1 else 0)
      error("Unexpected non-drawing shapes on %s" inst~>name))
    foreach(term master~>terminals
      unless(term~>direction=="inputOutput" && term~>net~>name==term~>name && length(term~>pins)==1
        error("Invalid terminal %L" term))
      fig=car(term~>pins)~>fig
      unless(fig~>objType=="rect" && fig~>net==term~>net error("Invalid pin shape %L" fig))
      fprintf(port "#%s %s %s %.9g %.9g %.9g %.9g" term~>name fig~>layerName fig~>purpose
        xCoord(car(fig~>bBox)) yCoord(car(fig~>bBox)) xCoord(cadr(fig~>bBox)) yCoord(cadr(fig~>bBox))))
    fprintf(port "\\n"))
  close(port)
  dbClose(cv)
  t))
opdkAcceptance()
"""
    )


def expected_rectangles(spec, name, params):
    """Independent layout contract in master coordinates for the supported families."""
    length = params["l"]
    if name in spec["capacitors"]:
        count = int(params["m"])
        span = 0.8 * count - 0.4
        marker = spec["capacitors"][name]["marker"]
        boxes = [
            (marker, 0, 0, span, length + 1.2),
            ("M2", 0, 0, span, 0.4),
            ("M2", 0, length + 0.8, span, length + 1.2),
        ]
        for i in range(count):
            y = 0.4 if i % 2 == 0 else 0.8
            boxes.append(("M2", i * 0.8, y, i * 0.8 + 0.4, y + length))
    elif name in spec["resistors"]:
        w = params["w"]
        marker = spec["resistors"][name]["marker"]
        boxes = [(marker, 0, 0, length, w), ("PO", -0.3, 0, length + 0.3, w)]
        for x in (0, length):
            for layer, d in (("CT", 0.1), ("M1", 0.2)):
                boxes.append((layer, x - d, w / 2 - d, x + d, w / 2 + d))
    else:
        w = params["w"]
        marker = next(
            d["marker"] for vt, d in spec["mos"].items() if model(name[0], vt) == name
        )
        boxes = [
            ("OD", 0, 0, 2 + length, w),
            ("PO", 1, -0.3, 1 + length, w + 0.3),
            ("CT", 0.4, 0.4, 0.6, 0.6),
            ("CT", 1.4 + length, 0.4, 1.6 + length, 0.6),
        ]
        if marker:
            boxes.append((marker, 0, 0, 2 + length, w))
    return sorted((layer, *(round(x, 9) for x in coords)) for layer, *coords in boxes)


def expected_pins(spec, name, params):
    """Associate terminals with geometry in PCell master coordinates."""
    boxes = expected_rectangles(spec, name, params)

    def on(layer):
        return [box for box in boxes if box[0] == layer]

    if name in spec["capacitors"]:
        buses = sorted(on("M2"), key=lambda box: box[2])
        targets = {"A": buses[0], "B": buses[-1]}
    elif name in spec["resistors"]:
        targets = dict(zip(("A", "B"), on("M1")))
    else:
        w = params["w"]
        targets = {
            "D": on("CT")[1],
            "G": on("PO")[0],
            "S": on("CT")[0],
            "B": ("M1", 0.4, w + 0.05, 0.6, w + 0.25),
        }
    return {
        terminal: dict(
            layer=layer,
            purpose="pin" if terminal == "B" and len(targets) == 4 else "drawing",
            bbox_um=[round(x, 9) for x in coords],
        )
        for terminal, (layer, *coords) in targets.items()
    }


def verify_instances(spec, text, *, edited=False, axes=False):
    expected = {ref: (name, params) for ref, name, _, params in cases(spec, axes=axes)}
    records = {}
    for line in text.splitlines():
        body, *terminals = line.split("#")
        header, *shapes = body.split("|")
        ref, name, n, w, h, *values = header.split()
        check(
            ref in expected and ref not in records,
            "unexpected or duplicate PCell " + ref,
        )
        params = {k: float(v) for k, v in (item.split("=", 1) for item in values)}
        key = f"I_{name}_1" if edited and ref.endswith("_0") else ref
        check(
            name == expected[ref][0]
            and len(params) == len(values)
            and (name, params) == expected[key],
            "PCell parameter mismatch " + ref,
        )
        geometry = sorted(
            (layer, *map(float, coords))
            for layer, *coords in (s.split() for s in shapes)
        )
        target = expected_rectangles(spec, name, params)
        check(int(n) == len(geometry) == len(target), "PCell shape count " + ref)
        check(
            geometry == target,
            f"PCell geometry mismatch {ref}: expected {target}, got {geometry}",
        )
        size = [
            round(max(b[i + 2] for b in target) - min(b[i] for b in target), 9)
            for i in (1, 2)
        ]
        check([float(w), float(h)] == size, "PCell bounding box " + ref)
        pins = {}
        for terminal in terminals:
            key, layer, purpose, *coords = terminal.split()
            check(key not in pins, "duplicate terminal " + ref + "." + key)
            pins[key] = dict(
                layer=layer, purpose=purpose, bbox_um=list(map(float, coords))
            )
        target_pins = expected_pins(spec, name, params)
        check(
            pins == target_pins,
            f"PCell terminal mismatch {ref}: expected {target_pins}, got {pins}",
        )
        records[ref] = dict(
            pins=pins,
            cell=name,
            parameters=params,
            shapes=int(n),
            bbox_um=size,
            geometry_um=geometry,
        )
    check(records.keys() == expected.keys() and records, "incomplete PCell coverage")
    return records


def verify_stages(spec, directory, *, axes=False):
    records = verify_instances(
        spec, (directory / "acceptance.tsv").read_text(), axes=axes
    )
    verify_instances(
        spec, (directory / "edited.tsv").read_text(), edited=True, axes=axes
    )
    restored = verify_instances(
        spec, (directory / "restored.tsv").read_text(), axes=axes
    )
    check(records == restored, "PCell restore mismatch")
    return records


def verify_json(data, lib, cell, rows, spec):
    check(
        data["topCell"] == dict(libName=lib, cellName=cell, viewName="schematic"),
        "wrong schematic",
    )
    instances = data["subckts"][lib + "/" + cell]["instances"]
    check(len(instances) == len(rows), "wrong instance count")
    kinds = dict(schematic.devices(spec))
    seen = set()
    for obj in instances:
        ref = obj["name"]
        dev, nets, params = rows[ref]
        check(
            ref not in seen and obj["libName"] == lib and obj["cellName"] == dev,
            "wrong device " + ref,
        )
        seen.add(ref)
        pinmap = {p["name"]: p["net"] for p in obj["instTerms"]}
        check(
            pinmap == dict(zip(schematic.geometry(kinds[dev])[0], nets)),
            "pin mismatch " + ref,
        )
        attrs = {p["name"]: p for p in obj["parameters"]}
        for key, default in schematic.defaults(kinds[dev]):
            check(
                attrs[key]["value"] == params[key]
                and attrs[key]["defValue"] == default,
                "CDF mismatch " + ref + "." + key,
            )
        check(
            attrs["model"]["value"] == dev
            and set(schematic.VIEWS[1:]) <= obj["simInfos"].keys(),
            "model/stop mismatch " + dev,
        )


class Session:
    def __init__(self):
        self.sid = "opdk-" + uuid.uuid4().hex[:12]
        home = Path("vlink-home").resolve()
        home.mkdir()
        self.env = dict(os.environ, HOME=str(home))
        self.logs = Path("bridge")
        self.logs.mkdir()

    def call(self, label, *args):
        if args[0] not in ("start", "stop"):
            args = (*args, "--id", self.sid, "-t", "180")
        proc = subprocess.run(
            ["vlink", *args, "--json"],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=220,
        )
        (self.logs / (label + ".json")).write_text(proc.stdout)
        if proc.stderr:
            (self.logs / (label + ".stderr")).write_text(proc.stderr)
        check(proc.returncode == 0, f"vlink {label}: {proc.stderr[-500:]}")
        result = json.loads(proc.stdout)
        check(
            result.get("ok") is True and result.get("id", self.sid) == self.sid,
            f"vlink {label}: {result.get('error')}",
        )
        return result.get("data", result)

    def export(self, lib, cell, lang):
        path = self.logs / (cell + "." + lang)
        extra = (
            ["--include-file", str(Path("primitives.inc").resolve())]
            if lang == "cdl"
            else []
        )
        self.call(
            cell + "-" + lang,
            "netlist",
            "export",
            lib,
            cell,
            "schematic",
            lang,
            "--path",
            str(path.resolve()),
            *extra,
        )
        check(path.is_file() and path.stat().st_size > 0, "empty export " + cell)
        return path.read_text()


def verify_spectre(text, rows):
    body, separator, _ = text.partition("simulatorOptions")
    check(separator and "simulator lang=spectre" in body, "incomplete Spectre input")
    devices = "\n".join(
        line
        for line in body.splitlines()
        if line.strip() not in ("simulator lang=spectre", "global 0")
    )
    netlist.verify_deck(devices, rows, False)


def run(spec, lib):
    s = Session()
    call = s.call
    try:
        start = call(
            "start",
            "start",
            "--id",
            s.sid,
            "--workspace",
            str(Path.cwd()),
            "--nogui",
            "--xvfb",
            "-t",
            "180",
        )
        check(
            Path(start["workspace"]).resolve() == Path.cwd(),
            "unexpected vlink workspace",
        )
        for script in ("build", "acceptance"):
            call(script, "load", str(Path(script + ".il").resolve()))
        log = Path(start["cds_log"]).read_text()
        check(
            "BUILD_OK" in log and "*Error*" not in log and "was not defined" not in log,
            "vlink SKILL failure",
        )
        records = verify_stages(spec, Path.cwd())
        info = call(
            "array", "layout", "inspect", "--cellview", lib + "/acceptance_array/layout"
        )
        check(
            info["result"]["counts"]["instances"] == len(records),
            "array instance count",
        )
        print("vlink PCell instances", len(records), flush=True)
        coverage = set()
        exports = {}
        devices_by_cell = {}
        for cell, _ in technology.placements(spec):
            check(
                call(cell + "-check", "sch", "check", lib, cell, "schematic") is True,
                "schCheck failed " + cell,
            )
            save = f'let((v) v=dbOpenCellViewByType("{lib}" "{cell}" "schematic" "" "a") dbSave(v) dbClose(v))'
            check(
                call(cell + "-save", "evalstring", save) is True, "save failed " + cell
            )
            rows = netlist.read_oa(cell, spec)
            verify_json(json.loads(s.export(lib, cell, "json")), lib, cell, rows, spec)
            netlist.verify_deck(s.export(lib, cell, "cdl"), rows, True)
            devices_by_cell[cell] = sorted({dev for dev, _, _ in rows.values()})
            coverage.update(devices_by_cell[cell])
            exports[cell] = ["json", "cdl"]
            print("vlink schematic", cell, flush=True)
        check(
            coverage == {name for name, _ in schematic.devices(spec)},
            "incomplete schematic coverage",
        )
        # A separate child Virtuoso session is launched for a disk Spectre export.
        cell = "inv_svt"
        text = s.export(lib, cell, "spectre")
        verify_spectre(text, netlist.read_oa(cell, spec))
        exports[cell].append("spectre")
        gds = s.logs / "acceptance.gds"
        call(
            "gds",
            "layout",
            "export-gds",
            "--cellview",
            lib + "/stream_check/layout",
            "--layer-map",
            str(Path("layermap").resolve()),
            "--output",
            str(gds.resolve()),
        )
        counts = stream.compare_gds(gds, spec, stream.reference(spec))
        check(all(counts.values()), "layer without GDS test coverage")
        # vlink leaves a netlist directory where standalone SI needs a file.
        if Path("netlist").is_dir():
            Path("netlist").rename(s.logs / "netlist")
        return dict(
            version=start["version"],
            instances=records,
            instance_stages=["acceptance", "edited", "restored"],
            devices_by_cell=devices_by_cell,
            schematic_exports=exports,
            gds=counts,
        )
    finally:
        call("stop", "stop", s.sid)
