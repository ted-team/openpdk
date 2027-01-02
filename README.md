# OpenPDK · Process Libraries and PDK Development SDK

[Using the PDKs](docs/using-pdk.md) · [Developing a PDK with the SDK](docs/developing-pdk.md) · [mini Rebuild Guide](pdks/mini/README.md) · [mini Design Manual](pdks/mini/PDK.md) · [Planar CMOS Benchmarks](docs/planar-benchmarks.md) · [Developer Skill](skills/openpdk-dev/SKILL.md)

OpenPDK is a toolchain (`sdk/`) and bundled library collection (`pdks/`) for **building, verifying, and delivering synthetic planar CMOS PDKs**. The project supports:

1. **Using the bundled PDKs out of the box**: Provides the MIT-licensed educational example `mini` and six MIT-licensed synthetic nodes (`mock180` / `mock130` / `mock90` / `mock65` / `mock40` / `mock28`). Each PDK directory ships a **Cadence OA kit (`oa/`)**, a **TED TPDK kit (`ted/`, generated directly by the SDK to bypass lengthy TED process adaptation while preserving full hardware verification)**, and an **Empyrean Aether ePDK kit (`epdk/`, converted from `oa/` via `tools/oa2epdk.py` / `sdk epdk` with compiled Aether OA/PCM/CDF views, Tcl callbacks, Spectre/HSPICE ALPS models, and Argus DRC/LVS decks)**. Out-of-the-box deliverables include OA/ePDK device libraries, PCell/CDF/Symbol sources, BSIM4 4.8.1 Spectre & HSPICE models, Calibre & Argus DRC/LVS/xRC decks, TED TPDK artifacts, single-source Markdown/Web/PDF manuals, and bundled QA suites.
2. **Developing custom PDKs with the SDK**: Ordered JSON requests drive automated generation of technology files, DRF, PCells, schematic symbols, stop views, Spectre models, Calibre SVRF decks, TED TPDKs (`sdk ted`), Empyrean Aether ePDKs (`sdk epdk` / `tools/oa2epdk.py`), bundled QA suites, and single-source `PDK.md`/`PDK.pdf`/Web manuals, backed by offline consistency checks and full Virtuoso / TED / Empyrean / Spectre / Calibre / vlink acceptance gates.

## Repository Structure and Bundled PDKs

```text
openpdk/
├── sdk/        # OpenPDK SDK core (Python 3.9+ stdlib; CLI: python3 -m sdk) + standard cell & RTL-to-GDS SDK (sdk/stdcell/)
├── pdks/       # Bundled PDKs: mini (MIT) and mock180/130/90/65/40/28 (MIT)
├── stdcells/   # Rule-derived 54-cell BWP12T standard cell libraries + 3-corner K-lib & SERV RV32I QA for all 7 PDKs
├── tests/      # Unit test suite (python3 -m unittest discover -s tests -v)
├── tools/      # Acceptance gate entrypoint (accept-pdk.sh), OA->ePDK converter (oa2epdk.py), and mini illustration scripts
├── docs/       # Usage, development, manual spec, characterization, connectivity, gate, distribution, and benchmark docs
└── skills/     # Agent development skill guide (openpdk-dev)
```

| PDK | Supply | Min Gate Length (`PO.W`) | Layers / Metals / Devices / Corners / DRC | Bundled QA | Delivery Format | Documentation |
| --- | ---: | ---: | --- | ---: | --- | --- |
| `mini` | 1.2 V | 0.18 µm | 17 / 4M / 8 / 5 (+MC) / 44 | 557 cases | `oa/` + `ted/` + `epdk/` (MIT, source ZIP supported) | [Guide](pdks/mini/README.md) · [MD Manual](pdks/mini/PDK.md) · [PDF Manual](pdks/mini/PDK.pdf) |
| `mock180` | 1.8 V | 0.18 µm | 17 / 4M / 8 / 5 (+MC) / 44 | 556 cases | `oa/` + `ted/` + `epdk/` (MIT) | [Notes](pdks/mock180/README.md) · [MD Manual](pdks/mock180/PDK.md) · [PDF Manual](pdks/mock180/PDK.pdf) |
| `mock130` | 1.2 V | 0.13 µm | 17 / 4M / 8 / 5 (+MC) / 44 | 556 cases | `oa/` + `ted/` + `epdk/` (MIT) | [Notes](pdks/mock130/README.md) · [MD Manual](pdks/mock130/PDK.md) · [PDF Manual](pdks/mock130/PDK.pdf) |
| `mock90` | 1.2 V | 0.09 µm | 17 / 4M / 8 / 5 (+MC) / 44 | 556 cases | `oa/` + `ted/` + `epdk/` (MIT) | [Notes](pdks/mock90/README.md) · [MD Manual](pdks/mock90/PDK.md) · [PDF Manual](pdks/mock90/PDK.pdf) |
| `mock65` | 1.2 V | 0.06 µm | 17 / 4M / 8 / 5 (+MC) / 44 | 556 cases | `oa/` + `ted/` + `epdk/` (MIT) | [Notes](pdks/mock65/README.md) · [MD Manual](pdks/mock65/PDK.md) · [PDF Manual](pdks/mock65/PDK.pdf) |
| `mock40` | 1.1 V | 0.04 µm | 20 / 4M / 10 (incl. `pnp`/`npn`) / 5 (+MC) / 50 | 677 cases | `oa/` + `ted/` + `epdk/` (MIT) | [Notes](pdks/mock40/README.md) · [MD Manual](pdks/mock40/PDK.md) · [PDF Manual](pdks/mock40/PDK.pdf) |
| `mock28` | 0.9 V | 0.028 µm | 17 / 4M / 8 / 5 (+MC) / 44 | 556 cases | `oa/` + `ted/` + `epdk/` (MIT) | [Notes](pdks/mock28/README.md) · [MD Manual](pdks/mock28/PDK.md) · [PDF Manual](pdks/mock28/PDK.pdf) |

> None of the `mock*` synthetic libraries are included in `mini`'s MIT source distribution ZIP. See [Planar CMOS Benchmarks](docs/planar-benchmarks.md) and [mock180 Notes](pdks/mock180/README.md) for benchmark comparisons.

---

## 1. Using the Bundled PDKs

For the complete tutorial (Virtuoso setup, device parameter units, Spectre simulation, Calibre rules, bundled QA, and OTA/ring-oscillator examples), see **[Using the PDKs](docs/using-pdk.md)**.

### 1.1 Use Directly in Virtuoso / Empyrean Aether / TED or Export a Standalone Runtime Kit

In a separate Virtuoso workspace `cds.lib`, `INCLUDE` the absolute path to the target PDK's `oa/cds.lib` (shown with `mini`; replace `mini` with `mock180`, etc. for other nodes). Opening the library causes `oa/mini/libInit.il` to automatically load the sibling `oa/display.drf` and interactive callbacks `oa/skill/callbacks.il`:

```text
INCLUDE /path/to/openpdk/pdks/mini/oa/cds.lib
```

In a separate Empyrean Aether workspace `lib.defs`, `INCLUDE` the target PDK's `epdk/lib.defs` (opening the library runs `epdk/mini/emyLibInit.tcl`, loading `tcl/callbacks.tcl`, Spectre/HSPICE ALPS model files, and bundled `.pcpcell_mini.zip` PCM PCells):

```text
INCLUDE /path/to/openpdk/pdks/mini/epdk/lib.defs
```

You can also inspect [OA PCells](pdks/mini/oa/skill/pcell/), [CDF](pdks/mini/oa/skill/cdf/), [Symbols](pdks/mini/oa/skill/symbol/), [Models](pdks/mini/oa/models/), [Calibre Rules](pdks/mini/oa/Calibre/), [TED TPDK](pdks/mini/ted/), and [Empyrean Aether ePDK](pdks/mini/epdk/) directly:

```bash
python3 -m sdk ted mini --check       # EDA-free offline verification of ted/ inventory and tpdk.json SHA-256 digest
python3 -m sdk ted mini --verify      # Live TED runtime verification (single MOS, inverters, LVT, OA PCell OTA5, Spectre)
python3 -m sdk epdk mini --check      # EDA-free offline verification of epdk/ inventory and epdk.json SHA-256 digest
python3 -m sdk epdk mini --verify     # Live Empyrean Aether/PCM/gdsOut/emy2netlist/ALPS/Argus verification
python3 tools/oa2epdk.py --all        # Convert all bundled OpenPDK oa/ kits into epdk/ (add --verify for live Empyrean checks)
python3 -m sdk deliver mini --oa      # Export standalone oa/ + ted/ + epdk/ + qa/ delivery tree, compile OA, and reopen-verify (omit --oa for text sources only)
python3 -m sdk reproduce mini         # Python 3.9+ only: unpack from pdk.json offline and byte-compare oa/, ted/, epdk/, qa/, and manual
python3 -m sdk reproduce mini --oa    # Also compile and verify the OA library in an isolated directory with Virtuoso
python3 -m sdk paths mini             # Show local run, build, and acceptance state directory (~/.ted/openpdk/<workspace-id>/mini)
```

### 1.2 Run Bundled QA and End-to-End Circuit Examples

Every bundled PDK ships a [qa/](pdks/mini/qa/README.md) acceptance suite. For `mini`, 17 layers, 4 routing metals, 8 devices, 5 process corners (`tt`/`ff`/`ss`/`sf`/`fs`), BSIM4/resistor noise, Monte Carlo process & Pelgrom mismatch, 44 DRC rules, the TED TPDK, and the Empyrean ePDK (`Aether`/`ALPS`/`Argus`/`RCExplorer`) expand into 16 modules and 557 checks (`mock*` nodes have 556 checks, omitting the `mini`-only MIT source ZIP check):

```bash
python3 pdks/mini/qa/run.py --list      # EDA-free: list the full test plan
python3 pdks/mini/qa/run.py --empyrean  # Run standalone Empyrean QA (Aether / ALPS / Argus / RCE + post-layout ALPS)
python3 pdks/mini/qa/epdk/verify.py     # Direct Empyrean QA runner for the local PDK
python3 pdks/mini/qa/run.py             # Run the full acceptance gate and check all results
python3 -m sdk qa mini --empyrean       # Same Empyrean QA via SDK CLI
python3 -m sdk qa mini --missing        # Strictly check current-revision acceptance records; exits non-zero if missing or stale
python3 -m sdk qa mini --json           # Output per-case results as JSON
```

For a relocated standalone delivery tree, point `--sdk` to a matching OpenPDK SDK root: `python3 qa/run.py --sdk /path/to/openpdk`.

Two end-to-end circuit benchmarks are included for `mini` and all `mock*` nodes (all MOSFETs use BSIM4 4.8.1 Level 54):
- **Five-stage CMOS ring oscillator** ([mini/qa/e2e/ring5](pdks/mini/qa/e2e/ring5/README.md)): Checks frequency, per-stage delay, duty cycle, period stability, and rail swing across all three corners and 5 fF / 20 fF per-stage loads (`python3 pdks/mini/qa/e2e/ring5/verify.py`). The layout uses a continuous shared-diffusion five-stage inverter array with top `NTAP` (`VDD`) and bottom `PTAP` (`VSS`) physical substrate tap rails (TED-generated by default; falls back to an equivalent Virtuoso OA generator when `ted/` is absent).
- **Five-transistor single-stage OTA** ([mini/qa/e2e/ota5t](pdks/mini/qa/e2e/ota5t/README.md)): Builds the `ota5` schematic and analog layout in an isolated `<pdk>_ota` library (shared-diffusion ABBA current mirror, outer dummies, 2D common-centroid differential pair, compact four-sided closed standard M1 guardrings, and 100% double vias; `--backend auto` prefers TED and falls back to an equivalent Virtuoso OA generator when `ted/` is absent or `--backend oa` is set). Verifies all 44 Calibre DRC rules, `VIRTUAL CONNECT`-free LVS, `Vtie`-free physical-bulk xRC, three-corner pre/post-layout simulation, and 5 fault/sensitivity controls: `python3 pdks/mini/qa/e2e/ota5t/verify.py` (optionally with `--backend ted`, `--backend oa`, or `--saved`).
- **Standard Cell Libraries & Full Digital RTL-to-GDS Flow** ([stdcells/README.md](stdcells/README.md)): Every bundled PDK (`mini` through `mock28`) ships a verified 54-cell BWP12T standard cell library under `stdcells/<pdk>/` (GDS, LEF/Tech-LEF, CDL, SDF-ready Verilog, ICC2 `.tf`, StarRC `.itf`/`.tluplus`, 3-corner Spectre K-Lib `.lib`/`.db`, and ICC2 `.ndm`) plus per-PDK DC/ICC2/PT Tcl scripts, SDC constraints, and a standalone runner (`stdcells/<pdk>/qa/run_qa.py`) that passes 7-stage `olofk/serv` RV32I+Zicsr RTL-to-GDS and full-chip unmodified Calibre DRC (`0/44`) & LVS (`CORRECT`). Common synthesis, characterization, and flow modules live in [sdk/stdcell/](sdk/stdcell/).

### 1.3 Layered Help and Read-Only Querying

Drill down from the top-level summary into modules and specific items (`help query model` is equivalent to `query model -h`). Queries are strictly read-only and case-insensitive, exiting `0` on match, `1` on no match, and `2` on argument or configuration errors. Pass `--verified` to query the most recently passed archived revision:

```bash
python3 -m sdk help
python3 -m sdk help query
python3 -m sdk query all mini capacitor
python3 -m sdk query symbol mini mom --exact --verified
python3 -m sdk query pcell mini mom --exact --json
python3 -m sdk query model mini pch_lvt --corner ff --json
python3 -m sdk query drc mini M1.ENC.CT --exact
python3 -m sdk query lvs mini mom --verified
python3 -m sdk query corner mini
python3 -m sdk query layer mini M2 --exact --json
python3 -m sdk query tech mini VIA12 --exact --verified
```

---

## 2. Developing a PDK with the SDK

For the full workflow, JSON schema constraints, module architecture, and extension checklist, read **[Developing a PDK with the SDK](docs/developing-pdk.md)**.

### 2.1 Incremental Development Quickstart

Start a new process from the two-transistor SVT baseline via `init`, add modules with monotonically increasing numeric prefixes via `add` (or built-in `ensure`), maintain prose and SVG diagrams under `manual/`, then run offline checks, hardware acceptance gates, and standalone delivery export:

```bash
# 1) Initialize baseline (pdks/demo/requests/00-base.json and starter manual assets)
python3 -m sdk init demo

# 2) Import custom requests in order (resistors, rules, corners, technology, schematic) or add built-in MOM
python3 -m sdk add demo /path/to/10-rpoly.json
python3 -m sdk ensure demo mom
python3 -m sdk add demo /path/to/30-tech.json
python3 -m sdk add demo /path/to/40-schematic.json

# 3) Fill manual/ prose & SVGs, then audit and assemble PDK.md
python3 -m sdk doc demo --check --json
python3 -m sdk doc demo

# 4) Offline validation, preview, and static health checks (no EDA required)
python3 -m sdk check demo
python3 -m sdk build demo
python3 -m sdk consistency demo --missing
python3 -m sdk audit demo --missing

# 5) Hardware characterization, regression, acceptance gate, and standalone delivery (requires local EDA / vlink / Calibre)
python3 -m sdk characterize demo
python3 -m sdk test demo            # Batch regression; updates verified/LATEST
tools/accept-pdk.sh demo            # Full gate (equivalent to python3 -m sdk gate demo); updates verified/ACCEPTED
python3 -m sdk deliver demo --oa    # Export a relocatable standalone OA runtime library
```

To inspect `mini`'s individual request files locally as a reference, run `python3 -m sdk reproduce mini` and examine the `requests/` directory inside the `PASS` output path.

### 2.2 Auditing Completeness, Consistency, and Coverage

```bash
python3 -m sdk audit mini --missing
python3 -m sdk consistency mini
python3 -m sdk coverage mini --device mom --json
python3 -m sdk coverage mini --drc
python3 -m sdk coverage mini --gate
```

All three commands regenerate from the current configuration in a temporary directory without launching EDA tools or modifying verified snapshots:
- `audit`: Aggregates static contracts, manual prose/SVGs, hardware acceptance evidence, and explicit capability gaps (`gap`).
- `consistency`: Statically cross-checks device declarations against generated SKILL, technology files, CDF/views, and per-corner models.
- `coverage`: Filters the same audit dataset by device, DRC rules, or hardware gate evidence.

`--json` output includes `devices`, `rows` (`scope`, `check`, `status`, `detail`, `category`), and `summary` (computed before applying `--missing`). Exit code is `1` if any `fail` exists and `2` on argument or configuration errors. Hardware evidence is credited only when `ACCEPTED` matches the exact current input digest; unexecuted, batch `test`, or stale records are reported as `untested`.

### 2.3 vlink Hardware Acceptance Gate

```bash
tools/accept-pdk.sh mini
state=$(python3 -m sdk paths mini)
cat "$state/verified/$(cat "$state/verified/ACCEPTED")/report.json"
```

See [Virtuoso Acceptance Gate](docs/vlink-acceptance.md) and [gate.py](sdk/gate.py). The gate covers all unit tests, static and manual preflight checks, source-archive rebuild (`mini`) or local rebuild (`mock*`), isolated OA library reopen, Spectre QA, `ring5` and `ota5t` (`mini` and `mock*`), isolated-session vlink three-stage PCell edit/restore and schematic export, Stream/KLayout round-trip, OCEAN/SI netlisting, Calibre DRC/LVS/xRC, named-instance connectivity graph and cross-library current mirror, and 27 °C device characterization.

### 2.4 Device Characterization, Cross-Library Design, and Source Distribution

```bash
python3 -m sdk characterize mini
state=$(python3 -m sdk paths mini)
python3 -m sdk package mini "$state/mini-source.zip"
python3 -m sdk install "$state/mini-source.zip" "$state/clean-mini"
```

- **Device characterization** ([docs/characterization.md](docs/characterization.md)): Runs Spectre sweeps across all corners at 27 °C; checks BSIM4 MOS monotonicity, centered-difference `gm`/`gds` derivatives, and `Ion` regression anchors, plus analytical resistor and MOM formulas, emitting CSV, SVG, and JSON.
- **Cross-library current mirror and connectivity graph** ([sdk/mirror.py](sdk/mirror.py) · [docs/connectivity.md](docs/connectivity.md)): Instantiates `mirror12` in a separate `<pdk>_design` OA library, running SI export, DRC, named-instance connectivity LVS, segmented RC extraction, open/short/wrong-bulk fault injection, and per-corner DC sweeps.
- **MIT source distribution** ([docs/distribution.md](docs/distribution.md)): The SDK, all seven bundled PDKs, and original documentation are licensed under the [MIT License](LICENSE). Retain copyright and license notices when copying or redistributing. `mini` additionally supports reproducible standalone source ZIP packaging and installation.

---

## 3. Core Modules

### Schematic Module

When `schematic: {"enabled": true}` is active (requires `cds_root`, Cadence `basic`, `ocean`, `si`, `spectre`):
- [sdk/schematic.py](sdk/schematic.py) generates OA pins, symbol shapes, instance/parameter labels, unified CDF and interactive callbacks (`skill/callbacks.il`: `opdkMosCB`/`opdkResCB`/`opdkMomCB`, supporting total-width/finger-width/finger-count coupling, grid snapping, and lower-bound clamping, Layout XL ready), `spectre`/`auCdl`/`auLvs` stop views, and matching test-circuit schematics. MOS and resistor devices use unit-suffixed strings consistently across schematic CDF and layout PCells (e.g., `"1u"`, `"0.2u"`; PCells remain backward-compatible with numeric µm floats). MOM supports `l`, `m`, `botLayer`, `topLayer`, and auto-synced `nlayer`.
- [sdk/netlist.py](sdk/netlist.py) cross-checks OA instance connectivity, CDF `termOrder`, and three exported netlists (OCEAN `.scs`, plus SI `auCdl` engine exports using `auCdl` and `auLvs` stop views to `.cdl` and `.lvs`). A separate `auLvs` netlister backend is not required locally.
- After updating `mini` symbols, run `python3 -m tools.illustrate_symbols` to refresh symbol SVGs.

### Technology Module and Standalone Display Resources

When `technology` is enabled, `build` emits `tech.tf`, `layermap`, and `display.drf` (renamed to `techfile` and `mapfile` upon `deliver`). `test`/`gate` compiles OA `tech.db`, instantiates all 7 standard vias (`M1_OD`/`M1_PO`/`M1_NW`/`M1_SUB` and `VIA12`/`VIA23`/`VIA34`), registers `NTAP_RING`/`PTAP_RING` guardring MPP templates, and verifies per-layer GDS round-trip equivalence via `strmout`, `strmin`, and KLayout Python (tested on 0.30.2).

- `technology.display` stores `[gds_layer, datatype]` per layer (legacy `[gds_layer, datatype, "#rrggbb", fill]` still accepted). OA layer numbers follow `layers` order. `mapfile` automatically maps `pin` (datatype 1) and `label` (datatype 2) for `PO` and all routing metals (`M1`–`M4`). Every GDS `(layer, datatype)` pair must be unique.
- `technology.dbu` and `grid_um` define the manufacturing grid; `routes` declares preferred routing directions and spacings bottom-up, referencing `<layer>.W` for minimum width; `vias` references `<cut>.W`, `<cut>.S`, and lower/upper metal enclosure rules.

#### Standalone Display Resource Generation

[sdk/display.py](sdk/display.py) depends solely on the Python standard library and can be copied standalone into any empty directory without a DRF or EDA installation:

```bash
python3 sdk/display.py --name demo --layers NW OD PO CT M1 M1/pin V1 M2
python3 sdk/display.py --name demo --layermap pdks/mini/oa/mapfile --theme light
python3 -m sdk display mini
python3 -m sdk help display
```

Outputs `display.drf`, `techDisplays.tf`, `preview.svg` (see [mini display legend](pdks/mini/manual/display.svg)), and `display.json`. Defaults to a dark theme; switch with `--theme light` and override individual entries with `--overrides styles.json`. Supported `fill` patterns: `hatch`, `backhatch`, `grain`, `checker`, `solid`, `outline`, `horizontal`, `vertical`, `stripe`, `reverse`, `dots`, `cross`. Supported `line` styles: `solid`, `bold`, `dash`.

### Calibre SVRF Rule Generation

[sdk/calibre.py](sdk/calibre.py) generates [DRC](pdks/mini/oa/Calibre/drc/mini.drc), [LVS](pdks/mini/oa/Calibre/lvs/mini.lvs) (with `devices.cdl`), and [xRC](pdks/mini/oa/Calibre/rcx/mini.pex) offline:

```bash
python3 -m sdk help calibre
python3 -m sdk calibre mini --top inv_svt
python3 -m sdk calibre mini --kind drc --top stream_check
python3 -m sdk calibre mini --verify "$RUN"   # Re-verify an existing test/gate run directory in a fresh folder
```

Generated decks expect `layout.gds` and `source.cdl`. See [Top-cell, port, and bulk conventions](pdks/mini/README.md#calibre-rules) and [Standalone Calibre Verification](docs/vlink-acceptance.md#standalone-calibre-verification) before running.

### Single-Source PDK Manuals (Markdown · Interactive Web · PDF) and E2E Captures

[Manual Format Spec](docs/pdk-manual.md) · [Read mini MD Manual](pdks/mini/PDK.md) · [Read mini PDF Manual](pdks/mini/PDK.pdf)

Markdown (`PDK.md`), the local interactive web portal (`sdk serve`), and printable vector PDF (`PDK.pdf`) are all rendered from the single canonical document model `document()` in [sdk/manual.py](sdk/manual.py) and [sdk/portal.py](sdk/portal.py), guaranteeing exact alignment across layers, models, devices, 44 DRC rules, LVS/PEX docs, and measured E2E screenshots:

```bash
python3 -m sdk serve mini               # Launch local web portal and open browser (search, DRC filters, corner compare, device calculator, lightbox zoom, /PDK.pdf)
python3 -m sdk serve mini --port 8080 --no-browser
python3 -m sdk doc mini --check         # Audit all prose, SVGs, and E2E PNG captures
python3 -m sdk doc mini --pdf           # Generate single-source PDK.md and PDK.pdf (via headless Chromium)
python3 -m sdk doc mini --html out.html # Export standalone single-source interactive HTML
python3 -m sdk capture mini             # Re-capture the 6 real OTA5 & Ring5 screenshots using Virtuoso/TED & Spectre (--backend auto|ted|oa)
```

Incremental PDKs maintain per-item Markdown and SVGs under `manual/`; compact examples (`mini` and `mock*`) embed authored prose inside `<!-- pdk:... -->` markers in `PDK.md` and store real Virtuoso schematic/layout and Spectre waveform captures under `manual/e2e/`. Refresh `mini` PCell/DRC/display figures with `python3 -m tools.illustrate_mini <passing-run-dir>` and symbol figures with `python3 -m tools.illustrate_symbols`.

### MOM Interdigitated Capacitor Parameter Conventions

Supports single-layer and multi-layer stacked (`M1`–`M4` contiguous subsets) interdigitated MOM capacitors, automatically inserting `V1`/`V2`/`V3` bus via arrays between adjacent stacked metals (finger width, lateral spacing, and finger-tip-to-bus clearance scale automatically from process metal rules; `0.4 µm` for `mini`):

| Parameter | Definition | Default | Range |
| --- | --- | --- | --- |
| `l` | Physical finger length from inner bus edge to finger tip (µm) | `4` | `> mom_fw` |
| `m` | Total finger count across terminals A and B | `4` | Integer, `>= 2` |
| `botLayer` / `topLayer` | Bottom and top metal layer indices (1–4) | `2` / `2` | `1 <= botLayer <= topLayer <= 4` |
| `nlayer` | Number of stacked metal layers (auto-synced by `opdkMomCB`) | `1` | `topLayer - botLayer + 1` |

SPICE/Spectre netlist instantiation looks like `X1 (a b) mom l_um=4 nfinger=4 nlayer=3` (OA `m` maps to `nfinger`). Capacitance formula: `C(fF) = nlayer * (nfinger - 1) * (l_um - mom_fw) * edge_ff_um`, shared across all corners.

### Request Modules and Artifact Archiving

| Module | Definition and Units | Automated Checks |
| --- | --- | --- |
| `mos` | `svt`/`lvt`/`hvt` generate multi-finger, multi-contact n/p pairs (auto-arrayed S/D `CT` and `NP`/`PP`/`NW`); `vto` is absolute threshold magnitude (V) | OA shape recognition (polarity/Vt/multi-finger merge), physical `PTAP`/`NTAP` checks, missing-tap/wrong-width/deleted-marker negative controls, rise/fall propagation delay |
| `resistors` | Dedicated marker layer, `sheet` resistance (Ω/□), multi-contact poly bar resistor (`RES` and `CT` satisfy `RES.S.CT`) | Two aspect ratios verified geometrically and at 1 V DC across all corners |
| `capacitors` | Requires `M2`, MOM marker layer, and `edge_ff_um` (fF/µm); single- and multi-layer stacks | 5 single-layer + 3-layer `M1`–`M3` geometry checks, missing-finger negative control, 1 MHz AC capacitance |
| `rules` | 7 operators: `width`, `exact_width`, `spacing`, `spacing2`, `enclosure`, `extension`, `disjoint` | Below/equal/above boundary probes (including two-sided `exact_width` and overlapping `disjoint`) plus full-layout 44-rule Calibre DRC |
| `corners` | BSIM4 4.8.1 N/P parameters, Spectre `ion_uA` regression anchors, `vdd`, `dv`, `cg_p`, `r` | Full-corner characterization and simulation; enforces FF/TT/SS and LVT/SVT/HVT delay ordering when present |

Core extension points: [sdk/spec.py](sdk/spec.py) (validation), [sdk/geom.py](sdk/geom.py) (rule-driven geometry single source of truth), [sdk/build.py](sdk/build.py) (PCells/layouts/models), [sdk/rules.py](sdk/rules.py) (7-operator rule engine), [sdk/fixture.py](sdk/fixture.py) (extraction & simulation), and [sdk/regress.py](sdk/regress.py) (regression matrix). See [Extending SDK Capabilities](docs/developing-pdk.md#6-extending-sdk-capabilities).

All runtime artifacts live under `~/.ted/openpdk/<workspace-hash>/<pdk>/`: `builds/` holds previews, `runs/` holds per-run directories (`cds.lib`, OA libraries, logs, and `report.json`, where `pre_ps`/`post_ps` are falling delays and `rise_*` are rising delays), and `verified/` archives passing snapshots keyed by SHA-256 of inputs and SDK source (`generated/manifest.json`, `sdk/`, `report.json`, and evidence). Failed runs never advance `LATEST` or `ACCEPTED`.

---

## Documentation Index

| Document | Contents |
| --- | --- |
| [docs/using-pdk.md](docs/using-pdk.md) | Guide to integrating, simulating, Calibre-verifying, QA-testing, and running E2E examples with all bundled PDKs |
| [docs/developing-pdk.md](docs/developing-pdk.md) | Developing a PDK from scratch with the SDK, schema reference, CLI cheat sheet, and code extension guide |
| [docs/pdk-manual.md](docs/pdk-manual.md) | PDK manual format specification v1, chapter responsibilities, and SVG validation rules |
| [docs/vlink-acceptance.md](docs/vlink-acceptance.md) | Virtuoso / vlink / Calibre hardware acceptance gate reference and troubleshooting |
| [docs/characterization.md](docs/characterization.md) | 27 °C BSIM4 and passive Spectre curve characterization and pass criteria |
| [docs/connectivity.md](docs/connectivity.md) | Named-instance connectivity LVS and segmented M1/V1/M2 RC extraction |
| [docs/distribution.md](docs/distribution.md) | `mini` MIT source distribution, verified installation, and review rules |
| [docs/planar-benchmarks.md](docs/planar-benchmarks.md) | Circuit-level benchmark errors for the 130 / 90 / 65 / 40 / 28 nm simplified processes |

## Scope and Disclaimer

All process parameters, BSIM4 4.8.1 model cards, and geometric rules are synthetic and intended solely for teaching, flow demonstration, and toolchain regression; none are calibrated to silicon foundry data. xRC uses synthetic four-layer metal sheet resistances, screened area capacitance to ground, lateral and interlayer coupling (use `-rcc` for both PDB and FMT), and three-level via resistances. See [coupling and MOM extraction](docs/using-pdk.md#metal-coupling) for model limits. Device mismatch, noise, temperature sweeps, Monte Carlo statistics, RF parasitics, electromigration, and arbitrary-geometry signoff are not modeled. **Artifacts from this project must not be used for tapeout signoff.**
