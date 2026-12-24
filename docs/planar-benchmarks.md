# Planar CMOS Circuit Benchmarks

Each node is an independent simplified BSIM4 library. The table below summarizes circuit-level benchmark deviations for the 130 / 90 / 65 / 40 / 28 nm nodes and links to each PDK's integration guide, models, OA library, Calibre decks, and per-corner data. The 1.8 V [mock180](../pdks/mock180/README.md) additionally documents an independent single-transistor holdout set and detailed circuit tables. Local licensed reference processes were used for schematic-level Spectre comparisons; bundled QA loads only this repository's models.

## Maximum Absolute Deviation at 27 °C

Values reflect the worst case across TT, SS, and FF. The ring-oscillator calibration column covers both 5 fF and 20 fF per-stage loads; the 10 fF column is an uncalibrated interpolation check. Output voltage and DC gain are reported as absolute differences; all other metrics are normalized to the reference value.

| Process | Supply | Ring L | OTA Vout | OTA Idd | OTA Gain | OTA UGF | Ring Calibrated | Ring 10 fF |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| [130 Core](../pdks/mock130/README.md) | 1.2 V | 130 nm | 0.067 mV | 0.036% | 0.001 dB | 0.027% | 0.160% | 0.037% |
| [90 LP](../pdks/mock90/README.md) | 1.2 V | 100 nm | 0.260 mV | 0.069% | 0.006 dB | 0.095% | 0.245% | 0.177% |
| [65 LP](../pdks/mock65/README.md) | 1.2 V | 60 nm | 0.031 mV | 0.068% | 0.004 dB | 0.071% | 0.042% | 0.026% |
| [40 ULP](../pdks/mock40/README.md) | 1.1 V | 40 nm | 0.171 mV | 0.022% | 0.023 dB | 0.161% | 0.353% | 0.067% |
| [28 HPC+](../pdks/mock28/README.md) | 0.9 V | 30 nm | 0.128 mV | 0.019% | 0.001 dB | 0.061% | 0.095% | 0.009% |

## Measurement Setup and Re-Verification

- The five-transistor OTA uses SVT devices with a 1 pF load, node-specific input common-mode and tail bias voltages, and a 1 V differential AC stimulus. DC gain is measured at 10 Hz and unity-gain frequency by log-frequency interpolation at 0 dB. For the 28 nm reference, each load transistor uses two parallel 2 µm devices, whereas the simplified library uses a single 4 µm device.
- Each stage of the five-stage ring oscillator uses NMOS/PMOS widths of 1 µm / 2 µm. Transient simulations run for 32 ns, averaging the last eight complete cycles using interpolated half-VDD rising-edge crossings. Because supply voltages and device sizes differ by node, the table measures each library's fit to its own reference.
- Taking `mock65` as an example, run `python3 -m sdk reproduce mock65` to verify text deliverables, then `python3 pdks/mock65/qa/run.py` for full acceptance. Bundled circuit regressions exercise all three corners, OTA pre/post-layout simulation, and both calibrated ring loads using only the repository's models. Reproducing reference deviations or 10 fF interpolation numbers requires re-running the comparison above in an environment with access to the licensed reference kits.
- Models are calibrated only for SVT devices under the listed operating points; LVT and HVT are synthetic threshold-offset variants. Interconnect stacks, layouts, and parasitics are simplified structures for flow verification. These errors must not be extrapolated to arbitrary sizing, temperatures, biases, noise, mismatch, or post-layout silicon correlation, nor do they constitute manufacturing signoff. Reference models and raw simulation traces are not distributed.
