"""Comparison + decomposition bar chart renderer.

Each group has *n_bars* bars drawn side by side for comparison.  Every bar can
optionally be decomposed into stacked segments.

Color system
------------
One distinct hue is assigned to each comparison bar (harmonious but
contrastive); segments within a bar use a dark-to-light lightness ramp at that
hue (bottom segment darkest, top lightest).

Spacing
-------
  intra-group gap (between bars in same group)  = bar_width / φ  ≈ 0.618
  inter-group gap (between groups)              = bar_width × φ  ≈ 1.618

A thin vertical separator is drawn between groups when *n_bars* > 2.
"""

from __future__ import annotations

import colorsys
import math
from typing import Dict, List, Optional, Tuple  # Tuple kept for _segment_colors return type

import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.transforms import offset_copy

from golden_ratio_plot.config import PHI, PlotConfig
from golden_ratio_plot.reader import AblationData, DecompData, read_csv
from golden_ratio_plot.renderer.ablation import (
    _MULTI_LINE_STYLES,
    _group_labels,
    _split_label_key,
)
from golden_ratio_plot.renderer.base import BaseRenderer
from golden_ratio_plot.utils.colors import ablation_palette
from golden_ratio_plot.utils.colors import palette_from_config
from golden_ratio_plot.utils.labels import AXES_WIDTH_FRACTION as _AXES_WIDTH_FRACTION
from golden_ratio_plot.utils.labels import vcenter_xticklabels as _vcenter_xticklabels
from golden_ratio_plot.utils.legend import (
    finalize_legend_rows as _finalize_legend_rows,
    greedy_rows as _greedy_rows_util,
    make_legend_kw as _make_legend_kw,
    stack_legend_rows as _stack_legend_rows,
)
from golden_ratio_plot.utils.ticks import (
    apply_tick_formatter as _apply_tick_formatter,
    nice_range,
    nice_ticks,
)
from golden_ratio_plot.utils.xaxis import (
    PARENT_BOUNDARY_PAD_PT as _PARENT_BOUNDARY_PAD_PT,
    draw_panel_caption as _draw_panel_caption,
    draw_parent_xlabels as _draw_parent_xlabels,
    draw_two_level_xaxis_boundaries as _draw_two_level_xaxis_boundaries,
    parent_separator_xs as _parent_separator_xs,
    points_to_axes_y as _points_to_axes_y,
    points_to_pixels as _points_to_pixels,
    two_level_xaxis_label_layout as _two_level_xaxis_label_layout,
)

# ── Color constants ────────────────────────────────────────────────────────────

# Hues for up to 6 comparison bars.
#   n=2 : violet-blue (255°) + sky-blue (205°)   — analogous cool pair
#   n=3 : + amber (35°)                           — warm triad accent
#   n=4 : + rose (345°)                           — split-complementary warmth
#   n=5 : + teal (160°)
#   n=6 : + lime (80°)
_BAR_HUES: List[float] = [255.0, 205.0, 35.0, 345.0, 160.0, 80.0]

_SAT: float = 0.62          # saturation shared by all bar/segment colors
_SEG_L_DARK:  float = 0.35  # lightness of the bottom (darkest) segment
_SEG_L_LIGHT: float = 0.72  # lightness of the top (lightest) segment
_BAR_L_SOLID: float = 0.52  # lightness of an unsegmented (solid) bar

_SEP_LW:    float = 1.0
_SEP_COLOR: str   = "black"
_PARENT_LABEL_GAP_PT: float = 2.0


def _bar_hues(n_bars: int) -> List[float]:
    """Return *n_bars* hue values, one per comparison bar."""
    if n_bars <= len(_BAR_HUES):
        return _BAR_HUES[:n_bars]
    # For more than 6 bars distribute across 300° of the wheel (avoids the
    # murky yellow-green region between 90° and 160°).
    return [(255.0 + 300.0 * i / n_bars) % 360.0 for i in range(n_bars)]


def _segment_colors(
    bar_idx: int, n_bars: int, n_seg: int
) -> List[Tuple[float, float, float]]:
    """Return *n_seg* RGB colors for bar *bar_idx* (index 0 = bottom = darkest)."""
    hue = _bar_hues(n_bars)[bar_idx]
    if n_seg == 1:
        return ablation_palette(
            1, hue=hue, l_start=_BAR_L_SOLID, l_end=_BAR_L_SOLID,
            saturation=_SAT,
        )
    # Index 0 → darkest (l_start); last → lightest (l_end).
    return ablation_palette(
        n_seg, hue=hue, l_start=_SEG_L_DARK, l_end=_SEG_L_LIGHT,
        saturation=_SAT,
    )


def _segment_colors_from_base(
    base_rgb: Tuple[float, float, float],
    n_seg: int,
) -> List[Tuple[float, float, float]]:
    """Return a segment lightness ramp using the hue of a custom base color."""
    hue, _, saturation = colorsys.rgb_to_hls(*base_rgb)
    saturation = max(0.20, saturation)
    if n_seg == 1:
        return [base_rgb]
    if n_seg < 1:
        return []
    return [
        colorsys.hls_to_rgb(
            hue,
            _SEG_L_DARK + i * (_SEG_L_LIGHT - _SEG_L_DARK) / (n_seg - 1),
            saturation,
        )
        for i in range(n_seg)
    ]


def _colors_for_segments(
    bar_idx: int,
    n_bars: int,
    n_seg: int,
    custom_colors: List[Tuple[float, float, float]],
    use_custom_palette: bool,
) -> List[Tuple[float, float, float]]:
    if use_custom_palette:
        if n_bars == 1 and len(custom_colors) >= n_seg:
            return list(custom_colors[:n_seg])
        if bar_idx < len(custom_colors):
            return _segment_colors_from_base(custom_colors[bar_idx], n_seg)
    return _segment_colors(bar_idx, n_bars, n_seg)


def _decomp_legend_rows(
    data: DecompData,
    custom_colors: List[Tuple[float, float, float]],
    use_custom_palette: bool,
    width_pt: float,
    font_size: float,
    compact: bool = False,
    compact_rows: int = 1,
    segment_legend_first: bool = False,
    bar_legend_title: str = "Path",
    segment_legend_title: str = "Stage",
    legend_note_first: bool = False,
    inline_legend_note: bool = False,
    bar_only: bool = False,
) -> List[Tuple[list, List[str]]]:
    """Build legend rows for decomp charts.

    When every comparison bar is stacked by the same segment list, use one
    legend row per comparison bar.  This makes comparison-decomposition charts
    read as "bar name: segment1 segment2 ..." instead of showing repeated
    segment labels without the bar context.
    """
    if bar_only:
        handles: list = []
        labels: List[str] = []
        for b_idx, bar in enumerate(data.bars):
            segs = data.segments.get(bar, [""])
            colors = _colors_for_segments(
                b_idx, len(data.bars), len(segs),
                custom_colors, use_custom_palette,
            )
            handles.append(
                mpatches.Patch(
                    facecolor=colors[len(colors) // 2],
                    edgecolor="black",
                    linewidth=0.4,
                )
            )
            labels.append(bar)
        return _greedy_rows_util(labels, handles, width_pt, font_size)

    if _has_shared_stacked_segments(data) and compact:
            bar_handles: list = [
                mpatches.Patch(facecolor="none", edgecolor="none", linewidth=0.0)
            ]
            bar_labels: List[str] = [f"{bar_legend_title}:"]
            for b_idx, bar in enumerate(data.bars):
                colors = _colors_for_segments(
                    b_idx, len(data.bars), len(data.segments[bar]),
                    custom_colors, use_custom_palette,
                )
                bar_handles.append(
                    mpatches.Patch(
                        facecolor=colors[len(colors) // 2],
                        edgecolor="black",
                        linewidth=0.4,
                    )
                )
                bar_labels.append(bar)

            segs = data.segments[data.bars[0]]
            segment_handles: list = [
                mpatches.Patch(facecolor="none", edgecolor="none", linewidth=0.0)
            ]
            segment_labels: List[str] = [f"{segment_legend_title}:"]
            for s_idx, seg in enumerate(segs):
                lightness = (
                    _SEG_L_DARK
                    if len(segs) == 1
                    else _SEG_L_DARK
                    + s_idx * (_SEG_L_LIGHT - _SEG_L_DARK) / (len(segs) - 1)
                )
                segment_handles.append(
                    mpatches.Patch(
                        facecolor=colorsys.hls_to_rgb(0.0, lightness, 0.0),
                        edgecolor="black",
                        linewidth=0.4,
                    )
                )
                segment_labels.append(seg)

            rows: List[Tuple[list, List[str]]] = []
            if data.legend_note:
                note_row = (
                    [mpatches.Patch(
                        facecolor="none", edgecolor="none", linewidth=0.0
                    )],
                    [data.legend_note],
                )
                if legend_note_first:
                    rows.append(note_row)
            if compact_rows == 2:
                legend_rows = [
                    (bar_handles, bar_labels),
                    (segment_handles, segment_labels),
                ]
                if segment_legend_first:
                    legend_rows.reverse()
                rows.extend(legend_rows)
            else:
                rows.append((
                    bar_handles + segment_handles,
                    bar_labels + segment_labels,
                ))
            if data.legend_note and not legend_note_first:
                rows.append(note_row)
            return rows

    if _all_bars_stacked(data):
        rows: List[Tuple[list, List[str]]] = []
        for b_idx, bar in enumerate(data.bars):
            segs = data.segments.get(bar, [""])
            colors = _colors_for_segments(
                b_idx, len(data.bars), len(segs), custom_colors,
                use_custom_palette,
            )
            handles: list = [
                mpatches.Patch(
                    facecolor="none", edgecolor="none", linewidth=0.0
                )
            ]
            labels: List[str] = [f"{bar}:"]
            for s_idx, seg in enumerate(segs):
                handles.append(
                    mpatches.Patch(
                        facecolor=colors[s_idx],
                        edgecolor="black",
                        linewidth=0.4,
                    )
                )
                labels.append(seg)
            rows.append((handles, labels))
        if data.legend_note:
            note_row = (
                [mpatches.Patch(facecolor="none", edgecolor="none", linewidth=0.0)],
                [data.legend_note],
            )
            if legend_note_first:
                rows.insert(0, note_row)
            else:
                rows.append(note_row)
        return rows

    handles: List[mpatches.Patch] = []
    labels:  List[str]            = []
    for b_idx, bar in enumerate(data.bars):
        segs   = data.segments.get(bar, [""])
        colors = (
            [custom_colors[b_idx]]
            if len(segs) == 1 and segs[0] == ""
            else _colors_for_segments(
                b_idx, len(data.bars), len(segs), custom_colors,
                use_custom_palette,
            )
        )
        if len(segs) == 1 and segs[0] == "":
            handles.append(
                mpatches.Patch(
                    facecolor=colors[0], edgecolor="black", linewidth=0.4
                )
            )
            labels.append(bar)
        else:
            for s_idx, seg in enumerate(segs):
                handles.append(
                    mpatches.Patch(
                        facecolor=colors[s_idx],
                        edgecolor="black",
                        linewidth=0.4,
                    )
                )
                labels.append(seg)

    if data.legend_note and inline_legend_note and labels:
        labels[-1] = f"{labels[-1]} {data.legend_note}"
        return [(handles, labels)]

    note_row = None
    if data.legend_note and not inline_legend_note:
        note_row = (
            [mpatches.Patch(facecolor="none", edgecolor="none", linewidth=0.0)],
            [data.legend_note],
        )
    if data.legend_note and not legend_note_first and not inline_legend_note:
        handles.append(
            mpatches.Patch(facecolor="none", edgecolor="none", linewidth=0.0)
        )
        labels.append(data.legend_note)
    rows = _greedy_rows_util(labels, handles, width_pt, font_size)
    if note_row is not None and legend_note_first:
        rows.insert(0, note_row)
    return rows


def _has_shared_stacked_segments(data: DecompData) -> bool:
    if len(data.bars) <= 1:
        return False
    first = data.segments.get(data.bars[0], [""])
    if not first or (len(first) == 1 and first[0] == ""):
        return False
    for bar in data.bars[1:]:
        segs = data.segments.get(bar, [""])
        if segs != first:
            return False
    return True


def _all_bars_stacked(data: DecompData) -> bool:
    return len(data.bars) > 1 and all(
        segs and not (len(segs) == 1 and segs[0] == "")
        for segs in (data.segments.get(bar, [""]) for bar in data.bars)
    )




# ── Renderer ──────────────────────────────────────────────────────────────────

class DecompRenderer(BaseRenderer):
    """Grouped stacked bar chart for comparison + decomposition."""

    def draw_panel(self, fig: Figure, ax: Axes, data: DecompData, **kwargs) -> Dict:
        self._draw(
            fig,
            ax,
            data,
            finalize=False,
            line_data_overrides=kwargs.get("line_data_overrides"),
        )
        legs = list(getattr(ax, "_golden_ratio_legend_rows", []))
        return {
            "all_legs": legs,
            "n_color_rows": len(legs),
            "xlbl_fontsize": getattr(ax, "_golden_ratio_xlbl_fs", self.config.font_size_pt),
        }

    def finalize_panel(self, fig: Figure, ax: Axes, state: Dict, renderer) -> None:
        legs = state.get("all_legs", [])
        _finalize_legend_rows(ax, legs, state.get("n_color_rows", len(legs)), renderer)

    def render_panels(self, datasets: List[DecompData]) -> None:
        """Render vertically stacked decomp panels."""
        if not datasets:
            return
        cfg = self.config
        self._apply_rcparams()
        n = len(datasets)
        ncols = max(1, min(int(getattr(cfg, "panel_cols", 1)), n))
        nrows = math.ceil(n / ncols)
        if cfg.height_pt is not None:
            total_h_in = cfg.height_in
        elif ncols == 1:
            total_h_in = cfg.height_in * (1.0 + 0.16 * n)
        else:
            total_h_in = cfg.height_in * nrows * 1.18
        fig = plt.figure(figsize=(cfg.width_in, total_h_in))
        axes = [fig.add_subplot(nrows, ncols, i + 1) for i in range(n)]
        for idx, ax in enumerate(axes):
            self._configure_spines(ax)
            self._configure_ticks(ax)
            self._draw(fig, ax, datasets[idx], finalize=False)
        if cfg.shared_panel_legend:
            for ax in axes[1:]:
                for leg in getattr(ax, "_golden_ratio_legend_rows", []):
                    leg.remove()
                setattr(ax, "_golden_ratio_legend_rows", [])
        elif (
            cfg.shared_segment_legend
            and cfg.compact_decomp_legend
            and cfg.compact_decomp_legend_rows == 2
        ):
            for ax in axes[1:]:
                legs = list(getattr(ax, "_golden_ratio_legend_rows", []))
                if len(legs) < 2:
                    continue
                segment_idx = -1 if cfg.decomp_segment_legend_first else 0
                legs[segment_idx].remove()
                del legs[segment_idx]
                setattr(ax, "_golden_ratio_legend_rows", legs)
        h_pad = (
            0.9
            if ncols > 1 or cfg.shared_segment_legend
            else 1.0 / cfg.font_size_pt
        )
        fig.tight_layout(h_pad=h_pad, pad=0.3)
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        for ax in axes:
            legs = getattr(ax, "_golden_ratio_legend_rows", [])
            _finalize_legend_rows(ax, legs, len(legs), renderer)
        # Legend rows move after the first layout pass.  Re-measure the final
        # legend and caption extents so adjacent panels cannot overlap.
        fig.tight_layout(h_pad=h_pad, pad=0.3)
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        for ax in axes:
            legs = getattr(ax, "_golden_ratio_legend_rows", [])
            _finalize_legend_rows(ax, legs, len(legs), renderer)
        for idx, offset_pt in enumerate(cfg.panel_y_offsets_pt[:len(axes)]):
            if offset_pt == 0.0:
                continue
            pos = axes[idx].get_position()
            dy = offset_pt / (72.0 * fig.get_size_inches()[1])
            axes[idx].set_position([pos.x0, pos.y0 + dy, pos.width, pos.height])
        self._save(fig)
        plt.close(fig)

    def render_with_lines(
        self,
        data: DecompData,
        line_datasets: List[AblationData],
    ) -> None:
        """Render one decomp bar panel with one or more right-axis line overlays."""
        self._apply_rcparams()
        fig, ax = self._make_figure()
        self._configure_spines(ax)
        self._configure_ticks(ax)
        self._draw(fig, ax, data, finalize=True, line_data_overrides=line_datasets)
        self._save(fig)
        plt.close(fig)

    def _draw(
        self,
        fig: Figure,
        ax: Axes,
        data: DecompData,
        finalize: bool = True,
        line_data_overrides: Optional[List[AblationData]] = None,
    ) -> None:
        cfg = self.config
        fs  = cfg.font_size_pt
        lfs = cfg.label_font_size

        n_groups = len(data.groups)
        n_bars   = len(data.bars)
        if n_groups == 0 or n_bars == 0:
            return

        # ── Resolve x-axis label font size early (needed for y-axis too) ──
        panel_cols = max(1, int(getattr(cfg, "panel_cols", 1)))
        cell_width_pt = (
            cfg.width_pt * _AXES_WIDTH_FRACTION / panel_cols / n_groups
        )
        x_groups = data.groups
        if cfg.two_level_xaxis and data.minor_group:
            x_groups = [data.minor_group.get(g, g) for g in data.groups]
        _, group_display, _, xlbl_fs = _group_labels(
            x_groups, cell_width_pt, lfs
        )
        if cfg.two_level_xaxis and data.major_group:
            parent_unique = list(
                dict.fromkeys(data.major_group.get(g, g) for g in data.groups)
            )
            if parent_unique:
                parent_cell_pt = (
                    cfg.width_pt * _AXES_WIDTH_FRACTION / panel_cols / len(parent_unique)
                )
                _, _, _, parent_fs = _group_labels(
                    parent_unique, parent_cell_pt, lfs
                )
                xlbl_fs = min(xlbl_fs, parent_fs)

        # ── Layout (golden-ratio spacing) ──────────────────────────────────
        bar_w = 1.0
        intra = bar_w / PHI   # gap between bars in same group ≈ 0.618
        inter = bar_w * PHI   # gap between groups            ≈ 1.618

        centers: Dict[Tuple[str, str], float] = {}
        x = inter / 2.0 + bar_w / 2.0
        for g_idx, g in enumerate(data.groups):
            for b_idx, b in enumerate(data.bars):
                centers[(g, b)] = x
                if b_idx < n_bars - 1:
                    if cfg.pair_bar_groups:
                        pair_gap = bar_w * (0.24 if b_idx % 2 == 0 else 0.88)
                    else:
                        pair_gap = (
                            0.0
                            if cfg.pair_last_bars and b_idx == n_bars - 2
                            else intra
                        )
                    x += bar_w + pair_gap
                elif g_idx < n_groups - 1:
                    if (
                        cfg.two_level_xaxis
                        and data.major_group
                        and n_bars == 1
                        and data.major_group.get(g, g)
                        == data.major_group.get(data.groups[g_idx + 1], data.groups[g_idx + 1])
                    ):
                        x += bar_w + intra
                    else:
                        x += bar_w + inter
        total_w = x + bar_w / 2.0 + inter / 2.0
        ax.set_xlim(0.0, total_w)
        axes_width_pt = (
            cfg.width_pt * _AXES_WIDTH_FRACTION / panel_cols
        )
        physical_bar_width_pt = axes_width_pt * bar_w / total_w
        requested_delta_fs = (
            cfg.segment_delta_font_size_pt
            if cfg.segment_delta_font_size_pt is not None
            else fs
        )
        delta_font_size = min(
            requested_delta_fs,
            max(6.0, physical_bar_width_pt * 0.72),
        )
        requested_boundary_fs = (
            cfg.cumulative_boundary_font_size_pt
            if cfg.cumulative_boundary_font_size_pt is not None
            else fs
        )
        boundary_font_size = min(
            requested_boundary_fs,
            max(6.0, physical_bar_width_pt * 0.28),
        )

        # ── Optional right-axis line datasets (mirrors ablation mode) ───────
        line_datasets: List[AblationData] = []
        if line_data_overrides is not None:
            line_datasets = list(line_data_overrides)
        elif cfg.input_line:
            line_datasets = [read_csv(cfg.input_line)]

        line_y_label = ""
        line_specs: List[Tuple[object, str, str, str]] = []
        line_data_max = 0.0
        for idx, line_data in enumerate(line_datasets):
            axis_label, legend_key = _split_label_key(line_data.value_label)
            if idx == 0:
                line_y_label = axis_label
            elif axis_label != line_y_label:
                raise ValueError("right-axis line datasets must use the same axis label")
            line_data_max = max(line_data_max, max(line_data.all_values()))
            if len(line_datasets) == 1:
                line_hue = (cfg.palette_hue + 180.0) % 360.0
                color = colorsys.hls_to_rgb(line_hue / 360.0, 0.50, 0.80)
                line_specs.append((color, "--", "o", legend_key))
            else:
                color, linestyle, marker = _MULTI_LINE_STYLES[idx % len(_MULTI_LINE_STYLES)]
                line_specs.append((color, linestyle, marker, legend_key))

        # ── Draw stacked bars ───────────────────────────────────────────────
        y_max_data = 0.0
        requested_right_bars = {
            name.strip()
            for name in cfg.decomp_right_bar.split(",")
            if name.strip()
        }
        right_bars = [bar for bar in data.bars if bar in requested_right_bars]
        if right_bars and line_datasets:
            raise ValueError("cannot combine --decomp_right_bar with --input_line/--input_lines")
        ax2 = ax.twinx() if (right_bars or line_datasets) else None
        right_y_max_data = 0.0
        palette_spec = cfg.custom_palette or getattr(data, "palette", [])
        use_custom_palette = bool(palette_spec)
        n_palette = (
            max(n_bars, max((len(s) for s in data.segments.values()), default=1))
            if n_bars == 1
            else n_bars
        )
        custom_colors = palette_from_config(n_palette, palette_spec, cfg.palette_hue)
        setattr(ax, "_golden_ratio_xlbl_fs", xlbl_fs)
        for b_idx, bar in enumerate(data.bars):
            segs   = data.segments.get(bar, [""])
            colors = (
                [custom_colors[b_idx]]
                if len(segs) == 1 and segs[0] == ""
                else _colors_for_segments(
                    b_idx, n_bars, len(segs), custom_colors, use_custom_palette
                )
            )
            for g in data.groups:
                cx     = centers[(g, bar)]
                bottom = 0.0
                target_ax = ax2 if ax2 is not None and bar in right_bars else ax
                for s_idx, seg in enumerate(segs):
                    val = data.values.get((g, bar, seg), 0.0)
                    target_ax.bar(
                        cx, val, width=bar_w, bottom=bottom,
                        color=colors[s_idx], zorder=2,
                        edgecolor="black", linewidth=0.5,
                    )
                    bottom += val
                if (
                    cfg.show_cumulative_boundaries
                    and len(segs) > 1
                    and bottom > 0
                ):
                    _draw_cumulative_boundaries(
                        target_ax,
                        cx=cx,
                        bar_width=bar_w,
                        segments=segs,
                        values=[
                            data.values.get((g, bar, seg), 0.0)
                            for seg in segs
                        ],
                        colors=colors,
                        fontsize=boundary_font_size,
                        decimals=cfg.cumulative_boundary_decimals,
                    )
                if (
                    target_ax is ax
                    and cfg.show_segment_delta
                    and len(segs) == 2
                    and bottom > 0
                ):
                    lower = data.values.get((g, bar, segs[0]), 0.0)
                    upper = data.values.get((g, bar, segs[1]), 0.0)
                    if upper > 0:
                        _draw_segment_delta(
                            ax,
                            cx=cx,
                            bar_width=bar_w,
                            lower=lower,
                            upper=upper,
                            total=bottom,
                            facecolor=colors[1],
                            fontsize=delta_font_size,
                            mode=cfg.segment_delta_mode,
                            decimals=cfg.segment_delta_decimals,
                        )
                if target_ax is ax:
                    y_max_data = max(y_max_data, bottom)
                else:
                    right_y_max_data = max(right_y_max_data, bottom)
                if cfg.show_values and bottom > 0:
                    target_ax.text(
                        cx, bottom, f"{bottom:.1f}",
                        ha="center", va="bottom",
                        fontsize=fs, color="black", zorder=5,
                    )

        # ── Y-axis ──────────────────────────────────────────────────────────
        y_lo = cfg.y_min if cfg.y_min is not None else 0.0
        y_hi = cfg.y_max if cfg.y_max is not None else y_max_data
        if cfg.y_max is not None:
            axis_min = y_lo
            axis_max = cfg.y_max
            if ax2 is not None:
                tick_count = max(2, cfg.y_ticks)
                tick_step = (axis_max - axis_min) / (tick_count - 1)
                ticks = [
                    axis_min + i * tick_step
                    for i in range(tick_count)
                ]
            else:
                ticks = [
                    t for t in nice_ticks(axis_min, axis_max, n=cfg.y_ticks)
                    if axis_min <= t <= axis_max
                ]
        else:
            axis_min, axis_max, ticks = nice_range(
                y_lo, y_hi, n=cfg.y_ticks, top_padding_intervals=0.15
            )
        if cfg.y_min is None:
            axis_min = 0.0
            ticks = [t for t in ticks if t >= 0.0]

        # Ensure value labels (drawn at va="bottom" above each bar) are not
        # clipped by the top spine.  Estimate the text height in data units:
        #   clearance ≈ font_size_pt / axes_height_pt × data_range
        # Axes height is roughly 65 % of the figure height in points.
        _axes_h_pt = cfg.height_in * 72.0 * 0.65
        _label_gap = (axis_max - axis_min) * fs * 1.6 / _axes_h_pt
        if cfg.y_max is None and y_hi + _label_gap > axis_max:
            axis_max = y_hi + _label_gap

        ax.set_ylim(axis_min, axis_max)
        ax.set_yticks(ticks)

        # ── Horizontal gridlines (same style as ablation) ────────────────────
        self._configure_grid(ax, x=False, y=True)

        ax.yaxis.set_major_formatter(
            mticker.FuncFormatter(
                lambda v, _: (
                    f"{v:.0f}" if v == int(v) else f"{v:.1f}"
                ) + cfg.y_tick_suffix
            )
        )
        ax.tick_params(axis="y", which="major", pad=1.5)
        ylabel_fs = cfg.label_font_size_pt if cfg.label_font_size_pt is not None else max(xlbl_fs, fs)
        ax.set_ylabel(data.y_label, fontsize=ylabel_fs, labelpad=2)

        # ── X-axis group centers (needed for both ticks and line overlays) ──
        group_centers = [
            sum(centers[(g, b)] for b in data.bars) / n_bars
            for g in data.groups
        ]

        if ax2 is not None and line_datasets:
            for line_data, (line_color, linestyle, marker, _) in zip(line_datasets, line_specs):
                line_label = line_data.labels[0]
                ys = [line_data.data.get((g, line_label)) for g in data.groups]
                if all(y is not None for y in ys):
                    ax2.plot(
                        group_centers, ys,
                        color=line_color, linestyle=linestyle,
                        linewidth=0.8, marker=marker, markersize=2.8,
                        markerfacecolor="white", markeredgecolor=line_color,
                        markeredgewidth=0.65, zorder=5,
                    )
            if cfg.right_y_min is not None or cfg.right_y_max is not None:
                right_min = cfg.right_y_min if cfg.right_y_min is not None else 0.0
                right_max = cfg.right_y_max if cfg.right_y_max is not None else line_data_max
                n_right_ticks = max(2, len(ticks))
                right_step = (right_max - right_min) / (n_right_ticks - 1)
                right_ticks = [right_min + i * right_step for i in range(n_right_ticks)]
                ax2.set_ylim(right_min, right_max)
                ax2.set_yticks(right_ticks)
            else:
                _, r_max_prov, r_ticks_prov = nice_range(
                    0.0, line_data_max, n=cfg.y_ticks, top_padding_intervals=0.618
                )
                ax2.set_ylim(0.0, r_max_prov)
                ax2.set_yticks(r_ticks_prov)
            ax2.yaxis.set_major_formatter(
                mticker.FuncFormatter(
                    lambda v, _: (
                        f"{v:.0f}" if v == int(v) else f"{v:.1f}"
                    ) + cfg.right_y_tick_suffix
                )
            )
            ax2.set_ylabel(line_y_label, fontsize=ylabel_fs, labelpad=2)
            self._configure_twin_axis(ax2, pad=1.5)
        elif ax2 is not None:
            right_min = (
                cfg.right_y_min if cfg.right_y_min is not None else 0.0
            )
            right_max = (
                cfg.right_y_max
                if cfg.right_y_max is not None
                else right_y_max_data
            )
            right_ticks = [
                t for t in nice_ticks(right_min, right_max, n=cfg.y_ticks)
                if right_min <= t <= right_max
            ]
            ax2.set_ylim(right_min, right_max)
            ax2.set_yticks(right_ticks)
            ax2.yaxis.set_major_formatter(
                mticker.FuncFormatter(
                    lambda v, _: (
                        f"{v:.0f}" if v == int(v) else f"{v:.1f}"
                    ) + cfg.right_y_tick_suffix
                )
            )
            ax2.set_ylabel(
                cfg.decomp_right_y_label or " / ".join(right_bars),
                fontsize=ylabel_fs,
                labelpad=2,
            )
            self._configure_twin_axis(ax2, pad=1.5)

        # ── Unified reference lines (left hline, right hline, vline) ──────────
        self._draw_ref_lines(ax, data.ref_lines, ax2=ax2, font_size=fs)

        # ── X-axis labels ────────────────────────────────────────────────────
        ax.set_xticks(group_centers)
        ax.set_xticklabels(group_display, fontsize=xlbl_fs)
        for lbl in ax.get_xticklabels():
            lbl.set_multialignment("center")
        ax.tick_params(axis="x", which="both", length=0)

        # Vertically centre short labels within the tallest (multi-line) row.
        _vcenter_xticklabels(ax, xlbl_fs)

        parent_boundary_bottom = None
        if cfg.two_level_xaxis and data.major_group:
            parent_label_y, parent_boundary_bottom = _two_level_xaxis_label_layout(
                fig, ax, xlbl_fs, gap_pt=cfg.parent_label_gap_pt
            )
            _draw_parent_xlabels(
                ax, data.groups, group_centers, data.major_group,
                fontsize=xlbl_fs, y=parent_label_y
            )

        # ── Parent-group separators ─────────────────────────────────────────
        separator_xs: List[float] = []
        for i in range(n_groups - 1):
            cx_last = centers[(data.groups[i],     data.bars[-1])]
            cx_next = centers[(data.groups[i + 1], data.bars[0])]
            sep_x = (cx_last + bar_w / 2.0 + cx_next - bar_w / 2.0) / 2.0
            separator_xs.append(sep_x)

        separator_draw = separator_xs
        if cfg.two_level_xaxis and data.major_group:
            separator_draw = _parent_separator_xs(
                data.groups,
                separator_xs,
                data.major_group,
            )

        for sep_x in separator_draw:
            ax.axvline(sep_x, color=_SEP_COLOR, linewidth=_SEP_LW, zorder=3)

        if cfg.two_level_xaxis and data.major_group:
            _draw_two_level_xaxis_boundaries(
                ax,
                data.groups,
                separator_xs,
                data.major_group,
                x_min=0.0,
                x_max=total_w,
                linewidth=_SEP_LW,
                bottom=parent_boundary_bottom,
            )

        # ── Legend (ablation-style: above axes, right-aligned) ─────────────
        leg_fs = min(xlbl_fs, fs)
        legend_width_pt = cfg.width_pt if panel_cols == 1 else (
            cfg.width_pt * _AXES_WIDTH_FRACTION / panel_cols
        )
        rows = _decomp_legend_rows(
            data, custom_colors, use_custom_palette, legend_width_pt, leg_fs,
            compact=cfg.compact_decomp_legend,
            compact_rows=cfg.compact_decomp_legend_rows,
            segment_legend_first=cfg.decomp_segment_legend_first,
            bar_legend_title=cfg.decomp_bar_legend_title,
            segment_legend_title=cfg.decomp_segment_legend_title,
            legend_note_first=cfg.legend_note_first,
            inline_legend_note=cfg.inline_legend_note,
            bar_only=cfg.decomp_bar_only_legend,
        )
        if line_specs:
            line_handles = [
                Line2D(
                    [0], [0], color=lc, linestyle=ls, linewidth=0.9,
                    marker=mk, markersize=3.0, markerfacecolor="white",
                    markeredgecolor=lc, markeredgewidth=0.65,
                )
                for lc, ls, mk, _ in line_specs
            ]
            line_labels = [lk for _, _, _, lk in line_specs]
            if cfg.compact_decomp_legend and cfg.compact_decomp_legend_rows == 2 and len(rows) >= 2:
                # Keep the Stage row intact on its own row; attach right-axis lines to the Method row.
                method_idx = 1 if cfg.decomp_segment_legend_first else 0
                m_h, m_l = rows[method_idx]
                rows[method_idx] = (list(m_h) + line_handles, list(m_l) + line_labels)
            else:
                flat_handles = [h for r_h, _ in rows for h in r_h] + line_handles
                flat_labels = [l for _, r_l in rows for l in r_l] + line_labels
                rows = _greedy_rows_util(flat_labels, flat_handles, legend_width_pt, leg_fs)
        all_legs = _stack_legend_rows(ax, rows, leg_fs)
        setattr(ax, "_golden_ratio_legend_rows", all_legs)

        # ── Caption ─────────────────────────────────────────────────────────
        _draw_panel_caption(
            fig,
            ax,
            data.caption,
            xlbl_fontsize=xlbl_fs,
            caption_font_size_pt=cfg.caption_font_size_pt,
            two_level_parent_y=parent_label_y if (cfg.two_level_xaxis and data.major_group) else None,
            panel_caption_pad_pt=cfg.panel_caption_pad_pt,
            xlabel_pad=2.0,
        )

        # ── Finalise layout and legend row positions ─────────────────────────
        if finalize:
            fig.tight_layout(pad=0.3)
            fig.canvas.draw()
            renderer = fig.canvas.get_renderer()
            _finalize_legend_rows(ax, all_legs, len(rows), renderer)


def _draw_segment_delta(
    ax: Axes,
    *,
    cx: float,
    bar_width: float,
    lower: float,
    upper: float,
    total: float,
    facecolor: Tuple[float, float, float],
    fontsize: float,
    mode: str,
    decimals: int,
) -> None:
    """Annotate the upper portion of a two-segment bar inside the bar.

    The double-headed arrow spans the second segment.  ``percent`` reports that
    segment as a share of the full bar, matching rejection- or savings-ratio
    annotations.  ``value`` reports the segment's absolute height.
    """
    if upper <= 0.0 or total <= 0.0:
        return

    endpoint_pad = min(upper * 0.06, total * 0.012)
    y0 = lower + endpoint_pad
    y1 = lower + upper - endpoint_pad
    if y1 <= y0:
        return

    ax.annotate(
        "",
        xy=(cx, y1),
        xytext=(cx, y0),
        arrowprops={
            "arrowstyle": "<->",
            "color": "black",
            "linewidth": 0.5,
            "mutation_scale": 5.0,
            "shrinkA": 0.0,
            "shrinkB": 0.0,
        },
        zorder=5,
    )

    if mode == "value":
        label = f"{upper:.{decimals}f}"
    else:
        label = f"{100.0 * upper / total:.{decimals}f}%"

    ax.text(
        cx,
        lower + upper / 2.0,
        label,
        ha="center",
        va="center",
        rotation=90,
        rotation_mode="anchor",
        fontsize=fontsize,
        color="black",
        zorder=6,
        bbox={
            "boxstyle": "square,pad=0.01",
            "facecolor": facecolor,
            "edgecolor": "none",
            "alpha": 1.0,
        },
    )


def _draw_cumulative_boundaries(
    ax: Axes,
    *,
    cx: float,
    bar_width: float,
    segments: List[str],
    values: List[float],
    colors: List[Tuple[float, float, float]],
    fontsize: float,
    decimals: int,
) -> None:
    """Label cumulative values at every boundary of a stacked bar."""
    cumulative = 0.0
    for idx, (segment, value) in enumerate(zip(segments, values)):
        cumulative += value
        if value <= 0.0:
            continue
        value_text = f"{cumulative:.{decimals}f}"
        if decimals > 0:
            value_text = value_text.rstrip("0").rstrip(".")
        label = f"{segment}:{value_text}" if segment else value_text
        ax.hlines(
            cumulative,
            cx - bar_width * 0.46,
            cx + bar_width * 0.46,
            colors="black",
            linewidth=0.35,
            zorder=5,
        )
        ax.text(
            cx,
            cumulative,
            label,
            ha="center",
            va="top",
            fontsize=fontsize,
            color="black",
            zorder=6,
            bbox={
                "boxstyle": "square,pad=0.01",
                "facecolor": colors[idx],
                "edgecolor": "none",
                "alpha": 1.0,
            },
        )
