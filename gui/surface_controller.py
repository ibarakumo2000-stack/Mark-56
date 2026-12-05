"""Own the two JARVIS desktop surfaces and switch between them reliably.

The main command centre and floating hologram are two views of one live
assistant. This controller is the single place that changes their visibility,
including the delayed verification needed after a native window-manager show.
"""
from __future__ import annotations

from PyQt6.QtCore import QObject, QTimer, Qt
from PyQt6.QtWidgets import QApplication


class SurfaceController(QObject):
    """Switch between the command centre and the floating hologram."""

    def __init__(self, window, launcher, parent=None):
        super().__init__(parent)
        self.window = window
        self.launcher = launcher
        self._generation = 0
        self._open_attempts = 0

    def show_interface(self) -> None:
        """Show the full command centre; retain the hologram until it is visible."""
        self._generation += 1
        generation = self._generation
        self._open_attempts = 0
        self._restore_window()
        # Native compositors can process top-level mapping after the show call.
        # Verify on a later event-loop turn before hiding the only visible surface.
        QTimer.singleShot(100, lambda: self._verify_interface(generation))

    def _restore_window(self) -> None:
        window = self.window
        try:
            window.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, False)
        except Exception:
            pass
        try:
            window.setWindowState(Qt.WindowState.WindowNoState)
        except Exception:
            pass
        try:
            window.showNormal()
        except Exception:
            pass
        window.show()
        window.raise_()
        window.activateWindow()
        app = QApplication.instance()
        if app is not None:
            try:
                app.setActiveWindow(window)
            except Exception:
                pass

    def _verify_interface(self, generation: int) -> None:
        if generation != self._generation:
            return
        visible = bool(self.window.isVisible()) and not bool(self.window.isMinimized())
        if visible:
            close_chat = getattr(self.launcher, "close_quick_chat", None)
            if callable(close_chat):
                close_chat()
            self.launcher.hide()
            self.launcher.setToolTip("JARVIS command centre is open")
            return

        self._open_attempts += 1
        if self._open_attempts < 4:
            self._restore_window()
            QTimer.singleShot(140, lambda: self._verify_interface(generation))
            return

        # Fail safely: never hide the hologram when the command centre did not
        # become visible. Leave a useful error on the launcher for the user.
        self.launcher.show_launcher()
        self.launcher.setToolTip(
            "JARVIS could not show the full interface. The hologram is still running; "
            "try again or check the application log."
        )
        print("[JARVIS] Could not make the full interface visible after four attempts.")

    def show_hologram(self) -> None:
        """Return to the floating face without stopping the assistant runtime."""
        self._generation += 1  # invalidate any pending interface verification
        close_chat = getattr(self.launcher, "close_quick_chat", None)
        if callable(close_chat):
            close_chat()
        self.window.hide()
        self.launcher.show_launcher()
        self.launcher.raise_()
        self.launcher.setToolTip("JARVIS hologram is active · Right-click for controls")

    def window_state_changed(self, minimized: bool, visible: bool) -> None:
        """Keep taskbar/window-manager minimize and restore actions in sync."""
        if minimized:
            self.show_hologram()
        elif visible:
            self.launcher.hide()
