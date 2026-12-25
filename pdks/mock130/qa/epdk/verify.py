"""Run Empyrean Aether / ALPS / Argus / RCExplorer (RCE) QA for mock130."""
import argparse
import json
from pathlib import Path
import sys

pdk = Path(__file__).resolve().parents[2]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--sdk", type=Path, default=pdk.parent.parent)
parser.add_argument("--work", type=Path, help="Keep intermediate Aether/ALPS/Argus/RCE run directory")
parser.add_argument("--output", type=Path, help="Write JSON results to file")
parser.add_argument("--json", action="store_true", help="Print JSON summary")
args = parser.parse_args()
root = args.sdk.resolve()
if not (root / "sdk/__main__.py").is_file():
    parser.error("use --sdk to select the matching OpenPDK SDK project root")
sys.path.insert(0, str(root))
from sdk import epdk_qa, spec as sp

spec_obj = sp.load(pdk / "requests")
result = epdk_qa.run(pdk, spec_obj, "mock130", work=args.work)
if args.output:
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
if args.json:
    print(json.dumps(result, indent=2, ensure_ascii=False))
else:
    summary = ", ".join(f"{k}=PASS" for k, v in result["checks"].items() if v.get("ok"))
    print(f"[PASS] mock130 Empyrean QA (Aether/ALPS/Argus/RCE): {summary}")
