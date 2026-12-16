"""Local SDK. Requests are editable, passing releases are immutable snapshots."""
import sys
from .query import parse, query
from . import mom, manual, health
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from .spec import check, identifier, load
from .build import generate
from .rules import boundaries
from .regress import run

ROOT = Path(__file__).resolve().parents[1]
PDKS = ROOT / "pdks"


def write(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def digest(path):
    h = hashlib.sha256()
    for folder, pattern in [(path, "*"), (ROOT / "pdksdk", "*.py")]:
        for f in sorted(folder.glob(pattern)):
            if f.is_file():
                h.update(f.name.encode() + b"\0" + f.read_bytes() + b"\0")
    return h.hexdigest()


def gate_preflight(pdk, spec, inputs, work):
    check(
        spec["technology"] and spec["schematic"],
        "gate requires Technology and Schematic",
    )
    rows = health.static(pdk, spec, inputs)
    write(work / "preflight.json", rows)
    failed = [
        r["scope"] + " " + r["check"] + " " + r["detail"]
        for r in rows
        if r["status"] == "fail"
    ]
    check(not failed, "预检失败 " + "；".join(failed))
    process = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )
    (work / "unittest.log").write_text(process.stdout + process.stderr)
    print(process.stderr, file=sys.stderr, flush=True)
    import re

    count = re.findall(r"(?m)^Ran (\d+) tests? in ", process.stderr)
    check(
        process.returncode == 0
        and count
        and int(count[-1]) > 0
        and "skipped=" not in process.stderr,
        "单测未全部执行通过",
    )
    return dict(unit_tests=int(count[-1]), static=len(rows))


def test(pdk, spec, acceptance=False):
    runs = ROOT / ".runs"
    runs.mkdir(exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=pdk.name + "-", dir=runs))
    print("work", work, flush=True)
    inputs = work / "inputs"
    generate(spec, pdk.name, inputs)
    if acceptance:
        binding = health.gate_inputs(ROOT, pdk)
        write(inputs / "gate.json", binding)
    revision = digest(inputs)
    report = dict(
        revision=revision, pdk=pdk.name, status="FAIL", requests=list(spec["history"])
    )
    old = Path.cwd()
    try:
        if acceptance:
            report["preflight"] = gate_preflight(pdk, spec, inputs, work)
        shutil.copytree(inputs, work, dirs_exist_ok=True)
        os.chdir(work)
        for tool, flag in [("virtuoso", "-W"), ("ngspice", "-v")]:
            report[tool] = (
                subprocess.check_output(
                    [tool, flag], stderr=subprocess.STDOUT, text=True, timeout=30
                )
                .strip()
                .splitlines()[:2]
            )
        report.update(run(spec, pdk.name, acceptance))
        if acceptance:
            check(
                binding == health.gate_inputs(ROOT, pdk),
                "tests or manual changed during run",
            )
            rows = health.runtime(spec, health.consistency.definitions(spec), report)
            write(work / "coverage.json", rows)
            check(
                all(r["status"] == "pass" for r in rows),
                "incomplete gate evidence, see coverage.json",
            )
        check(load(pdk / "requests") == spec, "requests changed during run")
        check(revision == digest(inputs), "SDK changed during run")
        report["status"] = "PASS"
    except Exception as e:
        report["error"] = str(e)
        raise
    finally:
        os.chdir(old)
        write(work / "report.json", report)
    releases = pdk / "verified"
    releases.mkdir(exist_ok=True)
    dest = releases / revision
    if not dest.exists():
        snapshot = work / "snapshot"
        shutil.copytree(inputs, snapshot / "generated")
        shutil.copytree(
            ROOT / "pdksdk",
            snapshot / "pdksdk",
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        shutil.copy(work / "report.json", snapshot)
        snapshot.rename(dest)
    check(digest(dest / "generated") == revision, "verified snapshot changed")
    pointer = work / "LATEST"
    pointer.write_text(revision + "\n")
    pointer.replace(releases / "LATEST")
    if acceptance:
        pointer = work / "ACCEPTED"
        pointer.write_text(revision + "\n")
        pointer.replace(releases / "ACCEPTED")
    print("PASS", dest)


def add(folder, src):
    check(
        src.suffix == ".json" and src.name[0].isdigit(),
        "use a numeric prefix and .json",
    )
    check(
        src.name > max(f.name for f in folder.glob("*.json")),
        "append requests in lexical order",
    )
    with tempfile.TemporaryDirectory() as tmp:
        draft = Path(tmp) / "requests"
        shutil.copytree(folder, draft)
        shutil.copy(src, draft)
        boundaries(load(draft))
        with (folder / src.name).open("xb") as out:
            out.write((draft / src.name).read_bytes())
    manual.inherit(folder.parent, PDKS / "mini", src.name)


def main():
    args = parse()
    pdk = PDKS / identifier(args.pdk)
    folder = pdk / "requests"
    if args.action == "init":
        folder.mkdir(parents=True)
        shutil.copy(PDKS / "mini/requests/00-base.json", folder)
        manual.inherit(pdk, PDKS / "mini", "00-base.json")
    check(folder.is_dir(), "unknown PDK")
    if args.action in ("coverage", "audit", "consistency"):
        return health.command(pdk, load(folder), args, ROOT, digest, write)
    if args.action == "doc":
        return manual.command(pdk, args)
    if args.action == "query":
        return query(pdk, args)
    if args.action == "ensure":
        spec = load(folder)
        if args.device in spec["capacitors"]:
            print("already present", args.device)
        else:
            req = dict(mom.REQUEST)
            req["layers"] = [k for k in req["layers"] if k not in spec["layers"]]
            if "M2.W" in spec["rules"]:
                check(spec["rules"]["M2.W"][:2] == ["width", "M2"], "conflicting M2.W")
                req.pop("rules")
            last = max(spec["history"])
            prefix = last.split("-")[0]
            filename = (
                str(int(prefix) + 10) if prefix.isdigit() else "50"
            ) + "-mom.json"
            if filename <= last:
                filename = last[:-5] + "_mom.json"
            with tempfile.TemporaryDirectory() as tmp:
                src = Path(tmp) / filename
                write(src, req)
                add(folder, src)
            print("added", filename)
        if args.test:
            test(pdk, load(folder))
        return
    if args.action == "add":
        add(folder, args.request)
    spec = load(folder)
    boundaries(spec)
    print("validated", list(spec["history"]))
    if args.action in ("test", "gate"):
        test(pdk, spec, args.action == "gate")
    elif args.action == "build":
        # Keep preview builds separate from the verified output.
        with tempfile.TemporaryDirectory(dir=pdk) as tmp:
            stage = Path(tmp)
            generate(spec, pdk.name, stage)
            dest = pdk / "builds" / digest(stage)
            dest.parent.mkdir(exist_ok=True)
            if not dest.exists():
                stage.rename(dest)
            check(digest(dest) == dest.name, "build modified")
            print(dest)


if __name__ == "__main__":
    try:
        main()
    except (
        ValueError,
        OSError,
        KeyError,
        TypeError,
        subprocess.SubprocessError,
    ) as exc:
        print("pdksdk:", exc, file=sys.stderr)
        raise SystemExit(2)
