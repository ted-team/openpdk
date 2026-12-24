# Connectivity LVS and Interconnect RC

[connectivity.py](../sdk/connectivity.py) takes read-back device instances, terminal probes, and metal rectangles as input, supporting any number of known instances on a shared plane. Device models, parameters, pin names, and physical coordinates are read from OA by the caller. Internal device connections on `CT` or `PO` must be mapped onto accessible metal first, and bulk terminals require explicit probes. This module does not recognize devices from raw diffusion shapes or infer well ties.

## Usage

Coordinates are in µm, with rectangles ordered as `(left, bottom, right, top)`. Each external net provides a name and a metal probe; SPICE port names are restricted to letters, digits, and underscores, and the `__opdk_` prefix is reserved. The example below demonstrates a two-terminal resistor with external leads:

```python
from sdk import connectivity as c

layout = {"M1": [(0, 0, 5, 1), (0, 2, 5, 3)]}
ports = {"src": ("M1", 0, 0.5), "ret": ("M1", 0, 2.5)}
devices = {"R1": dict(model="rpoly", params={"w": 1, "l": 2},
                      pins={"A": ("M1", 5, 0.5), "B": ("M1", 5, 2.5)})}
reference = {"R1": dict(model="rpoly", params={"w": 1, "l": 2},
                        pins={"A": "src", "B": "ret"})}
actual = c.extract(layout, devices, ports)
c.compare(actual, reference)
rc = c.pex(layout, devices, ports)
print(rc["spice"])
print(rc["devices"]["R1"]["pins"])
```

`extract` computes the geometric union of same-layer rectangles. Shapes sharing an edge of positive length connect; corner-only touches stay disconnected. The entire `V1` rectangle must be covered by both adjacent metals, and every probe must hit a unique connected component. DRC manufacturing grid, width, enclosure, and spacing checks must still be enforced independently on the input.

`compare` requires matching instance names, models, parameters, and terminal sets. Nets are matched bijectively by pin sets, allowing internal nets to be renamed while external ports must retain exact names. After serializing and reloading extracted results via JSON, pass `ports=ports` again when calling `compare`. Callers must independently verify schematic and layout top-level port lists. Parallel device reduction, source/drain swapping, hierarchical instance renaming, and floating unconnected metal are not handled here.

## RC Back-Annotation

The `spice` string returned by `pex` contains only `R` and `C` elements. Instantiate devices using the back-annotated pin net names in `devices` together with the RC snippet, models, and stimulus; original device net names are only for pre-layout simulation. Resistor names reserve the `Ropdk` prefix and capacitors reserve `Copdk`.

| Item | Synthetic Assumption |
| --- | --- |
| `M1` sheet resistance, ground capacitance density | 2 Ω/□, 0.5 fF/µm² |
| `M2` sheet resistance, ground capacitance density | 1 Ω/□, 0.3 fF/µm² |
| `M3` sheet resistance, ground capacitance density | 1 Ω/□, 0.25 fF/µm² |
| `M4` sheet resistance, ground capacitance density | 0.5 Ω/□, 0.18 fF/µm² |
| `V1` / `V2` / `V3` | 1 Ω per via |
| Same-layer different-net fringe coupling | Projected overlap length divided by lateral spacing, times 0.05 fF |
| Cross-layer different-net overlap coupling | Overlap area times 0.1 fF/µm² |

Metal unions are partitioned into non-overlapping rectangles so area is never double-counted. Each tile is segmented along its long axis at probes, center, vias, and shared-edge midpoints, with segment resistance equal to sheet resistance times length-to-width ratio (squares default to horizontal). Capacitance is lumped at each tile center. Lateral spreading resistance, same-net coupling, shielding, and silicon calibration are omitted. `r_ohm` is the sum of all emitted resistors (end-to-end effective resistance requires circuit solution); `cg_ff` and `cc_ff` are total ground and coupling capacitances.

## Verification

```bash
python3 -m unittest discover -s tests -p test_connectivity.py -v
python3 -c 'from sdk.connectivity import selftest; print(selftest())'
```

The built-in self-test contains two 5 × 1 `M1` traces, one `V1`, and one 7 × 1 `M2` trace. The driven path has 4 µm and 6 µm segments, plus 2 µm from the neighbor probe to its lumped capacitor. Total resistance is 8 + 1 + 6 + 4 = 19 Ω, ground capacitance is 7.1 fF, and parallel-edge plus overlap coupling totals 0.35 fF. The self-test verifies that deleting the via or bridging distinct nets is rejected.

Unit tests additionally cover translation, segmentation, overlaps, internal net renaming, wrong bulk ties, model/size mismatches, and dual-via chains. When Spectre is installed, a 1 mA DC source drives the dual-via chain into a 1 kΩ load and verifies that the 17 Ω interconnect produces an input voltage of 1.017 V.
