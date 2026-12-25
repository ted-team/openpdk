# Device Characterization

Characterization is executed by [sdk/characterize.py](../sdk/characterize.py) and supports `mini` as well as any custom SDK process. It invokes Spectre per device and per corner using the sibling `.scs` and `.sp` files at 27 °C and reads PSF ASCII outputs.

## Viewing Results

Open `characterization/summary.json` inside the run directory. The first level is indexed by device name and the second by corner. Each record reports the sample count `points` alongside `csv` and `svg` paths relative to the run directory. Each plotted curve corresponds to a process corner.

| File | Contents |
| --- | --- |
| `characterization/curves.json` | All sampled points, indexed by device, corner, and curve name |
| `characterization/nch/tt/idvg.csv` | Gate-sweep currents, small-signal parameters, and ratios for `nch` at TT |
| `characterization/nch/idvg_gm_id_per_V.svg` | `gm/Id` versus gate voltage across corners |
| `characterization/rpoly/resistance_resistance_ohm.svg` | Resistance across lengths at fixed width |
| `characterization/mom/cap_l4_cap_fF.svg` | Capacitance versus total finger count at 4 µm finger length |

For default `mini`, each of the 6 MOSFET variants measures 2 × 49 points, `rpoly` measures 5 points, and `mom` measures 12 points across all 5 process corners (`tt`, `ff`, `ss`, `sf`, `fs`) — 3,025 points total, producing 80 CSVs and 22 SVGs. To reproduce a single device/corner locally, `cd` into its subdirectory inside the local run directory and run `spectre test.scs -format psfascii`. Raw stimuli, model copies, and simulator logs remain local for debugging. Always judge pass/fail from the command exit code and report; partial curve files may already have been written on failure.

## Pass Criteria

**MOS**: Fixed `W = 1 µm`, gate length `L` taken from the minimum rule `PO.W` (e.g., `0.18 µm` for `mini`/`mock180`, `0.06 µm` for `mock65`, `0.028 µm` for `mock28`), with source and bulk tied to 0 V. Positive bias is applied for NMOS and negative bias for PMOS; outputs report voltage and current magnitudes uniformly. `Id–Vg` fixes `|Vds| = vdd` and `Id–Vd` fixes `|Vgs| = vdd`, sweeping from `0` to `vdd` (determined by the corner `vdd`: 0.9 / 1.1 / 1.2 / 1.8 V) in 25 mV steps for `1 + round(vdd * 40)` points per curve (49 points at 1.2 V). Drain supply branch current plus Spectre `gm` and `gds` are recorded, with the full-on endpoint taken as `Ion`. `vth_model_abs_V` comes from the model definition.

The gate verifies non-negativity of current, `gm`, and `gds` (tolerance `-1e-10`) and curve monotonicity. Over `min(0.9, 0.75 * vdd)` to `1.6 V` at interior points with both neighbors present, derivatives are cross-checked via centered finite differences (12% relative tolerance, 0.2 µS absolute tolerance). `Ion` is compared against the PDK's BSIM4 regression anchors (`bsim4.{n,p}.spectre.ion_uA`).

`gm/Id` is emitted when `Id > 1 nA` and `gm > 0`; intrinsic gain `gm/gds` is emitted only when both `gm > 0` and `gds > 0`. Other points are recorded as `null` in JSON and blank in CSV. Residual off-state current reflects junction leakage and numeric conductance and must not be interpreted as silicon `Ioff`.

**rpoly**: 1 V DC at `W = 1 µm` across `L = 1, 2, 4, 6, 8 µm`. Resistance is `1 V / I` and checked against `sheet * corner_r * L / W`.

**MOM**: 1 MHz, 1 V AC across finger lengths `2, 4, 6 µm` and total finger counts `2, 4, 5, 8`. Capacitance is extracted from the imaginary branch current divided by angular frequency and stimulus voltage, and checked against `(m − 1)(l − 0.4) * edge_ff_um` (scaled by `mom_fw` per node). All corners share the same coefficient, so corner curves coincide.

**Tolerances**: Relative tolerance for `Ion` and passive measurements is `1e-5`. Point-count mismatches, non-finite values, out-of-tolerance errors, or missing simulator data abort the run. BSIM4/resistor noise and Monte Carlo process/Pelgrom mismatch are verified separately by `qa/model/noise.scs` and `qa/model/mc.scs` (`sdk.qa.spectre`). Temperature sweeps, C–V, and silicon correlation are outside the scope of this benchmark.

## Standalone Implementation Verification

Run the following from the project root. When Spectre is installed, the test runs all curves plus three fault-injection mutations altering MOS mobility, sheet resistance, and capacitor finger-count formula. Without Spectre, the unit test explicitly skips the hardware portion; running `characterize` directly still requires Spectre.

```bash
python3 -m unittest discover -s tests -p test_characterize.py -v
```
