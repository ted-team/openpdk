# mock180 · 1.8 V Planar CMOS

[Design Manual](PDK.md) · [OA Library](oa/mock180/) · [TED TPDK](ted/) · [Models](oa/models/) · [Bundled QA](qa/README.md) · [5T OTA](qa/e2e/ota5t/README.md)

This node is released under the [MIT License](../../LICENSE); retain copyright and license notices when redistributing. Geometry uses project-original synthetic structures, and models use independently parameterized BSIM4 4.8.1 cards. Local reference kits were used solely for simulation comparison and are not required to run this library. Do not use for tapeout or treat parameters as any foundry's design rules.

Add `INCLUDE /path/to/openpdk/pdks/mock180/oa/cds.lib` to your workspace `cds.lib` (with local `basic` configured) and open `mock180` in Virtuoso. Available schematic primitives are `nch`, `pch` (plus `_lvt`/`_hvt`), `rpoly`, and `mom`. MOSFET terminal order is `D G S B`, default `W/L = 1/0.2 µm`, minimum gate length `0.18 µm`. Both schematic and layout use unit-suffixed string parameters snapped to the `0.005 µm` grid via `oa/skill/callbacks.il`; MOS PCells automatically array source/drain `CT` contacts across finger width and include implants, while substrate and N-well tie physically through `M1_SUB`/`M1_NW` standard vias or `PTAP_RING`/`NTAP_RING` guardrings.

Run the following commands from the SDK repository root:

```bash
python3 -m sdk reproduce mock180
python3 -m sdk ted mock180 --verify
python3 -m sdk deliver mock180 --oa
python3 -m sdk query model mock180 nch --exact
python3 pdks/mock180/qa/run.py --list
python3 pdks/mock180/qa/run.py
python3 -m sdk qa mock180 --missing
```

Text-only rebuild requires no EDA tools; OA rebuild requires local Cadence Virtuoso; the full gate additionally requires `vlink`, Spectre, OCEAN, SI, Stream, KLayout Python, and Calibre DRC/LVS/xRC. Locate outputs via `python3 -m sdk paths mock180`. This node ships in the repository and is verified by checking `provenance.json`, definition digests, and standalone rebuild.

## Performance Benchmarks

Uses BSIM4 models under [Spectre](oa/models/spectre/tt.scs) (keep sibling `.sp` files alongside). Corners `tt`, `ss`, and `ff` must not be mixed in the same run. All three corners were compared at 27 °C, `VBS = 0` against local 180 nm core SVT Spectre simulations. Single-transistor fitting used `W/L = 1/0.18`, `2/0.4`, and `3/1 µm` together with 5T OTA and ring-oscillator targets. The holdout set (`1/0.2`, `4/0.4`, `2/0.6`, `1/0.36`, `5/0.18 µm`) was excluded from single-device fitting (some sizes appear in circuit calibration). Mean and maximum absolute relative errors on the holdout set:

| Metric | Samples | Spectre Mean / Max |
|---|---:|---:|
| Strong-inversion Id | 3690 | 3.31% / 16.60% |
| Ion | 30 | 2.58% / 8.88% |
| gm | 1200 | 3.41% / 16.61% |
| Output conductance secant slope | 1230 | 9.60% / 41.88% |
| Id at Vgs = 0.5 V | 30 | 9.98% / 20.65% |

Voltages are reported as magnitudes (inverted polarity for PMOS). `Id` spans `VDS = 0.05, 0.9, 1.8 V` and `VGS = 0.8` to `1.8 V` in 25 mV steps. `Ion` is taken at `VGS = VDS = 1.8 V`. `gm` uses centered finite differences over `VGS = 0.8` to `1.775 V` at `VDS = 1.8 V`. Output conductance is the secant slope from `VDS = 0.9` to `1.8 V` (not single-point `gds`). The `0.5 V` gate-bias metric fixes `VDS = 1.8 V`. Deep subthreshold leakage is not guaranteed.

An additional test across `W/L = 1.5/0.25`, `3/0.5`, and `8/0.8 µm` (2,214 strong-inversion `Id` points) yields 2.75% mean / 13.45% max error for `Id`, 2.80% mean for `Ion`, 2.89% mean for `gm`, and 8.61% mean / 31.85% max for output-conductance secant slope. Output conductance and weak-inversion current can still exhibit larger errors.

### Five-Transistor OTA and Five-Stage Ring Oscillator

Compared schematic-to-schematic in the same Spectre environment with identical netlists, sizes, biases, and loads at 27 °C, 1.8 V. Table values show this library's results and deviations relative to the reference kit. Because these circuits participated in calibration, deviations do not generalize to arbitrary designs. Bundled QA requires only this library's models.

[Five-transistor OTA](qa/e2e/ota5t/README.md): input common-mode 1.05 V, tail bias 0.65 V, 1 pF load, 1 V differential AC stimulus; gain measured at 10 Hz and UGF at the 0 dB falling crossing.

| Corner | Quiescent Idd (µA) | Output Offset (mV) | Gain (dB) | UGF (MHz) |
|---|---:|---:|---:|---:|
| TT | 20.009 (+0.90%) | +4.36 | 35.417 (-0.017) | 20.038 (+0.82%) |
| SS | 12.665 (+0.54%) | +0.64 | 36.834 (-0.012) | 14.177 (+0.96%) |
| FF | 29.721 (+1.29%) | +6.94 | 34.126 (-0.020) | 26.703 (+0.36%) |

[Five-stage ring oscillator](qa/e2e/ring5/README.md): per-stage NMOS/PMOS widths 1 / 2 µm, gate length 0.2 µm, averaged over the last 8 periods, tuned via channel-length modulation, mobility, saturation velocity, and effective `CGSO`/`CGDO`. Run `python3 pdks/mock180/qa/e2e/ring5/verify.py`.

| Corner | 5 fF/stage (GHz) | 20 fF/stage (GHz) |
|---|---:|---:|
| TT | 2.1474 (+0.13%) | 1.0921 (-0.07%) |
| SS | 1.8475 (+0.45%) | 0.9305 (-0.49%) |
| FF | 2.4986 (-0.16%) | 1.2831 (+0.43%) |

## Scope

Beyond SVT devices, LVT/HVT are synthetic ±80 mV offset variants. MOM, resistor, layer stack, contacts, routing, and RC use project-original synthetic teaching parameters. Devices pass only `W` and `L` without layout-extracted junction area/perimeter. Temperature, noise, mismatch, RF, junction capacitance, other loads/sizes, yield, and 3.3 V IO are not calibrated. Provides 17 layers / 4 metals (`M1`–`M4`) and 44 scaled rules with physical substrate and well contacts.

## Calibre Rules

[DRC](oa/Calibre/drc/mock180.drc), [LVS](oa/Calibre/lvs/mock180.lvs), and [xRC](oa/Calibre/rcx/mock180.pex) are SDK-generated SVRF decks. Place `layout.gds`, `source.cdl`, and `devices.cdl` in the working directory and set `TOP` to your top cell. Running `python3 pdks/mock180/qa/e2e/ota5t/verify.py` directly is recommended to generate labelled GDS, signoff reports, and post-layout netlists. LVS uses `NP`/`PP` and `SCONNECT ntap g_NW`/`ptap psub` physical bulk ties (no `VIRTUAL CONNECT`), native port labels via `mapfile`, and xRC directly extracts parasitic netlists with physical bulk DC paths (no `Vtie`).
