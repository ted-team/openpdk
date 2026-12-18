"""Run this PDK's QA with a matching SDK checkout or source installation."""
import argparse
from pathlib import Path
import subprocess
import sys

pdk = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--sdk", type=Path, default=pdk.parent.parent)
parser.add_argument("--list", action="store_true", help="list cases without using EDA tools")
args = parser.parse_args()
root = args.sdk.resolve()
if not (root / "pdksdk/__main__.py").is_file():
    parser.error("use --sdk to select the matching OpenPDK SDK project root")
cmd = [sys.executable, "-m", "pdksdk", "qa", "mock130", "--bundle", str(pdk)]
cmd.append("--list" if args.list else "--run")
raise SystemExit(subprocess.call(cmd, cwd=root))
