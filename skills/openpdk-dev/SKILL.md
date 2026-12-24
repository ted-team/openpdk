---
name: openpdk-dev
description: Add or modify PDK devices, OA PCells, layout rules, model corners, and Vt options in the OpenPDK SDK repository; maintain and assemble PDK manuals; execute DRC, LVS, PEX, and simulation regressions; and preserve passing snapshots. For repositories containing sdk/ and pdks/.
---

Work from the repository root. Read `README.md` and the target PDK's `requests/` first. `mini` is the reference delivery example: read `pdks/mini/README.md` and `pdk.json`, rebuild offline with `python3 -m sdk reproduce mini`, or add `--oa` to verify the OA library standalone. Use `python3 -m sdk paths mini` to locate local state under `~/.ted`, and check supported geometry, process assumptions, and the latest `verified/LATEST`. Default to `mini` when the user does not specify a target and only `mini` is present. Clearly separate flow examples from calibrated silicon data, preserve provenance, and never introduce proprietary PDK values or scripts into public archives.

## Query Existing Capabilities First

Drill down from `python3 -m sdk help query` and `python3 -m sdk help query model`. Search across modules with `python3 -m sdk query all mini capacitor --json`, then verify exact names and origins with `pcell`, `model`, `drc`, `lvs`, `corner`, and `layer` plus `--exact`. Distinguish live workspace state from `--verified` (latest passing snapshot). Exit code `1` means no match; `2` means CLI or configuration error. Queries never write files.

When explicitly asked to add a missing MOM capacitor, run `python3 -m sdk ensure mini mom --test` (repeated calls skip importing and re-verify). Verify `capacitance_ff`, metal fingers, and the `MOM` marker in `report.json`. `l` is physical finger length from inner bus edge to tip (µm), `m` is total fingers across both terminals, mapped to `l_um` and `nfinger` in netlists. Check odd/even finger counts, missing-finger, and shorted negative controls. Legacy `l` represented overlap length (add `0.4 µm` for default finger width when migrating). All corners share the synthetic capacitance coefficient. Extend unsupported devices as outlined below.

## Turning Requirements into Reproducible Changes

Create new PDKs with `init`. Import ascending-numbered JSON requests with `python3 -m sdk add <pdk> <file>`. `mini` keeps only its final `pdk.json`, `oa/` (`cds.lib`, `techfile`, `mapfile`, `display.drf`, `mini/`, per-device `skill/`, `models/`, `Calibre/`), `ted/`, `qa/`, `provenance.json`, manual, and SVGs. When modifying a compact example, develop against its locally unpacked modules, sync final definitions and deliverables once verified, and export a standalone runtime tree via `python3 -m sdk deliver mini --oa`. Never copy `runs/`, `builds/`, `verified/`, or scratch drafts back into the repository. Edit original requests when changing existing items, record rationale, preserve historical OA layer numbers, and never hand-edit artifacts inside `verified/`.

- **MOS Vt variants**: follow `40-vt.json`. Verify both n/p polarities, exclusive markers, model selection, and geometric recognition; use deleted-marker negative controls so LVS cannot rely on instance names.
- **Bar resistors**: follow `10-resistor.json`. Check OA readback, recognition, and per-corner DC at two lengths. Keep PCell `w`/`l` aligned with instance parameter strings. New device families require extending `spec.py`, `build.py`, `fixture.py`, `regress.py`, and unit tests (defining pins, units, models, geometry, extraction, positive/negative controls, and electrical criteria).
- **DRC rules**: follow `20-enclosure.json`. Verify micron units and layer order. New operators must extend `spec.py` and `rules.py`. Test below, equal, and above limits plus real layouts; break all four edges separately for enclosure rules.
- **Process corners**: follow `30-corners.json`. Document parameter origins. New corners automatically run all fixtures; add reference checks or ordering assertions as needed (skewed corners require separate n/p parameters and rise/fall delay checks).

## Schematic Development

For PDKs with `schematic` enabled, inspect pin orders, CDF defaults, and stop views via `python3 -m sdk query symbol mini --verified`. When adding devices, update `sdk/schematic.py` and `sdk/netlist.py`, cross-checking reopened OA connectivity, OCEAN exports, and CDL parameters across both stop views (`auCdl` and `auLvs`). Map MOM `m` to `nfinger`. Spectre only; each corner `.scs` includes its sibling `.sp` BSIM4 card. Verify `schematic.tt` in `report.json`, and distinguish SI `auCdl`'s `auLvs` stop view from a standalone `auLvs` backend. Provide `manual/symbol/<dev>.md` and SVG alongside devices (refresh `mini` symbols with `python3 -m tools.illustrate_symbols`).

## Technology Development

Supply `[gds_layer, datatype]` in `technology.display` for each new layer. Run `python3 -m sdk display mini` to inspect `preview.svg` and `display.json`, ensuring `drawing`, `pin`, and adjacent metals remain visually distinct. For standalone experiments without an external DRF, run `python3 sdk/display.py --name demo --layers OD PO CT M1 M1/pin V1 M2`. Keep `techDisplays` and `display.drf` synchronized when changing themes, and never commit scratch output folders.

Check grid, routes, and vias with `python3 -m sdk query tech mini`, and OA/GDS mappings with `query layer`. Add new layers to `technology.display` simultaneously, keep existing OA layer numbers intact, and verify GDS pair uniqueness. Reuse width, cut spacing, and metal enclosure rules per `README.md`. Verify standard vias, display packets, and Stream round-trip with `test`, inspecting the `gds` entry in `report.json`; any layer with zero count needs test geometry before claiming round-trip coverage.

## Submitting Manual Assets with Modules

Follow `docs/pdk-manual.md`. Update prose under `pdks/<pdk>/manual/` alongside code changes: new devices require `model`, `pcell`, and `lvs` prose plus PCell (and symbol) SVGs; each DRC rule requires dedicated prose and a matching SVG; new corners and layers require descriptions. Re-check figures and examples whenever parameters change. Existing `mini` illustrations can be refreshed with `tools/illustrate_mini.py` from a matching passing OA run; inspect dimension lines, layers, and pass/fail examples carefully.

Run `python3 -m sdk doc mini --check --json` and fix every reported issue without bypassing via placeholders. Once regression passes, assemble with `python3 -m sdk doc mini` (or `--pdf`) and inspect images and links in `PDK.md`. Document assembly requires no simulation.

## vlink Hardware Acceptance

Before development, run `python3 -m sdk audit mini --missing` and `coverage mini --device mom --json` (substituting target PDK/device) to check specs, docs, and evidence. New devices must update `consistency.definitions`, static checks, and `gate.expected_rectangles`. After edits, run `consistency` and `coverage --drc`. Stale evidence must be re-verified; `untested` is never a pass.

Update `expected_pins` and 3-stage OA readback when adding terminals. For electrical characterization, read `docs/characterization.md` and run `python3 -m sdk characterize mini`. For cross-library design checks, see `sdk/mirror.py` and `docs/connectivity.md` (multi-finger MOSFETs, physical `PTAP` contacts, connectivity negative controls, and pre/post extraction).

See `docs/distribution.md` for `mini` source packaging and rebuild rules. Any new file or request edit requires provenance/license review before updating `provenance.json` and `POLICY_HASH`. Other nodes never inherit `mini`'s ZIP whitelist. Never bundle third-party libraries, private data, or local logs into source archives.

For the full Virtuoso gate, read `docs/vlink-acceptance.md` and run `tools/accept-pdk.sh <pdk>`. It runs unit tests, document preflight, and full hardware regression. Verify the exit code, `vlink.instances`, `schematic_exports`, `gds`, and native results in `report.json`, confirming `ACCEPTED` matches the current run. Never substitute an older `ACCEPTED` or batch `test` for a failed gate. Never send build/acceptance scripts into a user's active Virtuoso session. New devices must include modified-parameter cases and test circuits.

## Bundled QA Suite

Whenever devices, rules, layers, corners, or delivered files change, update case expansion, inputs, and evidence checks in `sdk/qa.py`. Derive required coverage from the spec; missing evidence, stale cases, or unregistered files must fail. `deliver` generates `qa/` uniformly with `cases.csv`, `run.py`, models, and SKILL inputs. Review origins before registering new published files. Use `qa <pdk> --list` to inspect scope, `qa <pdk> --run` for the full gate, and `qa <pdk> --missing` to verify the current revision. Always report tool, size, and temperature bounds; keep test libraries, logs, and pass records in local state directories.

## Verification and Delivery

Run `python3 -m unittest discover -s tests -v`, then `python3 -m sdk check <pdk>` and `python3 -m sdk test <pdk>`. Use `build` to inspect generated files standalone. Review `report.json`, `oa.log`, readback shapes, and simulation logs in the printed run directory. When tools or licenses are absent, explicitly list skipped items and never equate `check` with full verification.

Verify both new requirements and non-regression of existing baselines. Fix root causes in configs or SDK rather than relaxing thresholds, keeping diagnostics intact. Report edited request files, passing revision paths, coverage, key measurements, and unverified boundaries. Update the SDK and this skill only when new capabilities are actually used.

## Calibre Rule Delivery

Maintain SVRF generation in `sdk/calibre.py`, exporting `Calibre/drc`, `Calibre/lvs` (with `devices.cdl`), and `Calibre/rcx` per node. Inspect output with `python3 -m sdk calibre mini --top inv_svt`. Keep delivery trees, gate probes, documentation, and provenance synchronized whenever layers, devices, or rules change. Verify Calibre results via the full `gate`, or replay against an existing run directory with `sdk calibre mini --verify "$RUN"`, checking DRC bounds, physical-bulk LVS positive/negative controls (including missing substrate tap), xRC physical bulk DC paths, and metal/via RC deltas. Clearly document native port labels, physical bulk ties, extraction model scope, and missing signoff features.
