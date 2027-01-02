# Developing a PDK with the SDK

This guide is for process and PDK engineers who want to define, iterate, document, statically check, hardware-verify, and deliver a custom PDK from scratch using `sdk`, or extend the SDK itself with new device families, DRC operators, and test suites.

## 1. Design Philosophy and Directory Conventions

OpenPDK SDK follows an **"editable incremental requests + immutable accepted snapshots"** model:

- **Incremental development PDKs** (newly created libraries): Sources live in `pdks/<pdk>/requests/*.json` (applied in ascending numeric-prefix order) and `pdks/<pdk>/manual/` (per-item Markdown and SVG assets). Running `sdk doc` assembles `pdks/<pdk>/PDK.md`.
- **Compact delivery examples** (`mini` and `mock*`): Ordered modules are merged into a single `pdks/<pdk>/pdk.json`, authored manual prose is embedded between `<!-- pdk:... -->` markers in `PDK.md`, and multi-format delivery trees live alongside: `oa/` (`cds.lib`, `techfile`, `mapfile`, `display.drf`, `<pdk>/`, `skill/`, `models/`, `Calibre/`), `ted/` (directly generated TED TPDK), and `qa/`. To inspect or develop from a compact example, run `python3 -m sdk reproduce <pdk>` to unpack standalone `requests/` into a local work directory.
- **Strictly isolated local runtime state**: Build previews, OA test libraries, simulation logs, characterization curves, exported kits, and passing snapshots live under `~/.ted/openpdk/<workspace-hash>/<pdk>/`, discoverable via `python3 -m sdk paths <pdk>`:
  - `builds/`: Isolated preview outputs from `build` (named by input + SDK digest)
  - `runs/`: Isolated per-run work directories for `test`, `gate`, `reproduce`, and `characterize`
  - `verified/`: Immutable passing snapshots (`LATEST` tracks the latest passing `test`/`gate`; `ACCEPTED` advances only after a full passing `gate`)
  - `delivery/`: Relocatable standalone kits exported by `deliver`
  - `display/`, `calibre/`: Default export directories for `display` and `calibre`

> [!IMPORTANT]
> Never copy `builds/`, `runs/`, `verified/`, temporary OA test libraries, or local logs back into the repository tree. Never edit archived files inside `verified/`.

## 2. Environment Dependency Tiers

Tool dependencies are tiered by workflow stage:

| Stage | Required Environment | Available Commands |
| --- | --- | --- |
| Offline definition, docs, and static checks | Python 3.9+ (stdlib only) | `init`, `add`, `ensure`, `check`, `build`, `doc`, `serve`, `ted` / `ted --check`, `query`, `display`, `calibre`, `consistency`, `audit`, `coverage`, `reproduce`, `deliver`, `qa --list`, `package`, `install` |
| OA / TED build and single-host regression | Above + Cadence Virtuoso (`virtuoso`, `cds_root`, `ocean`, `si`, `strmout`, `strmin`) + Spectre (`spectre`) + KLayout Python (`klayout.db`) (`ted --verify` also needs local TED runtime and Calibre) | `reproduce --oa`, `deliver --oa`, `characterize`, `capture`, `ted --verify`, `test` |
| Full hardware acceptance gate | Above + `vlink` + `Xvfb` + Mentor/Siemens Calibre (`calibre` DRC/LVS/xRC) and valid licenses | `gate`, `tools/accept-pdk.sh`, `qa --run`, `calibre --verify` |

## 3. Step-by-Step: Creating a New PDK from Scratch

The walkthrough below develops a custom PDK named `demo` from the repository root.

### Step 1: Initialize the Two-Transistor Baseline (`init`)

```bash
python3 -m sdk init demo
```

This command:
1. Creates `pdks/demo/requests/00-base.json` (copied from `mini`'s two-transistor SVT baseline: 7 base layers `OD/PO/CT/M1/NW/NP/PP`, SVT `nch`/`pch`, `tt` BSIM4 corner, and 18 FEOL DRC rules).
2. Inherits starter prose and SVG diagrams corresponding to `00-base.json` from `mini` into `pdks/demo/manual/` (adapted to `demo` and never overwriting existing edits).

### Step 2: Incrementally Add Modules in Numeric Order (`add` / `ensure`)

Every incremental request file must use an **ascending numeric prefix + `.json`** (e.g., `10-rpoly.json`, `20-mom.json`, `30-tech.json`, `40-schematic.json`) and must specify non-empty `goal` and `source` fields.

1. **Import a custom request (example: add a 250 Ω/□ poly resistor and contact enclosure rule)**:

```json
{
  "goal": "Add a 250 ohm/sq poly bar resistor and contact enclosure rule",
  "source": "Original synthetic test process parameters for flow verification",
  "layers": ["RES"],
  "resistors": {
    "rpoly": {"marker": "RES", "sheet": 250}
  },
  "rules": {
    "RES.W": ["width", "RES", 0.45],
    "M1.ENC.CT": ["enclosure", "M1", "CT", 0.08]
  }
}
```

Save to a temporary path (e.g., `/tmp/10-rpoly.json`) and import; the SDK validates the schema and rule boundaries before writing anything:

```bash
python3 -m sdk add demo /tmp/10-rpoly.json
```

2. **Add the built-in MOM capacitor (`ensure`)**:

```bash
python3 -m sdk ensure demo mom
```

If `mom` is not yet defined, the SDK writes the next numbered `*-mom.json` (adding `M2`, `MOM`, `mom`, and `M2.W`) and inherits its manual assets; repeated calls skip writing. Pass `--test` to run a full regression afterward.

3. **Enable the Technology module (manufacturing grid, GDS map, routing layers, and standard vias)**:

When enabling `technology` for the first time, `display` must cover every declared layer and every `[gds_layer, datatype]` pair must be globally unique:

```json
{
  "goal": "Define manufacturing grid, GDS layer map, two-layer routing, and VIA12",
  "source": "Original synthetic technology definition",
  "layers": ["V1"],
  "rules": {
    "M2.S": ["spacing", "M2", 0.2],
    "V1.W": ["width", "V1", 0.2],
    "V1.S": ["spacing", "V1", 0.2],
    "M1.ENC.V1": ["enclosure", "M1", "V1", 0.1],
    "M2.ENC.V1": ["enclosure", "M2", "V1", 0.1]
  },
  "technology": {
    "dbu": 1000,
    "grid_um": 0.005,
    "display": {
      "OD": [10, 0],
      "PO": [20, 0],
      "CT": [30, 0],
      "M1": [40, 0],
      "NW": [50, 0],
      "RES": [60, 1],
      "M2": [70, 0],
      "MOM": [80, 1],
      "V1": [90, 0]
    },
    "routes": {
      "M1": {"direction": "horizontal", "spacing": "M1.S"},
      "M2": {"direction": "vertical", "spacing": "M2.S"}
    },
    "vias": {
      "VIA12": {"bottom": "M1", "cut": "V1", "top": "M2"}
    }
  }
}
```

4. **Enable the Schematic module (symbols, CDF, and stop views)**:

```json
{
  "goal": "Enable OA schematic symbols, CDF, and spectre/auCdl/auLvs stop views for all devices",
  "source": "Original synthetic schematic configuration",
  "schematic": {"enabled": true}
}
```

Import both requests with `python3 -m sdk add demo <file.json>`. For fast/slow corners or LVT/HVT variants, refer to `30-corners.json` and `40-vt.json` inside `python3 -m sdk reproduce mini`'s unpacked directory.

### Step 3: Complete Module Manual Prose and SVGs (`doc`)

Whenever adding layers, devices, corners, DRC rules, or enabling schematic symbols, maintain matching `.md` and self-contained `.svg` files under `pdks/demo/manual/` (see [PDK Manual Format Specification](pdk-manual.md)). Check missing items first:

```bash
python3 -m sdk doc demo --check --json
```

`doc --check` verifies:
- Every required entry (`overview`, `usage`, `pex`, `validation`, `layer/*`, `corner/*`, `model/*`, `symbol/*`, `pcell/*`, `drc/*`, `lvs/*`) exists and contains no placeholder markers (`TODO`, `TBD`, `FIXME`).
- Every SVG omits `<!DOCTYPE`, has a valid `viewBox`, `<title>`, graphical primitives, and matching `data-id`.
- Every DRC SVG carries a `data-rule` matching the rule array and displays `{limit:g} µm` (for non-`disjoint` rules).
- Anti-leakage and numeric consistency: sub-180 nm nodes (`PO.W < 0.15 µm`) must not leak `180 nm`; non-`mini` PDKs must not leak `mini` / `sdk package` / source ZIP claims; no repeated periods; `overview` supply/`PO.W`/grid, `layer/{CT,V1,V2,V3}` square cut sizes, MOS PCell default `l`, MOM `mom_fw` and example capacitances, and non-TT effective `Vth` shifts must all agree with the spec.

Once clean, assemble `pdks/demo/PDK.md`:

```bash
python3 -m sdk doc demo --check
python3 -m sdk doc demo
```

### Step 4: Offline Validation and Preview

Run all offline checks before touching EDA licenses:

```bash
python3 -m sdk check demo                  # Validate schema and rule boundary probes
python3 -m sdk build demo                  # Emit preview tree under ~/.ted/openpdk/.../builds/<hash>
python3 -m sdk consistency demo --missing  # Cross-check SKILL, techfile, CDF, views, and per-corner models
python3 -m sdk audit demo --missing        # Aggregate static, manual, gate evidence, and capability gaps
python3 -m sdk coverage demo --device rpoly --json
python3 -m sdk display demo                # Inspect generated DRF, techDisplays.tf, and preview.svg
python3 -m sdk calibre demo --top inv_svt  # Inspect generated DRC/LVS/xRC SVRF decks
python3 -m sdk qa demo --list              # List the auto-derived QA test plan
```

### Step 5: Hardware Regression and Full Acceptance Gate

With a local EDA environment configured, run characterization, batch regression, and the full gate as needed:

```bash
# 1) Standalone 27 °C Spectre curve characterization across all devices and corners (CSV / SVG / JSON)
python3 -m sdk characterize demo

# 2) Batch regression (Virtuoso OA build + fixture DRC/LVS/PEX + Spectre + GDS round-trip + OCEAN/SI)
#    Advances verified/LATEST only, not ACCEPTED
python3 -m sdk test demo

# 3) Full hardware acceptance gate (unit tests + static/manual preflight + OA rebuild & reopen + Spectre QA
#    + vlink 3-stage PCell edit/restore & schematic exports + Stream/KLayout + OCEAN/SI
#    + Calibre DRC/LVS/xRC + connectivity graph & cross-lib current mirror + characterization + QA check)
#    Advances both verified/LATEST and verified/ACCEPTED
tools/accept-pdk.sh demo
# Equivalent to: python3 -m sdk gate demo

# 4) Verify live acceptance status for the current revision
python3 -m sdk qa demo --missing
python3 -m sdk audit demo --missing
```

> [!NOTE]
> For custom PDKs outside the seven bundled libraries, `@pdk release` in `audit` reports `untested` (`gap`) noting that no distribution provenance is declared yet; this does not block `gate` or `qa --missing`. Only `mini` enables the MIT source ZIP whitelist check. See [Virtuoso PDK Acceptance Gate](vlink-acceptance.md) for detailed criteria.

### Step 6: Export a Standalone Delivery Kit (`deliver`)

```bash
python3 -m sdk deliver demo --oa
```

Exports a self-contained `demo/` tree (`oa/`, `ted/`, and `qa/`) under `~/.ted/openpdk/.../delivery/` and verifies it in a fresh Virtuoso reopen session via `INCLUDE` of `oa/cds.lib`. You can also run `python3 -m sdk ted demo --verify` against a live TED runtime.

## 4. Complete Request Schema Reference

All validation rules live in [sdk/spec.py](../sdk/spec.py) and [sdk/technology.py](../sdk/technology.py).

| Field | Format and Constraints |
| --- | --- |
| `goal`, `source` | Required non-empty strings on every request; edit original requests and update rationale when revising prior items |
| `layers` | Array of valid uppercase identifiers (`[A-Za-z][A-Za-z0-9_]{0,39}`); first five must be `["OD", "PO", "CT", "M1", "NW"]`; subsequent layers append in order, max 100 total; order defines OA layer numbers |
| `mos` | Keys restricted to `{"svt", "lvt", "hvt"}` (`svt` required); values `{"marker": null or unique layer, "vto": positive (V)}`; `svt` marker must be `null`, other variants require exclusive marker layers, and `0 < vto + dv + offset < vdd` at every corner |
| `resistors` | Lowercase keys; values `{"marker": unique layer, "sheet": positive (Ω/□)}` |
| `capacitors` | Lowercase keys; requires `M2`; values `{"marker": unique layer != M2, "edge_ff_um": positive (fF/µm)}` |
| `bjt` (optional) | Lowercase keys (e.g., `pnp`, `npn`); values `{"polarity": "pnp"|"npn", "marker": unique layer, "well": "DNW" (required for npn) or null/"NW", "default_w", "default_l", "min_w", "params": {24 required SPICE Level 1 Gummel-Poon params + optional kf/af}, "corners": optional per-corner {is_scale, bf_scale, r_scale}}` |
| `rules` | Valid SVRF rule names, case-insensitively unique; 7 operators: `["width", layer, limit]`, `["exact_width", cut, limit]`, `["spacing", layer, limit]`, `["spacing2", layerA, layerB, limit]`, `["enclosure", outer, inner, limit]`, `["extension", outer, inner, limit]`, and `["disjoint", layerA, layerB]`; numeric limits in µm and `>= 0.001` |
| `corners` | Lowercase keys (`tt` required); required fields: `vdd` (`0.9 / 1.1 / 1.2 / 1.8`, identical across corners), `dv` (V), `r` (sheet multiplier `> 0`), `cg_p` (`0 < cg_p < 10000`, pF/m), `bsim4`; optional `toxe_nm` (`0.5..10`, default `4.2`), `dlc_nm` (`0 <= dlc_nm < 500 * PO.W`) |
| `corners.<c>.bsim4` | Must contain both `"n"` and `"p"`; each polarity defines `offset` (`|offset| < 0.2`), `params` (exact 15 fields: `u0`, `vsat`, `ua_nm`, `ub_e18`, `rdsw`, `lint_nm`, `voff`, `nfactor`, `eta0`, `dsub`, `pclm`, `pdiblc2`, `lvth0`, `delta`, `pvag`, with `0 <= lint_nm < 90` and `u0/vsat/nfactor/pclm/delta > 0`), and `spectre.ion_uA` (positive anchors for `svt`/`lvt`/`hvt`) |
| `technology` | Requires `dbu` (positive int), `grid_um` (positive float with integer `grid_um * dbu`), `display` (covering all layers; `[gds, datatype]` or legacy `[gds, datatype, "#rrggbb", fill]`; unique GDS pairs), `routes` (bottom-up metal list with `direction: horizontal|vertical` and `spacing`; widths reference `<layer>.W`), `vias` (`bottom`/`cut`/`top`, referencing `<cut>.W`, `<cut>.S`, `<metal>.ENC.<cut>`, cut centered on grid, and `cut_w + 2*enc >= metal_w`) |
| `schematic` | Fixed to `{"enabled": true}` when enabled |
| `noise` (optional) | BSIM4 & resistor noise block: `fnoimod` (`0|1`), `tnoimod` (`0|1|2`), `ntnoi > 0`, `em > 0`, `0 < ef <= 2`, `resistor_thermal` (bool), and `n`/`p` dicts with `noia > 0`, `noib >= 0`, `noic >= 0`; emitted into all corner `.sp` decks, `mc.sp`, and `isnoisy=yes` on resistors; triggers `qa/model/noise.scs` |
| `montecarlo` (optional) | Statistical process + Pelgrom mismatch block with `process` (`dvth_n_V`, `dvth_p_V`, `du0_n_rel`, `du0_p_rel`, `dr_rel`, `dc_rel`, optional `dis_bjt_rel`) and `mismatch` (`avt_n_mV_um`, `avt_p_mV_um`, `abeta_n_pct_um`, `abeta_p_pct_um`, `ar_pct_um`, `ac_pct_um`, optional `avbe_mV_um`); emits `mc.sp`, `mc.scs`, `toplevel.scs` `section mc`, and `qa/model/mc.scs` |
| `testbench` (optional) | Tuning parameters for low-VDD / small-L E2E fixtures on `mini`/`mock*`: `{"ring_l_um": PO.W..0.2, "bias_V": ..., "cm_V": ...}` satisfying `0 < bias_V < cm_V < vdd` |
| `benchmarks` (optional) | Per-corner E2E targets for `mini`/`mock*`: `f5`, `f20` (GHz, `f5 > f20`), `gain_dB`, `unity_MHz`, `idd_uA`, `vout_V` |

## 5. Restoring Historical Revisions from Verified Snapshots

Every passing `test` or `gate` writes an archive to `~/.ted/openpdk/<workspace-hash>/<pdk>/verified/<revision>/` containing:
- `generated/` (including merged `manifest.json`, whose `history` maps every original request file verbatim)
- `sdk/` (exact copy of the SDK Python sources used for that pass)
- `report.json` (plus in gate mode: `preflight.json`, `coverage.json`, `qa-results.json`, `characterization/`, and for `mini`/`mock*`, `ota5t.json`, `ring5.json`, and `mini`'s `source.zip`)

To restore a historical revision, copy its `sdk/` into an isolated workspace, write each entry of `generated/manifest.json["history"]` back to `pdks/<pdk>/requests/`, supply the matching manual assets, and run `python3 -m sdk test <pdk>` or `gate`.

## 6. Extending SDK Capabilities

When requirements exceed the built-in device families (MOS / `rpoly` / `mom`), 7 DRC operators, or test circuits, extend the SDK modules and unit tests together.

### 6.1 SDK Module Architecture

| Layer | Core Modules | Responsibilities |
| --- | --- | --- |
| Entrypoint & State | [__main__.py](../sdk/__main__.py), [query.py](../sdk/query.py), [workspace.py](../sdk/workspace.py) | CLI dispatch, argument parsing, read-only queries, local state paths, snapshot archiving |
| Spec & Rules | [spec.py](../sdk/spec.py), [geom.py](../sdk/geom.py), [rules.py](../sdk/rules.py), [technology.py](../sdk/technology.py), [display.py](../sdk/display.py) | Request folding & validation, rule-driven geometry single source of truth, 7 DRC operators, techfile/vias/guardring MPPs, DRF generation |
| Layout & Schematic | [build.py](../sdk/build.py), [pins.py](../sdk/pins.py), [mom.py](../sdk/mom.py), [bjt.py](../sdk/bjt.py), [schematic.py](../sdk/schematic.py) | OA PCell SKILL, test fixtures, symbols/CDF/stop views, Spectre `.scs`/`.sp` |
| Netlist, Stream & Calibre | [netlist.py](../sdk/netlist.py), [stream.py](../sdk/stream.py), [calibre.py](../sdk/calibre.py), [calibre_check.py](../sdk/calibre_check.py) | OCEAN/SI netlist checks, `strmout`/`strmin`/KLayout GDS round-trip, SVRF generation & live verification |
| Connectivity, Sim & Char | [fixture.py](../sdk/fixture.py), [connectivity.py](../sdk/connectivity.py), [mirror.py](../sdk/mirror.py), [characterize.py](../sdk/characterize.py), [spectre.py](../sdk/spectre.py) | Inverter/passive simulation, named-instance connectivity LVS/segmented RC, cross-library current mirror, 27 °C curve characterization |
| Acceptance, QA, TED, Docs & Delivery | [regress.py](../sdk/regress.py), [gate.py](../sdk/gate.py), [consistency.py](../sdk/consistency.py), [health.py](../sdk/health.py), [manual.py](../sdk/manual.py), [portal.py](../sdk/portal.py), [capture.py](../sdk/capture.py), [ted_pdk.py](../sdk/ted_pdk.py), [qa.py](../sdk/qa.py), [ota.py](../sdk/ota.py), [ring.py](../sdk/ring.py), [delivery.py](../sdk/delivery.py), [example.py](../sdk/example.py), [distribution.py](../sdk/distribution.py) | Batch & vlink gates, static contracts, health/coverage, single-source MD/Web/PDF manuals & E2E capture, TED TPDK emission & verification, bundled QA, multi-format delivery, MIT source packaging |

### 6.2 Common Extension Checklists

- **Adding a device family**:
  1. [sdk/spec.py](../sdk/spec.py): Schema and validation rules.
  2. [sdk/build.py](../sdk/build.py) and [sdk/schematic.py](../sdk/schematic.py): PCell geometry, pins, symbol graphics, CDF, stop views, and model templates.
  3. [sdk/consistency.py](../sdk/consistency.py) and [sdk/gate.py](../sdk/gate.py): `definitions`, `expected_rectangles`, `expected_pins`, modified `cases`, and 3-stage readback checks.
  4. [sdk/technology.py](../sdk/technology.py) (`placements`), [sdk/netlist.py](../sdk/netlist.py), [sdk/fixture.py](../sdk/fixture.py), [sdk/regress.py](../sdk/regress.py), [sdk/characterize.py](../sdk/characterize.py): Test circuits, netlist assertions, extraction/simulation, and characterization.
  5. [sdk/calibre.py](../sdk/calibre.py) and [sdk/calibre_check.py](../sdk/calibre_check.py): SVRF device recognition, property comparison, and negative controls.
  6. [sdk/query.py](../sdk/query.py), [sdk/manual.py](../sdk/manual.py), [sdk/qa.py](../sdk/qa.py): Query catalog, manual metadata, and QA case expansion.
- **Adding a DRC operator**: Update [sdk/spec.py](../sdk/spec.py), [sdk/rules.py](../sdk/rules.py), [sdk/calibre.py](../sdk/calibre.py), [sdk/calibre_check.py](../sdk/calibre_check.py) (`probes`), and [sdk/qa.py](../sdk/qa.py).
- **Modifying `mini` deliverables or manifest**: Adding/removing `sdk/*.py`, `tests/test*.py`, or editing reviewed files under `pdks/mini/` requires provenance/license review and updating [pdks/mini/provenance.json](../pdks/mini/provenance.json) and `POLICY_HASH` in [sdk/distribution.py](../sdk/distribution.py). Editing controlled inputs in `pdks/mini/qa/e2e/ota5t/` requires updating `DIGEST` in [sdk/ota.py](../sdk/ota.py) (see [Source Distribution](distribution.md)).
- **Regression requirement**: After any SDK change, run at minimum the full unit test suite and target acceptance gate:

```bash
python3 -m unittest discover -s tests -v
tools/accept-pdk.sh mini
```

### 6.3 PDK Engineering Guardrails and Pitfall Checklist

When developing new nodes, scaling rules, or extending PCell / Calibre / TED / E2E flows, verify all 7 permanent engineering guardrails to avoid reintroducing previously fixed defects:

1. **Manufacturing Grid Divisibility and SKILL `round()` vs. Python Rounding Parity**
   - Square cut widths (`CT.W`, `V1.W`, `V2.W`, `V3.W`) must satisfy integer `w / (2 * grid)` so both the center and all four corners fall on the manufacturing grid.
   - Multi-finger centered contacts and symmetric pitches (`sd_mid / 2`, `bar_w / 2`, bbox offsets) must explicitly enforce half-grid alignment without unguarded floating-point division.
   - **SKILL vs. Python rounding**: Cadence SKILL's `round()` uses round-half-away-from-zero (`ROUND_HALF_UP`) at `k + 0.5` boundaries, whereas Python's built-in `round()` uses round-half-to-even. Critical coordinates (contact start offsets, minimum enclosures, centered via arrays) must use a single deterministic rule (`ROUND_HALF_UP` or safe-grid `ceil`) across `sdk/geom.py` and SKILL emitters so 1-grid drift never causes DRC violations or OA/Python mismatches.

2. **Foundry-Realistic Metal W/S and Via-Enclosure Scaling**
   - Across node scaling (180 nm → 130/90/65/40/28 nm), metal minimum width/spacing (`M1`–`M4`) and cut sizes (`CT`, `V1`–`V3`) must scale monotonically, with upper/thick metals (`M4`, `V3`) at least as large as lower fine metals.
   - Every standard via must satisfy single-cut pad width `via_w + 2 * enc >= metal_w` on both lower and upper layers, and `mom_fw` must satisfy all stacked metal W/S rules as well as inter-layer via pad constraints `via_w + 2 * max(enc)`.
   - For `M1_NW`/`M1_SUB` in `standardViaDefs` and `NTAP_RING`/`PTAP_RING` MPPs, remember OA semantics: `implant1` encloses `layer1` (`OD`) and `implant2` encloses `layer2` (`M1`), so derived `NW` enclosure over `OD` must satisfy `NW.ENC.OD`.

3. **Strict OA ↔ TED Single-Source Parity**
   - `oa/techfile` (`routingDirections`, `minWidth`, `minSpacing`, `standardViaDefs`) and `ted/` artifacts (`<pdk>.yaml`, `drc.yaml`, `layers/*.yaml`, `guardring_types.yaml`, `virtuoso/route.json`, `cells/*.yaml`) must be derived from the exact same `spec` with zero hand-maintained forks.
   - Preferred routing directions (e.g., `M1` vertical, `M2` horizontal, `M3` vertical, `M4` horizontal), GDS layer/datatypes (`PO` and `M1`–`M4` `drawing=0` / `pin=1` / `label=2`), and default device parameters must pass both `python3 -m sdk ted <pdk> --check` and `--verify`.
   - `health.runtime()` explicitly tracks `ted.verify` hardware evidence (bound to `ted-verify.json` digest) and marks unrun TED verification as an explicit `gap`, never silently passing.

4. **`rpoly` Subcircuit Parallel Multiplier `m` Rule (Never Double-Divide by `m`)**
   - In Spectre and CDL netlists, instance parameter `m` is a native simulator parallel multiplier (multiplying port current by `m`, scaling effective resistance by `1/m`).
   - **Never** divide by `m` again inside `subckt rpoly` (which erroneously scales resistance as `R / m²` for `m > 1`). Model a single branch `R_unit = rsh * (l / w)` inside the subcircuit and cover `m > 1` in QA/characterization regressions.

5. **Calibre DRC / LVS Blind-Spot Protections**
   - **Zero-extension blind spot**: `PO.EXT.OD` and `OD.EXT.PO` must use `ENC gate g_PO < limit OPPOSITE` / `ENC gate g_OD < limit OPPOSITE`, verified with probes catching both zero extension and single-sided shortfall.
   - **CT-on-gate blind spot**: DRC must distinguish active contacts `ct_od` from poly contacts `ct_po` and explicitly flag any contact landing on channel `gate = OD AND PO`.
   - **Via-connected multi-layer MOM extraction**: Stacked MOM buses must connect via real `V1`/`V2`/`V3` arrays with full `CONNECT` declarations in LVS SVRF, using auxiliary probe layers so single-layer and arbitrary contiguous multi-layer stacks extract exact `NFINGER`, `L_UM`, and `NLAYER`.
   - **Physical body taps only**: LVS and xRC must **never** use `VIRTUAL CONNECT`, fake `250/0` substrate text, or `Vtie` virtual bulk sources; recognize `ntap`/`ptap` via `NP`/`PP`, bind via `SCONNECT ntap g_NW` / `SCONNECT ptap psub`, and keep the "delete `PTAP` fails LVS" negative control.

6. **Fail-Closed E2E Dual Backends (TED Primary + OA Fallback) and Simulation Metadata Gating**
   - **Fail-closed backend selection**: Fallback to the equivalent Virtuoso OA backend is permitted only under `--backend auto` when `ted/` or a local TED runtime is absent. Explicit `--backend ted` or any TED runtime error (non-zero exit, missing GDS/ports) must fail immediately with zero silent fallback.
   - **0-ERC schematics**: `ota5` and `ring5` schematics must pass `schCheck` with `(0, 0)` errors/warnings (grid-aligned, accurate pin directions/orders, no floating nodes).
   - **Disciplined analog/digital layout topology**:
     - `ota5` (analog): shared-diffusion ABBA current mirror, 2D common-centroid diff pair, outer dummies, compact minimum-spacing four-sided closed guardrings, full-height left `M3` `VDD` and right `M3` `VSS` vertical power rails, 100% double vias (`V1/V2 >= 2`), and port labels directly on existing metal with zero protruding square pin ears.
     - `ring5` (digital): continuous shared-diffusion 5-stage inverter array, outer dummies, and standard-cell top `NTAP` / bottom `PTAP` tap rails (no four-sided guardrings).
   - **Full DRC/LVS/xRC/pre+post Spectre + PNG metadata gate**: Both `ota5` and `ring5` must pass full Calibre DRC, physical-tap LVS, `Vtie`-free xRC, and TT/FF/SS pre/post simulation. `sdk/capture.py` writes standard PNG `tEXt` metadata (`opdk_sim=pre+post` or `opdk_sim=pre_only`), which `sdk/manual.py::e2e_assets()` strictly enforces so unverified runs never claim "pre+post".

7. **Manual Anti-Leakage, Numeric Self-Consistency, and Health Catch-All Guardrails**
   - `sdk/manual.py::audit()` blocks: non-`mini` leaks (`\bmini\b`, `sdk package`, source ZIP claims), `180 nm` leaks in sub-180 nm nodes (`PO.W < 0.15 µm`), repeated periods, drifted `overview` metrics (`VDD`/`PO.W`/grid), drifted `layer/{CT,V1,V2,V3}` square sizes, drifted MOS PCell default `l`, drifted MOM `mom_fw` / example capacitance, misleading `+0 V` non-TT corner `Vth` shift, and stale control counts.
   - `sdk/portal.py`'s interactive calculator must never hardcode `180 nm` constants (`0.2` gate length, `0.01` step, `27` display packets, or hardcoded `rpoly`/`mom` keys), must account for `Math.max(pad, po_ext_od)` in bbox height, and must agree with `sdk/geom.py` on every node.
   - `sdk/health.py::static()` preserves a catch-all `@docs/other` row so no `manual.audit()` error is ever silently dropped; `gate_inputs()` binds `PDK.pdf` and `tools/illustrate_*.py`, and `distribution.package()` covers top-level `pdks/mini/oa/*` files to prevent untracked drift.

## 7. SDK CLI Quick Reference

Inspect layered help at any time via `python3 -m sdk help`, `python3 -m sdk help <command>`, or `<command> -h`.

| Command | Purpose | Requires EDA? |
| --- | --- | --- |
| `paths <pdk>` | Print the local state directory for a PDK | No |
| `init <pdk>` | Create a new incremental PDK from `mini`'s two-transistor SVT baseline | No |
| `add <pdk> <file.json>` | Import an ascending-numbered JSON request | No |
| `ensure <pdk> mom [--test]` | Import built-in MOM capacitor request if absent; skip if present | No (`--test` needs EDA) |
| `check <pdk>` | Validate request schema and rule boundaries | No |
| `build <pdk>` | Emit preview artifacts under local `builds/` | No |
| `doc <pdk> [--check] [--json] [--pdf [PATH]] [--html PATH]` | Audit manual prose/SVGs/E2E PNGs, or assemble single-source `PDK.md`, `PDK.pdf`, and interactive HTML | No (`--pdf` needs Chromium) |
| `serve <pdk> [--host IP] [--port N] [--no-browser]` | Start local web server and open browser for interactive manual & `/PDK.pdf` | No |
| `capture <pdk> [--out DIR] [--backend auto\|ted\|oa]` | Capture real OTA5 / Ring5 schematic, layout, and waveform PNGs via Virtuoso/TED & Spectre | Virtuoso + Spectre (`ted` needs TED runtime) |
| `ted <pdk> [--out DIR] [--check \| --verify] [--json]` | Emit `ted/` TPDK directly, audit offline digest, or run live TED verification | Emit/`--check`: No; `--verify`: TED + Calibre + Spectre |
| `query <module> <pdk> [term] [--exact] [--verified] [--json] [--corner c]` | Read-only query across `symbol`, `pcell`, `model`, `drc`, `lvs`, `corner`, `layer`, `tech`, `all` | No |
| `display [<pdk> \| --layers ... \| --layermap ...] [--theme ...] [--overrides ...] [--out ...]` | Generate `display.drf`, `techDisplays.tf`, `preview.svg`, and `display.json` | No |
| `calibre <pdk> [--kind all\|drc\|lvs\|pex] [--top TOP] [--out DIR] [--verify RUN]` | Export Calibre SVRF decks, or re-verify an existing run directory | Export: No; `--verify`: Calibre + KLayout |
| `consistency <pdk> [--device DEV] [--missing] [--json]` | Statically check device declarations against generated artifacts | No |
| `audit <pdk> [--device DEV] [--missing] [--json]` | Summarize static contracts, manual checks, gate evidence, and gaps | No |
| `coverage <pdk> [--device DEV \| --gate \| --drc] [--missing] [--json]` | View coverage and hardware evidence filtered by dimension | No |
| `qa <pdk> [--bundle DIR] [--list \| --run \| --missing] [--json]` | List bundled QA plan, run full gate, or verify current-revision evidence | `--list`/`--missing`: No; `--run`: Full EDA |
| `reproduce <pdk> [--oa]` | Unpack compact example offline and byte-compare; `--oa` also compiles OA | `--oa`: Virtuoso |
| `deliver <pdk> [--oa]` | Export standalone relocatable runtime kit; `--oa` compiles and reopen-verifies OA | `--oa`: Virtuoso |
| `characterize <pdk>` | 27 °C Spectre curve characterization across all devices and corners | Spectre |
| `test <pdk>` | Batch OA + simulation + Stream + netlist regression; updates `LATEST` | Virtuoso + Spectre + KLayout |
| `gate <pdk>` | Full hardware acceptance gate (unit tests, vlink, Calibre, mirror, char, QA); updates `ACCEPTED` | Full EDA + vlink + Calibre |
| `package <pdk> <dest.zip>` | Package `mini` MIT source archive per `provenance.json` whitelist | No |
| `install <zip> <dest>` | Verify archive integrity and unpack into an empty directory | No |
