# Five-Stage CMOS Ring Oscillator

Run `python3 verify.py` from this directory for full pre-layout and physical verification (0-ERC OA schematic, TED/OA layout, 0-violation Calibre DRC, `CORRECT` Calibre LVS, 7-net Calibre xRC with physical bulk DC path audit, 4 negative controls, and three-corner 5 / 20 fF/stage post-layout simulation). Pass `--backend ted|oa` to enforce a specific layout backend (no silent fallback), `--work <dir>` to keep intermediate layouts and netlists, `--output results.json` to write JSON results, or `--pre-only` to run schematic pre-layout simulation only.

Supply 0.9 V, 27 °C, SVT devices, NMOS/PMOS widths 0.8 / 0.96 µm (`nf=2`), gate length 0.03 µm. Each stage drives the next plus an explicit 5 fF or 20 fF load (applied identically in pre- and post-layout simulation). 32 ns transient, interpolated at `VDD/2` crossings, averaged over the last 8 complete periods; average per-stage delay is `1 / (10 * f)`. The layout uses continuous top `NTAP` (`VDD`) and bottom `PTAP` (`VSS`) physical substrate rails with no virtual bulk voltage sources.

[Acceptance criteria](cases.csv) verify frequency and waveform quality against [targets.json](targets.json) alongside corner/load ordering, physical DRC/LVS/xRC, and pre-to-post frequency slowdown consistency.
