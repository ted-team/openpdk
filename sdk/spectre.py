"""Run isolated Spectre analyses and read the saved PSF ASCII signals."""
import math
from pathlib import Path
import re
import subprocess
import tempfile


def run(stage, deck, signals):
    """Each analysis maps to a sequence of signals, including the sweep axis."""
    path = Path(stage)
    path.with_suffix(".scs").write_text(deck.rstrip() + "\n")
    log = path.with_suffix(".log")
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        raw = Path(tmp) / "results.raw"
        with log.open("w") as stream:
            proc = subprocess.run(
                [
                    "spectre",
                    path.with_suffix(".scs").name,
                    "-format",
                    "psfascii",
                    "-raw",
                    str(raw.resolve()),
                ],
                cwd=path.parent,
                stdout=stream,
                stderr=subprocess.STDOUT,
                timeout=120,
            )
        if proc.returncode:
            raise ValueError(f"Spectre failed, see {log}")
        return {key: read(raw / key, names) for key, names in signals.items()}


def read(file, names):
    data = file.read_text().partition("\nVALUE\n")[2]
    columns = []
    for name in names:
        matches = re.findall(
            r'^"' + re.escape(name) + r'" (?:"[^"]+" )?(?:\((\S+) (\S+)\)|(\S+))',
            data,
            re.M,
        )
        values = [
            float(real) if real else complex(float(a), float(b))
            for a, b, real in matches
        ]
        if not values or not all(math.isfinite(abs(v)) for v in values):
            raise ValueError(f"missing or invalid {name} in {file}")
        columns.append(values)
    if len({len(x) for x in columns}) != 1:
        raise ValueError(f"unequal signal lengths in {file}")
    return list(zip(*columns))


def header(model):
    return f'simulator lang=spectre\ninclude "{model}"\nsimulatorOptions options temp=27 tnom=27 reltol=1e-6\n'


def crossing(points, threshold, rising):
    for (a, x), (b, y) in zip(points, points[1:]):
        if x < threshold <= y if rising else x > threshold >= y:
            return a + (b - a) * (threshold - x) / (y - x)
    raise ValueError("missing threshold crossing")
