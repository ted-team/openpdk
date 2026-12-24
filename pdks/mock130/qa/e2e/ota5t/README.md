# mock130_ota / ota5

Run `python3 verify.py` from this directory (supports `--backend auto|ted|oa`). Inside a relocated delivery tree, set `OPENPDK_SDK` to the matching SDK root first. Inspect [schematic.svg](schematic.svg), [layout.svg](layout.svg), and [pin order](ota5.sp). The bundled figures follow the same topology as the reference 5T fixture; live execution regenerates an isolated OA library and GDS scaled to this node.

Transistor sizing (saturated across all corners): `L = 0.52 µm`, differential pair `M1`/`M2` `W = 6.4 µm` (`8 × 0.8 µm`), current mirror `M3`/`M4` `W = 4.8 µm` (`4 × 1.2 µm`), tail source `M5` `W = 4.8 µm` (`8 × 0.6 µm`).

1.2 V supply, 0.75 V input common-mode, 0.5 V tail bias, 1 pF load, 27 °C. The gate requires TT, SS, and FF pre/post simulation to satisfy [cases.csv](cases.csv). Inspect `verification.json`, `layout.gds`, `ota5.pex.sp`, and signoff reports in the work directory. Uses physical `NTAP`/`PTAP` substrate contacts and `Vtie`-free xRC extraction with resistive DC paths to physical bulks. Results are for flow regression only and do not represent silicon-calibrated op-amp gain, phase margin, or tapeout signoff.
