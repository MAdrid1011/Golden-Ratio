"""Unified multi-panel stack renderer across heterogeneous standard CSV modes.

Allows stacking any combination of standard CSV modes (e.g. ``ablation`` on top
and ``cdf`` below, or ``decomp`` + ``ablation``) in a single figure using each
mode's built-in layout, palette, legend, and reference-line engine — without
requiring custom compose JSON files.
"""

from __future__ import annotations

import copy
import math
from typing import List, Optional, Tuple

import matplotlib.pyplot as plt
from matplotlib.axes import Axes
from matplotlib.figure import Figure

from golden_ratio_plot.config import PT_PER_INCH, PlotConfig
from golden_ratio_plot.reader import (
    read_cdf_csv,
    read_csv,
    read_decomp_csv,
)
from golden_ratio_plot.renderer.ablation import AblationRenderer
from golden_ratio_plot.renderer.base import BaseRenderer
from golden_ratio_plot.renderer.cdf import CdfRenderer
from golden_ratio_plot.renderer.decomp import DecompRenderer

STACKABLE_MODES = ("ablation", "decomp", "cdf")


def _make_panel_renderer_and_data(
    mode: str,
    csv_path: str,
    base_cfg: PlotConfig,
    *,
    palette_override: Optional[List[str]] = None,
) -> Tuple[BaseRenderer, object]:
    cfg = copy.copy(base_cfg)
    cfg.mode = mode
    # Avoid leaking panel-specific CLI hline/vline onto unrelated modes when
    # panels carry their own CSV metadata __hline__/__vline__ rows.
    if palette_override is not None:
        cfg.custom_palette = list(palette_override)

    if mode == "ablation":
        return AblationRenderer(cfg), read_csv(csv_path)
    if mode == "decomp":
        return DecompRenderer(cfg), read_decomp_csv(csv_path)
    if mode == "cdf":
        return CdfRenderer(cfg), read_cdf_csv(csv_path, cdf_unit=cfg.cdf_unit)
    raise ValueError(
        f"Mode {mode!r} is not supported in --modes multi-panel stacking. "
        f"Supported: {', '.join(STACKABLE_MODES)}."
    )


class MultiPanelStackRenderer(BaseRenderer):
    """Vertically (or grid-) stacks panels drawn by standard CSV renderers."""

    def _draw(self, fig: Figure, ax: Axes, data: object) -> None:  # pragma: no cover
        raise NotImplementedError("Use render_stack() for MultiPanelStackRenderer.")

    def render_stack(
        self,
        panel_specs: List[Tuple[str, str]],
        *,
        line_paths: Optional[List[str]] = None,
    ) -> None:
        """Render a list of ``(mode, csv_path)`` panels into one aligned figure."""
        if not panel_specs:
            return
        cfg = self.config
        self._apply_rcparams()

        n = len(panel_specs)
        ncols = max(1, min(int(getattr(cfg, "panel_cols", 1)), n))
        nrows = math.ceil(n / ncols)

        if cfg.height_pt is not None:
            total_h_in = cfg.height_in
        elif ncols == 1:
            # Match ablation.py & decomp.py historical compact vertical height
            # (120 * (1 + 0.16 * n) ≈ 158.4 pt for 2 stacked 240 pt panels).
            total_h_in = cfg.height_in * (1.0 + 0.16 * n)
        else:
            total_h_in = cfg.height_in * nrows * 1.18

        fig = plt.figure(figsize=(cfg.width_in, total_h_in))
        axes = [fig.add_subplot(nrows, ncols, i + 1) for i in range(n)]

        renderers: List[BaseRenderer] = []
        states: List[dict] = []
        padded_lines = list(line_paths or [])
        while len(padded_lines) < n:
            padded_lines.append("")

        for idx, ((mode, csv_path), ax, line_p) in enumerate(
            zip(panel_specs, axes, padded_lines)
        ):
            self._configure_spines(ax)
            self._configure_ticks(ax)
            p_renderer, data = _make_panel_renderer_and_data(mode, csv_path, cfg)
            kwargs = {}
            if line_p and mode in ("ablation", "decomp"):
                parts = [p.strip() for p in line_p.split(",") if p.strip()]
                line_objs = [read_csv(p) for p in parts]
                kwargs["line_data_override"] = line_objs[0]
                kwargs["line_data_overrides"] = line_objs
            state = p_renderer.draw_panel(fig, ax, data, **kwargs)
            renderers.append(p_renderer)
            states.append(state)

        # Synchronize caption and y-label font sizes across stacked panels when
        # no explicit CLI font overrides were provided.
        if len(axes) > 1:
            panel_fs = [
                float(st["xlbl_fontsize"])
                for st in states
                if "xlbl_fontsize" in st and st["xlbl_fontsize"]
            ]
            if panel_fs:
                unified_fs = min(panel_fs)
                if cfg.caption_font_size_pt is None:
                    for ax in axes:
                        cap_art = getattr(ax, "_golden_ratio_caption_artist", None)
                        if cap_art is not None:
                            cap_art.set_fontsize(unified_fs)
                if cfg.label_font_size_pt is None:
                    for ax in axes:
                        if ax.yaxis.label.get_text():
                            ax.yaxis.label.set_fontsize(unified_fs)

        # Prevent full-width overhanging top legends from making tight_layout
        # horizontally squish the axes plot boxes; restore in_layout=True right
        # after tight_layout so bbox_inches='tight' always includes them!
        all_stacked_legs = [
            leg for state in states for leg in state.get("all_legs", [])
        ]
        for leg in all_stacked_legs:
            leg.set_in_layout(False)

        h_pad = (1.0 / cfg.font_size_pt) if ncols == 1 else 1.2
        fig.tight_layout(h_pad=h_pad, pad=0.30)
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()

        for p_renderer, ax, state in zip(renderers, axes, states):
            p_renderer.finalize_panel(fig, ax, state, renderer)

        # Second layout pass after axis tightening & label layout.
        fig.tight_layout(h_pad=h_pad, pad=0.30)
        for leg in all_stacked_legs:
            leg.set_in_layout(True)
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()

        # Re-anchor legends to final axes boxes and align left/right spines in 1-col mode.
        if ncols == 1 and len(axes) > 1:
            max_x0 = max(ax.get_position().x0 for ax in axes)
            min_x1 = min(ax.get_position().x1 for ax in axes)
            if min_x1 > max_x0 + 0.2:
                for ax in axes:
                    pos = ax.get_position()
                    ax.set_position([max_x0, pos.y0, min_x1 - max_x0, pos.height])
            fig.align_ylabels(axes)
            fig.canvas.draw()
            renderer = fig.canvas.get_renderer()

        for p_renderer, ax, state in zip(renderers, axes, states):
            p_renderer.finalize_panel(fig, ax, state, renderer)

        # Pack stacked panels to a crisp, exact physical vertical gap (both
        # removing excess dead whitespace and preventing collisions).
        if ncols == 1 and len(axes) > 1:
            fig.canvas.draw()
            renderer = fig.canvas.get_renderer()
            _resolve_vertical_panel_spacing(fig, axes, states, renderer, target_gap_pt=5.0)
            fig.canvas.draw()
            renderer = fig.canvas.get_renderer()
            for p_renderer, ax, state in zip(renderers, axes, states):
                p_renderer.finalize_panel(fig, ax, state, renderer)

        self._save(fig)
        plt.close(fig)


def _panel_vertical_extents_px(ax: Axes, state: dict, renderer) -> Tuple[float, float]:
    """Return (y0_px, y1_px) covering axes, x-labels/captions, and legends."""
    box = ax.get_tightbbox(renderer)
    y0, y1 = box.y0, box.y1
    for leg in state.get("all_legs", []):
        lbox = leg.get_window_extent(renderer)
        y0 = min(y0, lbox.y0)
        y1 = max(y1, lbox.y1)
    return y0, y1


def _resolve_vertical_panel_spacing(
    fig: Figure,
    axes: List[Axes],
    states: List[dict],
    renderer,
    *,
    target_gap_pt: float = 5.0,
) -> None:
    """Adjust lower panels to maintain an exact physical gap below upper captions."""
    fig_h_px = fig.get_figheight() * fig.dpi
    target_gap_px = target_gap_pt * fig.dpi / PT_PER_INCH

    for i in range(len(axes) - 1):
        upper_y0, _ = _panel_vertical_extents_px(axes[i], states[i], renderer)
        _, lower_y1 = _panel_vertical_extents_px(axes[i + 1], states[i + 1], renderer)
        gap_px = upper_y0 - lower_y1
        delta_px = gap_px - target_gap_px
        if abs(delta_px) > 1.0:
            shift_fig = delta_px / fig_h_px
            # Positive delta_px means gap is too large -> pull lower panels UP.
            # Negative delta_px means gap is too small -> push lower panels DOWN.
            for j in range(i + 1, len(axes)):
                pos = axes[j].get_position()
                axes[j].set_position([pos.x0, pos.y0 + shift_fig, pos.width, pos.height])
            fig.canvas.draw()
            renderer = fig.canvas.get_renderer()
