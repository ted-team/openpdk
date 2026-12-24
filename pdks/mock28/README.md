# mock28 · 0.9 V Planar CMOS

[Design Manual](PDK.md) · [OA Library](oa/mock28/) · [TED TPDK](ted/) · [Models](oa/models/) · [Bundled QA](qa/README.md) · [5T OTA](qa/e2e/ota5t/README.md)

This node is released under the [MIT License](../../LICENSE); retain copyright and license notices when redistributing. Geometry uses project-original synthetic structures, and models use independently parameterized BSIM4 4.8.1 cards. Local reference kits were used solely for simulation comparison and are not required to run this library. Do not use for tapeout or treat parameters as any foundry's design rules.

Add `INCLUDE /path/to/openpdk/pdks/mock28/oa/cds.lib` to your workspace `cds.lib` (with local `basic` configured) and open `mock28` in Virtuoso. Available schematic primitives are `nch`, `pch` (plus `_lvt`/`_hvt`), `rpoly`, and `mom`. MOSFET terminal order is `D G S B`, default `W/L = 1/0.028 µm`, minimum gate length `0.028 µm`. Both schematic and layout use unit-suffixed string parameters snapped to the `0.001 µm` grid via `oa/skill/callbacks.il`; MOS PCells automatically array source/drain `CT` contacts across finger width and include implants, while substrate and N-well tie physically through `M1_SUB`/`M1_NW` standard vias or `PTAP_RING`/`NTAP_RING` guardrings.

Run the following commands from the SDK repository root:

```bash
python3 -m sdk reproduce mock28
python3 -m sdk ted mock28 --verify
python3 -m sdk deliver mock28 --oa
python3 -m sdk query model mock28 nch --exact
python3 pdks/mock28/qa/run.py --list
python3 pdks/mock28/qa/run.py
python3 -m sdk qa mock28 --missing
```

Text-only rebuild requires no EDA tools; OA rebuild requires local Cadence Virtuoso; the full gate additionally requires `vlink`, Spectre, OCEAN, SI, Stream, KLayout Python, and Calibre DRC/LVS/xRC. Locate outputs via `python3 -m sdk paths mock28`. This node ships in the repository and is verified by checking `provenance.json`, definition digests, and standalone rebuild.

## Performance Benchmarks

Benchmarked against local 28 nm HPC+ SVT models in Spectre at 27 °C, `VDD = 0.9 V`. Five-transistor OTA: input pair and tail `W/L = 2/0.4 µm`, mirror load `4/0.4 µm`, input common-mode `0.65 V`, tail bias `0.45 V`, output load `1 pF`. Five-stage [ring oscillator](qa/e2e/ring5/README.md): per-stage `Wn/Wp = 1/2 µm`, `L = 0.03 µm`. The reference OTA load uses `W = 2 µm`, `m = 2` to match total width, whereas this simplified library uses a single transistor.

Table entries show simplified library simulation results with deviations relative to the reference in parentheses (`Vout` and gain as absolute differences; all others as `(model/ref − 1)`). The OTA and 5 / 20 fF ring loads participated in fitting; 10 fF is an uncalibrated interpolation check. Regression targets use this library's own simulation values.

| Corner | Vout V (ΔmV) | Idd µA | Gain dB (ΔdB) | UGF MHz | 5 fF GHz | 10 fF GHz | 20 fF GHz |
|---|---:|---:|---:|---:|---:|---:|---:|
| TT | 0.49189 (+0.119) | 2.9705 (-0.008%) | 36.441 (-0.000) | 5.6681 (+0.046%) | 13.415 (+0.044%) | 8.6595 (-0.002%) | 5.0676 (-0.067%) |
| SS | 0.48952 (+0.128) | 1.8487 (-0.019%) | 36.907 (-0.001) | 3.7204 (+0.061%) | 11.527 (+0.023%) | 7.4121 (-0.009%) | 4.3248 (-0.055%) |
| FF | 0.49442 (+0.107) | 4.7583 (+0.013%) | 35.803 (-0.000) | 8.3994 (+0.034%) | 15.546 (+0.079%) | 10.075 (+0.002%) | 5.9141 (-0.095%) |

Only SVT devices at the listed operating points were benchmarked; LVT/HVT are synthetic threshold-offset examples. Four-layer metal interconnect (`M1`–`M4`), 17 layers / 44 scaled rules, and synthetic RC parasitics are not calibrated to the reference kit. Other sizes, temperatures, voltages, noise, mismatch, and reliability require separate verification.

## Calibre Rules

[DRC](oa/Calibre/drc/mock28.drc), [LVS](oa/Calibre/lvs/mock28.lvs), and [xRC](oa/Calibre/rcx/mock28.pex) are SDK-generated SVRF decks. Place `layout.gds`, `source.cdl`, and `devices.cdl` in the working directory and set `TOP` to your top cell. Running `python3 pdks/mock28/qa/e2e/ota5t/verify.py` directly is recommended to generate labelled GDS, signoff reports, and post-layout netlists. LVS uses `NP`/`PP` and `SCONNECT ntap g_NW`/`ptap psub` physical bulk ties (no `VIRTUAL CONNECT`), native port labels via `mapfile`, and xRC directly extracts parasitic netlists with physical bulk DC paths (no `Vtie`).
