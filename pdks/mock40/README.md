# mock40 · 1.1 V Planar CMOS

[Design Manual](PDK.md) · [OA Library](oa/mock40/) · [TED TPDK](ted/) · [Models](oa/models/) · [Bundled QA](qa/README.md) · [5T OTA](qa/e2e/ota5t/README.md)

This node is released under the [MIT License](../../LICENSE); retain copyright and license notices when redistributing. Geometry uses project-original synthetic structures, and models use independently parameterized BSIM4 4.8.1 and 100% original synthetic textbook Gummel-Poon (SPICE Level 1) bipolar cards. Local reference kits were used solely for MOS simulation comparison and are not required to run this library; bipolar models and rules contain zero foundry NDA data. Do not use for tapeout or treat parameters as any foundry's design rules.

Add `INCLUDE /path/to/openpdk/pdks/mock40/oa/cds.lib` to your workspace `cds.lib` (with local `basic` configured) and open `mock40` in Virtuoso. Available schematic primitives are `nch`, `pch` (plus `_lvt`/`_hvt`), `rpoly`, `mom`, `pnp` (vertical parasitic substrate PNP), and `npn` (Deep N-Well isolated vertical NPN). MOSFET terminal order is `D G S B`, default `W/L = 1/0.04 µm`, minimum gate length `0.04 µm`; BJT terminal order is `C B E`, default `we/le = 2/2 µm`, minimum `0.5 µm`. Both schematic and layout use unit-suffixed string parameters snapped to the `0.005 µm` grid via `oa/skill/callbacks.il` (`opdkMosCB`, `opdkResCB`, `opdkMomCB`, `opdkBjtCB`); MOS PCells automatically array source/drain `CT` contacts across finger width and include implants, BJT PCells build concentric emitter/base/collector rings and wells (`NW`/`DNW`), while substrate and N-well tie physically through `M1_SUB`/`M1_NW` standard vias or `PTAP_RING`/`NTAP_RING` guardrings.

Run the following commands from the SDK repository root:

```bash
python3 -m sdk reproduce mock40
python3 -m sdk ted mock40 --verify
python3 -m sdk deliver mock40 --oa
python3 -m sdk query model mock40 nch --exact
python3 pdks/mock40/qa/run.py --list
python3 pdks/mock40/qa/run.py
python3 -m sdk qa mock40 --missing
```

Text-only rebuild requires no EDA tools; OA rebuild requires local Cadence Virtuoso; the full gate additionally requires `vlink`, Spectre, OCEAN, SI, Stream, KLayout Python, and Calibre DRC/LVS/xRC. Locate outputs via `python3 -m sdk paths mock40`. This node ships in the repository and is verified by checking `provenance.json`, definition digests, and standalone rebuild.

## Performance Benchmarks

Benchmarked against local 40 nm ULP SVT models in Spectre at 27 °C, `VDD = 1.1 V`. Five-transistor OTA: input pair and tail `W/L = 2/0.4 µm`, mirror load `4/0.4 µm`, input common-mode `0.78 V`, tail bias `0.52 V`, output load `1 pF`. Five-stage [ring oscillator](qa/e2e/ring5/README.md): per-stage `Wn/Wp = 1/2 µm`, `L = 0.04 µm`.

Table entries show simplified library simulation results with deviations relative to the reference in parentheses (`Vout` and gain as absolute differences; all others as `(model/ref − 1)`). The OTA and 5 / 20 fF ring loads participated in fitting; 10 fF is an uncalibrated interpolation check. Regression targets use this library's own simulation values.

| Corner | Vout V (ΔmV) | Idd µA | Gain dB (ΔdB) | UGF MHz | 5 fF GHz | 10 fF GHz | 20 fF GHz |
|---|---:|---:|---:|---:|---:|---:|---:|
| TT | 0.58293 (-0.128) | 13.817 (-0.007%) | 22.765 (+0.015) | 16.151 (-0.065%) | 5.9182 (-0.108%) | 3.6495 (-0.067%) | 2.0656 (-0.058%) |
| SS | 0.58372 (-0.171) | 8.898 (+0.019%) | 23.184 (+0.023) | 11.774 (-0.161%) | 5.0143 (-0.353%) | 3.0888 (-0.038%) | 1.7469 (+0.169%) |
| FF | 0.58392 (-0.154) | 20.31 (-0.022%) | 22.239 (+0.012) | 21.034 (-0.052%) | 7.0052 (-0.052%) | 4.3388 (-0.024%) | 2.4634 (-0.032%) |

Only SVT MOS devices at the listed operating points were benchmarked; LVT/HVT MOS and vertical `pnp`/`npn` bipolar devices are 100% synthetic textbook models (zero foundry NDA data). Four-layer metal interconnect (`M1`–`M4`), 20 layers / 50 scaled rules, and synthetic RC parasitics are not calibrated to any reference kit. Other sizes, temperatures, voltages, noise, mismatch, and reliability require separate verification.

## Calibre Rules

[DRC](oa/Calibre/drc/mock40.drc), [LVS](oa/Calibre/lvs/mock40.lvs), and [xRC](oa/Calibre/rcx/mock40.pex) are SDK-generated SVRF decks. Place `layout.gds`, `source.cdl`, and `devices.cdl` in the working directory and set `TOP` to your top cell. Running `python3 pdks/mock40/qa/e2e/ota5t/verify.py` directly is recommended to generate labelled GDS, signoff reports, and post-layout netlists. LVS uses `NP`/`PP` and `SCONNECT ntap g_NW`/`ptap psub` physical bulk ties (no `VIRTUAL CONNECT`), native port labels via `mapfile`, and xRC directly extracts parasitic netlists with physical bulk DC paths (no `Vtie`).
