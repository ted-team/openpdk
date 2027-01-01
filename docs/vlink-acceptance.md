# Virtuoso PDK Acceptance Gate

Run the command below from the repository root in a shell configured with your local EDA environment. The wrapper script invokes `sdk gate` directly, sharing request validation, rule boundaries, artifact consistency, manual audit, and unit-test preflight checks. Any failing step returns a non-zero exit status.

```bash
tools/accept-pdk.sh mini
```

Use `python3 -m sdk build mini` to preview generated files only, or `python3 -m sdk gate mini` directly. Regular `test` runs the batch path and does not update `ACCEPTED`. The full gate applies to PDKs with both `technology` and `schematic` enabled, requiring local `vlink`, `Xvfb`, `virtuoso`, `cds_root`, `strmout`, `strmin`, `ocean`, `si`, `spectre`, KLayout Python (`klayout.db`), Calibre DRC/LVS/xRC, and valid licenses.

## Accepting via the Bundled QA Suite

Both `python3 pdks/mini/qa/run.py` and `python3 -m sdk qa mini --run` run the full gate and verify saved results upon completion. Passing `--list` prints the read-only plan with every item shown as `untested`. Use `python3 -m sdk qa mini --json` to read the latest matching pass record. On failure, inspect `report.json` in the current run's work directory (early aborts may exit before writing per-case results). Prior pass records never substitute for the current run's exit status.

Each [QA module](../pdks/mini/qa/)'s `cases.csv` specifies stimulus and expected criteria by case ID. Do not place logs or unregistered files inside an installed PDK directory. The SDK checks the delivery inventory, recomputes test cases, and compares the current revision against recorded evidence. Test libraries are created under `work/reopen`; launching Virtuoso there lets you inspect `mini_qa`'s acceptance array, three DRC boundary panels, and test circuits, cleanly separated from the production device library.

### End-to-End Circuit Examples (5T OTA and 5-Stage Ring Oscillator)

The full gate automatically executes both the [five-stage ring oscillator](../sdk/ring.py) (`ring5`, 7 checks) and the [five-transistor single-stage OTA](../sdk/ota.py) (`ota5t`, 11 checks) for `mini` and all six MIT-licensed synthetic nodes (`mock180`, `mock130`, `mock90`, `mock65`, `mock40`, `mock28`). For `mini`, the gate runs [ota5t/verify.py](../pdks/mini/qa/e2e/ota5t/verify.py) across its [11 checks](../pdks/mini/qa/e2e/ota5t/cases.csv): using `--saved` when a pre-compiled `mini_ota` view is present locally, or rebuilding OA from scripts in source-only installs and `mock*` nodes. Measured outputs are written to `ota5t/verification.json` inside the run directory and archived as `ota5t.json` and `ring5.json` in the verified snapshot. Checked-in `verification.json` is reference data only and never replaces live execution. Inspect `ota5t.log` and the DRC/LVS/xRC/simulation logs under `ota5t/` on failure.

The OTA fixture uses physical `NTAP`/`PTAP` substrate taps (no `VIRTUAL CONNECT`, no `Vtie` virtual bulk sources) and verifies input capacitance symmetry, output parasitics, resistive bulk DC paths, and supply-resistance sensitivity on the four-metal synthetic RC stack. The gate verifies that narrow `M1` lines, wrong transistor widths, and deleted `PTAP` contacts are all rejected, and that extending output `M2` increases capacitance as predicted by the area model. Custom incremental PDKs (neither `mini` nor `mock*`) do not enable `ota5t`/`ring5` by default. Whenever editing controlled files under `pdks/mini/qa/e2e/ota5t/`, review changes and distribution terms and update `DIGEST` in [sdk/ota.py](../sdk/ota.py) along with tests.

## Sessions and Evidence

Query the local state root with `python3 -m sdk paths mini`. Every execution creates a fresh work directory under `runs/`. The `vlink` bridge uses an isolated `HOME`, dedicated session ID, and explicit workspace path, sending commands only to the session started by that run and stopping it by ID afterward. Licenses and tool binaries must be supplied by the environment. Never load build scripts into a library open in a designer's active session, as they overwrite tech/test cells.

| Check | Pass Criteria | Local Evidence |
| --- | --- | --- |
| Bundled QA | Every case ID passes and matches the accepted digest | `qa-results.json` |
| Standalone reopen | Parameterized array readback, CDF callbacks, 7 standard vias, and 11 layout/schematic circuits match regression | `reopen/observations.json`, `reopen/mini_qa` |
| Models | Spectre three-corner single-point anchors and device curve sweeps | `spectre_qa/qa/model`, `characterization` |
| Ring5 | `mini` & `mock*`: three corners × two loads (5 / 20 fF) pass frequency, duty cycle, period spread, swing, and corner/load ordering | `ring5.json` |
| OTA5T | `mini` & `mock*`: all 11 checks pass (including missing-tap negative control) with measured pre/post & control data | `ota5t.json`, `ota5t.log` |
| Preflight | Zero static/manual failures; unit tests non-empty and all passing | `preflight.json`, `unittest.log` |
| Provenance & rebuild | `mini`: whitelisted MIT source ZIP package, install, independent rebuild, and digest/delivery/manual match; `mock*`: local `provenance.json` + `reproduce`; custom incremental PDKs: generate delivery tree | `source.zip`, `rebuild.log`, `installed/regenerated`, `reproduction` |
| `mini` delivery kit | Rebuild standalone kit from source ZIP, reopen via `INCLUDE` in a new process, verify layout PCell properties, CDF/callbacks, symbol/stop views, display packets, and standard vias | `reproduction`, `reopen/read.log`, `preflight.reopened_pcells` in `report.json` |
| Calibre DRC | All 44 rules clean on actual GDS; boundary probes match operator semantics (two-sided `exact_width`, overlapping `disjoint`) | `calibre/{below,equal,above,stream}/drc.summary` |
| Calibre LVS | All 11 test cells (including multi-finger `inv_lvt` and 3-layer MOM) match `auCdl`; tampered width/finger count and deleted `PTAP` fail `INCORRECT` | `calibre/<cell>/lvs.report` (`_bad` / `_notap` for controls) |
| Calibre xRC | `phdb`, `pdb -rcc`, and `fmt -rcc` all succeed; verifies physical bulk DC paths for all MOSFETs and `pex`/`pex_via` area capacitance & resistance deltas | `calibre/pex`, `calibre/pex_via` (`pex.sp`, `pex.sp.pex`, `pex.report`) |
| SKILL library build | `vlink load` runs `build.il`; tech library, device views, and test cells ready | `bridge/build.json`, Virtuoso logs under `.vlink` |
| PCell evaluation | `acceptance.il` places default and modified instances in `acceptance_array`; edits defaults and restores explicit defaults across 3 saved/reopened stages, checking `superMaster`, parameters, per-layer rectangle counts/coords, terminal directions, pin locations, bboxes, and instance count | `acceptance.tsv`, `edited.tsv`, `restored.tsv`, `bridge/array.json` |
| Schematic check | `vlink sch check` followed by explicit save and disk export; JSON devices, pins, CDF parameters, and models match OA readback; every device is exercised | `bridge/<cell>.json`, `bridge/<cell>.cdl` |
| Netlist cross-check | `vlink` exports JSON and CDL for all circuits plus disk Spectre for `inv_svt`; OCEAN and SI export Spectre, CDL, and LVS source netlists for all circuits | `bridge/inv_svt.spectre`, `<cell>.{scs,cdl,lvs}` in run root |
| GDS | `vlink` exports `stream_check` with per-layer rectangle comparison requiring non-zero coverage on every layer; standalone `strmout`/`strmin` verifies GDS round-trip | `bridge/acceptance.gds`, `out.gds`, `back.gds` |
| Device characterization | Per-corner checks on BSIM4 derivatives, `Ion`, and passive formulas | CSV, SVG, JSON under `characterization/` |
| Cross-library mirror | Separate session creates `<pdk>_design` reusing saved primitives; checks CDL, connectivity graph, segmented RC, open/short/wrong-bulk controls, and pre/post current ratios | `mirror.il`, `mirror.log`, `mirror.cdl`, `mirror.txt`, `report.json` |
| Design verification | Runs DRC, fixed-fixture LVS, inverter lumped RC extraction, three-corner pre/post simulation, and TT native electrical checks | `report.json`, netlists, simulation logs |

`primitives.inc` declares no external macros and serves only as the include hook for `vlink` CDL export; device parameters come from CDF. The intermediate `netlist` directory emitted by `vlink` is relocated to `bridge/netlist` so it does not collide with SI's `netlist` file. LVS source netlists are produced by SI's `auCdl` engine using the `auLvs` stop view; comparisons are performed by the SDK. `acceptance_array` checks PCell evaluation while DRC/LVS and GDS use routed test fixtures. Arbitrary design signoff and arbitrary legal parameter sweeps are out of scope.

## Automation Integration

Always rely on the script's exit code for the current run. On failure, inspect the final terminal error and `report.json` in the current run's work directory; the bridge preserves per-command JSON and stderr logs. Preflight failures may abort before creating a run directory. An existing `ACCEPTED` pointer never proves the current run succeeded.

On success, the passing revision is recorded in local `verified/ACCEPTED`. Locate the accepted snapshot and reproducible SKILL files with:

```bash
state=$(python3 -m sdk paths mini)
release="$state/verified/$(cat "$state/verified/ACCEPTED")"
cat "$release/report.json"
ls "$release/generated/"{build,acceptance}.il
```

`mapfile` maps `drawing` (datatype 0), `pin` (datatype 1), and `label` (datatype 2) for `PO` and `M1`–`M4`. Stream round-trip checks all `drawing` rectangles strictly while preserving native port text for Calibre LVS/xRC.

The revision digest covers the license, provenance manifest, generated inputs, SDK Python sources, and all test sources, acceptance scripts, and manual source digests recorded in `gate.json`. Tool versions are recorded separately in `report.json`. `coverage.json` logs live checks from the run; missing required evidence prevents advancing `ACCEPTED`. Repeated passes of the same revision keep the first immutable snapshot while logging new run details in the fresh work directory. Raw bridge logs, OA libraries, and netlists containing local paths remain local.

## Adding New Devices

First update `definitions` and static checks in `sdk/consistency.py`, plus `expected_rectangles` in `sdk/gate.py`. Next register the device and terminals in `devices` and `geometry` in `sdk/schematic.py`, and add two legal parameter sets in `sdk/gate.py`'s `cases` (the modified case currently expects both bbox dimensions to increase; add dedicated assertions for other trends). Update `placements`, netlist checks, simulation criteria, and manual assets when expanding test circuits. Any new process layer must emit comparable geometry in `stream_check`.

## Standalone Calibre Verification

The gate uses the [SVRF rule generator](../sdk/calibre.py) and [regression runner](../sdk/calibre_check.py), verified on Calibre 2023.2. Every check executes in an isolated directory. Because Calibre may exit 0 even on `INCORRECT` or DRC violations, the verifier parses report text directly. Replay Calibre checks against an existing `test` or `gate` run directory without altering `ACCEPTED`:

```bash
python3 -m sdk calibre mini --verify "$RUN"
```

DRC checks the Stream-exported `stream_check` layout (all 11 test cells and 7 standard vias). LVS reads native port labels directly from `out.gds` (exported via `mapfile`), using `NP`/`PP` and `SCONNECT ntap g_NW`/`ptap psub` for physical bulk connections (no `VIRTUAL CONNECT`); deleting substrate contacts fails immediately. MOM extracts `L_UM`, `NFINGER`, and `NLAYER` from the marker, interdigitated fingers, and multi-metal probe layers (primitive declaration in [devices.cdl](../pdks/mini/oa/Calibre/lvs/devices.cdl)).

xRC extracts distributed RC on both a physical-tap inverter and a variant adding a `V1`/`M2` spur with `out` moved to the `M2` tip: it traverses the `pex.sp.pex` resistor graph to verify every MOSFET bulk has a DC path to `VSS`/`VDD` (zero floating bulks), checks positive mutual capacitance and ground capacitance within 1% of the unshielded GDS area estimate, and verifies that `pex_via` strictly increases both capacitance and resistance. The synthetic model includes lateral and interlayer plate coupling. It omits intrinsic device parasitics and temperature dependence. See [Calibre Rules](../pdks/mini/README.md#calibre-rules) for the baseline `mini` scope.
