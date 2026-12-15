"""Sensitivity-study renderer — grid of dual-axis line charts.

Layout rules
------------
- n ≤ 4        → one row of n panels.
- n > 4, n%3=0 → ceil(n/3) rows × 3 columns  (preferred).
- n > 4, n%2=0 → ceil(n/2) rows × 2 columns.
- otherwise    → ValueError.
- Explicit panel_cols > 1 selects an evenly divisible grid.

Each plotting area is square. Automatic height is measured from the grid and
its text; the exported total width is ``cfg.width_pt`` (default 240 pt).

Axis conventions
----------------
- Left y-axis: red tick labels and axis title; title at the row's left edge.
- Right y-axis: blue tick labels and axis title; title at the row's right edge.
- All spines are black, including the top spine.
- Bottom x-axis: categorical labels, optional quantity name and panel caption.
- Both y-axes share the same number of ticks; tick padding is identical on
  both sides so every tick sits at the same fractional height → gridlines
  at left-tick positions coincide exactly with right-tick positions.
- Horizontal gray dashed gridlines at every left tick level (zorder=0).

Legend
------
Multi-panel grids use built-in shared group legends above their rows. Group
line styles cycle through solid, dashed, and dotted. Additional metric keys
are drawn automatically for supported mixed bar/line grids.
"""

from __future__ import annotations

import math
import warnings
from typing import List, Tuple

import numpy as np
import matplotlib.pyplot as plt
import matplotlib.ticker as _mticker
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.path import Path as _MPath
from matplotlib.transforms import Bbox
from golden_ratio_plot.config import PT_PER_INCH, PlotConfig
from golden_ratio_plot.reader import SensitivityData
from golden_ratio_plot.renderer.base import BaseRenderer

# ── Constants ─────────────────────────────────────────────────────────────────

_LEFT_COLOR  = "#EE3311"   # vivid vermilion red
_RIGHT_COLOR = "#0099DD"   # vivid sky blue
_LEGEND_COLOR = "#009E73"  # high-contrast green for encoding legends
_BAR_COLORS = ["#F26B4F", "#F4A261", "#6AAE75"]
_GRID_COLOR  = "#aaaaaa"
_GRID_ALPHA  = 0.75
_GRID_LW     = 0.5

# Line styles for distinguishing multiple groups (max 3).
_LINE_STYLES: List[str] = ["-", "--", ":"]
_SINGLE_AXIS_COLORS: List[str] = ["#1D4ED8", "#0F766E", "#D97706", "#B91C1C"]
_SINGLE_AXIS_MARKERS: List[str] = ["s", "o", "^", "D"]
_ASYMPTOTE_COLOR = "#DC2626"


def _is_asymptote_group(name: str) -> bool:
    low = name.strip().lower()
    return (
        low.startswith("asymp")
        or low.startswith("ideal")
        or low.startswith("bound")
        or low.startswith("ref")
        or low.startswith("o(")
    )

# Narrow vertical rectangle used as the interpolated-point marker.
# Coordinates are in marker units (scaled by markersize).
# Square marker: width = height = ±0.08 (in normalized marker coordinates)
_RECT_MARKER = _MPath(
    [(-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5), (-0.5, -0.5)],
    [_MPath.MOVETO, _MPath.LINETO, _MPath.LINETO, _MPath.LINETO, _MPath.CLOSEPOLY],
)

# Fraction of one tick-step added as padding above and below the tick range.
# No padding: the outermost ticks sit exactly at the axis boundaries so that
# gridlines touch both the top and bottom edges of every panel.
_Y_PAD = 0.0


# ── Grid layout ───────────────────────────────────────────────────────────────

def _determine_grid(n: int, preferred_cols: int = 0) -> Tuple[int, int]:
    """Return (n_cols, n_rows) for *n* sensitivity panels.

    Raises
    ------
    ValueError
        If n > 4 and is neither divisible by 3 nor by 2.
    """
    if n <= 0:
        raise ValueError("Need at least one panel.")
    if preferred_cols > 1:
        if n % preferred_cols != 0:
            raise ValueError(
                f"{n} panels cannot be evenly arranged into "
                f"{preferred_cols} columns."
            )
        return preferred_cols, n // preferred_cols
    if n <= 4:
        return n, 1
    if n % 3 == 0:
        return 3, n // 3
    if n % 2 == 0:
        return 2, n // 2
    raise ValueError(
        f"{n} panels: cannot arrange in a grid. "
        "For n > 4, n must be divisible by 3 (preferred) or by 2."
    )


# ── Scale helpers ─────────────────────────────────────────────────────────────

def _nice_step(rough: float) -> float:
    """Round *rough* step UP to the nearest {1, 2, 2.5, 5} × 10^n."""
    if rough <= 0:
        return 1.0
    exp = math.floor(math.log10(rough))
    frac = rough / (10.0 ** exp)
    if frac <= 1.0:
        nice = 1.0
    elif frac <= 2.0:
        nice = 2.0
    elif frac <= 2.5:
        nice = 2.5
    elif frac <= 5.0:
        nice = 5.0
    else:
        nice = 1.0
        exp += 1
    return nice * (10.0 ** exp)


def _axis_scale(
    values: List[float],
    n_target: int = 6,
    stable: bool = False,
) -> Tuple[float, float, List[float], float]:
    """Return *(y_min, y_max, ticks, step)* with exactly *n_target* ticks.

    Boundaries are snapped **outward** to the order-of-magnitude of the data
    span (e.g. span 0.13 → round to nearest 0.1; span 19 → nearest 10).
    The step is then ``(nice_max − nice_min) / (n_target − 1)``, which
    divides exactly with no over-stretching.  Axis limits equal the first and
    last tick (no extra padding) so gridlines touch both edges.

    When *stable* is ``True`` the effective span is widened to 10× the actual
    data span (centred on the data midpoint), making tiny variations appear as
    a nearly-flat line — visually demonstrating the metric's stability.
    """
    d_min, d_max = min(values), max(values)
    data_span = d_max - d_min

    if stable and data_span > 1e-12:
        d_center = (d_min + d_max) / 2.0
        expanded = data_span * 10.0
        d_min = d_center - expanded / 2.0
        d_max = d_center + expanded / 2.0
        data_span = expanded

    if data_span < 1e-12 and stable:
        center = d_min
        data_span = max(abs(center) * 0.002, 0.01)
        d_min = center - data_span / 2.0
        d_max = center + data_span / 2.0

    if data_span < 1e-12:
        mag = abs(d_min) if abs(d_min) > 1e-12 else 1.0
        scale = _nice_step(mag / max(n_target - 1, 1))
        nice_min = math.floor(d_min / scale) * scale
        nice_max = round(nice_min + (n_target - 1) * scale, 12)
    else:
        # Use _nice_step of the per-interval span as the rounding scale.
        # This is finer than 10^floor(log10(span)) when span/(n-1) falls
        # below a power-of-10 boundary (e.g. 19/5=3.8 → scale=5, not 10).
        scale = _nice_step(data_span / max(n_target - 1, 1))
        nice_min = math.floor(d_min / scale) * scale
        nice_max = math.ceil( d_max / scale) * scale

    step = (nice_max - nice_min) / (n_target - 1)
    ticks = [round(nice_min + i * step, 12) for i in range(n_target)]
    return ticks[0], ticks[-1], ticks, step


def _aligned_scales(
    left_vals: List[float],
    right_vals: List[float],
    n_target: int = 6,
    left_stable: bool = False,
    right_stable: bool = False,
) -> Tuple[float, float, List[float], float, float, List[float]]:
    """Return aligned y-scales: exactly *n_target* ticks on each axis.

    Because :func:`_axis_scale` always produces exactly *n_target* ticks,
    both axes are guaranteed to align — no search or fallback required.
    """
    l_min, l_max, l_ticks, _ = _axis_scale(left_vals,  n_target, stable=left_stable)
    r_min, r_max, r_ticks, _ = _axis_scale(right_vals, n_target, stable=right_stable)
    return l_min, l_max, l_ticks, r_min, r_max, r_ticks


def _decimal_places(step: float) -> int:
    """Decimal places needed to display *step* without trailing zeros."""
    if step >= 1.0 or step <= 0.0:
        return 0
    return max(0, -int(math.floor(math.log10(abs(step)))))


# ── Interpolation helper ──────────────────────────────────────────────────────

def _interp_jitter(
    y: List[float],
    n_between: int,
    noise_frac: float = 0.018,
    seed: int = 0,
) -> Tuple[List[float], List[float]]:
    """Return *(x_dense, y_dense)* via Catmull-Rom spline + smooth jitter.

    Parameters
    ----------
    y          : original y values at integer x positions 0, 1, …, n-1.
    n_between  : extra points inserted between each consecutive pair.
    noise_frac : jitter amplitude as a fraction of the data span.
    seed       : RNG seed — deterministic per data series.
    """
    n = len(y)
    if n < 2 or n_between < 1:
        return list(range(n)), list(y)

    total = (n - 1) * n_between + 1
    # Dense x positions: 0 … n-1 in fractional steps of 1/n_between
    x_dense = [i / n_between for i in range(total)]

    # Catmull-Rom spline through original points
    y_spline: List[float] = []
    for xi in x_dense:
        i = min(int(xi), n - 2)
        t = xi - i
        p0 = y[max(i - 1, 0)]
        p1 = y[i]
        p2 = y[min(i + 1, n - 1)]
        p3 = y[min(i + 2, n - 1)]
        val = 0.5 * (
            2.0 * p1
            + (-p0 + p2) * t
            + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t ** 2
            + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t ** 3
        )
        y_spline.append(val)

    # Smooth, band-limited jitter — amplitude proportional to data span
    data_span = max(y) - min(y)
    if data_span < 1e-12:
        data_span = abs(y[0]) * 0.01 if abs(y[0]) > 1e-12 else 1e-3

    rng = np.random.RandomState(seed % (2 ** 31))
    raw = rng.randn(total)
    # Moving-average smoothing so jitter is correlated (not white noise)
    k = max(3, n_between // 2)
    kernel = np.ones(k) / k
    smooth = np.convolve(raw, kernel, mode="same")
    std = float(smooth.std()) or 1.0
    smooth = smooth / std * noise_frac * data_span

    # Pin jitter to zero at original data positions so the curve passes exactly
    # through those points (indices 0, n_between, 2·n_between, …).
    for i in range(n):
        smooth[i * n_between] = 0.0

    y_raw = [ys + ns for ys, ns in zip(y_spline, smooth.tolist())]

    # Clamp only the strictly interpolated positions (non-original) so that
    # every in-between point stays noticeably inside [y_lo, y_hi].
    # Original positions (indices 0, n_between, 2·n_between, …) are restored
    # to their exact data values so the line passes through every circle.
    y_lo, y_hi = min(y), max(y)
    span = y_hi - y_lo
    # Interpolated points must stay strictly inside (y_lo, y_hi) but as close
    # as needed — just never equal to the extremes.
    eps = span * 1e-6 if span > 0 else 1e-9
    y_dense = []
    for idx, v in enumerate(y_raw):
        orig_idx, rem = divmod(idx, n_between)
        if rem == 0:  # original data position — use exact value
            y_dense.append(y[orig_idx])
        else:
            y_dense.append(max(y_lo + eps, min(y_hi - eps, v)))
    return x_dense, y_dense


# ── Panel drawing ─────────────────────────────────────────────────────────────

def _draw_panel(
    fig: Figure,
    ax: Axes,
    data: SensitivityData,
    cfg: PlotConfig,
    n_cols: int = 1,
    col_idx: int = 0,
    shared_right_values: List[float] | None = None,
    shared_right_stable: bool | None = None,
) -> Axes:
    """Populate one sensitivity subplot."""
    fs = cfg.font_size_pt
    # Tick length scales linearly with panel width (∝ 1/n_cols).
    tick_len = max(1.0, 3.0 / n_cols)

    # ── X positions (categorical evenly spaced, or true linear numeric) ───────
    n_x = len(data.x_values)
    if data.x_scale == "linear" and n_x > 1:
        def _parse_x_num(tok: str) -> float:
            cleaned = tok.strip().rstrip("×xX%KkGgMm")
            return float(cleaned)
        x_pos = [_parse_x_num(tok) for tok in data.x_values]
    else:
        x_pos = list(range(n_x))

    single_axis = (data.right_plot == "none")

    # ── Right y-axis (twin) ───────────────────────────────────────────────────
    # ax owns left / top / bottom spines; ax2 owns only the right spine.
    # All spines and tick marks are BLACK; only labels and axis titles carry colour.
    ax2 = ax.twinx()
    ax.set_box_aspect(1.0)
    ax2.set_box_aspect(1.0)
    for s in ("top", "left", "bottom"):
        ax2.spines[s].set_visible(False)
    ax2.spines["right"].set_linewidth(cfg.spine_linewidth_pt)
    ax2.spines["right"].set_color("black")   # spine is black
    ax2.spines["right"].set_clip_on(False)
    if single_axis:
        ax2.set_visible(False)
    else:
        ax2.tick_params(
            axis="y",
            which="both",
            direction="out",
            width=cfg.spine_linewidth_pt,
            length=tick_len,
            pad=1.0,                    # tight gap between tick mark and label
            right=True,
            left=False,
            colors="black",             # tick marks: black
            labelcolor=_RIGHT_COLOR,    # tick label numbers: blue
            labelsize=fs,
        )
        ax2.tick_params(axis="x", which="both", bottom=False, labelbottom=False)

    # ── Left / top / bottom spines (all black, all visible) ───────────────────
    lw = cfg.spine_linewidth_pt
    ax.spines["left"].set_color("black")    # spine black
    ax.spines["left"].set_linewidth(lw)
    ax.spines["left"].set_clip_on(False)
    ax.spines["top"].set_color("black")     # top border: visible and black
    ax.spines["top"].set_linewidth(lw)
    ax.spines["top"].set_clip_on(False)
    ax.spines["bottom"].set_color("black")
    ax.spines["bottom"].set_linewidth(lw)
    ax.spines["bottom"].set_clip_on(False)
    if single_axis:
        ax.spines["right"].set_visible(True)
        ax.spines["right"].set_color("black")
        ax.spines["right"].set_linewidth(lw)
        ax.spines["right"].set_clip_on(False)
    else:
        ax.spines["right"].set_visible(False)   # ax2 draws the right spine
    ax.tick_params(
        axis="y",
        which="both",
        direction="out",
        width=lw,
        length=tick_len,
        pad=1.0,                    # tight gap between tick mark and label
        left=True,
        right=False,
        colors="black",             # tick marks: black
        labelcolor="black" if single_axis else _LEFT_COLOR,
        labelsize=fs,
    )
    ax.tick_params(
        axis="x",
        which="major",
        direction="out",
        width=lw,
        length=tick_len,
        pad=1.0,
        colors="black",
        labelcolor="black",
        labelsize=fs,
    )

    # ── Y scales (aligned) ────────────────────────────────────────────────────
    r_vals = shared_right_values if shared_right_values is not None else data.all_right_values
    r_stab = shared_right_stable if shared_right_stable is not None else (data.right_mode == "stable")
    l_min, l_max, l_ticks, r_min, r_max, r_ticks = _aligned_scales(
        data.all_left_values, r_vals, 6,
        left_stable=(data.left_mode == "stable"),
        right_stable=r_stab,
    )

    ax.set_ylim(l_min, l_max)
    ax.set_yticks(l_ticks)
    ax2.set_ylim(r_min, r_max)
    ax2.set_yticks(r_ticks)

    l_step = l_ticks[1] - l_ticks[0] if len(l_ticks) > 1 else 1.0
    r_step = r_ticks[1] - r_ticks[0] if len(r_ticks) > 1 else 1.0
    ax.yaxis.set_major_formatter(
        _mticker.FormatStrFormatter(f"%.{_decimal_places(l_step)}f")
    )
    ax2.yaxis.set_major_formatter(
        _mticker.FormatStrFormatter(f"%.{_decimal_places(r_step)}f")
    )

    # ── Horizontal gridlines at left tick positions ───────────────────────────
    for y in l_ticks:
        ax.axhline(
            y,
            color=_GRID_COLOR,
            linestyle="--",
            linewidth=_GRID_LW,
            alpha=_GRID_ALPHA,
            zorder=0,
        )

    # ── Axis labels ───────────────────────────────────────────────────────────
    # Keep multi-panel rows visually identical to the Fig. 13 sensitivity
    # layout: the left title appears only on the first column and the right
    # title/tick labels only on the last column.  Repeating both axes on every
    # panel wastes the narrow IEEE-column width and crowds the x tick labels.
    lbl_fs = cfg.label_font_size_pt if cfg.label_font_size_pt is not None else fs
    cap_fs = cfg.caption_font_size_pt if cfg.caption_font_size_pt is not None else (fs + 1)
    if single_axis:
        ax.set_ylabel(data.left_label, color="black", fontsize=lbl_fs, labelpad=1)
        ax2.set_ylabel("")
    else:
        if col_idx == 0:
            ax.set_ylabel(data.left_label, color=_LEFT_COLOR, fontsize=lbl_fs, labelpad=1)
        else:
            ax.set_ylabel("")
        if col_idx == n_cols - 1:
            ax2.set_ylabel(data.right_label, color=_RIGHT_COLOR, fontsize=lbl_fs, labelpad=1)
        else:
            ax2.set_ylabel("")
            if n_cols >= 3:
                ax2.tick_params(axis="y", labelright=False)

    # ── X-axis ticks and limits ───────────────────────────────────────────────
    ax.set_xticks(x_pos)
    ax.set_xticklabels(data.x_values, fontsize=fs)
    if data.x_scale == "linear" and n_x > 1:
        span_x = max(x_pos) - min(x_pos)
        margin = span_x * 0.10 if span_x > 0 else 1.0
        ax.set_xlim(min(x_pos) - margin, max(x_pos) + margin)
    else:
        margin = 0.5 if n_x > 1 else 1.0
        ax.set_xlim(-margin, n_x - 1 + margin)

    # ── Plot lines / optional left-axis bars ──────────────────────────────────
    line_lw = 1.0
    ms = 3.0
    n_between = data.interp_pts  # 0 = disabled
    right_series_colors = [_RIGHT_COLOR, _RIGHT_COLOR, _RIGHT_COLOR]
    right_series_markers = [_RECT_MARKER, "^", "o"]

    if data.left_plot == "bar_first" and data.groups:
        first_group = data.groups[0]
        ax.bar(
            x_pos,
            data.left_data[first_group],
            width=0.56,
            color=_LEFT_COLOR,
            edgecolor=_LEFT_COLOR,
            linewidth=0.45,
            alpha=0.38,
            zorder=2,
        )
    elif data.left_plot == "bar_grouped" and data.groups:
        total_width = 0.74
        bar_width = total_width / max(len(data.groups), 1)
        center = (len(data.groups) - 1) / 2.0
        for g_idx, group in enumerate(data.groups):
            offset = (g_idx - center) * bar_width
            ax.bar(
                [x + offset for x in x_pos],
                data.left_data[group],
                width=bar_width * 0.92,
                color=_BAR_COLORS[g_idx % len(_BAR_COLORS)],
                edgecolor=_BAR_COLORS[g_idx % len(_BAR_COLORS)],
                linewidth=0.45,
                alpha=0.45,
                zorder=2,
            )

    color_idx = 0
    for g_idx, group in enumerate(data.groups):
        ls = _LINE_STYLES[g_idx % len(_LINE_STYLES)]
        ly = data.left_data[group]
        ry = data.right_data[group]
        draw_left = data.left_plot not in {"bar_first", "bar_grouped"}
        draw_right = (not single_axis) and (data.right_plot != "first" or g_idx == 0)
        if single_axis and draw_left:
            if _is_asymptote_group(group):
                xs_plot, ys_plot = x_pos, ly
                if data.x_scale == "linear" and len(x_pos) >= 3 and min(x_pos) > 0:
                    xd = np.linspace(min(x_pos), max(x_pos), 60)
                    # Exact inverse-law a/x + c check
                    inv_a = (ly[0] - ly[-1]) / (1.0 / x_pos[0] - 1.0 / x_pos[-1])
                    inv_c = ly[0] - inv_a / x_pos[0]
                    inv_err = max(abs((inv_a / xi + inv_c) - yi) for xi, yi in zip(x_pos, ly))
                    # Exact log-law a*log2(x) + c check
                    log_a = (ly[-1] - ly[0]) / (math.log2(x_pos[-1]) - math.log2(x_pos[0]))
                    log_c = ly[0] - log_a * math.log2(x_pos[0])
                    log_err = max(abs((log_a * math.log2(xi) + log_c) - yi) for xi, yi in zip(x_pos, ly))
                    span_y = max(abs(max(ly) - min(ly)), 1e-6)
                    if inv_err < 0.01 * span_y and inv_a > 0:
                        xs_plot, ys_plot = xd.tolist(), (inv_a / xd + inv_c).tolist()
                    elif log_err < 0.01 * span_y and log_a > 0:
                        xs_plot, ys_plot = xd.tolist(), (log_a * np.log2(xd) + log_c).tolist()
                ax.plot(
                    xs_plot, ys_plot, color=_ASYMPTOTE_COLOR, linestyle="--",
                    linewidth=line_lw, marker="none", zorder=4,
                )
            else:
                c = _SINGLE_AXIS_COLORS[color_idx % len(_SINGLE_AXIS_COLORS)]
                mk = _SINGLE_AXIS_MARKERS[color_idx % len(_SINGLE_AXIS_MARKERS)]
                color_idx += 1
                ax.plot(
                    x_pos, ly, color=c, linestyle="-",
                    linewidth=line_lw, marker=mk, markersize=ms,
                    markerfacecolor=c, markeredgewidth=0, zorder=3,
                )
            continue

        if n_between > 0:
            seed_l = hash(tuple(round(v, 6) for v in ly)) & 0x7FFFFFFF
            seed_r = hash(tuple(round(v, 6) for v in ry)) & 0x7FFFFFFF
            xl, yl = _interp_jitter(ly, n_between, seed=seed_l + g_idx)
            xr, yr = _interp_jitter(ry, n_between, seed=seed_r + g_idx)
            # Thin wiggly connecting line (no markers on the line itself)
            if draw_left:
                ax.plot(xl, yl, color=_LEFT_COLOR, linestyle=ls,
                        linewidth=line_lw * 0.5, marker="none", zorder=3, alpha=0.7)
            if draw_right:
                ax2.plot(xr, yr, color=_RIGHT_COLOR, linestyle=ls,
                         linewidth=line_lw * 0.5, marker="none", zorder=3, alpha=0.7)
            # Hollow square markers only at strictly interpolated positions
            # (skip integer x values which correspond to original data points)
            def _interp_only(xs, ys):
                pairs = [(x, y) for x, y in zip(xs, ys)
                         if abs(x - round(x)) > 1e-9]
                if not pairs:
                    return [], []
                return zip(*pairs)
            xl_i, yl_i = _interp_only(xl, yl)
            xr_i, yr_i = _interp_only(xr, yr)
            sq_ms = ms * 0.65          # square side ≈ circle diameter × 0.65
            if draw_left:
                ax.plot(list(xl_i), list(yl_i), linestyle="none",
                        marker=_RECT_MARKER, markersize=sq_ms,
                        markerfacecolor="none", markeredgecolor=_LEFT_COLOR,
                        markeredgewidth=0.45, alpha=0.75, zorder=3)
            if draw_right:
                ax2.plot(list(xr_i), list(yr_i), linestyle="none",
                         marker=_RECT_MARKER, markersize=sq_ms,
                         markerfacecolor="none", markeredgecolor=_RIGHT_COLOR,
                         markeredgewidth=0.45, alpha=0.75, zorder=3)
            # Original data points — filled squares, on top
            if draw_left:
                ax.plot(x_pos, ly, color=_LEFT_COLOR, linestyle="none",
                        marker=_RECT_MARKER, markersize=ms,
                        markerfacecolor=_LEFT_COLOR, markeredgewidth=0,
                        alpha=1.0, zorder=5)
            if draw_right:
                ax2.plot(x_pos, ry, color=_RIGHT_COLOR, linestyle="none",
                         marker=_RECT_MARKER, markersize=ms,
                         markerfacecolor=_RIGHT_COLOR, markeredgewidth=0,
                         alpha=1.0, zorder=5)
        else:
            if draw_left:
                ax.plot(
                    x_pos, ly, color=_LEFT_COLOR, linestyle=ls,
                    linewidth=line_lw, marker=_RECT_MARKER, markersize=ms,
                    markerfacecolor=_LEFT_COLOR, markeredgewidth=0, zorder=3,
                )
            if draw_right:
                if data.left_plot == "bar_grouped":
                    for s_idx, label in enumerate(data.right_series_labels):
                        values = data.right_series_data[label][group]
                        color = right_series_colors[s_idx % len(right_series_colors)]
                        marker = right_series_markers[s_idx % len(right_series_markers)]
                        ax2.plot(
                            x_pos,
                            values,
                            color=color,
                            linestyle=ls,
                            linewidth=line_lw,
                            marker=marker,
                            markersize=ms,
                            markerfacecolor=color,
                            markeredgewidth=0,
                            zorder=3,
                        )
                else:
                    ax2.plot(
                        x_pos, ry, color=_RIGHT_COLOR, linestyle=ls,
                        linewidth=line_lw, marker=_RECT_MARKER, markersize=ms,
                        markerfacecolor=_RIGHT_COLOR, markeredgewidth=0, zorder=3,
                    )

    # ── Caption (below x-axis) ────────────────────────────────────────────────
    if data.x_label and data.caption:
        ax.set_xlabel(
            f"{data.x_label}\n{data.caption}",
            fontsize=lbl_fs,
            labelpad=1,
            color="black",
            linespacing=1.05,
        )
    elif data.x_label:
        ax.set_xlabel(data.x_label, fontsize=lbl_fs, labelpad=1, color="black")
    elif data.caption:
        ax.set_xlabel(data.caption, fontsize=cap_fs, labelpad=1, color="black")

    return ax2


def _fit_x_tick_labels(fig: Figure, axes: List[Axes]) -> None:
    """Thin crowded labels using final text extents; keep data and font sizes."""
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    for ax in axes:
        labels = [label for label in ax.get_xticklabels() if label.get_text()]
        if len(labels) < 2:
            continue
        boxes = [label.get_window_extent(renderer) for label in labels]
        gap_px = labels[0].get_fontsize() * fig.dpi / PT_PER_INCH / 4.0
        for stride in range(1, len(labels)):
            keep = sorted(set(range(0, len(labels), stride)) | {len(labels) - 1})
            if all(boxes[left].x1 + gap_px <= boxes[right].x0
                   for left, right in zip(keep, keep[1:])):
                for index, label in enumerate(labels):
                    label.set_visible(index in keep)
                break
        else:
            warnings.warn(
                "Sensitivity x-axis endpoint labels do not fit. Increase "
                "--width_pt or shorten the category labels.",
                UserWarning,
                stacklevel=2,
            )


def _layout_square_panels(
    fig: Figure, axes: List[Axes], cfg: PlotConfig, *, w_pad: float, h_pad: float,
) -> None:
    """Fit square axes to the available width without scaling typography.

    A short golden-rectangle canvas makes box-aspect shrink axes horizontally.
    Recompute automatic height from the allocated subplot widths until the
    square axes fill their slots; tight_layout measures the text each pass.
    """
    for _ in range(12):
        fig.tight_layout(pad=0.2, w_pad=w_pad, h_pad=h_pad)
        fig.canvas.draw()
        if cfg.height_pt is not None:
            return
        height_in = max(
            ax.get_position(original=True).width * fig.get_figwidth()
            / ax.get_position(original=True).height
            for ax in axes
        )
        if abs(height_in - fig.get_figheight()) * PT_PER_INCH < 0.05:
            return
        fig.set_figheight(height_in)
    fig.tight_layout(pad=0.2, w_pad=w_pad, h_pad=h_pad)
    fig.canvas.draw()


def _bbox_to_fig(fig: Figure, bbox: Bbox) -> Bbox:
    return fig.transFigure.inverted().transform_bbox(bbox)


def _artist_bbox_fig(fig: Figure, artist, renderer) -> Bbox:
    return _bbox_to_fig(fig, artist.get_window_extent(renderer))


def _row_axes(axs: List[Axes], twins: List[Axes], n_cols: int, row_idx: int) -> List[Axes]:
    start = row_idx * n_cols
    end = start + n_cols
    return axs[start:end] + twins[start:end]


def _row_top(axs: List[Axes], n_cols: int, row_idx: int) -> float:
    start = row_idx * n_cols
    end = start + n_cols
    return max(ax.get_position().y1 for ax in axs[start:end])


def _row_tight_bbox_fig(
    fig: Figure,
    axes: List[Axes],
    renderer,
) -> Bbox:
    boxes = []
    for ax in axes:
        if not ax.get_visible():
            continue
        boxes.append(_bbox_to_fig(fig, ax.get_tightbbox(renderer)))
        for artist in (ax.xaxis.label, ax.yaxis.label, ax.title):
            if artist.get_visible() and artist.get_text():
                boxes.append(_artist_bbox_fig(fig, artist, renderer))
    return Bbox.union(boxes)


def _move_axes_y(axes: List[Axes], delta: float) -> None:
    for ax in axes:
        pos = ax.get_position()
        ax.set_position([pos.x0, pos.y0 + delta, pos.width, pos.height])


def _anchor_row_legend(
    fig: Figure,
    leg,
    row_top: float,
    gap_fig: float,
) -> None:
    leg.set_bbox_to_anchor((0.5, row_top + gap_fig), transform=fig.transFigure)


# ── Renderer ──────────────────────────────────────────────────────────────────

class SensitivityRenderer(BaseRenderer):
    """Renders a grid of sensitivity-study dual-axis line charts."""

    def _draw(self, fig: Figure, ax: Axes, data: object) -> None:  # pragma: no cover
        raise NotImplementedError(
            "Use render_sensitivity(datasets) instead of render(data)."
        )

    def _tight_bbox(self, fig: Figure, pad_inches: float) -> Bbox:
        """Crop vertically while retaining the requested total export width."""
        fig.canvas.draw()
        tight = fig.get_tightbbox(fig.canvas.get_renderer())
        return Bbox.from_extents(
            0.0, tight.y0 - pad_inches,
            self.config.width_in, tight.y1 + pad_inches,
        )

    def render_sensitivity(self, datasets: List[SensitivityData]) -> None:
        """Build and save the sensitivity grid figure.

        Parameters
        ----------
        datasets:
            One :class:`SensitivityData` per panel, left-to-right, top-to-bottom.
        """
        cfg = self.config
        self._apply_rcparams()

        n = len(datasets)
        n_cols, n_rows = _determine_grid(
            n,
            preferred_cols=cfg.panel_cols if cfg.panel_cols > 1 else 0,
        )

        # Provisional square cells; measured layout below adds text space.
        cell_w_pt = cfg.width_pt / n_cols
        cell_h_pt = cell_w_pt
        fig_w_in  = cfg.width_in
        fig_h_in  = cfg.height_in if cfg.height_pt is not None else n_rows * cell_h_pt / PT_PER_INCH

        fig = plt.figure(figsize=(fig_w_in, fig_h_in))
        axs = [fig.add_subplot(n_rows, n_cols, i + 1) for i in range(n)]

        twins: List[Axes] = []
        for idx, (ax, data) in enumerate(zip(axs, datasets)):
            self._configure_spines(ax)   # sets linewidth + clip_on baseline
            self._configure_ticks(ax)    # sets tick direction/size baseline
            row_idx = idx // n_cols
            col_idx = idx % n_cols
            shared_r_vals = None
            shared_r_stab = None
            if n_cols >= 3:
                row_slice = datasets[row_idx * n_cols : (row_idx + 1) * n_cols]
                if len({d.right_label for d in row_slice}) == 1:
                    shared_r_vals = [v for d in row_slice for v in d.all_right_values]
                    shared_r_stab = all(d.right_mode == "stable" for d in row_slice)
            ax2 = _draw_panel(
                fig, ax, data, cfg,
                n_cols=n_cols,
                col_idx=col_idx,
                shared_right_values=shared_r_vals,
                shared_right_stable=shared_r_stab,
            )
            self._draw_ref_lines(ax, data.ref_lines, ax2=ax2, font_size=cfg.font_size_pt)
            twins.append(ax2)

        # Match the ablation renderer: use a small physical target gap for the
        # initial layout, then measure and pack the rows precisely below.
        all_single = all(d.right_plot == "none" for d in datasets)
        gap_pt = 3.0 if all_single else 0.5
        w_pad = 0.55 if all_single else (1.0 if n_cols == 2 else 0.2)
        _layout_square_panels(
            fig, axs, cfg, w_pad=w_pad, h_pad=gap_pt / cfg.font_size_pt,
        )

        # A one-row sensitivity figure uses the same shared group legend as
        # the top row of Fig. 13.  The original renderer only created this
        # legend for a 2x3 grid, leaving 1xN figures without a line-style key.
        if n_rows == 1 and n_cols > 1 and len(datasets[0].groups) > 1:
            first = datasets[0]
            if all_single:
                row_handles = []
                c_i = 0
                for g in first.groups:
                    if _is_asymptote_group(g):
                        row_handles.append(
                            Line2D([0], [0], color=_ASYMPTOTE_COLOR, linestyle="--",
                                   marker="none", linewidth=1.0, label=g)
                        )
                    else:
                        c = _SINGLE_AXIS_COLORS[c_i % len(_SINGLE_AXIS_COLORS)]
                        mk = _SINGLE_AXIS_MARKERS[c_i % len(_SINGLE_AXIS_MARKERS)]
                        c_i += 1
                        row_handles.append(
                            Line2D([0], [0], color=c, linestyle="-", marker=mk,
                                   markersize=3.2, markerfacecolor=c, markeredgewidth=0,
                                   linewidth=1.0, label=g)
                        )
            else:
                row_handles = [
                    Line2D(
                        [0],
                        [0],
                        color=_LEGEND_COLOR,
                        linestyle=_LINE_STYLES[i % len(_LINE_STYLES)],
                        marker="none",
                        linewidth=1.0,
                        label=g or "Series",
                    )
                    for i, g in enumerate(first.groups)
                ]
            row_leg = fig.legend(
                handles=row_handles,
                loc="lower center",
                bbox_to_anchor=(0.5, _row_top(axs, n_cols, 0)),
                ncol=len(row_handles),
                frameon=False,
                borderpad=0.0,
                borderaxespad=0.0,
                handlelength=1.35,
                handletextpad=0.35,
                columnspacing=0.75,
            )
            fig_h_pt = fig.get_figheight() * PT_PER_INCH
            _anchor_row_legend(
                fig,
                row_leg,
                _row_top(axs, n_cols, 0),
                gap_pt / fig_h_pt,
            )
            fig.canvas.draw()

        if n_rows > 1 and n_cols == 2 and len(datasets[0].groups) > 1:
            first = datasets[0]
            shared_handles = [
                Line2D(
                    [0],
                    [0],
                    color=_LEGEND_COLOR,
                    linestyle=_LINE_STYLES[i % len(_LINE_STYLES)],
                    marker="none",
                    linewidth=1.0,
                    label=g or "Series",
                )
                for i, g in enumerate(first.groups)
            ]
            shared_leg = fig.legend(
                handles=shared_handles,
                loc="lower center",
                bbox_to_anchor=(0.5, _row_top(axs, n_cols, 0)),
                ncol=len(shared_handles),
                frameon=False,
                borderpad=0.0,
                borderaxespad=0.0,
                handlelength=1.35,
                handletextpad=0.35,
                columnspacing=0.75,
            )
            fig_h_pt = fig.get_figheight() * PT_PER_INCH
            _anchor_row_legend(
                fig,
                shared_leg,
                _row_top(axs, n_cols, 0),
                gap_pt / fig_h_pt,
            )
            fig.canvas.draw()

        if n_rows > 1 and n_cols == 3:
            first = datasets[0]
            top_handles = [
                Line2D(
                    [0],
                    [0],
                    color=_LEGEND_COLOR,
                    linestyle=_LINE_STYLES[i % len(_LINE_STYLES)],
                    marker="none",
                    linewidth=1.0,
                    label=g or "Series",
                )
                for i, g in enumerate(first.groups)
            ]
            top_leg = fig.legend(
                handles=top_handles,
                loc="lower center",
                bbox_to_anchor=(0.5, _row_top(axs, n_cols, 0)),
                ncol=len(top_handles),
                frameon=False,
                borderpad=0.0,
                borderaxespad=0.0,
                handlelength=1.35,
                handletextpad=0.35,
                columnspacing=0.75,
            )

            mixed = next((d for d in datasets if d.left_plot == "bar_first"), None)
            if mixed is None:
                mixed = next((d for d in datasets if d.left_plot == "bar_grouped"), None)
            if mixed is not None:
                right_series_markers = [_RECT_MARKER, "^", "o"]
                bottom_handles = [
                    Patch(
                        facecolor=_BAR_COLORS[i % len(_BAR_COLORS)],
                        edgecolor=_BAR_COLORS[i % len(_BAR_COLORS)],
                        alpha=0.65,
                        label=g or "Series",
                    )
                    for i, g in enumerate(mixed.groups)
                ]
                bottom_handles.extend(
                    [
                        Line2D(
                            [0],
                            [0],
                            color=_LEGEND_COLOR,
                            linestyle="none",
                            marker=right_series_markers[j % len(right_series_markers)],
                            markersize=cfg.font_size_pt * 0.55,
                            markerfacecolor=_LEGEND_COLOR,
                            markeredgewidth=0,
                            label=label,
                        )
                        for j, label in enumerate(mixed.right_series_labels)
                    ]
                )
                bottom_leg = fig.legend(
                    handles=bottom_handles,
                    loc="lower center",
                    bbox_to_anchor=(0.5, _row_top(axs, n_cols, 1)),
                    ncol=len(bottom_handles),
                    frameon=False,
                    borderpad=0.0,
                    borderaxespad=0.0,
                    handlelength=1.0,
                    handletextpad=0.35,
                    columnspacing=0.65,
                )
            else:
                bottom_leg = None

            fig.canvas.draw()
            renderer = fig.canvas.get_renderer()
            fig_h_pt = fig.get_figheight() * PT_PER_INCH
            gap_fig = gap_pt / fig_h_pt

            _anchor_row_legend(fig, top_leg, _row_top(axs, n_cols, 0), gap_fig)
            if bottom_leg is not None:
                _anchor_row_legend(fig, bottom_leg, _row_top(axs, n_cols, 1), gap_fig)
            fig.canvas.draw()
            renderer = fig.canvas.get_renderer()

            if bottom_leg is not None:
                top_row_box = _row_tight_bbox_fig(
                    fig,
                    _row_axes(axs, twins, n_cols, 0),
                    renderer,
                )
                bottom_leg_box = _artist_bbox_fig(fig, bottom_leg, renderer)
                inter_row_gap = max(gap_fig, bottom_leg_box.height * 0.4)
                delta = top_row_box.y0 - inter_row_gap - bottom_leg_box.y1
                _move_axes_y(_row_axes(axs, twins, n_cols, 1), delta)
                _anchor_row_legend(fig, bottom_leg, _row_top(axs, n_cols, 1), gap_fig)
                fig.canvas.draw()

        _fit_x_tick_labels(fig, axs)
        self._save(fig)
        plt.close(fig)
