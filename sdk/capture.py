"""Capture verified Virtuoso GUI screenshots and pre+post Spectre waveforms for E2E circuits."""
import cmath
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from . import delivery, ring, spectre
from .spec import check, load, supply
from .workspace import location

E2E_ASSETS = (
    "ota5_schematic.png",
    "ota5_layout.png",
    "ota5_waveforms.png",
    "ring5_schematic.png",
    "ring5_layout.png",
    "ring5_waveforms.png",
)

POST_PNG_METADATA = {
    "opdk_sim": "pre+post",
    "Description": "Calibre DRC/LVS/xRC verified pre+post",
}

# Canonical single-source aliases into sdk.ring (zero silent fallbacks).
_resolve_backend = ring.resolve_backend
_ring5_schematic_skill = ring.schematic_skill
_ring5_layout_oa_skill = ring.layout_oa_skill
_build_ring5_ted = ring.build_layout_ted
_attach_ring5_pins_skill = ring.attach_pins_skill


def _ensure_ota5_verified(pdk, work, *, backend="auto"):
    """Obtain verified OTA5 OA library + pre/post netlists; fail loudly on any build/PEX failure."""
    lib = pdk.name
    chosen = ring.resolve_backend(pdk, backend)
    ota_lib = f"{lib}_ota"
    ota_dir = (pdk / "qa/e2e/ota5t").resolve()
    saved_ota = ota_dir / ota_lib
    saved_pre = ota_dir / "ota5.sp"
    saved_post = ota_dir / "ota5.pex.sp"

    if (
        backend == "auto"
        and saved_ota.is_dir()
        and saved_pre.is_file()
        and saved_post.is_file()
    ):
        ota_lib_dir = work / ota_lib
        if ota_lib_dir.exists():
            shutil.rmtree(ota_lib_dir)
        shutil.copytree(saved_ota, ota_lib_dir)
        return ota_lib, ota_lib_dir, saved_pre, saved_post

    ota_work = work / "ota_verify"
    if ota_work.exists():
        shutil.rmtree(ota_work)
    env = dict(os.environ, OPENPDK_SDK=str(Path(__file__).resolve().parents[1]))
    proc = subprocess.run(
        [
            sys.executable,
            "-B",
            str(ota_dir / "verify.py"),
            "--backend",
            chosen,
            "--output",
            str(ota_work),
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=900,
    )
    if proc.returncode != 0:
        raise ValueError(
            f"ota5t verification failed for {lib} (backend={chosen}, rc={proc.returncode}):\n"
            f"{(proc.stdout + proc.stderr)[-4000:]}"
        )
    ota_lib_dir = ota_work / ota_lib
    ota_pre_sp = ota_work / "ota5.sp"
    ota_post_sp = ota_work / "ota5.pex.sp"
    check(ota_lib_dir.is_dir(), f"missing verified OTA5 OA library: {ota_lib_dir}")
    check(ota_pre_sp.is_file(), f"missing verified OTA5 schematic netlist: {ota_pre_sp}")
    check(ota_post_sp.is_file(), f"missing verified OTA5 xRC netlist: {ota_post_sp}")
    return ota_lib, ota_lib_dir, ota_pre_sp, ota_post_sp


def capture_virtuoso_views(pdk, spec, out_dir, work, *, backend="auto"):
    """Verify OTA5 & Ring5 (ERC/DRC/LVS/xRC/post-sim) and capture real Virtuoso GUI screenshots."""
    chosen = ring.resolve_backend(pdk, backend)
    work.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Obtain verified OTA5 OA library + verified ota5.sp / ota5.pex.sp
    ota_lib, ota_lib_dir, ota_pre_sp, ota_post_sp = _ensure_ota5_verified(
        pdk, work, backend=backend
    )

    # 2. Build AND verify Ring5 (ERC=(0,0) + DRC=0 + LVS=CORRECT + xRC PEX + negative controls + post Spectre)
    #    BEFORE exporting ring5_schematic.png or ring5_layout.png!
    ring_pre_rows = ring.simulate_pre(pdk / "qa/e2e/ring5")
    ring_ver = ring.build_and_verify(
        pdk, spec, work / "ring5_verify", backend=chosen, pre_rows=ring_pre_rows
    )
    check(
        ring.physical_ok({**ring_pre_rows, **ring_ver}, spec),
        f"ring5 physical verification gate failed for {pdk.name} ({chosen})",
    )
    ring_lib = ring_ver["oa_lib"]
    ring_lib_dir = ring_ver["oa_lib_dir"]
    kit = ring_ver["kit_dir"]

    cds_root = subprocess.check_output(["cds_root", "virtuoso"], text=True).strip()
    (work / "cds.lib").write_text(
        f"DEFINE basic {cds_root}/tools/dfII/etc/cdslib/basic\n"
        f"INCLUDE {kit}/oa/cds.lib\n"
        f"DEFINE {ota_lib} {ota_lib_dir}\n"
        f"DEFINE {ring_lib} {ring_lib_dir}\n"
    )

    skill = f"""procedure(opdkCapture()
 let((w)
  w=hiOpenWindow(?bBox list(0:0 1400:1000) ?type "graphics")
  geOpen(?window w ?lib "{ota_lib}" ?cell "ota5" ?view "schematic" ?viewType "schematic" ?mode "r")
  w~>drawAxesOn=nil
  hiZoomAbsoluteScale(w 0.92)
  hiRedraw(w)
  hiExportImage(?fileName "{(out_dir / 'ota5_schematic.png').resolve()}" ?exportRegion 'entireDesign ?width 1400 ?height 960 ?window w ?fileType "PNG")

  geOpen(?window w ?lib "{ota_lib}" ?cell "ota5" ?view "layout" ?viewType "maskLayout" ?mode "r")
  w~>stopLevel=32
  w~>drawAxesOn=nil
  hiZoomAbsoluteScale(w 0.94)
  hiRedraw(w)
  hiExportImage(?fileName "{(out_dir / 'ota5_layout.png').resolve()}" ?exportRegion 'entireDesign ?width 1120 ?height 1260 ?window w ?fileType "PNG")

  geOpen(?window w ?lib "{ring_lib}" ?cell "ring5" ?view "schematic" ?viewType "schematic" ?mode "r")
  w~>drawAxesOn=nil
  hiZoomAbsoluteScale(w 0.92)
  hiRedraw(w)
  hiExportImage(?fileName "{(out_dir / 'ring5_schematic.png').resolve()}" ?exportRegion 'entireDesign ?width 1500 ?height 820 ?window w ?fileType "PNG")

  geOpen(?window w ?lib "{ring_lib}" ?cell "ring5" ?view "layout" ?viewType "maskLayout" ?mode "r")
  w~>stopLevel=32
  w~>drawAxesOn=nil
  hiZoomAbsoluteScale(w 0.94)
  hiRedraw(w)
  hiExportImage(?fileName "{(out_dir / 'ring5_layout.png').resolve()}" ?exportRegion 'entireDesign ?width 1500 ?height 920 ?window w ?fileType "PNG")

  hiCloseWindow(w)
  printf("CAPTURE_OK\\n")
 ))
opdkCapture()
exit()
"""
    (work / "capture.il").write_text(skill)
    with (work / "virtuoso.console").open("w") as out:
        proc = subprocess.run(
            [
                "virtuoso",
                "-nocdsinit",
                "-nograph",
                "-replay",
                "capture.il",
                "-log",
                "capture.log",
            ],
            cwd=work,
            stdout=out,
            stderr=subprocess.STDOUT,
            timeout=180,
        )
    log = (work / "capture.log").read_text(errors="replace")
    check(
        proc.returncode == 0 and "CAPTURE_OK" in log and "*Error*" not in log,
        f"Virtuoso capture failed: {work / 'capture.log'}",
    )
    for fn in (
        "ota5_schematic.png",
        "ota5_layout.png",
        "ring5_schematic.png",
        "ring5_layout.png",
    ):
        check(
            (out_dir / fn).is_file() and (out_dir / fn).stat().st_size > 1000,
            f"missing or empty capture {fn}",
        )
    return dict(
        backend=chosen,
        ota_pre_sp=ota_pre_sp,
        ota_post_sp=ota_post_sp,
        ring_post_sp=ring_ver["ring5_pex_sp"],
        ring_verify=ring_ver,
    )


def _setup_matplotlib():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams["font.sans-serif"] = [
        "WenQuanYi Micro Hei",
        "WenQuanYi Zen Hei",
        "DejaVu Sans",
    ]
    plt.rcParams["axes.unicode_minus"] = False
    return plt


def _read_sweep(path, x_candidates, y_name):
    for x_name in x_candidates:
        try:
            rows = spectre.read(path, [x_name, y_name])
            return [r[0] for r in rows], [r[1] for r in rows]
        except ValueError:
            continue
    raise ValueError(f"cannot find {x_candidates}/{y_name} in {path}")


def capture_waveforms(
    pdk,
    spec,
    out_dir,
    work,
    *,
    ota_pre_sp=None,
    ota_post_sp=None,
    ring_post_sp=None,
    backend="auto",
):
    """Run real pre + post Spectre simulations for ota5 and ring5 and plot verified waveform PNGs."""
    plt = _setup_matplotlib()
    sim_dir = work / "sim"
    sim_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    vdd = supply(spec)
    bench = spec.get("testbench") or {}
    bias = bench.get("bias_V", 0.59 if pdk.name == "mini" else 0.63)
    cm = bench.get("cm_V", 0.85 if pdk.name == "mini" else 1.05)

    models_dir = (delivery.oa_dir(pdk) / "models/spectre").resolve()

    # Never silently skip post-layout netlists! Generate & verify if not already passed in.
    if ota_pre_sp is None or ota_post_sp is None:
        _, _, ota_pre_sp, ota_post_sp = _ensure_ota5_verified(
            pdk, work / "ota_wf_ensure", backend=backend
        )
    ota_pre_sp = Path(ota_pre_sp).resolve()
    ota_post_sp = Path(ota_post_sp).resolve()
    check(ota_pre_sp.is_file(), f"missing OTA5 pre-layout netlist: {ota_pre_sp}")
    check(ota_post_sp.is_file(), f"missing OTA5 post-layout PEX netlist: {ota_post_sp}")

    hdr_match = re.search(r"^\.subckt\s+OTA5\s+(.*)$", ota_post_sp.read_text(), re.M | re.I)
    check(hdr_match is not None, f"missing .subckt OTA5 in {ota_post_sp}")
    post_pins = " ".join(
        "0" if n.upper() == "VSS" else n.lower() for n in hdr_match[1].split()
    )

    if ring_post_sp is None:
        ring_pre_check = ring.simulate_pre(pdk / "qa/e2e/ring5")
        ring_ver = ring.build_and_verify(
            pdk,
            spec,
            work / "ring_wf_ensure",
            backend=ring.resolve_backend(pdk, backend),
            pre_rows=ring_pre_check,
        )
        ring_post_sp = ring_ver["ring5_pex_sp"]
    ring_post_sp = Path(ring_post_sp).resolve()
    check(ring_post_sp.is_file(), f"missing Ring5 post-layout PEX netlist: {ring_post_sp}")

    colors = {"tt": "#0b6bcb", "ff": "#0a8754", "ss": "#c83e37"}
    ota_data = {}
    cwd = os.getcwd()
    try:
        os.chdir(sim_dir)
        for corner in ("tt", "ff", "ss"):
            ota_data[corner] = {}
            variants = [
                ("pre", ota_pre_sp, "inn inp out vbias vdd 0"),
                ("post", ota_post_sp, post_pins),
            ]
            for tag, net_path, pins in variants:
                deck = (
                    spectre.header(str(models_dir / f"{corner}.scs"))
                    + f"""include "{net_path}"
Vdd (vdd 0) vsource dc={vdd:g}
Vb (vbias 0) vsource dc={bias:g}
Vp (inp 0) vsource dc={cm:g} mag=0.5
Vn (inn 0) vsource dc={cm:g} mag=0.5 phase=180
Xamp ({pins}) ota5
CL (out 0) capacitor c=1p
save out
ac_resp ac start=10 stop=1G dec=40
dc_xfer dc dev=Vp param=dc start={cm - 0.025:g} stop={cm + 0.025:g} step=0.0005
"""
                )
                name = f"ota_{corner}_{tag}"
                Path(name + ".scs").write_text(deck)
                with open(name + ".log", "w") as logf:
                    proc = subprocess.run(
                        [
                            "spectre",
                            name + ".scs",
                            "-format",
                            "psfascii",
                            "-raw",
                            name + ".raw",
                        ],
                        stdout=logf,
                        stderr=subprocess.STDOUT,
                        timeout=120,
                    )
                if proc.returncode != 0:
                    raise ValueError(
                        f"Spectre {name} failed:\n{Path(name + '.log').read_text(errors='replace')[-2000:]}"
                    )
                freqs, ac_y = _read_sweep(Path(name + ".raw/ac_resp.ac"), ("freq",), "out")
                gain_db = [20.0 * math.log10(max(abs(z), 1e-12)) for z in ac_y]
                phase_deg = [math.degrees(cmath.phase(z)) for z in ac_y]
                vds, vouts = _read_sweep(
                    Path(name + ".raw/dc_xfer.dc"), ("dc", "Vp:dc"), "out"
                )
                ugf_mhz = (
                    10
                    ** spectre.crossing(
                        [(math.log10(f), g_v) for f, g_v in zip(freqs, gain_db)],
                        0.0,
                        False,
                    )
                    / 1e6
                )
                ota_data[corner][tag] = dict(
                    freqs=freqs,
                    gain_db=gain_db,
                    phase_deg=phase_deg,
                    vds=[(x - cm) * 1e3 for x in vds],
                    vouts=vouts,
                    a0=gain_db[0],
                    ugf_mhz=ugf_mhz,
                )
    finally:
        os.chdir(cwd)

    fig, axes = plt.subplots(1, 3, figsize=(15.4, 4.9), dpi=150)
    fig.patch.set_facecolor("#ffffff")
    for corner in ("tt", "ff", "ss"):
        c = colors[corner]
        pre = ota_data[corner]["pre"]
        post = ota_data[corner]["post"]
        axes[0].semilogx(
            pre["freqs"],
            pre["gain_db"],
            color=c,
            lw=2.0,
            label=f"{corner.upper()} pre ({pre['a0']:.1f} dB, {pre['ugf_mhz']:.2f} MHz)",
        )
        axes[0].semilogx(
            post["freqs"],
            post["gain_db"],
            color=c,
            lw=1.6,
            ls="--",
            label=f"{corner.upper()} post ({post['a0']:.1f} dB, {post['ugf_mhz']:.2f} MHz)",
        )
        axes[1].semilogx(
            pre["freqs"], pre["phase_deg"], color=c, lw=2.0, label=f"{corner.upper()} pre"
        )
        axes[1].semilogx(
            post["freqs"],
            post["phase_deg"],
            color=c,
            lw=1.6,
            ls="--",
            label=f"{corner.upper()} post",
        )
        axes[2].plot(
            pre["vds"], pre["vouts"], color=c, lw=2.0, label=f"{corner.upper()} pre"
        )
        axes[2].plot(
            post["vds"],
            post["vouts"],
            color=c,
            lw=1.6,
            ls="--",
            label=f"{corner.upper()} post",
        )

    axes[0].axhline(0.0, color="#64748b", lw=1.0, ls=":")
    axes[0].set_title(f"{pdk.name} OTA5 AC Magnitude (1 pF, Pre vs Post)")
    axes[0].set_xlabel("Frequency (Hz)")
    axes[0].set_ylabel("Gain (dB)")
    axes[0].grid(True, which="both", alpha=0.3)
    axes[0].legend(fontsize=7.2, loc="lower left", framealpha=0.92)

    axes[1].axhline(-90.0, color="#64748b", lw=1.0, ls=":")
    axes[1].set_title("AC Phase Response (Pre vs Post)")
    axes[1].set_xlabel("Frequency (Hz)")
    axes[1].set_ylabel("Phase (°)")
    axes[1].grid(True, which="both", alpha=0.3)
    axes[1].legend(fontsize=7.5, ncol=2, loc="lower left", framealpha=0.92)

    axes[2].axvline(0.0, color="#64748b", lw=1.0, ls=":")
    axes[2].set_title("DC Differential Transfer (Pre vs Post)")
    axes[2].set_xlabel("Differential Input Vinp − Vinn (mV)")
    axes[2].set_ylabel("Output Voltage Vout (V)")
    axes[2].set_ylim(-0.05, vdd + 0.1)
    axes[2].grid(True, alpha=0.3)
    axes[2].legend(fontsize=7.5, ncol=2, loc="lower right", framealpha=0.92)

    fig.tight_layout()
    fig.savefig(out_dir / "ota5_waveforms.png", dpi=150, metadata=POST_PNG_METADATA)
    plt.close(fig)

    # Ring5 pre + post transient waveforms (apples-to-apples 5 fF/stage and 20 fF/stage across TT/FF/SS)
    pre_rows, pre_waves = ring.simulate_pre(
        pdk / "qa/e2e/ring5", loads=(5, 20), corners=("tt", "ff", "ss"), return_waves=True
    )
    post_rows, post_waves = ring.simulate_post(
        pdk,
        spec,
        ring_post_sp,
        sim_dir / "ring_post",
        pre_rows=pre_rows,
        loads=(5, 20),
        corners=("tt", "ff", "ss"),
        return_waves=True,
    )

    fig, axes = plt.subplots(1, 2, figsize=(15.4, 5.0), dpi=150)
    fig.patch.set_facecolor("#ffffff")
    for ax, load_ff, title in [
        (axes[0], 5, f"{pdk.name} 5-Stage Ring Oscillator · 5 fF/stage (Pre vs Post)"),
        (axes[1], 20, f"{pdk.name} 5-Stage Ring Oscillator · 20 fF/stage (Pre vs Post)"),
    ]:
        tt_pre_key = f"tt_{load_ff}"
        tt_period_s = 1.0 / (pre_rows[tt_pre_key]["freq_GHz"] * 1e9)
        t_end = pre_waves[tt_pre_key][0][-1]
        t_win = max(3.5 * tt_period_s, 0.5e-9)
        t_start = max(0.0, t_end - t_win)
        for corner in ("tt", "ff", "ss"):
            key = f"{corner}_{load_ff}"
            c = colors[corner]
            pts_pre = [
                (t * 1e9, v)
                for t, v in zip(*pre_waves[key])
                if t >= t_start
            ]
            pts_post = [
                (t * 1e9, v)
                for t, v in zip(*post_waves[key])
                if t >= t_start
            ]
            m_pre = pre_rows[key]
            m_post = post_rows[key]
            ax.plot(
                [p[0] for p in pts_pre],
                [p[1] for p in pts_pre],
                color=c,
                lw=1.8,
                label=f"{corner.upper()} pre: {m_pre['freq_GHz']:.3f} GHz ({m_pre['delay_ps']:.1f} ps)",
            )
            ax.plot(
                [p[0] for p in pts_post],
                [p[1] for p in pts_post],
                color=c,
                lw=1.4,
                ls="--",
                label=f"{corner.upper()} post: {m_post['freq_GHz']:.3f} GHz ({m_post['delay_ps']:.1f} ps)",
            )
        ax.axhline(vdd / 2.0, color="#64748b", lw=0.9, ls=":")
        ax.set_title(title)
        ax.set_xlabel("Time (ns)")
        ax.set_ylabel("Node Voltage V(x0) (V)")
        ax.set_ylim(-0.08, vdd * 1.42)
        ax.grid(True, alpha=0.3)
        ax.legend(fontsize=7.2, ncol=2, loc="upper center", framealpha=0.94)
    fig.tight_layout()
    fig.savefig(out_dir / "ring5_waveforms.png", dpi=150, metadata=POST_PNG_METADATA)
    plt.close(fig)


def run(pdk, *, out_dir=None, backend="auto"):
    """Verify & capture all 6 real E2E screenshots (schematic, layout, pre+post waveforms) for a PDK."""
    spec = load(pdk / "requests")
    check(
        (pdk / "qa/e2e/ota5t/build.py").is_file()
        and (pdk / "qa/e2e/ring5/ring5.scs").is_file(),
        f"{pdk.name} does not contain ota5t/ring5 E2E fixtures",
    )
    target = Path(out_dir) if out_dir else (pdk / "manual/e2e")
    target.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="capture-", dir=location(pdk, "runs")))
    try:
        meta = capture_virtuoso_views(pdk, spec, target, work, backend=backend)
        capture_waveforms(
            pdk,
            spec,
            target,
            work,
            ota_pre_sp=meta["ota_pre_sp"],
            ota_post_sp=meta["ota_post_sp"],
            ring_post_sp=meta["ring_post_sp"],
            backend=backend,
        )
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return [target / fn for fn in E2E_ASSETS]
