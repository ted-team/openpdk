# mock90 · 1.2 V Planar CMOS

[Design Manual](PDK.md) · [OA Library](oa/mock90/) · [TED TPDK](ted/) · [Models](oa/models/) · [Bundled QA](qa/README.md) · [5T OTA](qa/e2e/ota5t/README.md)

This node is released under the [MIT License](../../LICENSE); retain copyright and license notices when redistributing. Geometry uses project-original synthetic structures, and models use independently parameterized BSIM4 4.8.1 cards. Local reference kits were used solely for simulation comparison and are not required to run this library. Do not use for tapeout or treat parameters as any foundry's design rules.

Add `INCLUDE /path/to/openpdk/pdks/mock90/oa/cds.lib` to your workspace `cds.lib` (with local `basic` configured) and open `mock90` in Virtuoso. Available schematic primitives are `nch`, `pch` (plus `_lvt`/`_hvt`), `rpoly`, and `mom`. MOSFET terminal order is `D G S B`, default `W/L = 1/0.09 µm`, minimum gate length `0.09 µm`. Both schematic and layout use unit-suffixed string parameters snapped to the `0.005 µm` grid via `oa/skill/callbacks.il`; MOS PCells automatically array source/drain `CT` contacts across finger width and include implants, while substrate and N-well tie physically through `M1_SUB`/`M1_NW` standard vias or `PTAP_RING`/`NTAP_RING` guardrings.

Run the following commands from the SDK repository root:

```bash
python3 -m sdk reproduce mock90
python3 -m sdk ted mock90 --verify
python3 -m sdk deliver mock90 --oa
python3 -m sdk query model mock90 nch --exact
python3 pdks/mock90/qa/run.py --list
python3 pdks/mock90/qa/run.py
python3 -m sdk qa mock90 --missing
```

Text-only rebuild requires no EDA tools; OA rebuild requires local Cadence Virtuoso; the full gate additionally requires `vlink`, Spectre, OCEAN, SI, Stream, KLayout Python, and Calibre DRC/LVS/xRC. Locate outputs via `python3 -m sdk paths mock90`. This node ships in the repository and is verified by checking `provenance.json`, definition digests, and standalone rebuild.

## Performance Benchmarks

Benchmarked against local 90 nm LP SVT models in Spectre at 27 °C, `VDD = 1.2 V`. Five-transistor OTA: input pair and tail `W/L = 2/0.4 µm`, mirror load `4/0.4 µm`, input common-mode `0.8 V`, tail bias `0.55 V`, output load `1 pF`. Five-stage [ring oscillator](qa/e2e/ring5/README.md): per-stage `Wn/Wp = 1/2 µm`, `L = 0.1 µm`.

Table entries show simplified library simulation results with deviations relative to the reference in parentheses (`Vout` and gain as absolute differences; all others as `(model/ref − 1)`). The OTA and 5 / 20 fF ring loads participated in fitting; 10 fF is an uncalibrated interpolation check. Regression targets use this library's own simulation values.

| Corner | Vout V (ΔmV) | Idd µA | Gain dB (ΔdB) | UGF MHz | 5 fF GHz | 10 fF GHz | 20 fF GHz |
|---|---:|---:|---:|---:|---:|---:|---:|
| TT | 0.72291 (-0.147) | 40.572 (-0.007%) | 23.262 (+0.005) | 36.697 (-0.066%) | 4.0434 (+0.163%) | 2.8051 (+0.173%) | 1.7404 (+0.153%) |
| SS | 0.7243 (-0.049) | 27.433 (+0.011%) | 24.221 (+0.006) | 28.083 (-0.053%) | 3.328 (+0.081%) | 2.2968 (+0.074%) | 1.4185 (+0.041%) |
| FF | 0.71932 (-0.260) | 57.149 (-0.069%) | 22.211 (+0.005) | 45.754 (-0.095%) | 4.8128 (+0.067%) | 3.3583 (+0.177%) | 2.0943 (+0.245%) |

Only SVT devices at the listed operating points were benchmarked; LVT/HVT are synthetic threshold-offset examples. Four-layer metal interconnect (`M1`–`M4`), 17 layers / 44 scaled rules, and synthetic RC parasitics are not calibrated to the reference kit. Other sizes, temperatures, voltages, noise, mismatch, and reliability require separate verification.

## Calibre Rules

[DRC](oa/Calibre/drc/mock90.drc), [LVS](oa/Calibre/lvs/mock90.lvs), and [xRC](oa/Calibre/rcx/mock90.pex) are SDK-generated SVRF decks. Place `layout.gds`, `source.cdl`, and `devices.cdl` in the working directory and set `TOP` to your top cell. Running `python3 pdks/mock90/qa/e2e/ota5t/verify.py` directly is recommended to generate labelled GDS, signoff reports, and post-layout netlists. LVS uses `NP`/`PP` and `SCONNECT ntap g_NW`/`ptap psub` physical bulk ties (no `VIRTUAL CONNECT`), native port labels via `mapfile`, and xRC directly extracts parasitic netlists with physical bulk DC paths (no `Vtie`).
