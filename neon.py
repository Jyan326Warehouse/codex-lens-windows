"""Click-through neon, clipped to hollow child-window regions of the composer."""

import ctypes as c
from ctypes import wintypes as w
import math, os, time
from PySide6.QtCore import Qt, QRectF, QVariantAnimation, QEasingCurve, QAbstractAnimation
from PySide6.QtGui import QPainterPathStroker
from PySide6.QtGui import QPainter, QColor, QImage, QLinearGradient, QPainterPath
from embed import WPROC, WNDCLASS, Paint, Bitmap, K, U, G
from native import owner, bounds
from widgets import log_error
from barstyle import style

G.CombineRgn.argtypes = [w.HANDLE, w.HANDLE, w.HANDLE, c.c_int]
G.DeleteObject.argtypes = [w.HANDLE]
G.CreateRoundRectRgn.argtypes = [c.c_int] * 6
U.SetLayeredWindowAttributes.argtypes = [w.HWND, w.DWORD, w.BYTE, w.DWORD]
U.WindowFromPoint.argtypes = [w.POINT]
U.WindowFromPoint.restype = w.HWND
# Broad, weak glow through to a fine, saturated central outline. Distances in DIPs.
BANDS = (
    (8.2, 5.0, 0.040),
    (5.6, 3.8, 0.074),
    (3.7, 2.9, 0.135),
    (2.1, 1.9, 0.245),
    (0.74, 0.68, 0.915),
)
RADIUS = 22.0
STOPS = (
    (0, "#ff2c58"),
    (10, "#ff3d46"),
    (20, "#ff802c"),
    (32, "#ffbd30"),
    (40, "#f5d84b"),
    (50, "#2cdebf"),
    (68, "#12e3ae"),
    (100, "#37f69a"),
)


def remaining(data, now=None):
    now = time.time() if now is None else now
    # Same period as the displayed weekly percentage. Never infer a reset to 100%.
    entries = data.get("quota", {})
    k = 10080 if 10080 in entries else max(entries, default=None)
    if k is None:
        return None
    t, used, reset = entries[k]
    if (
        used is None
        or not math.isfinite(used)
        or (reset and reset <= now)
        or (not reset and now - t / 1000 > k * 60)
    ):
        return None
    return max(0.0, min(100.0, 100.0 - used))


def color(level):
    if level is None:
        return QColor("#8d969e")
    level = max(0.0, min(100.0, level))
    for (a, x), (b, y) in zip(STOPS, STOPS[1:]):
        if level <= b:
            t = (level - a) / (b - a)
            t = t * t * (3 - 2 * t)
            return QColor(
                *[
                    round(v + (u - v) * t)
                    for v, u in zip(QColor(x).getRgb()[:3], QColor(y).getRgb()[:3])
                ]
            )
    return QColor(STOPS[-1][1])


def luminous(level, seconds, animate=True, light=False):
    if level is None:
        return [0, 0, 0, 0, 94]
    urgent = 1 - min(1, level / 50)
    wave = math.sin(seconds * math.tau / (6.3 - 2.5 * urgent)) if animate else 0
    return [
        round(
            255
            * min(
                1,
                a
                * (
                    (0.95 + 0.035 * wave)
                    if i == 4
                    else (1 + 0.34 * urgent + (0.16 + 0.12 * urgent) * wave)
                    * (1.28 if light else 1)
                ),
            )
        )
        for i, (_, _, a) in enumerate(BANDS)
    ]


def gradient(width, level, light=False):
    base = color(level)
    if light:
        base = base.darker(138)
    g = QLinearGradient(0, 0, width, 0)
    for pos, k in [(0, 95), (0.13, 108), (0.28, 86), (0.5, 103), (0.69, 88), (0.90, 110), (1, 94)]:
        tone = base.lighter(k) if k >= 100 else base.darker(round(10000 / k))
        g.setColorAt(pos, tone)
    return g


def surface(width, height, level, light):
    im = QImage(width, height, QImage.Format_RGB32)
    p = QPainter(im)
    p.fillRect(im.rect(), gradient(width, level, light))
    p.end()
    return bytes(im.constBits()), Bitmap(40, width, -height, 1, 32, 0, 0, 0, 0, 0, 0), width, height


G.CreatePolygonRgn.argtypes = [c.POINTER(w.POINT), c.c_int, c.c_int]
G.CreatePolygonRgn.restype = w.HANDLE


def perimeter(rect, r):
    # Start at top centre, walk clockwise. Halfway is the bottom centre.
    left, top, right, bottom = rect.left(), rect.top(), rect.right(), rect.bottom()
    mid = rect.center().x()
    r = min(r, rect.height() / 2, rect.width() / 2)
    d = 2 * r
    path = QPainterPath()
    path.moveTo(mid, top)
    path.lineTo(right - r, top)
    path.arcTo(right - d, top, d, d, 90, -90)
    path.lineTo(right, bottom - r)
    path.arcTo(right - d, bottom - d, d, d, 0, -90)
    path.lineTo(left + r, bottom)
    path.arcTo(left, bottom - d, d, d, -90, -90)
    path.lineTo(left, top + r)
    path.arcTo(left, top, d, d, -180, -90)
    path.lineTo(mid, top)
    return path


def quota_arc(rect, r, level):
    if level is None or level <= 0:
        return QPainterPath()
    route = perimeter(rect, r)
    if level >= 100:
        route.closeSubpath()
        return route
    gap = (100.0 - level) / 200.0
    return route.trimmed(gap, 1.0 - gap)


def band_path(arc, thickness):
    stroke = QPainterPathStroker()
    stroke.setWidth(thickness)
    stroke.setCapStyle(Qt.RoundCap)
    stroke.setJoinStyle(Qt.RoundJoin)
    return stroke.createStroke(arc)


def region(arc, thickness):
    poly = band_path(arc, thickness).toFillPolygon().toPolygon()
    points = (w.POINT * len(poly))(*(w.POINT(p.x(), p.y()) for p in poly))
    shape = G.CreatePolygonRgn(points, len(poly), 2)  # nonzero winding preserves the hole
    if not shape:
        raise OSError("Cannot create quota progress region")
    return shape


class Frame:
    def __init__(self):
        self.handles = []
        self.parent = 0
        self.dims = None
        self.image = None
        self.key = None
        self.opacity = []
        self.level = None
        self.hue = None
        self.alive = True
        self.last_tick = 0.0
        self.displayed = None
        self.slide = QVariantAnimation()
        self.slide.setDuration(720)
        self.slide.setEasingCurve(QEasingCurve.InOutSine)
        self.slide.valueChanged.connect(self._slide_frame)
        self.proc = WPROC(self.event)
        self.mod = K.GetModuleHandleW(None)
        self.name = "CodexLensQuotaOutline" + str(os.getpid())
        self.wc = WNDCLASS(0, self.proc, 0, 0, self.mod, None, None, None, None, self.name)
        if not U.RegisterClassW(c.byref(self.wc)):
            raise OSError("Cannot register border")
        motion = w.BOOL()
        self.motion = not U.SystemParametersInfoW(0x1042, 0, c.byref(motion), 0) or bool(
            motion.value
        )

    def event(self, h, m, wp, lp):
        if m == 0x84:
            return -1  # HTTRANSPARENT
        if m == 0x21:
            return 3
        if m == 0x14:
            return 1
        if m == 0x0F:
            p = Paint()
            dc = U.BeginPaint(h, c.byref(p))
            try:
                if self.image:
                    pixels, bm, bx, by = self.image
                    G.SetDIBitsToDevice(dc, 0, 0, bx, by, 0, 0, 0, by, pixels, c.byref(bm), 0)
            finally:
                U.EndPaint(h, c.byref(p))
            return 0
        if m == 0x82:
            self.alive = False
        return U.DefWindowProcW(h, m, wp, lp)

    def _clip(self, percent, initial=False):
        if not self.handles or not self.dims or not self.alive:
            return
        _, _, bw, bh, scale = self.dims
        pad = math.ceil(9 * scale)
        route = quota_arc(QRectF(pad, pad, bw, bh), min(RADIUS * scale, bh / 2 - scale), percent)
        for i, h in enumerate(self.handles):
            outer, inner, _ = BANDS[i]
            thickness = max(2, round(outer * scale) + round(inner * scale))
            handle = region(route, thickness)
            if not U.SetWindowRgn(h, handle, not initial):
                G.DeleteObject(handle)
                raise OSError("Cannot clip quota progress")
            if not initial:
                U.InvalidateRect(h, None, False)
        self.displayed = percent

    def _slide_frame(self, value):
        if self.slide.state() != QAbstractAnimation.Running:
            return
        try:
            self._clip(float(value))
        except Exception:
            log_error()
            self.stop()

    def _change_length(self, level, animate, initial):
        self.slide.stop()
        if initial or not animate or self.displayed is None or abs(self.displayed - level) < 0.05:
            self._clip(level, initial)
            return
        self.slide.setStartValue(float(self.displayed))
        self.slide.setEndValue(float(level))
        self.slide.start()

    def stop(self):
        self.slide.stop()
        self.displayed = None
        for h in self.handles:
            if U.IsWindow(h) and owner(h) == os.getpid():
                U.DestroyWindow(h)
        self.handles = []
        self.parent = 0
        self.dims = None
        self.image = None
        self.key = None
        self.opacity = []

    def arrange(self, host, card, data, animated=True):
        if not card or not host or not U.IsWindow(host):
            if self.handles:
                self.stop()
            return
        if self.parent != host or not self.alive:
            self.stop()
        x, y, bw, bh, scale = card
        pad = math.ceil(9 * scale)
        if bw <= scale * 200 or bh < scale * 50 or bw > 12000 or bh > 4096:
            self.stop()
            return
        pt = w.POINT(x - pad, y - pad)
        if not U.ScreenToClient(host, c.byref(pt)):
            return
        dims = (pt.x, pt.y, bw, bh, scale)
        changed = dims != self.dims
        level = remaining(data)
        if level is None or level <= 0:
            if self.handles:
                self.stop()
            return
        light = style()[1]
        now = time.monotonic()
        if not changed and level == self.level and now - self.last_tick < 0.22:
            return
        self.last_tick = now
        width = bw + 2 * pad
        height = bh + 2 * pad
        key = (width, height, level, light)
        repaint = key != self.key
        opacity = luminous(
            level, now, self.motion and animated and U.GetForegroundWindow() == host, light
        )
        if repaint:
            self.image = surface(width, height, level, light)
            self.hue = color(level).name()
        if not self.handles:
            self.parent = host
            self.alive = True
            for i in range(len(BANDS)):
                # NOACTIVATE | LAYERED | TRANSPARENT | NOPARENTNOTIFY. No border captures input.
                h = U.CreateWindowExW(
                    0x08080024,
                    self.name,
                    "Lens glow",
                    0x40000000,
                    pt.x,
                    pt.y,
                    width,
                    height,
                    host,
                    None,
                    self.mod,
                    None,
                )
                if not h:
                    self.stop()
                    raise OSError("Cannot create hollow frame")
                self.handles.append(h)
        if changed or level != self.level:
            self.dims = dims
            self._change_length(
                level, self.motion and animated and U.GetForegroundWindow() == host, changed
            )
        for i, h in enumerate(self.handles):
            if changed or self.opacity[i] != opacity[i]:
                if not U.SetLayeredWindowAttributes(h, 0, opacity[i], 2):
                    self.stop()
                    raise OSError("Invalid opacity")
            if changed:
                U.SetWindowPos(h, 0, pt.x, pt.y, width, height, 0x50)
            if changed or repaint:
                U.InvalidateRect(h, None, False)
        self.opacity = opacity
        self.level = level
        self.dims = dims
        self.key = key

    def status(self):
        if not self.handles or not self.dims:
            return {}
        return dict(
            parent=self.parent,
            colors=self.hue,
            remaining=self.level,
            lit_percent=self.displayed,
            geometry=self.dims,
            transparent=all((U.GetWindowLongW(h, -20) & 0x20) != 0 for h in self.handles),
            visible=all(bool(U.IsWindowVisible(h)) for h in self.handles),
            layers=len(self.handles),
        )
