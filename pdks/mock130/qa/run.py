"""Run this PDK's QA with a matching SDK checkout or source installation."""
import argparse
from pathlib import Path
import subprocess
import sys

pdk = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--sdk", type=Path, default=pdk.parent.parent)
mode = parser.add_mutually_exclusive_group()
mode.add_argument("--list", action="store_true", help="list cases without using EDA tools")
mode.add_argument("--empyrean", action="store_true", help="run standalone Empyrean Aether/ALPS/Argus/RCE QA")
args = parser.parse_args()
root = args.sdk.resolve()
if not (root / "sdk/__main__.py").is_file():
    parser.error("use --sdk to select the matching OpenPDK SDK project root")
cmd = [sys.executable, "-m", "sdk", "qa", "mock130", "--bundle", str(pdk)]
if args.list:
    cmd.append("--list")
elif args.empyrean:
    cmd.append("--empyrean")
else:
    cmd.append("--run")
raise SystemExit(subprocess.call(cmd, cwd=root))
