"""Local SDK. Requests are editable, passing releases are immutable snapshots."""
import sys
from .query import parse, query
from . import epdk, example, health, manual, mom, ota, qa, ring, ted_pdk
from .workspace import state, location
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from .spec import local_mock, check, identifier, load, request_sort_key
from .build import generate
from .rules import boundaries
from .regress import run

ROOT = Path(__file__).resolve().parents[1]
PDKS = ROOT / "pdks"


def write(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def digest(path):
    h = hashlib.sha256()
    for folder, pattern in [(path, "*"), (ROOT / "sdk", "*.py")]:
        for f in sorted(folder.glob(pattern)):
            if f.is_file():
                h.update(f.name.encode() + b"\0" + f.read_bytes() + b"\0")
    return h.hexdigest()


def gate_preflight(pdk, spec, inputs, work):
    check(
        spec["technology"] and spec["schematic"],
        "gate requires Technology and Schematic",
    )
    if (pdk / "pdk.json").exists():
        qa.validate(pdk, spec, pdk.name)
    rows = health.static(pdk, spec, inputs)
    write(work / "preflight.json", rows)
    failed = [
        r["scope"] + " " + r["check"] + " " + r["detail"]
        for r in rows
        if r["status"] == "fail"
    ]
    check(not failed, "preflight failed: " + "; ".join(failed))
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
        "unit tests did not all pass",
    )
    results = dict(unit_tests=int(count[-1]), static=len(rows))
    if local_mock(pdk.name):
        provenance = json.loads((pdk / "provenance.json").read_text())
        check(
            provenance.get("pdk") == pdk.name
            and provenance.get("license") == "MIT"
            and provenance.get("definition_sha256")
            == hashlib.sha256((pdk / "pdk.json").read_bytes()).hexdigest(),
            pdk.name + " provenance mismatch",
        )
        target = example.rebuild(pdk, work / "reproduction")
        results["local_rebuild"] = True
        results["license"] = provenance["license"]
    elif (pdk / "provenance.json").exists() or pdk.name == "mini":
        from . import distribution

        archive = work / "source.zip"
        results["distribution"] = distribution.package(ROOT, pdk, archive)
        install = work / "installed"
        distribution.install(archive, install)
        # Rebuild in the installed tree without inheriting the developer's import path.
        env = {
            k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME")
        }
        with (work / "rebuild.log").open("w") as log:
            subprocess.run(
                [sys.executable, "-s", "-m", "sdk", "build", pdk.name],
                cwd=install,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
                check=True,
                timeout=90,
            )
        (rebuilt,) = (state(install / "pdks" / pdk.name) / "builds").iterdir()
        check(
            health.gate_inputs(install, install / "pdks" / pdk.name)
            == health.gate_inputs(ROOT, pdk, portable=True),
            "installed inputs differ",
        )
        rebuilt = rebuilt.rename(install / "regenerated")
        target = example.rebuild(install / "pdks" / pdk.name, work / "reproduction")
        shutil.copy(inputs / "gate.json", rebuilt / "gate.json")
        check(digest(rebuilt) == digest(inputs), "rebuild mismatch")
        results["distribution"]["rebuilt"] = True
    else:
        target = work / "reproduction" / "pdks" / pdk.name
        generate(spec, pdk.name, target, kit=True)
    results["oa_views"] = example.oa(target, spec)
    native = pdk if (pdk / "oa" / pdk.name / "tech.db").is_file() else target
    results["reopened_pcells"] = example.verify_native(native, spec, work / "reopen")
    results.update(json.loads((work / "reopen/observations.json").read_text()))
    results["spectre"] = qa.spectre(
        pdk if (pdk / "pdk.json").is_file() else target, spec, work / "spectre_qa"
    )
    ted_src = (pdk / "ted") if (pdk / "ted").is_dir() else (target / "ted")
    results["ted_audit_ok"] = not ted_pdk.audit(ted_src, spec, pdk.name)
    check(results["ted_audit_ok"], "TED TPDK offline audit failed")
    epdk_src = (pdk / "epdk") if (pdk / "epdk").is_dir() else (target / "epdk")
    oa_src = (pdk / "oa") if (pdk / "oa").is_dir() else (target / "oa")
    results["epdk_audit_ok"] = not epdk.audit(epdk_src, oa_dir=oa_src)
    check(results["epdk_audit_ok"], "Empyrean ePDK offline audit failed")
    from . import epdk_qa

    if epdk_qa.find_runtime() and not epdk.audit(epdk_src, require_compiled=True):
        print("QA epdk/verify", work / "epdk_verify", flush=True)
        ev = epdk_qa.run(
            pdk, spec, pdk.name, epdk_dir=epdk_src, work=work / "epdk_verify"
        )
        results["epdk_verify"] = ev
        results["epdk_verify_status"] = ev["status"]
        write(work / "epdk-verify.json", ev)
    else:
        results["epdk_verify"] = {
            "status": "skipped_no_runtime",
            "ok": None,
            "reason": "local Empyrean Aether/ALPS/Argus/RCE runtime or compiled ePDK not detected",
        }
        results["epdk_verify_status"] = "skipped_no_runtime"
    if ted_pdk.find_ted_runtime():
        print("QA ted/verify", work / "ted_verify", flush=True)
        tv = ted_pdk.verify(
            ted_src, spec, pdk.name, oa_dir=native / "oa", work=work / "ted_verify"
        )
        tv["status"] = "PASS" if tv.get("ok") else "FAIL"
        results["ted_verify"] = tv
        results["ted_verify_status"] = tv["status"]
        write(work / "ted-verify.json", tv)
    else:
        results["ted_verify"] = {
            "status": "skipped_no_runtime",
            "ok": None,
            "reason": "local TED runtime not detected",
        }
        results["ted_verify_status"] = "skipped_no_runtime"
    results["manual_ok"] = all(
        r["status"] == "pass" for r in rows if r["category"] == "manual"
    )
    return results


def test(pdk, spec, acceptance=False):
    runs = state(pdk) / "runs"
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
            if pdk.name == "mini" or local_mock(pdk.name):
                report["ring5"] = ring.run(pdk / "qa/e2e/ring5")
                write(work / "ring5.json", report["ring5"])
                report["ota5t"] = ota.run(pdk, work)
                shutil.copyfile(work / "ota5t/verification.json", work / "ota5t.json")
        source = inputs
        if report.get("preflight", {}).get("distribution"):
            source = work / "installed" / "regenerated"
        shutil.copytree(source, work, dirs_exist_ok=True)
        os.chdir(work)
        for tool, flag in [("virtuoso", "-W"), ("spectre", "-W")]:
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
                "gate inputs changed during run",
            )
            files = [
                p
                for p in (work / "characterization").rglob("*")
                if p.is_file() and p.suffix in (".csv", ".json", ".svg")
            ]
            if (work / "source.zip").exists():
                files.append(work / "source.zip")
            if (work / "ted-verify.json").exists():
                files.append(work / "ted-verify.json")
            if (work / "epdk-verify.json").exists():
                files.append(work / "epdk-verify.json")
            if "ota5t" in report:
                files.extend([work / "ota5t.json", work / "ring5.json"])
            report["artifacts"] = {
                p.relative_to(work)
                .as_posix(): hashlib.sha256(p.read_bytes())
                .hexdigest()
                for p in sorted(files)
            }
            qa.compare_fixtures(spec, work)
            cases = qa.manifest(spec, pdk.name, report)
            result = work / "qa-results.json"
            write(result, cases)
            qa.evaluate(spec, pdk.name, report)
            report["artifacts"][result.name] = hashlib.sha256(
                result.read_bytes()
            ).hexdigest()
            report["qa_cases"] = len(cases)
            rows = health.runtime(
                spec, health.consistency.definitions(spec), report, pdk.name
            )
            write(work / "coverage.json", rows)
            check(
                all(r["status"] == "pass" for r in rows if r["category"] == "gate"),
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
    releases = state(pdk) / "verified"
    releases.mkdir(exist_ok=True)
    dest = releases / revision
    if not dest.exists():
        snapshot = work / "snapshot"
        shutil.copytree(inputs, snapshot / "generated")
        shutil.copytree(
            ROOT / "sdk",
            snapshot / "sdk",
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        if acceptance:
            for f in (
                "source.zip",
                "coverage.json",
                "preflight.json",
                "qa-results.json",
                "ted-verify.json",
                "epdk-verify.json",
                "ota5t.json",
                "ring5.json",
            ):
                if (work / f).exists():
                    shutil.copy(work / f, snapshot)
            for f in (work / "characterization").rglob("*"):
                if f.is_file() and f.suffix in (".csv", ".json", ".svg"):
                    destfile = snapshot / f.relative_to(work)
                    destfile.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy(f, destfile)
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
        request_sort_key(src.name)
        > max(request_sort_key(f.name) for f in folder.glob("*.json")),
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
    if args.action == "display":
        from . import display

        return display.command(args, PDKS)
    if args.action == "install":
        from . import distribution

        distribution.install(args.archive.absolute(), args.destination.absolute())
        print(args.destination)
        return
    pdk = PDKS / identifier(args.pdk)
    folder = pdk / "requests"
    if args.action == "paths":
        print(state(pdk))
        return
    if args.action == "qa":
        spec = load(folder)
        check(
            spec["technology"] and spec["schematic"],
            "qa requires Technology and Schematic",
        )
        if args.empyrean:
            return qa.empyrean_qa(
                pdk, spec, pdk.name, bundle=args.bundle, as_json=args.json
            )
        if args.bundle and args.bundle.resolve() != pdk.resolve():
            qa.check_bundle(
                args.bundle.resolve(),
                pdk,
                spec,
                args.run,
                oa_only=getattr(args, "oa_only", False),
            )
        if args.run:
            test(pdk, spec, True)
        return qa.summary(pdk, spec, args, ROOT, digest, write)
    if args.action == "calibre":
        from . import calibre

        spec = load(folder)
        if args.verify:
            check(
                args.kind == "all" and args.top == "TOP" and not args.verify_mos,
                "--verify uses the full fixture set and its own top names",
            )
            check(
                json.loads((args.verify / "manifest.json").read_text()) == spec,
                "run and PDK definition differ",
            )
        if args.verify_mos:
            check(
                args.kind == "all" and args.top == "TOP",
                "--verify-mos uses the standalone MOS fixture set and its own top names",
            )
        if args.out:
            dest = args.out.resolve()
            dest.mkdir(parents=True, exist_ok=False)
        else:
            dest = Path(tempfile.mkdtemp(prefix="svrf-", dir=location(pdk, "calibre")))
        print(dest, flush=True)
        calibre.emit(dest, spec, pdk.name, args.top, args.kind)
        if args.verify:
            from . import calibre_check

            result = calibre_check.verify(
                spec, pdk.name, args.verify, dest / "verification"
            )
            print(json.dumps(result, ensure_ascii=False))
        elif args.verify_mos:
            from . import calibre_check

            result = calibre_check.verify_standalone_mos(
                spec, pdk.name, dest / "standalone_mos", oa_dir=pdk / "oa"
            )
            print(json.dumps(result, indent=2, ensure_ascii=False))
        return
    if args.action == "deliver":
        return example.deliver(pdk, args.oa)
    if args.action == "reproduce":
        return example.reproduce(pdk, args.oa)
    if args.action == "package":
        from . import distribution

        print(
            json.dumps(
                distribution.package(ROOT, pdk, args.destination.absolute()), indent=2
            )
        )
        return
    if args.action == "characterize":
        from . import characterize

        runs = state(pdk) / "runs"
        runs.mkdir(exist_ok=True)
        stage = Path(tempfile.mkdtemp(dir=runs, prefix="char-" + pdk.name + "-"))
        spec = load(folder)
        generate(spec, pdk.name, stage)
        old = Path.cwd()
        print("work", stage)
        try:
            os.chdir(stage)
            characterize.run(spec)
        finally:
            os.chdir(old)
        print(stage / "characterization/summary.json")
        return
    if args.action == "init":
        check(not pdk.exists(), "library already exists")
        base = load(PDKS / "mini/requests")["history"]["00-base.json"]
        folder.mkdir(parents=True)
        write(folder / "00-base.json", base)
        manual.inherit(pdk, PDKS / "mini", "00-base.json")
    check(folder.is_dir() or (pdk / "pdk.json").is_file(), "unknown PDK")
    if args.action in ("coverage", "audit", "consistency"):
        return health.command(pdk, load(folder), args, ROOT, digest, write)
    if args.action == "doc":
        return manual.command(pdk, args)
    if args.action == "serve":
        from . import portal

        return portal.serve(
            pdk,
            host=args.host,
            port=args.port,
            open_browser=not args.no_browser,
        )
    if args.action == "capture":
        from . import capture

        files = capture.run(pdk, out_dir=args.out, backend=args.backend)
        print(f"Captured {len(files)} E2E screenshots:", *(str(f) for f in files), sep="\n")
        return
    if args.action == "ted":
        from . import ted_pdk

        return ted_pdk.command(pdk, args)
    if args.action == "epdk":
        return epdk.command(pdk, args)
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
        check(
            not (pdk / "pdk.json").exists(),
            "compact example: edit pdk.json or use the editable tree printed by reproduce",
        )
        add(folder, args.request)
    spec = load(folder)
    boundaries(spec)
    print("validated", list(spec["history"]))
    if args.action in ("test", "gate"):
        test(pdk, spec, args.action == "gate")
    elif args.action == "build":
        # Keep preview builds separate from the verified output.
        with tempfile.TemporaryDirectory(dir=location(pdk, "builds")) as tmp:
            stage = Path(tmp)
            generate(spec, pdk.name, stage)
            dest = state(pdk) / "builds" / digest(stage)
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
        print("sdk:", exc, file=sys.stderr)
        raise SystemExit(2)
