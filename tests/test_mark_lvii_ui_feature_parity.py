"""Regression coverage for UI capabilities restored from the Mark-LVII reference."""
from __future__ import annotations

import ast
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class MarkLVIIUiFeatureParityTests(unittest.TestCase):
    def read(self, relative: str) -> str:
        return (ROOT / relative).read_text(encoding="utf-8")

    def test_image_studio_can_preview_on_the_hud(self):
        window = self.read("gui/window.py")
        facade = self.read("ui.py")
        plugin = self.read("plugins/image_studio.py")

        self.assertIn("_image_open_sig = pyqtSignal(str, str)", window)
        self.assertIn("def _on_image_open(", window)
        self.assertIn("def _fit_image(", window)
        self.assertIn("self._hud_cam_stack.addWidget(self._image_cont)", window)
        self.assertIn("def show_image(", facade)
        self.assertIn('getattr(player, "show_image", None)', plugin)

    def test_still_images_do_not_require_qt_multimedia(self):
        window = self.read("gui/window.py")
        self.assertIn("self._image_cont = QWidget()", window)
        self.assertIn("self._image_pixmap = QPixmap()", window)
        self.assertIn("def _on_image_open(", window)
        self.assertIn("pixmap.isNull()", window)

    def test_camera_shutdown_restores_the_active_hud_media_surface(self):
        window = self.read("gui/window.py")
        self.assertIn('if getattr(self, "_image_on", False):', window)
        self.assertIn('elif getattr(self, "_video_on", False):', window)
        self.assertIn("self._hud_cam_stack.setCurrentIndex(3)", window)
        self.assertIn("self._hud_cam_stack.setCurrentIndex(2)", window)

    def test_dev_agent_publishes_live_job_state(self):
        action = self.read("actions/dev_agent.py")
        facade = self.read("ui.py")
        window = self.read("gui/window.py")

        self.assertIn('getattr(player, "show_code_job", None)', action)
        self.assertIn("def show_code_job(", facade)
        self.assertRegex(window, r"_codejob_sig\s*=\s*pyqtSignal\(object\)")
        self.assertIn("self._codejob_sig.connect(self._show_code_job)", window)
        self.assertIn("def _show_code_job(", window)
        self.assertIn('"finished": None', action)

    def test_audio_diagnostics_and_volume_helpers_are_available(self):
        audio = self.read("core/audio_devices.py")
        tree = ast.parse(audio)
        functions = {
            node.name for node in tree.body if isinstance(node, ast.FunctionDef)
        }
        self.assertTrue({
            "measure_input", "play_tone", "get_output_volume", "set_output_volume"
        } <= functions)

    def test_audio_overlay_exposes_live_tests_and_output_level(self):
        overlay = self.read("gui/overlays.py")
        self.assertIn("_level_seen = pyqtSignal(int)", overlay)
        self.assertIn("def _run_test(", overlay)
        self.assertIn("def _on_test_result(", overlay)
        self.assertIn("OUTPUT VOLUME", overlay)
        self.assertIn("sliderReleased.connect(self._apply_volume)", overlay)

    def test_output_volume_helpers_use_safe_system_volume_fallback(self):
        from core import audio_devices

        with patch.object(audio_devices, "_named_windows_output", return_value=None):
            with patch("actions.computer_settings.volume_get", return_value=73):
                self.assertEqual(audio_devices.get_output_volume("Built-in Audio"), 73)

        with patch.object(audio_devices, "_named_windows_output", return_value=None):
            with patch("actions.computer_settings.volume_set") as set_volume:
                with patch("actions.computer_settings.volume_get", return_value=100):
                    self.assertTrue(audio_devices.set_output_volume(140, "Built-in Audio"))
        set_volume.assert_called_once_with(100)


if __name__ == "__main__":
    unittest.main()
