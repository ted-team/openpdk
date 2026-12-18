"""Standalone Spectre runner for a loaded five-stage inverter ring."""
import argparse
import json
import math
from pathlib import Path
import statistics
import re
import subprocess
import tempfile


def analyze(samples, vdd):
    """Interpolate both edges and check the last eight complete periods."""
    times = []
    falls = []
    previous = None
    lo, hi = vdd, 0
    for t, v in samples:
        if not (math.isfinite(t) and math.isfinite(v)):
            raise ValueError("nonfinite waveform")
        if t >= 20e-9:
            lo, hi = min(lo, v), max(hi, v)
        if previous:
            a, b = previous
            if t <= a:
                raise ValueError("invalid time axis")
            if (v >= vdd / 2) != (b >= vdd / 2):
                crossing = a + (t - a) * (vdd / 2 - b) / (v - b)
                (times if v > b else falls).append(crossing)
        previous = t, v
    if len(times) < 11 or times[-1] < 29e-9:
        raise ValueError("oscillation missing or stopped")
    periods = [b - a for a, b in zip(times[-9:], times[-8:])]
    period = statistics.mean(periods)
    duty = statistics.mean(
        (next(f for f in falls if f > a) - a) / p for a, p in zip(times[-9:], periods)
    )
    return dict(
        freq_GHz=1e-9 / period,
        delay_ps=period * 1e12 / 10,
        duty=duty,
        spread=(max(periods) - min(periods)) / period,
        low_V=lo,
        high_V=hi,
    )


def valid(row, vdd, target):
    return (
        abs(row.get("freq_GHz", 0) / target - 1) < 0.05
        and 0.35 < row.get("duty", 0) < 0.65
        and 0 <= row.get("spread", 1) < 0.02
        and row.get("low_V", vdd) < 0.1 * vdd
        and row.get("high_V", 0) > 0.9 * vdd
    )


def ordered(rows):
    return all(
        rows.get(c + "_5", {}).get("freq_GHz", 0)
        > rows.get(c + "_20", {}).get("freq_GHz", 0)
        > 0
        for c in ("tt", "ss", "ff")
    ) and all(
        rows["ss_" + load]["freq_GHz"]
        < rows["tt_" + load]["freq_GHz"]
        < rows["ff_" + load]["freq_GHz"]
        for load in ("5", "20")
    )


def run(folder):
    config = json.loads((folder / "targets.json").read_text())
    vdd = config["vdd"]
    rows = {}
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for corner in ("tt", "ss", "ff"):
            model = folder.parents[2] / "models/spectre" / (corner + ".scs")
            for load in (5, 20):
                key = f"{corner}_{load}"
                deck = (
                    (folder / "ring5.scs")
                    .read_text()
                    .replace("../../../models/spectre/tt.scs", str(model.resolve()))
                    .replace("load=5f", f"load={load}f")
                )
                (work / (key + ".scs")).write_text(deck)
                proc = subprocess.run(
                    [
                        "spectre",
                        key + ".scs",
                        "-format",
                        "psfascii",
                        "-raw",
                        key + ".raw",
                    ],
                    cwd=work,
                    timeout=120,
                    capture_output=True,
                    text=True,
                )
                wave = work / (key + ".raw") / "tran.tran.tran"
                if proc.returncode or not wave.is_file():
                    raise ValueError(
                        key
                        + " simulation failed "
                        + (proc.stdout + proc.stderr)[-1000:]
                    )
                data = wave.read_text().partition("\nVALUE\n")[2]
                pairs = re.findall(r'^"time" (\S+)\n"x0" (\S+)', data, re.M)
                rows[key] = analyze(((float(t), float(v)) for t, v in pairs), vdd)
                if not valid(rows[key], vdd, config[key]):
                    raise ValueError(f"{key} out of range {rows[key]}")
    if not ordered(rows):
        raise ValueError("invalid load or corner order")
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="write JSON to a new file")
    args = parser.parse_args()
    text = json.dumps(run(Path(__file__).resolve().parent), indent=2, allow_nan=False)
    if args.output:
        with args.output.open("x") as f:
            f.write(text + "\n")
    print(text)
