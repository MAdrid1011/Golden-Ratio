"""Check rendered geometry rather than layout implementation details."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import matplotlib.pyplot as plt
from PIL import Image

from golden_ratio_plot.config import PT_PER_INCH, PlotConfig
from golden_ratio_plot.reader import read_sensitivity_csv
from golden_ratio_plot.renderer.sensitivity import SensitivityRenderer


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class SensitivityLayoutTests(unittest.TestCase):
    def render_and_check(self, filenames, *, width_pt=240, panel_cols=1):
        datasets = [read_sensitivity_csv(EXAMPLES / name) for name in filenames]
        with tempfile.TemporaryDirectory() as output_dir:
            config = PlotConfig(
                mode="sensitivity", width_pt=width_pt, panel_cols=panel_cols,
                output=str(Path(output_dir) / "figure"), formats=["png", "svg"],
            )
            renderer = SensitivityRenderer(config)
            original_save = renderer._save
            visible_labels = []

            def check_and_save(fig):
                fig.canvas.draw()
                backend = fig.canvas.get_renderer()
                tight = fig.get_tightbbox(backend)
                self.assertGreaterEqual(tight.x0, -0.01)
                self.assertLessEqual(tight.x1 * PT_PER_INCH, width_pt + 0.01)
                # Every primary and twin axis must retain a square plot area.
                for ax in fig.axes:
                    box = ax.get_window_extent(backend)
                    self.assertAlmostEqual(box.width, box.height, places=5)
                for ax, data in zip(fig.axes[:len(datasets)], datasets):
                    labels = [label for label in ax.get_xticklabels()
                              if label.get_visible() and label.get_text()]
                    boxes = [label.get_window_extent(backend) for label in labels]
                    for left, right in zip(boxes, boxes[1:]):
                        self.assertLessEqual(left.x1, right.x0)
                    texts = [label.get_text() for label in labels]
                    self.assertEqual(texts[0], data.x_values[0])
                    self.assertEqual(texts[-1], data.x_values[-1])
                    self.assertTrue(all(label.get_fontsize() >= config.font_size_pt
                                        for label in labels))
                    for values in data.left_data.values():
                        self.assertTrue(any(
                            list(line.get_xdata()) == list(range(len(data.x_values)))
                            and list(line.get_ydata()) == values
                            for line in ax.lines
                        ))
                    visible_labels.append(texts)
                original_save(fig)

            try:
                with patch.object(renderer, "_save", side_effect=check_and_save):
                    renderer.render_sensitivity(datasets)
                with Image.open(Path(output_dir) / "figure.png") as image:
                    # PNG dimensions round to a whole pixel at the chosen DPI.
                    actual_width_pt = image.width / image.info["dpi"][0] * PT_PER_INCH
                    self.assertAlmostEqual(actual_width_pt, width_pt, delta=0.25)
                import xml.etree.ElementTree as ET
                svg = ET.parse(Path(output_dir) / "figure.svg").getroot()
                self.assertAlmostEqual(float(svg.attrib["width"].removesuffix("pt")),
                                       width_pt, places=5)
            finally:
                plt.close("all")
            return visible_labels

    def test_single_panel_fills_requested_width(self):
        self.render_and_check(["sensitivity_K.csv"])

    def test_decimal_ticks_fit_default_three_panel_figure(self):
        self.render_and_check([
            "sensitivity_K.csv", "sensitivity_lambda.csv", "sensitivity_alpha.csv",
        ])

    def test_wide_figure_keeps_all_ticks_that_fit(self):
        names = ["sensitivity_K.csv", "sensitivity_lambda.csv", "sensitivity_alpha.csv"]
        visible = self.render_and_check(names, width_pt=540)
        for texts, name in zip(visible, names):
            self.assertEqual(texts, read_sensitivity_csv(EXAMPLES / name).x_values)

    def test_two_row_grid_keeps_square_panels(self):
        self.render_and_check([
            "demo_sensitivity_lr.csv", "demo_sensitivity_depth.csv",
            "demo_sensitivity_lr.csv", "demo_sensitivity_depth.csv",
        ], panel_cols=2)


if __name__ == "__main__":
    unittest.main()
