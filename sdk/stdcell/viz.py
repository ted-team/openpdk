"""High-Resolution Color-Coded GDSII Layout PNG Visualizer (for Human & AI VLM Inspection)."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional, Tuple

import klayout.db as db
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.collections import PatchCollection
from matplotlib.patches import Polygon as MplPolygon, Rectangle

from .tech import CellArch, TechProfile

# OpenPDK-inspired high-contrast dark-theme layer styles: (facecolor, edgecolor, alpha, hatch, zorder)
_LAYER_STYLE: Dict[str, Tuple[str, str, float, Optional[str], int]] = {
    "NW":  ("#2e6f40", "#45b060", 0.16, "///", 1),
    "NP":  ("#1f9d55", "#34d399", 0.12, None,  2),
    "PP":  ("#c2410c", "#fb923c", 0.12, None,  2),
    "OD":  ("#22c55e", "#86efac", 0.48, None,  3),
    "PO":  ("#ef4444", "#fca5a5", 0.68, None,  4),
    "M1":  ("#3b82f6", "#93c5fd", 0.58, None,  5),
    "CT":  ("#fde047", "#ffffff", 0.95, None,  6),
    "V1":  ("#f97316", "#ffffff", 0.95, None,  7),
    "M2":  ("#c084fc", "#f3e8ff", 0.62, "\\\\", 8),
    "V2":  ("#2dd4bf", "#ffffff", 0.92, None,  9),
    "M3":  ("#06b6d4", "#67e8f9", 0.62, None, 10),
    "V3":  ("#fbbf24", "#ffffff", 0.92, None, 11),
    "M4":  ("#f59e0b", "#fde68a", 0.68, None, 12),
    "PRB": ("none",    "#e2e8f0", 1.00, None, 13),
}


def render_cell_png(
    gds_path: str | Path,
    cell_name: str,
    tech: TechProfile,
    out_png: str | Path,
    arch: Optional[CellArch] = None,
    title: Optional[str] = None,
) -> Path:
    """Render a GDS cell to a crisp, annotated PNG image."""
    lay = db.Layout()
    lay.read(str(gds_path))
    cell = lay.cell(cell_name)
    if cell is None:
        raise ValueError(f"Cell {cell_name!r} not found in {gds_path}")
    cell.flatten(-1, True)

    bb = cell.bbox()
    dbu = lay.dbu
    xmin, ymin = bb.left * dbu, bb.bottom * dbu
    xmax, ymax = bb.right * dbu, bb.top * dbu
    w_span = max(1.0, xmax - xmin)
    h_span = max(1.0, ymax - ymin)

    fig_w = max(5.0, min(14.0, 4.5 * (w_span / h_span) + 2.2))
    fig_h = 5.4
    fig, ax = plt.subplots(figsize=(fig_w, fig_h), dpi=180)
    fig.patch.set_facecolor("#0f172a")
    ax.set_facecolor("#0f172a")

    # Optional faint routing grid overlay
    if arch is not None:
        for y in arch.m1_tracks_y:
            ax.axhline(y, color="#334155", linewidth=0.4, linestyle=":", zorder=0)

    # Draw layers in explicit z-order
    draw_order = ["NW", "NP", "PP", "OD", "PO", "M1", "CT", "V1", "M2", "PRB"]
    for lname in draw_order:
        if lname not in tech.layers:
            continue
        gl, gd = tech.layers[lname]
        li = lay.find_layer(gl, gd)
        if li is None:
            continue
        fc, ec, alpha, hatch, zo = _LAYER_STYLE[lname]
        for sh in cell.shapes(li).each():
            if sh.is_box():
                b = sh.box
                rect = Rectangle(
                    (b.left * dbu, b.bottom * dbu),
                    (b.right - b.left) * dbu,
                    (b.top - b.bottom) * dbu,
                    facecolor=fc,
                    edgecolor=ec,
                    alpha=alpha,
                    hatch=hatch,
                    linewidth=1.1 if lname == "PRB" else 0.7,
                    linestyle="--" if lname == "PRB" else "-",
                    zorder=zo,
                )
                ax.add_patch(rect)
            elif sh.is_polygon():
                poly = sh.polygon
                pts = [(pt.x * dbu, pt.y * dbu) for pt in poly.each_point_hull()]
                patch = MplPolygon(
                    pts,
                    closed=True,
                    facecolor=fc,
                    edgecolor=ec,
                    alpha=alpha,
                    hatch=hatch,
                    linewidth=0.7,
                    zorder=zo,
                )
                ax.add_patch(patch)

    # Draw pin labels
    for lname in ("M1", "M2"):
        if lname not in tech.label_layers:
            continue
        li = lay.find_layer(*tech.label_layers[lname])
        if li is None:
            continue
        for sh in cell.shapes(li).each():
            if sh.is_text():
                t = sh.text
                ax.text(
                    t.x * dbu,
                    t.y * dbu,
                    t.string,
                    color="#ffffff",
                    fontsize=8.5,
                    fontweight="bold",
                    ha="center",
                    va="center",
                    bbox=dict(boxstyle="round,pad=0.18", facecolor="#020617", edgecolor="#38bdf8", alpha=0.85, lw=0.7),
                    zorder=12,
                )

    pad_x = 0.08 * w_span + 0.25
    pad_y = 0.08 * h_span + 0.25
    ax.set_xlim(xmin - pad_x, xmax + pad_x)
    ax.set_ylim(ymin - pad_y, ymax + pad_y)
    ax.set_aspect("equal", adjustable="box")
    ax.tick_params(colors="#94a3b8", labelsize=7.5)
    for sp in ax.spines.values():
        sp.set_color("#334155")
    ax.set_xlabel("X (µm)", color="#cbd5e1", fontsize=8.5)
    ax.set_ylabel("Y (µm)", color="#cbd5e1", fontsize=8.5)
    ax.set_title(title or f"{tech.name} :: {cell_name}", color="#f8fafc", fontsize=10.5, fontweight="bold")

    # Compact legend outside right
    legend_handles = []
    for lname in ("NW", "OD", "PO", "CT", "M1", "V1", "M2", "PRB"):
        fc, ec, alpha, _, _ = _LAYER_STYLE[lname]
        legend_handles.append(
            Rectangle((0, 0), 1, 1, facecolor=fc, edgecolor=ec, alpha=min(1.0, alpha + 0.25), label=lname)
        )
    ax.legend(
        handles=legend_handles,
        loc="upper left",
        bbox_to_anchor=(1.01, 1.0),
        frameon=True,
        facecolor="#1e293b",
        edgecolor="#475569",
        labelcolor="#f1f5f9",
        fontsize=7.5,
    )

    p = Path(out_png)
    p.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(str(p), bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)
    return p


def render_chip_png(
    gds_path: str | Path,
    cell_name: str,
    tech: TechProfile,
    out_png: str | Path,
    title: Optional[str] = None,
    crop_um: Optional[Tuple[float, float, float, float]] = None,
    show_labels: bool = False,
) -> Path:
    """Fast PatchCollection renderer for full-chip M1-M4 + stdcell GDS (and zoomed detail crops)."""
    lay = db.Layout()
    lay.read(str(gds_path))
    cell = lay.cell(cell_name)
    if cell is None:
        raise ValueError(f"Cell {cell_name!r} not found in {gds_path}")
    cell.flatten(-1, True)

    bb = cell.bbox()
    dbu = lay.dbu
    if crop_um is not None:
        xmin, ymin, xmax, ymax = crop_um
    else:
        xmin, ymin = bb.left * dbu, bb.bottom * dbu
        xmax, ymax = bb.right * dbu, bb.top * dbu
    w_span = max(1.0, xmax - xmin)
    h_span = max(1.0, ymax - ymin)
    crop_box = db.Box(int(xmin / dbu) - 100, int(ymin / dbu) - 100, int(xmax / dbu) + 100, int(ymax / dbu) + 100)

    fig_w = max(7.5, min(12.0, 8.0 * (w_span / h_span) + 2.0))
    fig_h = 8.0
    fig, ax = plt.subplots(figsize=(fig_w, fig_h), dpi=200)
    fig.patch.set_facecolor("#0b1120")
    ax.set_facecolor("#0b1120")

    is_zoom = crop_um is not None
    draw_order = (
        ["NW", "OD", "PO", "CT", "M1", "V1", "M2", "V2", "M3", "V3", "M4"]
        if is_zoom
        else ["NW", "OD", "PO", "M1", "M2", "M3", "M4"]
    )
    for lname in draw_order:
        if lname not in tech.layers or lname not in _LAYER_STYLE:
            continue
        gl, gd = tech.layers[lname]
        li = lay.find_layer(gl, gd)
        if li is None:
            continue
        fc, ec, alpha, _, zo = _LAYER_STYLE[lname]
        patches = []
        for sh in cell.shapes(li).each_overlapping(crop_box):
            if sh.is_box():
                b = sh.box
                patches.append(Rectangle((b.left * dbu, b.bottom * dbu), (b.right - b.left) * dbu, (b.top - b.bottom) * dbu))
            elif sh.is_polygon():
                pts = [(pt.x * dbu, pt.y * dbu) for pt in sh.polygon.each_point_hull()]
                patches.append(MplPolygon(pts, closed=True))
        if not patches:
            continue
        lw = (0.35 if is_zoom else 0.12) if lname in ("M1", "M2", "M3", "M4", "PO") else 0.05
        pc = PatchCollection(
            patches,
            facecolor=fc,
            edgecolor=ec if is_zoom else "none",
            alpha=alpha if is_zoom else min(0.85, alpha + 0.10),
            linewidth=lw,
            zorder=zo,
        )
        ax.add_collection(pc)

    if show_labels:
        for lname in ("M2", "M3", "M4"):
            if lname not in tech.label_layers:
                continue
            li = lay.find_layer(*tech.label_layers[lname])
            if li is None:
                continue
            for sh in cell.shapes(li).each_overlapping(crop_box):
                if sh.is_text():
                    t = sh.text
                    ax.text(
                        t.x * dbu, t.y * dbu, t.string,
                        color="#f8fafc", fontsize=5.5, fontweight="bold",
                        ha="center", va="center", zorder=15,
                    )

    pad_x = 0.03 * w_span if not is_zoom else 0.01 * w_span
    pad_y = 0.03 * h_span if not is_zoom else 0.01 * h_span
    ax.set_xlim(xmin - pad_x, xmax + pad_x)
    ax.set_ylim(ymin - pad_y, ymax + pad_y)
    ax.set_aspect("equal", adjustable="box")
    ax.tick_params(colors="#94a3b8", labelsize=8)
    for sp in ax.spines.values():
        sp.set_color("#334155")
    ax.set_xlabel("X (µm)", color="#cbd5e1", fontsize=9)
    ax.set_ylabel("Y (µm)", color="#cbd5e1", fontsize=9)
    ax.set_title(title or f"{tech.name} :: {cell_name}", color="#f8fafc", fontsize=11, fontweight="bold")

    legend_handles = [
        Rectangle((0, 0), 1, 1, facecolor=_LAYER_STYLE[ln][0], edgecolor=_LAYER_STYLE[ln][1], alpha=0.85, label=ln)
        for ln in draw_order if ln in _LAYER_STYLE
    ]
    ax.legend(
        handles=legend_handles, loc="upper left", bbox_to_anchor=(1.01, 1.0),
        frameon=True, facecolor="#1e293b", edgecolor="#475569", labelcolor="#f1f5f9", fontsize=8,
    )
    p = Path(out_png)
    p.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(str(p), bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)
    return p
