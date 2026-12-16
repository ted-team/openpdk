"""Generate and run the isolated vlink/Virtuoso acceptance probe."""
from pathlib import Path
import json
import os
import subprocess
import uuid

from . import netlist, schematic, stream, technology
from .spec import check


def cases(spec):
    for name, kind in schematic.devices(spec):
        if kind == "c":
            pair = [dict(l=4.0, m=4), dict(l=6.0, m=7)]
        elif kind == "r":
            pair = [dict(l=4.0, w=1.0), dict(l=6.0, w=1.5)]
        else:
            pair = [dict(l=0.2, w=1.0), dict(l=0.4, w=2.0)]
        for index, params in enumerate(pair):
            yield f"I_{name}_{index}", name, index, params


def generate(spec, lib):
    """Only run in the dedicated, newly built gate library."""
    code = f"""procedure(opdkAcceptance()
 let((cv inst port master)
  cv=dbOpenCellViewByType("{lib}" "acceptance_array" "layout" "maskLayout" "w")
"""
    for i, (ref, name, idx, params) in enumerate(cases(spec)):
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
        code += f'  dbCreateParamInstByMasterName(cv "{lib}" "{name}" "layout" "{ref}" {idx*14}:{i//2*12} "R0" 1 {overrides})\n'
    return (
        code
        + f"""
  dbSave(cv)
  dbClose(cv)
  cv=dbOpenCellViewByType("{lib}" "acceptance_array" "layout" "" "r")
  port=outfile("acceptance.tsv")
  foreach(inst cv~>instances
    master=inst~>master
    unless(master~>superMaster && master~>shapes error("No evaluated PCell for %s" inst~>name))
    fprintf(port "%s %s %d %g %g" inst~>name master~>superMaster~>cellName
      length(master~>shapes) (xCoord(cadr(master~>bBox))-xCoord(car(master~>bBox))) (yCoord(cadr(master~>bBox))-yCoord(car(master~>bBox))))
    foreach(p master~>parameters~>value fprintf(port " %s=%L" p~>name p~>value))
    fprintf(port "\\n"))
  close(port)
  dbClose(cv)
  t))
opdkAcceptance()
"""
    )


def verify_instances(spec, text):
    expected = {ref: (name, params) for ref, name, _, params in cases(spec)}
    records = {}
    for line in text.splitlines():
        ref, name, n, w, h, *values = line.split()
        check(
            ref in expected and ref not in records,
            "unexpected or duplicate PCell " + ref,
        )
        params = {k: float(v) for k, v in (item.split("=", 1) for item in values)}
        check((name, params) == expected[ref], "PCell parameter mismatch " + ref)
        check(int(n) > 0 and float(w) > 0 and float(h) > 0, "empty PCell " + ref)
        records[ref] = dict(
            cell=name, parameters=params, shapes=int(n), bbox_um=[float(w), float(h)]
        )
    check(records.keys() == expected.keys() and records, "incomplete PCell coverage")
    for name, _ in schematic.devices(spec):
        a, b = [records[f"I_{name}_{i}"] for i in (0, 1)]
        check(
            all(x < y for x, y in zip(a["bbox_um"], b["bbox_um"])),
            "unchanged geometry " + name,
        )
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
        records = verify_instances(spec, Path("acceptance.tsv").read_text())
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
            coverage.update(dev for dev, _, _ in rows.values())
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
            schematic_exports=exports,
            gds=counts,
        )
    finally:
        call("stop", "stop", s.sid)
