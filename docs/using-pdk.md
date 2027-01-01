# Using the Bundled PDKs

This guide explains how to use OpenPDK's bundled process libraries for circuit design, simulation, and physical verification, covering the MIT-licensed educational PDK `mini` and the six MIT-licensed synthetic nodes `mock180`, `mock130`, `mock90`, `mock65`, `mock40`, and `mock28`.

Run all SDK commands from the repository root (the directory containing both `sdk/` and `pdks/`).

## 1. Bundled PDKs Overview

Under `pdks/`, this repository ships 7 synthetic planar CMOS PDKs based on BSIM4 4.8.1 (SPICE Level 54). Every library provides 17 physical and marker layers (including `NP`/`PP` implants and 4 routing metals `M1`–`M4` + `V1`–`V3`), 8 device types, 5 process corners (`tt`, `ff`, `ss`, `sf`, `fs`), BSIM4 1/f + thermal and resistor Johnson noise, Monte Carlo process & Pelgrom mismatch models (`mc.scs` / `section=mc`), 44 node-scaled DRC rules, 7 standard vias (`M1_OD`/`M1_PO`/`M1_NW`/`M1_SUB`/`VIA12`/`VIA23`/`VIA34`), guardring MPP templates (`NTAP_RING`/`PTAP_RING`), interactive CDF callbacks, and `VIRTUAL CONNECT`-free physical-substrate LVS/xRC, with pre-compiled OA views in the local workspace.

| PDK | Supply | Min Gate Length (`PO.W`) | Ring L | Mfg Grid | Layers / Devices / Corners / DRC | Bundled QA | Delivery & License | Entry Docs |
| --- | ---: | ---: | ---: | ---: | --- | ---: | --- | --- |
| `mini` | 1.2 V | 0.18 µm | 0.20 µm | 0.005 µm | 17 / 8 / 5 (+MC) / 44 | 569 cases | `oa/` + `ted/` + `epdk/`, MIT, source ZIP supported | [Guide](../pdks/mini/README.md) · [MD](../pdks/mini/PDK.md) · [PDF](../pdks/mini/PDK.pdf) |
| `mock180` | 1.8 V | 0.18 µm | 0.20 µm | 0.005 µm | 17 / 8 / 5 (+MC) / 44 | 568 cases | `oa/` + `ted/` + `epdk/`, MIT | [Notes](../pdks/mock180/README.md) · [MD](../pdks/mock180/PDK.md) · [PDF](../pdks/mock180/PDK.pdf) |
| `mock130` | 1.2 V | 0.13 µm | 0.13 µm | 0.005 µm | 17 / 8 / 5 (+MC) / 44 | 568 cases | `oa/` + `ted/` + `epdk/`, MIT | [Notes](../pdks/mock130/README.md) · [MD](../pdks/mock130/PDK.md) · [PDF](../pdks/mock130/PDK.pdf) |
| `mock90` | 1.2 V | 0.09 µm | 0.10 µm | 0.005 µm | 17 / 8 / 5 (+MC) / 44 | 568 cases | `oa/` + `ted/` + `epdk/`, MIT | [Notes](../pdks/mock90/README.md) · [MD](../pdks/mock90/PDK.md) · [PDF](../pdks/mock90/PDK.pdf) |
| `mock65` | 1.2 V | 0.06 µm | 0.06 µm | 0.005 µm | 17 / 8 / 5 (+MC) / 44 | 568 cases | `oa/` + `ted/` + `epdk/`, MIT | [Notes](../pdks/mock65/README.md) · [MD](../pdks/mock65/PDK.md) · [PDF](../pdks/mock65/PDK.pdf) |
| `mock40` | 1.1 V | 0.04 µm | 0.04 µm | 0.005 µm | 17 / 8 / 5 (+MC) / 44 | 568 cases | `oa/` + `ted/` + `epdk/`, MIT | [Notes](../pdks/mock40/README.md) · [MD](../pdks/mock40/PDK.md) · [PDF](../pdks/mock40/PDK.pdf) |
| `mock28` | 0.9 V | 0.028 µm | 0.03 µm | 0.001 µm | 17 / 8 / 5 (+MC) / 44 | 568 cases | `oa/` + `ted/` + `epdk/`, MIT | [Notes](../pdks/mock28/README.md) · [MD](../pdks/mock28/PDK.md) · [PDF](../pdks/mock28/PDK.pdf) |

> [!NOTE]
> See [Planar CMOS Benchmarks](planar-benchmarks.md) and [mock180 Performance Benchmarks](../pdks/mock180/README.md#performance-benchmarks) for circuit-level comparisons on `mock*` nodes. `mini` has 1 additional QA item (`delivery/source`) covering MIT source ZIP packaging, installation, and standalone rebuild.

## 2. PDK Directory Layout

Shown with `pdks/mini/` (all `mock*` nodes follow the same layout):

```text
pdks/mini/
├── pdk.json                # Compact PDK definition (ordered module list; determines OA layer numbering)
├── provenance.json         # Origin and license metadata
├── PDK.md                  # Full process design manual (Markdown source with manual/*.svg and manual/e2e/*.png)
├── PDK.pdf                 # Single-source printable A4 vector PDF synchronized with PDK.md and the Web portal
├── manual/                 # Manual SVG diagrams (display, pcell, symbol, drc, qa) and E2E captures (e2e/*.png)
├── oa/                     # Cadence OpenAccess kit (extensible alongside future aether/, westdb/)
│   ├── cds.lib             # Cadence library definition: DEFINE mini ./mini
│   ├── techfile            # OA ASCII techfile (17 layers, display bindings, grid, 4M routing, 7 std vias, guardring MPPs)
│   ├── mapfile             # GDS Stream layer map (includes PO/M1-M4 drawing/pin/label)
│   ├── display.drf         # Virtuoso display resource file (27 display packets)
│   ├── mini/               # OA device library (libInit.il, tech.db, and 8 device cellviews)
│   ├── skill/              # Per-device build sources (build.il, callbacks.il, pcell/, cdf/, symbol/)
│   ├── models/spectre/     # Spectre model wrappers ({tt,ss,ff}.scs with sibling .sp BSIM4 cards)
│   └── Calibre/            # Executable SVRF decks (drc/, lvs/ + devices.cdl, rcx/)
├── ted/                    # TED TPDK kit (generated directly by SDK, skipping slow adaptation, fully runtime-verified)
│   ├── mini.yaml           # Main TED config (${PDKS_FOLDER}/mini/... portable paths referencing ../oa/mini PCells)
│   ├── drc.yaml            # Grid, DBU, tap, and rule metadata
│   ├── drc_name_mapping.yaml / guardring_types.yaml / tpdk.json
│   ├── layers/             # 17 drawing layers + PO/M1-M4 pin/label rule YAMLs
│   ├── cells/ / cell_map/ / mos_bounds/ / mos_fields/ / virtuoso/ / netlist/ / initial/
│   ├── models/             # Multi-corner Spectre toplevel.scs and per-corner cards
│   ├── foundry/            # layermap, display.drf, techfile, and cds.lib
│   └── calibre/            # DRC/LVS/xRC SVRF decks compatible with TED INCLUDE wrappers
└── qa/                     # Bundled acceptance suite (run.py, per-module cases.csv, ring5, ota5t)
```

## 3. Integrating and Using in Virtuoso

### 3.1 Referencing a PDK Directly from the Repository

Create a separate design workspace directory (never work directly inside `pdks/<pdk>/` or load `skill/build.il` into an active design workspace) and add the target PDK's absolute `oa/cds.lib` path to your workspace `cds.lib`:

```text
DEFINE basic /path/to/IC618/tools/dfII/etc/cdslib/basic
INCLUDE /path/to/openpdk/pdks/mini/oa/cds.lib
DEFINE my_design ./my_design
```

After launching `virtuoso`:
- Opening any cell in `mini` (or a `mock*` library) triggers `oa/<pdk>/libInit.il`, automatically loading the sibling `oa/display.drf` and `oa/skill/callbacks.il` (`opdkMosCB`, `opdkResCB`, `opdkMomCB`).
- In layout, use **Create → Via** to place `M1_OD`/`M1_PO`/`M1_NW`/`M1_SUB`/`VIA12`/`VIA23`/`VIA34`, and **Create → Multipart Path** to draw `NTAP_RING`/`PTAP_RING` guardrings.
- Create your own cells inside your design library (e.g., `my_design`) attached to the target PDK technology library.
- Before switching revisions or nodes, close open libraries and ensure no duplicate library definitions exist in `cds.lib`.

### 3.1.1 Direct TED Usage and Live Runtime Verification (`ted/`)

Each PDK's `ted/` directory is generated directly by the SDK in standard TED TPDK format, eliminating manual process adaptation:

```bash
# Regenerate or refresh ted/ directly (no EDA required; completes in milliseconds)
python3 -m sdk ted mini

# Offline integrity audit against canonical SHA-256 digest in tpdk.json
python3 -m sdk ted mini --check

# Full live verification on a TED runtime (PDK resolution, single MOS/inverter/LVT, OA PCell OTA5, host KLayout audit, Spectre transient)
python3 -m sdk ted mini --verify
```

### 3.2 Exporting a Relocatable Standalone Runtime Kit (Recommended Across Workspaces or OA Versions)

To copy a PDK to another location or recompile OA databases for a different Cadence/OA version, run `deliver`:

```bash
# Export text sources only (oa/, ted/, qa/)
python3 -m sdk deliver mini

# Export, compile oa/<pdk> with local Virtuoso, and verify in a fresh reopen session (PCells, CDF, views, display packets)
python3 -m sdk deliver mini --oa
```

The last line printed is the standalone runtime directory under `~/.ted/openpdk/<workspace-id>/<pdk>/delivery/`. Copy the entire directory to your destination and `INCLUDE <relocated-dir>/oa/cds.lib` from your design `cds.lib`. If `ted/` is removed from a delivery tree leaving only `oa/`, E2E examples automatically fall back to the pure Virtuoso OA layout generator.

To verify byte-for-byte consistency between checked-in deliverables/manual and `pdk.json`, run `reproduce`:

```bash
python3 -m sdk reproduce mini       # Python 3.9+ only: byte-compare delivered sources, QA, and PDK.md
python3 -m sdk reproduce mini --oa  # Also compile OA in an isolated directory and check 8 layout + 32 symbol/stop views
```

### 3.3 Device Primitives, Parameter Units, and View Conventions

All 7 bundled nodes provide the following 8 devices, each with `layout`, `symbol`, `spectre`, `auCdl`, and `auLvs` views:

| Device | Category | Schematic / Layout Pins | Schematic CDF Defaults | Layout PCell Params | Netlist Mapping & Notes |
| --- | --- | --- | --- | --- | --- |
| `nch` / `nch_lvt` / `nch_hvt` | Multi-finger, multi-contact NMOS | `D G S B` / `D G S` | `w="1u"`, `wf="1u"`, `l="0.2u"`, `nf="1"`, `m="1"` | `w`, `l`, `nf` (strings; float compatible) | Auto-arrayed S/D `CT` and `NP` implant; bulk tied physically via top-level `M1_SUB`/`PTAP_RING` |
| `pch` / `pch_lvt` / `pch_hvt` | Multi-finger, multi-contact PMOS | `D G S B` / `D G S B` | `w="1u"`, `wf="1u"`, `l="0.2u"`, `nf="1"`, `m="1"` | `w`, `l`, `nf` (strings; float compatible) | Built-in `PP` implant and `NW` well (with `B` pin); well tied physically via top-level `M1_NW`/`NTAP_RING` |
| `rpoly` | Multi-contact poly bar resistor | `A B` / `A B` | `w="1u"`, `l="4u"`, `m="1"` | `w`, `l` (strings; float compatible) | `RES` marker obeys `RES.S.CT` clearance from end `CT` arrays |
| `mom` | Single/multi-layer MOM capacitor | `A B` / `A B` | `l="4"`, `m="4"`, `botLayer="2"`, `topLayer="2"`, `nlayer="1"` | `l`, `m`, `botLayer`, `topLayer` | Auto-populates `V1`–`V3` bus via arrays across stacked layers; netlists to `l_um`, `nfinger`, `nlayer` |

Key usage notes:
- **Unified parameters and CDF callbacks (Layout XL ready)**: Both schematic CDF and layout PCells use unit-suffixed strings (e.g., `"1u"`, `"0.2u"`; PCells remain compatible with µm floats). Editing `w`/`wf`/`l`/`nf`/`m` or `botLayer`/`topLayer` invokes `skill/callbacks.il` for grid snapping, minimum clamping, and width/finger/layer coupling.
- **Automatic multi-contact arrays**: MOS PCells place the maximum centered S/D contact array permitted by finger width `wf = w / nf` and `CT.W`/`CT.S`/`OD.ENC.CT`; `rpoly` arrays end contacts across width `w`.
- **PCell terminal layers and `oa/mapfile` port-label mapping**: Existing `oa/mapfile` layer definitions (`PO pin 2 1`, `PO label 2 2`, `M1`–`M4` `pin`/`label` on datatypes `1`/`2`, `NW drawing 5 0`) remain unchanged; downstream layout tools and test wrappers must place port labels on each PCell's actual physical terminal layer:

| PCell | Terminal | Physical Pin Layer (`drawing`) | Accepted GDS Port/Label Text Layers (`TEXTTYPE 0/1/2`) | Calibre LVS/xRC Attachment & Notes |
| --- | --- | --- | --- | --- |
| `nch` / `nch_lvt` / `nch_hvt` | `D`, `S` | `M1` (`10:0`) | `M1` (`10:0`, `10:1` `pin`, `10:2` `label`) | Directly on `g_M1` (S/D straps over `CT`) |
| `nch` / `nch_lvt` / `nch_hvt` | `G` | `PO` (`2:0`) | `PO` (`2:0`, `2:1` `pin`, `2:2` `label`) | `ATTACH g_PO_text terminal_po` (single-device gate pin directly on poly; circuits may also bring `G` to `M1` via `M1_PO`) |
| `nch` / `nch_lvt` / `nch_hvt` | `B` (`_vss_` / `vss`) | `psub` (no built-in `PTAP`) | **Option 1 (deck bulk text)**: GDS `250:0/1/2` on `psub`<br>**Option 2 (physical tap)**: external `M1_SUB` (`PTAP`) + `M1` (`10:0/1/2`) | Option 1: `ATTACH g_SUB_text psub` (for standalone single-device PCell LVS/xRC); Option 2: `SCONNECT ptap psub` (required for multi-transistor circuits & pure OA `strmout`) |
| `pch` / `pch_lvt` / `pch_hvt` | `D`, `S` | `M1` (`10:0`) | `M1` (`10:0`, `10:1` `pin`, `10:2` `label`) | Directly on `g_M1` (S/D straps over `CT`) |
| `pch` / `pch_lvt` / `pch_hvt` | `G` | `PO` (`2:0`) | `PO` (`2:0`, `2:1` `pin`, `2:2` `label`) | `ATTACH g_PO_text terminal_po` |
| `pch` / `pch_lvt` / `pch_hvt` | `B` (`_vdd_` / `vdd`) | `NW` (`5:0`, built-in `B` pin) | **Option 1 (deck bulk text)**: `NW` (`5:0/1/2`) inside `NW`<br>**Option 2 (physical tap)**: external `M1_NW` (`NTAP`) + `M1` (`10:0/1/2`) | Option 1: `ATTACH g_NW_text g_NW` (`NW drawing 5 0` streams directly via `oa/mapfile`); Option 2: `SCONNECT ntap g_NW` (required for multi-transistor circuits) |
| `rpoly` | `A`, `B` | `M1` (`10:0`) | `M1` (`10:0`, `10:1` `pin`, `10:2` `label`) | End contact M1 bars; `PO` end-heads also connect via `CT` |
| `mom` | `A`, `B` | `M<botLayer>` (default `botLayer=2` → `M2` `12:0`) | `M<botLayer>` (e.g., `M2` `12:0/1/2`, or `M1` `10:0/1/2` when `botLayer=1`) | Pins sit on the bottom bus metal `botLayer` (all stacked metals `botLayer`..`topLayer` are shorted by bus vias) |

- **Physical substrate and well contacts**: Multi-transistor circuits (`inv_*`, `mirror12`, `ring5`, `ota5`) must always connect bulks physically via top-level `M1_SUB`/`M1_NW` standard vias or `PTAP_RING`/`NTAP_RING` guardrings with supply labels on `M1`–`M4`. Standalone 4-terminal MOS PCell characterization/emulation (`d`, `g`, `s`, `_vss_`/`_vdd_`) can use either the deck-level bulk text convention (`NW` `5:0/1/2` for PMOS, GDS `250:0/1/2` for NMOS) or an external `M1_SUB`/`M1_NW` tap with `M1` bulk label.

## 4. Simulating with Spectre Models

Each PDK ships 5 deterministic process corners (`tt.scs`, `ff.scs`, `ss.scs`, `sf.scs`, `fs.scs`), a statistical Monte Carlo deck (`mc.scs`), and a multi-section library wrapper (`toplevel.scs`) alongside sibling `.sp` BSIM4 cards under `pdks/<pdk>/oa/models/spectre/` (and mirrored under `pdks/<pdk>/ted/models/`).

Include exactly one corner `.scs` (or one `toplevel.scs` section) per simulation (never mix corners in the same deck):

```spectre
simulator lang=spectre
global 0
include "/path/to/openpdk/pdks/mini/oa/models/spectre/toplevel.scs" section=tt

Vdd (vdd 0) vsource dc=1.2
Vin (in 0) vsource dc=0.6
Mn (out in 0 0) nch w=1u l=0.2u nf=1 m=1
Mp (out in vdd vdd) pch w=2u l=0.2u nf=1 m=1
R1 (out n1) rpoly w=1u l=4u m=1
X1 (n1 0) mom l_um=4 nfinger=5 nlayer=1

dcOp dc
noi noise start=100 stop=1G dec=5 oprobe=Vdd
```

For Monte Carlo process and Pelgrom mismatch analysis, switch to `section=mc` (or `include ".../mc.scs"`):

```spectre
simulator lang=spectre
include "/path/to/openpdk/pdks/mini/oa/models/spectre/toplevel.scs" section=mc
...
mc1 montecarlo numruns=100 variations=all seed=12345 {
  dcOp dc
}
```

Model equations and conventions:
- **MOS**: BSIM4 4.8.1 (`level=54 version=4.8.1`, nominal 27 °C), where `w` is total width (`wf = w / nf`) and `m` is parallel multiplier. Includes unified flicker noise (`fnoimod=1`, `noia`/`noib`/`noic`, `em`, `ef`) and channel thermal noise (`tnoimod=0`, `ntnoi`). Spectre only.
- **Skewed Corners (`sf`, `fs`)**: `sf` pairs SS NMOS with FF PMOS (and `fs` pairs FF NMOS with SS PMOS) at nominal sheet resistance.
- **Monte Carlo (`mc`)**: Global Gaussian process variation (`dvth`, `du0/u0`, `dR/R`, `dC/C`) plus Pelgrom area-scaled local mismatch (`Avt / sqrt(W*L)`, `Abeta / sqrt(W*L)`, `Ar / sqrt(W*L)`, `Ac / sqrt(A_eff)`) wrapped via `inline subckt` so existing netlists and `M:gm`/`M:gds` saves work unmodified.
- **Resistor `rpoly`**: `R = (Rsh * r_corner * l / w) / m` with `isnoisy=yes` for Johnson thermal noise `4kT/R` (for `mini`: `100 Ω/□` at `tt`/`sf`/`fs`, `0.9×` at `ff`, `1.1×` at `ss`).
- **Capacitor `mom`**: `C = nlayer * (nfinger - 1) * (l_um - mom_fw) * edge_ff_um` (for `mini`: `mom_fw = 0.4 µm`, `edge_ff_um = 0.2 fF/µm` across all corners).

## 5. Running Calibre Rules (DRC / LVS / xRC)

Executable SVRF decks are pre-generated in each PDK's `oa/Calibre/` directory with default top cell `TOP`:
- `oa/Calibre/drc/<pdk>.drc`
- `oa/Calibre/lvs/<pdk>.lvs` and `oa/Calibre/lvs/devices.cdl` (MOM primitive port declaration)
- `oa/Calibre/rcx/<pdk>.pex`

To generate decks targeting your own top cell (e.g., `my_ota`), run `sdk calibre` (no EDA license required):

```bash
# Generate all three decks (DRC + LVS + xRC) under ~/.ted/openpdk/...
python3 -m sdk calibre mini --top my_ota

# Generate a single deck kind into a new directory
python3 -m sdk calibre mini --kind drc --top my_ota --out /path/to/new_dir
```

Run each Calibre check in its own clean working directory to avoid reusing stale databases:

```bash
# 1) DRC: place layout.gds in the working directory
calibre -drc "$RULES/drc/mini.drc"

# 2) LVS: place port-labelled layout.gds, source.cdl, and devices.cdl
cp "$RULES/lvs/devices.cdl" .
calibre -lvs -hier -spice extracted.sp "$RULES/lvs/mini.lvs"

# 3) xRC: place port-labelled layout.gds and run all three stages in order
calibre -xrc -phdb "$RULES/rcx/mini.pex"
calibre -xrc -pdb -rcc "$RULES/rcx/mini.pex"
calibre -xrc -fmt -rcc "$RULES/rcx/mini.pex"
```

Key conventions and boundaries:
- **Native port labels, `PO`/`NW`/`psub` attachment, and physical-substrate LVS**: Port labels placed on `M1`–`M4` (`drawing`/`pin`/`label` datatypes `0`/`1`/`2`) or `PO` (`2:0`/`2:1`/`2:2`, attached via `ATTACH g_PO_text terminal_po`) stream directly to GDS via `oa/mapfile` for Calibre LVS/xRC (and Empyrean Argus LVS). For standalone 4-terminal MOS PCell verification (`d g s _vss_` / `d g s _vdd_`), LVS/xRC declares `LVS POWER NAME "vdd" "_vdd_"` and `LVS GROUND NAME "vss" "_vss_"` and supports two deterministic bulk conventions: (1) direct deck bulk text via `ATTACH g_NW_text g_NW` (`NW` `5:0/1/2`, matching `pch`'s built-in `NW` pin and `oa/mapfile` `NW drawing 5 0`) and `ATTACH g_SUB_text psub` (GDS `250:0/1/2` on P-substrate for `nch`), or (2) physical `M1_SUB` (`PTAP`) / `M1_NW` (`NTAP`) vias with bulk labels on `M1` (`SCONNECT ptap psub` / `SCONNECT ntap g_NW`). **No `VIRTUAL CONNECT` is used**: multi-transistor circuits place supply labels only on `M1`–`M4`, so missing `PTAP`/`NTAP` contacts still fail LVS `INCORRECT`. Verify all 6 standalone OA MOS PCells end-to-end (OA PCell + `mapfile` `strmout` → 4/4-port Calibre LVS → 4-port xRC → Spectre post-layout DC) with `python3 -m sdk calibre <pdk> --verify-mos`.
- **Never rely solely on process exit code**: Calibre can exit 0 even when violations or `INCORRECT` occur; always inspect `drc.summary`, `lvs.report`, and `pex.report`.
- **Four-metal xRC and physical bulks**: xRC models `M1`–`M4` sheet resistance, screened area capacitance to ground (`VSS`), lateral and interlayer coupling, and area-scaled `V1`–`V3` via resistances (no contact resistance or corner scaling). Layouts with physical `PTAP`/`NTAP` produce extracted netlists where every MOSFET bulk has a resistive DC path to `VSS`/`VDD`, ready for simulation without any `Vtie` patch; standalone 4-terminal MOS PCell extractions emit all 4 ports (`D`, `G`, `S`, `_VSS_`/`_VDD_`) directly simulatable in Spectre.

### Metal coupling

Use `-rcc` for both `-pdb` and `-fmt`. Keep the `pex.sp.*.pxi` include when simulating `pex.sp`. The `cc_*` elements there connect distinct nets. The `c_*` and distributed ground capacitors alone do not describe the load.

- Parallel facing edges on the same metal use 0.05 fF times the facing length divided by the gap, within a 5 µm search distance.
- Overlapping metals use 0.1 fF/µm² of visible overlap. Lower metal screens the corresponding upper area from the substrate. Interlayer fringe coefficients are zero.
- Unmarked interdigitated metal receives geometric coupling. Recognized MOM fingers use the `mom` model for internal coupling, so include the process model deck. Distributed extraction can retain separate instances for stacked layers.

These teaching coefficients are synthetic. Run `OPENPDK_XRC=1 python3 -m unittest discover -s tests -p test_metal_coupling.py` from the repository root with KLayout Python and Calibre xRC to check all seven nodes.

## 6. Querying PDK Metadata, Display Resources, and Manuals

### 6.1 Read-Only Queries (No EDA Required)

`query` searches devices, parameters, rules, corners, layers, and routing technology by module. Exit codes: `0` matched, `1` no match, `2` invalid arguments or config.

```bash
python3 -m sdk help query
python3 -m sdk query all mini capacitor
python3 -m sdk query pcell mini mom --exact --json
python3 -m sdk query symbol mini nch --exact
python3 -m sdk query model mock65 pch_lvt --corner ff --json
python3 -m sdk query drc mini M1.ENC.CT --exact
python3 -m sdk query lvs mini mom
python3 -m sdk query corner mock28
python3 -m sdk query layer mini M1 --exact --json
python3 -m sdk query tech mini VIA12 --exact
```

Add `--verified` to query the most recently passed regression snapshot (`verified/LATEST`) instead of the live workspace.

### 6.2 Exporting or Customizing Display Resources (DRF / techDisplays / SVG)

```bash
# Export display.drf, techDisplays.tf, preview.svg, and display.json for a registered PDK
python3 -m sdk display mini
python3 -m sdk display mini --theme light

# Run standalone without the rest of the SDK (Python stdlib only)
python3 sdk/display.py --name demo --layers NW OD PO CT M1 M1/pin V1 M2
python3 sdk/display.py --name demo --layermap pdks/mini/oa/mapfile --theme light
```

Use `--overrides styles.json` to override `color`, `fill`, or `line` on specific layer/purpose pairs (e.g., `{"M1":{"color":"#53acef","fill":"stripe"},"M1/pin":{"line":"bold"}}`). See [Standalone Display Resource Generation](../README.md#standalone-display-resource-generation).

### 6.3 Interactive Web Portal, Single-Source PDF, and E2E Captures

Every bundled PDK provides three strictly synchronized manual views derived from `sdk/manual.py`'s `document()` model: Markdown (`PDK.md`), local interactive Web portal (`sdk serve`), and vector A4 PDF (`PDK.pdf`), embedding real Virtuoso schematic/layout and Spectre waveform captures under `manual/e2e/` in Chapter 9:

```bash
# Start local interactive web portal and open browser (full-text search, DRC/corner filters, live MOS/rpoly/MOM calculator, lightbox zoom, /PDK.pdf)
python3 -m sdk serve mini
python3 -m sdk serve mock28 --port 8080 --no-browser

# Generate single-source PDK.md, PDK.pdf, or standalone interactive HTML
python3 -m sdk doc mini --pdf
python3 -m sdk doc mini --html /tmp/mini-doc.html

# Re-capture the 6 real OTA5 / Ring5 PNG screenshots via Virtuoso/TED & Spectre (--backend auto|ted|oa)
python3 -m sdk capture mini
```

## 7. Running Bundled QA and End-to-End Circuit Examples

Every bundled PDK includes a complete `qa/` directory. All generated test libraries, logs, and reports go into local state directories under `~/.ted/openpdk/` without polluting the repository tree.

### 7.1 Bundled QA Suite

```bash
# View test plan without EDA tools
python3 pdks/mini/qa/run.py --list

# Run full hardware gate and verify every case (requires Virtuoso / vlink / Spectre / Calibre / KLayout)
python3 pdks/mini/qa/run.py

# Check acceptance status and missing items for the current revision
python3 -m sdk qa mini --missing
python3 -m sdk qa mini --json
```

In a standalone runtime kit relocated via `deliver`, pass `--sdk` pointing to the matching OpenPDK root:

```bash
python3 qa/run.py --sdk /path/to/openpdk --list
python3 qa/run.py --sdk /path/to/openpdk
```

### 7.2 Five-Stage Ring Oscillator (`qa/e2e/ring5`)

Covers `tt`, `ss`, `ff` corners and 5 fF / 20 fF per-stage loads (plus full physical ERC/DRC/LVS/xRC/post-layout checks unless `--pre-only` is passed):

```bash
python3 pdks/mini/qa/e2e/ring5/verify.py
python3 pdks/mock65/qa/e2e/ring5/verify.py
```

See [mini ring5 README](../pdks/mini/qa/e2e/ring5/README.md) for detailed conditions and pass criteria.

### 7.3 Five-Transistor Single-Stage OTA (`qa/e2e/ota5t`)

Builds and verifies `ota5` in an isolated `<pdk>_ota` library across schematic/layout build, SI export, Stream GDS export, Calibre DRC/LVS/xRC, three-corner pre/post simulation, and 5 fault/sensitivity controls:

```bash
# Rebuild OA schematic & analog layout and run full verification (--backend auto prefers TED when available, else falls back to OA)
python3 pdks/mini/qa/e2e/ota5t/verify.py
python3 pdks/mini/qa/e2e/ota5t/verify.py --backend oa     # Explicitly verify the pure Virtuoso OA fallback path
python3 pdks/mock180/qa/e2e/ota5t/verify.py

# Directly verify a pre-built mini_ota OA library if present
python3 pdks/mini/qa/e2e/ota5t/verify.py --saved
```

When running the OTA benchmark standalone inside a relocated delivery tree, set `OPENPDK_SDK=/path/to/openpdk`. See [mini ota5t README](../pdks/mini/qa/e2e/ota5t/README.md).

## 8. Scope and Limitations

- All PDKs in this project are synthetic or simplified fitted models intended solely for education, flow demonstration, and toolchain regression. **Do not use for tapeout signoff**, and do not treat parameters as any foundry's design rules.
- All bundled nodes are distributed under the [MIT License](../LICENSE). `mini` additionally supports reproducible standalone source ZIP archives via `package` / `install`.
- Physical and simulation scope: provides 4 routing metals (`M1`–`M4`), 3 via levels (`V1`–`V3`), multi-finger/multi-contact PCells, standard substrate/well vias (`M1_NW`/`M1_SUB`), and guardring templates (`NTAP_RING`/`PTAP_RING`). xRC models ground and mutual capacitance and metal/via resistance. Device mismatch, noise, temperature sweeps, Monte Carlo statistics, RF parasitics, electromigration, and arbitrary-geometry signoff are not covered.
