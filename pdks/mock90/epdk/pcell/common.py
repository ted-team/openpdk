"""Shared numeric parsing, grid snapping, and pin helpers for Empyrean PCM PCells."""
import math
import re

GRID_UM = 0.005
_SI_TO_UM = {
    "a": 1e-12,
    "f": 1e-9,
    "p": 1e-6,
    "n": 1e-3,
    "u": 1.0,
    "m": 1e3,
}
_NUM_RE = re.compile(
    r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?([afpnum])?$"
)


def snap(value, grid=GRID_UM):
    q = float(value) / grid
    n = math.floor(abs(q) + 0.5 + 1e-9)
    return round((n if q >= 0 else -n) * grid, 9)


def parse_um(value):
    if isinstance(value, bool):
        raise ValueError(f"Invalid numeric value: {value!r}")
    if isinstance(value, (int, float)):
        v = float(value)
        if not math.isfinite(v):
            raise ValueError(f"Invalid numeric value: {value!r}")
        return v * 1e6 if 0 < abs(v) < 1e-2 else v
    s = str(value).strip()
    m = _NUM_RE.match(s)
    if not m:
        raise ValueError(f"Invalid numeric value: {value!r}")
    suf = m.group(1)
    if suf is not None:
        v = float(s[:-1]) * _SI_TO_UM[suf]
    else:
        v = float(s)
        if ("e" in s or "E" in s) and 0 < abs(v) < 1e-2:
            v *= 1e6
    if not math.isfinite(v):
        raise ValueError(f"Invalid numeric value: {value!r}")
    return v


def parse_int(value):
    s = str(value).strip()
    return int(round(float(s)))


def emit_to_design(design, rects, pins):
    """Draw geometry rectangles and attach OA terminals/pins in a PCM pcDesign."""
    from pcPythonSOS import Box, pcTerm

    pin_objs = {}
    for pname in pins:
        net = design.findNet(pname)
        if net is None or not net.isValid():
            net = design.createNet(pname)
        term = design.findTerm(pname)
        if term is None or not term.isValid():
            term = net.createTerm(pname, pcTerm.InputOutput)
        pin = term.findPin(pname)
        if pin is None or not pin.isValid():
            pin = term.createPin(pname)
        pin_objs[pname] = pin

    pin_lookup = {}
    for pname, prects in pins.items():
        for r in prects:
            pin_lookup[r] = pname

    for r in rects:
        layer, x1, y1, x2, y2 = r
        fig = design.createRect(layer, "drawing", Box(x1, y1, x2, y2))
        pname = pin_lookup.get(r)
        if pname is not None:
            pin_objs[pname].addShape(fig)
