# Golden Ratio Plot

A Python plotting tool with established paper-figure styles and CSV inputs.
Use the three standard modes: **ablation bar charts**, **sensitivity line charts**,
and **comparison + decomposition bar charts**. Bar spacing follows the golden
ratio φ ≈ 1.618; text and decorations use physical sizes and measured layout.

## For AI assistants: reuse the existing modes

**Read [AGENTS.md](AGENTS.md) before plotting. Start with CSV + the standard CLI
and keep the built-in layout and legend placement.** If a standard mode cannot
meet a requirement, prefer a small, reusable improvement to that mode.

**Compose is a last resort and requires the owner's explicit permission before
use.** Explain the specific limitation first. No reply is not permission; if
permission is denied, continue with the existing modes and strategies.

| Figure needed | Start here |
|---|---|
| Grouped bars, ablation, method comparison | `--mode ablation` (default) |
| Stacked bars, component breakdown, solid vs. stacked comparison | `--mode decomp` |
| Parameter sweeps, dual-axis curves, supported bar/line combinations | `--mode sensitivity` |
| Cumulative distribution curves (CDF) / continuous distributions | `--mode cdf` |
| Multiple panels of the same kind | That mode's `--inputs`; `--panel_cols` when needed |
| Stacked heterogeneous standard panels (e.g. bars + CDF) | `--modes ablation cdf --inputs a.csv b.csv` |
| Shared threshold reference lines (all modes) | CSV `__hline__`/`__vline__` or CLI `--hline`/`--vline` |
| Bars with right-axis lines | ablation / decomp `--input_line` / `--input_lines` |
| Parent/child category labels | ablation / decomp `--two_level_xaxis` |

Multiple panels, crowded legends, or spacing adjustments do not by themselves
justify compose. Do not invent JSON, custom legend coordinates, or per-panel
offsets for ordinary plots. Render once with defaults, inspect the result, and
add only options required by the data or the user's request.

---

## Requirements

- Python 3.10+
- matplotlib ≥ 3.7

```bash
pip install -r requirements.txt
```

---

## Quick Start

```bash
# Ablation — single panel
python main.py --input examples/ablation_example_single.csv --output out/fig

# Ablation — single panel with a right-axis line overlay
python main.py --input examples/ablation_example_single.csv \
               --input_line examples/ablation_line_overlay.csv --output out/fig_lines

# Ablation — two stacked panels
python main.py --inputs examples/ablation_example_single.csv \
                       examples/ablation_example_single.csv --output out/fig_multi

# Decomp — 2-bar comparison with stacked decomposition
python main.py --mode decomp \
  --input examples/decomp_pipeline.csv \
  --output out/Decomp_pipeline

# Sensitivity — two panels side by side with interpolation
python main.py --mode sensitivity \
  --inputs examples/demo_sensitivity_lr.csv \
           examples/demo_sensitivity_depth.csv \
  --output out/Sensitivity_demo

# Sensitivity — three panels
python main.py --mode sensitivity \
  --inputs examples/sensitivity_K.csv \
           examples/sensitivity_lambda.csv \
           examples/sensitivity_alpha.csv \
  --output out/Sensitivity
```

Each run writes a `.pdf` and `.png` at the output path. Decomp totals are
optional: add `--show_values` when requested.

Sensitivity keeps **each plotting area square** and exports the **entire figure
at 240 pt wide** by default, including coordinates, text, and legends. Height
is fitted automatically; crowded x tick labels are thinned using their measured
widths without dropping data or shrinking the font. Explicit `--width_pt` changes
the total export width.

Ablation and decomp use a 120 pt default single-panel canvas height at widths
≤ 240 pt, and about 148.3 pt at larger widths. Their default exports crop to
content, so the output size can differ from the canvas. Add `--preserve_canvas`
only when the exact canvas dimensions are required. Spacing and legend-position
overrides are advanced tools, not part of the default plotting workflow.

---

## Documentation

| Topic | File |
|-------|------|
| Ablation bar charts — CSV format, CLI options, multi-panel, line overlay, palette | [docs/ablation.md](docs/ablation.md) |
| Decomp charts — grouped stacked bars, color system, separator rules | [docs/decomp.md](docs/decomp.md) |
| Sensitivity line charts — CSV format, `__ymode__`, `__interp__`, layout rules, axis conventions | [docs/sensitivity.md](docs/sensitivity.md) |
| Compose — last resort, owner permission required | [docs/compose.md](docs/compose.md) |

---

## Project Structure

```
Golden-Ratio/
├── AGENTS.md                    # Default-first workflow for AI assistants
├── golden_ratio_plot/
│   ├── config.py               # PlotConfig dataclass
│   ├── reader.py               # CSV → typed data models
│   ├── renderer/
│   │   ├── base.py             # ACM style, spines, ticks, save
│   │   ├── ablation.py         # Grouped bar chart renderer
│   │   ├── compose.py          # JSON mixed-panel renderer
│   │   ├── decomp.py           # Comparison + decomposition bar chart renderer
│   │   └── sensitivity.py      # Dual-axis line chart renderer
│   └── utils/
│       ├── colors.py           # Palette generation
│       ├── labels.py           # X-axis label wrapping helpers, AXES_WIDTH_FRACTION
│       ├── legend.py           # Legend row packing, stacking, finalization
│       └── ticks.py            # Nice tick / range utilities
├── examples/
│   ├── ablation_example_single.csv
│   ├── ablation_example_double.csv
│   ├── ablation_two_level.csv
│   ├── demo_sensitivity_lr.csv
│   ├── demo_sensitivity_depth.csv
│   ├── compose_two_panel.json
│   ├── compose_timeline.json
│   └── decomp_pipeline.csv
├── docs/
│   ├── ablation.md
│   ├── compose.md
│   ├── decomp.md
│   └── sensitivity.md
├── main.py
└── requirements.txt
```
