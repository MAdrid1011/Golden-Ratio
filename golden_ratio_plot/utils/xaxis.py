"""Shared two-level x-axis and panel-caption helpers for all Golden-Ratio modes."""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.transforms import offset_copy

PARENT_BOUNDARY_PAD_PT: float = 1.0


def points_to_pixels(fig: Figure, points: float) -> float:
    return points * fig.dpi / 72.0


def points_to_axes_y(fig: Figure, ax: Axes, points: float) -> float:
    renderer = fig.canvas.get_renderer()
    axes_bbox = ax.get_window_extent(renderer)
    if axes_bbox.height <= 0:
        return 0.0
    return points_to_pixels(fig, points) / axes_bbox.height


def parent_separator_xs(
    groups: List[str],
    separator_xs: List[float],
    parent_map: Dict[str, str],
) -> List[float]:
    """Return separators only where adjacent child groups change parent."""
    parent_separators: List[float] = []
    for i, sx in enumerate(separator_xs):
        left_parent = parent_map.get(groups[i], groups[i])
        right_parent = parent_map.get(groups[i + 1], groups[i + 1])
        if left_parent != right_parent:
            parent_separators.append(sx)
    return parent_separators


def two_level_xaxis_label_layout(
    fig: Figure,
    ax: Axes,
    fontsize: float,
    *,
    gap_pt: float = 2.0,
) -> Tuple[float, float]:
    """Place the parent-label row at a fixed physical gap below child labels."""
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    axes_bbox = ax.get_window_extent(renderer)
    tick_labels = [
        label for label in ax.get_xticklabels()
        if label.get_text().strip()
    ]
    if axes_bbox.height <= 0 or not tick_labels:
        child_drop_pt = fontsize * 1.35 + 2.5
        parent_drop_pt = child_drop_pt + gap_pt
        boundary_drop_pt = parent_drop_pt + fontsize * 1.15 + PARENT_BOUNDARY_PAD_PT
        setattr(ax, "_two_level_drop_pts", (parent_drop_pt, boundary_drop_pt))
        line_h_axes = points_to_axes_y(fig, ax, fontsize * 1.25)
        gap_axes = points_to_axes_y(fig, ax, gap_pt)
        parent_y = -line_h_axes - gap_axes
        return parent_y, parent_y - line_h_axes

    child_bottom_px = min(
        label.get_window_extent(renderer).y0
        for label in tick_labels
    )
    child_drop_pt = max(0.0, (axes_bbox.y0 - child_bottom_px) * 72.0 / fig.dpi)
    parent_drop_pt = child_drop_pt + gap_pt
    boundary_drop_pt = parent_drop_pt + fontsize * 1.15 + PARENT_BOUNDARY_PAD_PT
    setattr(ax, "_two_level_drop_pts", (parent_drop_pt, boundary_drop_pt))

    parent_top_px = child_bottom_px - points_to_pixels(fig, gap_pt)
    parent_y = ax.transAxes.inverted().transform(
        (axes_bbox.x0, parent_top_px)
    )[1]
    parent_bottom_px = parent_top_px - points_to_pixels(
        fig,
        fontsize * 1.15 + PARENT_BOUNDARY_PAD_PT,
    )
    parent_bottom_y = ax.transAxes.inverted().transform(
        (axes_bbox.x0, parent_bottom_px)
    )[1]
    return parent_y, parent_bottom_y


def draw_parent_xlabels(
    ax: Axes,
    groups: List[str],
    group_centers: List[float],
    parent_map: Dict[str, str],
    *,
    fontsize: float,
    y: float,
) -> None:
    """Draw parent labels centered under consecutive child groups."""
    if not groups:
        return
    start = 0
    current = parent_map.get(groups[0], groups[0])
    drop_pts = getattr(ax, "_two_level_drop_pts", None)
    if drop_pts is not None and ax.figure is not None:
        trans = offset_copy(
            ax.get_xaxis_transform(),
            fig=ax.figure,
            x=0.0,
            y=-drop_pts[0],
            units="points",
        )
        y_coord = 0.0
    else:
        trans = ax.get_xaxis_transform()
        y_coord = y
    for i in range(1, len(groups) + 1):
        parent = parent_map.get(groups[i], groups[i]) if i < len(groups) else None
        if parent != current:
            cx = (group_centers[start] + group_centers[i - 1]) / 2.0
            ax.text(
                cx, y_coord, current,
                transform=trans,
                ha="center",
                va="top",
                fontsize=fontsize,
                fontweight="normal",
                clip_on=False,
            )
            if i < len(groups):
                start = i
                current = parent_map.get(groups[i], groups[i])


def draw_two_level_xaxis_boundaries(
    ax: Axes,
    groups: List[str],
    separator_xs: List[float],
    parent_map: Dict[str, str],
    *,
    x_min: float,
    x_max: float,
    linewidth: float,
    bottom: float = -0.205,
) -> None:
    """Extend parent-group separators downward into the two-level label band."""
    trans = ax.get_xaxis_transform()
    parent_boundaries = [x_min, x_max]
    for i, sx in enumerate(separator_xs):
        left_parent = parent_map.get(groups[i], groups[i])
        right_parent = parent_map.get(groups[i + 1], groups[i + 1])
        if left_parent != right_parent:
            parent_boundaries.append(sx)

    drop_pts = getattr(ax, "_two_level_drop_pts", None)
    for sx in parent_boundaries:
        if drop_pts is not None:
            ax.annotate(
                "",
                xy=(sx, 0.0),
                xycoords=trans,
                xytext=(0.0, -drop_pts[1]),
                textcoords="offset points",
                arrowprops=dict(
                    arrowstyle="-",
                    color="black",
                    linewidth=linewidth,
                    shrinkA=0.0,
                    shrinkB=0.0,
                ),
                annotation_clip=False,
                zorder=4,
            )
        else:
            ax.plot(
                [sx, sx],
                [0.0, bottom],
                transform=trans,
                color="black",
                linewidth=linewidth,
                clip_on=False,
                zorder=4,
            )


def draw_panel_caption(
    fig: Figure,
    ax: Axes,
    caption: str,
    *,
    xlbl_fontsize: float,
    caption_font_size_pt: Optional[float] = None,
    two_level_parent_y: Optional[float] = None,
    panel_caption_pad_pt: float = 2.0,
    x_axis_title: str = "",
    xlabel_pad: float = 1.5,
) -> None:
    """Draw a subfigure caption cleanly below either single- or two-level x labels."""
    if not caption:
        if x_axis_title:
            ax.set_xlabel(x_axis_title, fontsize=xlbl_fontsize, labelpad=xlabel_pad)
        return

    cap_fs = caption_font_size_pt if caption_font_size_pt is not None else xlbl_fontsize
    if two_level_parent_y is not None:
        drop_pts = getattr(ax, "_two_level_drop_pts", None)
        if drop_pts is not None:
            caption_transform = offset_copy(
                ax.transAxes,
                fig=fig,
                x=0.0,
                y=-(drop_pts[1] + panel_caption_pad_pt),
                units="points",
            )
            y_anchor = 0.0
        else:
            caption_transform = offset_copy(
                ax.transAxes,
                fig=fig,
                x=0.0,
                y=-(xlbl_fontsize + panel_caption_pad_pt),
                units="points",
            )
            y_anchor = two_level_parent_y
        txt = ax.text(
            0.5,
            y_anchor,
            caption,
            transform=caption_transform,
            ha="center",
            va="top",
            fontsize=cap_fs,
            color="black",
            clip_on=False,
        )
        setattr(ax, "_golden_ratio_caption_artist", txt)
    elif x_axis_title:
        # Both an x-axis title and a subfigure caption: draw x-axis title via
        # set_xlabel and hang the caption cleanly beneath it using a point offset.
        ax.set_xlabel(x_axis_title, fontsize=xlbl_fontsize, labelpad=xlabel_pad)
        txt = ax.text(
            0.5,
            0.0,
            caption,
            transform=offset_copy(
                ax.transAxes,
                fig=fig,
                x=0.0,
                y=-(xlbl_fontsize * 2.55 + xlabel_pad + panel_caption_pad_pt),
                units="points",
            ),
            ha="center",
            va="top",
            fontsize=cap_fs,
            color="black",
            clip_on=False,
        )
        setattr(ax, "_golden_ratio_caption_artist", txt)
    else:
        lbl = ax.set_xlabel(
            caption,
            fontsize=cap_fs,
            labelpad=xlabel_pad,
            color="black",
        )
        setattr(ax, "_golden_ratio_caption_artist", lbl)
