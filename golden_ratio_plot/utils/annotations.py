"""Shared reference-line and annotation helpers for all Golden-Ratio modes.

Supports horizontal reference lines on left/right y-axes (``axis="y"`` /
``axis="y2"``) and vertical reference lines on the x-axis (``axis="x"``).
Reference lines can be supplied via CSV metadata rows (``__hline__``,
``__right_hline__``, ``__vline__``) or via CLI flags in :class:`PlotConfig`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, List, Optional, Sequence

from matplotlib.axes import Axes

DEFAULT_REF_COLOR: str = "#C62828"
DEFAULT_REF_LINESTYLE: str = "--"
DEFAULT_REF_LINEWIDTH: float = 1.0


@dataclass
class RefLine:
    """Specification for a horizontal or vertical reference threshold line."""

    axis: str  # "y" | "y2" | "x"
    value: float
    label: str = ""
    color: str = DEFAULT_REF_COLOR
    linestyle: str = DEFAULT_REF_LINESTYLE
    linewidth: float = DEFAULT_REF_LINEWIDTH
    pos: str = ""  # placement hint: "left"|"right"|"above"|"below"|"top"|"mid"|"bottom"


def parse_refline_tokens(
    tokens: Sequence[str],
    axis: str,
    *,
    default_color: str = DEFAULT_REF_COLOR,
    default_linestyle: str = DEFAULT_REF_LINESTYLE,
) -> Optional[RefLine]:
    """Parse non-empty tokens from a CSV metadata row into a :class:`RefLine`.

    Accepted token patterns (ignoring blank cells):
      - ``[value]``
      - ``[value, label]``
      - ``[value, label, pos]``
      - ``[value, label, pos, color]``
    """
    cleaned = [t.strip() for t in tokens if t and t.strip()]
    if not cleaned:
        return None
    try:
        value = float(cleaned[0])
    except ValueError:
        return None

    label = cleaned[1] if len(cleaned) >= 2 else ""
    pos = ""
    color = default_color
    linestyle = default_linestyle
    for tok in cleaned[2:]:
        low = tok.lower()
        if low.startswith("#") and len(low) in (4, 7):
            color = tok
        elif low in ("-", "--", "-.", ":"):
            linestyle = tok
        else:
            pos = low
    return RefLine(
        axis=axis,
        value=value,
        label=label,
        color=color,
        linestyle=linestyle,
        pos=pos,
    )


def collect_ref_lines(
    data_refs: Iterable[RefLine],
    cfg: object,
) -> List[RefLine]:
    """Merge CSV-embedded reference lines with CLI-configured reference lines."""
    refs: List[RefLine] = list(data_refs or [])
    ref_color = getattr(cfg, "ref_color", DEFAULT_REF_COLOR) or DEFAULT_REF_COLOR
    ref_ls = getattr(cfg, "ref_linestyle", DEFAULT_REF_LINESTYLE) or DEFAULT_REF_LINESTYLE

    hline = getattr(cfg, "hline", None)
    if hline is not None:
        refs.append(
            RefLine(
                axis="y",
                value=float(hline),
                label=getattr(cfg, "hline_label", ""),
                color=ref_color,
                linestyle=ref_ls,
                pos=getattr(cfg, "hline_pos", ""),
            )
        )

    right_hline = getattr(cfg, "right_hline", None)
    if right_hline is not None:
        refs.append(
            RefLine(
                axis="y2",
                value=float(right_hline),
                label=getattr(cfg, "right_hline_label", ""),
                color=ref_color,
                linestyle=":" if ref_ls == "--" else ref_ls,
                linewidth=1.05,
                pos="right",
            )
        )

    vline = getattr(cfg, "vline", None)
    if vline is not None:
        refs.append(
            RefLine(
                axis="x",
                value=float(vline),
                label=getattr(cfg, "vline_label", ""),
                color=ref_color,
                linestyle=ref_ls,
                pos=getattr(cfg, "vline_pos", ""),
            )
        )

    return refs


def draw_ref_lines(
    ax: Axes,
    ref_lines: Sequence[RefLine],
    *,
    font_size: float,
    ax2: Optional[Axes] = None,
) -> None:
    """Draw horizontal and vertical reference lines with clean non-clipping labels."""
    if not ref_lines:
        return

    lbl_fs = max(5.5, font_size - 0.8)
    bbox_kw = dict(
        boxstyle="square,pad=0.10",
        facecolor="white",
        edgecolor="none",
        alpha=0.86,
    )

    x_lo, x_hi = ax.get_xlim()
    x_span = max(x_hi - x_lo, 1e-9)

    for ref in ref_lines:
        if ref.axis == "y":
            target = ax
            y_lo, y_hi = target.get_ylim()
            y_span = max(y_hi - y_lo, 1e-9)
            target.axhline(
                ref.value,
                color=ref.color,
                linestyle=ref.linestyle,
                linewidth=ref.linewidth,
                zorder=4,
            )
            if ref.label:
                pos = ref.pos.lower()
                align_right = "right" in pos or ("left" not in pos and False)
                if "below" in pos:
                    place_below = True
                elif "above" in pos:
                    place_below = False
                else:
                    # Prefer above the line unless it sits very close to the top spine.
                    place_below = (y_hi - ref.value) < y_span * 0.16
                x_txt = x_hi - x_span * 0.015 if align_right else x_lo + x_span * 0.015
                y_txt = (
                    ref.value - y_span * 0.025
                    if place_below
                    else ref.value + y_span * 0.025
                )
                target.text(
                    x_txt,
                    y_txt,
                    ref.label,
                    ha="right" if align_right else "left",
                    va="top" if place_below else "bottom",
                    fontsize=lbl_fs,
                    color=ref.color,
                    fontweight="bold",
                    bbox=bbox_kw,
                    zorder=6,
                )

        elif ref.axis == "y2" and ax2 is not None:
            r_lo, r_hi = ax2.get_ylim()
            r_span = max(r_hi - r_lo, 1e-9)
            ax2.axhline(
                ref.value,
                color=ref.color,
                linestyle=ref.linestyle,
                linewidth=ref.linewidth,
                zorder=4,
            )
            if ref.label:
                pos = ref.pos.lower()
                if "above" in pos:
                    place_below = False
                elif "below" in pos:
                    place_below = True
                else:
                    place_below = (ref.value - r_lo) >= r_span * 0.14
                align_left = "left" in pos
                x_txt = x_lo + x_span * 0.015 if align_left else x_hi - x_span * 0.015
                y_txt = (
                    ref.value - r_span * 0.025
                    if place_below
                    else ref.value + r_span * 0.03
                )
                ax2.text(
                    x_txt,
                    y_txt,
                    ref.label,
                    ha="left" if align_left else "right",
                    va="top" if place_below else "bottom",
                    fontsize=lbl_fs,
                    color=ref.color,
                    fontweight="bold",
                    bbox=bbox_kw,
                    zorder=6,
                )

        elif ref.axis == "x":
            y_lo, y_hi = ax.get_ylim()
            y_span = max(y_hi - y_lo, 1e-9)
            ax.axvline(
                ref.value,
                color=ref.color,
                linestyle=ref.linestyle,
                linewidth=ref.linewidth,
                zorder=4,
            )
            if ref.label:
                pos = ref.pos.lower()
                if "left" in pos:
                    place_left = True
                elif "right" in pos:
                    place_left = False
                else:
                    place_left = (x_hi - ref.value) < x_span * 0.25

                if "bottom" in pos:
                    y_frac, va = 0.12, "bottom"
                elif "mid" in pos or "center" in pos:
                    y_frac, va = 0.50, "center"
                elif "top" in pos:
                    y_frac, va = 0.90, "top"
                else:
                    y_frac, va = 0.74, "center"

                x_txt = (
                    ref.value - x_span * 0.02
                    if place_left
                    else ref.value + x_span * 0.02
                )
                ax.text(
                    x_txt,
                    y_lo + y_span * y_frac,
                    ref.label,
                    ha="right" if place_left else "left",
                    va=va,
                    fontsize=lbl_fs,
                    color=ref.color,
                    fontweight="bold",
                    bbox=bbox_kw,
                    zorder=6,
                )
