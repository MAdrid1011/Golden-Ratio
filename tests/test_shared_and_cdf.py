"""Unit tests for shared reference lines, CDF mode, and mixed-mode vertical stacking."""

import tempfile
import unittest
from pathlib import Path

from golden_ratio_plot.config import PlotConfig
from golden_ratio_plot.reader import read_cdf_csv, read_csv, read_decomp_csv
from golden_ratio_plot.renderer.ablation import AblationRenderer
from golden_ratio_plot.renderer.cdf import CdfRenderer
from golden_ratio_plot.renderer.decomp import DecompRenderer
from golden_ratio_plot.renderer.stack import MultiPanelStackRenderer
import main as cli_main

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class SharedFeaturesAndCdfTests(unittest.TestCase):
    def test_ablation_and_decomp_support_hline_and_existing_examples(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_ab = Path(tmp) / "ablation_ref"
            cfg_ab = PlotConfig(
                mode="ablation",
                width_pt=240.0,
                output=str(out_ab),
                formats=["pdf", "png"],
                hline=85.0,
                hline_label="Target 85%",
                y_tick_suffix="%",
            )
            AblationRenderer(cfg_ab).render(read_csv(EXAMPLES / "ablation_example_single.csv"))
            self.assertTrue(out_ab.with_suffix(".pdf").exists())
            self.assertTrue(out_ab.with_suffix(".png").exists())

            out_dc = Path(tmp) / "decomp_ref"
            cfg_dc = PlotConfig(
                mode="decomp",
                width_pt=240.0,
                output=str(out_dc),
                formats=["pdf", "png"],
                hline=50.0,
                hline_label="Budget 50 ms",
            )
            DecompRenderer(cfg_dc).render(read_decomp_csv(EXAMPLES / "decomp_pipeline.csv"))
            self.assertTrue(out_dc.with_suffix(".pdf").exists())
            self.assertTrue(out_dc.with_suffix(".png").exists())

    def test_cdf_raw_samples_and_vline(self):
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "lat.csv"
            csv_path.write_text(
                "series,Frame Latency (ms)\n"
                "__caption__,(b) Latency CDF\n"
                "__ylabel__,Cumulative Views (%)\n"
                "__xlim__,0,40\n"
                "__vline__,16.67,16.6 ms (60 FPS)\n"
                "Ours,8.0\nOurs,9.5\nOurs,11.2\nOurs,12.4\n"
                "Baseline,20.0\nBaseline,25.0\nBaseline,31.0\nBaseline,36.0\n",
                encoding="utf-8",
            )
            data = read_cdf_csv(csv_path)
            self.assertEqual(data.series, ["Ours", "Baseline"])
            self.assertEqual(len(data.ref_lines), 1)
            self.assertAlmostEqual(data.ref_lines[0].value, 16.67)
            self.assertAlmostEqual(data.y_data["Ours"][-1], 100.0)

            out = Path(tmp) / "cdf_out"
            cfg = PlotConfig(
                mode="cdf",
                width_pt=240.0,
                output=str(out),
                formats=["pdf", "png"],
                legend_loc="inside_lower_right",
            )
            CdfRenderer(cfg).render(data)
            self.assertTrue(out.with_suffix(".pdf").exists())
            self.assertTrue(out.with_suffix(".png").exists())

    def test_mixed_mode_vertical_stack_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            cdf_csv = Path(tmp) / "cdf.csv"
            cdf_csv.write_text(
                "series,Latency (ms)\n"
                "__caption__,(b) Latency CDF\n"
                "__vline__,16.67,16.6 ms\n"
                "A,9.0\nA,10.0\nA,12.0\n"
                "B,22.0\nB,28.0\nB,35.0\n",
                encoding="utf-8",
            )
            out = Path(tmp) / "stacked"
            rc = cli_main.main([
                "--modes", "ablation", "cdf",
                "--inputs", str(EXAMPLES / "ablation_example_single.csv"), str(cdf_csv),
                "--width_pt", "240",
                "--output", str(out),
                "--formats", "pdf", "png",
            ])
            self.assertEqual(rc, 0)
            self.assertTrue(out.with_suffix(".pdf").exists())
            self.assertTrue(out.with_suffix(".png").exists())


if __name__ == "__main__":
    unittest.main()
