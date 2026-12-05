"""Main command-centre window; feature wiring remains Mark 56-owned."""
from __future__ import annotations
from gui.theme import *
from gui.metrics import *
from gui.hud import *
from gui.widgets import *
from gui.overlays import *
from floating_launcher import FloatingLauncher

class MainWindow(QMainWindow):
    _log_sig        = pyqtSignal(str)
    _state_sig      = pyqtSignal(str)
    _content_sig    = pyqtSignal(str, str)   # (title, text) — thread-safe content display
    _codejob_sig    = pyqtSignal(object)     # coding-agent progress snapshot
    _image_open_sig = pyqtSignal(str, str)   # local still image path and title
    _reconfig_sig   = pyqtSignal()           # trigger setup overlay from any thread
    _camera_sig     = pyqtSignal(bytes)      # show camera frame preview (small overlay)
    _cam_stream_sig = pyqtSignal(bool)       # True=start live stream, False=stop
    _cam_frame_sig  = pyqtSignal(bytes)      # live camera frame → HUD area
    _video_open_sig  = pyqtSignal(str, str, bool, str)  # video, title, muted, audio
    _wake_btns_sig   = pyqtSignal()          # wake state resolved off-thread
    _video_close_sig = pyqtSignal()
    _video_mute_sig  = pyqtSignal(bool)
    _clipboard_sig  = pyqtSignal(str)        # clipboard text changed (thread-safe)
    _confirm_sig    = pyqtSignal(str, str)   # (title, detail) — irreversible-action gate
    _confirm_hide_sig = pyqtSignal()
    _wake_dl_sig    = pyqtSignal(bool, str)  # wake-word install finished (ok, message)
    _quiz_sig       = pyqtSignal(str, object, object)  # (topic, questions, grader)
    _quiz_hide_sig  = pyqtSignal()
    _review_sig     = pyqtSignal(str, str, object, object)  # document review payload
    _update_check_sig = pyqtSignal(object, bool)  # update result, whether user requested it
    _update_download_sig = pyqtSignal(bool, str)  # verified download result, path or error

    def __init__(self, face_path: str):
        super().__init__()
        # Keep the full JARVIS command centre above ordinary application windows.
        # The floating hologram has the same hint, so either surface remains reachable.
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self._face_path = face_path

        # Load customization from config
        _cfg = _read_full_config()
        self._assistant_name: str = (_cfg.get("assistant_name") or "JARVIS").strip()
        _display = self._assistant_name.upper()

        # Apply the saved UI colour BEFORE panels/stylesheets are built
        _ui_color = (_cfg.get("ui_color") or "").strip()
        if _ui_color and _ui_color.lower() != DEFAULT_UI_COLOR:
            apply_ui_accent(_ui_color)

        self.setWindowTitle(f"{_display} — {APP_VERSION}")
        self.setMinimumSize(_MIN_W, _MIN_H)
        self.resize(_DEFAULT_W, _DEFAULT_H)

        screen = QApplication.primaryScreen().availableGeometry()
        self.move(
            (screen.width()  - _DEFAULT_W) // 2,
            (screen.height() - _DEFAULT_H) // 2,
        )

        self.on_text_command   = None
        self.on_remote_clicked = None   # callable: () -> (url, key) | None
        self.on_pair_device_clicked = None  # callable: () -> device-management URL | None
        self.on_interrupt      = None   # callable: () -> None — stop JARVIS mid-speech
        self.on_voice_change   = None   # callable: () -> None — rebuild session with new voice
        self.on_audio_device_change = None  # callable: () -> None — reopen audio streams
        self.on_provider_change = None  # callable: () -> None — reconnect with the selected engine
        self.on_hologram_clicked = None  # callable: return to the floating assistant face
        self._confirm_overlay  = None   # live ConfirmBanner, if one is on screen
        self.get_plugins       = None   # callable: () -> list[dict], set by JarvisLive
        self.get_plugin_settings = None # callable: () -> list[dict] settings schemas, set by JarvisLive
        self.on_wake_toggle    = None   # callable: (enable: bool) -> str, set by JarvisLive
        self.on_wake_manual    = None   # callable: () -> None — manual sleep/wake
        self.on_push_to_talk   = None   # callable: (enable: bool) -> str scope
        self.ptt_hold          = None   # callable: (held: bool) -> None — windowed chord
        self.wake_get_state    = None   # callable: () -> dict {enabled, awake, ready}
        self._muted            = False
        self._current_file: str | None = None
        self._remote_overlay: RemoteKeyOverlay | None = None
        self._customize_overlay: CustomizeOverlay | None = None

        central = QWidget()
        central.setStyleSheet(f"background: {C.BG};")
        self.setCentralWidget(central)
        self.setStyleSheet(
            f"QToolTip {{ background: {C.PANEL}; color: {C.TEXT}; border: 1px solid {C.BORDER_B};"
            f" padding: 4px 8px; }}")

        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_header())

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        self._left_panel = self._build_left_panel()
        body.addWidget(self._left_panel, stretch=0)

        # Center column: HUD + resizable content panel via QSplitter
        self.hud = HudCanvas(face_path, _display)
        self.hud.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._content_panel = self._build_content_panel()
        self._quiz_panel = self._build_quiz_panel()

        # Live camera container — replaces HUD when camera stream is active
        _cam_cont = QWidget()
        _cam_cont.setStyleSheet("background: #000308;")
        _cam_v = QVBoxLayout(_cam_cont)
        _cam_v.setContentsMargins(0, 0, 0, 0)
        _cam_v.setSpacing(0)
        _cam_hdr = QHBoxLayout()
        _cam_hdr.setContentsMargins(8, 5, 8, 5)
        _cam_title = QLabel("◈  CAMERA FEED")
        _cam_title.setFont(QFont(_mono(), 8, QFont.Weight.Bold))
        _cam_title.setStyleSheet(f"color: {C.PRI}; background: transparent;")
        _cam_hdr.addWidget(_cam_title)
        _cam_hdr.addStretch()
        _cam_x = QPushButton("✕  CLOSE")
        _cam_x.setFont(QFont(_mono(), 8, QFont.Weight.Bold))
        _cam_x.setCursor(Qt.CursorShape.PointingHandCursor)
        _cam_x.setStyleSheet(f"""
            QPushButton {{
                color: {C.TEXT_DIM}; background: transparent;
                border: none; padding: 2px 6px;
            }}
            QPushButton:hover {{ color: {C.PRI}; }}
        """)
        _cam_x.clicked.connect(self.stop_camera_stream)
        _cam_hdr.addWidget(_cam_x)
        _cam_v.addLayout(_cam_hdr)
        self._cam_live_lbl = QLabel()
        self._cam_live_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._cam_live_lbl.setStyleSheet("background: transparent;")
        self._cam_live_lbl.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        _cam_v.addWidget(self._cam_live_lbl, stretch=1)

        # ── Video surface ────────────────────────────────────────────────
        # Built exactly like the camera page above and stacked beside it,
        # because it is the same idea: something takes the centre of the HUD
        # for a while and then gives it back. Sharing the stack rather than
        # inventing a second mechanism means the avatar, the camera and a video
        # can never be on screen at once.
        self._video_split = False        # is the sound a separate stream?
        self._video_auto_muted = False   # did JARVIS close the mic, or the user?
        # A plain flag rather than reading the widget. video_is_playing() is
        # called from plugin threads, and reading a widget's state from one is
        # not something to rely on; an attribute is.
        self._video_on = False
        self._video_cont = QWidget()
        self._video_cont.setStyleSheet(f"background: {C.BG};")
        _vid_v = QVBoxLayout(self._video_cont)
        _vid_v.setContentsMargins(8, 6, 8, 8)
        _vid_v.setSpacing(4)

        _vid_hdr = QHBoxLayout()
        self._video_title = QLabel("▶  VIDEO")
        self._video_title.setFont(QFont(_mono(), 9, QFont.Weight.Bold))
        self._video_title.setStyleSheet(f"color: {C.PRI}; background: transparent;")
        _vid_hdr.addWidget(self._video_title)
        _vid_hdr.addStretch()

        def _vid_btn(text: str) -> QPushButton:
            b = QPushButton(text)
            b.setFont(QFont(_mono(), 8, QFont.Weight.Bold))
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(f"""
                QPushButton {{
                    color: {C.TEXT_DIM}; background: transparent;
                    border: none; padding: 2px 6px;
                }}
                QPushButton:hover {{ color: {C.PRI}; }}
            """)
            return b

        # Muted is the default and the button says so, because a soundtrack
        # talking over JARVIS is the one way this feature could make the
        # assistant worse rather than better.
        self._video_mute_btn = _vid_btn("🔇  SOUND OFF")
        self._video_mute_btn.clicked.connect(self._toggle_video_mute)
        _vid_hdr.addWidget(self._video_mute_btn)

        _vid_x = _vid_btn("✕  CLOSE")
        _vid_x.clicked.connect(self.stop_video)
        _vid_hdr.addWidget(_vid_x)
        _vid_v.addLayout(_vid_hdr)

        if HAVE_VIDEO:
            # A GRAPHICS ITEM, NOT A QVideoWidget.
            #
            # QVideoWidget gets a native window of its own, and a native window
            # is painted by the compositor above every ordinary widget that
            # shares the screen with it — so the settings drawer opened
            # *underneath* the video and raise_() could not help, because the
            # two are not in the same painting order at all. A video item drawn
            # into a QGraphicsView goes through Qt's own painter like any other
            # widget, and anything laid over it stays over it.
            self._video_scene = QGraphicsScene(self)
            self._video_item = QGraphicsVideoItem()
            self._video_scene.addItem(self._video_item)
            self._video_widget = QGraphicsView(self._video_scene)
            self._video_widget.setStyleSheet("background: #000; border: none;")
            self._video_widget.setFrameShape(QGraphicsView.Shape.NoFrame)
            self._video_widget.setHorizontalScrollBarPolicy(
                Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self._video_widget.setVerticalScrollBarPolicy(
                Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self._video_widget.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
            )
            _vid_v.addWidget(self._video_widget, stretch=1)

            self._video_audio = QAudioOutput()
            self._video_audio.setMuted(True)
            self._video_player = QMediaPlayer()
            self._video_player.setVideoOutput(self._video_item)
            # Keep the picture filling the view as the window is resized.
            self._video_item.nativeSizeChanged.connect(self._fit_video)
            self._video_player.setAudioOutput(self._video_audio)
            self._video_player.errorOccurred.connect(self._on_video_error)

            # A SECOND player, for sound that arrives separately.
            #
            # YouTube no longer serves a single stream carrying both picture and
            # sound — not for new uploads and not for old ones; checked against
            # three videos including the oldest on the site, and every one of
            # them offered zero combined formats. Picture and sound are two
            # URLs, so they are two players, started together and nudged back
            # into line by the timer below.
            #
            # A local file or a direct video URL still uses the first player
            # alone: one stream, one player, nothing to synchronise.
            self._video_sound = QMediaPlayer()
            self._video_sound_out = QAudioOutput()
            self._video_sound_out.setMuted(True)
            self._video_sound.setAudioOutput(self._video_sound_out)

            self._video_sync = QTimer(self)
            self._video_sync.setInterval(1000)
            self._video_sync.timeout.connect(self._sync_video_sound)
        else:
            self._video_scene = None
            self._video_item = None
            self._video_widget = None
            self._video_player = None
            self._video_audio = None
            self._video_sound = None
            self._video_sound_out = None
            self._video_sync = None
            _miss = QLabel("Video playback is not available in this Qt install.")
            _miss.setAlignment(Qt.AlignmentFlag.AlignCenter)
            _miss.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")
            _vid_v.addWidget(_miss, stretch=1)

        # Stack: 0 = animated HUD, 1 = live camera, 2 = video
        self._hud_cam_stack = QStackedWidget()
        self._hud_cam_stack.addWidget(self.hud)
        self._hud_cam_stack.addWidget(_cam_cont)
        self._hud_cam_stack.addWidget(self._video_cont)

        # Still images share the media stack with the HUD, camera and video.
        # This page is independent of Qt Multimedia, so generated images remain
        # viewable even on systems where video codecs are not installed.
        self._image_cont = QWidget()
        self._image_cont.setStyleSheet(f"background: {C.BG};")
        image_layout = QVBoxLayout(self._image_cont)
        image_layout.setContentsMargins(8, 6, 8, 8)
        image_layout.setSpacing(4)
        image_header = QHBoxLayout()
        self._image_title_lbl = QLabel("◧  IMAGE")
        self._image_title_lbl.setTextFormat(Qt.TextFormat.PlainText)
        self._image_title_lbl.setFont(QFont(_mono(), 9, QFont.Weight.Bold))
        self._image_title_lbl.setStyleSheet(f"color: {C.PRI}; background: transparent;")
        image_header.addWidget(self._image_title_lbl)
        image_header.addStretch()
        image_close = QPushButton("✕  CLOSE")
        image_close.setFont(QFont(_mono(), 8, QFont.Weight.Bold))
        image_close.setCursor(Qt.CursorShape.PointingHandCursor)
        image_close.setStyleSheet(
            f"QPushButton {{ color: {C.TEXT_DIM}; background: transparent; border: none; padding: 2px 6px; }}"
            f"QPushButton:hover {{ color: {C.PRI}; }}"
        )
        image_close.clicked.connect(self._on_video_close)
        image_header.addWidget(image_close)
        image_layout.addLayout(image_header)
        self._image_label = QLabel("No image is open")
        self._image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._image_label.setStyleSheet("background: #000; color: #607080;")
        self._image_label.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        image_layout.addWidget(self._image_label, 1)
        self._image_pixmap = QPixmap()
        self._image_on = False
        self._hud_cam_stack.addWidget(self._image_cont)

        self._center_split = QSplitter(Qt.Orientation.Vertical)
        self._center_split.setStyleSheet(f"""
            QSplitter::handle {{
                background: {C.BORDER};
                height: 4px;
            }}
            QSplitter::handle:hover {{
                background: {C.PRI_DIM};
            }}
        """)
        self._center_split.addWidget(self._hud_cam_stack)
        self._center_split.addWidget(self._content_panel)
        self._center_split.addWidget(self._quiz_panel)
        self._center_split.setStretchFactor(0, 3)
        self._center_split.setStretchFactor(1, 1)
        self._center_split.setCollapsible(0, False)
        body.addWidget(self._center_split, stretch=5)

        self._right_panel = self._build_right_panel()
        body.addWidget(self._right_panel, stretch=0)

        root.addLayout(body, stretch=1)
        root.addWidget(self._build_footer())

        # Quick-access drawer (floating overlay, built after central widget layout is done)
        self._quick_drawer = self._build_quick_drawer()
        self._ctrl_drawer = self._build_controls_drawer()
        self._warm_wake_state()
        self._update_autostart_btn(self._check_autostart())
        from memory.config_manager import get_brief_enabled as _gbe
        self._update_brief_btn(_gbe())

        self._clock_tmr = QTimer(self)
        self._clock_tmr.timeout.connect(self._tick_clock)
        self._clock_tmr.start(1000)
        self._tick_clock()

        # Metric update timer
        self._metric_tmr = QTimer(self)
        self._metric_tmr.timeout.connect(self._update_metrics)
        self._metric_tmr.start(2000)
        self._update_metrics()

        self._automation_tmr = QTimer(self)
        self._automation_tmr.timeout.connect(self._refresh_tasks)
        self._automation_tmr.start(2500)
        self._refresh_tasks()

        self._log_sig.connect(self._log.append_log)
        self._state_sig.connect(self._apply_state)
        self._content_sig.connect(self._show_content)
        self._codejob_sig.connect(self._show_code_job)
        self._image_open_sig.connect(self._on_image_open)
        self._reconfig_sig.connect(self._show_setup)
        self._camera_sig.connect(self._show_camera_frame)
        self._confirm_sig.connect(self._show_confirm_banner)
        self._confirm_hide_sig.connect(self._hide_confirm_banner)
        self._cam_stream_sig.connect(self._on_cam_stream)
        self._cam_frame_sig.connect(self._on_cam_frame)
        self._wake_btns_sig.connect(self._refresh_wake_btns)
        self._video_open_sig.connect(self._on_video_open)
        self._video_close_sig.connect(self._on_video_close)
        self._video_mute_sig.connect(self._on_video_mute)
        self._clipboard_sig.connect(self._show_clipboard_panel)
        self._wake_dl_sig.connect(self._on_wake_install_done)
        self._quiz_sig.connect(self._show_quiz)
        self._quiz_hide_sig.connect(self._hide_quiz)
        self._review_sig.connect(self._show_review)
        self._update_check_sig.connect(self._show_update_result)
        self._update_download_sig.connect(self._show_update_download_result)
        QTimer.singleShot(12000, self._start_auto_update_check)
        self._cam_stop = threading.Event()

        # Camera preview overlay (child of central widget, positioned in resizeEvent)
        self._cam_preview = _CameraPreview(self.centralWidget())

        # Clipboard panel (child of central widget, bottom-center)
        self._clipboard_panel = ClipboardPanel(self.centralWidget())
        self._clipboard_panel.action_requested.connect(self._on_clipboard_action)
        QApplication.clipboard().dataChanged.connect(self._on_clipboard_changed)

        self._overlay: SetupOverlay | None = None
        self._ready = self._check_config()
        if not self._ready:
            self._show_setup()

        sc_mute = QShortcut(QKeySequence("F4"), self)
        sc_mute.activated.connect(self._toggle_mute)
        sc_full = QShortcut(QKeySequence("F11"), self)
        sc_full.activated.connect(self._toggle_fullscreen)
        sc_intr = QShortcut(QKeySequence("Escape"), self)
        sc_intr.activated.connect(self._do_interrupt)

    def showEvent(self, e):
        super().showEvent(e)
        # One orchestrated moment: the window eases in on first show. A timer
        # guarantees full opacity afterwards even if the animation never runs
        # (some Linux setups without a compositor ignore window opacity).
        if getattr(self, "_faded_in", False):
            return
        self._faded_in = True
        try:
            self.setWindowOpacity(0.0)
            anim = QPropertyAnimation(self, b"windowOpacity", self)
            anim.setDuration(420)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.start()
            self._fade_anim = anim
        except Exception:
            self.setWindowOpacity(1.0)
        QTimer.singleShot(900, lambda: self.setWindowOpacity(1.0))

    def _show_camera_frame(self, img_bytes: bytes):
        """Slot — display camera preview overlay (main thread)."""
        self._cam_preview.show_frame(img_bytes)
        cw = self.centralWidget()
        pw = _CameraPreview._W
        ph = self._cam_preview.height()
        self._cam_preview.setGeometry(
            cw.width() - _RIGHT_W - pw - 12,
            cw.height() - ph - 28,
            pw, ph,
        )

    # --- Live camera stream in HUD area ------------------------------------
    def _on_cam_stream(self, start: bool) -> None:
        if start:
            self._hud_cam_stack.setCurrentIndex(1)
        else:
            # The camera may have been stopped because another HUD surface
            # (image/video) was requested while its worker was shutting down.
            # Restore that surface instead of unconditionally uncovering the
            # avatar underneath it.
            if getattr(self, "_image_on", False):
                self._hud_cam_stack.setCurrentIndex(3)
            elif getattr(self, "_video_on", False):
                self._hud_cam_stack.setCurrentIndex(2)
            else:
                self._hud_cam_stack.setCurrentIndex(0)
            self._cam_live_lbl.clear()

    def _on_cam_frame(self, data: bytes) -> None:
        px = QPixmap()
        px.loadFromData(data)
        if not px.isNull():
            w, h = self._cam_live_lbl.width(), self._cam_live_lbl.height()
            if w > 1 and h > 1:
                self._cam_live_lbl.setPixmap(
                    px.scaled(w, h,
                              Qt.AspectRatioMode.KeepAspectRatio,
                              Qt.TransformationMode.SmoothTransformation)
                )

    def start_camera_stream(self) -> None:
        self._cam_stop.clear()
        self._cam_stream_sig.emit(True)
        t = threading.Thread(target=self._cam_loop, daemon=True, name="cam-stream")
        t.start()

    def _cam_loop(self) -> None:
        try:
            import cv2
            # Reuse camera index detected by screen_processor (cached in api_keys.json)
            cam_idx = 0
            try:
                import json as _j
                cfg = _j.loads((CONFIG_DIR / "api_keys.json").read_text())
                cam_idx = int(cfg.get("camera_index", 0))
            except Exception:
                pass
            try:
                backend = cv2.CAP_DSHOW if _OS == "Windows" else cv2.CAP_ANY
            except AttributeError:
                backend = 0
            cap = cv2.VideoCapture(cam_idx, backend)
            if not cap.isOpened():
                cap = cv2.VideoCapture(0)
            if not cap.isOpened():
                return
            # warm-up frames
            for _ in range(5):
                cap.read()
            while not self._cam_stop.wait(0.033) and cap.isOpened():
                ret, frame = cap.read()
                if ret and frame is not None:
                    _, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 65])
                    self._cam_frame_sig.emit(buf.tobytes())
            cap.release()
        except Exception as e:
            print(f"[Camera] Stream error: {e}")
        finally:
            self._cam_stream_sig.emit(False)

    def stop_camera_stream(self) -> None:
        self._cam_stop.set()

    # --- Video in the HUD area ---------------------------------------------
    #
    # Everything below runs on the Qt thread. Plugins and the assistant reach it
    # through the signals above, the same way every other panel is driven, so a
    # background thread never touches a widget.
    def _on_video_open(self, source: str, title: str, muted: bool,
                       audio_source: str = "") -> None:
        if not HAVE_VIDEO or not self._video_player:
            self.write_log("SYS: Video playback is not available in this Qt "
                           "install.")
            return
        # A video and the live camera cannot share the centre of the HUD.
        self._cam_stop.set()

        self._image_on = False
        self._image_pixmap = QPixmap()
        self._image_label.clear()
        self._video_mute_btn.setVisible(True)
        self._video_title.setText(f"▶  {(title or 'VIDEO')[:44].upper()}")
        self._video_split = bool(audio_source)
        self._set_video_muted(bool(muted))

        url = (QUrl.fromLocalFile(source) if Path(source).exists()
               else QUrl(source))
        self._video_player.setSource(url)
        if self._video_split:
            self._video_sound.setSource(QUrl(audio_source))
        self._hud_cam_stack.setCurrentIndex(2)
        self._video_on = True
        # Re-run now that the video counts as playing: _set_video_muted ran
        # before this line and saw no video, so its mic check was a no-op.
        self._sync_mic_for_video()
        self._video_player.play()
        if self._video_split:
            self._video_sound.play()
            self._video_sync.start()

    def _on_image_open(self, path: str, title: str = "") -> None:
        """Show a local still image in the central media surface."""
        image_path = Path(str(path or "")).expanduser()
        if not image_path.is_file():
            self.write_log(f"ERR: Image file was not found: {image_path}")
            return
        pixmap = QPixmap(str(image_path))
        if pixmap.isNull():
            self.write_log(
                f"ERR: Could not read image '{image_path.name}'. "
                "This image format may not be supported by Qt."
            )
            return

        # Stop competing centre surfaces and release any active video resources.
        self._cam_stop.set()
        if self._video_sync:
            self._video_sync.stop()
        for player in (self._video_player, self._video_sound):
            if player:
                player.stop()
                player.setSource(QUrl())
        self._video_split = False
        self._video_on = False
        self._image_pixmap = pixmap
        self._image_on = True
        self._image_title_lbl.setText(f"◧  {(title or image_path.name)[:48]}")
        self._image_label.setText("")
        self._set_video_muted(True)
        self._video_mute_btn.setVisible(False)
        self._hud_cam_stack.setCurrentIndex(3)
        self._fit_image()
        self._sync_mic_for_video()

    def _fit_image(self, *_args) -> None:
        """Fit the original still image into the available media viewport."""
        if not getattr(self, "_image_on", False) or self._image_pixmap.isNull():
            return
        width = max(1, self._image_label.width() - 12)
        height = max(1, self._image_label.height() - 12)
        self._image_label.setPixmap(
            self._image_pixmap.scaled(
                width,
                height,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )

    def _fit_video(self, *_a) -> None:
        """Size the picture to the panel, keeping its shape."""
        if not (self._video_item and self._video_widget):
            return
        try:
            native = self._video_item.nativeSize()
            if native.isEmpty():
                return
            view = self._video_widget.viewport().size()
            scale = min(view.width() / native.width(),
                        view.height() / native.height())
            w, h = native.width() * scale, native.height() * scale
            self._video_item.setSize(QSizeF(w, h))
            self._video_scene.setSceneRect(0, 0, w, h)
            self._video_widget.centerOn(self._video_item)
        except Exception:
            pass

    def _on_video_close(self) -> None:
        if self._video_sync:
            self._video_sync.stop()
        for p in (self._video_player, self._video_sound):
            if p:
                p.stop()
                p.setSource(QUrl())
        self._video_split = False
        self._video_on = False
        self._image_on = False
        self._image_pixmap = QPixmap()
        self._image_label.clear()
        self._video_mute_btn.setVisible(True)
        self._hud_cam_stack.setCurrentIndex(0)
        self._sync_mic_for_video()      # gives the microphone back

    def _set_video_muted(self, muted: bool) -> None:
        """Silence whichever output is carrying the sound for this video."""
        muted = bool(muted)
        if self._video_audio:
            # When the sound is a separate stream this player has none, but
            # muting it too costs nothing and keeps the two paths identical.
            self._video_audio.setMuted(muted)
        if self._video_sound_out:
            self._video_sound_out.setMuted(muted)
        self._sync_video_mute_btn()
        self._sync_mic_for_video()

    def _on_video_mute(self, muted: bool) -> None:
        self._set_video_muted(muted)

    def _sync_mic_for_video(self) -> None:
        """Close the microphone while the video is making sound.

        JARVIS subtracts its OWN output from the microphone — that is what
        core/echo.py does — but a video plays through a different output
        entirely, so the guard has never heard of it and the assistant answers
        the film. There is no arrangement in which an open microphone and a
        loudspeaker in the same room do not do that.

        So the microphone closes for exactly as long as the sound is on, and
        opens again by itself the moment it goes off or the video is closed.
        Only if JARVIS closed it: a microphone the user muted themselves stays
        muted, and pressing the mute key during a video hands the decision back
        to them for good.
        """
        sound_on = bool(self._video_on and self._video_sound_out
                        and not self._video_sound_out.isMuted())
        if sound_on and not self._muted:
            self._video_auto_muted = True
            self._set_muted(True, "The video's sound is on — silence it, close "
                                  "it, or press F4 to talk. Typing still works.")
        elif not sound_on and self._video_auto_muted:
            self._video_auto_muted = False
            self._set_muted(False, "The video is quiet again.")

    def _sync_video_sound(self) -> None:
        """Keep the separate soundtrack in step with the picture.

        Two players started at the same moment do not stay together: they buffer
        independently, and measured on a real stream they were about half a
        second apart after nine seconds. So the sound is nudged back to the
        picture whenever it drifts far enough to hear — and only then, because
        correcting a smaller gap is itself audible.
        """
        if not (self._video_split and self._video_sound and self._video_player):
            return
        try:
            if self._video_player.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
                return
            drift = self._video_sound.position() - self._video_player.position()
            if abs(drift) > 300:
                self._video_sound.setPosition(self._video_player.position())
        except Exception:
            pass

    def _sync_video_mute_btn(self) -> None:
        out = self._video_sound_out if self._video_split else self._video_audio
        muted = bool(out and out.isMuted())
        self._video_mute_btn.setText("🔇  SOUND OFF" if muted else "🔊  SOUND ON")

    def _toggle_video_mute(self) -> None:
        out = self._video_sound_out if self._video_split else self._video_audio
        if out:
            self._set_video_muted(not out.isMuted())

    def _on_video_error(self, *_a) -> None:
        err = ""
        try:
            err = self._video_player.errorString()
        except Exception:
            pass
        self.write_log(f"SYS: The video could not be played{(' — ' + err) if err else ''}.")
        self._on_video_close()

    def stop_video(self) -> None:
        self._video_close_sig.emit()

    def video_is_playing(self) -> bool:
        return bool(self._video_on)

    # ------------------------------------------------------------------
    # Icon generation — arc-reactor style, rendered with Pillow
    # ------------------------------------------------------------------
    @staticmethod
    def _build_jarvis_icon(out_path: Path) -> bool:
        """
        Render a JARVIS arc-reactor icon at 4× resolution and downsample
        for crisp results at all sizes. Saves a multi-res .ico to out_path.
        Returns True on success.
        """
        try:
            import math
            import PIL.Image
            import PIL.ImageDraw
            import PIL.ImageFilter
        except ImportError:
            return False

        CYAN   = (0, 212, 255)
        DIM    = (0, 100, 140)
        DARK   = (0, 6, 10)
        GLOW   = (0, 160, 200)
        WHITE  = (220, 240, 255)

        def _render(sz: int) -> PIL.Image.Image:
            S  = sz * 4                     # draw at 4× then downscale
            img = PIL.Image.new("RGBA", (S, S), (0, 0, 0, 0))
            d   = PIL.ImageDraw.Draw(img)
            cx = cy = S // 2

            # ── filled background circle ──────────────────────────────────
            R = S // 2 - 2
            d.ellipse([cx-R, cy-R, cx+R, cy+R], fill=(*DARK, 255))

            # ── outer border ring ─────────────────────────────────────────
            lw = max(2, S // 40)
            d.ellipse([cx-R, cy-R, cx+R, cy+R],
                      outline=(*CYAN, 220), width=lw)

            # ── mid decorative ring ───────────────────────────────────────
            R2 = int(R * 0.72)
            d.ellipse([cx-R2, cy-R2, cx+R2, cy+R2],
                      outline=(*DIM, 180), width=max(1, lw // 2))

            # ── 6 radial spokes (hex bolt) ────────────────────────────────
            R_inner = int(R * 0.30)
            R_outer = int(R * 0.62)
            spoke_w = max(1, S // 80)
            for i in range(6):
                angle = math.radians(i * 60 - 30)
                x1 = cx + int(R_inner * math.cos(angle))
                y1 = cy + int(R_inner * math.sin(angle))
                x2 = cx + int(R_outer * math.cos(angle))
                y2 = cy + int(R_outer * math.sin(angle))
                d.line([x1, y1, x2, y2], fill=(*GLOW, 200), width=spoke_w)

            # ── 6 tick marks on outer ring ────────────────────────────────
            for i in range(6):
                angle = math.radians(i * 60)
                for dr in range(lw * 2):
                    rx = (R - lw - dr)
                    d.point(
                        [cx + int(rx * math.cos(angle)),
                         cy + int(rx * math.sin(angle))],
                        fill=(*WHITE, 220),
                    )

            # ── inner glowing ring ────────────────────────────────────────
            Ri = int(R * 0.26)
            d.ellipse([cx-Ri, cy-Ri, cx+Ri, cy+Ri],
                      outline=(*CYAN, 255), width=max(2, lw))

            # ── bright glow soft blur applied before core ─────────────────
            # (draw a slightly larger cyan circle on a separate layer)
            glow_layer = PIL.Image.new("RGBA", (S, S), (0, 0, 0, 0))
            gd = PIL.ImageDraw.Draw(glow_layer)
            Rc = int(R * 0.13)
            gd.ellipse([cx-Rc*2, cy-Rc*2, cx+Rc*2, cy+Rc*2],
                       fill=(*CYAN, 110))
            glow_layer = glow_layer.filter(PIL.ImageFilter.GaussianBlur(S // 14))
            img = PIL.Image.alpha_composite(img, glow_layer)
            d   = PIL.ImageDraw.Draw(img)

            # ── core dot ──────────────────────────────────────────────────
            d.ellipse([cx-Rc, cy-Rc, cx+Rc, cy+Rc], fill=(*WHITE, 255))

            # ── downscale to target size ──────────────────────────────────
            return img.resize((sz, sz), PIL.Image.LANCZOS)

        try:
            sizes  = [256, 128, 64, 48, 32, 16]
            frames = [_render(s) for s in sizes]
            frames[0].save(
                out_path,
                format="ICO",
                append_images=frames[1:],
                sizes=[(s, s) for s in sizes],
            )
            return True
        except Exception as e:
            print(f"[Shortcut] ⚠️  Icon generation failed: {e}")
            return False

    @staticmethod
    def _create_lnk_windows(lnk: str, target: str, args: str,
                             work_dir: str, icon_loc: str) -> None:
        """
        Create a Windows .lnk shortcut WITHOUT launching PowerShell or cmd.
        Tries win32com (pywin32) first; falls back to wscript.exe + VBScript.
        wscript.exe is a GUI-mode host — it never opens a console window.
        """
        # ── Option 1: pywin32 (pure Python COM, zero subprocess) ──────────
        try:
            from win32com.client import Dispatch   # type: ignore
            sh = Dispatch("WScript.Shell")
            sc = sh.CreateShortCut(lnk)
            sc.TargetPath       = target
            sc.Arguments        = f'"{args}"'
            sc.WorkingDirectory = work_dir
            sc.Description      = "J.A.R.V.I.S AI Assistant"
            sc.IconLocation     = icon_loc
            sc.save()
            return
        except ImportError:
            pass

        # ── Option 2: wscript.exe + VBScript (always available on Windows,
        #    GUI-mode executable — never opens a console window) ────────────
        vbs = "\n".join([
            'Set ws = CreateObject("WScript.Shell")',
            f'Set sc = ws.CreateShortcut("{lnk}")',
            f'sc.TargetPath = "{target}"',
            f'sc.Arguments = Chr(34) & "{args}" & Chr(34)',
            f'sc.WorkingDirectory = "{work_dir}"',
            'sc.Description = "J.A.R.V.I.S AI Assistant"',
            f'sc.IconLocation = "{icon_loc}"',
            'sc.Save',
        ])
        import tempfile
        fd, tmp = tempfile.mkstemp(suffix=".vbs")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(vbs)
            proc = subprocess.Popen(
                ["wscript.exe", "/nologo", tmp],
                creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NO_WINDOW,
            )
            proc.wait(timeout=10)
        finally:
            try:
                os.unlink(tmp)
            except Exception:
                pass

    @staticmethod
    def _get_desktop_dir() -> Path:
        """
        Resolve the user's REAL desktop directory instead of assuming
        ~/Desktop, which breaks when:
          • OneDrive "Known Folder Move" relocates the desktop
            (C:/Users/x/OneDrive/Desktop) — very common on Win 10/11;
          • the XDG desktop is localized on Linux (~/Masaüstü,
            ~/Schreibtisch, ~/Bureau, …).
        Falls back to ~/Desktop only as a last resort.
        """
        home = Path.home()
        _os = platform.system()

        if _os == "Windows":
            # ── 1) SHGetKnownFolderPath(FOLDERID_Desktop) — the canonical
            #       answer; follows OneDrive redirection. No dependencies. ──
            try:
                import ctypes
                from ctypes import wintypes

                class _GUID(ctypes.Structure):
                    _fields_ = [("Data1", wintypes.DWORD),
                                ("Data2", wintypes.WORD),
                                ("Data3", wintypes.WORD),
                                ("Data4", ctypes.c_ubyte * 8)]

                # FOLDERID_Desktop {B4BFCC3A-DB2C-424C-B029-7FE99A87C641}
                fid = _GUID(0xB4BFCC3A, 0xDB2C, 0x424C,
                            (ctypes.c_ubyte * 8)(0xB0, 0x29, 0x7F, 0xE9,
                                                 0x9A, 0x87, 0xC6, 0x41))
                buf = ctypes.c_wchar_p()
                if ctypes.windll.shell32.SHGetKnownFolderPath(
                        ctypes.byref(fid), 0, None, ctypes.byref(buf)) == 0:
                    p = Path(buf.value)
                    ctypes.windll.ole32.CoTaskMemFree(buf)
                    if p.is_dir():
                        return p
            except Exception:
                pass

            # ── 2) Registry: User Shell Folders (may contain %VARS%) ──────
            try:
                import winreg
                with winreg.OpenKey(
                        winreg.HKEY_CURRENT_USER,
                        r"Software\Microsoft\Windows\CurrentVersion"
                        r"\Explorer\User Shell Folders") as key:
                    val, _t = winreg.QueryValueEx(key, "Desktop")
                p = Path(os.path.expandvars(val))
                if p.is_dir():
                    return p
            except Exception:
                pass

        elif _os == "Linux":
            # ── xdg-user-dir honours localized names (~/Masaüstü, …) ──────
            try:
                out = subprocess.run(["xdg-user-dir", "DESKTOP"],
                                     capture_output=True, text=True, timeout=5)
                p = Path(out.stdout.strip())
                if out.stdout.strip() and p != home and p.is_dir():
                    return p
            except Exception:
                pass
            try:
                cfg = home / ".config" / "user-dirs.dirs"
                for line in cfg.read_text(encoding="utf-8").splitlines():
                    line = line.strip()
                    if line.startswith("XDG_DESKTOP_DIR"):
                        val = line.split("=", 1)[1].strip().strip('"')
                        p = Path(val.replace("$HOME", str(home)))
                        if p != home and p.is_dir():
                            return p
            except Exception:
                pass

        # macOS: ~/Desktop is always the real path (localization is
        # display-only). Everything else lands here as a last resort.
        return home / "Desktop"

    def _create_desktop_shortcut(self):
        """
        Create a desktop shortcut on Windows / macOS / Linux.
        Never opens a terminal, console, or PowerShell window on any platform.
        """
        import stat as _stat
        script  = Path(__file__).resolve().parent / "main.py"
        python  = Path(sys.executable)
        desktop = self._get_desktop_dir()

        # Arc-reactor icon (.ico — also exported as .png for Linux/macOS)
        ico_path = Path(__file__).resolve().parent / "config" / "jarvis.ico"
        if not ico_path.exists():
            self._build_jarvis_icon(ico_path)

        try:
            _os = platform.system()

            # ── Windows ───────────────────────────────────────────────────────
            if _os == "Windows":
                pythonw  = python.parent / "pythonw.exe"
                target   = str(pythonw if pythonw.exists() else python)
                lnk      = str(desktop / "J.A.R.V.I.S.lnk")
                icon_loc = str(ico_path) if ico_path.exists() else f"{target},0"
                self._create_lnk_windows(lnk, target, str(script),
                                         str(script.parent), icon_loc)

            # ── macOS — proper .app bundle (no Terminal window) ───────────────
            elif _os == "Darwin":
                app     = desktop / "J.A.R.V.I.S.app"
                mac_dir = app / "Contents" / "MacOS"
                res_dir = app / "Contents" / "Resources"
                mac_dir.mkdir(parents=True, exist_ok=True)
                res_dir.mkdir(exist_ok=True)

                # Launcher executable (bash — runs as background process,
                # macOS does NOT open Terminal for executables inside .app bundles)
                launcher = mac_dir / "JARVIS"
                launcher.write_text(
                    "#!/usr/bin/env bash\n"
                    f'cd "{script.parent}"\n'
                    f'exec "{python}" "{script}"\n'
                )
                launcher.chmod(launcher.stat().st_mode
                               | _stat.S_IEXEC | _stat.S_IXGRP | _stat.S_IXOTH)

                # Minimal Info.plist (required for .app recognition)
                (app / "Contents" / "Info.plist").write_text(
                    '<?xml version="1.0" encoding="UTF-8"?>\n'
                    '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
                    '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
                    '<plist version="1.0"><dict>\n'
                    '  <key>CFBundleExecutable</key><string>JARVIS</string>\n'
                    '  <key>CFBundleIdentifier</key>'
                    '<string>com.jarvis.assistant</string>\n'
                    '  <key>CFBundleName</key><string>J.A.R.V.I.S</string>\n'
                    '  <key>CFBundlePackageType</key><string>APPL</string>\n'
                    '  <key>CFBundleVersion</key><string>1.0</string>\n'
                    '</dict></plist>\n'
                )

                # Optional: copy icon as .icns (skip silently if Pillow is missing)
                try:
                    import PIL.Image
                    icns = res_dir / "AppIcon.icns"
                    PIL.Image.open(ico_path).save(icns, format="ICNS")
                    # Inject icon reference into plist
                    plist = app / "Contents" / "Info.plist"
                    txt = plist.read_text()
                    plist.write_text(
                        txt.replace(
                            '</dict></plist>',
                            '  <key>CFBundleIconFile</key>'
                            '<string>AppIcon</string>\n</dict></plist>\n',
                        )
                    )
                except Exception:
                    pass  # icon is optional

            # ── Linux — .desktop file (Terminal=false, no console) ────────────
            else:
                # Export .ico → .png for better desktop integration
                png_path = ico_path.with_suffix(".png")
                if not png_path.exists() and ico_path.exists():
                    try:
                        import PIL.Image
                        PIL.Image.open(ico_path).resize(
                            (256, 256), PIL.Image.LANCZOS
                        ).save(png_path, format="PNG")
                    except Exception:
                        png_path = ico_path  # fallback to .ico

                icon_line = f"Icon={png_path}\n" if png_path.exists() else ""
                desk = desktop / "J.A.R.V.I.S.desktop"
                desk.write_text(
                    "[Desktop Entry]\n"
                    "Name=J.A.R.V.I.S\n"
                    f"Exec={python} {script}\n"
                    f"Path={script.parent}\n"
                    "Type=Application\n"
                    "Terminal=false\n"
                    "Categories=Utility;\n"
                    + icon_line
                )
                desk.chmod(desk.stat().st_mode | 0o755)

            self._log.append_log("SYS: Desktop shortcut created.")
        except Exception as e:
            self._log.append_log(f"ERR: Shortcut failed — {e}")

    def _toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        cw = self.centralWidget()
        # Responsive three-column sizing: preserve readable side rails while
        # giving the live HUD the space left by the actual window width.
        if hasattr(self, "_left_panel") and hasattr(self, "_right_panel"):
            width = max(1, self.width())
            left_width = max(158, min(218, int(width * 0.19)))
            right_width = max(248, min(340, int(width * 0.28)))
            if self._left_panel.width() != left_width:
                self._left_panel.setFixedWidth(left_width)
            if self._right_panel.width() != right_width:
                self._right_panel.setFixedWidth(right_width)
            if hasattr(self, "_quick_drawer") and self._quick_drawer.isVisible():
                self._position_quick_drawer()
            if hasattr(self, "_ctrl_drawer") and self._ctrl_drawer.isVisible():
                self._position_ctrl_drawer()
        if self._overlay and self._overlay.isVisible():
            ow, oh = 460, 390
            self._overlay.setGeometry(
                (cw.width()  - ow) // 2,
                (cw.height() - oh) // 2,
                ow, oh,
            )
        if self._remote_overlay and self._remote_overlay.isVisible():
            ow, oh = RemoteKeyOverlay._OW, RemoteKeyOverlay._OH
            self._remote_overlay.setGeometry(
                (cw.width()  - ow) // 2,
                (cw.height() - oh) // 2,
                ow, oh,
            )
        if self._customize_overlay and self._customize_overlay.isVisible():
            ow, oh = CustomizeOverlay._OW, CustomizeOverlay._OH
            self._customize_overlay.setGeometry(
                (cw.width()  - ow) // 2,
                (cw.height() - oh) // 2,
                ow, oh,
            )
        # Camera preview — bottom-right corner of the center/HUD area
        pw = _CameraPreview._W
        ph = self._cam_preview.height() or _CameraPreview._H
        self._cam_preview.setGeometry(
            cw.width() - _RIGHT_W - pw - 12,
            cw.height() - ph - 28,
            pw, ph,
        )
        # Clipboard panel — bottom-center
        if hasattr(self, '_clipboard_panel') and self._clipboard_panel.isVisible():
            self._position_clipboard_panel()
        # Quick drawer — reposition if open
        if hasattr(self, '_quick_drawer') and self._quick_drawer.isVisible():
            self._position_quick_drawer()
        if hasattr(self, '_ctrl_drawer') and self._ctrl_drawer.isVisible():
            self._position_ctrl_drawer()
        self._fit_video()
        if getattr(self, "_image_on", False):
            self._fit_image()

    def _push_metrics(self) -> None:
        """Feed the latest readings to whichever look is on screen."""
        vals = getattr(self, "_metric_vals", None)
        if not vals:
            return
        for key, (pct, text) in vals.items():
            self._metric_widgets[self._metric_style][key].set_value(pct, text)

    def _apply_metrics_style(self) -> None:
        style = self._metric_style
        self._rings_box.setVisible(style == "rings")
        self._bars_box.setVisible(style == "bars")
        self._push_metrics()      # the set that was hidden missed the last readings

    def _refresh_metrics_btn(self) -> None:
        rings = self._metric_style == "rings"
        self._metrics_btn.setText("◎  METRICS: CIRCLES" if rings else "▬  METRICS: BARS")
        self._metrics_btn.setStyleSheet(f"""
            QPushButton {{ background: {C.PANEL2}; color: {C.PRI};
                border: 1px solid {C.BORDER_A}; border-radius: 3px;
                text-align: left; padding: 0 8px; }}
            QPushButton:hover {{ color: {C.WHITE}; border: 1px solid {C.BORDER_B}; }}""")
        self._metrics_btn.setToolTip(
            "System readouts as round gauges. Tap to switch to bars."
            if rings else
            "System readouts as slim bars. Tap to switch to round gauges.")

    def _toggle_metrics_style(self) -> None:
        """Cycle the system-metrics look and remember it for the next launch."""
        styles = _METRIC_STYLES
        i = styles.index(self._metric_style) if self._metric_style in styles else 0
        self._metric_style = styles[(i + 1) % len(styles)]
        _save_metrics_style(self._metric_style)
        self._apply_metrics_style()
        self._refresh_metrics_btn()
        self._log.append_log("SYS: Metrics switched to circles." if self._metric_style == "rings"
                             else "SYS: Metrics switched to bars.")

    def _update_metrics(self):
        # Nothing to refresh while minimised or hidden — and this app is meant to
        # sit running all day, so don't wake psutil for an invisible panel.
        if self.isMinimized() or not self.isVisible():
            return
        snap = _metrics.snapshot()

        cpu = snap["cpu"]
        mem = snap["mem"]

        net = snap["net"]
        if net < 1.0:
            net_str = f"{net*1024:.0f}\nKB/s"
        else:
            net_str = f"{net:.1f}\nMB/s"
        net_pct = min(100, net * 10)  # 10 MB/s = %100

        gpu = snap["gpu"]
        tmp = snap["tmp"]

        if hasattr(self, "_network_sparkline"):
            self._network_sparkline.set_values(snap.get("net_history", [net]))

        self._metric_vals = {
            "cpu": (cpu, f"{cpu:.0f}%"),
            "mem": (mem, f"{mem:.0f}%"),
            "net": (net_pct, net_str),
            "gpu": (gpu, f"{gpu:.0f}%") if gpu >= 0 else (0, "N/A"),
            "tmp": (min(100, (tmp / 100) * 100), f"{tmp:.0f}°C") if tmp >= 0 else (0, "N/A"),
        }
        self._push_metrics()

        try:
            boot_t  = psutil.boot_time()
            elapsed = time.time() - boot_t
            h = int(elapsed // 3600)
            m = int((elapsed % 3600) // 60)
            self._uptime_lbl.setText(f"UP  {h:02d}:{m:02d}")
        except Exception:
            self._uptime_lbl.setText("UP  --:--")

        # Enumerating every process is the costliest call here (noticeably so on
        # Windows); the count barely moves, so refresh it every 5th tick (~10 s).
        self._m_tick = getattr(self, "_m_tick", 0) + 1
        if self._m_tick % 5 == 1:
            try:
                self._proc_txt = f"PROC  {len(psutil.pids())}"
            except Exception:
                self._proc_txt = "PROC  --"
        self._proc_lbl.setText(getattr(self, "_proc_txt", "PROC  --"))


    def _build_header(self) -> QWidget:
        w = QWidget()
        w.setObjectName("hdr")
        w.setFixedHeight(60)
        w.setStyleSheet(f"""
            #hdr {{
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                            stop:0 {C.PANEL}, stop:1 {C.DARK});
                border-bottom: 1px solid {C.BORDER};
            }}
        """)
        lay = QHBoxLayout(w)
        lay.setContentsMargins(18, 0, 18, 0)
        lay.setSpacing(8)

        badge = QLabel("JARVIS")
        badge.setFont(_sans_font(9, True, 2.0))
        badge.setStyleSheet(f"color: {C.PRI_DIM}; background: transparent; border: none; padding: 0 4px;")
        lay.addWidget(badge)
        lay.addSpacing(6)

        _btn_css = f"""
            QPushButton {{
                background: transparent; color: {C.TEXT_MED};
                border: 1px solid {C.BORDER}; border-radius: 9px;
            }}
            QPushButton:hover {{ color: {C.PRI}; border-color: {C.PRI_DIM}; background: {C.PRI_GHO}; }}
            QPushButton:checked {{ color: {C.PRI}; border-color: {C.PRI}; background: {C.PRI_GHO}; }}
        """
        self._drawer_btn = QPushButton("⚙")
        self._drawer_btn.setFixedSize(32, 32)
        self._drawer_btn.setFont(QFont(_sans(), 11))
        self._drawer_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._drawer_btn.setStyleSheet(_btn_css)
        self._drawer_btn.setCheckable(True)
        self._drawer_btn.setToolTip("Setup — things you set once")
        self._drawer_btn.clicked.connect(self._toggle_drawer)
        lay.addWidget(self._drawer_btn)

        # A SECOND drawer, split by how often a thing is touched: setup behind ⚙,
        # the everyday switches behind 🎛 — each list stays short enough to read.
        self._ctrl_btn = QPushButton("🎛")
        self._ctrl_btn.setFixedSize(32, 32)
        self._ctrl_btn.setFont(QFont(_sans(), 11))
        self._ctrl_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._ctrl_btn.setToolTip("Controls — the everyday switches")
        self._ctrl_btn.setStyleSheet(_btn_css)
        self._ctrl_btn.setCheckable(True)
        self._ctrl_btn.clicked.connect(self._toggle_controls)
        lay.addWidget(self._ctrl_btn)
        lay.addStretch()

        mid = QVBoxLayout(); mid.setSpacing(1)
        _disp = self._assistant_name.upper()
        self._title_lbl = QLabel(_disp)
        self._title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._title_lbl.setFont(_sans_font(17, True, 6))
        self._title_lbl.setStyleSheet(f"color: {C.PRI}; background: transparent;")
        mid.addWidget(self._title_lbl)
        _sub_text = ("A Friendly Assistant"
                     if _disp in ("JARVIS", "J.A.R.V.I.S")
                     else "Personal AI Assistant")
        self._sub_lbl = QLabel(_sub_text)
        self._sub_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._sub_lbl.setFont(_sans_font(8, False, 1.2))
        self._sub_lbl.setStyleSheet(f"color: {C.PRI_DIM}; background: transparent;")
        mid.addWidget(self._sub_lbl)
        lay.addLayout(mid)
        lay.addStretch()

        # Live state pill — the one glanceable answer to "is it listening?"
        self._pill_state = ""
        self._state_pill = QLabel()
        self._state_pill.setFont(_sans_font(7.5, True, 1.2))
        self._state_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._state_pill.setFixedHeight(24)
        self._state_pill.setMinimumWidth(112)
        self._style_state_pill("INITIALISING")
        lay.addWidget(self._state_pill)
        lay.addSpacing(10)

        right_col = QVBoxLayout(); right_col.setSpacing(1)
        self._clock_lbl = QLabel("00:00:00")
        self._clock_lbl.setFont(QFont(_mono(), 14, QFont.Weight.Bold))
        self._clock_lbl.setStyleSheet(f"color: {C.PRI}; background: transparent;")
        self._clock_lbl.setAlignment(Qt.AlignmentFlag.AlignRight)
        right_col.addWidget(self._clock_lbl)
        self._date_lbl = QLabel("")
        self._date_lbl.setFont(_sans_font(8))
        self._date_lbl.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")
        self._date_lbl.setAlignment(Qt.AlignmentFlag.AlignRight)
        right_col.addWidget(self._date_lbl)
        lay.addLayout(right_col)

        self._hologram_btn = QPushButton("◈  HOLOGRAM")
        self._hologram_btn.setObjectName("returnToHologramButton")
        self._hologram_btn.setFixedHeight(32)
        self._hologram_btn.setMinimumWidth(112)
        self._hologram_btn.setFont(_sans_font(7.5, True, 0.3))
        self._hologram_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._hologram_btn.setToolTip("Return to the floating JARVIS hologram")
        self._hologram_btn.setStyleSheet(f"""
            QPushButton {{
                color: {C.PRI}; background: {C.PRI_GHO};
                border: 1px solid {C.PRI_DIM}; border-radius: 9px;
                padding: 0 10px; font-weight: 700;
            }}
            QPushButton:hover {{ color: {C.WHITE}; background: {C.PANEL2}; border-color: {C.PRI}; }}
            QPushButton:pressed {{ background: {C.PANEL}; }}
        """)
        self._hologram_btn.clicked.connect(self._return_to_hologram)
        lay.addWidget(self._hologram_btn)
        return w

    def _style_state_pill(self, state: str) -> None:
        st = (state or "").upper()
        if st == self._pill_state:
            return
        self._pill_state = st
        if st == "MUTED":
            col = C.MUTED_C
        elif st == "SPEAKING":
            col = C.PRI
        elif st in ("THINKING", "PROCESSING"):
            col = C.ACC2
        elif st in ("INITIALISING", "INITIALIZING", ""):
            col = C.TEXT_DIM
        else:
            col = C.GREEN
        self._state_pill.setText(f"●  {st.title() if st else 'Ready'}")
        self._state_pill.setStyleSheet(
            f"color: {col}; background: {C.PANEL2}; border: 1px solid {C.BORDER};"
            f"border-radius: 12px; padding: 0 12px;")

    def _tick_clock(self):
        self._clock_lbl.setText(time.strftime("%H:%M:%S"))
        self._date_lbl.setText(time.strftime("%a %d %b %Y"))

    def _build_left_panel(self) -> QWidget:
        w = QWidget()
        w.setObjectName("leftPanel")
        w.setFixedWidth(_LEFT_W)
        w.setStyleSheet(f"#leftPanel {{ background: {C.DARK}; border-right: 1px solid {C.BORDER}; }}")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 12, 8, 12)
        lay.setSpacing(6)

        hdr = QLabel("System")
        hdr.setFont(_sans_font(8.5, True, 1.0))
        hdr.setStyleSheet(f"color: {C.TEXT_MED}; background: transparent; padding: 0 2px 4px 2px;")
        lay.addWidget(hdr)

        # Both looks are built once and share one data path; the style only
        # decides which set is visible, so switching is instant and costs nothing.
        _spec = (("cpu", "CPU", C.PRI), ("mem", "MEM", C.ACC2), ("net", "NET", C.GREEN),
                 ("gpu", "GPU", C.ACC), ("tmp", "TMP", "#ff6688"))
        self._metric_style = _get_metrics_style()       # the one used last time
        self._metric_vals  = None
        self._metric_widgets = {
            "rings": {k: MetricRing(lbl, col) for k, lbl, col in _spec},
            "bars":  {k: MetricBar(lbl, col)  for k, lbl, col in _spec},
        }

        r = self._metric_widgets["rings"]
        self._rings_box = QWidget()
        grid = QGridLayout(self._rings_box)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(4)
        grid.setVerticalSpacing(2)
        grid.addWidget(r["cpu"], 0, 0)
        grid.addWidget(r["mem"], 0, 1)
        grid.addWidget(r["net"], 1, 0)
        grid.addWidget(r["gpu"], 1, 1)
        grid.addWidget(r["tmp"], 2, 0, 1, 2)   # last ring centred on its own row
        lay.addWidget(self._rings_box)

        b = self._metric_widgets["bars"]
        self._bars_box = QWidget()
        bars_lay = QVBoxLayout(self._bars_box)
        bars_lay.setContentsMargins(0, 0, 0, 0)
        bars_lay.setSpacing(5)
        for k, _lbl, _col in _spec:
            bars_lay.addWidget(b[k])
        lay.addWidget(self._bars_box)

        self._network_sparkline = NetworkSparkline()
        self._network_sparkline.setToolTip("Live network throughput · receive + transmit")
        lay.addWidget(self._network_sparkline)

        self._apply_metrics_style()

        lay.addSpacing(4)

        info_panel = QWidget()
        info_panel.setObjectName("infoCard")
        info_panel.setStyleSheet(
            f"#infoCard {{ background: {C.PANEL2}; border: 1px solid {C.BORDER}; border-radius: 9px; }}"
        )
        ip_lay = QVBoxLayout(info_panel)
        ip_lay.setContentsMargins(10, 8, 10, 8)
        ip_lay.setSpacing(4)

        self._uptime_lbl = QLabel("UP  --:--")
        self._uptime_lbl.setFont(QFont(_mono(), 8, QFont.Weight.Bold))
        self._uptime_lbl.setStyleSheet(f"color: {C.GREEN}; background: transparent;")
        ip_lay.addWidget(self._uptime_lbl)

        self._proc_lbl = QLabel("PROC  --")
        self._proc_lbl.setFont(QFont(_mono(), 8))
        self._proc_lbl.setStyleSheet(f"color: {C.TEXT_MED}; background: transparent;")
        ip_lay.addWidget(self._proc_lbl)

        os_name = {"Windows": "WIN", "Darwin": "macOS", "Linux": "LINUX"}.get(_OS, _OS.upper())
        os_lbl = QLabel(f"OS  {os_name}")
        os_lbl.setFont(QFont(_mono(), 8))
        os_lbl.setStyleSheet(f"color: {C.ACC2}; background: transparent;")
        ip_lay.addWidget(os_lbl)

        platform_btn = QPushButton("PLATFORM & PERMISSIONS  ›")
        platform_btn.setFixedHeight(23)
        platform_btn.setFont(_sans_font(6.8, True, 0.3))
        platform_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        platform_btn.setStyleSheet(
            f"QPushButton {{ color: {C.TEXT_MED}; background: transparent; border: 1px solid {C.BORDER}; border-radius: 4px; }}"
            f"QPushButton:hover {{ color: {C.PRI}; border-color: {C.PRI_DIM}; }}"
        )
        platform_btn.clicked.connect(self._show_platform_report)
        ip_lay.addWidget(platform_btn)

        lay.addWidget(info_panel)

        # Automation lives in the lower left rail: system telemetry and
        # routines/tasks on the left, the HUD and conversation in the centre,
        # communications and command entry on the right.
        self._tasks_panel = QWidget()
        self._tasks_panel.setObjectName("automationPanel")
        self._tasks_panel.setStyleSheet(
            f"#automationPanel {{ background: {C.PANEL2}; border: 1px solid {C.BORDER}; border-radius: 8px; }}"
        )
        auto_lay = QVBoxLayout(self._tasks_panel)
        auto_lay.setContentsMargins(7, 6, 7, 6)
        auto_lay.setSpacing(5)
        auto_head = QHBoxLayout()
        auto_title = QLabel("TASKS")
        auto_title.setFont(_sans_font(8, True, 1.0))
        auto_title.setStyleSheet(f"color: {C.PRI}; background: transparent;")
        auto_head.addWidget(auto_title)
        auto_head.addStretch()
        self._automation_switch = QPushButton("ROUTINES")
        self._automation_switch.setFixedHeight(20)
        self._automation_switch.setFont(_sans_font(7, True, 0.4))
        self._automation_switch.setCursor(Qt.CursorShape.PointingHandCursor)
        self._automation_switch.setStyleSheet(
            f"QPushButton {{ color: {C.TEXT_MED}; background: transparent; border: 1px solid {C.BORDER}; border-radius: 4px; padding: 1px 5px; }}"
            f"QPushButton:hover {{ color: {C.PRI}; border-color: {C.PRI_DIM}; }}"
        )
        self._automation_switch.clicked.connect(self._flip_tasks_panel)
        auto_head.addWidget(self._automation_switch)
        add_routine_btn = QPushButton("＋")
        add_routine_btn.setFixedSize(22, 20)
        add_routine_btn.setFont(_sans_font(8, True))
        add_routine_btn.setToolTip("Create a new idle-triggered routine")
        add_routine_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_routine_btn.setStyleSheet(
            f"QPushButton {{ color: {C.PRI}; background: transparent; border: 1px solid {C.BORDER}; border-radius: 4px; }}"
        )
        add_routine_btn.clicked.connect(self._add_routine)
        auto_head.addWidget(add_routine_btn)
        auto_lay.addLayout(auto_head)
        quiet_row = QHBoxLayout()
        self._quiet_hours_input = QLineEdit()
        self._quiet_hours_input.setPlaceholderText("Quiet hours HH:MM-HH:MM")
        self._quiet_hours_input.setFixedHeight(23)
        self._quiet_hours_input.setFont(_sans_font(7))
        self._quiet_hours_input.setStyleSheet(
            f"QLineEdit {{ color: {C.TEXT_MED}; background: {C.BG}; border: 1px solid {C.BORDER}; border-radius: 4px; padding: 2px 4px; }}"
            f"QLineEdit:focus {{ border-color: {C.PRI_DIM}; }}"
        )
        self._quiet_hours_input.setToolTip("Example: 22:00-07:00. Leave blank to disable quiet hours.")
        quiet_save = QPushButton("SET")
        quiet_save.setFixedSize(32, 23)
        quiet_save.setFont(_sans_font(6.5, True))
        quiet_save.setCursor(Qt.CursorShape.PointingHandCursor)
        quiet_save.setStyleSheet(
            f"QPushButton {{ color: {C.PRI}; background: transparent; border: 1px solid {C.PRI_DIM}; border-radius: 4px; }}"
        )
        quiet_save.clicked.connect(self._save_quiet_hours)
        quiet_row.addWidget(self._quiet_hours_input, 1)
        quiet_row.addWidget(quiet_save)
        auto_lay.addLayout(quiet_row)
        self._quiet_hours_status = QLabel("QUIET HOURS · OFF")
        self._quiet_hours_status.setFont(_sans_font(6.5))
        self._quiet_hours_status.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")
        auto_lay.addWidget(self._quiet_hours_status)
        self._load_quiet_hours()

        self._automation_stack = QStackedWidget()
        self._automation_stack.setMinimumHeight(88)
        self._automation_stack.setStyleSheet("background: transparent;")
        self._task_rows_host, self._task_rows_layout = self._make_automation_list()
        self._routine_rows_host, self._routine_rows_layout = self._make_automation_list()
        self._automation_stack.addWidget(self._task_rows_host)
        self._automation_stack.addWidget(self._routine_rows_host)
        auto_lay.addWidget(self._automation_stack)
        lay.addWidget(self._tasks_panel, stretch=1)

        for txt, col in [
            ("AI CORE\nACTIVE",  C.GREEN),
            ("SEC\nCLEARED",     C.PRI),
            ("PROTOCOL\n" + APP_PROTOCOL,   C.TEXT_DIM),
        ]:
            lbl = QLabel(txt)
            lbl.setFont(_sans_font(7, True, 1.1))
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet(
                f"color: {col}; background: {C.PANEL2};"
                f"border: 1px solid {C.BORDER}; border-radius: 9px; padding: 6px;"
            )
            lay.addWidget(lbl)

        return w

    def _make_automation_list(self):
        host = QWidget()
        host.setStyleSheet("background: transparent;")
        outer = QVBoxLayout(host)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        scroll.viewport().setStyleSheet("background: transparent;")
        content = QWidget()
        content.setStyleSheet("background: transparent;")
        rows = QVBoxLayout(content)
        rows.setContentsMargins(0, 0, 3, 0)
        rows.setSpacing(4)
        rows.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll)
        return host, rows

    @staticmethod
    def _clear_automation_rows(layout):
        # Keep the final stretch spacer so refreshed rows remain top-aligned.
        while layout.count() > 1:
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _flip_tasks_panel(self):
        routines = self._automation_stack.currentIndex() == 0
        self._automation_stack.setCurrentIndex(1 if routines else 0)
        self._automation_switch.setText("TASKS" if routines else "ROUTINES")
        self._refresh_tasks()

    def _refresh_tasks(self):
        """Refresh task and routine summaries from Mark 56's existing engines."""
        if not hasattr(self, "_task_rows_layout"):
            return
        try:
            from core.tasks import desktop as task_desktop
            task_engine = task_desktop.engine()
            tasks = task_engine.list(limit=5) if task_engine else []
        except Exception as exc:
            tasks, task_error = [], str(exc)
        else:
            task_error = ""
        try:
            from core.routines import desktop as routine_desktop
            routine_engine = routine_desktop.engine()
            routines = routine_engine.list() if routine_engine else []
        except Exception:
            routine_engine, routines = None, []

        if routine_engine and hasattr(self, "_quiet_hours_input") and not self._quiet_hours_input.hasFocus():
            try:
                quiet_value = routine_engine.quiet_hours()
                if self._quiet_hours_input.text() != quiet_value:
                    self._quiet_hours_input.setText(quiet_value)
                self._quiet_hours_status.setText(
                    f"QUIET HOURS · {quiet_value}" if quiet_value else "QUIET HOURS · OFF"
                )
            except Exception:
                pass

        self._clear_automation_rows(self._task_rows_layout)
        active = [t for t in tasks if t.get("status") not in ("done", "cancelled", "failed")]
        visible_tasks = active[:5] or tasks[:3]
        if not visible_tasks:
            label = QLabel(task_error or "No background tasks yet.")
            label.setWordWrap(True)
            label.setFont(_sans_font(7.5))
            label.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")
            self._task_rows_layout.insertWidget(0, label)
        for task in visible_tasks:
            tid = str(task.get("id") or task.get("task_id") or "")
            title = str(task.get("title") or task.get("task") or "Background task")
            status = str(task.get("status") or "queued").upper()
            used = task.get("used") or {}
            budget = task.get("budget") or {}
            rounds = int(used.get("rounds") or 0)
            round_cap = int(budget.get("rounds") or 0)
            round_note = f" · {rounds}/{round_cap} rounds" if round_cap else ""
            button = QPushButton(f"•  {title[:24]}\n   {status}{round_note}")
            button.setToolTip(f"{title} — {status.lower()}")
            button.setFont(_sans_font(7.2))
            button.setFixedHeight(34)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setStyleSheet(
                f"QPushButton {{ color: {C.TEXT_MED}; background: transparent; border: 1px solid {C.BORDER}; border-radius: 4px; text-align: left; padding: 3px 5px; }}"
                f"QPushButton:hover {{ color: {C.PRI}; border-color: {C.PRI_DIM}; }}"
            )
            button.clicked.connect(lambda checked=False, task_id=tid: self._open_task(task_id))
            self._task_rows_layout.insertWidget(self._task_rows_layout.count() - 1, button)

        self._clear_automation_rows(self._routine_rows_layout)
        enabled_count = sum(1 for r in routines if r.get("enabled"))
        if not routines:
            label = QLabel("No scheduled routines yet.")
            label.setWordWrap(True)
            label.setFont(_sans_font(7.5))
            label.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")
            self._routine_rows_layout.insertWidget(0, label)
        for routine in routines[:8]:
            rid = str(routine.get("id") or "")
            name = str(routine.get("name") or "Routine")
            when = str(routine_engine.describe(routine)) if routine_engine else ""
            row = QWidget()
            row.setStyleSheet("background: transparent;")
            row_lay = QHBoxLayout(row)
            row_lay.setContentsMargins(0, 0, 0, 0)
            row_lay.setSpacing(3)
            detail = QPushButton(name[:15])
            detail.setToolTip(f"{name} — {when}")
            detail.setFont(_sans_font(7.2))
            detail.setCursor(Qt.CursorShape.PointingHandCursor)
            detail.setStyleSheet(
                f"QPushButton {{ color: {C.TEXT_MED}; background: transparent; border: 1px solid {C.BORDER}; border-radius: 4px; text-align: left; padding: 3px; }}"
                f"QPushButton:hover {{ color: {C.PRI}; border-color: {C.PRI_DIM}; }}"
            )
            detail.clicked.connect(lambda checked=False, routine_id=rid: self._open_routine(routine_id))
            toggle = QPushButton("ON" if routine.get("enabled") else "OFF")
            toggle.setFixedWidth(30)
            toggle.setFont(_sans_font(6.5, True))
            toggle.setCursor(Qt.CursorShape.PointingHandCursor)
            toggle.setStyleSheet(
                f"QPushButton {{ color: {C.GREEN if routine.get('enabled') else C.TEXT_DIM}; background: transparent; border: 1px solid {C.BORDER}; border-radius: 4px; }}"
            )
            toggle.clicked.connect(
                lambda checked=False, routine_id=rid, enabled=bool(routine.get("enabled")):
                    self._toggle_routine(routine_id, not enabled)
            )
            run_btn = QPushButton("▶")
            run_btn.setFixedWidth(22)
            run_btn.setFont(_sans_font(6.5, True))
            run_btn.setToolTip("Run this routine now")
            run_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            run_btn.setStyleSheet(
                f"QPushButton {{ color: {C.PRI}; background: transparent; border: 1px solid {C.BORDER}; border-radius: 4px; }}"
            )
            run_btn.clicked.connect(lambda checked=False, routine_id=rid: self._run_routine_now(routine_id))
            edit_btn = QPushButton("✎")
            edit_btn.setFixedWidth(20)
            edit_btn.setFont(_sans_font(6.5, True))
            edit_btn.setToolTip("Edit instruction and schedule")
            edit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            edit_btn.setStyleSheet(
                f"QPushButton {{ color: {C.TEXT_MED}; background: transparent; border: 1px solid {C.BORDER}; border-radius: 4px; }}"
            )
            edit_btn.clicked.connect(lambda checked=False, routine_id=rid: self._edit_routine(routine_id))
            row_lay.addWidget(detail, 1)
            row_lay.addWidget(edit_btn)
            row_lay.addWidget(run_btn)
            row_lay.addWidget(toggle)
            if not routine.get("system"):
                delete_btn = QPushButton("×")
                delete_btn.setFixedWidth(18)
                delete_btn.setFont(_sans_font(7, True))
                delete_btn.setToolTip("Delete this user-created routine")
                delete_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                delete_btn.setStyleSheet(
                    f"QPushButton {{ color: {C.RED}; background: transparent; border: 1px solid {C.BORDER}; border-radius: 4px; }}"
                )
                delete_btn.clicked.connect(lambda checked=False, routine_id=rid: self._delete_routine(routine_id))
                row_lay.addWidget(delete_btn)
            self._routine_rows_layout.insertWidget(self._routine_rows_layout.count() - 1, row)
        self._automation_switch.setToolTip(
            f"{enabled_count} enabled routines · switch to tasks"
            if self._automation_stack.currentIndex() == 1
            else f"{len(active)} active tasks · switch to routines"
        )

    def _routine_trigger_dialog(self, parent_name: str):
        choices = ["Idle check-in (15 minutes)", "Daily schedule", "Assistant startup"]
        choice, ok = QInputDialog.getItem(
            self, parent_name, "When should this routine run?", choices, 0, False
        )
        if not ok:
            return None
        if choice == choices[1]:
            clock, ok = QInputDialog.getText(
                self, parent_name, "Daily time (24-hour HH:MM):", text="09:00"
            )
            if not ok:
                return None
            from core.routines import rules
            return {"type": "time", "rule": {
                "type": "weekly", "time": rules.hhmm(clock), "days": [1, 2, 3, 4, 5, 6, 7]
            }}
        if choice == choices[2]:
            return {"type": "startup"}
        return {"type": "idle", "minutes": 15, "cooldown": 60}

    def _add_routine(self):
        name, ok = QInputDialog.getText(self, "New routine", "Routine name:")
        if not ok or not name.strip():
            return
        instruction, ok = QInputDialog.getMultiLineText(
            self, "Routine instruction", "What should JARVIS do?",
            "Check in with me about my current priorities."
        )
        if not ok or not instruction.strip():
            return
        try:
            from core.routines import desktop
            engine = desktop.engine()
            if engine is None:
                raise RuntimeError("The routine engine is not running.")
            trigger = self._routine_trigger_dialog("Schedule routine")
            if trigger is None:
                return
            engine.add(
                name=name.strip(), kind="prompt", text=instruction.strip(),
                trigger=trigger, deliver="panel",
                quiet=trigger.get("type") == "idle",
            )
            self.write_log(f"SYS: Routine created — {name.strip()}")
            self._refresh_tasks()
        except Exception as exc:
            QMessageBox.warning(self, "New routine", str(exc))

    def _edit_routine(self, routine_id: str):
        try:
            from core.routines import desktop
            engine = desktop.engine()
            routine = engine.get(routine_id) if engine else None
            if not routine:
                return
            name, ok = QInputDialog.getText(
                self, "Edit routine", "Routine name:", text=str(routine.get("name") or "")
            )
            if not ok or not name.strip():
                return
            instruction, ok = QInputDialog.getMultiLineText(
                self, "Edit routine", "Instruction:", text=str(routine.get("text") or "")
            )
            if not ok or not instruction.strip():
                return
            trigger = self._routine_trigger_dialog("Reschedule routine")
            if trigger is None:
                return
            engine.update(
                routine_id, name=name.strip(), text=instruction.strip(),
                trigger=trigger, quiet=trigger.get("type") == "idle",
            )
            self.write_log(f"SYS: Routine updated — {name.strip()}")
            self._refresh_tasks()
        except Exception as exc:
            QMessageBox.warning(self, "Edit routine", str(exc))

    def _show_platform_report(self):
        try:
            from core.platform_awareness import format_platform_report
            report = format_platform_report()
        except Exception as exc:
            report = f"Platform diagnostics could not be loaded: {exc}"
        self._show_content("PLATFORM & PERMISSIONS", report)

    def _load_quiet_hours(self):
        try:
            from core.routines import desktop
            engine = desktop.engine()
            value = engine.quiet_hours() if engine else ""
        except Exception:
            value = ""
        self._quiet_hours_input.setText(value)
        self._quiet_hours_status.setText(f"QUIET HOURS · {value}" if value else "QUIET HOURS · OFF")

    def _save_quiet_hours(self):
        try:
            from core.routines import desktop
            engine = desktop.engine()
            if engine is None:
                raise RuntimeError("The routine engine is not running yet.")
            value = engine.set_quiet_hours(self._quiet_hours_input.text().strip())
            self._quiet_hours_input.setText(value)
            self._quiet_hours_status.setText(f"QUIET HOURS · {value}" if value else "QUIET HOURS · OFF")
            self.write_log("SYS: Quiet hours updated" if value else "SYS: Quiet hours disabled")
        except Exception as exc:
            QMessageBox.warning(self, "Quiet hours", str(exc))

    def _run_routine_now(self, routine_id: str):
        try:
            from core.routines import desktop
            engine = desktop.engine()
            if engine is None:
                raise RuntimeError("The routine engine is not running.")
            result = engine.run_now(routine_id)
            self.write_log(f"SYS: Routine started manually — {str(result)[:120]}")
        except Exception as exc:
            self.write_log(f"ERR: Could not run routine: {exc}")
        self._refresh_tasks()

    def _delete_routine(self, routine_id: str):
        answer = QMessageBox.question(
            self, "Delete routine", "Delete this user-created routine?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            from core.routines import desktop
            engine = desktop.engine()
            if engine and engine.remove(routine_id):
                self.write_log("SYS: Routine deleted")
        except Exception as exc:
            self.write_log(f"ERR: Could not delete routine: {exc}")
        self._refresh_tasks()

    def _toggle_routine(self, routine_id: str, enabled: bool):
        try:
            from core.routines import desktop
            engine = desktop.engine()
            if engine:
                engine.update(routine_id, enabled=bool(enabled))
                self.write_log(f"SYS: Routine {'enabled' if enabled else 'paused'}")
        except Exception as exc:
            self.write_log(f"ERR: Could not update routine: {exc}")
        self._refresh_tasks()

    def _open_task(self, task_id: str):
        try:
            from core.tasks import desktop
            engine = desktop.engine()
            task = engine.get(task_id) if engine else None
        except Exception:
            task = None
        if not task:
            return
        title = str(task.get("title") or task.get("task") or "Background task")
        lines = [title, "", f"Status: {task.get('status', 'unknown')}"]
        used = task.get("used") or {}
        budget = task.get("budget") or {}
        lines.extend([
            "",
            f"Work budget used: {float(used.get('seconds') or 0) / 60:.1f} / {float(budget.get('minutes') or 0):.0f} minutes",
            f"Agent rounds: {int(used.get('rounds') or 0)} / {int(budget.get('rounds') or 0)}",
        ])
        research = task.get("research") or {}
        if research:
            phase = str(research.get("phase") or "starting").upper()
            plan = research.get("plan") or {}
            subqs = plan.get("subqs") or []
            done = sum(1 for item in subqs if item.get("status") == "done")
            lines.extend([
                "", "DEEP RESEARCH",
                f"Phase: {phase}",
                f"Research questions completed: {done} / {len(subqs)}",
            ])
            for item in subqs[:8]:
                mark = "✓" if item.get("status") == "done" else "…"
                lines.append(f"{mark} {item.get('q', 'Research question')}")
                if item.get("summary"):
                    lines.append(f"   {str(item['summary'])[:180]}")
        elif str(task.get("agent") or "").lower() == "research":
            lines.extend(["", "RESEARCH RUN", "Research agent activity appears in the event feed below."])
        if task.get("events"):
            latest = task["events"][-1]
            lines.extend(["", f"Latest activity ({latest.get('kind', 'event')}): {latest.get('text', '')}"])
        if task.get("result"):
            lines.extend(["", str(task["result"])])
        if task.get("error"):
            lines.extend(["", f"Error: {task['error']}"])
        if task.get("events"):
            lines.extend(["", "Recent activity:"])
            lines.extend(f"• {event.get('text', '')}" for event in task["events"][-12:])
        if task.get("report"):
            lines.extend(["", f"Full report: {task['report']}"])
        self._show_content("BACKGROUND TASK", "\n".join(lines)[:4000])

    def _open_routine(self, routine_id: str):
        try:
            from core.routines import desktop
            engine = desktop.engine()
            routine = engine.get(routine_id) if engine else None
        except Exception:
            routine = None
        if not routine:
            return
        lines = [
            str(routine.get("name") or "Routine"), "",
            f"When: {engine.describe(routine)}",
            f"State: {'enabled' if routine.get('enabled') else 'paused'}",
            f"Runs: {int(routine.get('runs') or 0)}",
            f"Delivery: {routine.get('deliver', 'voice')}",
            f"Kind: {routine.get('kind', 'routine')}",
            f"Quiet-aware: {'yes' if routine.get('quiet', True) else 'no'}",
        ]
        if routine.get("next_ts"):
            lines.append(
                "Next run: " + time.strftime("%Y-%m-%d %H:%M", time.localtime(float(routine["next_ts"])))
            )
        if routine.get("text"):
            lines.extend(["", str(routine["text"])])
        if routine.get("last_result"):
            lines.extend(["", f"Last result: {routine['last_result']}"])
        lines.extend(["", "Change or reschedule this routine by asking JARVIS."])
        self._show_content("SCHEDULED ROUTINE", "\n".join(lines)[:4000])

    def _build_right_panel(self) -> QWidget:
        w = QWidget()
        w.setObjectName("rightPanel")
        w.setFixedWidth(_RIGHT_W)
        w.setStyleSheet(f"#rightPanel {{ background: {C.DARK}; border-left: 1px solid {C.BORDER}; }}")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)

        def _sec(txt):
            l = QLabel(txt)
            l.setFont(_sans_font(8.5, True, 1.0))
            l.setStyleSheet(f"color: {C.TEXT_MED}; background: transparent; padding: 0 2px;")
            return l

        lay.addWidget(_sec("Activity"))
        self._log = LogWidget()
        lay.addWidget(self._log, stretch=1)

        lay.addSpacing(2)
        lay.addWidget(_sec("File"))
        self._drop_zone = FileDropZone()
        self._drop_zone.file_selected.connect(self._on_file_selected)
        lay.addWidget(self._drop_zone)

        self._file_hint = QLabel("No file loaded — drop or click above to upload")
        self._file_hint.setFont(_sans_font(8))
        self._file_hint.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent; padding: 0 2px;")
        self._file_hint.setWordWrap(True)
        lay.addWidget(self._file_hint)

        lay.addSpacing(2)
        lay.addWidget(_sec("Command"))
        lay.addLayout(self._build_input_row())

        self._interrupt_btn = QPushButton("✋  Interrupt   Esc")
        self._interrupt_btn.setFixedHeight(36)
        self._interrupt_btn.setFont(_sans_font(8.5, True, 0.6))
        self._interrupt_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._interrupt_btn.setStyleSheet(f"""
            QPushButton {{
                background: #140008; color: {C.MUTED_C};
                border: 1px solid #5a1228; border-radius: 10px;
            }}
            QPushButton:hover {{
                background: #200010; border: 1px solid {C.MUTED_C};
            }}
            QPushButton:pressed {{
                background: #300018;
            }}
        """)
        self._interrupt_btn.clicked.connect(self._do_interrupt)
        lay.addWidget(self._interrupt_btn)

        self._mute_btn = QPushButton("🎙  Microphone active")
        self._mute_btn.setFixedHeight(36)
        self._mute_btn.setFont(_sans_font(8.5, True, 0.6))
        self._mute_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._mute_btn.clicked.connect(self._toggle_mute)
        self._style_mute_btn()
        lay.addWidget(self._mute_btn)

        return w

    def _build_quick_drawer(self) -> QWidget:
        """Premium setup drawer: configuration, connected services and tools."""
        _BTN_STYLE_PRI = f"""
            QPushButton {{
                background: #00091a; color: {C.PRI};
                border: 1px solid {C.PRI_DIM}; border-radius: 9px;
                text-align: left; padding: 0 13px; font-weight: 600;
            }}
            QPushButton:hover {{ background: {C.PRI_GHO}; border-color: {C.PRI}; }}
        """
        _BTN_STYLE_DIM = f"""
            QPushButton {{
                background: rgba(4, 19, 29, 0.92); color: {C.TEXT_MED};
                border: 1px solid {C.BORDER}; border-radius: 9px;
                text-align: left; padding: 0 13px; font-weight: 600;
            }}
            QPushButton:hover {{ color: {C.PRI}; border-color: {C.BORDER_B}; }}
        """
        self._BTN_PRI, self._BTN_DIM = _BTN_STYLE_PRI, _BTN_STYLE_DIM
        w = QWidget(self.centralWidget())
        w.setObjectName("QuickDrawer")
        w.setStyleSheet(f"""
            QWidget#QuickDrawer {{
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {C.PANEL2}, stop:1 {C.DARK});
                border: 1px solid {C.BORDER_B};
                border-top: none;
                border-radius: 0 0 12px 12px;
            }}
        """)
        w.hide()

        outer = QVBoxLayout(w)
        outer.setContentsMargins(8, 6, 8, 8)
        scroll = QScrollArea(w)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        content = QWidget()
        content.setStyleSheet("background: transparent;")
        lay = QVBoxLayout(content)
        lay.setContentsMargins(2, 2, 4, 2)
        lay.setSpacing(5)
        scroll.setWidget(content)
        outer.addWidget(scroll)

        hdr = QLabel("◈ SETUP & CONFIGURATION")
        hdr.setFont(QFont(_mono(), 7, QFont.Weight.Bold))
        hdr.setStyleSheet(f"color: {C.PRI_DIM}; background: transparent; padding: 3px 2px 6px;")
        lay.addWidget(hdr)

        def _action(text, slot, primary=False, tooltip=""):
            button = QPushButton(text)
            button.setFixedHeight(38)
            button.setFont(_sans_font(8.4, True, 0.2))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setStyleSheet(_BTN_STYLE_PRI if primary else _BTN_STYLE_DIM)
            if tooltip:
                button.setToolTip(tooltip)
            button.clicked.connect(slot)
            lay.addWidget(button)
            return button

        _action("◉  REMOTE CONTROL", self._open_remote, primary=True)
        _action("＋  PAIR PHONE / DEVICE", self._open_device_pairing,
                tooltip="Securely pair Android, Wear OS and compatible smart glasses")
        _action("↻  CHECK FOR UPDATES", self._check_for_updates)
        _action("⚙  ENGINE & PROVIDERS", self._open_provider_settings,
                tooltip="Choose Gemini Live or a local / custom speech and model stack")

        _action("🎧  AUDIO DEVICES", self._open_audio_devices,
                tooltip="Choose microphone and speaker devices")
        _action("🧠  MEMORY", self._open_memory_panel,
                tooltip="Review and manage Jarvis memories")

        _action("🧩  PLUGIN MANAGER", self._open_plugin_manager)
        _action("⚙  PLUGIN CONFIGURATION", self._open_plugin_settings)
        _action("⊞  CREATE DESKTOP SHORTCUT", self._create_desktop_shortcut)

        lay.addStretch(1)
        w.setMinimumWidth(250)
        w.setMaximumHeight(560)
        return w

    def _build_controls_drawer(self) -> QWidget:
        """Everyday assistant and workspace controls in a matching scrollable panel."""
        w = QWidget(self.centralWidget())
        w.setObjectName("QuickDrawer")
        w.setStyleSheet(self._quick_drawer.styleSheet())
        w.hide()

        outer = QVBoxLayout(w)
        outer.setContentsMargins(8, 6, 8, 8)
        scroll = QScrollArea(w)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        content = QWidget()
        content.setStyleSheet("background: transparent;")
        lay = QVBoxLayout(content)
        lay.setContentsMargins(2, 2, 4, 2)
        lay.setSpacing(5)
        scroll.setWidget(content)
        outer.addWidget(scroll)

        hdr = QLabel("◈ CONTROLS")
        hdr.setFont(QFont(_mono(), 7, QFont.Weight.Bold))
        hdr.setStyleSheet(f"color: {C.PRI_DIM}; background: transparent; padding: 3px 2px 6px;")
        lay.addWidget(hdr)

        def _row(button, style=None, height=35):
            button.setFixedHeight(height)
            button.setFont(_sans_font(8.0, True, 0.2))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setStyleSheet(style or self._BTN_DIM)
            lay.addWidget(button)
            return button

        fs_btn = _row(QPushButton("⛶  FULLSCREEN  [F11]"))
        fs_btn.clicked.connect(self._toggle_fullscreen)
        customise_btn = _row(QPushButton("⚙  CUSTOMISE JARVIS"))
        customise_btn.clicked.connect(self._open_customize)
        website_btn = _row(QPushButton("✦  WEBSITE BUILDER"))
        website_btn.setToolTip("Create and preview websites in the local workspace")
        website_btn.clicked.connect(self._open_website_studio)
        self._autostart_btn = _row(QPushButton("◉  AUTO-START: OFF"))
        self._autostart_btn.clicked.connect(self._toggle_autostart)

        self._brief_btn = _row(QPushButton())
        self._brief_btn.clicked.connect(self._toggle_brief)
        self._wake_btn = _row(QPushButton())
        self._wake_btn.clicked.connect(self._toggle_wake_word)
        self._wake_sleep_btn = _row(QPushButton())
        self._wake_sleep_btn.clicked.connect(self._tap_wake_manual)
        self._wake_btn.setText("🎙  WAKE WORD")
        self._wake_btn.setStyleSheet(self._BTN_DIM)
        self._wake_sleep_btn.hide()
        self._ptt_btn = _row(QPushButton())
        self._ptt_btn.clicked.connect(self._toggle_ptt)
        self._refresh_talk_btns()

        self._hud_btn = _row(QPushButton())
        self._hud_btn.clicked.connect(self._toggle_hud_style)
        self._refresh_hud_btn()
        self._metrics_btn = _row(QPushButton())
        self._metrics_btn.clicked.connect(self._toggle_metrics_style)
        self._refresh_metrics_btn()


        lay.addStretch(1)
        w.setMinimumWidth(250)
        w.setMaximumHeight(560)
        return w

    def write_log(self, message: str) -> None:
        """Write UI status messages through the MainWindow log signal."""
        self._log_sig.emit(str(message))

    def _warm_wake_state(self) -> None:
        """Work out the wake-word state off the UI thread, once.

        It used to be resolved when the drawer opened, and that made opening the
        drawer take two seconds the first time — measured at 2.10s, all of it
        `import openwakeword` dragging in onnxruntime behind it. The button
        count had nothing to do with it; the Qt thread was simply waiting on an
        import. Afterwards the same check costs about a millisecond, so it only
        ever needed to happen somewhere other than in front of the user.
        """
        def work():
            try:
                self._wake_state()
            except Exception:
                pass
            self._wake_btns_sig.emit()
        threading.Thread(target=work, daemon=True, name="wake-state-warm").start()

    def _toggle_drawer(self, checked: bool):
        if checked:
            self._close_controls()
            self._position_quick_drawer()
            self._quick_drawer.show()
            self._quick_drawer.raise_()
        else:
            self._quick_drawer.hide()

    def _toggle_controls(self, checked: bool):
        if checked:
            self._close_setup()
            self._refresh_wake_btns()   # cheap now: the state was warmed at boot
            self._position_ctrl_drawer()
            self._ctrl_drawer.show()
            self._ctrl_drawer.raise_()
        else:
            self._ctrl_drawer.hide()

    def _close_setup(self):
        if hasattr(self, "_quick_drawer"):
            self._quick_drawer.hide()
        if hasattr(self, "_drawer_btn"):
            self._drawer_btn.setChecked(False)

    def _close_controls(self):
        if hasattr(self, "_ctrl_drawer"):
            self._ctrl_drawer.hide()
        if hasattr(self, "_ctrl_btn"):
            self._ctrl_btn.setChecked(False)

    def _place_drawer(self, drawer, left: int):
        cw = self.centralWidget()
        if cw is None:
            return
        _W = max(252, min(340, int(cw.width() * 0.29)))
        left = max(12, min(int(left), max(12, cw.width() - _W - 12)))
        drawer.setFixedWidth(_W)
        drawer.adjustSize()
        available_h = max(180, cw.height() - 66)
        drawer_h = min(max(180, drawer.sizeHint().height()), 620, available_h)
        drawer.setGeometry(left, 54, _W, drawer_h)

    def _position_quick_drawer(self):
        if hasattr(self, "_quick_drawer"):
            self._place_drawer(self._quick_drawer, 12)

    def _position_ctrl_drawer(self):
        # Under its own header button rather than under the other one's.
        if hasattr(self, "_ctrl_drawer"):
            left = 12
            try:
                left = max(12, self._ctrl_btn.mapTo(self.centralWidget(),
                                                    QPoint(0, 0)).x() - 8)
            except Exception:
                pass
            self._place_drawer(self._ctrl_drawer, left)

    def _build_input_row(self) -> QHBoxLayout:
        row = QHBoxLayout(); row.setSpacing(6)
        self._input = QLineEdit()
        self._input.setPlaceholderText("Type a command or question…")
        self._input.setFont(_sans_font(9.5))
        self._input.setFixedHeight(36)
        self._input.setStyleSheet(f"""
            QLineEdit {{
                background: {C.DARK}; color: {C.WHITE};
                border: 1px solid {C.BORDER}; border-radius: 10px; padding: 4px 12px;
                selection-background-color: {C.PRI_GHO};
            }}
            QLineEdit:focus {{ border: 1px solid {C.PRI}; background: {C.PANEL}; }}
        """)
        self._input.returnPressed.connect(self._send)
        row.addWidget(self._input)

        send = QPushButton("↑")
        send.setFixedSize(36, 36)
        send.setFont(_sans_font(12, True))
        send.setCursor(Qt.CursorShape.PointingHandCursor)
        send.setToolTip("Send")
        send.setStyleSheet(f"""
            QPushButton {{
                background: {C.PRI_GHO}; color: {C.PRI};
                border: 1px solid {C.PRI_DIM}; border-radius: 10px;
            }}
            QPushButton:hover {{ background: {C.PRI_DIM}; color: {C.DARK}; border: 1px solid {C.PRI}; }}
        """)
        send.clicked.connect(self._send)
        row.addWidget(send)
        return row

    def _build_content_panel(self) -> QWidget:
        """
        Collapsible panel below the HUD — shows search results, news, briefings.
        Hidden by default; appears when show_content() is called.
        """
        w = QWidget()
        w.setObjectName("ContentPanel")
        w.setStyleSheet(f"""
            QWidget#ContentPanel {{
                background: {C.PANEL};
                border-top: 1px solid {C.BORDER_B};
            }}
        """)
        w.hide()

        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 7, 12, 8)
        lay.setSpacing(5)

        # ── header row ───────────────────────────────────────────────────────
        hdr = QHBoxLayout(); hdr.setSpacing(6)

        dot = QLabel("◈")
        dot.setFont(QFont(_mono(), 9, QFont.Weight.Bold))
        dot.setStyleSheet(f"color: {C.PRI}; background: transparent;")
        hdr.addWidget(dot)

        self._content_title_lbl = QLabel("BRIEFING")
        self._content_title_lbl.setFont(QFont(_mono(), 8, QFont.Weight.Bold))
        self._content_title_lbl.setStyleSheet(
            f"color: {C.PRI}; background: transparent; letter-spacing: 1px;"
        )
        hdr.addWidget(self._content_title_lbl)
        hdr.addStretch()

        self._content_ts_lbl = QLabel("")
        self._content_ts_lbl.setFont(QFont(_mono(), 7))
        self._content_ts_lbl.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")
        hdr.addWidget(self._content_ts_lbl)

        dismiss = QPushButton("DISMISS  ✕")
        dismiss.setFont(QFont(_mono(), 7))
        dismiss.setFixedHeight(18)
        dismiss.setCursor(Qt.CursorShape.PointingHandCursor)
        dismiss.setStyleSheet(f"""
            QPushButton {{
                background: transparent; color: {C.TEXT_DIM};
                border: 1px solid {C.BORDER}; border-radius: 2px; padding: 0 5px;
            }}
            QPushButton:hover {{ color: {C.TEXT}; border-color: {C.BORDER_B}; }}
        """)
        dismiss.clicked.connect(w.hide)
        hdr.addWidget(dismiss)
        lay.addLayout(hdr)

        # ── separator ─────────────────────────────────────────────────────────
        sep = QFrame(); sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet(f"color: {C.BORDER};"); lay.addWidget(sep)

        # ── text display ──────────────────────────────────────────────────────
        self._content_display = QTextEdit()
        self._content_display.setReadOnly(True)
        self._content_display.setFont(QFont(_mono(), 8))
        self._content_display.setMinimumHeight(60)
        self._content_display.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        self._content_display.setStyleSheet(f"""
            QTextEdit {{
                background: {C.DARK};
                color: {C.TEXT};
                border: 1px solid {C.BORDER};
                border-radius: 3px;
                padding: 6px 8px;
                selection-background-color: {C.PRI_GHO};
            }}
            QScrollBar:vertical {{
                background: {C.BG}; width: 6px; border: none;
            }}
            QScrollBar::handle:vertical {{
                background: {C.BORDER_B}; border-radius: 3px; min-height: 16px;
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0; border: none;
            }}
        """)
        lay.addWidget(self._content_display)

        return w

    def _show_content(self, title: str, text: str):
        """Slot — runs on Qt main thread. Updates and shows the content panel."""
        import time as _time
        # The panel opens below the head, so the head looks down at it. It is a
        # tiny thing that answers "did that land?" before you read a word.
        self.hud.glance(0.0, -0.85, hold=1.3)
        self._content_title_lbl.setText(title.upper()[:48])
        self._content_ts_lbl.setText(_time.strftime("%H:%M:%S"))
        self._content_display.setPlainText(text)
        self._content_display.moveCursor(
            self._content_display.textCursor().MoveOperation.Start
        )
        first_show = not self._content_panel.isVisible()
        self._content_panel.show()
        if first_show:
            total = self._center_split.height()
            self._center_split.setSizes([max(total - 220, 120), 220])

    # ── live coding-agent progress ──────────────────────────────────────────

    _JOB_STATES = {
        "waiting": ("TEXT_DIM", "○"),
        "writing": ("PRI", "✎"),
        "done": ("GREEN", "✓"),
        "fixing": ("ACC2", "↻"),
        "skipped": ("TEXT_DIM", "–"),
        "failed": ("RED", "✕"),
        "broken": ("RED", "!"),
    }
    _JOB_PHASES = ("planning", "writing", "installing", "testing", "fixing")

    def _show_code_job(self, job: dict) -> None:
        """Render a coding-agent snapshot in the existing content panel."""
        if not isinstance(job, dict) or not job:
            return
        escape = self._esc
        phases = list(job.get("phases") or self._JOB_PHASES)
        status = str(job.get("status") or "")
        finished = job.get("finished")
        try:
            started = float(job.get("started") or time.time())
        except (TypeError, ValueError):
            started = time.time()
        try:
            elapsed = max(0.0, float(finished or time.time()) - started)
        except (TypeError, ValueError):
            elapsed = 0.0

        current_phase = phases.index(status) if status in phases else -1
        phase_html = []
        for index, phase in enumerate(phases):
            colour = C.GREEN if index < current_phase else (
                C.PRI if index == current_phase else C.TEXT_DIM
            )
            marker = "●" if index <= current_phase else "○"
            phase_html.append(
                f'<span style="color:{colour};">{marker} {escape(str(phase)).upper()}</span>'
            )
        if finished:
            colour = C.GREEN if status == "done" else (
                C.RED if status in ("failed", "broken") else C.ACC2
            )
            phase_html.append(
                f'<span style="color:{colour};"><b>● {escape(status.upper())}</b></span>'
            )

        parts = [
            f'<div style="color:{C.TEXT}; font-family:{_mono()};">',
            f'<div style="color:{C.TEXT_DIM};">{" &nbsp; ".join(phase_html)}'
            f' &nbsp; · &nbsp; {elapsed:.0f}s</div>',
            f'<div style="margin-top:6px;"><span style="color:{C.TEXT_DIM};">REQUEST </span>'
            f'{escape(job.get("request", ""))}</div>',
        ]
        if job.get("summary"):
            parts.append(
                f'<div style="color:{C.TEXT}; border-left:2px solid {C.PRI};'
                f' padding-left:8px; margin:8px 0;">{escape(job["summary"])}</div>'
            )

        files = job.get("files") or {}
        if isinstance(files, dict) and files:
            parts.append(
                f'<div style="color:{C.TEXT_DIM}; margin-top:6px;">FILES</div>'
            )
            for path, entry in list(files.items())[:60]:
                entry = entry if isinstance(entry, dict) else {}
                state = str(entry.get("state") or "waiting")
                colour_name, marker = self._JOB_STATES.get(
                    state, ("TEXT_DIM", "·")
                )
                colour = getattr(C, colour_name, C.TEXT)
                action = "new " if entry.get("action") == "create" else ""
                description = str(entry.get("what") or "")[:110]
                parts.append(
                    f'<div><span style="color:{colour};">{marker}</span> '
                    f'<span style="color:{C.TEXT};">{escape(path)}</span> '
                    f'<span style="color:{C.TEXT_DIM};">{action}{escape(description)}</span></div>'
                )

        steps = job.get("steps") or []
        if steps:
            parts.append(
                f'<div style="color:{C.TEXT_DIM}; margin-top:8px;">LATEST STEPS</div>'
            )
            for step in list(steps)[-14:][::-1]:
                try:
                    stamp, message = step[0], step[1]
                    line = f"{float(stamp):5.1f}s  {message}"
                except (TypeError, ValueError, IndexError):
                    line = str(step)
                parts.append(f'<div>{escape(line)}</div>')
        parts.append("</div>")

        title = (
            f"CODE AGENT — {job.get('folder') or 'PROJECT'}"
            f" · {job.get('model') or 'AUTO'}"
        )[:48]
        first_show = not self._content_panel.isVisible()
        self._content_title_lbl.setText(title)
        self._content_ts_lbl.setText(time.strftime("%H:%M:%S"))
        scrollbar = self._content_display.verticalScrollBar()
        old_scroll = 0 if first_show else scrollbar.value()
        self._content_display.setHtml("".join(parts))
        scrollbar.setValue(old_scroll)
        if first_show:
            self.hud.glance(0.0, -0.85, hold=1.3)
        self._content_panel.show()
        if first_show:
            total = self._center_split.height()
            self._center_split.setSizes([max(total - 250, 120), 250])

    # ── document review ──────────────────────────────────────────────────────
    # Rendered as rich text into the content panel that already exists, rather
    # than into a panel of its own. A review is read, not clicked, so QTextEdit
    # gives scrolling, selection and copy for nothing, and the HUD gains no
    # widget it has to lay out. Severity decides colour and order here because
    # that is presentation; the plugin supplies no styling and knows no palette,
    # which is also what lets a re-theme repaint a review correctly.

    # Severity is marked by a symbol and a colour, not by a word. The findings
    # themselves are in the user's language, and "[SERIOUS]" sitting inside a
    # Turkish sentence is the kind of seam this project tries not to have —
    # while translating the tag would mean a table per language, which is worse.
    # A shape carries it in every language, and shape plus colour still reads
    # for someone who cannot separate red from amber. What the marks mean
    # arrives the way everything else does: JARVIS says it out loud.
    _REVIEW_MARKS = {"serious": ("RED", "▲"), "caution": ("ACC2", "●"), "note": ("PRI_DIM", "·")}

    @staticmethod
    def _esc(s) -> str:
        return (str(s or "").replace("&", "&amp;").replace("<", "&lt;")
                .replace(">", "&gt;").replace("\n", "<br>"))

    def _show_review(self, title: str, summary: str, findings, unclear):
        """Slot — Qt main thread. Lays a document review into the content panel."""
        e = self._esc
        parts = [f'<div style="color:{C.TEXT}; font-family:{_mono()};">']

        if summary:
            parts.append(
                f'<div style="color:{C.WHITE}; border-left:2px solid {C.PRI};'
                f' padding-left:8px; margin-bottom:10px;">{e(summary)}</div>')

        for f in (findings or []):
            key, mark = self._REVIEW_MARKS.get(f.get("severity"), ("PRI_DIM", "·"))
            colour = getattr(C, key)
            parts.append(f'<div style="margin-bottom:11px;">')
            parts.append(
                f'<span style="color:{colour}; font-weight:bold;">{mark}</span> '
                f'<span style="color:{C.WHITE}; font-weight:bold;">'
                f'{e(f.get("heading"))}</span>')
            if f.get("detail"):
                parts.append(f'<div style="margin-left:12px;">{e(f["detail"])}</div>')
            if f.get("quote"):
                # The document's own wording, visually separated from the
                # explanation so the two are never mistaken for each other.
                parts.append(
                    f'<div style="margin-left:12px; color:{C.TEXT_DIM};'
                    f' border-left:1px solid {C.BORDER}; padding-left:7px;">'
                    f'&ldquo;{e(f["quote"])}&rdquo;</div>')
            if f.get("suggestion"):
                parts.append(
                    f'<div style="margin-left:12px; color:{C.PRI};">'
                    f'&rarr; {e(f["suggestion"])}</div>')
            parts.append('</div>')

        if unclear:
            parts.append(
                f'<div style="margin-top:6px; border-top:1px solid {C.BORDER};'
                f' padding-top:7px; color:{C.TEXT_MED};">'
                'The document does not settle:</div>')
            for u in unclear:
                parts.append(
                    f'<div style="margin-left:12px; color:{C.TEXT_MED};">'
                    f'&middot; {e(u)}</div>')
        parts.append('</div>')

        import time as _time
        self.hud.glance(0.0, -0.85, hold=1.3)
        # Left as written, not upper-cased. The other content-panel titles are
        # the app's own English labels, but this one is the document's name in
        # the user's language, and str.upper() applies English casing rules to
        # it: Turkish "Sözleşmesi" comes back "SÖZLEŞMESI", having lost the
        # dotted capital İ. Python has no locale-aware upper to reach for, and
        # imposing one language's rules on all of them is the bug, not the fix.
        self._content_title_lbl.setText((title or "Document")[:48])
        self._content_ts_lbl.setText(_time.strftime("%H:%M:%S"))
        self._content_display.setHtml("".join(parts))
        self._content_display.moveCursor(
            self._content_display.textCursor().MoveOperation.Start)
        first_show = not self._content_panel.isVisible()
        self._content_panel.show()
        if first_show:
            total = self._center_split.height()
            self._center_split.setSizes([max(total - 260, 120), 260, 0])

    # ── quiz panel ───────────────────────────────────────────────────────────
    # An interactive twin of the content panel. The plugin only ever hands over
    # questions; everything about asking, marking and reporting happens here,
    # and the finished result is pushed back into the conversation the same way
    # a dropped file is — as a message JARVIS reads and responds to. That keeps
    # the tool call short (it returns the moment the board is up) and leaves the
    # talking to the assistant, in the user's own language.

    def _quiz_btn(self, text: str, primary: bool = False) -> QPushButton:
        b = QPushButton(text)
        b.setFont(QFont(_mono(), 8))
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setMinimumHeight(24)
        edge = C.BORDER_B if primary else C.BORDER
        col = C.PRI if primary else C.TEXT_MED
        b.setStyleSheet(f"""
            QPushButton {{
                background: {C.PANEL2}; color: {col};
                border: 1px solid {edge}; border-radius: 2px;
                padding: 3px 9px; text-align: left;
            }}
            QPushButton:hover {{ color: {C.WHITE}; border-color: {C.PRI_DIM}; }}
            QPushButton:disabled {{ color: {C.TEXT_DIM}; border-color: {C.BORDER}; }}
        """)
        return b

    def _build_quiz_panel(self) -> QWidget:
        w = QWidget()
        w.setObjectName("QuizPanel")
        w.setStyleSheet(f"""
            QWidget#QuizPanel {{
                background: {C.PANEL};
                border-top: 1px solid {C.BORDER_B};
            }}
        """)
        w.hide()

        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 7, 12, 8)
        lay.setSpacing(6)

        hdr = QHBoxLayout(); hdr.setSpacing(6)
        dot = QLabel("◈")
        dot.setFont(QFont(_mono(), 9, QFont.Weight.Bold))
        dot.setStyleSheet(f"color: {C.PRI}; background: transparent;")
        hdr.addWidget(dot)

        self._quiz_title_lbl = QLabel("QUIZ")
        self._quiz_title_lbl.setFont(QFont(_mono(), 8, QFont.Weight.Bold))
        self._quiz_title_lbl.setStyleSheet(
            f"color: {C.PRI}; background: transparent; letter-spacing: 1px;")
        hdr.addWidget(self._quiz_title_lbl)
        hdr.addStretch()

        self._quiz_count_lbl = QLabel("")
        self._quiz_count_lbl.setFont(QFont(_mono(), 7))
        self._quiz_count_lbl.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")
        hdr.addWidget(self._quiz_count_lbl)

        quit_btn = QPushButton("DISMISS  ✕")
        quit_btn.setFont(QFont(_mono(), 7))
        quit_btn.setFixedHeight(18)
        quit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        quit_btn.setStyleSheet(f"""
            QPushButton {{
                background: transparent; color: {C.TEXT_DIM};
                border: 1px solid {C.BORDER}; border-radius: 2px; padding: 0 5px;
            }}
            QPushButton:hover {{ color: {C.TEXT}; border-color: {C.BORDER_B}; }}
        """)
        quit_btn.clicked.connect(self._hide_quiz)
        hdr.addWidget(quit_btn)
        lay.addLayout(hdr)

        rule = QFrame(); rule.setFixedHeight(1)
        rule.setStyleSheet(f"background: {C.BORDER};")
        lay.addWidget(rule)

        self._quiz_q_lbl = QLabel("")
        self._quiz_q_lbl.setWordWrap(True)
        self._quiz_q_lbl.setFont(QFont(_mono(), 9))
        self._quiz_q_lbl.setStyleSheet(f"color: {C.WHITE}; background: transparent;")
        lay.addWidget(self._quiz_q_lbl)

        self._quiz_answers = QWidget()
        self._quiz_answers.setStyleSheet("background: transparent;")
        self._quiz_answers_lay = QVBoxLayout(self._quiz_answers)
        self._quiz_answers_lay.setContentsMargins(0, 2, 0, 0)
        self._quiz_answers_lay.setSpacing(4)
        lay.addWidget(self._quiz_answers)

        self._quiz_note_lbl = QLabel("")
        self._quiz_note_lbl.setWordWrap(True)
        self._quiz_note_lbl.setFont(QFont(_mono(), 8))
        self._quiz_note_lbl.setStyleSheet(f"color: {C.TEXT_MED}; background: transparent;")
        self._quiz_note_lbl.hide()
        lay.addWidget(self._quiz_note_lbl)

        foot = QHBoxLayout()
        foot.addStretch()
        self._quiz_next_btn = self._quiz_btn("NEXT  →", primary=True)
        self._quiz_next_btn.setFixedWidth(110)
        self._quiz_next_btn.clicked.connect(self._quiz_next)
        self._quiz_next_btn.hide()
        foot.addWidget(self._quiz_next_btn)
        lay.addLayout(foot)

        self._quiz = None
        return w

    def _show_quiz(self, topic: str, questions, grader=None):
        """Slot — Qt main thread. Puts a fresh quiz on the board."""
        if not questions:
            return
        self._quiz = {
            "topic": topic or "",
            "questions": list(questions),
            "grader": grader,
            "i": 0,
            "results": [],
            "answered": False,
        }
        self._quiz_title_lbl.setText((topic or "quiz").upper()[:48])
        self.hud.glance(0.0, -0.85, hold=1.3)
        first_show = not self._quiz_panel.isVisible()
        self._quiz_panel.show()
        if first_show:
            total = self._center_split.height()
            self._center_split.setSizes([max(total - 250, 120), 0, 250])
        self._quiz_render()

    def _hide_quiz(self):
        self._quiz = None
        self._quiz_panel.hide()

    def _quiz_clear_answers(self):
        while self._quiz_answers_lay.count():
            item = self._quiz_answers_lay.takeAt(0)
            child = item.widget()
            if child is not None:
                child.setParent(None)
                child.deleteLater()

    def _quiz_render(self):
        q = self._quiz["questions"][self._quiz["i"]]
        n, total = self._quiz["i"] + 1, len(self._quiz["questions"])
        self._quiz_count_lbl.setText(f"{n} / {total}")
        self._quiz_q_lbl.setText(q.get("question", ""))
        self._quiz_note_lbl.hide()
        self._quiz_next_btn.hide()
        self._quiz["answered"] = False
        self._quiz_clear_answers()

        opts = q.get("options") or []
        if opts:
            for text in opts:
                b = self._quiz_btn("   " + text)
                b.clicked.connect(lambda _=False, t=text: self._quiz_submit(t))
                self._quiz_answers_lay.addWidget(b)
        else:
            row = QWidget(); row.setStyleSheet("background: transparent;")
            h = QHBoxLayout(row); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(6)
            field = QLineEdit()
            field.setFont(QFont(_mono(), 9))
            field.setPlaceholderText("your answer")
            field.setStyleSheet(f"""
                QLineEdit {{
                    background: {C.PANEL2}; color: {C.WHITE};
                    border: 1px solid {C.BORDER}; border-radius: 2px; padding: 4px 7px;
                }}
                QLineEdit:focus {{ border-color: {C.PRI_DIM}; }}
            """)
            send = self._quiz_btn("ANSWER", primary=True)
            send.setFixedWidth(90)
            field.returnPressed.connect(lambda: self._quiz_submit(field.text()))
            send.clicked.connect(lambda: self._quiz_submit(field.text()))
            h.addWidget(field, stretch=1)
            h.addWidget(send)
            self._quiz_answers_lay.addWidget(row)
            field.setFocus()

    def _quiz_submit(self, given: str):
        if self._quiz is None or self._quiz["answered"]:
            return
        self._quiz["answered"] = True
        q = self._quiz["questions"][self._quiz["i"]]
        grader = self._quiz.get("grader")
        verdict = None
        if callable(grader):
            try:
                verdict = grader(q, given)
            except Exception:
                verdict = None
        self._quiz["results"].append({
            "question": q.get("question", ""),
            "type": q.get("type", ""),
            "given": str(given or "").strip(),
            "answer": q.get("answer", ""),
            "correct": verdict,
        })

        for i in range(self._quiz_answers_lay.count()):
            wdg = self._quiz_answers_lay.itemAt(i).widget()
            if wdg is not None:
                wdg.setEnabled(False)

        if verdict is True:
            mark, colour = "✓  correct", C.GREEN
        elif verdict is False:
            mark, colour = "✕  " + str(q.get("answer", "")), C.RED
        else:
            # Open answers and near-miss gap-fills are JARVIS's to judge. Saying
            # so is honest; marking it wrong here would be a guess.
            mark, colour = "…  noted — I'll go over this one with you", C.ACC2
        note = q.get("note") or ""
        self._quiz_note_lbl.setText(mark + (("\n" + note) if note else ""))
        self._quiz_note_lbl.setStyleSheet(f"color: {colour}; background: transparent;")
        self._quiz_note_lbl.show()

        last = self._quiz["i"] >= len(self._quiz["questions"]) - 1
        self._quiz_next_btn.setText("FINISH  →" if last else "NEXT  →")
        self._quiz_next_btn.show()
        self._quiz_next_btn.setFocus()

    def _quiz_next(self):
        if self._quiz is None:
            return
        if self._quiz["i"] >= len(self._quiz["questions"]) - 1:
            self._quiz_finish()
        else:
            self._quiz["i"] += 1
            self._quiz_render()

    def _quiz_finish(self):
        if self._quiz is None:
            return
        topic = self._quiz["topic"]
        results = self._quiz["results"]
        right = sum(1 for r in results if r["correct"] is True)
        unsure = sum(1 for r in results if r["correct"] is None)
        total = len(results)
        self._quiz_panel.hide()
        self._quiz = None

        self._log.append_log(f"QUIZ: {topic or 'quiz'} — {right}/{total} correct")

        # Hand it back to JARVIS as a message, not as a tool return: the tool
        # call ended minutes ago. This is the same channel a dropped file uses.
        lines = [f"[QUIZ_DONE] topic={topic or 'general'} | "
                 f"auto-marked {right}/{total} correct"
                 + (f", {unsure} still need your marking" if unsure else "")]
        for i, r in enumerate(results, 1):
            state = ("correct" if r["correct"] is True
                     else "wrong" if r["correct"] is False else "NEEDS MARKING")
            lines.append(
                f"{i}. [{r['type']}] {r['question']} | they answered: "
                f"{r['given'] or '(blank)'} | expected: {r['answer']} | {state}")
        lines.append(
            "Mark every question flagged NEEDS MARKING yourself — accept an answer "
            "that means the same thing. Then tell them how they did in their own "
            "language: the score, what they got wrong and why, in a couple of "
            "sentences. Offer another round only if it fits. "
            "Remember something only if it would still matter next week — that they "
            "are working through a subject, or keep missing the same thing. A score "
            "from one session is not worth a memory, and a memory per quiz would "
            "bury the things that are.")
        msg = "\n".join(lines)
        if self.on_text_command:
            threading.Thread(target=self.on_text_command, args=(msg,), daemon=True).start()

    def _build_footer(self) -> QWidget:
        w = QWidget()
        w.setObjectName("footer")
        w.setFixedHeight(26)
        w.setStyleSheet(f"#footer {{ background: {C.DARK}; border-top: 1px solid {C.BORDER}; }}")
        lay = QHBoxLayout(w); lay.setContentsMargins(16, 0, 16, 0)

        def _fl(txt, color=C.TEXT_DIM):
            l = QLabel(txt); l.setFont(_sans_font(8))
            l.setStyleSheet(f"color: {color}; background: transparent;")
            return l

        lay.addWidget(_fl("F4  Mute      F11  Fullscreen      Esc  Interrupt"))
        lay.addStretch()
        lay.addWidget(_fl("Built By I-Tech", C.PRI_DIM))
        return w

    def _on_file_selected(self, path: str):
        self._current_file = path
        p    = Path(path)
        cat  = _file_category(p)
        icon, _ = _FILE_ICONS.get(cat, _FILE_ICONS["unknown"])
        size = _fmt_size(p.stat().st_size)
        self._file_hint.setText(f"{icon}  {p.name}  ·  {size}  ·  Tell {self._assistant_name} what to do with it")
        self._log.append_log(f"FILE: {p.name} ({size}) loaded")
        if self.on_text_command:
            msg = (
                f"[FILE_UPLOADED] path={path} | name={p.name} | "
                f"type={p.suffix.lstrip('.')} | size={size} | "
                f"Briefly tell the user you can see the file '{p.name}' "
                f"({size}) has been uploaded and ask what they'd like to do with it."
            )
            threading.Thread(target=self.on_text_command, args=(msg,), daemon=True).start()

    def notify_phone_connected(self) -> None:
        if self._remote_overlay and self._remote_overlay.isVisible():
            self._remote_overlay.mark_connected()

    def _open_device_pairing(self):
        """Open the native JARVIS pairing and connected-device manager."""
        if not self.on_pair_device_clicked:
            self._log.append_log("SYS: Device pairing is not connected to the desktop runtime.")
            return
        try:
            dashboard = self.on_pair_device_clicked()
            if dashboard is None:
                return
            from device_pairing_dialog import DevicePairingDialog
            dialog = DevicePairingDialog(dashboard, self)
            dialog.exec()
        except Exception as exc:
            self._log.append_log(f"SYS: Could not open native device pairing: {type(exc).__name__}: {exc}")
            QMessageBox.warning(self, "JARVIS Connected Devices", str(exc))

    def _open_remote(self):
        if not self.on_remote_clicked:
            self._log.append_log("SYS: Dashboard not running — remote unavailable.")
            return
        result = self.on_remote_clicked()
        if not result:
            self._log.append_log("SYS: Could not generate remote key.")
            return
        url    = result[0]
        key    = result[1]
        auto   = result[2] if len(result) >= 3 else ""
        manual = result[3] if len(result) >= 4 else url
        if self._remote_overlay:
            self._remote_overlay._do_close()
        cw  = self.centralWidget()
        ow, oh = RemoteKeyOverlay._OW, RemoteKeyOverlay._OH
        ov  = RemoteKeyOverlay(url, key, auto_login_url=auto, manual_url=manual,
                               expiry_secs=600, parent=cw)
        ov.set_new_key_callback(self.on_remote_clicked)
        ov.setGeometry(
            (cw.width()  - ow) // 2,
            (cw.height() - oh) // 2,
            ow, oh,
        )
        ov.closed.connect(lambda: setattr(self, '_remote_overlay', None))
        ov.show()
        self._remote_overlay = ov
        self._log.append_log(f"SYS: Remote key generated — manual: {manual or url}")

    # ── Auto-start ──────────────────────────────────────────────────────────────

    def _check_autostart(self) -> bool:
        """Returns True if auto-start is currently registered on this OS."""
        try:
            if _OS == "Windows":
                import winreg
                key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                    r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_READ)
                try:
                    winreg.QueryValueEx(key, "JARVIS_AI")
                    return True
                except FileNotFoundError:
                    return False
                finally:
                    winreg.CloseKey(key)
            elif _OS == "Darwin":
                return (Path.home() / "Library" / "LaunchAgents"
                        / "com.jarvis.assistant.plist").exists()
            else:
                return (Path.home() / ".config" / "autostart" / "jarvis.desktop").exists()
        except Exception:
            return False

    def _toggle_autostart(self):
        currently_on = self._check_autostart()
        try:
            script = str(Path(__file__).resolve().parent / "main.py")
            if _OS == "Windows":
                import winreg
                reg = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                    r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_ALL_ACCESS)
                if currently_on:
                    winreg.DeleteValue(reg, "JARVIS_AI")
                else:
                    pythonw = Path(sys.executable).parent / "pythonw.exe"
                    exe = str(pythonw if pythonw.exists() else sys.executable)
                    winreg.SetValueEx(reg, "JARVIS_AI", 0, winreg.REG_SZ,
                                      f'"{exe}" "{script}"')
                winreg.CloseKey(reg)
            elif _OS == "Darwin":
                plist_dir = Path.home() / "Library" / "LaunchAgents"
                plist_dir.mkdir(parents=True, exist_ok=True)
                plist = plist_dir / "com.jarvis.assistant.plist"
                if currently_on:
                    plist.unlink(missing_ok=True)
                else:
                    plist.write_text(
                        '<?xml version="1.0" encoding="UTF-8"?>\n'
                        '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
                        '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
                        '<plist version="1.0"><dict>\n'
                        '  <key>Label</key><string>com.jarvis.assistant</string>\n'
                        '  <key>ProgramArguments</key><array>\n'
                        f'    <string>{sys.executable}</string>\n'
                        f'    <string>{script}</string>\n'
                        '  </array>\n'
                        '  <key>RunAtLoad</key><true/>\n'
                        '</dict></plist>\n'
                    )
            else:
                desk_dir = Path.home() / ".config" / "autostart"
                desk_dir.mkdir(parents=True, exist_ok=True)
                desk = desk_dir / "jarvis.desktop"
                if currently_on:
                    desk.unlink(missing_ok=True)
                else:
                    desk.write_text(
                        "[Desktop Entry]\n"
                        f"Name={self._assistant_name}\n"
                        f"Exec={sys.executable} {script}\n"
                        "Type=Application\nTerminal=false\n"
                        "X-GNOME-Autostart-enabled=true\n"
                    )
            enabled = not currently_on
            self._update_autostart_btn(enabled)
            self._log.append_log(
                f"SYS: Auto-start {'enabled' if enabled else 'disabled'}.")
        except Exception as e:
            self._log.append_log(f"ERR: Auto-start failed — {e}")

    def _update_autostart_btn(self, enabled: bool):
        if not hasattr(self, '_autostart_btn'):
            return
        if enabled:
            self._autostart_btn.setText("◉  AUTO-START: ON")
            self._autostart_btn.setStyleSheet(f"""
                QPushButton {{
                    background: #001a08; color: {C.GREEN};
                    border: 1px solid {C.GREEN_D}; border-radius: 3px;
                }}
                QPushButton:hover {{ background: #002010; }}
            """)
        else:
            self._autostart_btn.setText("◉  AUTO-START: OFF")
            self._autostart_btn.setStyleSheet(f"""
                QPushButton {{
                    background: transparent; color: {C.TEXT_DIM};
                    border: 1px solid {C.BORDER}; border-radius: 3px;
                }}
                QPushButton:hover {{ color: {C.TEXT}; border: 1px solid {C.BORDER_B}; }}
            """)

    def _toggle_brief(self):
        from memory.config_manager import get_brief_enabled, save_brief_enabled
        new_val = not get_brief_enabled()
        save_brief_enabled(new_val)
        self._update_brief_btn(new_val)

    # ── Wake word settings ───────────────────────────────────────────────────

    def _wake_state(self) -> dict:
        """Combined state for the two wake-word buttons. Readiness is a cheap,
        deterministic on-disk check now (see core.wake_word.is_ready), so there
        is nothing to cache — the button never flickers to a stale value."""
        if self.wake_get_state:
            try:
                s = self.wake_get_state()
                return {"ready": bool(s.get("ready")),
                        "enabled": bool(s.get("enabled")),
                        "awake": bool(s.get("awake"))}
            except Exception:
                pass
        # Before JarvisLive has wired its callback (drawer built at startup).
        ready, enabled = False, False
        try:
            from core.wake_word import is_ready
            from memory.config_manager import get_wake_word_enabled
            ready, enabled = is_ready(), get_wake_word_enabled()
        except Exception:
            pass
        return {"ready": ready, "enabled": enabled, "awake": True}

    def _refresh_wake_btns(self):
        if not hasattr(self, '_wake_btn'):
            return
        st = self._wake_state()
        _on = f"""
            QPushButton {{ background: #001a08; color: {C.GREEN};
                border: 1px solid {C.GREEN_D}; border-radius: 3px;
                text-align: left; padding: 0 8px; }}
            QPushButton:hover {{ background: #002010; }}"""
        _off = f"""
            QPushButton {{ background: transparent; color: {C.TEXT_DIM};
                border: 1px solid {C.BORDER}; border-radius: 3px;
                text-align: left; padding: 0 8px; }}
            QPushButton:hover {{ color: {C.TEXT}; border: 1px solid {C.BORDER_B}; }}"""
        self._wake_btn.setEnabled(True)
        if not st["ready"]:
            self._wake_btn.setText("⬇  WAKE WORD: DOWNLOAD")
            self._wake_btn.setStyleSheet(_off)
            self._wake_sleep_btn.hide()
        elif st["enabled"]:
            self._wake_btn.setText("🎙  WAKE WORD: ON")
            self._wake_btn.setStyleSheet(_on)
            self._wake_sleep_btn.show()
            self._wake_sleep_btn.setText("😴  SLEEP NOW" if st["awake"] else "👂  WAKE NOW")
            self._wake_sleep_btn.setStyleSheet(_off)
        else:
            self._wake_btn.setText("🎙  WAKE WORD: OFF")
            self._wake_btn.setStyleSheet(_off)
            self._wake_sleep_btn.hide()

    def _refresh_talk_btns(self):
        """Repaint the push-to-talk row from the saved setting."""
        if not hasattr(self, "_ptt_btn"):
            return
        from core.hotkey import chord_label
        from memory.config_manager import get_push_to_talk_enabled
        _on = f"""
            QPushButton {{ background: #001a08; color: {C.GREEN};
                border: 1px solid {C.GREEN_D}; border-radius: 3px;
                text-align: left; padding: 0 8px; }}
            QPushButton:hover {{ background: #002010; }}"""
        _off = f"""
            QPushButton {{ background: transparent; color: {C.TEXT_DIM};
                border: 1px solid {C.BORDER}; border-radius: 3px;
                text-align: left; padding: 0 8px; }}
            QPushButton:hover {{ color: {C.TEXT}; border: 1px solid {C.BORDER_B}; }}"""

        ptt = get_push_to_talk_enabled()
        self._ptt_btn.setText(f"🎚  PUSH-TO-TALK: {chord_label()}" if ptt
                              else "🎚  PUSH-TO-TALK: OFF")
        self._ptt_btn.setStyleSheet(_on if ptt else _off)
        self._ptt_btn.setToolTip(
            "Microphone stays closed until you hold the key — nothing is sent "
            "while you are not holding it." if ptt
            else "Hold a key to talk instead of streaming the mic continuously.")


    def _refresh_hud_btn(self):
        from memory.config_manager import get_hud_style
        face = get_hud_style() == "face"
        # Neither state is "off", so both read as active — this is a choice
        # between two things, not a switch with a disabled side.
        style = f"""
            QPushButton {{ background: {C.PANEL2}; color: {C.PRI};
                border: 1px solid {C.BORDER_A}; border-radius: 3px;
                text-align: left; padding: 0 8px; }}
            QPushButton:hover {{ color: {C.WHITE}; border: 1px solid {C.BORDER_B}; }}"""
        self._hud_btn.setText("🧑  HUD: ANIMATED FACE" if face
                              else "◉  HUD: REACTOR CORE")
        self._hud_btn.setStyleSheet(style)
        self._hud_btn.setToolTip(
            "An animated head that speaks your words and shows what JARVIS is "
            "doing. Tap to switch to the reactor core."
            if face else
            "A reactor core that turns with the state and moves with your voice. "
            "Tap to switch to the animated head.")

    def _toggle_hud_style(self):
        """Swap the centrepiece. Both objects stay in memory, so the change is
        instant and switching back costs nothing."""
        from memory.config_manager import get_hud_style, save_hud_style
        want = "core" if get_hud_style() == "face" else "face"
        save_hud_style(want)
        try:
            self.hud.hud_style = want
            self.hud.update()
        except Exception:
            pass
        self._refresh_hud_btn()
        self._log.append_log(
            "SYS: HUD switched to the animated face." if want == "face"
            else "SYS: HUD switched to the reactor core.")

    def _toggle_ptt(self):
        from memory.config_manager import (get_push_to_talk_enabled,
                                           save_push_to_talk_enabled)
        want = not get_push_to_talk_enabled()
        save_push_to_talk_enabled(want)
        scope = None
        if self.on_push_to_talk:
            try:
                scope = self.on_push_to_talk(want)
            except Exception as e:
                self._log.append_log(f"ERR: Push-to-talk failed — {e}")
                save_push_to_talk_enabled(False)
                want = False
        self._apply_ptt_shortcut(want and scope != "global")
        self._refresh_talk_btns()

    def _apply_ptt_shortcut(self, needed: bool):
        """Bind the chord inside the window when no global hook is available.

        On macOS and Linux there is no dependency-free way to read global key
        state, so the chord is at least live whenever this window has focus.
        Qt gives no key-release for a QShortcut, so a press latches the mic open
        and a short timer closes it; held down, auto-repeat keeps pushing that
        timer out, which behaves like holding a key.
        """
        from PyQt6.QtGui import QKeySequence, QShortcut
        from core.hotkey import qt_sequence

        if not needed:
            sc = getattr(self, "_ptt_sc", None)
            if sc is not None:
                sc.setEnabled(False)
                self._ptt_sc = None
            self._ptt_hold(False)
            return
        if getattr(self, "_ptt_sc", None) is not None:
            return

        self._ptt_release = QTimer(self)
        self._ptt_release.setSingleShot(True)
        self._ptt_release.setInterval(420)
        self._ptt_release.timeout.connect(lambda: self._ptt_hold(False))

        def _press():
            self._ptt_hold(True)
            self._ptt_release.start()

        self._ptt_sc = QShortcut(QKeySequence(qt_sequence()), self)
        self._ptt_sc.setAutoRepeat(True)
        self._ptt_sc.activated.connect(_press)

    def _ptt_hold(self, held: bool):
        """Report a windowed press/release to whoever owns the microphone."""
        cb = getattr(self, "ptt_hold", None)
        if cb:
            try:
                cb(bool(held))
            except Exception:
                pass

    def _toggle_wake_word(self):
        st = self._wake_state()
        if not st["ready"]:
            # First time: download openwakeword + model in a worker thread.
            self._wake_btn.setText("⬇  DOWNLOADING… (one-time)")
            self._wake_btn.setEnabled(False)
            def _work():
                try:
                    from core.wake_word import install_and_download
                    ok, msg = install_and_download(
                        logger=lambda m: self._log_sig.emit(f"SYS: {m}"))
                except Exception as e:
                    ok, msg = False, str(e)
                if ok and self.on_wake_toggle:
                    try:
                        self.on_wake_toggle(True)   # auto-enable after a successful download
                    except Exception:
                        pass
                self._wake_dl_sig.emit(ok, msg)
            threading.Thread(target=_work, daemon=True).start()
            return
        # Already downloaded → just flip enabled/disabled through JarvisLive.
        if self.on_wake_toggle:
            try:
                self.on_wake_toggle(not st["enabled"])
            except Exception:
                pass
        self._refresh_wake_btns()

    def _on_wake_install_done(self, ok: bool, msg: str):
        self._log_sig.emit(f"SYS: {'Wake word ready.' if ok else 'Wake word setup failed: ' + msg}")
        self._refresh_wake_btns()

    def _tap_wake_manual(self):
        if self.on_wake_manual:
            try:
                self.on_wake_manual()
            except Exception:
                pass
        self._refresh_wake_btns()

    def _update_brief_btn(self, enabled: bool):
        if not hasattr(self, '_brief_btn'):
            return
        if enabled:
            self._brief_btn.setText("☀  MORNING BRIEF: ON")
            self._brief_btn.setStyleSheet(f"""
                QPushButton {{
                    background: #001a08; color: {C.GREEN};
                    border: 1px solid {C.GREEN_D}; border-radius: 3px;
                    text-align: left; padding: 0 8px;
                }}
                QPushButton:hover {{ background: #002010; }}
            """)
        else:
            self._brief_btn.setText("☀  MORNING BRIEF: OFF")
            self._brief_btn.setStyleSheet(f"""
                QPushButton {{
                    background: transparent; color: {C.TEXT_DIM};
                    border: 1px solid {C.BORDER}; border-radius: 3px;
                    text-align: left; padding: 0 8px;
                }}
                QPushButton:hover {{ color: {C.TEXT}; border: 1px solid {C.BORDER_B}; }}
            """)

    # ── Customization ────────────────────────────────────────────────────────────

    def _open_customize(self):
        cfg = _read_full_config()
        if self._customize_overlay:
            self._customize_overlay.hide()
        cw = self.centralWidget()
        ov = CustomizeOverlay(
            cfg.get("assistant_name", "JARVIS") or "JARVIS",
            cfg.get("user_name", ""),
            cfg.get("ui_color", "") or DEFAULT_UI_COLOR,
            cfg.get("voice_name", ""),
            cfg.get("speech_language", "Auto (match user)"),
            parent=cw,
        )
        ow, oh = CustomizeOverlay._OW, CustomizeOverlay._OH
        oh = min(oh, cw.height() - 16)
        ov.setGeometry(
            (cw.width()  - ow) // 2,
            (cw.height() - oh) // 2,
            ow, oh,
        )
        ov.on_preview = self._preview_ui_color
        ov.saved.connect(self._apply_name_update)
        ov.show()
        self._customize_overlay = ov

    def _preview_ui_color(self, hex_color: str):
        """Live preview — paints the whole interface the new colour (does NOT write to config)."""
        old = current_palette()
        if apply_ui_accent(hex_color):
            retheme_all_widgets(old, current_palette())

    def _apply_name_update(self, name: str, user_name: str, ui_color: str = "",
                           voice: str = "", language: str = "Auto (match user)"):
        """Update all name/theme-dependent UI elements and persist to config."""
        self._assistant_name = name.strip() or "JARVIS"
        display = self._assistant_name.upper()
        self.setWindowTitle(f"{display} — {APP_VERSION}")
        self._title_lbl.setText(display)
        if display in ("JARVIS", "J.A.R.V.I.S"):
            self._sub_lbl.setText("Just A Rather Very Intelligent System")
        else:
            self._sub_lbl.setText("Personal AI Assistant")
        self._log._ai_name_lc = self._assistant_name.lower()
        self.hud._assistant_name = display

        color_changed = False
        if ui_color:
            old = current_palette()
            if apply_ui_accent(ui_color):
                # Live-paint the whole interface (panels, buttons, borders, HUD)
                retheme_all_widgets(old, current_palette())
                color_changed = old["PRI"] != C.PRI

        # Voice change → persist and, if it actually changed, rebuild the Live
        # session so the new voice takes effect (it's fixed at connect time).
        voice_changed = False
        if voice:
            from memory.config_manager import get_voice, save_voice
            if voice != get_voice():
                save_voice(voice)
                voice_changed = True

        try:
            data = _read_full_config()
            data["assistant_name"] = self._assistant_name
            data["user_name"] = user_name.strip()
            allowed_languages = {
                "Auto (match user)", "English", "Yoruba", "Hausa", "Igbo",
                "French", "Spanish", "Portuguese", "Arabic", "Hindi",
                "Mandarin Chinese", "Japanese", "German", "Italian", "Turkish",
                "Swahili", "Korean", "Russian",
            }
            language = language if language in allowed_languages else "Auto (match user)"
            language_changed = data.get("speech_language", "Auto (match user)") != language
            data["speech_language"] = language
            if ui_color:
                data["ui_color"] = ui_color.strip().lower()
            API_FILE.write_text(json.dumps(data, indent=4), encoding="utf-8")
            self._log.append_log(f"SYS: Identity updated — {display}")
            if color_changed:
                self._log.append_log(f"SYS: UI colour applied — {ui_color}")
            if voice_changed:
                self._log.append_log(f"SYS: Voice set — {voice}")
            if language_changed:
                self._log.append_log(f"SYS: Spoken language set — {language}")
        except Exception as e:
            self._log.append_log(f"ERR: Config save failed — {e}")

        if (voice_changed or language_changed) and self.on_voice_change:
            self.on_voice_change()

    def _centre_overlay(self, ov) -> None:
        """Place a floating overlay in the middle of the HUD and show it."""
        cw = self.centralWidget()
        ov.adjustSize()
        ov.setGeometry(
            max(0, (cw.width()  - ov.width())  // 2),
            max(0, (cw.height() - ov.height()) // 2),
            ov.width(), ov.height(),
        )
        ov.show()
        ov.raise_()

    # ── Audio devices ────────────────────────────────────────────────────────

    def _open_audio_devices(self):
        ov = AudioDeviceOverlay(parent=self.centralWidget())
        ov.picked.connect(self._on_audio_devices_applied)
        self._centre_overlay(ov)
        self._audio_overlay = ov            # keep a reference so it isn't GC'd

    def _on_audio_devices_applied(self):
        self._log.append_log("SYS: Audio devices updated.")
        if self.on_audio_device_change:
            self.on_audio_device_change()

    # ── Memory panel ─────────────────────────────────────────────────────────

    def _open_memory_panel(self):
        ov = MemoryOverlay(parent=self.centralWidget())
        self._centre_overlay(ov)
        self._memory_overlay = ov

    # ── Irreversible-action confirmation ─────────────────────────────────────

    def _show_confirm_banner(self, title: str, detail: str):
        self._hide_confirm_banner()
        ov = ConfirmBanner(title, detail, parent=self.centralWidget())
        ov.answered.connect(self._on_confirm_answered)
        self._centre_overlay(ov)
        self._confirm_overlay = ov

    def _hide_confirm_banner(self):
        ov = getattr(self, "_confirm_overlay", None)
        if ov is not None:
            ov.hide()
            ov.deleteLater()
            self._confirm_overlay = None

    def _on_confirm_answered(self, accepted: bool):
        # Tear the banner down first: core.confirm.resolve() may be about to
        # shut the machine down, and a live widget mid-callback is not where you
        # want to be when that happens.
        self._hide_confirm_banner()
        try:
            from core.confirm import resolve
            resolve(bool(accepted))
        except Exception as e:
            self._log.append_log(f"ERR: Confirmation failed — {e}")

    def _start_auto_update_check(self):
        """Check once after startup without blocking the Qt/audio threads."""
        self._start_update_check(interactive=False)

    def _check_for_updates(self):
        self._start_update_check(interactive=True)

    def _start_update_check(self, interactive: bool = False):
        if getattr(self, "_update_check_running", False):
            if interactive:
                self._log_sig.emit("SYS: An update check is already running.")
            return
        self._update_check_running = True
        button = getattr(self, "_check_update_btn", None)
        if button is not None:
            button.setEnabled(False)
            button.setText("CHECKING FOR UPDATES…")

        def work():
            try:
                from core.update_checker import check_for_update
                result = check_for_update()
            except Exception as exc:
                result = {"status": "error", "message": f"Update check failed: {exc}"}
            self._update_check_sig.emit(result, interactive)

        threading.Thread(target=work, daemon=True, name="jarvis-update-check").start()

    def _show_update_result(self, result, interactive: bool = False):
        """Display update results on the UI thread; never install silently."""
        self._update_check_running = False
        button = getattr(self, "_check_update_btn", None)
        if button is not None:
            button.setEnabled(True)
            button.setText("↻  CHECK FOR UPDATES")
        if not isinstance(result, dict):
            return

        status = result.get("status")
        if status == "available":
            current = str(result.get("current_version") or "unknown")
            latest = str(result.get("latest_version") or "unknown")
            notes = str(result.get("notes") or "Open the release page to review the changes.")
            asset = str(result.get("asset_name") or "View downloads for your platform")
            digest = str(result.get("sha256") or "")
            can_verify = bool(result.get("asset_name")) and bool(
                __import__("re").fullmatch(r"sha256:[0-9a-fA-F]{64}", digest)
            )
            action_label = "Download and verify" if can_verify else "Open release page"
            message = (
                f"A newer JARVIS release is available.\n\n"
                f"Installed version: {current}\n"
                f"Latest version: {latest}\n"
                f"Package: {asset}\n\n"
                f"{notes[:1100]}\n\n"
                + ("JARVIS will download the package, verify GitHub's SHA-256 digest, and leave installation to you."
                   if can_verify else "A verified package digest is unavailable. The release page will open in your browser.")
            )
            box = QMessageBox(self)
            box.setWindowTitle("JARVIS update available")
            box.setIcon(QMessageBox.Icon.Information)
            box.setText(message)
            download = box.addButton(action_label, QMessageBox.ButtonRole.AcceptRole)
            box.addButton("Later", QMessageBox.ButtonRole.RejectRole)
            box.exec()
            if box.clickedButton() is download:
                if can_verify:
                    self._start_release_download(result)
                else:
                    target = str(result.get("release_url") or "")
                    if target:
                        opened = QDesktopServices.openUrl(QUrl(target))
                        if not opened:
                            self._log_sig.emit(f"SYS: Could not open the release page: {target}")
            self._log_sig.emit(f"SYS: JARVIS {latest} update is available.")
        elif status == "current":
            if interactive:
                QMessageBox.information(
                    self, "JARVIS is up to date",
                    f"You're using version {result.get('current_version', 'unknown')}, "
                    "which is the latest stable release."
                )
        elif status == "error":
            detail = str(result.get("message") or "The release check failed.")
            if interactive:
                QMessageBox.warning(self, "Could not check for updates", detail)
            else:
                self._log_sig.emit(f"SYS: Update check skipped: {detail}")
        elif status == "unsupported" and interactive:
            QMessageBox.information(
                self, "JARVIS downloads",
                "Open the JARVIS release page to choose an available installer."
            )
            target = str(result.get("release_url") or "")
            if target:
                QDesktopServices.openUrl(QUrl(target))

    def _start_release_download(self, result: dict):
        """Download a selected release package in the background; never run it."""
        if getattr(self, "_update_download_running", False):
            QMessageBox.information(self, "Update download", "An update download is already running.")
            return
        self._update_download_running = True
        self._pending_update_result = dict(result)
        QMessageBox.information(
            self, "Downloading JARVIS update",
            "The package will be saved to your Downloads folder and checked against GitHub's published SHA-256 digest. "
            "JARVIS will not launch the installer automatically."
        )

        def work():
            try:
                from core.update_checker import download_release_asset
                path = download_release_asset(
                    str(result.get("download_url") or ""),
                    str(result.get("asset_name") or ""),
                    str(result.get("sha256") or ""),
                )
                self._update_download_sig.emit(True, str(path))
            except Exception as exc:
                self._update_download_sig.emit(False, str(exc))

        threading.Thread(target=work, daemon=True, name="jarvis-update-download").start()

    def _show_update_download_result(self, ok: bool, detail: str):
        self._update_download_running = False
        if ok:
            metadata = getattr(self, "_pending_update_result", {}) or {}
            self._log_sig.emit(f"SYS: Update downloaded and verified: {detail}")
            if __import__("platform").system() == "Windows":
                answer = QMessageBox.question(
                    self,
                    "Install verified JARVIS update?",
                    "The official Windows installer passed SHA-256 verification.\n\n"
                    f"Version: {metadata.get('latest_version', 'unknown')}\n"
                    f"Package: {metadata.get('asset_name', 'installer')}\n\n"
                    "Starting setup will close JARVIS. The installer creates a local recovery backup "
                    "before replacing application files. Continue?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if answer == QMessageBox.StandardButton.Yes:
                    try:
                        from plugins.update_installer import PreparedUpdate
                        from plugins.update_install_flow import handoff_to_installer
                        digest = str(metadata.get("sha256") or "")
                        prepared = PreparedUpdate(
                            version=str(metadata.get("latest_version") or ""),
                            asset_name=str(metadata.get("asset_name") or ""),
                            file_path=detail,
                            sha256=digest.removeprefix("sha256:").lower(),
                            release_url=str(metadata.get("release_url") or ""),
                        )
                        handoff = handoff_to_installer(prepared, user_confirmed=True)
                        self._log_sig.emit(f"SYS: {handoff.message}")
                        if handoff.status == "installer_started":
                            QApplication.quit()
                        else:
                            QMessageBox.information(self, "Manual update required", handoff.message)
                    except Exception as exc:
                        QMessageBox.warning(
                            self, "Update handoff failed",
                            f"The verified package remains saved, but setup was not started.\n\n{type(exc).__name__}: {exc}",
                        )
                else:
                    QMessageBox.information(
                        self, "Update ready",
                        f"The verified installer remains saved at:\n\n{detail}\n\n"
                        "You can install it later from your Downloads folder.",
                    )
            else:
                QMessageBox.information(
                    self, "Update downloaded and verified",
                    f"The package passed SHA-256 verification and was saved here:\n\n{detail}\n\n"
                    "Linux and macOS packages require their platform installer steps. "
                    "The existing installer scripts create local recovery backups before replacing files.",
                )
        else:
            QMessageBox.warning(
                self, "Update download failed",
                f"The package was not installed.\n\n{detail}\n\n"
                "You can open the official GitHub Releases page and download it manually."
            )
            self._log_sig.emit(f"SYS: Update download failed: {detail}")

    def _open_website_studio(self):
        """Open the safe, local Website Studio preview-and-create workspace."""
        try:
            from core.static_site_workspace import StaticSiteWorkspaceDialog
            dialog = StaticSiteWorkspaceDialog(self)
            dialog.exec()
        except Exception as exc:
            QMessageBox.warning(
                self,
                "Website Studio unavailable",
                f"Could not open the local Website Studio.\n\n{type(exc).__name__}: {exc}",
            )

    def _open_plugin_manager(self):
        plugins = self.get_plugins() if self.get_plugins else []
        cw = self.centralWidget()
        old = getattr(self, "_plugin_manager_overlay", None)
        if old is not None:
            try:
                old._close()
            except Exception:
                pass
        ov = PluginManagerOverlay(plugins, parent=cw)
        ov.adjustSize()
        ov.setGeometry(
            max(0, (cw.width()  - ov.width())  // 2),
            max(0, (cw.height() - ov.height()) // 2),
            ov.width(), ov.height(),
        )
        ov.show()
        ov.raise_()
        self._plugin_manager_overlay = ov   # keep a reference so it isn't GC'd

    def _open_plugin_settings(self):
        sections = self.get_plugin_settings() if self.get_plugin_settings else []
        cw = self.centralWidget()
        ov = PluginSettingsOverlay(sections, parent=cw)
        ow = PluginSettingsOverlay._OW
        oh = min(560, cw.height() - 16)
        ov.setGeometry(
            (cw.width()  - ow) // 2,
            (cw.height() - oh) // 2,
            ow, oh,
        )
        ov.show()
        ov.raise_()
        self._plugin_settings_overlay = ov   # keep a reference so it isn't GC'd

    def _open_provider_settings(self):
        """Open the native engine/provider selector without disturbing other drawers."""
        try:
            from providers.panel import ProviderSettingsDialog

            def _applied():
                callback = self.on_provider_change
                if callable(callback):
                    callback(keep_context=False, reason="engine/provider settings changed")

            dialog = ProviderSettingsDialog(self, on_applied=_applied)
            dialog.exec()
        except Exception as exc:
            self._log.append_log(
                f"SYS: Engine & Providers panel unavailable: {type(exc).__name__}: {exc}"
            )
            QMessageBox.warning(self, "JARVIS Engine & Providers", str(exc))

    # ── Clipboard intelligence ───────────────────────────────────────────────────

    def _on_clipboard_changed(self):
        try:
            text = QApplication.clipboard().text().strip()
            if len(text) >= 10:
                self._clipboard_sig.emit(text)
        except Exception:
            pass

    def _show_clipboard_panel(self, text: str):
        self._clipboard_panel.show_clipboard(text)
        self._position_clipboard_panel()

    def _position_clipboard_panel(self):
        cw = self.centralWidget()
        pw = ClipboardPanel._W
        ph = self._clipboard_panel.sizeHint().height() or ClipboardPanel._H
        x = (cw.width() - pw) // 2
        y = cw.height() - ph - 6
        self._clipboard_panel.setGeometry(x, y, pw, ph)
        self._clipboard_panel.raise_()

    def _on_clipboard_action(self, cmd: str):
        if self.on_text_command:
            threading.Thread(target=self.on_text_command, args=(cmd,), daemon=True).start()

    # ────────────────────────────────────────────────────────────────────────────

    def _do_interrupt(self):
        if self.on_interrupt:
            self.on_interrupt()

    def _return_to_hologram(self):
        callback = getattr(self, "on_hologram_clicked", None)
        if callable(callback):
            callback()
        else:
            self.write_log("ERR: The floating hologram is not connected in this session.")

    def _toggle_mute(self):
        # A deliberate press settles the question: whatever the video did, or is
        # about to do, the user has now said what they want.
        self._video_auto_muted = False
        self._set_muted(not self._muted)

    def _set_muted(self, muted: bool, note: str = ""):
        muted = bool(muted)
        if muted == self._muted:
            return
        self._muted = muted
        launcher = getattr(self, "_floating_launcher", None)
        if launcher is not None:
            launcher.set_muted(muted)
        self.hud.muted = muted
        self._style_mute_btn()
        if muted:
            self._apply_state("MUTED")
            self._log.append_log("SYS: Microphone muted." + (f" {note}" if note else ""))
        else:
            self._apply_state("LISTENING")
            self._log.append_log("SYS: Microphone active." + (f" {note}" if note else ""))

    def _style_mute_btn(self):
        if self._muted:
            self._mute_btn.setText("🔇  Microphone muted")
            self._mute_btn.setStyleSheet(f"""
                QPushButton {{
                    background: #140006; color: {C.MUTED_C};
                    border: 1px solid {C.MUTED_C}; border-radius: 10px;
                }}
            """)
        else:
            self._mute_btn.setText("🎙  Microphone active")
            self._mute_btn.setStyleSheet(f"""
                QPushButton {{
                    background: #00140a; color: {C.GREEN};
                    border: 1px solid {C.GREEN_D}; border-radius: 10px;
                }}
                QPushButton:hover {{ background: #001f10; border: 1px solid {C.GREEN}; }}
            """)

    def _send(self):
        txt = self._input.text().strip()
        if not txt: return
        self._input.clear()
        self._log.append_log(f"You: {txt}")
        if self.on_text_command:
            threading.Thread(target=self.on_text_command, args=(txt,), daemon=True).start()

    def _apply_state(self, state: str):
        self.hud.state    = state
        self.hud.speaking = (state == "SPEAKING")
        try:
            self._style_state_pill(state)
        except Exception:
            pass

    def changeEvent(self, event):
        """Keep the hologram and full interface as two reachable views.

        Minimising the full window returns to the floating hologram; restoring
        the full window hides the hologram so the two surfaces never overlap.
        This also works when the window manager minimises/restores the app.
        """
        super().changeEvent(event)
        if event.type() != QEvent.Type.WindowStateChange:
            return
        controller = getattr(self, "_surface_controller", None)
        launcher = getattr(self, "_floating_launcher", None)
        if self.isMinimized():
            # Treat minimize as a surface switch, not an application shutdown.
            if controller is not None:
                controller.window_state_changed(True, self.isVisible())
            elif launcher is not None:
                self.hide()
                launcher.show_launcher()
        elif self.isVisible():
            if controller is not None:
                controller.window_state_changed(False, True)
            elif launcher is not None:
                launcher.hide()

    def closeEvent(self, event):
        # Closing the main JARVIS window exits the whole application, including
        # the floating launcher and its system-tray icon.
        launcher = getattr(self, "_floating_launcher", None)
        if launcher is not None:
            launcher._allow_close = True
            launcher.close()
        event.accept()
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def _check_config(self) -> bool:
        if not API_FILE.exists(): return False
        try:
            d = json.loads(API_FILE.read_text(encoding="utf-8"))
            return bool(d.get("gemini_api_key")) and bool(d.get("os_system"))
        except Exception:
            return False

    def _show_setup(self):
        ov = SetupOverlay(self.centralWidget())
        cw = self.centralWidget()
        ow, oh = 460, 390
        ov.setGeometry(
            (cw.width()  - ow) // 2,
            (cw.height() - oh) // 2,
            ow, oh,
        )
        ov.done.connect(self._on_setup_done)
        ov.show()
        self._overlay = ov

    def _on_setup_done(self, key: str, os_name: str):
        os.makedirs(CONFIG_DIR, exist_ok=True)
        API_FILE.write_text(
            json.dumps({"gemini_api_key": key, "os_system": os_name}, indent=4),
            encoding="utf-8",
        )
        self._ready = True
        if self._overlay:
            self._overlay.hide()
            self._overlay = None
        self._apply_state("LISTENING")
        self._assistant_name = _read_full_config().get("assistant_name", "JARVIS") or "JARVIS"
        self._log.append_log(f"SYS: Initialised. OS={os_name.upper()}. {self._assistant_name} online.")



__all__ = ['MainWindow']
