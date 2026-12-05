"""Source-level checks for the modular GUI and legacy import compatibility."""
from __future__ import annotations

import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class GuiPackageArchitectureTests(unittest.TestCase):
    def _classes(self, path: str) -> set[str]:
        tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
        return {node.name for node in tree.body if isinstance(node, ast.ClassDef)}

    def test_hud_metrics_widgets_overlays_and_window_are_separated(self):
        self.assertIn("HudCanvas", self._classes("gui/hud.py"))
        self.assertTrue({"MetricBar", "MetricRing", "NetworkSparkline"} <= self._classes("gui/metrics.py"))
        self.assertTrue({"LogWidget", "FileDropZone"} <= self._classes("gui/widgets.py"))
        self.assertTrue({"SetupOverlay", "CustomizeOverlay", "MemoryOverlay"} <= self._classes("gui/overlays.py"))
        self.assertIn("MainWindow", self._classes("gui/window.py"))

    def test_ui_py_keeps_legacy_facade_and_jarvis_entrypoint(self):
        source = (ROOT / "ui.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        classes = {node.name for node in tree.body if isinstance(node, ast.ClassDef)}
        self.assertIn("JarvisUI", classes)
        self.assertIn("_RootShim", classes)
        self.assertIn("from gui.window import MainWindow", source)
        self.assertIn("from gui.overlays import *", source)
        self.assertIn("from gui.hud import *", source)

    def test_mark56_specific_drawers_remain_wired(self):
        source = (ROOT / "gui/window.py").read_text(encoding="utf-8")
        for marker in (
            "PAIR PHONE / DEVICE", "CHECK FOR UPDATES", "WEBSITE BUILDER",
            "PLATFORM & PERMISSIONS", "ENGINE & PROVIDERS",
        ):
            self.assertIn(marker, source)

    def test_dynamic_config_path_points_to_repository_root(self):
        source = (ROOT / "gui/theme.py").read_text(encoding="utf-8")
        self.assertIn("return Path(__file__).resolve().parent.parent", source)
        self.assertIn('CONFIG_DIR = BASE_DIR / "config"', source)


if __name__ == "__main__":
    unittest.main()
