#!/usr/bin/env python3
"""Run end-to-end SERV RV32I RTL-to-GDS + Calibre DRC/LVS QA for OpenPDK mock180."""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

QA_DIR = Path(__file__).resolve().parent
LIB_DIR = QA_DIR.parent
REPO_ROOT = LIB_DIR.parent.parent
PDK_DIR = REPO_ROOT / "pdks" / "mock180"

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from sdk.stdcell.flow import run_serv_rtl2gds  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Run SERV RV32I RTL-to-GDS + Calibre DRC/LVS QA for mock180")
    ap.add_argument("--work-dir", default=None, help="Scratch work directory (default: temporary directory)")
    ap.add_argument("--util", type=float, default=0.55, help="ICC2 core utilization")
    args = ap.parse_args()

    if args.work_dir:
        rep = run_serv_rtl2gds(
            pdk_dir=PDK_DIR,
            lib_dir=LIB_DIR,
            qa_dir=QA_DIR,
            work_dir=Path(args.work_dir),
            core_util=args.util,
        )
    else:
        with tempfile.TemporaryDirectory(prefix="openpdk_mock180_flow_") as td:
            rep = run_serv_rtl2gds(
                pdk_dir=PDK_DIR,
                lib_dir=LIB_DIR,
                qa_dir=QA_DIR,
                work_dir=Path(td),
                core_util=args.util,
            )
    return 0 if rep["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
