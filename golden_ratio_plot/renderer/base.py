from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Dict, Iterable, Optional, Tuple

import matplotlib
import matplotlib.pyplot as plt
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.transforms import Bbox

from golden_ratio_plot.config import PlotConfig
from golden_ratio_plot.utils.annotations import (
    RefLine,
    collect_ref_lines,
    draw_ref_lines,
)

# Use the non-interactive Agg backend so the script works headlessly.
matplotlib.use("Agg")


class BaseRenderer(ABC):
    """Abstract base class that applies ACM typographic constraints.

    Subclasses implement :meth:`_draw` which receives a fully configured
    ``(fig, ax)`` pair and should populate it without touching global rcParams
    or spine/tick settings (those are handled here).
    """

    def __init__(self, config: PlotConfig) -> None:
        self.config = config

    # ── Public API ────────────────────────────────────────────────────────────

    def render(self, data: object) -> None:
        """Build the figure, call the subclass draw method, and save."""
        self._apply_rcparams()
        fig, ax = self._make_figure()
        self._configure_spines(ax)
        self._configure_ticks(ax)
        self._draw(fig, ax, data)
        self._save(fig)
        plt.close(fig)

    # ── Abstract ──────────────────────────────────────────────────────────────

    @abstractmethod
    def _draw(self, fig: Figure, ax: Axes, data: object) -> None:
        """Subclass-specific drawing logic."""

    # ── Style setup ──────────────────────────────────────────────────────────

    def _apply_rcparams(self) -> None:
        cfg = self.config
        plt.rcParams.update(
            {
                "font.family": "serif",
                "font.serif": [cfg.font_family, "DejaVu Serif", "serif"],
                "mathtext.fontset": "stix",
                "mathtext.rm": "STIXGeneral",
                "mathtext.it": "STIXGeneral:italic",
                "mathtext.bf": "STIXGeneral:bold",
                "font.size": cfg.font_size_pt,
                "axes.labelsize": cfg.font_size_pt,
                "xtick.labelsize": cfg.font_size_pt,
                "ytick.labelsize": cfg.font_size_pt,
                "legend.fontsize": cfg.font_size_pt,
                "pdf.fonttype": 42,   # embed fonts as Type 1 → PDF/X compatible
                "ps.fonttype": 42,
                "figure.dpi": 300,
                "savefig.dpi": 300,
            }
        )

    def _make_figure(self) -> Tuple[Figure, Axes]:
        cfg = self.config
        fig, ax = plt.subplots(figsize=(cfg.width_in, cfg.height_in))
        return fig, ax

    def _configure_spines(self, ax: Axes) -> None:
        """Ensure all four spines are visible at 1 pt width.

        ``set_clip_on(False)`` is required so that the full line width is
        rendered.  Without it, each spine is clipped to the axes bounding box:
        the spine line is centered on the boundary, so half the line width
        falls outside the clip region and the saved figure shows only 0.5 pt
        instead of 1 pt — most visibly on the right spine where there are no
        outward tick marks to mask the effect.
        """
        cfg = self.config
        for spine in ax.spines.values():
            spine.set_visible(True)
            spine.set_linewidth(cfg.spine_linewidth_pt)
            spine.set_clip_on(False)

    def _configure_ticks(self, ax: Axes) -> None:
        """Set tick direction outward; only left and bottom carry tick marks."""
        cfg = self.config
        ax.tick_params(
            axis="both", which="major",
            direction="out",
            width=cfg.spine_linewidth_pt,
            length=3.0,
            top=False,
            right=False,
            left=True,
            bottom=True,
        )
        ax.tick_params(
            axis="both", which="minor",
            direction="out",
            width=cfg.spine_linewidth_pt * 0.618,
            length=2.0,
            top=False,
            right=False,
            left=True,
            bottom=True,
        )

    # ── Shared panel protocol & visual helpers ───────────────────────────────

    def draw_panel(self, fig: Figure, ax: Axes, data: object, **kwargs) -> Dict:
        """Phase 1 panel hook used by multi-panel / mixed-mode stack renderers.

        Subclasses override this to draw onto an externally created ``ax`` and
        return a state dict consumed by :meth:`finalize_panel`.
        """
        self._draw(fig, ax, data)
        return {}

    def finalize_panel(self, fig: Figure, ax: Axes, state: Dict, renderer) -> None:
        """Phase 2 panel hook called after ``tight_layout()`` + ``canvas.draw()``."""
        return None

    def _configure_grid(
        self,
        ax: Axes,
        *,
        x: bool = False,
        y: bool = True,
        color: str = "#CCCCCC",
    ) -> None:
        """Apply consistent ACM dashed background gridlines."""
        ax.set_axisbelow(True)
        if y:
            ax.yaxis.grid(True, linestyle="--", linewidth=0.5, color=color, zorder=0)
        if x:
            ax.xaxis.grid(True, linestyle="--", linewidth=0.5, color=color, zorder=0)

    def _configure_twin_axis(self, ax2: Axes, *, pad: Optional[float] = None) -> None:
        """Style a twin right y-axis consistently with the primary axes."""
        cfg = self.config
        kw = dict(
            axis="y",
            which="major",
            direction="out",
            width=cfg.spine_linewidth_pt,
            length=3.0,
            right=True,
            left=False,
        )
        if pad is not None:
            kw["pad"] = pad
        ax2.tick_params(**kw)
        ax2.tick_params(axis="y", which="minor", length=0)
        for spine_name in ("top", "bottom", "left"):
            ax2.spines[spine_name].set_visible(False)
        ax2.spines["right"].set_visible(True)
        ax2.spines["right"].set_linewidth(cfg.spine_linewidth_pt)
        ax2.spines["right"].set_clip_on(False)

    def _draw_ref_lines(
        self,
        ax: Axes,
        data_refs: Iterable[RefLine] = (),
        *,
        ax2: Optional[Axes] = None,
        font_size: Optional[float] = None,
    ) -> None:
        """Draw CSV- and CLI-configured horizontal/vertical reference lines."""
        refs = collect_ref_lines(data_refs, self.config)
        if not refs:
            return
        fs = font_size if font_size is not None else self.config.font_size_pt
        draw_ref_lines(ax, refs, font_size=fs, ax2=ax2)

    # ── Output ────────────────────────────────────────────────────────────────

    def _tight_bbox(self, fig: Figure, pad_inches: float) -> str | Bbox:
        """Allow a renderer to preserve a physical dimension when cropping."""
        return "tight"

    def _save(self, fig: Figure) -> None:
        """Save the figure in every format listed in ``config.formats``.

        ``config.output`` is treated as a base path (extension is stripped if
        present so that adding ``.pdf`` / ``.png`` always works correctly).
        """
        cfg = self.config
        base = Path(cfg.output)
        # Strip any existing extension so the base is always clean.
        if base.suffix.lower().lstrip(".") in {"pdf", "png", "svg", "eps"}:
            base = base.with_suffix("")
        base.parent.mkdir(parents=True, exist_ok=True)

        # pad_inches = half the spine linewidth (in inches).
        # bbox_inches='tight' computes the bounding box from drawn content; without
        # this pad the outer half of the right spine (which has no outward ticks to
        # extend the bbox) is outside the saved boundary and appears as 0.5 pt.
        from golden_ratio_plot.config import PT_PER_INCH
        pad_pt = (
            cfg.spine_linewidth_pt / 2.0
            if cfg.tight_pad_pt is None
            else max(0.0, cfg.tight_pad_pt)
        )
        pad = pad_pt / PT_PER_INCH

        saved: list[str] = []
        for fmt in cfg.formats:
            out = base.with_suffix(f".{fmt.lower()}")
            if cfg.preserve_canvas:
                fig.savefig(str(out), format=fmt.lower())
            else:
                fig.savefig(str(out), format=fmt.lower(),
                            bbox_inches=self._tight_bbox(fig, pad), pad_inches=pad)
            saved.append(str(out))
        # Store the list for the caller to print.
        self._saved_paths = saved
