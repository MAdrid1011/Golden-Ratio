# Ablation Study Charts

Ablation mode generates grouped bar charts with 240 pt or 540 pt canvas widths.
Bar spacing follows the golden ratio φ ≈ 1.618; typography and decorations use
physical sizes and automatic layout. Default cropping can change the exported
dimensions; use `--preserve_canvas` when the canvas size must be retained.

---

## Quick Examples

```bash
# Single panel, single column (240 pt)
python main.py --input examples/ablation_example_single.csv --output out/fig

# Single panel, double column (540 pt)
python main.py --input examples/ablation_example_double.csv \
               --output out/fig_wide --width_pt 540

# Multi-panel (two panels stacked vertically, one CSV each)
python main.py --inputs examples/ablation_example_single.csv \
                        examples/ablation_example_single.csv \
               --output out/fig_multi

# Bar chart + right-axis line overlay (single panel)
python main.py --input examples/ablation_example_single.csv \
               --input_line examples/ablation_line_overlay.csv \
               --output out/fig_line

# Single panel with multiple right-axis line overlays
python main.py --input bars.csv --input_lines p95.csv p99.csv \
               --output out/fig_lines

# Multi-panel, each panel with its own right-axis line overlay
python main.py --inputs panel_a.csv panel_b.csv \
               --input_lines line_a.csv line_b.csv \
               --output out/fig_dual_panels

# Two-level x-axis labels from major_group/minor_group columns
python main.py --input examples/ablation_two_level.csv \
               --two_level_xaxis --output out/fig_two_level

# Custom palette and 8 y-axis ticks
python main.py --input examples/ablation_example_single.csv \
               --palette "#3A7FC1" "#E87D3A" "#6DBF67" \
               --y_ticks 8 --output out/fig_custom
```

---

## CSV Format

### Minimum required columns

```csv
group,label,Metric Name
```

| Column | Role |
|--------|------|
| `group` | X-axis tick label. Spaces are word-separators for adaptive wrapping (see below). |
| `label` | Variant name (bar color, legend entry). Must be **identical across all groups**. |
| *(any name)* | Numeric measurement. The column header is used verbatim as the y-axis label — include units here, e.g. `FPS`, `PSNR (dB)`, `Speedup (×)`. |

Optional columns:

| Column | Role |
|--------|------|
| `major_group` | Parent label for a two-level x-axis. Consecutive groups with the same parent are merged under one bold label. |
| `minor_group` | Child label for a two-level x-axis. This replaces the normal `group` tick text when `--two_level_xaxis` is enabled. |

**Example:**

```csv
group,label,Accuracy (%)
Baseline,w/o Attn,82.3
Baseline,w/o Norm,85.1
Baseline,Full,91.4
Encoder,w/o Attn,80.7
Encoder,w/o Norm,83.9
Encoder,Full,89.2
Decoder,w/o Attn,78.5
Decoder,w/o Norm,81.0
Decoder,Full,87.6
```

### Optional metadata rows

Add metadata rows anywhere in the CSV; they are stripped before rendering.

#### `__caption__` — panel subtitle

```csv
__caption__,,(a) Ablation on 4DGS
```

The caption is rendered below the x-axis tick labels, 1 pt larger than the tick-label font, with 2 pt of padding.

### Two-level x-axis

Use `--two_level_xaxis` when each x position needs both a child label and a parent label. The renderer reads `minor_group` for the tick label nearest the axis and `major_group` for the lower parent label. Parent boundary lines are drawn only where the parent changes.

```csv
group,label,major_group,minor_group,Throughput
OPT-SpecDec,NPU,OPT,SpecDec++,1.1
OPT-SpecDec,PIM,OPT,SpecDec++,2.2
OPT-SVIP,NPU,OPT,SVIP,1.0
OPT-SVIP,PIM,OPT,SVIP,2.0
LLaMA-SpecDec,NPU,LLaMA2,SpecDec++,1.2
LLaMA-SpecDec,PIM,LLaMA2,SpecDec++,2.8
```

---

## Multi-panel (`--inputs`)

Pass one CSV per panel; panels are stacked **vertically** by default.
Use `--panel_cols 2` for a two-column grid. Each panel uses the built-in palette;
use consistent label order across CSVs to keep colors aligned.

```bash
python main.py --inputs panel_a.csv panel_b.csv panel_c.csv --output out/fig_abc
```

Each panel's bar area height scales to `1/n` of the single-panel bar height so the chart proportions remain consistent.  Fixed decoration (tick labels, axis titles, legends, captions) adds a constant overhead per panel, so the total figure height grows gracefully.

Give each CSV a `__caption__` row to label panels `(a)`, `(b)`, `(c)` …

---

## Right-axis Line Overlays

Supply a second CSV whose group/label structure mirrors the primary CSV.  Its numeric column is plotted as a line chart on a **right y-axis** aligned to the same group centers.

```bash
python main.py \
  --input  examples/ablation_example_single.csv \
  --input_line examples/ablation_line_overlay.csv \
  --output out/fig_dual
```

The right axis uses the same tick-count target (`--y_ticks`) as the left axis and is independently scaled to maximise the line variation.

Use `--input_lines` with a single `--input` to place multiple line datasets on
the same right axis. Their numeric columns must use the same axis label; text in
parentheses identifies each series in the legend.

```bash
python main.py --input bars.csv --input_lines p95.csv p99.csv \
               --output out/fig_lines
```

---

## CLI Options (Ablation)

### Input / Output

| Flag | Description |
|------|-------------|
| `--input CSV` | Single-panel CSV. Mutually exclusive with `--inputs`. |
| `--inputs CSV …` | One CSV per panel; panels stacked vertically. Mutually exclusive with `--input`. |
| `--input_line CSV` | Secondary CSV for a right-axis line overlay on the single panel. |
| `--input_lines CSV …` | With `--input`, multiple lines on one right axis. With `--inputs`, one line CSV per panel; use `''` to skip a panel. |
| `--output PATH` | Output base path without extension. Both `.pdf` and `.png` are written by default. |
| `--formats fmt …` | Override output formats: any of `pdf png svg eps`. Default: `pdf png`. |

### Layout

| Flag | Default | Description |
|------|---------|-------------|
| `--width_pt` | `240` | Figure width in typographic points. ACM single-column = 240 pt, double-column = 540 pt. |
| `--height_pt` | *(auto)* | Explicit canvas height in pt. Single panel: 120 pt at width ≤ 240 pt, otherwise about 148.3 pt. Multi-panel height is computed separately. |
| `--panel_cols` | `1` | Columns in a multi-panel grid; defaults to vertical stacking. |

### Typography

| Flag | Default | Description |
|------|---------|-------------|
| `--font_size_pt` | `7` | Base tick-label and legend font size in pt. |
| `--label_font_size_pt` | `font_size_pt + 2` | Preferred group-name font size; automatic wrapping may reduce it. Axis titles also use the fitted size. |

### Axes

| Flag | Default | Description |
|------|---------|-------------|
| `--y_ticks` | `5` | Target number of y-axis ticks. The axis engine rounds to the nearest "nice" step. |
| `--y_min` | `0` | Override y-axis lower bound. |
| `--y_max` | *(auto)* | Override y-axis upper bound. |
| `--show_values` | off | Print the numeric value above each bar. |
| `--two_level_xaxis` | off | Use `major_group` and `minor_group` columns for parent/child x-axis labels. |

### Color

| Flag | Default | Description |
|------|---------|-------------|
| `--palette_hue` | `210` | Base hue (0–360°) for the auto-generated palette. Default 210 = cool blue. |
| `--palette HEX …` | *(auto)* | Explicit hex colors, one per legend entry in order (e.g. `#3A7FC1 #E87D3A`). |

---

## X-Axis Label Wrapping

Group names are wrapped automatically to fit the available cell width:

1. **One line** — label fits as-is.
2. **Two lines** — split at the best word boundary; if no clean break exists the algorithm tries mid-word hyphenation to balance both halves.
3. **Three lines** — attempted when no two-line fit is found.
4. **Number labels** `(1) (2) (3)…` — last resort when no text wrap works; a mapping legend row is appended.

When some labels span two lines and others span one, the one-line labels are **vertically centred** in the two-line cell using tick padding — no blank line is inserted below the tick-label area.

---

## ACM Compliance Checklist

| Requirement | How it is met |
|-------------|---------------|
| Max width ≤ 240 pt (single column) | `--width_pt 240` (default) |
| Font size ≥ 7 pt | CLI validation; `rcParams` sets Times New Roman (DejaVu Serif as fallback) |
| 1 pt border on all four sides | All spines at 1 pt weight; equal padding on every edge |
| Tick marks outward | Left and bottom only; right side is tick-free unless a line overlay is used |

---

## Color Palette Details

Without `--palette`, colors are generated with linear lightness steps from L = 0.85 (lightest) to L = 0.25 (darkest) at a fixed hue and saturation, ensuring uniform perceptual separation across all legend entries.

```bash
# Warm orange base hue
python main.py --input examples/ablation_example_single.csv \
               --palette_hue 30 --output out/fig_warm

# Fully custom colors (one hex per label, in legend order)
python main.py --input examples/ablation_example_single.csv \
               --palette "#D62728" "#1F77B4" "#2CA02C" \
               --output out/fig_custom
```
