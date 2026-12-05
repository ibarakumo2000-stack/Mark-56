"""System metrics and compact telemetry visualisations for the Mark 56 HUD."""
from __future__ import annotations
from gui.theme import *

class NetworkSparkline(QWidget):
    """Compact live network-throughput sparkline for the command-centre rail."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self._values = []
        self.setMinimumHeight(28)
        self.setMaximumHeight(34)
        self.setToolTip("Combined network receive + transmit throughput")

    def set_values(self, values):
        self._values = [max(0.0, float(v)) for v in values][-36:]
        self.update()

    def paintEvent(self, event):
        if not self._values:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect().adjusted(2, 3, -2, -3)
        if rect.width() < 4 or rect.height() < 4:
            p.end()
            return
        p.setPen(QPen(qcol(C.BORDER, 180), 1))
        p.drawLine(rect.bottomLeft(), rect.bottomRight())
        peak = max(max(self._values), 0.02)
        path = QPainterPath()
        for i, value in enumerate(self._values):
            x = rect.left() + rect.width() * i / max(1, len(self._values) - 1)
            y = rect.bottom() - value / peak * rect.height() * 0.86
            if i == 0:
                path.moveTo(x, y)
            else:
                path.lineTo(x, y)
        p.setPen(QPen(qcol(C.PRI, 210), 1.5))
        p.drawPath(path)
        p.end()


class _SysMetrics:

    def __init__(self):
        self.cpu  = 0.0
        self.mem  = 0.0
        self.net  = 0.0
        self.net_history = [0.0] * 36
        self.gpu  = -1.0  
        self.tmp  = -1.0  
        self._lock = threading.Lock()
        self._last_net = psutil.net_io_counters()
        self._last_net_t = time.time()
        self._running = True
        # Probe caches — GPU (NVML) and temperature (WMI) are the expensive
        # queries; initialise their handles once and reuse them instead of
        # rebuilding a connection on every poll.
        self._slow_tick = 0            # gpu/temp refreshed every 3rd cycle
        self._pynvml    = None         # cached pynvml module + device handle
        self._pynvml_h  = None
        self._pynvml_ok = None         # None=untested, False=unavailable here
        self._nv_unix   = None         # cached (lib, dev) for Linux/macOS NVML
        self._wmi_conn  = None         # cached WMI connection (creating one is slow)
        self._wmi_ok    = None         # None=untested, False=unavailable here
        t = threading.Thread(target=self._loop, daemon=True)
        t.start()

    def _loop(self):
        while self._running:
            try:
                self._update()
            except Exception:
                pass
            time.sleep(2.0)

    def _update(self):
        cpu = psutil.cpu_percent(interval=None)
        mem = psutil.virtual_memory().percent

        nc  = psutil.net_io_counters()
        now = time.time()
        dt  = now - self._last_net_t
        if dt > 0:
            sent = (nc.bytes_sent - self._last_net.bytes_sent) / dt
            recv = (nc.bytes_recv - self._last_net.bytes_recv) / dt
            net  = (sent + recv) / (1024 * 1024)
        else:
            net = 0.0
        self._last_net   = nc
        self._last_net_t = now

        # GPU and temperature change slowly and are the most expensive probes
        # (NVML / WMI) — refresh them every 3rd cycle (~6 s) instead of every
        # cycle, reusing the previous reading in between.
        self._slow_tick = (self._slow_tick + 1) % 3
        if self._slow_tick == 1:
            gpu = self._get_gpu()
            tmp = self._get_temp()
        else:
            gpu = self.gpu
            tmp = self.tmp

        with self._lock:
            self.cpu = cpu
            self.mem = mem
            self.net = net
            self.net_history.append(net)
            self.net_history = self.net_history[-36:]
            self.gpu = gpu
            self.tmp = tmp

    def _get_gpu(self) -> float:
        # pynvml — subprocess-free; initialise once and reuse the handle.
        # Re-initialising NVML on every poll is slow, so cache it and stop
        # retrying pynvml entirely once it proves unavailable here.
        if self._pynvml_ok is not False:
            try:
                if self._pynvml_h is None:
                    import pynvml  # type: ignore
                    pynvml.nvmlInit()
                    self._pynvml    = pynvml
                    self._pynvml_h  = pynvml.nvmlDeviceGetHandleByIndex(0)
                    self._pynvml_ok = True
                return float(self._pynvml.nvmlDeviceGetUtilizationRates(self._pynvml_h).gpu)
            except Exception:
                self._pynvml_ok = False

        # Windows: nvml.dll via ctypes (already cached in _nvml_gpu_windows)
        if _OS == "Windows":
            return _nvml_gpu_windows()

        # Linux / macOS: libnvidia-ml shared lib via ctypes — init once, reuse
        try:
            import ctypes

            class _Util(ctypes.Structure):
                _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]

            if self._nv_unix is None:
                _lib = "libnvidia-ml.so.1" if _OS == "Linux" else "libnvidia-ml.dylib"
                nv = ctypes.CDLL(_lib)
                nv.nvmlInit_v2()
                dev = ctypes.c_void_p()
                nv.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(dev))
                self._nv_unix = (nv, dev)

            nv, dev = self._nv_unix
            u = _Util()
            nv.nvmlDeviceGetUtilizationRates(dev, ctypes.byref(u))
            return float(u.gpu)
        except Exception:
            pass

        return -1.0   # N/A — zero subprocess on all platforms

    def _get_temp(self) -> float:
        # psutil — works on Linux; occasionally Windows with driver support
        try:
            temps = psutil.sensors_temperatures()
            for name in ["coretemp", "k10temp", "cpu_thermal", "acpitz",
                         "cpu-thermal", "zenpower", "it8688"]:
                if name in temps and temps[name]:
                    return temps[name][0].current
            for entries in temps.values():
                if entries:
                    return entries[0].current
        except Exception:
            pass

        # Windows: wmi module (pure Python COM, zero subprocess). Reuse a single
        # connection — building a fresh wmi.WMI() on every poll spins up a COM
        # connection each time and is very slow. Give up after one failure.
        if _OS == "Windows" and self._wmi_ok is not False:
            try:
                if self._wmi_conn is None:
                    import wmi  # type: ignore
                    self._wmi_conn = wmi.WMI(namespace="root/wmi")
                tz = self._wmi_conn.MSAcpi_ThermalZoneTemperature()
                if tz:
                    return (tz[0].CurrentTemperature / 10.0) - 273.15
            except Exception:
                self._wmi_ok   = False
                self._wmi_conn = None

        return -1.0   # N/A — zero subprocess on all platforms

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "cpu": self.cpu,
                "mem": self.mem,
                "net": self.net,
                "net_history": list(self.net_history),
                "gpu": self.gpu,
                "tmp": self.tmp,
            }


_metrics = _SysMetrics()


class MetricBar(QWidget):
    """Slim readout card: label left, value right, gradient meter with a soft glow."""

    def __init__(self, label: str, color: str = C.PRI, parent=None):
        super().__init__(parent)
        self._label = label
        self._color = color
        self._value = 0.0       # 0–100
        self._text  = "--"
        self.setFixedHeight(42)
        self.setMinimumWidth(80)

    def set_value(self, pct: float, text: str):
        v = max(0.0, min(100.0, pct))
        text = text.replace("\n", " ")     # rings stack "12.5 / MB/s"; a bar has one line
        if v == self._value and text == self._text:
            return          # unchanged — skip the repaint
        self._value = v
        self._text  = text
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        if not p.isActive():
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        W, H = self.width(), self.height()

        p.setPen(QPen(qcol(C.BORDER), 1))
        p.setBrush(QBrush(qcol(C.PANEL2)))
        p.drawRoundedRect(QRectF(0.5, 0.5, W - 1, H - 1), 9, 9)

        if self._value > 85:
            bar_col = qcol(C.RED)
        elif self._value > 65:
            bar_col = qcol(C.ACC)
        else:
            bar_col = qcol(self._color)

        bar_h, bar_x = 4.0, 10.0
        bar_w = W - 20.0
        bar_y = H - bar_h - 8.0
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(qcol(C.BAR_BG)))
        p.drawRoundedRect(QRectF(bar_x, bar_y, bar_w, bar_h), 2, 2)

        fill_w = bar_w * self._value / 100.0
        if fill_w > 0.5:
            fill_w = max(fill_w, bar_h)
            glow = QColor(bar_col); glow.setAlpha(46)
            p.setBrush(QBrush(glow))
            p.drawRoundedRect(QRectF(bar_x - 1, bar_y - 2, fill_w + 2, bar_h + 4), 4, 4)
            g = QLinearGradient(bar_x, 0, bar_x + bar_w, 0)
            g.setColorAt(0.0, bar_col.darker(165))
            g.setColorAt(1.0, bar_col)
            p.setBrush(QBrush(g))
            p.drawRoundedRect(QRectF(bar_x, bar_y, fill_w, bar_h), 2, 2)

        p.setFont(_sans_font(7.5, True, 1.2))
        p.setPen(QPen(qcol(C.TEXT_DIM), 1))
        p.drawText(QRectF(10, 4, 60, 16),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self._label)

        p.setFont(QFont(_mono(), 9, QFont.Weight.Bold))
        p.setPen(QPen(bar_col if self._text != "--" else qcol(C.TEXT_DIM), 1))
        p.drawText(QRectF(0, 4, W - 10, 16),
                   Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, self._text)

        p.end()


class MetricRing(QWidget):
    """Circular gauge: ring fills clockwise from 12 o'clock, value sits in the
    centre, label underneath. Same set_value(pct, text) API as MetricBar.
    A newline in `text` gives a big first line and a small second line (used by NET
    so "12.5 / MB/s" fits inside the circle)."""

    _DIA    = 58      # ring diameter
    _STROKE = 5.0     # ring thickness

    def __init__(self, label: str, color: str = C.PRI, parent=None):
        super().__init__(parent)
        self._label = label
        self._color = color
        self._value = 0.0       # 0-100
        self._text  = "--"
        self.setFixedHeight(self._DIA + 22)
        self.setMinimumWidth(self._DIA + 4)

    def set_value(self, pct: float, text: str):
        v = max(0.0, min(100.0, pct))
        if v == self._value and text == self._text:
            return          # unchanged - skip the repaint
        self._value = v
        self._text  = text
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        if not p.isActive():
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        W = self.width()

        if self._value > 85:
            col = qcol(C.RED)
        elif self._value > 65:
            col = qcol(C.ACC)
        else:
            col = qcol(self._color)

        d  = float(self._DIA)
        sw = self._STROKE
        x0 = (W - d) / 2.0
        y0 = 2.0

        # dark disc behind the ring (matches the old card background)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(qcol(C.PANEL2)))
        p.drawEllipse(QRectF(x0, y0, d, d))

        m    = sw / 2.0 + 2.0
        rect = QRectF(x0 + m, y0 + m, d - 2 * m, d - 2 * m)
        p.setBrush(Qt.BrushStyle.NoBrush)

        # track
        p.setPen(QPen(qcol(C.BAR_BG), sw))
        p.drawEllipse(rect)

        # progress arc (soft glow underneath, then the arc itself)
        if self._value > 0.3:
            span = int(-self._value / 100.0 * 360.0 * 16)
            glow = QColor(col); glow.setAlpha(46)
            gp = QPen(glow, sw + 4); gp.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(gp)
            p.drawArc(rect, 90 * 16, span)
            ap = QPen(col, sw); ap.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(ap)
            p.drawArc(rect, 90 * 16, span)

        # centre text
        lines = self._text.split("\n")
        txt_col = col if self._text != "--" else qcol(C.TEXT_DIM)
        big = lines[0]
        fsz = 9 if len(big) <= 4 else 8
        circle = QRectF(x0, y0, d, d)
        if len(lines) > 1:
            p.setFont(QFont(_mono(), fsz, QFont.Weight.Bold))
            p.setPen(QPen(txt_col, 1))
            p.drawText(QRectF(x0, y0 + d / 2 - 15, d, 16),
                       Qt.AlignmentFlag.AlignCenter, big)
            p.setFont(_sans_font(6.5, True, 0.6))
            p.setPen(QPen(qcol(C.TEXT_DIM), 1))
            p.drawText(QRectF(x0, y0 + d / 2 + 1, d, 12),
                       Qt.AlignmentFlag.AlignCenter, lines[1])
        else:
            p.setFont(QFont(_mono(), fsz, QFont.Weight.Bold))
            p.setPen(QPen(txt_col, 1))
            p.drawText(circle, Qt.AlignmentFlag.AlignCenter, big)

        # label under the ring
        p.setFont(_sans_font(7.5, True, 1.2))
        p.setPen(QPen(qcol(C.TEXT_DIM), 1))
        p.drawText(QRectF(0, y0 + d + 2, W, 16),
                   Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
                   self._label)

        p.end()



__all__ = [name for name in globals() if not name.startswith('__')]
