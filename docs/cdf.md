# CDF & Continuous Distribution Charts

CDF mode (`--mode cdf`) renders empirical cumulative distribution functions (CDFs)
or continuous `(x, y)` curves in Golden-Ratio's ACM typographic style. It shares
the exact same spine, outward-tick, stacked-legend, and horizontal/vertical
reference-line engine as `ablation`, `decomp`, and `sensitivity`.

## Quick Examples

```bash
# Single-column 240 pt CDF from raw sample CSV (auto-sorted empirical CDF)
python main.py --mode cdf --input latencies.csv --output out/fig_cdf

# Explicit x-range + vertical SLA reference line + inside legend
python main.py --mode cdf --input latencies.csv --output out/fig_cdf \
  --x_min 0 --x_max 75 --vline 16.0 --vline_label "16 ms SLA" \
  --legend_loc inside_lower_right

# Vertically stacked 240 pt mixed-mode figure: ablation (top) + cdf (bottom)
python main.py --modes ablation cdf --inputs throughput.csv latencies.csv \
  --width_pt 240 --output out/fig_perf_and_cdf
```

## CSV Formats

### 1. Raw sample CSV (2 columns — recommended for CDFs)

```csv
series,Request Latency (ms)
__caption__,(b) Request Latency CDF
__ylabel__,Cumulative Requests (%)
__xlim__,0,75
__vline__,16.0,16 ms SLA
Method A,9.28
Method A,10.12
Baseline B,23.45
```

Each series' observations are sorted automatically to compute `0–100%` (or `0–1`
with `--cdf_unit fraction`).

### 2. Precomputed XY CSV (3 columns)

```csv
series,Request Latency (ms),Cumulative Requests (%)
Method A,6.1,0.7
Method A,9.3,50.0
```

## Shared Reference-Line Metadata (All Modes)

`__hline__`, `__right_hline__`, and `__vline__` work identically across
`ablation`, `decomp`, `sensitivity`, and `cdf`:

```csv
__hline__,60,60 req/s SLA,left
__vline__,16.0,16 ms SLA,right
```
