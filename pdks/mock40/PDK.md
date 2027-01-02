# mock40 Process Design Manual

Manual Spec v1 · 20 layers · 5 corners · 50 DRC rules

[1 Process Overview](#sec-1) · [2 Installation and Usage](#sec-2) · [3 Layer Definitions](#sec-3) · [4 Models and Process Corners](#sec-4) · [5 Schematic Symbols and Parameterized Layouts](#sec-5) · [6 Design Rule Checking (DRC)](#sec-6) · [7 Layout Versus Schematic (LVS)](#sec-7) · [8 Parasitic Extraction (PEX)](#sec-8) · [9 Verification and Limitations](#sec-9) · [10 Quality Assurance (QA) and Measured Results](#sec-10) · [11 Changes and Provenance](#sec-11)

<a id="sec-1"></a>

## 1. Process Overview

<!-- pdk:overview -->
mock40 is an open-source synthetic planar CMOS PDK based on 40 nm-class self-consistent design rules (nominal supply 1.1 V, minimum gate length `PO.W = 0.04 µm`). It provides 20 physical and marker layers (including Deep N-Well `DNW` and bipolar markers `PNP`/`NPN`), 4 routing metals (M1–M4), NP/PP implant layers, multi-finger/multi-contact MOS, poly resistor, stacked MOM capacitor, vertical parasitic PNP, and Deep N-Well isolated vertical NPN PCells, standard substrate/well vias (`M1_NW`/`M1_SUB`) and guardring templates (`NTAP_RING`/`PTAP_RING`), unified interactive CDF callbacks (Layout XL ready), and `VIRTUAL CONNECT`-free physical-substrate Calibre DRC/LVS/xRC decks.

**Scope and Units** — Device models use original synthetic BSIM4 4.8.1 and textbook Gummel-Poon (SPICE Level 1) parameters with zero foundry NDA content, are not calibrated to silicon foundry measurements, and are not qualified for commercial tapeout signoff. Geometric dimensions are in µm; both CDF and PCells accept unit-suffixed strings (e.g., `1u`, `0.04u`, `2u`) and snap automatically to the manufacturing grid of 0.005 µm. Capacitance is reported in fF, resistance in Ω, and BJT emitter area/perimeter (`EA`/`EP`) in µm² and µm.
<!-- /pdk -->

<a id="sec-2"></a>

## 2. Installation and Usage

<!-- pdk:usage -->
The [Calibre usage guide](README.md#calibre-rules) lists inputs and commands for [DRC](oa/Calibre/drc/mock40.drc), [LVS](oa/Calibre/lvs/mock40.lvs), and [xRC](oa/Calibre/rcx/mock40.pex). The full acceptance gate verifies all 50 geometric rules, physical-substrate LVS across 15 circuits (including parallel multi-finger reduction, multi-layer MOM extraction, vertical PNP/NPN BJT extraction, and missing-substrate-tap negative controls), and RC extraction on physical-tap inverters across M1 and V1/M2 spurs. xRC uses synthetic metal sheet resistance, screened ground capacitance, lateral and interlayer coupling, and via resistance without corner variation.

Each PDK directory delivers a **Cadence OA kit** (`oa/`), a **TED TPDK kit** (`ted/`), and an **Empyrean ePDK kit** (`epdk/`), generated directly by the SDK from the process spec. Offline preview builds, TED generation, and ePDK conversion require only Python 3.9+ from the repository root; full regressions require licensed Virtuoso, Spectre, and Calibre (verified on IC6.1.8, Spectre 19.1, and Calibre 2023.2).

```bash
python3 -m sdk check mock40
python3 -m sdk build mock40
python3 -m sdk ted mock40 --verify
python3 -m sdk test mock40
```

1. **Cadence OA flow (`oa/`)**: Add `INCLUDE /path/to/openpdk/pdks/mock40/oa/cds.lib` to a separate design workspace `cds.lib` and launch Virtuoso. `oa/mock40/libInit.il` automatically loads `oa/display.drf` and `oa/skill/callbacks.il` (`opdkMosCB`, `opdkResCB`, `opdkMomCB`, `opdkBjtCB`). Editing `w`/`wf`/`l`/`nf`/`m`, `botLayer`/`topLayer`, or BJT `we`/`le`/`m` triggers grid snapping, minimum clamping, and linked parameter updates (`ea`/`ep`); place `M1_NW`/`M1_SUB` vias or `NTAP_RING`/`PTAP_RING` guardrings for physical well and substrate contacts.
2. **TED flow (`ted/`)**: `ted/` bundles complete TPDK outputs ([main config](ted/mock40.yaml), [DRC rules](ted/drc.yaml), [guardring specs](ted/guardring_types.yaml), [integrity manifest](ted/tpdk.json), `layers/`, `cells/`, `models/`, `calibre/`, and `foundry/`). Run `python3 -m sdk ted mock40 --check` for offline SHA-256 tree auditing, or `python3 -m sdk ted mock40 --verify` on a local TED runtime for full GDS/DRC/LVS/OA PCell/Spectre verification.
3. **Dual-backend E2E layouts**: `qa/e2e/ota5t` (shared-diffusion ABBA mirror, 2D common-centroid diff pair, compact four-sided closed guardrings, and full-height side M3 power rails) and `qa/e2e/ring5` (continuous shared-diffusion 5-stage inverter array with top/bottom NTAP/PTAP tap rails) use TED by default with full Calibre DRC/LVS/xRC verification; when `ted/` or a local TED runtime is absent, they automatically fall back to an equivalent pure Virtuoso OA generator (also selectable explicitly via `--backend oa`).

PDKs with `technology` enabled require `strmout`, `strmin`, and KLayout Python (`klayout.db`). `oa/mapfile` maps `drawing` (datatype 0), `pin` (datatype 1), and `label` (datatype 2) for `PO` and `M1`–`M4`, streaming port text natively for Calibre LVS/xRC. See the [auto-generated display legend](manual/display.svg).

The delivery tree binds [oa/mock40](oa/mock40/) via [oa/cds.lib](oa/cds.lib) with per-device [PCell](oa/skill/pcell/), [CDF](oa/skill/cdf/), [symbol](oa/skill/symbol/), and [callbacks](oa/skill/callbacks.il), alongside [ted/](ted/) for TED and [epdk/](epdk/) for Empyrean Aether/ALPS/Argus/RCE. From source-only installs, run `python3 -m sdk deliver mock40 --oa` to build a standalone runtime tree. To rebuild and verify deliverables independently in an empty directory, run `python3 -m sdk reproduce mock40 --oa`.
<!-- /pdk -->

<a id="sec-3"></a>

## 3. Layer Definitions

### OD

<!-- pdk:layer/OD -->
Active (diffusion) area. Overlaps gate polysilicon to form MOS channels, automatically accommodating centered multi-contact arrays according to finger width; under `NP`/`NW` or `PP` coverage, also forms physical well and substrate taps.
<!-- /pdk -->

OA layer number 1, purpose `drawing`. GDS layer/datatype `1/0`, color `#39e778`, fill `grain`.

### PO

<!-- pdk:layer/PO -->
Gate polysilicon and resistor bars, supporting `drawing` (2/0), `pin` (2/1), and `label` (2/2). Extends beyond active edges on both ends per `PO.EXT.OD`.
<!-- /pdk -->

OA layer number 2, purpose `drawing`. GDS layer/datatype `2/0`, color `#ff494e`, fill `stripe`.

### CT

<!-- pdk:layer/CT -->
Contact cut (exact square 0.06 × 0.06 µm). Connects active or polysilicon to M1, subject to `OD.ENC.CT`, `PO.ENC.CT`, `M1.ENC.CT`, `CT.S`, and `PO.S.CT`.
<!-- /pdk -->

OA layer number 3, purpose `drawing`. GDS layer/datatype `3/0`, color `#f3f7ff`, fill `checker`.

### M1

<!-- pdk:layer/M1 -->
Metal 1 (vertical preferred routing), supporting `drawing` (10/0), `pin` (10/1), and `label` (10/2). Used for source/drain straps, local rails, and short interconnects.
<!-- /pdk -->

OA layer number 4, purpose `drawing`. GDS layer/datatype `10/0`, color `#23ceff`, fill `hatch`.

### NW

<!-- pdk:layer/NW -->
N-well. Auto-generated by PMOS PCells enclosing PMOS active by `NW.ENC.OD`; top-level layouts may merge multiple PMOS devices inside a continuous `NW` tied physically to `VDD` via `M1_NW` or `NTAP_RING`.
<!-- /pdk -->

OA layer number 5, purpose `drawing`. GDS layer/datatype `5/0`, color `#d0b45e`, fill `outline`.

### NP

<!-- pdk:layer/NP -->
N+ heavy implant layer covering NMOS source/drain and N-well tap (`NTAP`) active regions. Must satisfy `NP.W`, `NP.ENC.OD`, and strict non-overlap with `PP` (`NP.DISJOINT.PP`).
<!-- /pdk -->

OA layer number 6, purpose `drawing`. GDS layer/datatype `6/0`, color `#5ce6ff`, fill `outline`.

### PP

<!-- pdk:layer/PP -->
P+ heavy implant layer covering PMOS source/drain and P-substrate tap (`PTAP`) active regions. Must satisfy `PP.W`, `PP.ENC.OD`, and strict non-overlap with `NP` (`NP.DISJOINT.PP`).
<!-- /pdk -->

OA layer number 7, purpose `drawing`. GDS layer/datatype `7/0`, color `#ff80cf`, fill `outline`.

### RES

<!-- pdk:layer/RES -->
Polysilicon resistor recognition marker covering the effective body segment (length `l`). Must maintain `RES.S.CT` clearance from end contacts and never overlap `CT`.
<!-- /pdk -->

OA layer number 8, purpose `drawing`. GDS layer/datatype `20/1`, color `#cb8cf6`, fill `outline`.

### LVT

<!-- pdk:layer/LVT -->
Low-threshold implant marker covering full active and implant regions; mutually exclusive with `HVT`.
<!-- /pdk -->

OA layer number 9, purpose `drawing`. GDS layer/datatype `21/1`, color `#93cc56`, fill `outline`.

### HVT

<!-- pdk:layer/HVT -->
High-threshold implant marker covering full active and implant regions; mutually exclusive with `LVT`.
<!-- /pdk -->

OA layer number 10, purpose `drawing`. GDS layer/datatype `22/1`, color `#ff9366`, fill `outline`.

### M2

<!-- pdk:layer/M2 -->
Metal 2 (horizontal preferred routing), supporting `drawing` (12/0), `pin` (12/1), and `label` (12/2). Used for intermediate routing and single/multi-layer MOM capacitors.
<!-- /pdk -->

OA layer number 11, purpose `drawing`. GDS layer/datatype `12/0`, color `#ffcc32`, fill `backhatch`.

### MOM

<!-- pdk:layer/MOM -->
MOM capacitor recognition marker enclosing all interdigitated fingers and buses; together with covered `M1`–`M4` metals, determines the stack count `nlayer`.
<!-- /pdk -->

OA layer number 12, purpose `drawing`. GDS layer/datatype `23/1`, color `#56bbaf`, fill `outline`.

### V1

<!-- pdk:layer/V1 -->
Exact square via cut between M1 and M2 (0.07 × 0.07 µm), placed through standard via `VIA12`.
<!-- /pdk -->

OA layer number 13, purpose `drawing`. GDS layer/datatype `11/0`, color `#ef76ff`, fill `cross`.

### M3

<!-- pdk:layer/M3 -->
Metal 3 (vertical preferred routing), supporting `drawing` (14/0), `pin` (14/1), and `label` (14/2). Used for longer signal routes, power rails, and multi-layer MOM stacks.
<!-- /pdk -->

OA layer number 14, purpose `drawing`. GDS layer/datatype `14/0`, color `#ff60b5`, fill `hatch`.

### V2

<!-- pdk:layer/V2 -->
Exact square via cut between M2 and M3 (0.07 × 0.07 µm), placed through standard via `VIA23`.
<!-- /pdk -->

OA layer number 15, purpose `drawing`. GDS layer/datatype `13/0`, color `#ef76ff`, fill `cross`.

### M4

<!-- pdk:layer/M4 -->
Top thick metal 4 (horizontal preferred routing), supporting `drawing` (16/0), `pin` (16/1), and `label` (16/2). Used for global power/buses and multi-layer MOM stacks.
<!-- /pdk -->

OA layer number 16, purpose `drawing`. GDS layer/datatype `16/0`, color `#66f7bf`, fill `backhatch`.

### V3

<!-- pdk:layer/V3 -->
Exact square via cut between M3 and M4 (0.08 × 0.08 µm), placed through standard via `VIA34`; top enclosure `M4.ENC.V3` ensures a single-via M4 pad meets `M4.W`.
<!-- /pdk -->

OA layer number 17, purpose `drawing`. GDS layer/datatype `15/0`, color `#ef76ff`, fill `cross`.

### DNW

<!-- pdk:layer/DNW -->
Deep N-Well isolation layer used by isolated vertical `npn` bipolar devices. Combined with a surrounding `NW` sinker ring (`SCONNECT g_NW g_DNW`), `DNW` forms an isolated buried collector tub and encloses an isolated P-well pocket (`pwell_iso = g_DNW NOT g_NW`) electrically decoupled from the global P-substrate (`psub = die NOT g_DNW`). Subject to `DNW.W` and `DNW.S`.
<!-- /pdk -->

OA layer number 18, purpose `drawing`. GDS layer/datatype `8/0`, color `#e8b838`, fill `outline`.

### PNP

<!-- pdk:layer/PNP -->
Vertical parasitic PNP recognition marker enclosing the center P+ emitter (`PP` in `NW`), concentric N+ base tap ring (`NP` in `NW`), and outer P+ collector ring (`PP` in P-substrate). Subject to `PNP.W` and strict non-overlap with `NPN` (`PNP.DISJOINT.NPN`).
<!-- /pdk -->

OA layer number 19, purpose `drawing`. GDS layer/datatype `24/1`, color `#ff7b9c`, fill `outline`.

### NPN

<!-- pdk:layer/NPN -->
Deep N-Well vertical NPN recognition marker enclosing the center N+ emitter (`NP` in `pwell_iso`), concentric P+ base tap ring (`PP` in `pwell_iso`), outer N+ collector sinker ring (`NP` in `NW`), and `DNW` isolation tub (`NPN.ENC.DNW`). Subject to `NPN.W` and strict non-overlap with `PNP` (`PNP.DISJOINT.NPN`).
<!-- /pdk -->

OA layer number 20, purpose `drawing`. GDS layer/datatype `25/1`, color `#68d8ff`, fill `outline`.

### Manufacturing Grid and Routing

Manufacturing grid 0.005 µm, 1000 DBU per µm. All dimensions below are in µm.

| Layer | Preferred Direction | Min Width | Min Routing Spacing |
| --- | --- | --- | --- |
| M1 | vertical | 0.07 | 0.07 |
| M2 | horizontal | 0.07 | 0.07 |
| M3 | vertical | 0.07 | 0.07 |
| M4 | horizontal | 0.14 | 0.14 |

### Standard Vias

**M1_OD** — OD → CT → M1. Square cut 0.06, array spacing 0.09, lower enclosure 0.02, upper enclosure 0.02.

**M1_PO** — PO → CT → M1. Square cut 0.06, array spacing 0.09, lower enclosure 0.02, upper enclosure 0.02.

**M1_NW** — OD → CT → M1. Square cut 0.06, array spacing 0.09, lower enclosure 0.02, upper enclosure 0.02; additional enclosures: NP 0.05, NW 0.12.

**M1_SUB** — OD → CT → M1. Square cut 0.06, array spacing 0.09, lower enclosure 0.02, upper enclosure 0.02; additional enclosures: PP 0.05.

**VIA12** — M1 → V1 → M2. Square cut 0.07, array spacing 0.09, lower enclosure 0.02, upper enclosure 0.02.

**VIA23** — M2 → V2 → M3. Square cut 0.07, array spacing 0.09, lower enclosure 0.02, upper enclosure 0.02.

**VIA34** — M3 → V3 → M4. Square cut 0.08, array spacing 0.1, lower enclosure 0.02, upper enclosure 0.03.

<a id="sec-4"></a>

## 4. Models and Process Corners

### tt

<!-- pdk:corner/tt -->
Nominal (typical-typical) corner used as the baseline for sizing, electrical targets, and pre/post comparisons.
<!-- /pdk -->

BSIM4, supply 1.1 V, reference corner SVT vth0 = 0.4255 / -0.4605 V (offset vs nominal vto: N +0.02553 V / P +0.0605 V), sheet resistance multiplier 1. Spectre only.

### ff

<!-- pdk:corner/ff -->
Fast-fast corner with independent N and P parameter sets modeling increased drive strength.
<!-- /pdk -->

BSIM4, supply 1.1 V, effective Vth shift (vs TT): NMOS -0.03526 V / PMOS |Vth| -0.02216 V (SVT vth0 = 0.3903 / -0.4383 V), sheet resistance multiplier 0.9. Spectre only.

### ss

<!-- pdk:corner/ss -->
Slow-slow corner with independent N and P parameter sets modeling reduced drive strength.
<!-- /pdk -->

BSIM4, supply 1.1 V, effective Vth shift (vs TT): NMOS +0.03884 V / PMOS |Vth| +0.01794 V (SVT vth0 = 0.4644 / -0.4784 V), sheet resistance multiplier 1.1. Spectre only.

### sf

<!-- pdk:corner/sf -->
Slow-NMOS / fast-PMOS skewed corner combining SS NMOS and FF PMOS BSIM4 parameter sets at nominal sheet resistance to stress asymmetric rise/fall skew and analog headroom.
<!-- /pdk -->

BSIM4, supply 1.1 V, effective Vth shift (vs TT): NMOS +0.03884 V / PMOS |Vth| -0.02216 V (SVT vth0 = 0.4644 / -0.4383 V), sheet resistance multiplier 1. Spectre only.

### fs

<!-- pdk:corner/fs -->
Fast-NMOS / slow-PMOS skewed corner combining FF NMOS and SS PMOS BSIM4 parameter sets at nominal sheet resistance to stress asymmetric rise/fall skew and pull-down dominance.
<!-- /pdk -->

BSIM4, supply 1.1 V, effective Vth shift (vs TT): NMOS -0.03526 V / PMOS |Vth| +0.01794 V (SVT vth0 = 0.3903 / -0.4784 V), sheet resistance multiplier 1. Spectre only.

### nch

<!-- pdk:model/nch -->
Standard-Vt NMOS, BSIM4 4.8.1, SPICE Level 54. `vth0_V` is signed; `u0` is in cm²/(V·s), `vsat` in m/s, `ua_nm` and `lint_nm` scale by 1e-9, `ub_e18` by 1e-18, and `cg_p` sets effective `CGSO`/`CGDO` in pF/m.
<!-- /pdk -->

| Corner | Model Parameters |
| --- | --- |
| TT | level = 54, cg_p = 10, vth0_V = 0.425529, vdd_V = 1.1, toxe_nm = 1.65, dlc_nm = 15.8, u0 = 378.454, vsat = 17761.8, ua_nm = 0.45, ub_e18 = 0.760122, rdsw = 90, lint_nm = 0, voff = -0.204012, nfactor = 1.8, eta0 = 0.01, dsub = 1.4, pclm = 4.96743, pvag = 0, pdiblc2 = 0.00993486, lvth0 = 0.00377126, delta = 0.01, fnoimod = 1, tnoimod = 0, noia = 5.8e+40, noib = 2.9e+25, noic = 5.8e+08, em = 4.1e+07, ef = 1, ntnoi = 1 |
| FF | level = 54, cg_p = 14.7199, vth0_V = 0.390268, vdd_V = 1.1, toxe_nm = 1.65, dlc_nm = 15.8, u0 = 343.054, vsat = 19546.8, ua_nm = 0.45, ub_e18 = 0.731436, rdsw = 90, lint_nm = 0, voff = -0.202875, nfactor = 1.8, eta0 = 0.01, dsub = 1.4, pclm = 4.72343, pvag = 0, pdiblc2 = 0.00944686, lvth0 = 0.00261941, delta = 0.01, fnoimod = 1, tnoimod = 0, noia = 5.8e+40, noib = 2.9e+25, noic = 5.8e+08, em = 4.1e+07, ef = 1, ntnoi = 1 |
| SS | level = 54, cg_p = 10, vth0_V = 0.464368, vdd_V = 1.1, toxe_nm = 1.65, dlc_nm = 15.8, u0 = 482.727, vsat = 16438.3, ua_nm = 0.45, ub_e18 = 0.904378, rdsw = 90, lint_nm = 0, voff = -0.191058, nfactor = 1.8, eta0 = 0.01, dsub = 1.4, pclm = 5.30863, pvag = 0, pdiblc2 = 0.0106173, lvth0 = 0.00544879, delta = 0.01, fnoimod = 1, tnoimod = 0, noia = 5.8e+40, noib = 2.9e+25, noic = 5.8e+08, em = 4.1e+07, ef = 1, ntnoi = 1 |
| SF | level = 54, cg_p = 10, vth0_V = 0.464368, vdd_V = 1.1, toxe_nm = 1.65, dlc_nm = 15.8, u0 = 482.727, vsat = 16438.3, ua_nm = 0.45, ub_e18 = 0.904378, rdsw = 90, lint_nm = 0, voff = -0.191058, nfactor = 1.8, eta0 = 0.01, dsub = 1.4, pclm = 5.30863, pvag = 0, pdiblc2 = 0.0106173, lvth0 = 0.00544879, delta = 0.01, fnoimod = 1, tnoimod = 0, noia = 5.8e+40, noib = 2.9e+25, noic = 5.8e+08, em = 4.1e+07, ef = 1, ntnoi = 1 |
| FS | level = 54, cg_p = 10, vth0_V = 0.390268, vdd_V = 1.1, toxe_nm = 1.65, dlc_nm = 15.8, u0 = 343.054, vsat = 19546.8, ua_nm = 0.45, ub_e18 = 0.731436, rdsw = 90, lint_nm = 0, voff = -0.202875, nfactor = 1.8, eta0 = 0.01, dsub = 1.4, pclm = 4.72343, pvag = 0, pdiblc2 = 0.00944686, lvth0 = 0.00261941, delta = 0.01, fnoimod = 1, tnoimod = 0, noia = 5.8e+40, noib = 2.9e+25, noic = 5.8e+08, em = 4.1e+07, ef = 1, ntnoi = 1 |

### pch

<!-- pdk:model/pch -->
Standard-Vt PMOS, BSIM4 4.8.1, SPICE Level 54. `vth0_V` is signed; `u0` is in cm²/(V·s), `vsat` in m/s, `ua_nm` and `lint_nm` scale by 1e-9, `ub_e18` by 1e-18, and `cg_p` sets effective `CGSO`/`CGDO` in pF/m.
<!-- /pdk -->

| Corner | Model Parameters |
| --- | --- |
| TT | level = 54, cg_p = 10, vth0_V = -0.4605, vdd_V = 1.1, toxe_nm = 1.65, dlc_nm = 15.8, u0 = 194.344, vsat = 15000, ua_nm = 1.15, ub_e18 = 0.760122, rdsw = 90, lint_nm = 0, voff = -0.204012, nfactor = 1.8, eta0 = 0.01, dsub = 1.4, pclm = 4.96743, pvag = 0, pdiblc2 = 0.00993486, lvth0 = -0.00627645, delta = 0.01, fnoimod = 1, tnoimod = 0, noia = 1.8e+40, noib = 9e+24, noic = 1.8e+08, em = 4.1e+07, ef = 1, ntnoi = 1 |
| FF | level = 54, cg_p = 14.7199, vth0_V = -0.438342, vdd_V = 1.1, toxe_nm = 1.65, dlc_nm = 15.8, u0 = 194.832, vsat = 15000, ua_nm = 1.15, ub_e18 = 0.731436, rdsw = 90, lint_nm = 0, voff = -0.202875, nfactor = 1.8, eta0 = 0.01, dsub = 1.4, pclm = 4.72343, pvag = 0, pdiblc2 = 0.00944686, lvth0 = -0.00495611, delta = 0.01, fnoimod = 1, tnoimod = 0, noia = 1.8e+40, noib = 9e+24, noic = 1.8e+08, em = 4.1e+07, ef = 1, ntnoi = 1 |
| SS | level = 54, cg_p = 10, vth0_V = -0.478445, vdd_V = 1.1, toxe_nm = 1.65, dlc_nm = 15.8, u0 = 179.606, vsat = 15000, ua_nm = 1.15, ub_e18 = 0.904378, rdsw = 90, lint_nm = 0, voff = -0.191058, nfactor = 1.8, eta0 = 0.01, dsub = 1.4, pclm = 5.30863, pvag = 0, pdiblc2 = 0.0106173, lvth0 = -0.0064, delta = 0.01, fnoimod = 1, tnoimod = 0, noia = 1.8e+40, noib = 9e+24, noic = 1.8e+08, em = 4.1e+07, ef = 1, ntnoi = 1 |
| SF | level = 54, cg_p = 10, vth0_V = -0.438342, vdd_V = 1.1, toxe_nm = 1.65, dlc_nm = 15.8, u0 = 194.832, vsat = 15000, ua_nm = 1.15, ub_e18 = 0.731436, rdsw = 90, lint_nm = 0, voff = -0.202875, nfactor = 1.8, eta0 = 0.01, dsub = 1.4, pclm = 4.72343, pvag = 0, pdiblc2 = 0.00944686, lvth0 = -0.00495611, delta = 0.01, fnoimod = 1, tnoimod = 0, noia = 1.8e+40, noib = 9e+24, noic = 1.8e+08, em = 4.1e+07, ef = 1, ntnoi = 1 |
| FS | level = 54, cg_p = 10, vth0_V = -0.478445, vdd_V = 1.1, toxe_nm = 1.65, dlc_nm = 15.8, u0 = 179.606, vsat = 15000, ua_nm = 1.15, ub_e18 = 0.904378, rdsw = 90, lint_nm = 0, voff = -0.191058, nfactor = 1.8, eta0 = 0.01, dsub = 1.4, pclm = 5.30863, pvag = 0, pdiblc2 = 0.0106173, lvth0 = -0.0064, delta = 0.01, fnoimod = 1, tnoimod = 0, noia = 1.8e+40, noib = 9e+24, noic = 1.8e+08, em = 4.1e+07, ef = 1, ntnoi = 1 |

### rpoly

<!-- pdk:model/rpoly -->
Sheet-resistance model: `R = rsh_ohm × (l / w) / m`, where `l` is the effective `RES`-covered body length and `m` is the parallel multiplier. At TT, the example below evaluates to 400 Ω.

`Xtest a b rpoly w=1u l=4u m=1`
<!-- /pdk -->

| Corner | Model Parameters |
| --- | --- |
| TT | rsh_ohm = 100, isnoisy = 1 |
| FF | rsh_ohm = 90, isnoisy = 1 |
| SS | rsh_ohm = 110, isnoisy = 1 |
| SF | rsh_ohm = 100, isnoisy = 1 |
| FS | rsh_ohm = 100, isnoisy = 1 |

### nch_lvt

<!-- pdk:model/nch_lvt -->
Low-Vt NMOS, BSIM4 4.8.1, SPICE Level 54. `vth0_V` is signed; `u0` is in cm²/(V·s), `vsat` in m/s, `ua_nm` and `lint_nm` scale by 1e-9, `ub_e18` by 1e-18, and `cg_p` sets effective `CGSO`/`CGDO` in pF/m. Shifts threshold magnitude down by 80 mV.
<!-- /pdk -->

| Corner | Model Parameters |
| --- | --- |
| TT | level = 54, cg_p = 10, vth0_V = 0.345529, vdd_V = 1.1, toxe_nm = 1.65, dlc_nm = 15.8, u0 = 378.454, vsat = 17761.8, ua_nm = 0.45, ub_e18 = 0.760122, rdsw = 90, lint_nm = 0, voff = -0.204012, nfactor = 1.8, eta0 = 0.01, dsub = 1.4, pclm = 4.96743, pvag = 0, pdiblc2 = 0.00993486, lvth0 = 0.00377126, delta = 0.01, fnoimod = 1, tnoimod = 0, noia = 5.8e+40, noib = 2.9e+25, noic = 5.8e+08, em = 4.1e+07, ef = 1, ntnoi = 1 |
| FF | level = 54, cg_p = 14.7199, vth0_V = 0.310268, vdd_V = 1.1, toxe_nm = 1.65, dlc_nm = 15.8, u0 = 343.054, vsat = 19546.8, ua_nm = 0.45, ub_e18 = 0.731436, rdsw = 90, lint_nm = 0, voff = -0.202875, nfactor = 1.8, eta0 = 0.01, dsub = 1.4, pclm = 4.72343, pvag = 0, pdiblc2 = 0.00944686, lvth0 = 0.00261941, delta = 0.01, fnoimod = 1, tnoimod = 0, noia = 5.8e+40, noib = 2.9e+25, noic = 5.8e+08, em = 4.1e+07, ef = 1, ntnoi = 1 |
| SS | level = 54, cg_p = 10, vth0_V = 0.384368, vdd_V = 1.1, toxe_nm = 1.65, dlc_nm = 15.8, u0 = 482.727, vsat = 16438.3, ua_nm = 0.45, ub_e18 = 0.904378, rdsw = 90, lint_nm = 0, voff = -0.191058, nfactor = 1.8, eta0 = 0.01, dsub = 1.4, pclm = 5.30863, pvag = 0, pdiblc2 = 0.0106173, lvth0 = 0.00544879, delta = 0.01, fnoimod = 1, tnoimod = 0, noia = 5.8e+40, noib = 2.9e+25, noic = 5.8e+08, em = 4.1e+07, ef = 1, ntnoi = 1 |
| SF | level = 54, cg_p = 10, vth0_V = 0.384368, vdd_V = 1.1, toxe_nm = 1.65, dlc_nm = 15.8, u0 = 482.727, vsat = 16438.3, ua_nm = 0.45, ub_e18 = 0.904378, rdsw = 90, lint_nm = 0, voff = -0.191058, nfactor = 1.8, eta0 = 0.01, dsub = 1.4, pclm = 5.30863, pvag = 0, pdiblc2 = 0.0106173, lvth0 = 0.00544879, delta = 0.01, fnoimod = 1, tnoimod = 0, noia = 5.8e+40, noib = 2.9e+25, noic = 5.8e+08, em = 4.1e+07, ef = 1, ntnoi = 1 |
| FS | level = 54, cg_p = 10, vth0_V = 0.310268, vdd_V = 1.1, toxe_nm = 1.65, dlc_nm = 15.8, u0 = 343.054, vsat = 19546.8, ua_nm = 0.45, ub_e18 = 0.731436, rdsw = 90, lint_nm = 0, voff = -0.202875, nfactor = 1.8, eta0 = 0.01, dsub = 1.4, pclm = 4.72343, pvag = 0, pdiblc2 = 0.00944686, lvth0 = 0.00261941, delta = 0.01, fnoimod = 1, tnoimod = 0, noia = 5.8e+40, noib = 2.9e+25, noic = 5.8e+08, em = 4.1e+07, ef = 1, ntnoi = 1 |

### pch_lvt

<!-- pdk:model/pch_lvt -->
Low-Vt PMOS, BSIM4 4.8.1, SPICE Level 54. `vth0_V` is signed; `u0` is in cm²/(V·s), `vsat` in m/s, `ua_nm` and `lint_nm` scale by 1e-9, `ub_e18` by 1e-18, and `cg_p` sets effective `CGSO`/`CGDO` in pF/m. Shifts threshold magnitude down by 80 mV.
<!-- /pdk -->

| Corner | Model Parameters |
| --- | --- |
| TT | level = 54, cg_p = 10, vth0_V = -0.3805, vdd_V = 1.1, toxe_nm = 1.65, dlc_nm = 15.8, u0 = 194.344, vsat = 15000, ua_nm = 1.15, ub_e18 = 0.760122, rdsw = 90, lint_nm = 0, voff = -0.204012, nfactor = 1.8, eta0 = 0.01, dsub = 1.4, pclm = 4.96743, pvag = 0, pdiblc2 = 0.00993486, lvth0 = -0.00627645, delta = 0.01, fnoimod = 1, tnoimod = 0, noia = 1.8e+40, noib = 9e+24, noic = 1.8e+08, em = 4.1e+07, ef = 1, ntnoi = 1 |
| FF | level = 54, cg_p = 14.7199, vth0_V = -0.358342, vdd_V = 1.1, toxe_nm = 1.65, dlc_nm = 15.8, u0 = 194.832, vsat = 15000, ua_nm = 1.15, ub_e18 = 0.731436, rdsw = 90, lint_nm = 0, voff = -0.202875, nfactor = 1.8, eta0 = 0.01, dsub = 1.4, pclm = 4.72343, pvag = 0, pdiblc2 = 0.00944686, lvth0 = -0.00495611, delta = 0.01, fnoimod = 1, tnoimod = 0, noia = 1.8e+40, noib = 9e+24, noic = 1.8e+08, em = 4.1e+07, ef = 1, ntnoi = 1 |
| SS | level = 54, cg_p = 10, vth0_V = -0.398444, vdd_V = 1.1, toxe_nm = 1.65, dlc_nm = 15.8, u0 = 179.606, vsat = 15000, ua_nm = 1.15, ub_e18 = 0.904378, rdsw = 90, lint_nm = 0, voff = -0.191058, nfactor = 1.8, eta0 = 0.01, dsub = 1.4, pclm = 5.30863, pvag = 0, pdiblc2 = 0.0106173, lvth0 = -0.0064, delta = 0.01, fnoimod = 1, tnoimod = 0, noia = 1.8e+40, noib = 9e+24, noic = 1.8e+08, em = 4.1e+07, ef = 1, ntnoi = 1 |
| SF | level = 54, cg_p = 10, vth0_V = -0.358342, vdd_V = 1.1, toxe_nm = 1.65, dlc_nm = 15.8, u0 = 194.832, vsat = 15000, ua_nm = 1.15, ub_e18 = 0.731436, rdsw = 90, lint_nm = 0, voff = -0.202875, nfactor = 1.8, eta0 = 0.01, dsub = 1.4, pclm = 4.72343, pvag = 0, pdiblc2 = 0.00944686, lvth0 = -0.00495611, delta = 0.01, fnoimod = 1, tnoimod = 0, noia = 1.8e+40, noib = 9e+24, noic = 1.8e+08, em = 4.1e+07, ef = 1, ntnoi = 1 |
| FS | level = 54, cg_p = 10, vth0_V = -0.398444, vdd_V = 1.1, toxe_nm = 1.65, dlc_nm = 15.8, u0 = 179.606, vsat = 15000, ua_nm = 1.15, ub_e18 = 0.904378, rdsw = 90, lint_nm = 0, voff = -0.191058, nfactor = 1.8, eta0 = 0.01, dsub = 1.4, pclm = 5.30863, pvag = 0, pdiblc2 = 0.0106173, lvth0 = -0.0064, delta = 0.01, fnoimod = 1, tnoimod = 0, noia = 1.8e+40, noib = 9e+24, noic = 1.8e+08, em = 4.1e+07, ef = 1, ntnoi = 1 |

### nch_hvt

<!-- pdk:model/nch_hvt -->
High-Vt NMOS, BSIM4 4.8.1, SPICE Level 54. `vth0_V` is signed; `u0` is in cm²/(V·s), `vsat` in m/s, `ua_nm` and `lint_nm` scale by 1e-9, `ub_e18` by 1e-18, and `cg_p` sets effective `CGSO`/`CGDO` in pF/m. Shifts threshold magnitude up by 80 mV.
<!-- /pdk -->

| Corner | Model Parameters |
| --- | --- |
| TT | level = 54, cg_p = 10, vth0_V = 0.505529, vdd_V = 1.1, toxe_nm = 1.65, dlc_nm = 15.8, u0 = 378.454, vsat = 17761.8, ua_nm = 0.45, ub_e18 = 0.760122, rdsw = 90, lint_nm = 0, voff = -0.204012, nfactor = 1.8, eta0 = 0.01, dsub = 1.4, pclm = 4.96743, pvag = 0, pdiblc2 = 0.00993486, lvth0 = 0.00377126, delta = 0.01, fnoimod = 1, tnoimod = 0, noia = 5.8e+40, noib = 2.9e+25, noic = 5.8e+08, em = 4.1e+07, ef = 1, ntnoi = 1 |
| FF | level = 54, cg_p = 14.7199, vth0_V = 0.470268, vdd_V = 1.1, toxe_nm = 1.65, dlc_nm = 15.8, u0 = 343.054, vsat = 19546.8, ua_nm = 0.45, ub_e18 = 0.731436, rdsw = 90, lint_nm = 0, voff = -0.202875, nfactor = 1.8, eta0 = 0.01, dsub = 1.4, pclm = 4.72343, pvag = 0, pdiblc2 = 0.00944686, lvth0 = 0.00261941, delta = 0.01, fnoimod = 1, tnoimod = 0, noia = 5.8e+40, noib = 2.9e+25, noic = 5.8e+08, em = 4.1e+07, ef = 1, ntnoi = 1 |
| SS | level = 54, cg_p = 10, vth0_V = 0.544368, vdd_V = 1.1, toxe_nm = 1.65, dlc_nm = 15.8, u0 = 482.727, vsat = 16438.3, ua_nm = 0.45, ub_e18 = 0.904378, rdsw = 90, lint_nm = 0, voff = -0.191058, nfactor = 1.8, eta0 = 0.01, dsub = 1.4, pclm = 5.30863, pvag = 0, pdiblc2 = 0.0106173, lvth0 = 0.00544879, delta = 0.01, fnoimod = 1, tnoimod = 0, noia = 5.8e+40, noib = 2.9e+25, noic = 5.8e+08, em = 4.1e+07, ef = 1, ntnoi = 1 |
| SF | level = 54, cg_p = 10, vth0_V = 0.544368, vdd_V = 1.1, toxe_nm = 1.65, dlc_nm = 15.8, u0 = 482.727, vsat = 16438.3, ua_nm = 0.45, ub_e18 = 0.904378, rdsw = 90, lint_nm = 0, voff = -0.191058, nfactor = 1.8, eta0 = 0.01, dsub = 1.4, pclm = 5.30863, pvag = 0, pdiblc2 = 0.0106173, lvth0 = 0.00544879, delta = 0.01, fnoimod = 1, tnoimod = 0, noia = 5.8e+40, noib = 2.9e+25, noic = 5.8e+08, em = 4.1e+07, ef = 1, ntnoi = 1 |
| FS | level = 54, cg_p = 10, vth0_V = 0.470268, vdd_V = 1.1, toxe_nm = 1.65, dlc_nm = 15.8, u0 = 343.054, vsat = 19546.8, ua_nm = 0.45, ub_e18 = 0.731436, rdsw = 90, lint_nm = 0, voff = -0.202875, nfactor = 1.8, eta0 = 0.01, dsub = 1.4, pclm = 4.72343, pvag = 0, pdiblc2 = 0.00944686, lvth0 = 0.00261941, delta = 0.01, fnoimod = 1, tnoimod = 0, noia = 5.8e+40, noib = 2.9e+25, noic = 5.8e+08, em = 4.1e+07, ef = 1, ntnoi = 1 |

### pch_hvt

<!-- pdk:model/pch_hvt -->
High-Vt PMOS, BSIM4 4.8.1, SPICE Level 54. `vth0_V` is signed; `u0` is in cm²/(V·s), `vsat` in m/s, `ua_nm` and `lint_nm` scale by 1e-9, `ub_e18` by 1e-18, and `cg_p` sets effective `CGSO`/`CGDO` in pF/m. Shifts threshold magnitude up by 80 mV.
<!-- /pdk -->

| Corner | Model Parameters |
| --- | --- |
| TT | level = 54, cg_p = 10, vth0_V = -0.5405, vdd_V = 1.1, toxe_nm = 1.65, dlc_nm = 15.8, u0 = 194.344, vsat = 15000, ua_nm = 1.15, ub_e18 = 0.760122, rdsw = 90, lint_nm = 0, voff = -0.204012, nfactor = 1.8, eta0 = 0.01, dsub = 1.4, pclm = 4.96743, pvag = 0, pdiblc2 = 0.00993486, lvth0 = -0.00627645, delta = 0.01, fnoimod = 1, tnoimod = 0, noia = 1.8e+40, noib = 9e+24, noic = 1.8e+08, em = 4.1e+07, ef = 1, ntnoi = 1 |
| FF | level = 54, cg_p = 14.7199, vth0_V = -0.518342, vdd_V = 1.1, toxe_nm = 1.65, dlc_nm = 15.8, u0 = 194.832, vsat = 15000, ua_nm = 1.15, ub_e18 = 0.731436, rdsw = 90, lint_nm = 0, voff = -0.202875, nfactor = 1.8, eta0 = 0.01, dsub = 1.4, pclm = 4.72343, pvag = 0, pdiblc2 = 0.00944686, lvth0 = -0.00495611, delta = 0.01, fnoimod = 1, tnoimod = 0, noia = 1.8e+40, noib = 9e+24, noic = 1.8e+08, em = 4.1e+07, ef = 1, ntnoi = 1 |
| SS | level = 54, cg_p = 10, vth0_V = -0.558445, vdd_V = 1.1, toxe_nm = 1.65, dlc_nm = 15.8, u0 = 179.606, vsat = 15000, ua_nm = 1.15, ub_e18 = 0.904378, rdsw = 90, lint_nm = 0, voff = -0.191058, nfactor = 1.8, eta0 = 0.01, dsub = 1.4, pclm = 5.30863, pvag = 0, pdiblc2 = 0.0106173, lvth0 = -0.0064, delta = 0.01, fnoimod = 1, tnoimod = 0, noia = 1.8e+40, noib = 9e+24, noic = 1.8e+08, em = 4.1e+07, ef = 1, ntnoi = 1 |
| SF | level = 54, cg_p = 10, vth0_V = -0.518342, vdd_V = 1.1, toxe_nm = 1.65, dlc_nm = 15.8, u0 = 194.832, vsat = 15000, ua_nm = 1.15, ub_e18 = 0.731436, rdsw = 90, lint_nm = 0, voff = -0.202875, nfactor = 1.8, eta0 = 0.01, dsub = 1.4, pclm = 4.72343, pvag = 0, pdiblc2 = 0.00944686, lvth0 = -0.00495611, delta = 0.01, fnoimod = 1, tnoimod = 0, noia = 1.8e+40, noib = 9e+24, noic = 1.8e+08, em = 4.1e+07, ef = 1, ntnoi = 1 |
| FS | level = 54, cg_p = 10, vth0_V = -0.558445, vdd_V = 1.1, toxe_nm = 1.65, dlc_nm = 15.8, u0 = 179.606, vsat = 15000, ua_nm = 1.15, ub_e18 = 0.904378, rdsw = 90, lint_nm = 0, voff = -0.191058, nfactor = 1.8, eta0 = 0.01, dsub = 1.4, pclm = 5.30863, pvag = 0, pdiblc2 = 0.0106173, lvth0 = -0.0064, delta = 0.01, fnoimod = 1, tnoimod = 0, noia = 1.8e+40, noib = 9e+24, noic = 1.8e+08, em = 4.1e+07, ef = 1, ntnoi = 1 |

### mom

<!-- pdk:model/mom -->
Edge-capacitance analytical model: C (fF) = `nlayer × (nfinger − 1) × (l_um − 0.14) × edge_ff_um`, shared across corners. Netlists pass `l_um` in µm, total fingers as `nfinger`, and stacked metal count as `nlayer` (`topLayer − botLayer + 1`). The single-layer default example yields ~2.316 fF, and an M1–M3 3-layer stack yields ~6.948 fF.

`X1 a b mom l_um=4 nfinger=4 nlayer=1`
<!-- /pdk -->

| Corner | Model Parameters |
| --- | --- |
| TT | edge_ff_um = 0.2, mom_fw_um = 0.14 |
| FF | edge_ff_um = 0.2, mom_fw_um = 0.14 |
| SS | edge_ff_um = 0.2, mom_fw_um = 0.14 |
| SF | edge_ff_um = 0.2, mom_fw_um = 0.14 |
| FS | edge_ff_um = 0.2, mom_fw_um = 0.14 |

### pnp

<!-- pdk:model/pnp -->
Synthetic vertical parasitic substrate PNP modeled with standard SPICE Level 1 Gummel-Poon (`pnp_core`, textbook low-gain CMOS parasitic `BF = 10` at TT) wrapped by a 3-terminal `subckt pnp (c b e)` with geometry-scaled emitter area factor `area = (we × le) / (2u × 2u)` and parallel multiplier `m`. At 27 °C forward-active bias (`Veb = 0.70 V`, `Vec = 0.80 V`, default `2 × 2 µm`), TT collector current is ~6.20 µA (`β ≈ 9.44`); `SF` follows fast-P (`+25% IS`, `+20% BF`) and `FS` follows slow-P (`−20% IS`, `−20% BF`). Intended for bandgap references (`ΔVbe`), PTAT current sources, and teaching flows; 100% original synthetic parameters with zero foundry NDA content.

`Q1 (c b e) pnp we=2u le=2u m=1`
<!-- /pdk -->

| Corner | Model Parameters |
| --- | --- |
| TT | level = 1, is_A = 1.5e-17, bf = 10, vaf_V = 50, ikf_A = 0.005, rb_ohm = 40, re_ohm = 4, rc_ohm = 20, ic_anchor_uA = 6.1948, beta_anchor = 9.441, kf = 1e-15, af = 1 |
| FF | level = 1, is_A = 1.875e-17, bf = 12, vaf_V = 50, ikf_A = 0.005, rb_ohm = 36, re_ohm = 3.6, rc_ohm = 18, ic_anchor_uA = 7.7406, beta_anchor = 11.303, kf = 1e-15, af = 1 |
| SS | level = 1, is_A = 1.2e-17, bf = 8, vaf_V = 50, ikf_A = 0.005, rb_ohm = 44, re_ohm = 4.4, rc_ohm = 22, ic_anchor_uA = 4.9571, beta_anchor = 7.571, kf = 1e-15, af = 1 |
| SF | level = 1, is_A = 1.875e-17, bf = 12, vaf_V = 50, ikf_A = 0.005, rb_ohm = 40, re_ohm = 4, rc_ohm = 20, ic_anchor_uA = 7.7388, beta_anchor = 11.303, kf = 1e-15, af = 1 |
| FS | level = 1, is_A = 1.2e-17, bf = 8, vaf_V = 50, ikf_A = 0.005, rb_ohm = 40, re_ohm = 4, rc_ohm = 20, ic_anchor_uA = 4.9581, beta_anchor = 7.571, kf = 1e-15, af = 1 |

### npn

<!-- pdk:model/npn -->
Synthetic Deep N-Well isolated vertical NPN modeled with standard SPICE Level 1 Gummel-Poon (`npn_core`, textbook moderate-gain `BF = 80` at TT) wrapped by a 3-terminal `subckt npn (c b e)` with geometry-scaled emitter area factor `area = (we × le) / (2u × 2u)` and parallel multiplier `m`. At 27 °C forward-active bias (`Vbe = 0.70 V`, `Vce = 0.80 V`, default `2 × 2 µm`), TT collector current is ~8.17 µA (`β ≈ 71.0`); `FS` follows fast-N (`+25% IS`, `+20% BF`) and `SF` follows slow-N (`−20% IS`, `−20% BF`). Because the collector is isolated inside `DNW`, `npn` supports arbitrary collector bias for differential pairs, bandgap cores, and output buffers; 100% original synthetic parameters with zero foundry NDA content.

`Q1 (c b e) npn we=2u le=2u m=1`
<!-- /pdk -->

| Corner | Model Parameters |
| --- | --- |
| TT | level = 1, is_A = 2e-17, bf = 80, vaf_V = 45, ikf_A = 0.008, rb_ohm = 25, re_ohm = 3, rc_ohm = 12, ic_anchor_uA = 8.1706, beta_anchor = 70.946, kf = 5e-16, af = 1 |
| FF | level = 1, is_A = 2.5e-17, bf = 96, vaf_V = 45, ikf_A = 0.008, rb_ohm = 22.5, re_ohm = 2.7, rc_ohm = 10.8, ic_anchor_uA = 10.2094, beta_anchor = 84.112, kf = 5e-16, af = 1 |
| SS | level = 1, is_A = 1.6e-17, bf = 64, vaf_V = 45, ikf_A = 0.008, rb_ohm = 27.5, re_ohm = 3.3, rc_ohm = 13.2, ic_anchor_uA = 6.5385, beta_anchor = 57.452, kf = 5e-16, af = 1 |
| SF | level = 1, is_A = 1.6e-17, bf = 64, vaf_V = 45, ikf_A = 0.008, rb_ohm = 25, re_ohm = 3, rc_ohm = 12, ic_anchor_uA = 6.5391, beta_anchor = 57.452, kf = 5e-16, af = 1 |
| FS | level = 1, is_A = 2.5e-17, bf = 96, vaf_V = 45, ikf_A = 0.008, rb_ohm = 25, re_ohm = 3, rc_ohm = 12, ic_anchor_uA = 10.208, beta_anchor = 84.112, kf = 5e-16, af = 1 |

### Device Noise Models (BSIM4 1/f + Thermal & Resistor Johnson Noise)

BSIM4 unified flicker noise (`fnoimod=1`, `ef=1`, `em=4.1e+07`) and charge-based channel thermal noise (`tnoimod=0`, `ntnoi=1`) are embedded in every corner `.sp` deck and `mc.sp`. Poly resistors include `isnoisy=yes` for Johnson thermal noise `4kT/R`.

| Polarity | `fnoimod` | `tnoimod` | `noia` | `noib` | `noic` | `em` | `ef` | `ntnoi` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| NMOS | 1 | 0 | `5.8e+40` | `2.9e+25` | `5.8e+08` | `4.1e+07` | 1 | 1 |
| PMOS | 1 | 0 | `1.8e+40` | `9e+24` | `1.8e+08` | `4.1e+07` | 1 | 1 |

### Statistical Monte Carlo Models (Process + Pelgrom Mismatch)

Statistical simulation is provided by `oa/models/spectre/mc.scs` (and `section=mc` in `toplevel.scs`). Each MOSFET uses an `inline subckt` wrapping the TT BSIM4 core model (`<dev>_mc_core`) so existing schematic netlists and operating-point saves (`M1:gm`, `M1:gds`) work unchanged. Local mismatch follows Pelgrom area scaling: `sigma(dVth) = Avt / sqrt(W*L)` and `sigma(dBeta/Beta) = Abeta / sqrt(W*L)` (area in µm²).

| Variation Scope | Parameter | NMOS / R | PMOS / C | Unit |
| --- | --- | ---: | ---: | --- |
| Global Process (1σ) | Threshold shift `dvth` | 10 | 10 | mV |
| Global Process (1σ) | Mobility shift `du0/u0` | 3 | 3 | % |
| Global Process (1σ) | Passive `dR/R`, `dC/C` | 3.3 | 3 | % |
| Local Mismatch (1σ) | Pelgrom `Avt` | 2.4 | 2.7 | mV·µm |
| Local Mismatch (1σ) | Pelgrom `Abeta` | 1 | 1.2 | %·µm |
| Local Mismatch (1σ) | Passive `Ar`, `Ac` | 1.5 | 0.8 | %·µm |
| Global Process (1σ) | BJT `dIS/IS` | 4 | 4 | % |
| Local Mismatch (1σ) | BJT `Avbe` | 1.5 | 1.5 | mV·µm |

```spectre
include "oa/models/spectre/toplevel.scs" section=mc
mc_run montecarlo numruns=100 variations=all seed=12345 {
  dcop dc
}
```

<a id="sec-5"></a>

## 5. Schematic Symbols and Parameterized Layouts

### nch · symbol

<!-- pdk:symbol/nch -->
Standard-Vt NMOS symbol: drain `D` at top, source `S` at bottom, gate `G` at left, bulk `B` at right (tied to `vss` in inverters). Supports `w` (total width), `wf` (finger width), `l` (gate length), `nf` (fingers), and `m` (multiplier), kept grid-aligned and coupled via `opdkMosCB`.
<!-- /pdk -->

Pin order `D G S B` · CDF defaults `w=1u, wf=1u, l=0.04u, nf=1, m=1` · Views `symbol, spectre, auCdl, auLvs`

![nch structure and dimensions](manual/symbol/nch.svg)

### pch · symbol

<!-- pdk:symbol/pch -->
Standard-Vt PMOS symbol: source `S` at top, drain `D` at bottom, gate `G` at left, bulk `B` at right (tied to `vdd` in inverters). Supports `w` (total width), `wf` (finger width), `l` (gate length), `nf` (fingers), and `m` (multiplier), kept grid-aligned and coupled via `opdkMosCB`.
<!-- /pdk -->

Pin order `D G S B` · CDF defaults `w=1u, wf=1u, l=0.04u, nf=1, m=1` · Views `symbol, spectre, auCdl, auLvs`

![pch structure and dimensions](manual/symbol/pch.svg)

### nch_lvt · symbol

<!-- pdk:symbol/nch_lvt -->
Low-Vt NMOS symbol: drain `D` at top, source `S` at bottom, gate `G` at left, bulk `B` at right (tied to `vss` in inverters). Supports `w` (total width), `wf` (finger width), `l` (gate length), `nf` (fingers), and `m` (multiplier), kept grid-aligned and coupled via `opdkMosCB`.
<!-- /pdk -->

Pin order `D G S B` · CDF defaults `w=1u, wf=1u, l=0.04u, nf=1, m=1` · Views `symbol, spectre, auCdl, auLvs`

![nch_lvt structure and dimensions](manual/symbol/nch_lvt.svg)

### pch_lvt · symbol

<!-- pdk:symbol/pch_lvt -->
Low-Vt PMOS symbol: source `S` at top, drain `D` at bottom, gate `G` at left, bulk `B` at right (tied to `vdd` in inverters). Supports `w` (total width), `wf` (finger width), `l` (gate length), `nf` (fingers), and `m` (multiplier), kept grid-aligned and coupled via `opdkMosCB`.
<!-- /pdk -->

Pin order `D G S B` · CDF defaults `w=1u, wf=1u, l=0.04u, nf=1, m=1` · Views `symbol, spectre, auCdl, auLvs`

![pch_lvt structure and dimensions](manual/symbol/pch_lvt.svg)

### nch_hvt · symbol

<!-- pdk:symbol/nch_hvt -->
High-Vt NMOS symbol: drain `D` at top, source `S` at bottom, gate `G` at left, bulk `B` at right (tied to `vss` in inverters). Supports `w` (total width), `wf` (finger width), `l` (gate length), `nf` (fingers), and `m` (multiplier), kept grid-aligned and coupled via `opdkMosCB`.
<!-- /pdk -->

Pin order `D G S B` · CDF defaults `w=1u, wf=1u, l=0.04u, nf=1, m=1` · Views `symbol, spectre, auCdl, auLvs`

![nch_hvt structure and dimensions](manual/symbol/nch_hvt.svg)

### pch_hvt · symbol

<!-- pdk:symbol/pch_hvt -->
High-Vt PMOS symbol: source `S` at top, drain `D` at bottom, gate `G` at left, bulk `B` at right (tied to `vdd` in inverters). Supports `w` (total width), `wf` (finger width), `l` (gate length), `nf` (fingers), and `m` (multiplier), kept grid-aligned and coupled via `opdkMosCB`.
<!-- /pdk -->

Pin order `D G S B` · CDF defaults `w=1u, wf=1u, l=0.04u, nf=1, m=1` · Views `symbol, spectre, auCdl, auLvs`

![pch_hvt structure and dimensions](manual/symbol/pch_hvt.svg)

### rpoly · symbol

<!-- pdk:symbol/rpoly -->
Two-terminal polysilicon resistor symbol (`A` top, `B` bottom). Supports `w` (bar width), `l` (effective resistor length), and `m` (multiplier), validated for minimum bounds and grid snapping via `opdkResCB`.
<!-- /pdk -->

Pin order `A B` · CDF defaults `w=1u, l=4u, m=1` · Views `symbol, spectre, auCdl, auLvs`

![rpoly structure and dimensions](manual/symbol/rpoly.svg)

### mom · symbol

<!-- pdk:symbol/mom -->
Two-terminal single/multi-layer interdigitated MOM capacitor symbol (`A` top, `B` bottom). Supports `l` (finger length in µm), `m` (total fingers), `botLayer`/`topLayer` (metal indices 1–4), and auto-computed `nlayer` via `opdkMomCB`.
<!-- /pdk -->

Pin order `A B` · CDF defaults `l=4, m=4, botLayer=2, topLayer=2, nlayer=1` · Views `symbol, spectre, auCdl, auLvs`

![mom structure and dimensions](manual/symbol/mom.svg)

### pnp · symbol

<!-- pdk:symbol/pnp -->
Three-terminal IEEE vertical PNP bipolar symbol: collector `C` at bottom, base `B` at left, emitter `E` at top with an inward emitter arrow. Supports `we` (emitter width), `le` (emitter length), and `m` (multiplier), with derived read-only `ea` (µm²) and `ep` (µm) kept grid-snapped and synchronized by `opdkBjtCB`.
<!-- /pdk -->

Pin order `C B E` · CDF defaults `we=2u, le=2u, ea=4, ep=8, m=1` · Views `symbol, spectre, auCdl, auLvs`

![pnp structure and dimensions](manual/symbol/pnp.svg)

### npn · symbol

<!-- pdk:symbol/npn -->
Three-terminal IEEE Deep N-Well vertical NPN bipolar symbol: collector `C` at top, base `B` at left, emitter `E` at bottom with an outward emitter arrow. Supports `we` (emitter width), `le` (emitter length), and `m` (multiplier), with derived read-only `ea` (µm²) and `ep` (µm) kept grid-snapped and synchronized by `opdkBjtCB`.
<!-- /pdk -->

Pin order `C B E` · CDF defaults `we=2u, le=2u, ea=4, ep=8, m=1` · Views `symbol, spectre, auCdl, auLvs`

![npn structure and dimensions](manual/symbol/npn.svg)

### nch · layout

<!-- pdk:pcell/nch -->
Standard-Vt multi-finger, multi-contact NMOS PCell. Automatically generates `NP` implant, S/D `M1` straps, and centered `CT` contact arrays sized to finger width `wf = w / nf`, with no Vt marker. Placed in P-substrate (outside `NW`), exposing physical `D`/`G`/`S` pins while the bulk ties via top-level `M1_SUB`/`PTAP_RING`. Parameters `w`, `l`, and `nf` match schematic CDF (unit-suffixed strings supported; default `w=1u, l=0.04u, nf=1`).
<!-- /pdk -->

Ports `D G S B` · Marker layer `none`

![nch structure and dimensions](manual/pcell/nch.svg)

### pch · layout

<!-- pdk:pcell/pch -->
Standard-Vt multi-finger, multi-contact PMOS PCell. Automatically generates `PP` implant, S/D `M1` straps, and centered `CT` contact arrays sized to finger width `wf = w / nf`, with no Vt marker. Includes an `NW` well (with `B` pin), tied physically to supply via top-level `M1_NW`/`NTAP_RING`. Parameters `w`, `l`, and `nf` match schematic CDF (unit-suffixed strings supported; default `w=1u, l=0.04u, nf=1`).
<!-- /pdk -->

Ports `D G S B` · Marker layer `none`

![pch structure and dimensions](manual/pcell/pch.svg)

### rpoly · layout

<!-- pdk:pcell/rpoly -->
Two-terminal multi-contact poly bar resistor PCell. Effective `RES`-covered body length is `l`, while both polysilicon contact heads keep strict `RES.S.CT` clearance from `RES` and auto-array `CT` contacts and `M1` end pads across bar width `w` (default `w=1u, l=4u`).
<!-- /pdk -->

Ports `A B` · Marker layer `RES`

![rpoly structure and dimensions](manual/pcell/rpoly.svg)

### nch_lvt · layout

<!-- pdk:pcell/nch_lvt -->
Low-Vt multi-finger, multi-contact NMOS PCell. Automatically generates `NP` implant, S/D `M1` straps, and centered `CT` contact arrays sized to finger width `wf = w / nf`, with an `LVT` marker covering active. Placed in P-substrate (outside `NW`), exposing physical `D`/`G`/`S` pins while the bulk ties via top-level `M1_SUB`/`PTAP_RING`. Parameters `w`, `l`, and `nf` match schematic CDF (unit-suffixed strings supported; default `w=1u, l=0.04u, nf=1`).
<!-- /pdk -->

Ports `D G S B` · Marker layer `LVT`

![nch_lvt structure and dimensions](manual/pcell/nch_lvt.svg)

### pch_lvt · layout

<!-- pdk:pcell/pch_lvt -->
Low-Vt multi-finger, multi-contact PMOS PCell. Automatically generates `PP` implant, S/D `M1` straps, and centered `CT` contact arrays sized to finger width `wf = w / nf`, with an `LVT` marker covering active. Includes an `NW` well (with `B` pin), tied physically to supply via top-level `M1_NW`/`NTAP_RING`. Parameters `w`, `l`, and `nf` match schematic CDF (unit-suffixed strings supported; default `w=1u, l=0.04u, nf=1`).
<!-- /pdk -->

Ports `D G S B` · Marker layer `LVT`

![pch_lvt structure and dimensions](manual/pcell/pch_lvt.svg)

### nch_hvt · layout

<!-- pdk:pcell/nch_hvt -->
High-Vt multi-finger, multi-contact NMOS PCell. Automatically generates `NP` implant, S/D `M1` straps, and centered `CT` contact arrays sized to finger width `wf = w / nf`, with an `HVT` marker covering active. Placed in P-substrate (outside `NW`), exposing physical `D`/`G`/`S` pins while the bulk ties via top-level `M1_SUB`/`PTAP_RING`. Parameters `w`, `l`, and `nf` match schematic CDF (unit-suffixed strings supported; default `w=1u, l=0.04u, nf=1`).
<!-- /pdk -->

Ports `D G S B` · Marker layer `HVT`

![nch_hvt structure and dimensions](manual/pcell/nch_hvt.svg)

### pch_hvt · layout

<!-- pdk:pcell/pch_hvt -->
High-Vt multi-finger, multi-contact PMOS PCell. Automatically generates `PP` implant, S/D `M1` straps, and centered `CT` contact arrays sized to finger width `wf = w / nf`, with an `HVT` marker covering active. Includes an `NW` well (with `B` pin), tied physically to supply via top-level `M1_NW`/`NTAP_RING`. Parameters `w`, `l`, and `nf` match schematic CDF (unit-suffixed strings supported; default `w=1u, l=0.04u, nf=1`).
<!-- /pdk -->

Ports `D G S B` · Marker layer `HVT`

![pch_hvt structure and dimensions](manual/pcell/pch_hvt.svg)

### mom · layout

<!-- pdk:pcell/mom -->
Configurable single/multi-layer interdigitated MOM capacitor PCell. Generates uniform fingers and buses from `botLayer` to `topLayer` (finger width and spacing of 0.14 µm), automatically inserting `V1`/`V2`/`V3` bus via arrays across stacked metals (default `l=4, m=4, botLayer=2, topLayer=2`).
<!-- /pdk -->

Ports `A B` · Marker layer `MOM`

![mom structure and dimensions](manual/pcell/mom.svg)

### pnp · layout

<!-- pdk:pcell/pnp -->
Three-terminal concentric-ring vertical parasitic PNP PCell. Builds a centered `we × le` P+ emitter (`OD` + `PP` + 2D `CT` array + `M1` emitter plate) inside an `NW` base tub surrounded by a closed N+ base contact ring (`OD`/`NP`/`CT`/`M1`) and an outer closed P+ collector guard ring (`OD`/`PP`/`CT`/`M1`) in P-substrate, enclosed by the `PNP` recognition marker (default `we=2u, le=2u`, minimum `0.5u`). All clearances are derived directly from `mock40` design rules (`OD.S`, `M1.S`, `NP.DISJOINT.PP`, `NW.ENC.OD`, `NW.S.OD`).
<!-- /pdk -->

Ports `C B E` · Marker layer `PNP`

![pnp structure and dimensions](manual/pcell/pnp.svg)

### npn · layout

<!-- pdk:pcell/npn -->
Three-terminal Deep N-Well isolated vertical NPN PCell. Builds a centered `we × le` N+ emitter (`OD` + `NP` + 2D `CT` array + `M1` emitter plate) inside an isolated P-well pocket (`pwell_iso = DNW NOT NW`) surrounded by a closed P+ base contact ring (`OD`/`PP`/`CT`/`M1`) and an outer closed N+ collector ring (`OD`/`NP`/`CT`/`M1`) inside a 4-bar `NW` sinker ring tied to the buried `DNW` layer, enclosed by the `NPN` marker (`NPN.ENC.DNW`; default `we=2u, le=2u`, minimum `0.5u`).
<!-- /pdk -->

Ports `C B E` · Marker layer `NPN`

![npn structure and dimensions](manual/pcell/npn.svg)

<a id="sec-6"></a>

## 6. Design Rule Checking (DRC)

### OD.W

<!-- pdk:drc/OD.W -->
Minimum width of merged active (`OD`) shapes; passes at exact limit. Widen active and re-verify contact enclosures if flagged.
<!-- /pdk -->

**OD** · `width` · Min **0.06 µm**

![OD.W structure and dimensions](manual/drc/OD.W.svg)

### OD.S

<!-- pdk:drc/OD.S -->
Minimum edge-to-edge spacing between distinct active (`OD`) shapes. Increase distance between adjacent devices or tap strips if flagged.
<!-- /pdk -->

**OD** · `spacing` · Min **0.08 µm**

![OD.S structure and dimensions](manual/drc/OD.S.svg)

### PO.W

<!-- pdk:drc/PO.W -->
Minimum width of merged polysilicon (`PO`) shapes; passes at exact limit. Check model validity before changing gate length.
<!-- /pdk -->

**PO** · `width` · Min **0.04 µm**

![PO.W structure and dimensions](manual/drc/PO.W.svg)

### PO.S

<!-- pdk:drc/PO.S -->
Minimum spacing between adjacent polysilicon (`PO`) shapes, governing multi-finger gate pitch and poly routing.
<!-- /pdk -->

**PO** · `spacing` · Min **0.1 µm**

![PO.S structure and dimensions](manual/drc/PO.S.svg)

### PO.EXT.OD

<!-- pdk:drc/PO.EXT.OD -->
Minimum gate polysilicon end-cap extension beyond active (`ENC gate g_PO < limit OPPOSITE`) to prevent source/drain shorting from overlay shift.
<!-- /pdk -->

**PO / OD** · `extension` · Min **0.1 µm**

![PO.EXT.OD structure and dimensions](manual/drc/PO.EXT.OD.svg)

### OD.EXT.PO

<!-- pdk:drc/OD.EXT.PO -->
Minimum active (`OD`) source/drain extension beyond gate polysilicon (`ENC gate g_OD < limit OPPOSITE`).
<!-- /pdk -->

**OD / PO** · `extension` · Min **0.11 µm**

![OD.EXT.PO structure and dimensions](manual/drc/OD.EXT.PO.svg)

### OD.S.PO

<!-- pdk:drc/OD.S.PO -->
Minimum clearance between field polysilicon (`PO`) and non-channel active (`OD`) (`ABUT < 90 SINGULAR`) to avoid parasitic field transistors.
<!-- /pdk -->

**OD / PO** · `spacing2` · Min **0.03 µm**

![OD.S.PO structure and dimensions](manual/drc/OD.S.PO.svg)

### CT.W

<!-- pdk:drc/CT.W -->
Contact (`CT`) must be an exact square (`NOT RECTANGLE g_CT == limit BY == limit`); both undersized and oversized shapes fail.
<!-- /pdk -->

**CT** · `exact_width` · Exact square **0.06 µm**

![CT.W structure and dimensions](manual/drc/CT.W.svg)

### CT.S

<!-- pdk:drc/CT.S -->
Minimum edge-to-edge spacing between adjacent `CT` cuts in multi-contact arrays.
<!-- /pdk -->

**CT** · `spacing` · Min **0.09 µm**

![CT.S structure and dimensions](manual/drc/CT.S.svg)

### PO.S.CT

<!-- pdk:drc/PO.S.CT -->
Minimum clearance between gate polysilicon (`PO`) and active source/drain contacts (`ct_od`) to prevent gate-to-S/D shorts.
<!-- /pdk -->

**PO / CT** · `spacing2` · Min **0.04 µm**

![PO.S.CT structure and dimensions](manual/drc/PO.S.CT.svg)

### M1.W

<!-- pdk:drc/M1.W -->
Minimum width of merged Metal 1 (`M1`) shapes. Widen traces or pads and re-check neighboring spacing if flagged.
<!-- /pdk -->

**M1** · `width` · Min **0.07 µm**

![M1.W structure and dimensions](manual/drc/M1.W.svg)

### M1.S

<!-- pdk:drc/M1.S -->
Minimum spacing between distinct Metal 1 (`M1`) conductors after merging touching/overlapping rectangles.
<!-- /pdk -->

**M1** · `spacing` · Min **0.07 µm**

![M1.S structure and dimensions](manual/drc/M1.S.svg)

### NW.W

<!-- pdk:drc/NW.W -->
Minimum width of merged N-well (`NW`) shapes. Expand well regions to meet lithographic minimums if flagged.
<!-- /pdk -->

**NW** · `width` · Min **0.34 µm**

![NW.W structure and dimensions](manual/drc/NW.W.svg)

### NW.S

<!-- pdk:drc/NW.S -->
Minimum spacing between separate N-well (`NW`) regions; merge same-potential wells into a continuous region where possible.
<!-- /pdk -->

**NW** · `spacing` · Min **0.34 µm**

![NW.S structure and dimensions](manual/drc/NW.S.svg)

### NW.S.OD

<!-- pdk:drc/NW.S.OD -->
Minimum spacing from N-well (`NW`) edge to external active regions (NMOS or `PTAP`) to prevent well-to-diffusion punchthrough or latch-up.
<!-- /pdk -->

**NW / OD** · `spacing2` · Min **0.11 µm**

![NW.S.OD structure and dimensions](manual/drc/NW.S.OD.svg)

### NP.W

<!-- pdk:drc/NP.W -->
Minimum width of N+ implant (`NP`) shapes.
<!-- /pdk -->

**NP** · `width` · Min **0.18 µm**

![NP.W structure and dimensions](manual/drc/NP.W.svg)

### PP.W

<!-- pdk:drc/PP.W -->
Minimum width of P+ implant (`PP`) shapes.
<!-- /pdk -->

**PP** · `width` · Min **0.18 µm**

![PP.W structure and dimensions](manual/drc/PP.W.svg)

### NP.DISJOINT.PP

<!-- pdk:drc/NP.DISJOINT.PP -->
`NP` and `PP` implants must not overlap (zero-width edge abutment is allowed) to prevent counter-doping defects.
<!-- /pdk -->

**NP / PP** · `disjoint` · **No Overlap**

![NP.DISJOINT.PP structure and dimensions](manual/drc/NP.DISJOINT.PP.svg)

### RES.W

<!-- pdk:drc/RES.W -->
Minimum width of the polysilicon resistor recognition layer (`RES`).
<!-- /pdk -->

**RES** · `width` · Min **0.12 µm**

![RES.W structure and dimensions](manual/drc/RES.W.svg)

### RES.S.CT

<!-- pdk:drc/RES.S.CT -->
Minimum clearance between resistor marker (`RES`) and contacts (`CT`), keeping contacts on low-resistance heads outside the resistor body.
<!-- /pdk -->

**RES / CT** · `spacing2` · Min **0.06 µm**

![RES.S.CT structure and dimensions](manual/drc/RES.S.CT.svg)

### M1.ENC.CT

<!-- pdk:drc/M1.ENC.CT -->
Minimum `M1` enclosure on all four sides of every `CT` cut.
<!-- /pdk -->

**M1 / CT** · `enclosure` · Min **0.02 µm**

![M1.ENC.CT structure and dimensions](manual/drc/M1.ENC.CT.svg)

### OD.ENC.CT

<!-- pdk:drc/OD.ENC.CT -->
Minimum active (`OD`) enclosure on all four sides of active contacts (`ct_od`).
<!-- /pdk -->

**OD / CT** · `enclosure` · Min **0.02 µm**

![OD.ENC.CT structure and dimensions](manual/drc/OD.ENC.CT.svg)

### PO.ENC.CT

<!-- pdk:drc/PO.ENC.CT -->
Minimum polysilicon (`PO`) enclosure on all four sides of poly contacts (`ct_po`).
<!-- /pdk -->

**PO / CT** · `enclosure` · Min **0.02 µm**

![PO.ENC.CT structure and dimensions](manual/drc/PO.ENC.CT.svg)

### NW.ENC.OD

<!-- pdk:drc/NW.ENC.OD -->
Minimum N-well (`NW`) enclosure on all four sides of well-resident active regions (PMOS and `NTAP`).
<!-- /pdk -->

**NW / OD** · `enclosure` · Min **0.12 µm**

![NW.ENC.OD structure and dimensions](manual/drc/NW.ENC.OD.svg)

### NP.ENC.OD

<!-- pdk:drc/NP.ENC.OD -->
Minimum N+ implant (`NP`) enclosure on all four sides of covered active regions.
<!-- /pdk -->

**NP / OD** · `enclosure` · Min **0.05 µm**

![NP.ENC.OD structure and dimensions](manual/drc/NP.ENC.OD.svg)

### PP.ENC.OD

<!-- pdk:drc/PP.ENC.OD -->
Minimum P+ implant (`PP`) enclosure on all four sides of covered active regions.
<!-- /pdk -->

**PP / OD** · `enclosure` · Min **0.05 µm**

![PP.ENC.OD structure and dimensions](manual/drc/PP.ENC.OD.svg)

### M2.W

<!-- pdk:drc/M2.W -->
Minimum width of merged Metal 2 (`M2`) shapes.
<!-- /pdk -->

**M2** · `width` · Min **0.07 µm**

![M2.W structure and dimensions](manual/drc/M2.W.svg)

### M2.S

<!-- pdk:drc/M2.S -->
Minimum spacing between distinct Metal 2 (`M2`) conductors.
<!-- /pdk -->

**M2** · `spacing` · Min **0.07 µm**

![M2.S structure and dimensions](manual/drc/M2.S.svg)

### V1.W

<!-- pdk:drc/V1.W -->
`V1` via cut must be an exact square (`NOT RECTANGLE g_V1 == limit BY == limit`); both undersized and oversized shapes fail.
<!-- /pdk -->

**V1** · `exact_width` · Exact square **0.07 µm**

![V1.W structure and dimensions](manual/drc/V1.W.svg)

### V1.S

<!-- pdk:drc/V1.S -->
Minimum edge-to-edge spacing between adjacent `V1` cuts.
<!-- /pdk -->

**V1** · `spacing` · Min **0.09 µm**

![V1.S structure and dimensions](manual/drc/V1.S.svg)

### M1.ENC.V1

<!-- pdk:drc/M1.ENC.V1 -->
Minimum `M1` enclosure on all four sides of `V1` cuts.
<!-- /pdk -->

**M1 / V1** · `enclosure` · Min **0.02 µm**

![M1.ENC.V1 structure and dimensions](manual/drc/M1.ENC.V1.svg)

### M2.ENC.V1

<!-- pdk:drc/M2.ENC.V1 -->
Minimum `M2` enclosure on all four sides of `V1` cuts.
<!-- /pdk -->

**M2 / V1** · `enclosure` · Min **0.02 µm**

![M2.ENC.V1 structure and dimensions](manual/drc/M2.ENC.V1.svg)

### M3.W

<!-- pdk:drc/M3.W -->
Minimum width of merged Metal 3 (`M3`) shapes.
<!-- /pdk -->

**M3** · `width` · Min **0.07 µm**

![M3.W structure and dimensions](manual/drc/M3.W.svg)

### M3.S

<!-- pdk:drc/M3.S -->
Minimum spacing between distinct Metal 3 (`M3`) conductors.
<!-- /pdk -->

**M3** · `spacing` · Min **0.07 µm**

![M3.S structure and dimensions](manual/drc/M3.S.svg)

### V2.W

<!-- pdk:drc/V2.W -->
`V2` via cut must be an exact square (`NOT RECTANGLE g_V2 == limit BY == limit`); both undersized and oversized shapes fail.
<!-- /pdk -->

**V2** · `exact_width` · Exact square **0.07 µm**

![V2.W structure and dimensions](manual/drc/V2.W.svg)

### V2.S

<!-- pdk:drc/V2.S -->
Minimum edge-to-edge spacing between adjacent `V2` cuts.
<!-- /pdk -->

**V2** · `spacing` · Min **0.09 µm**

![V2.S structure and dimensions](manual/drc/V2.S.svg)

### M2.ENC.V2

<!-- pdk:drc/M2.ENC.V2 -->
Minimum `M2` enclosure on all four sides of `V2` cuts.
<!-- /pdk -->

**M2 / V2** · `enclosure` · Min **0.02 µm**

![M2.ENC.V2 structure and dimensions](manual/drc/M2.ENC.V2.svg)

### M3.ENC.V2

<!-- pdk:drc/M3.ENC.V2 -->
Minimum `M3` enclosure on all four sides of `V2` cuts.
<!-- /pdk -->

**M3 / V2** · `enclosure` · Min **0.02 µm**

![M3.ENC.V2 structure and dimensions](manual/drc/M3.ENC.V2.svg)

### M4.W

<!-- pdk:drc/M4.W -->
Minimum width of merged top Metal 4 (`M4`) shapes.
<!-- /pdk -->

**M4** · `width` · Min **0.14 µm**

![M4.W structure and dimensions](manual/drc/M4.W.svg)

### M4.S

<!-- pdk:drc/M4.S -->
Minimum spacing between distinct top Metal 4 (`M4`) conductors.
<!-- /pdk -->

**M4** · `spacing` · Min **0.14 µm**

![M4.S structure and dimensions](manual/drc/M4.S.svg)

### V3.W

<!-- pdk:drc/V3.W -->
`V3` via cut must be an exact square (`NOT RECTANGLE g_V3 == limit BY == limit`); both undersized and oversized shapes fail.
<!-- /pdk -->

**V3** · `exact_width` · Exact square **0.08 µm**

![V3.W structure and dimensions](manual/drc/V3.W.svg)

### V3.S

<!-- pdk:drc/V3.S -->
Minimum edge-to-edge spacing between adjacent `V3` cuts.
<!-- /pdk -->

**V3** · `spacing` · Min **0.1 µm**

![V3.S structure and dimensions](manual/drc/V3.S.svg)

### M3.ENC.V3

<!-- pdk:drc/M3.ENC.V3 -->
Minimum `M3` enclosure on all four sides of `V3` cuts.
<!-- /pdk -->

**M3 / V3** · `enclosure` · Min **0.02 µm**

![M3.ENC.V3 structure and dimensions](manual/drc/M3.ENC.V3.svg)

### M4.ENC.V3

<!-- pdk:drc/M4.ENC.V3 -->
Minimum `M4` enclosure on all four sides of `V3` cuts, guaranteeing a single-via `VIA34` M4 pad meets `M4.W`.
<!-- /pdk -->

**M4 / V3** · `enclosure` · Min **0.03 µm**

![M4.ENC.V3 structure and dimensions](manual/drc/M4.ENC.V3.svg)

### DNW.W

<!-- pdk:drc/DNW.W -->
Minimum width of merged Deep N-Well (`DNW`) isolation regions to ensure continuous buried N-layer formation beneath isolated `npn` devices.
<!-- /pdk -->

**DNW** · `width` · Min **0.8 µm**

![DNW.W structure and dimensions](manual/drc/DNW.W.svg)

### DNW.S

<!-- pdk:drc/DNW.S -->
Minimum edge-to-edge spacing between distinct Deep N-Well (`DNW`) tubs to prevent lateral well-to-well punchthrough.
<!-- /pdk -->

**DNW** · `spacing` · Min **0.8 µm**

![DNW.S structure and dimensions](manual/drc/DNW.S.svg)

### PNP.W

<!-- pdk:drc/PNP.W -->
Minimum width of the vertical PNP recognition marker (`PNP`).
<!-- /pdk -->

**PNP** · `width` · Min **0.5 µm**

![PNP.W structure and dimensions](manual/drc/PNP.W.svg)

### NPN.W

<!-- pdk:drc/NPN.W -->
Minimum width of the Deep N-Well vertical NPN recognition marker (`NPN`).
<!-- /pdk -->

**NPN** · `width` · Min **0.5 µm**

![NPN.W structure and dimensions](manual/drc/NPN.W.svg)

### PNP.DISJOINT.NPN

<!-- pdk:drc/PNP.DISJOINT.NPN -->
`PNP` and `NPN` recognition markers must not overlap (zero-width abutment is permitted) so bipolar polarity extraction remains unambiguous.
<!-- /pdk -->

**PNP / NPN** · `disjoint` · **No Overlap**

![PNP.DISJOINT.NPN structure and dimensions](manual/drc/PNP.DISJOINT.NPN.svg)

### NPN.ENC.DNW

<!-- pdk:drc/NPN.ENC.DNW -->
Minimum four-sided enclosure of the `NPN` marker beyond `DNW`, ensuring the recognition region covers the complete Deep N-Well collector tub and surrounding sinker boundary.
<!-- /pdk -->

**NPN / DNW** · `enclosure` · Min **0.1 µm**

![NPN.ENC.DNW structure and dimensions](manual/drc/NPN.ENC.DNW.svg)

<a id="sec-7"></a>

## 7. Layout Versus Schematic (LVS)

### nch

<!-- pdk:lvs/nch -->
Recognized by `OD × PO` with `NP` outside `NW` and no Vt marker. Bulk connects physically via `PTAP` (`SCONNECT` to `psub`) with no virtual supply connections; `LVS REDUCE PARALLEL MOS YES` merges multi-finger devices. Terminal layers: `D`/`S` on `M1` (`10:0/1/2`), `G` on `PO` (`2:0/1/2` via `ATTACH g_PO_text terminal_po`); standalone 4-terminal devices accept `_vss_` on substrate text GDS `250:0/1/2` (`ATTACH g_SUB_text psub`) or an external `M1_SUB` tap on `M1`.
<!-- /pdk -->

OD x PO with NP/PP implants and NW polarity, Vt markers, CT/M1 connectivity, physical body taps (M1_NW/M1_SUB), and parallel multi-finger reduction.

### pch

<!-- pdk:lvs/pch -->
Recognized by `OD × PO` with `PP` inside `NW` and no Vt marker. Bulk connects physically via `NTAP` (`SCONNECT` to `NW`) with no virtual supply connections; `LVS REDUCE PARALLEL MOS YES` merges multi-finger devices. Terminal layers: `D`/`S` on `M1` (`10:0/1/2`), `G` on `PO` (`2:0/1/2` via `ATTACH g_PO_text terminal_po`); standalone 4-terminal devices accept `_vdd_` on `NW` (`5:0/1/2` via `ATTACH g_NW_text g_NW`) or an external `M1_NW` tap on `M1`.
<!-- /pdk -->

OD x PO with NP/PP implants and NW polarity, Vt markers, CT/M1 connectivity, physical body taps (M1_NW/M1_SUB), and parallel multi-finger reduction.

### rpoly

<!-- pdk:lvs/rpoly -->
Body recognized by `PO AND RES` with `PO NOT RES` terminals; `W` and `L` are extracted from body area and contact perimeter, requiring strict `RES`-to-`CT` separation. PCell `A`/`B` terminal pins sit on `M1` (`10:0/1/2`).
<!-- /pdk -->

PO width, RES marker with CT clearance, multi-contact end arrays, separated M1 terminals, comparing W and L.

### nch_lvt

<!-- pdk:lvs/nch_lvt -->
Recognized by `OD × PO` with `NP` outside `NW` and an `LVT` marker over active. Bulk connects physically via `PTAP` (`SCONNECT` to `psub`) with no virtual supply connections; `LVS REDUCE PARALLEL MOS YES` merges multi-finger devices. Terminal layers: `D`/`S` on `M1` (`10:0/1/2`), `G` on `PO` (`2:0/1/2` via `ATTACH g_PO_text terminal_po`); standalone 4-terminal devices accept `_vss_` on substrate text GDS `250:0/1/2` (`ATTACH g_SUB_text psub`) or an external `M1_SUB` tap on `M1`.
<!-- /pdk -->

OD x PO with NP/PP implants and NW polarity, Vt markers, CT/M1 connectivity, physical body taps (M1_NW/M1_SUB), and parallel multi-finger reduction.

### pch_lvt

<!-- pdk:lvs/pch_lvt -->
Recognized by `OD × PO` with `PP` inside `NW` and an `LVT` marker over active. Bulk connects physically via `NTAP` (`SCONNECT` to `NW`) with no virtual supply connections; `LVS REDUCE PARALLEL MOS YES` merges multi-finger devices. Terminal layers: `D`/`S` on `M1` (`10:0/1/2`), `G` on `PO` (`2:0/1/2` via `ATTACH g_PO_text terminal_po`); standalone 4-terminal devices accept `_vdd_` on `NW` (`5:0/1/2` via `ATTACH g_NW_text g_NW`) or an external `M1_NW` tap on `M1`.
<!-- /pdk -->

OD x PO with NP/PP implants and NW polarity, Vt markers, CT/M1 connectivity, physical body taps (M1_NW/M1_SUB), and parallel multi-finger reduction.

### nch_hvt

<!-- pdk:lvs/nch_hvt -->
Recognized by `OD × PO` with `NP` outside `NW` and an `HVT` marker over active. Bulk connects physically via `PTAP` (`SCONNECT` to `psub`) with no virtual supply connections; `LVS REDUCE PARALLEL MOS YES` merges multi-finger devices. Terminal layers: `D`/`S` on `M1` (`10:0/1/2`), `G` on `PO` (`2:0/1/2` via `ATTACH g_PO_text terminal_po`); standalone 4-terminal devices accept `_vss_` on substrate text GDS `250:0/1/2` (`ATTACH g_SUB_text psub`) or an external `M1_SUB` tap on `M1`.
<!-- /pdk -->

OD x PO with NP/PP implants and NW polarity, Vt markers, CT/M1 connectivity, physical body taps (M1_NW/M1_SUB), and parallel multi-finger reduction.

### pch_hvt

<!-- pdk:lvs/pch_hvt -->
Recognized by `OD × PO` with `PP` inside `NW` and an `HVT` marker over active. Bulk connects physically via `NTAP` (`SCONNECT` to `NW`) with no virtual supply connections; `LVS REDUCE PARALLEL MOS YES` merges multi-finger devices. Terminal layers: `D`/`S` on `M1` (`10:0/1/2`), `G` on `PO` (`2:0/1/2` via `ATTACH g_PO_text terminal_po`); standalone 4-terminal devices accept `_vdd_` on `NW` (`5:0/1/2` via `ATTACH g_NW_text g_NW`) or an external `M1_NW` tap on `M1`.
<!-- /pdk -->

OD x PO with NP/PP implants and NW polarity, Vt markers, CT/M1 connectivity, physical body taps (M1_NW/M1_SUB), and parallel multi-finger reduction.

### mom

<!-- pdk:lvs/mom -->
Extracts interdigitated metal fingers inside `MOM` to compute `NFINGER`, `L_UM`, and stack count `NLAYER`, using auxiliary probe layers so any single-layer or contiguous multi-layer metal subset matches CDL. PCell `A`/`B` terminal pins sit on bottom bus metal `M<botLayer>` (default `botLayer=2` → `M2`, `12:0/1/2`).
<!-- /pdk -->

Single/multi-layer M1-M4 dual buses and interdigitated fingers, bus via arrays across stacked layers, MOM marker coverage, comparing finger length l, total fingers m, and stack count nlayer.

### pnp

<!-- pdk:lvs/pnp -->
Recognized by `seed_pnp = (psd AND g_PNP) NOT g_DNW` as native bipolar device `DEVICE Q(pnp)` with terminals `psub(C)`, `g_NW(B)`, and `psd(E)`. The base ring ties `g_NW` through `SCONNECT ntap g_NW` and the outer collector ring ties `psub` (`die NOT g_DNW`) through `SCONNECT ptap psub`; extracts emitter area `A` (µm², matched against CDL `$EA` via `TRACE PROPERTY Q(pnp) A A 0.001`) with `LVS REDUCE PARALLEL BIPOLAR YES`. PCell `C`/`B`/`E` terminal pins sit on `M1` (`10:0/1/2`).
<!-- /pdk -->

Concentric emitter/base/collector active rings with NP/PP implants, NW/DNW well isolation, BJT recognition marker (PNP/NPN), physical M1 terminals, extracted as native Q bipolar devices comparing emitter area A ($EA) with parallel bipolar reduction.

### npn

<!-- pdk:lvs/npn -->
Recognized by `seed_npn = (nsd AND pwell_iso) AND g_NPN` as native bipolar device `DEVICE Q(npn)` with terminals `g_DNW(C)`, `pwell_iso(B)`, and `nsd(E)`. The base ring ties the isolated P-well pocket (`pwell_iso = g_DNW NOT g_NW`) through `SCONNECT ptap_iso pwell_iso` and the outer `NW` sinker ring ties the buried collector through `SCONNECT ntap g_NW` and `SCONNECT g_NW g_DNW`; extracts emitter area `A` (µm², matched against CDL `$EA` via `TRACE PROPERTY Q(npn) A A 0.001`) with `LVS REDUCE PARALLEL BIPOLAR YES`. PCell `C`/`B`/`E` terminal pins sit on `M1` (`10:0/1/2`).
<!-- /pdk -->

Concentric emitter/base/collector active rings with NP/PP implants, NW/DNW well isolation, BJT recognition marker (PNP/NPN), physical M1 terminals, extracted as native Q bipolar devices comparing emitter area A ($EA) with parallel bipolar reduction.

<a id="sec-8"></a>

## 8. Parasitic Extraction (PEX)

<!-- pdk:pex -->
Inverter fixtures, the 5T OTA (`ota5`), and the 5-stage ring oscillator (`ring5`) all run Calibre xRC with physical `NTAP`/`PTAP` substrate contacts and zero `Vtie` virtual bulk voltage sources. Synthetic interconnect parameters cover 4-metal (`M1`–`M4`) sheet resistance, screened ground capacitance, same-layer sidewall coupling and interlayer plate coupling plus 3-level (`V1`–`V3`) via resistances. Post-extraction audits verify that every MOSFET bulk has a resistive DC path to `VSS`/`VDD`, ground capacitance matches the exposed GDS metal area estimate, and TT/FF/SS pre/post simulations agree.

Run Calibre xRC with `-rcc` for both `-pdb` and `-fmt`. Preserve the `pex.sp.*.pxi` include containing the `cc_*` mutual capacitors. Unmarked metal fingers receive geometric coupling. Recognized MOM devices use their model for internal coupling. The synthetic coefficients are 0.05 fF times facing length divided by gap within 5 µm and 0.1 fF/µm² of visible overlap. Interlayer fringe capacitance is omitted.

### Cross-Library Multi-Finger Current Mirror

`mirror12` combines `Mref` (`w=1u, nf=1`), `Mout` (`w=2u, nf=2`), and a physical `PTAP` strip to verify segmented RC + coupling extraction on `M1`/`V1`/`M2`, pre/post simulation across corners, and three connectivity fault controls (`short`, `body_error`, and `gate_open`).
<!-- /pdk -->

<a id="sec-9"></a>

## 9. Verification and Limitations

<!-- pdk:validation -->
Run `tools/accept-pdk.sh mock40` to execute the full hardware acceptance gate:

1. **SDK unit tests and standalone rebuild**: verifies the rule engine, geometry generator, CDF callbacks, Calibre SVRF, MIT provenance digest audit, and clean-directory standalone rebuild.
2. **Standalone OA library reopen**: opens `INCLUDE cds.lib` in an isolated workspace and verifies `libInit.il` auto-loads `display.drf` (30 display packets) and `skill/callbacks.il` (`opdkMosCB`/`opdkResCB`/`opdkMomCB`/`opdkBjtCB`), all 7 standard vias (`M1_OD`/`M1_PO`/`M1_NW`/`M1_SUB`/`VIA12`/`VIA23`/`VIA34`), and 40 axial PCell edit/restore cases across all 10 primitives (`nch`/`pch` + `_lvt`/`_hvt`, `rpoly`, `mom`, `pnp`, `npn`).
3. **Stream round-trip and 50 Calibre DRC rules**: checks `below`/`equal`/`above` boundary probes per rule (including two-sided `exact_width`, `disjoint` overlap/abut/separate, and `DNW`/`PNP`/`NPN` bipolar rules) plus 0-violation `stream_check` across all devices and vias.
4. **Physical-substrate LVS and xRC**: reads native OA port labels (`datatype 2`) from `mapfile`, verifying all 15 circuits (including `inv_lvt` `nf=2` parallel merge, `test_mom_l4_m4_b1t3` 3-layer MOM, and `test_pnp_*`/`test_npn_*` vertical BJTs) `LVS CORRECT`, wrong-parameter controls (`W`, `NFINGER`, `EA`), deleted-`PTAP` control, physical bulk DC paths in xRC, and `V1`/`M2` spur RC increases.
5. **End-to-end circuit benchmarks**: [five-stage ring oscillator](qa/e2e/ring5/README.md) verifies 50 DRC rules, physical `NTAP`/`PTAP` LVS, `Vtie`-free xRC, and TT/FF/SS 5 fF / 20 fF pre/post simulation; [five-transistor OTA](qa/e2e/ota5t/README.md) verifies 50 DRC rules, physical `NTAP`/`PTAP` LVS, `Vtie`-free xRC, three-corner pre/post simulation, and five control experiments (`narrow`, `wrong_w`, `no_tap`, `extra_m2`, `small_r`).
<!-- /pdk -->

### End-to-End Circuit Captures (Schematic · Layout · Waveforms)

#### Five-Transistor Single-Stage OTA (ota5)

Shared-diffusion ABBA current mirror, 2D common-centroid differential pair, outer dummies, compact minimum-spacing four-sided closed guardrings, full-height left M3 VDD / right M3 VSS vertical power rails, and 100% double vias (V1/V2 ≥ 2) with port labels directly on existing metal (no protruding square pin pads; TED-generated by default, falling back to an equivalent Virtuoso OA generator when ted/ is absent); verified with full Calibre DRC, VIRTUAL CONNECT-free physical-substrate LVS, Vtie-free physical-bulk xRC extraction, and TT/FF/SS pre- and post-layout simulation.

![OTA5 Virtuoso schematic capture (M1–M5 differential input pair, current mirror, and tail bias)](manual/e2e/ota5_schematic.png)

![OTA5 Virtuoso layout capture (shared-diffusion current mirror, 2D common-centroid diff pair, outer dummies, compact guardrings, and side M3 power rails)](manual/e2e/ota5_layout.png)

![OTA5 Spectre measured waveforms (TT/FF/SS pre- and post-layout AC magnitude/phase and DC differential transfer)](manual/e2e/ota5_waveforms.png)

#### Five-Stage CMOS Ring Oscillator (ring5)

Continuous shared-diffusion five-stage inverter array with outer dummies and standard-cell top NTAP / bottom PTAP physical substrate tap rails (TED-generated by default, falling back to an equivalent Virtuoso OA generator when ted/ is absent); verified with full Calibre DRC, VIRTUAL CONNECT-free physical-substrate LVS, Vtie-free physical-bulk xRC extraction, and TT/FF/SS (5 fF / 20 fF per-stage) pre- and post-layout simulation.

![Ring5 Virtuoso schematic capture (five cascaded inverters with feedback loop)](manual/e2e/ring5_schematic.png)

![Ring5 Virtuoso layout capture (shared-diffusion 5-stage inverter array with top NTAP and bottom PTAP physical substrate rails)](manual/e2e/ring5_layout.png)

![Ring5 Spectre measured waveforms (TT/FF/SS 5 fF/stage and 20 fF/stage pre- and post-layout transient oscillation)](manual/e2e/ring5_waveforms.png)

Check local acceptance status with `python3 -m sdk audit mock40 --missing`.

<a id="sec-10"></a>

## 10. Quality Assurance (QA) and Measured Results

This PDK bundles **676** automatically derived QA acceptance cases across **8 engineering verification domains**. View the offline plan via `python3 pdks/mock40/qa/run.py --list`, or run full hardware acceptance via `tools/accept-pdk.sh mock40`. Current status: static contract and manual audit passed (run `python3 pdks/mock40/qa/run.py` or `python3 -m sdk qa mock40 --missing` to verify live hardware results).

![End-to-end QA verification architecture and per-domain case coverage overview](manual/qa/overview.svg)

### QA Verification Architecture and Domain Summary

| Domain | Verification Scope (What QA Checks) | Modules | Cases | Status & Key Results |
| --- | --- | --- | ---: | --- |
| **OA Reopen, PCells, and CDF/Symbols** | Reopens `INCLUDE oa/cds.lib` from an isolated workspace and verifies `libInit.il` auto-loading all 30 display packets, manufacturing grid (0.005 µm) and 4-layer routing constraints, 7 standard contact/tap/metal vias, all 4 views (`symbol`/`spectre`/`auCdl`/`auLvs`) and pin orders per device, CDF defaults and interactive callbacks (`opdkMosCB`/`opdkResCB`/`opdkMomCB`/`opdkBjtCB`), plus 3-stage edit/restore across 40 axial PCell instances. | `technology`, `display`, `pcell`, `cdf`, `symbol`, `delivery` | 183 | **Static PASS · Pending Local Gate** — 30 packets · 7 std vias · 40 axial PCell edit/restore |
| **Device Models and Corner Anchors** | Covers 27 °C Spectre sweep characterization (CSV/SVG) and standalone anchor regression across TT/FF/SS/SF/FS: checks transfer/output/gm/gds curves and `Ion` saturation anchors for 6 MOS variants; plus poly resistor sheet-resistance scaling and parallel multiplier and single/multi-layer MOM linear capacitance formula and vertical PNP and DNW vertical NPN Gummel-Poon DC anchors and beta sweeps. | `model` | 108 | **Static PASS · Pending Local Gate** — 27 °C TT/FF/SS/SF/FS sweeps + standalone Spectre anchors (rel ≤ 1e-5) |
| **Calibre DRC Probes and Stream Round-Trip** | Runs `below` / `equal` / `above` 3-point boundary probes across all 50 DRC rules (covering two-sided `exact_width`, `disjoint` overlap/abut/separate, and extension/blind-spot guards) plus 0-violation full-device/via `stream_check` layout; verifies 20-layer GDS round-trip via `strmout`/`strmin`/KLayout. | `drc`, `stream` | 220 | **Static PASS · Pending Local Gate** — 50 rules × 4 boundary phases + 20-layer GDS round-trip |
| **Physical-Bulk Calibre LVS and Netlists** | Reads native port labels (`PO`/`M1`–`M4` pin/label plus `NW`/`250` bulk text) directly from `oa/mapfile` GDS export, verifying OCEAN/SI/vlink netlist agreement, `VIRTUAL CONNECT`-free physical-substrate `LVS CORRECT` across all 15 circuits (including multi-finger `inv_lvt` and 3-layer stacked MOM), and 4/4-port standalone OA MOS PCell LVS across all 6 MOS variants; verifies wrong dimensions, deleted `PTAP` contacts, and short/open/bulk faults are rejected. | `lvs`, `netlist` | 45 | **Static PASS · Pending Local Gate** — 15 circuits + 6 standalone MOS LVS CORRECT + param/no-tap/connectivity controls |
| **Calibre xRC Extraction and Pre/Post Sim** | Runs 3-stage Calibre xRC (`Vtie`-free) on physical-tap inverters and all standalone 4-port OA MOS PCells, verifying positive mutual capacitance and inverter ground capacitance within 1% of the exposed metal area estimate, resistive DC paths for every MOSFET bulk, strict RC increase when adding a `V1`/`M2` spur, and standalone MOS post-layout Spectre `Ion` agreement; runs all-corner fixture and cross-library `mirror12` pre/post simulations. | `pex`, `design` | 90 | **Static PASS · Pending Local Gate** — Zero-Vtie xRC (inv + 6 standalone MOS) + TT/FF/SS/SF/FS mirror12 pre/post |
| **TED TPDK Digest Audit and Runtime Verify** | Recomputes the canonical SHA-256 tree digest across all `ted/` configs, rules, guardrings, layers, cells, models, and Calibre outputs against `ted/tpdk.json`; when a local TED runtime is present, mounts the TPDK and runs GDS export, host KLayout audit, Calibre DRC/LVS, OA PCell, and Spectre verification. | `ted` | 1 | **Static PASS · Pending Local Gate** — Offline SHA-256 tree digest + OA-TED parity audit |
| **Empyrean ePDK (Aether / ALPS / Argus / RCE)** | Audits `epdk/epdk.json` SHA-256 digests and OA parity, then verifies the full Empyrean toolchain: Aether (`tech.db`, 7 std vias, `NTAP_RING`/`PTAP_RING`, Tcl callbacks, standalone `.pcpcell_<lib>.zip` + `gdsOut`, `emy2netlist` Spectre/HSPICE/CDL), ALPS (5-corner HSPICE/Spectre quantitative anchors + Ring5), Argus (50-rule 3-point DRC + 7 integrity controls + physical-bulk LVS + negative controls), and RCExplorer (2.5D DSPF parasitic extraction + `V1`/`M2` spur RC delta + 3-corner ALPS pre/post delay). | `epdk` | 11 | **Static PASS · Pending Local Gate** — Aether + ALPS + Argus + RCExplorer (RCE) 2.5D DSPF & post-layout QA |
| **End-to-End Circuits (OTA5 & Ring5)** | Verifies `ota5` (shared-diffusion ABBA mirror, 2D common-centroid diff pair, compact guardrings, side M3 power rails) and `ring5` (shared-diffusion 5-stage inverter array with top/bottom NTAP/PTAP tap rails) with dual-backend layout (TED primary / OA fallback), full Calibre DRC, physical-bulk LVS, `Vtie`-free xRC, TT/FF/SS pre/post simulation, and fault controls. | `e2e/ota5t`, `e2e/ring5` | 18 | **Static PASS · Pending Local Gate** — OTA5 (1 pF pre/post + 5 controls) + Ring5 (5/20 fF 3-corner check) |

### QA Domain Verification Diagrams

#### OA Reopen, PCells, and CDF/Symbols (183 cases · Static PASS · Pending Local Gate)

Reopens `INCLUDE oa/cds.lib` from an isolated workspace and verifies `libInit.il` auto-loading all 30 display packets, manufacturing grid (0.005 µm) and 4-layer routing constraints, 7 standard contact/tap/metal vias, all 4 views (`symbol`/`spectre`/`auCdl`/`auLvs`) and pin orders per device, CDF defaults and interactive callbacks (`opdkMosCB`/`opdkResCB`/`opdkMomCB`/`opdkBjtCB`), plus 3-stage edit/restore across 40 axial PCell instances.

![OA library reopen, standard via stack, guardring MPP templates, and CDF callbacks](manual/qa/technology.svg)

#### Device Models and Corner Anchors (108 cases · Static PASS · Pending Local Gate)

Covers 27 °C Spectre sweep characterization (CSV/SVG) and standalone anchor regression across TT/FF/SS/SF/FS: checks transfer/output/gm/gds curves and `Ion` saturation anchors for 6 MOS variants; plus poly resistor sheet-resistance scaling and parallel multiplier and single/multi-layer MOM linear capacitance formula and vertical PNP and DNW vertical NPN Gummel-Poon DC anchors and beta sweeps.

![Device models, 5-corner anchors (TT/FF/SS/SF/FS), BSIM4/resistor noise, and Monte Carlo QA](manual/qa/model.svg)

#### Calibre DRC Probes and Stream Round-Trip (220 cases · Static PASS · Pending Local Gate)

Runs `below` / `equal` / `above` 3-point boundary probes across all 50 DRC rules (covering two-sided `exact_width`, `disjoint` overlap/abut/separate, and extension/blind-spot guards) plus 0-violation full-device/via `stream_check` layout; verifies 20-layer GDS round-trip via `strmout`/`strmin`/KLayout.

![Calibre DRC 3-point boundary probes, four foundry blind-spot controls, and operator coverage](manual/qa/drc.svg)

#### Physical-Bulk Calibre LVS and Netlists (45 cases · Static PASS · Pending Local Gate)

Reads native port labels (`PO`/`M1`–`M4` pin/label plus `NW`/`250` bulk text) directly from `oa/mapfile` GDS export, verifying OCEAN/SI/vlink netlist agreement, `VIRTUAL CONNECT`-free physical-substrate `LVS CORRECT` across all 15 circuits (including multi-finger `inv_lvt` and 3-layer stacked MOM), and 4/4-port standalone OA MOS PCell LVS across all 6 MOS variants; verifies wrong dimensions, deleted `PTAP` contacts, and short/open/bulk faults are rejected.

![VIRTUAL CONNECT-free physical-substrate Calibre LVS topology and negative/isolation controls](manual/qa/lvs.svg)

#### Calibre xRC Extraction and Pre/Post Sim (90 cases · Static PASS · Pending Local Gate)

Runs 3-stage Calibre xRC (`Vtie`-free) on physical-tap inverters and all standalone 4-port OA MOS PCells, verifying positive mutual capacitance and inverter ground capacitance within 1% of the exposed metal area estimate, resistive DC paths for every MOSFET bulk, strict RC increase when adding a `V1`/`M2` spur, and standalone MOS post-layout Spectre `Ion` agreement; runs all-corner fixture and cross-library `mirror12` pre/post simulations.

![Vtie-free physical-bulk Calibre xRC parasitic deltas and mirror12 three-fault detection](manual/qa/pex.svg)

#### TED TPDK Digest Audit and Runtime Verify (1 cases · Static PASS · Pending Local Gate)

Recomputes the canonical SHA-256 tree digest across all `ted/` configs, rules, guardrings, layers, cells, models, and Calibre outputs against `ted/tpdk.json`; when a local TED runtime is present, mounts the TPDK and runs GDS export, host KLayout audit, Calibre DRC/LVS, OA PCell, and Spectre verification.

![OA↔TED single-source parity audit and 6 live TED runtime verification checks](manual/qa/ted.svg)

#### Empyrean ePDK (Aether / ALPS / Argus / RCE) (11 cases · Static PASS · Pending Local Gate)

Audits `epdk/epdk.json` SHA-256 digests and OA parity, then verifies the full Empyrean toolchain: Aether (`tech.db`, 7 std vias, `NTAP_RING`/`PTAP_RING`, Tcl callbacks, standalone `.pcpcell_<lib>.zip` + `gdsOut`, `emy2netlist` Spectre/HSPICE/CDL), ALPS (5-corner HSPICE/Spectre quantitative anchors + Ring5), Argus (50-rule 3-point DRC + 7 integrity controls + physical-bulk LVS + negative controls), and RCExplorer (2.5D DSPF parasitic extraction + `V1`/`M2` spur RC delta + 3-corner ALPS pre/post delay).

![Empyrean Aether / ALPS / Argus / RCExplorer (RCE) ePDK verification pipeline](manual/qa/epdk.svg)

### End-to-End Circuit Quantitative Results

#### OTA5 Five-Transistor Single-Stage Op-Amp (Acceptance Target Benchmarks)

![OTA5 five-transistor op-amp end-to-end quantitative results (pre/post gain & UGF, xRC, and 5 controls)](manual/qa/e2e_ota5.svg)

| Corner | Target Gain (dB) | Target UGF (MHz) | Target Idd (µA) | Target Vout (V) | Pre/Post Gate Tolerances |
| --- | ---: | ---: | ---: | ---: | --- |
| **TT** | 21.717 | 30.06 | 27.219 | 0.5104 | Pre ±0.5 dB / ±5%; Post ΔGain < 1 dB, UGF drop < 5%, ΔVout < 100 mV |
| **SS** | 22.347 | 23.619 | 18.851 | 0.5128 | Pre ±0.5 dB / ±5%; Post ΔGain < 1 dB, UGF drop < 5%, ΔVout < 100 mV |
| **FF** | 20.894 | 37.005 | 37.883 | 0.5066 | Pre ±0.5 dB / ±5%; Post ΔGain < 1 dB, UGF drop < 5%, ΔVout < 100 mV |

#### Ring5 Five-Stage Ring Oscillator (Acceptance Target Benchmarks)

![Ring5 five-stage ring oscillator end-to-end quantitative results (frequency, stage delay, and waveform quality)](manual/qa/e2e_ring5.svg)

| Corner | 5 fF/stage Freq (GHz) | 5 fF Delay (ps) | 20 fF/stage Freq (GHz) | 20 fF Delay (ps) | Waveform Quality Criteria |
| --- | ---: | ---: | ---: | ---: | --- |
| **TT** | 5.9182 | 16.9 | 2.0654 | 48.4 | ±5%, FF > TT > SS, 5 fF > 20 fF, duty 35–65%, swing 10–90% |
| **SS** | 5.0143 | 19.9 | 1.7468 | 57.2 | ±5%, FF > TT > SS, 5 fF > 20 fF, duty 35–65%, swing 10–90% |
| **FF** | 7.0052 | 14.3 | 2.463 | 40.6 | ±5%, FF > TT > SS, 5 fF > 20 fF, duty 35–65%, swing 10–90% |

<a id="sec-11"></a>

## 11. Changes and Provenance

**`00-base.json`** — 40 nm, 1.1 V planar CMOS, SVT devices, 4-metal routing, and physical substrate contacts. Source: Original BSIM4 teaching models with synthetic LVT/HVT offsets calibrated to local device and circuit simulations.

**`10-resistor.json`** — Add two-terminal poly bar resistor (multi-contact array + RES-to-CT spacing) verifying resistance at two aspect ratios. Source: Original rectangular test fixture with synthetic sheet resistance.

**`20-enclosure.json`** — Complete contact, active, well, and implant enclosure rules. Source: Original node-scaled enclosure rules for mock40.

**`30-corners.json`** — Fast, slow, and skewed (FF/SS/SF/FS) corners across all devices comparing drive strength, propagation delay, and resistance. Source: Independent synthetic FF/SS and cross-polarity SF/FS corners with effective gate-overlap capacitance.

**`40-vt.json`** — Add LVT/HVT NMOS and PMOS distinguished by marker layers, verifying delay ordering. Source: Original BSIM4 teaching models with synthetic LVT/HVT offsets calibrated to local device and circuit simulations.

**`50-mom.json`** — Two-terminal single/multi-layer stacked MOM capacitor verifying physical finger length l, total finger count m, and layer stack scaling. Source: Original interdigitated MOM example; synthetic edge capacitance coefficient, uncalibrated.

**`60-technology.json`** — Define manufacturing grid, GDS pin/label mapping, display packets, 4-metal routing, standard contact/tap/metal vias, and guardring templates with GDS round-trip checks. Source: Standalone node-scaled 4-metal and via example for mock40.

**`70-schematic.json`** — Generate OA schematic symbols, CDF with interactive callbacks, and stop views for all primitives, verifying inverter/passive schematics and physical-bulk LVS. Source: Original symbols and wiring using local Cadence basic pins and native netlisters.

**`80-noise.json`** — Add BSIM4 unified flicker (1/f) and channel thermal noise plus poly-resistor Johnson thermal noise. Source: Synthetic planar-CMOS BSIM4 4.8.1 noise parameters (fnoimod=1, tnoimod=0) and Spectre resistor thermal noise.

**`90-montecarlo.json`** — Add Spectre Monte Carlo global process and Pelgrom area-scaled local mismatch statistics. Source: Synthetic Gaussian global process 1-sigma spreads and oxide-scaled Pelgrom mismatch coefficients.

**`100-bjt.json`** — Add three-terminal vertical parasitic PNP and Deep N-Well isolated vertical NPN bipolar devices with rule-derived concentric ring PCells, IEEE symbols, Gummel-Poon corner/MC models, and physical-bulk DRC/LVS/ePDK/TED verification. Source: 100% original synthetic textbook silicon Gummel-Poon parameters and rule-derived geometry for mock40 (MIT, zero foundry NDA data).
