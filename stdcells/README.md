# OpenPDK Standard Cell Libraries (`stdcells/`)

This directory contains rule-derived, 54-cell **BWP12T** (12-track, tapless, boundary-well/poly) standard cell libraries built, characterized, and verified end-to-end across **all 7 OpenPDK technology nodes** (`mini`, `mock180`, `mock130`, `mock90`, `mock65`, `mock40`, `mock28`).

All common synthesis, verification, K-library characterization, and RTL-to-GDS flow code lives in [`sdk/stdcell/`](../sdk/stdcell/). Per-PDK Tcl/SDC/QA runner scripts and signoff reports live inside each library's `qa/` directory (`stdcells/<pdk>/qa/`).

## Verified End-to-End Signoff Matrix

Every library below passed:
1. **54-Cell Physical & Electrical Signoff**: Standalone Calibre DRC (`0/44`), 4-row `ABUT_ARRAY` Calibre DRC (`0/44`), physical-bulk `[TAPCELL | DUT]` Calibre LVS (`CORRECT`, zero `VIRTUAL CONNECT`), Pin-Escape DRC/LVS, Calibre xRC parasitic extraction, and post-layout Spectre functional/timing verification.
2. **3-Corner K-Library Characterization (`ff` / `tt` / `ss`)**: Post-layout Spectre xRC 5×5 NLDM timing/power + 3×3 sequential setup/hold/recovery/removal characterization (`2016` NLDM tables, `ff < tt < ss`), compiled cleanly into Synopsys `.db` (`lc_shell`), StarRC `.tluplus` (`grdgenxo`), and ICC2 `.ndm` (`icc2_lm_shell`).
3. **Full RTL-to-GDS Digital Flow (`olofk/serv` RV32I+Zicsr core `serv_riscv_core`)**: VCS RTL sim → Synopsys DC synthesis → VCS post-syn sim → Synopsys ICC2 PnR (`0` DRC / `0` Opens / `0` Shorts) → Synopsys PrimeTime STA (SS Setup `> 0` & FF Hold `> 0`) → VCS Post-PnR + SDF sim → KLayout GDS merge + unmodified OpenPDK Calibre DRC (`0/44`) & Calibre LVS (`CORRECT`, zero `VIRTUAL CONNECT`).

| PDK | Node / VDD | Site (`CPP × H`, µm) | 54-Cell + Array DRC | K-Lib (`ff / tt / ss` INVD1, ps) | SERV Freq (MHz) | DC Cells | PT SS Setup WNS (ns) | PT FF Hold WNS (ns) | Die Size (µm) | Chip Calibre DRC | Chip Calibre LVS |
|---|---|---:|:---:|---:|---:|---:|---:|---:|---:|:---:|:---:|
| [`mini`](mini/) | 180 nm / 1.20 V | `0.740 × 7.680` | `54/54` (`0/44`) | `56.8 / 86.7 / 135.3` | 40.00 | 868 | +9.8353 | +0.0808 | `278.6 × 276.5` | `0/44` | `CORRECT` |
| [`mock180`](mock180/) | 180 nm / 1.80 V | `0.740 × 7.680` | `54/54` (`0/44`) | `32.7 / 46.5 / 72.0` | 83.33 | 868 | +4.4643 | +0.0186 | `278.6 × 276.5` | `0/44` | `CORRECT` |
| [`mock130`](mock130/) | 130 nm / 1.20 V | `0.570 × 6.000` | `54/54` (`0/44`) | `25.0 / 35.0 / 52.5` | 100.00 | 868 | +4.8459 | +0.0005 | `216.1 × 216.0` | `0/44` | `CORRECT` |
| [`mock90`](mock90/) | 90 nm / 1.20 V | `0.400 × 4.320` | `54/54` (`0/44`) | `19.1 / 28.7 / 50.4` | 166.67 | 867 | +2.1088 | +0.0014 | `153.7 × 151.2` | `0/44` | `CORRECT` |
| [`mock65`](mock65/) | 65 nm / 1.20 V | `0.310 × 3.240` | `54/54` (`0/44`) | `15.8 / 23.6 / 36.4` | 250.00 | 865 | +1.0368 | +0.0098 | `116.8 × 116.6` | `0/44` | `CORRECT` |
| [`mock40`](mock40/) | 40 nm / 1.10 V | `0.200 × 2.400` | `54/54` (`0/44`) | `14.2 / 20.9 / 41.0` | 333.33 | 885 | +0.0690 | +0.0296 | `82.0 × 81.6` | `0/44` | `CORRECT` |
| [`mock28`](mock28/) | 28 nm / 0.90 V | `0.170 × 1.800` | `54/54` (`0/44`) | `6.9 / 9.6 / 13.6` | 500.00 | 869 | +1.0598 | +0.0079 | `64.7 × 63.0` | `0/44` | `CORRECT` |

## Directory Layout per PDK

```text
stdcells/<pdk>/
├── sources/                     # Node-sized 54-cell CDL, placement plans, and CellSpec catalog
├── <pdk>_bwp12t.{gds,lef,cdl,v} # Physical layout, abstract, LVS CDL, and SDF-ready Verilog
├── <pdk>_bwp12t_tech.lef        # 4-metal (M1–M4) LEF 5.8 technology file
├── <pdk>_bwp12t.{tf,itf,layermap} & <pdk>_bwp12t_gds.map
├── <pdk>_bwp12t_datasheet.md    # Characterized timing, pin-cap, leakage & constraint datasheet
├── lib/*.lib                    # 3-corner NLDM Liberty files (ff / tt / ss)
├── db/*.db                      # Compiled Synopsys Library Compiler DBs
├── tluplus/*.tluplus            # Compiled StarRC TLUPlus parasitic model
├── ndm/<pdk>_bwp12t.ndm/        # Compiled Synopsys ICC2 reference library
└── qa/
    ├── dc_syn.tcl               # Per-PDK Design Compiler synthesis script
    ├── icc2_pnr.tcl             # Per-PDK ICC2 PnR script (node-specific tracks, PG & voltages)
    ├── pt_sta.tcl               # Per-PDK PrimeTime STA script
    ├── serv_riscv_core.sdc      # Per-PDK SERV RV32I timing constraints
    ├── run_qa.py                # Standalone per-PDK 7-stage RTL-to-GDS QA runner
    ├── signoff_report.json      # 54-cell 6-gate signoff results
    ├── char_qa_report.json      # 3-corner K-lib QA & compilation status
    ├── flow_report.json         # 7-stage SERV RTL-to-GDS & Calibre DRC/LVS report
    └── serv_riscv_core_layout.png
```

## Reproducing

Rebuild a library, characterize all 3 corners, and run the 7-stage SERV RV32I RTL-to-GDS + Calibre signoff flow for any PDK:

```bash
python3 -m sdk.stdcell all --pdk pdks/mock28 --out stdcells/mock28 --work-dir /tmp/openpdk_stdcell_work/mock28
```

Or run only the per-PDK SERV RV32I digital QA flow using the prebuilt library and per-PDK Tcl/SDC scripts:

```bash
python3 stdcells/mock28/qa/run_qa.py
```
