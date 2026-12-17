"""Single-level interdigitated MOM test cell, dimensions in microns."""
import math
from pathlib import Path
import re
import subprocess
from .spec import check
from .pins import pin

REQUEST = {
    "goal": "双端 MOM 电容，验证实际指长 l 和总指数量 m 对电容的影响",
    "source": "原创单层示例，边缘电容系数是假设值，未标定",
    "layers": ["M2", "MOM"],
    "capacitors": {"mom": {"marker": "MOM", "edge_ff_um": 0.2}},
    "rules": {"M2.W": ["width", "M2", 0.3]},
}


# l is physical finger length from the inside of its bus. Both terminals
# contribute to m. One fixed gap is lost from each adjacent overlap.
PITCH = 0.8
GAP = 0.4
CASES = [(2, 4), (4, 4), (4, 2), (4, 5), (4, 8)]


def dimensions(length, count):
    check(type(count) is int and count >= 2, "MOM m must be an integer >= 2")
    check(math.isfinite(length) and length > GAP, "MOM l must exceed 0.4 um")


def pcell(lib, name, metal, marker):
    return f"""
 pcDefinePCell(list(ddGetObj("{lib}") "{name}" "layout")
   ((l 4.0) (m 4))
   let((v metalLayer span x y)
     unless(integerp(m) && m>=2 && l>0.4
       error("MOM requires integer m >= 2 and l > 0.4 um"))
     v=pcCellView
     metalLayer=list({metal} "drawing")
     span=0.8*m-0.4
     {pin("A","dbCreateRect(v metalLayer list(0:0 list(span 0.4)))")}
     {pin("B","dbCreateRect(v metalLayer list(list(0 l+0.8) list(span l+1.2)))")}
     for(i 0 m-1
       x=0.8*i
       y=if(evenp(i) then 0.4 else 0.8)
       dbCreateRect(v metalLayer list(list(x y) list(x+0.4 y+l))))
     dbCreateRect(v list({marker} "drawing") list(0:0 list(span l+1.2)))
   ))
"""


def extract(layout, spec):
    rects = sorted(layout["M2"], key=lambda r: r[1])
    check(len(rects) >= 4, "MOM finger count")
    bottom, top = rects[0], rects[-1]
    fingers = sorted(rects[1:-1])
    count = len(fingers)
    length = round(fingers[0][3] - fingers[0][1], 9)
    dimensions(length, count)
    span = round(bottom[2] - bottom[0], 9)
    check(math.isclose(span, PITCH * count - GAP, abs_tol=1e-8), "MOM finger count")
    expected = [(0, 0, span, GAP), (0, length + PITCH, span, length + 1.2)]
    for i in range(count):
        x = PITCH * i
        y = GAP if i % 2 == 0 else PITCH
        expected.append((x, y, x + GAP, y + length))

    def grid(shapes):
        return sorted(tuple(round(v, 8) for v in r) for r in shapes)

    check(grid(rects) == grid(expected), "MOM connectivity or spacing")
    names = [k for k, d in spec["capacitors"].items() if layout[d["marker"]]]
    check(len(names) == 1, "MOM marker count")
    check(
        grid(layout[spec["capacitors"][names[0]]["marker"]])
        == grid([(0, 0, span, top[3])]),
        "MOM enclosure",
    )
    return names[0], length, count


def measure(layout, spec, name, length, count, corner):
    dev, leng, n = extract(layout, spec)
    check((dev, leng, n) == (name, length, count), "MOM LVS mismatch")
    stage = f"{dev}_l{length}_m{count}_{corner}"
    Path(stage + ".cir").write_text(
        f"""MOM AC
.include {corner}.model
Vtest x 0 ac 1
Xtest x 0 {dev} l_um={leng} nfinger={n}
.control
ac lin 1 1Meg 1Meg
print mag(i(vtest))
quit
.endc
.end
"""
    )
    subprocess.run(
        ["ngspice", "-b", "-o", stage + ".log", stage + ".cir"],
        check=True,
        timeout=20,
        stdout=subprocess.DEVNULL,
    )
    log = Path(stage + ".log").read_text()
    current = float(re.search(r"(?m)^mag\(i\(vtest\)\)\s*=\s*(\S+)", log)[1])
    value = current * 1e15 / (2 * math.pi * 1e6)
    target = (count - 1) * (length - GAP) * spec["capacitors"][name]["edge_ff_um"]
    check(math.isclose(value, target, rel_tol=1e-5), stage + " capacitance")
    return value
