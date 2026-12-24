# mini_ota / ota5

Run `python3 verify.py` from this directory (defaults to `--backend auto`: uses TED when `ted/` and a local TED runtime are available, otherwise falls back to pure Virtuoso OA generation). You can also explicitly pass `--backend ted`, `--backend oa`, or `--saved` (to verify the bundled pre-built `mini_ota` library directly). Inside a relocated delivery tree, set `OPENPDK_SDK` to the matching SDK root first.

## Layout Architecture

Both backends follow standard analog IC layout practices:

- **Top PMOS current mirror (`M3`/`M4`, `W = 6 µm`, `4 × 1.5 µm`, `L = 0.54 µm`)**: ABBA common-centroid, continuous shared source/drain diffusion (`D | M4a | M3a | M3b | M4b | D`), double-via `M2` bus; outer dummy gates face upward toward the top `NTAP` guardring while active gates face downward toward the differential pair; enclosed by a four-sided closed standard `M1` `NTAP` + continuous `NW` guardring.
- **Middle NMOS differential pair (`M1`/`M2`, `W = 8 µm`, `8 × 1.0 µm`, `L = 0.54 µm`)**: 2D common-centroid symmetry (TED path uses `DifferentialPair(type="type3")`; OA fallback uses dual-row shared `tail` diffusion + mirrored `M2`/`M3` cross-coupling + outer dummies), enclosed by a four-sided closed standard `M1` `PTAP` guardring.
- **Bottom NMOS tail current source (`M5`, `W = 6 µm`, `8 × 0.75 µm`, `L = 0.54 µm`)**: 8-finger continuous shared diffusion + outer dummies + double-via `tail` interconnect, enclosed by a four-sided closed standard `M1` `PTAP` guardring.
- **Power rails, compact packing, and interconnect**: Full-height vertical `M3` power rails on the left (`VDD`) and right (`VSS`), three guardrings packed at minimum DRC spacing with zero `M1` cross-bridges between guardrings, every supply tie connected locally via double-cut `M1→V1→M2→V2→M3` to the side rails, 100% double-or-more `V1`/`V2` vias across the layout, and port labels placed directly on existing metal with no protruding square pin pads.

## Acceptance Conditions

1.2 V supply, 0.85 V input common-mode, 0.59 V tail bias, 1 pF load, 27 °C. Verification covers all 44 Calibre DRC rules (0 violations), `VIRTUAL CONNECT`-free Calibre LVS against the 5-transistor schematic (`CORRECT`), 8-net symmetric Calibre xRC with `Vtie`-free physical bulk DC paths, TT/SS/FF pre- and post-layout simulation, and 5 fault/sensitivity controls (see [cases.csv](cases.csv), [schematic.svg](schematic.svg), [layout.svg](layout.svg), and [ota5.sp](ota5.sp)). Results are for flow regression only and do not represent silicon-calibrated op-amp gain, phase margin, or tapeout signoff.
