# mock65 · 1.2 V Planar CMOS

[Design Manual](PDK.md) · [OA Library](oa/mock65/) · [TED TPDK](ted/) · [Models](oa/models/) · [Bundled QA](qa/README.md) · [5T OTA](qa/e2e/ota5t/README.md)

This node is released under the [MIT License](../../LICENSE); retain copyright and license notices when redistributing. Geometry uses project-original synthetic structures, and models use independently parameterized BSIM4 4.8.1 cards. Local reference kits were used solely for simulation comparison and are not required to run this library. Do not use for tapeout or treat parameters as any foundry's design rules.

Add `INCLUDE /path/to/openpdk/pdks/mock65/oa/cds.lib` to your workspace `cds.lib` (with local `basic` configured) and open `mock65` in Virtuoso. Available schematic primitives are `nch`, `pch` (plus `_lvt`/`_hvt`), `rpoly`, and `mom`. MOSFET terminal order is `D G S B`, default `W/L = 1/0.06 µm`, minimum gate length `0.06 µm`. Both schematic and layout use unit-suffixed string parameters snapped to the `0.005 µm` grid via `oa/skill/callbacks.il`; MOS PCells automatically array source/drain `CT` contacts across finger width and include implants, while substrate and N-well tie physically through `M1_SUB`/`M1_NW` standard vias or `PTAP_RING`/`NTAP_RING` guardrings.

Run the following commands from the SDK repository root:

```bash
python3 -m sdk reproduce mock65
python3 -m sdk ted mock65 --verify
python3 -m sdk deliver mock65 --oa
python3 -m sdk query model mock65 nch --exact
python3 pdks/mock65/qa/run.py --list
python3 pdks/mock65/qa/run.py
python3 -m sdk qa mock65 --missing
```

Text-only rebuild requires no EDA tools; OA rebuild requires local Cadence Virtuoso; the full gate additionally requires `vlink`, Spectre, OCEAN, SI, Stream, KLayout Python, and Calibre DRC/LVS/xRC. Locate outputs via `python3 -m sdk paths mock65`. This node ships in the repository and is verified by checking `provenance.json`, definition digests, and standalone rebuild.

## Performance Benchmarks

Benchmarked against local 65 nm LP SVT models in Spectre at 27 °C, `VDD = 1.2 V`. Five-transistor OTA: input pair and tail `W/L = 2/0.4 µm`, mirror load `4/0.4 µm`, input common-mode `0.8 V`, tail bias `0.55 V`, output load `1 pF`. Five-stage [ring oscillator](qa/e2e/ring5/README.md): per-stage `Wn/Wp = 1/2 µm`, `L = 0.06 µm`.

Table entries show simplified library simulation results with deviations relative to the reference in parentheses (`Vout` and gain as absolute differences; all others as `(model/ref − 1)`). The OTA and 5 / 20 fF ring loads participated in fitting; 10 fF is an uncalibrated interpolation check. Regression targets use this library's own simulation values.

| Corner | Vout V (ΔmV) | Idd µA | Gain dB (ΔdB) | UGF MHz | 5 fF GHz | 10 fF GHz | 20 fF GHz |
|---|---:|---:|---:|---:|---:|---:|---:|
| TT | 0.69728 (+0.003) | 9.6993 (-0.068%) | 28.783 (+0.004) | 11.886 (+0.065%) | 5.1811 (-0.042%) | 3.4609 (+0.009%) | 2.0802 (+0.017%) |
| SS | 0.69334 (+0.031) | 5.5798 (-0.066%) | 29.039 (+0.004) | 7.5731 (+0.071%) | 4.2452 (-0.008%) | 2.8236 (+0.006%) | 1.6912 (-0.012%) |
| FF | 0.7004 (-0.020) | 15.893 (-0.041%) | 28.286 (+0.004) | 17.514 (+0.051%) | 6.3137 (-0.002%) | 4.2326 (+0.026%) | 2.5517 (+0.011%) |

Only SVT devices at the listed operating points were benchmarked; LVT/HVT are synthetic threshold-offset examples. Four-layer metal interconnect (`M1`–`M4`), 17 layers / 44 scaled rules, and synthetic RC parasitics are not calibrated to the reference kit. Other sizes, temperatures, voltages, noise, mismatch, and reliability require separate verification.

## Calibre Rules

[DRC](oa/Calibre/drc/mock65.drc), [LVS](oa/Calibre/lvs/mock65.lvs), and [xRC](oa/Calibre/rcx/mock65.pex) are SDK-generated SVRF decks. Place `layout.gds`, `source.cdl`, and `devices.cdl` in the working directory and set `TOP` to your top cell. Running `python3 pdks/mock65/qa/e2e/ota5t/verify.py` directly is recommended to generate labelled GDS, signoff reports, and post-layout netlists. LVS uses `NP`/`PP` and `SCONNECT ntap g_NW`/`ptap psub` physical bulk ties (no `VIRTUAL CONNECT`), native port labels via `mapfile`, and xRC directly extracts parasitic netlists with physical bulk DC paths (no `Vtie`).
