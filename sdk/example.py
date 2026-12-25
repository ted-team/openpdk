"""Reproduce a compact example in a fresh per-run directory."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from . import build, delivery, manual, netlist, schematic
from .spec import check, load
from .workspace import location


def unpack(pdk, target):
    """Rehydrate the editable modules from the final definition and manual."""
    spec = load(pdk / "requests")
    errors, texts = manual.audit(pdk / "manual", spec)
    check(not errors, "manual: " + ", ".join(errors))
    (target / "requests").mkdir(parents=True)
    for name, req in spec["history"].items():
        (target / "requests" / name).write_text(
            json.dumps(req, ensure_ascii=False, indent=2) + "\n"
        )
    shutil.copytree(pdk / "manual", target / "manual")
    for key, text in texts.items():
        path = target / "manual" / (key + ".md")
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(text + "\n")
    return spec


def rebuild(pdk, work):
    check((pdk / "pdk.json").is_file(), "expected a compact PDK example")
    target = work / "pdks" / pdk.name
    original = unpack(pdk, target)
    spec = load(target / "requests")
    check(spec == original, "module round trip failed")
    errors, texts = manual.audit(target / "manual", spec)
    check(not errors, "manual round trip failed")
    book = target / "PDK.md"
    book.write_text(manual.render(target, spec, texts))
    build.generate(spec, pdk.name, target, kit=True)
    generated = delivery.inventory(target)
    expected = delivery.inventory(pdk)
    for name in sorted(generated.keys() | expected.keys()):
        check(
            name in generated
            and name in expected
            and generated[name].read_bytes() == expected[name].read_bytes(),
            f"delivery mismatch: {name}",
        )
    check(book.read_bytes() == (pdk / "PDK.md").read_bytes(), "PDK.md mismatch")
    return target


def oa(target, spec):
    lib = target.name
    oa_root = delivery.oa_dir(target)
    (oa_root / "load.il").write_text('load("skill/build.il")\nexit()\n')
    with (oa_root / "console.log").open("w") as f:
        subprocess.run(
            [
                "virtuoso",
                "-nocdsinit",
                "-nograph",
                "-replay",
                "load.il",
                "-log",
                "oa.log",
            ],
            cwd=oa_root,
            stdout=f,
            stderr=subprocess.STDOUT,
            timeout=180,
            check=True,
        )
    log = (oa_root / "oa.log").read_text()
    check("BUILD_OK" in log and "*Error*" not in log, "see " + str(oa_root / "oa.log"))
    check(
        {d.name for d in (oa_root / lib).iterdir() if (d / "layout").is_dir()}
        == set(dict(schematic.devices(spec))),
        "unexpected OA layout inventory",
    )
    count = netlist.validate_views(spec, oa_root / "views.txt")
    print("OA", oa_root, "symbol/stop views", count)
    return count


def reproduce(pdk, with_oa):
    work = Path(tempfile.mkdtemp(prefix="reproduce-", dir=location(pdk, "runs")))
    print("work", work, flush=True)
    target = rebuild(pdk, work)
    if with_oa:
        oa(target, load(target / "requests"))
    print("PASS", target)


def deliver(pdk, with_oa):
    """Export the usable library tree (oa/, ted/, epdk/, qa/) separately from any EDA scratch files."""
    spec = load(pdk / "requests")
    check(
        spec["technology"] and spec["schematic"],
        "delivery requires technology and schematic modules",
    )
    check(
        pdk.name not in delivery.MODULES,
        "library name conflicts with delivery directory",
    )
    work = Path(tempfile.mkdtemp(prefix="export-", dir=location(pdk, "delivery")))
    stage = work / "stage" / pdk.name
    build.generate(spec, pdk.name, stage, kit=True)
    if with_oa:
        oa(stage, spec)
    target = work / pdk.name
    files = delivery.inventory(stage)
    if with_oa:
        for rel in delivery.native_files(spec):
            key = f"{delivery.OA_DIR}/{pdk.name}/{rel}"
            files[key] = stage / key
    for key, source in files.items():
        dest = target / key
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, dest)
    if (target / delivery.TED_DIR).is_dir():
        from . import ted_pdk

        ted_errs = ted_pdk.audit(target / delivery.TED_DIR, spec, pdk.name)
        check(not ted_errs, "TED delivery audit failed: " + "; ".join(ted_errs))
    if (target / delivery.EPDK_DIR).is_dir():
        from . import epdk

        epdk_errs = epdk.audit(
            target / delivery.EPDK_DIR, oa_dir=target / delivery.OA_DIR
        )
        check(not epdk_errs, "ePDK delivery audit failed: " + "; ".join(epdk_errs))
    if with_oa:
        verify_native(target, spec, work / "reopen")
    print(target)
    return target


def verify_native(pdk, spec, work):
    """Reopen a relocated, clean copy through oa/cds.lib with no build session state."""
    from . import qa

    work.mkdir(parents=True)
    root = work / "pdk"
    lib = pdk.name
    oa_src = delivery.oa_dir(pdk)
    (root / lib).mkdir(parents=True)
    for key in ("cds.lib", "display.drf", "skill/callbacks.il"):
        dest = root / key
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(oa_src / key, dest)
    for key in ("libInit.il", *delivery.native_files(spec)):
        dest = root / lib / key
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(oa_src / lib / key, dest)
    (work / (lib + "_qa")).mkdir()
    cds = subprocess.check_output(["cds_root", "virtuoso"], text=True).strip()
    shutil.copyfile(pdk / "qa/design/fixtures.il", work / "fixtures.il")
    (work / "cds.lib").write_text(
        f"DEFINE basic {cds}/tools/dfII/etc/cdslib/basic\n"
        f"INCLUDE ./pdk/cds.lib\nDEFINE {lib}_qa ./{lib}_qa\n"
    )
    shutil.copyfile(pdk / "qa/pcell/array.il", work / "array.il")
    shutil.copyfile(pdk / "qa/drc/probes.il", work / "probes.il")
    shutil.copyfile(pdk / "qa/technology/read.il", work / "read.il")
    with (work / "console.log").open("w") as log:
        subprocess.run(
            [
                "virtuoso",
                "-nocdsinit",
                "-nograph",
                "-replay",
                "read.il",
                "-log",
                "read.log",
            ],
            cwd=work,
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=120,
            check=True,
        )
    log = (work / "read.log").read_text()
    check("NATIVE_OK" in log and "*Error*" not in log, "see " + str(work / "read.log"))
    records = qa.facts(spec, work, pdk)
    (work / "observations.json").write_text(json.dumps(records, indent=2) + "\n")
    return len(list(schematic.devices(spec)))
