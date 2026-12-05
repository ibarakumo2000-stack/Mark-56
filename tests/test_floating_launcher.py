"""Regression tests for the floating desktop launcher integration."""
from __future__ import annotations

import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class FloatingLauncherWiringTests(unittest.TestCase):
    def test_launcher_is_the_default_surface_when_configured(self):
        source = (ROOT / "ui.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        jarvis_ui = next(
            node for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == "JarvisUI"
        )
        init = next(
            node for node in jarvis_ui.body
            if isinstance(node, ast.FunctionDef) and node.name == "__init__"
        )
        init_source = ast.get_source_segment(source, init) or ""
        self.assertIn("self.launcher = FloatingLauncher", init_source)
        self.assertIn("if self._win._ready:", init_source)
        self.assertIn("self.launcher.show_launcher()", init_source)
        self.assertIn("self._win.show()", init_source)

    def test_launcher_commands_use_the_existing_live_runtime_callback(self):
        source = (ROOT / "ui.py").read_text(encoding="utf-8")
        self.assertIn("self.launcher.on_command = cb", source)
        self.assertIn("self.launcher.on_mute = self._win._toggle_mute", source)
        self.assertIn("self.launcher.on_open = self._show_full_interface", source)

    def test_final_live_transcript_is_forwarded_to_launcher(self):
        source = (ROOT / "main.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        jarvis = next(
            node for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == "JarvisLive"
        )
        receive = next(
            node for node in jarvis.body
            if isinstance(node, ast.AsyncFunctionDef) and node.name == "_receive_audio"
        )
        receive_source = ast.get_source_segment(source, receive) or ""
        self.assertIn("self.ui.show_launcher_reply(full_out)", receive_source)
        self.assertIn("if full_out:", receive_source)

    def test_closing_main_window_exits_launcher_and_application(self):
        source = (ROOT / "gui" / "window.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        main_window = next(
            node for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == "MainWindow"
        )
        close_event = next(
            node for node in main_window.body
            if isinstance(node, ast.FunctionDef) and node.name == "closeEvent"
        )
        close_source = ast.get_source_segment(source, close_event) or ""
        self.assertIn("launcher.close()", close_source)
        self.assertIn("event.accept()", close_source)
        self.assertIn("app.quit()", close_source)
        self.assertNotIn("launcher.show_launcher()", close_source)

    def test_launcher_is_a_transparent_holographic_face_not_a_panel(self):
        source = (ROOT / "floating_launcher.py").read_text(encoding="utf-8")
        self.assertIn("WA_TranslucentBackground", source)
        self.assertIn("def paintEvent", source)
        self.assertIn("self._avatar.paint(", source)
        self.assertIn('self._chat_bar.setObjectName("jarvisFloatingChat")', source)
        self.assertIn("self._chat_bar.hide()", source)
        self.assertNotIn("QInputDialog", source)

    def test_hologram_reuses_the_main_holo_avatar(self):
        source = (ROOT / "ui.py").read_text(encoding="utf-8")
        self.assertIn("self.launcher.set_avatar(", source)
        self.assertIn("self._win.hud._avatar", source)
        self.assertIn("floating_hologram_size", (ROOT / "floating_launcher.py").read_text(encoding="utf-8"))
        self.assertIn("QColor(C.PRI)", source)

    def test_right_click_menu_exposes_quick_chat_voice_and_exit(self):
        source = (ROOT / "floating_launcher.py").read_text(encoding="utf-8")
        self.assertIn("def contextMenuEvent", source)
        self.assertIn("def _build_context_menu", source)
        self.assertIn("Quick chat with JARVIS", source)
        self.assertIn("Mute microphone", source)
        self.assertIn("Open full JARVIS interface", source)
        self.assertIn("Quit JARVIS completely", source)
        self.assertIn("QLineEdit", source)
        self.assertIn("def _send_inline_message", source)
        self.assertNotIn("QInputDialog", source)

    def test_hologram_speech_and_blink_are_driven_by_live_hud_avatar(self):
        window_source = (ROOT / "gui" / "window.py").read_text(encoding="utf-8")
        hud_source = (ROOT / "gui" / "hud.py").read_text(encoding="utf-8")
        facade_source = (ROOT / "ui.py").read_text(encoding="utf-8")
        self.assertIn("self.hud.speaking = (state == \"SPEAKING\")", window_source)
        self.assertIn("self._win.hud._avatar", facade_source)
        avatar_source = (ROOT / "core/avatar.py").read_text(encoding="utf-8")
        self.assertIn("self._blink_at", avatar_source)
        self.assertIn("self._mouth", avatar_source)
        self.assertIn("def step(", avatar_source)
        self.assertIn("def paint(", avatar_source)
        self.assertIn("if self._avatar is not None:", hud_source)
        self.assertIn("self._avatar.step(dt, amp, speaking=self.speaking", hud_source)

    def test_hologram_size_has_persistent_bounded_presets(self):
        source = (ROOT / "floating_launcher.py").read_text(encoding="utf-8")
        self.assertIn("max(112, min(280, int(size)))", source)
        self.assertIn('("Compact", 128)', source)
        self.assertIn('("Extra large", 272)', source)
        self.assertIn('setValue("floating_hologram_size", self._base_size)', source)

    def test_launcher_is_draggable_and_can_collapse_or_hide_to_tray(self):
        source = (ROOT / "floating_launcher.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        widget = next(
            node for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == "FloatingLauncher"
        )
        methods = {node.name for node in widget.body if isinstance(node, ast.FunctionDef)}
        self.assertTrue({"mousePressEvent", "mouseMoveEvent", "mouseReleaseEvent"} <= methods)
        self.assertTrue({"toggle_expanded", "hide_to_tray", "show_launcher"} <= methods)
        self.assertIn("WindowStaysOnTopHint", source)
        self.assertIn("QSystemTrayIcon", source)


    def test_minimizing_full_interface_returns_to_hologram_and_restoring_hides_it(self):
        source = (ROOT / "gui" / "window.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        main_window = next(
            node for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == "MainWindow"
        )
        change_event = next(
            node for node in main_window.body
            if isinstance(node, ast.FunctionDef) and node.name == "changeEvent"
        )
        change_source = ast.get_source_segment(source, change_event) or ""
        self.assertIn("QEvent.Type.WindowStateChange", change_source)
        self.assertIn("self.isMinimized()", change_source)
        self.assertIn("self.hide()", change_source)
        self.assertIn("launcher.show_launcher()", change_source)
        self.assertIn("launcher.hide()", change_source)
        self.assertNotIn("app.quit()", change_source)

    def test_full_interface_is_configured_to_stay_above_other_windows(self):
        source = (ROOT / "gui" / "window.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        main_window = next(
            node for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == "MainWindow"
        )
        init = next(
            node for node in main_window.body
            if isinstance(node, ast.FunctionDef) and node.name == "__init__"
        )
        init_source = ast.get_source_segment(source, init) or ""
        self.assertIn("WindowStaysOnTopHint", init_source)

    def test_open_interface_dispatch_is_deferred_until_menu_event_unwinds(self):
        source = (ROOT / "floating_launcher.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        launcher = next(
            node for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == "FloatingLauncher"
        )
        dispatch = next(
            node for node in launcher.body
            if isinstance(node, ast.FunctionDef) and node.name == "_dispatch_open"
        )
        dispatch_source = ast.get_source_segment(source, dispatch) or ""
        self.assertIn("QTimer.singleShot(60, _open_interface)", dispatch_source)
        self.assertIn("self._open_pending = True", dispatch_source)
        self.assertIn("except Exception as exc", dispatch_source)
        self.assertIn("self._open_pending = False", dispatch_source)

    def test_hologram_context_menu_is_non_blocking_and_releases_menu(self):
        source = (ROOT / "floating_launcher.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        launcher = next(
            node for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == "FloatingLauncher"
        )
        context_menu = next(
            node for node in launcher.body
            if isinstance(node, ast.FunctionDef) and node.name == "contextMenuEvent"
        )
        context_source = ast.get_source_segment(source, context_menu) or ""
        self.assertIn("menu.popup(event.globalPos())", context_source)
        self.assertIn("menu.aboutToHide.connect(menu.deleteLater)", context_source)
        self.assertNotIn(".exec(", context_source)

    def test_shared_surface_controller_is_wired_in_both_directions(self):
        ui_source = (ROOT / "ui.py").read_text(encoding="utf-8")
        window_source = (ROOT / "gui" / "window.py").read_text(encoding="utf-8")
        controller_source = (ROOT / "gui" / "surface_controller.py").read_text(encoding="utf-8")
        self.assertIn("self._surface_controller = SurfaceController(self._win, self.launcher)", ui_source)
        self.assertIn("self.launcher.on_open = self._show_full_interface", ui_source)
        self.assertIn("self._win.on_hologram_clicked = self._show_hologram", ui_source)
        self.assertIn("self._surface_controller.show_interface()", ui_source)
        self.assertIn("self._surface_controller.show_hologram()", ui_source)
        self.assertIn('QPushButton("◈  HOLOGRAM")', window_source)
        self.assertIn('setObjectName("returnToHologramButton")', window_source)
        self.assertIn("self._hologram_btn.clicked.connect(self._return_to_hologram)", window_source)
        self.assertIn('getattr(self, "_surface_controller", None)', window_source)
        self.assertIn("self._verify_interface(generation)", controller_source)
        self.assertIn("self.launcher.show_launcher()", controller_source)
        self.assertIn("self.window.hide()", controller_source)

    def test_opening_full_interface_hides_hologram_without_quitting_assistant(self):
        source = (ROOT / "ui.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        jarvis_ui = next(
            node for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == "JarvisUI"
        )
        show_full = next(
            node for node in jarvis_ui.body
            if isinstance(node, ast.FunctionDef) and node.name == "_show_full_interface"
        )
        show_source = ast.get_source_segment(source, show_full) or ""
        self.assertIn("self._surface_controller.show_interface()", show_source)
        self.assertNotIn("self._app.quit()", show_source)


# Exercise the real Qt signal/timer handoff when the full desktop
# dependencies are installed. Lightweight CI jobs without PyQt6 still run the
# source-level regression checks above and skip this integration class.
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PyQt6.QtCore import QEventLoop, QTimer
    from PyQt6.QtWidgets import QApplication
    from floating_launcher import FloatingLauncher
except Exception:  # pragma: no cover - optional in the lightweight CI job
    QApplication = None


@unittest.skipIf(QApplication is None, "PyQt6 desktop dependencies are not installed")
class FloatingLauncherQtDispatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._app = QApplication.instance() or QApplication([])

    def test_surface_controller_switches_both_views_without_exiting(self):
        from PyQt6.QtCore import QEventLoop, QTimer
        from PyQt6.QtWidgets import QApplication, QWidget
        from gui.surface_controller import SurfaceController

        app = QApplication.instance() or QApplication([])
        window = QWidget()
        launcher = QWidget()
        launcher.close_quick_chat = lambda: None
        launcher.show_launcher = launcher.show
        launcher.setToolTip("test")
        controller = SurfaceController(window, launcher)
        try:
            launcher.show()
            controller.show_interface()
            loop = QEventLoop()
            QTimer.singleShot(220, loop.quit)
            loop.exec()
            self.assertTrue(window.isVisible(), "full interface should be visible")
            self.assertFalse(launcher.isVisible(), "hologram should hide after interface is visible")

            controller.show_hologram()
            app.processEvents()
            self.assertFalse(window.isVisible(), "full interface should hide when returning to hologram")
            self.assertTrue(launcher.isVisible(), "hologram should be visible after switching back")
        finally:
            window.close()
            launcher.close()
            app.processEvents()

    def test_open_interface_signal_runs_on_the_next_qt_event_loop_turn(self):
        launcher = FloatingLauncher()
        calls = []
        launcher.on_open = lambda: calls.append("opened")
        try:
            launcher.open_requested.emit()
            # The callback must not run synchronously inside QAction dispatch.
            self.assertEqual(calls, [])
            loop = QEventLoop()
            QTimer.singleShot(180, loop.quit)
            loop.exec()
            self.assertEqual(calls, ["opened"])
        finally:
            launcher._allow_close = True
            launcher.close()


if __name__ == "__main__":
    unittest.main()

