"""Single-level interdigitated MOM test cell, dimensions in microns."""
import math
from pathlib import Path
import re
import subprocess
from .spec import check

REQUEST = {
    "goal": "增加双端四指 MOM 电容，验证两种交叠长度的交流电容",
    "source": "原创单层示例，边缘电容系数是假设值，未标定",
    "layers": ["M2", "MOM"],
    "capacitors": {"mom": {"marker": "MOM", "edge_ff_um": 0.2}},
    "rules": {"M2.W": ["width", "M2", 0.3]},
}


def pcell(lib, name, metal, marker):
    return f"""
 pcDefinePCell(list(ddGetObj("{lib}") "{name}" "layout")
   ((w 0.4) (l 4.0))
   let((v m)
     v=pcCellView
     m=list({metal} "drawing")
     dbCreateRect(v m list(0:0 list(7*w w)))
     dbCreateRect(v m list(list(0 l+3*w) list(7*w l+4*w)))
     foreach(x list(0.0 4*w)
       dbCreateRect(v m list(list(x w) list(x+w l+2*w))))
     foreach(x list(2*w 6*w)
       dbCreateRect(v m list(list(x 2*w) list(x+w l+3*w))))
     dbCreateRect(v list({marker} "drawing") list(0:0 list(7*w l+4*w)))
   ))
"""


def extract(layout, spec):
    # Recover dimensions from metal first, then verify marker and alternate ties.
    rects = sorted(layout["M2"], key=lambda r: r[1])
    check(len(rects) == 6, "MOM finger count")
    w = rects[0][3] - rects[0][1]
    length = round(rects[-1][3] - 4 * w, 9)
    check(w > 0 and length > 0, "MOM dimensions")
    expected = [(0, 0, 7 * w, w), (0, length + 3 * w, 7 * w, length + 4 * w)]
    for i in range(4):
        y = (1 + i % 2) * w
        expected.append((2 * i * w, y, (2 * i + 1) * w, y + length + w))

    def grid(shapes):
        return sorted(tuple(round(v, 8) for v in r) for r in shapes)

    check(grid(rects) == grid(expected), "MOM connectivity or spacing")
    names = [k for k, d in spec["capacitors"].items() if layout[d["marker"]]]
    check(len(names) == 1, "MOM marker count")
    check(
        grid(layout[spec["capacitors"][names[0]]["marker"]])
        == grid([(0, 0, 7 * w, length + 4 * w)]),
        "MOM enclosure",
    )
    return names[0], w, length


def measure(layout, spec, name, length, corner):
    dev, w, leng = extract(layout, spec)
    check((dev, w, leng) == (name, 0.4, length), "MOM LVS mismatch")
    stage = f"{dev}_{length}_{corner}"
    Path(stage + ".cir").write_text(
        f"""MOM AC
.include {corner}.model
Vtest x 0 ac 1
Xtest x 0 {dev} len_um={leng}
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
    target = 3 * length * spec["capacitors"][name]["edge_ff_um"]
    check(math.isclose(value, target, rel_tol=1e-5), stage + " capacitance")
    return value
