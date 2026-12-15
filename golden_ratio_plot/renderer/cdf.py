"""CDF and continuous distribution curve renderer for Golden-Ratio Plot.

Supports both raw-sample CSVs (automatically sorted into empirical CDFs) and
precomputed ``(x, y)`` curve CSVs.  Inherits all ACM typographic settings,
outward ticks, 1 pt spines, shared stacked legends, and unified horizontal /
vertical reference-line annotations from :class:`BaseRenderer`.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

import matplotlib.pyplot as plt
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.lines import Line2D

from golden_ratio_plot.config import PlotConfig
from golden_ratio_plot.reader import CdfData
from golden_ratio_plot.renderer.base import BaseRenderer
from golden_ratio_plot.utils.colors import palette_from_config
from golden_ratio_plot.utils.labels import AXES_WIDTH_FRACTION
from golden_ratio_plot.utils.legend import (
    finalize_legend_rows,
    greedy_rows,
    make_legend_kw,
    pack_measured_rows,
    stack_legend_rows,
)
from golden_ratio_plot.utils.ticks import apply_tick_formatter, nice_ticks
from golden_ratio_plot.utils.xaxis import draw_panel_caption

# Clean high-contrast line styles cycling across series (first = hero solid).
_CDF_LINESTYLES: Tuple[str, ...] = ("-", "--", "-.", ":")
# Default harmonious paper palette for CDF/distribution curves when no custom
# --palette is given (keeps adjacent curves distinct in color AND linestyle).
_CDF_DEFAULT_PALETTE: Tuple[str, ...] = (
    "#0F766E",  # deep teal (hero / proposed)
    "#2563EB",  # royal blue
    "#64748B",  # slate gray
    "#C62828",  # crimson red
    "#D97706",  # warm amber
    "#7C3AED",  # violet
)


class CdfRenderer(BaseRenderer):
    """Render empirical CDFs or continuous distribution curves in ACM style."""

    # ── Shared panel protocol ─────────────────────────────────────────────────

    def draw_panel(self, fig: Figure, ax: Axes, data: CdfData, **kwargs) -> Dict:
        return self._draw_content(fig, ax, data)

    def finalize_panel(self, fig: Figure, ax: Axes, state: Dict, renderer) -> None:
        all_legs = state.get("all_legs", [])
        n_rows = state.get("n_color_rows", len(all_legs))
        if all_legs:
            finalize_legend_rows(ax, all_legs, n_rows, renderer)

    # ── Multi-panel API ───────────────────────────────────────────────────────

    def render_panels(self, datasets: List[CdfData]) -> None:
        """Render multiple CDF CSVs stacked vertically (or in a grid)."""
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
            total_h_in = cfg.height_in * nrows * 1.15

        fig = plt.figure(figsize=(cfg.width_in, total_h_in))
        axes = [fig.add_subplot(nrows, ncols, i + 1) for i in range(n)]
        states = []
        for ax, data in zip(axes, datasets):
            self._configure_spines(ax)
            self._configure_ticks(ax)
            states.append(self.draw_panel(fig, ax, data))

        h_pad = 1.0 / cfg.font_size_pt
        fig.tight_layout(h_pad=h_pad, pad=0.3)
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        for ax, state in zip(axes, states):
            self.finalize_panel(fig, ax, state, renderer)

        fig.tight_layout(h_pad=h_pad, pad=0.3)
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        for ax, state in zip(axes, states):
            self.finalize_panel(fig, ax, state, renderer)

        self._save(fig)
        plt.close(fig)

    # ── Single-panel draw ─────────────────────────────────────────────────────

    def _draw(self, fig: Figure, ax: Axes, data: CdfData) -> None:
        state = self._draw_content(fig, ax, data)
        if self.config.layout_pad is None:
            fig.tight_layout(pad=0.3)
        else:
            fig.tight_layout(pad=max(0.0, self.config.layout_pad))
        fig.canvas.draw()
        self.finalize_panel(fig, ax, state, fig.canvas.get_renderer())

    # ── Core drawing logic ────────────────────────────────────────────────────

    def _draw_content(self, fig: Figure, ax: Axes, data: CdfData) -> Dict:
        cfg = self.config
        fs = cfg.font_size_pt
        lbl_fs = (
            cfg.label_font_size_pt
            if cfg.label_font_size_pt is not None
            else min(cfg.label_font_size, fs + 1.0)
        )
        n_series = len(data.series)

        palette_spec = cfg.custom_palette or getattr(data, "palette", [])
        if palette_spec:
            colors = palette_from_config(n_series, palette_spec, cfg.palette_hue)
        else:
            colors = palette_from_config(
                n_series,
                list(_CDF_DEFAULT_PALETTE[:n_series]),
                cfg.palette_hue,
            )

        # ── Plot curves ───────────────────────────────────────────────────────
        handles: List[Line2D] = []
        all_x: List[float] = []
        all_y: List[float] = []

        for idx, s_name in enumerate(data.series):
            xs = data.x_data[s_name]
            ys = data.y_data[s_name]
            all_x.extend(xs)
            all_y.extend(ys)
            ls = _CDF_LINESTYLES[idx % len(_CDF_LINESTYLES)]
            lw = 1.45 if idx == 0 else 1.15
            z = 5 if idx == 0 else 4
            color = colors[idx]
            ax.plot(
                xs,
                ys,
                color=color,
                linestyle=ls,
                linewidth=lw,
                zorder=z,
            )
            handles.append(
                Line2D([0], [0], color=color, linestyle=ls, linewidth=lw)
            )

        # ── X / Y ranges and ticks ────────────────────────────────────────────
        x_lo = cfg.x_min if cfg.x_min is not None else (
            data.x_min if data.x_min is not None else min(0.0, min(all_x))
        )
        x_hi = cfg.x_max if cfg.x_max is not None else (
            data.x_max if data.x_max is not None else max(all_x)
        )
        x_ticks = [
            t for t in nice_ticks(x_lo, x_hi, n=max(2, cfg.x_ticks))
            if x_lo - 1e-9 <= t <= x_hi + 1e-9
        ]
        if not x_ticks:
            x_ticks = [x_lo, x_hi]
        ax.set_xlim(x_lo, x_hi)
        ax.set_xticks(x_ticks)
        x_step = x_ticks[1] - x_ticks[0] if len(x_ticks) >= 2 else None
        apply_tick_formatter(ax.xaxis, step=x_step, suffix=cfg.x_tick_suffix)

        if data.is_empirical and cfg.y_min is None and cfg.y_max is None and data.y_min is None and data.y_max is None:
            if cfg.cdf_unit == "fraction":
                y_lo, y_hi = 0.0, 1.04
                y_ticks = [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]
            else:
                y_lo, y_hi = 0.0, 104.0
                y_ticks = [0.0, 20.0, 40.0, 60.0, 80.0, 100.0]
        else:
            y_lo = cfg.y_min if cfg.y_min is not None else (
                data.y_min if data.y_min is not None else min(0.0, min(all_y))
            )
            y_hi = cfg.y_max if cfg.y_max is not None else (
                data.y_max if data.y_max is not None else max(all_y)
            )
            y_ticks = [
                t for t in nice_ticks(y_lo, y_hi, n=max(2, cfg.y_ticks))
                if y_lo - 1e-9 <= t <= y_hi + 1e-9
            ]
        ax.set_ylim(y_lo, y_hi)
        ax.set_yticks(y_ticks)
        y_step = y_ticks[1] - y_ticks[0] if len(y_ticks) >= 2 else None
        apply_tick_formatter(ax.yaxis, step=y_step, suffix=cfg.y_tick_suffix)

        # ── Gridlines & axis labels ───────────────────────────────────────────
        self._configure_grid(ax, x=True, y=True)
        ax.set_ylabel(data.y_label, fontsize=lbl_fs, labelpad=2.0)

        if cfg.xlabel_inside and data.x_label:
            ax.text(
                0.985,
                0.04,
                data.x_label,
                transform=ax.transAxes,
                ha="right",
                va="bottom",
                fontsize=lbl_fs,
                color="#1E293B",
                bbox=dict(
                    boxstyle="square,pad=0.10",
                    facecolor="white",
                    edgecolor="none",
                    alpha=0.84,
                ),
                zorder=6,
            )
            draw_panel_caption(
                fig,
                ax,
                data.caption,
                xlbl_fontsize=lbl_fs,
                caption_font_size_pt=cfg.caption_font_size_pt,
                panel_caption_pad_pt=cfg.panel_caption_pad_pt,
                x_axis_title="",
                xlabel_pad=1.5,
            )
        else:
            draw_panel_caption(
                fig,
                ax,
                data.caption,
                xlbl_fontsize=lbl_fs,
                caption_font_size_pt=cfg.caption_font_size_pt,
                panel_caption_pad_pt=cfg.panel_caption_pad_pt,
                x_axis_title=data.x_label,
                xlabel_pad=1.5,
            )

        # ── Unified reference lines (vline / hline) ───────────────────────────
        self._draw_ref_lines(ax, data.ref_lines, font_size=fs)

        # ── Legend ────────────────────────────────────────────────────────────
        all_legs: List = []
        n_color_rows = 0
        if n_series > 1 or (n_series == 1 and data.series[0]):
            loc_mode = (cfg.legend_loc or "above").lower()
            if loc_mode.startswith("inside_"):
                mpl_loc = loc_mode.removeprefix("inside_").replace("_", " ")
                ax.legend(
                    handles,
                    data.series,
                    loc=mpl_loc,
                    frameon=True,
                    facecolor="white",
                    edgecolor="#CCCCCC",
                    framealpha=0.92,
                    fontsize=max(6.0, fs - 0.5),
                    handlelength=1.4,
                    handletextpad=0.4,
                    borderpad=0.3,
                    labelspacing=0.22,
                )
            else:
                panel_cols = max(1, int(getattr(cfg, "panel_cols", 1)))
                width_pt = (
                    cfg.width_pt
                    if panel_cols == 1
                    else cfg.width_pt * AXES_WIDTH_FRACTION / panel_cols
                )
                kw = make_legend_kw(fs)
                kw["handlelength"] = 1.1
                kw["handletextpad"] = 0.35
                kw["columnspacing"] = 0.45
                rows = pack_measured_rows(
                    ax, data.series, handles, width_pt, fs, legend_kw=kw
                )
                n_color_rows = len(rows)
                all_legs = []
                for row_h, row_l in reversed(rows):
                    leg = ax.legend(
                        row_h,
                        row_l,
                        loc="lower right",
                        bbox_to_anchor=(1.0, 1.005),
                        ncol=len(row_l),
                        **kw,
                    )
                    all_legs.append(leg)
                for leg in all_legs[:-1]:
                    ax.add_artist(leg)

        return {
            "all_legs": all_legs,
            "n_color_rows": n_color_rows,
            "xlbl_fontsize": lbl_fs,
        }
