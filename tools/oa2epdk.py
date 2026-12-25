#!/usr/bin/env python3
"""Standalone CLI script to convert OpenPDK Cadence OA kits into Empyrean Aether ePDKs.

Examples:
    python3 tools/oa2epdk.py pdks/mini/oa pdks/mini/epdk
    python3 tools/oa2epdk.py pdks/mini/oa pdks/mini/epdk --no-compile
    python3 tools/oa2epdk.py --pdk mini --verify
    python3 tools/oa2epdk.py --all
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sdk import epdk


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="oa2epdk.py",
        description="Convert OpenPDK Cadence OA PDK directories into Empyrean Aether ePDK kits.",
    )
    parser.add_argument("oa_dir", nargs="?", type=Path, help="Input OpenPDK oa/ directory")
    parser.add_argument("epdk_dir", nargs="?", type=Path, help="Output ePDK directory")
    parser.add_argument("--pdk", help="Convert a bundled OpenPDK node (e.g. mini, mock180)")
    parser.add_argument("--all", action="store_true", help="Convert all bundled OpenPDK nodes under pdks/")
    parser.add_argument(
        "--no-compile",
        action="store_true",
        help="Emit portable ePDK text sources only (skip pcmCreatePcell / aetherTclsh OA compilation)",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Run offline ePDK audit only (do not modify files)",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Run live Empyrean Aether / PCM / gdsOut / emy2netlist / ALPS / Argus verification",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    targets: list[tuple[Path, Path]] = []
    if args.all:
        pdks_root = ROOT / "pdks"
        for p in sorted(pdks_root.iterdir()):
            if (p / "oa" / "cds.lib").is_file():
                targets.append((p / "oa", p / "epdk"))
    elif args.pdk:
        p = ROOT / "pdks" / args.pdk
        targets.append((p / "oa", p / "epdk"))
    elif args.oa_dir and args.epdk_dir:
        targets.append((args.oa_dir, args.epdk_dir))
    else:
        parser.error("Provide <oa_dir> <epdk_dir>, --pdk <name>, or --all")

    results = []
    failed = False
    for oa_dir, epdk_dir in targets:
        if args.check:
            errs = epdk.audit(epdk_dir, oa_dir=oa_dir if oa_dir.is_dir() else None)
            item = {"oa_dir": str(oa_dir), "epdk_dir": str(epdk_dir), "ok": not errs, "errors": errs}
            if errs:
                failed = True
        else:
            item = epdk.convert(oa_dir, epdk_dir, compile_oa_db=not args.no_compile)
            errs = epdk.audit(epdk_dir, oa_dir=oa_dir, require_compiled=not args.no_compile)
            if errs:
                item["ok"] = False
                item["errors"] = errs
                failed = True
            else:
                item["ok"] = True
            if args.verify and item["ok"]:
                item["verification"] = epdk.verify(epdk_dir, oa_dir=oa_dir)
        results.append(item)

    if args.json:
        print(json.dumps(results if len(results) > 1 else results[0], indent=2, ensure_ascii=False))
    else:
        for r in results:
            label = r.get("lib") or Path(r["epdk_dir"]).parent.name
            if not r.get("ok"):
                print(f"[FAIL] {label}: {r.get('errors')}", file=sys.stderr)
            elif args.check:
                print(f"[PASS] {label}: offline audit clean ({r['epdk_dir']})")
            else:
                mode = "compiled" if r.get("compiled") else "portable-only"
                ver = ""
                if "verification" in r:
                    vsum = ", ".join(
                        f"{k}=PASS" for k, v in r["verification"]["checks"].items() if v.get("ok")
                    )
                    ver = f" | live verify: {vsum}"
                print(f"[PASS] {label} ({mode}): {r['epdk_dir']}{ver}")

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
