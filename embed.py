"""A native child of the desktop client, drawn in our own process. No app patching."""

import ctypes as c, os
from ctypes import wintypes as w
from native import U, owner, bounds
from PySide6.QtCore import QTimer, QPoint, QRect, Qt, QSize
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage, QPainter, QRegion, QCursor
from widgets import log_error

G = c.windll.gdi32
WPROC = c.WINFUNCTYPE(c.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)


class WNDCLASS(c.Structure):
    _fields_ = [
        ("style", w.UINT),
        ("proc", WPROC),
        ("extra", c.c_int),
        ("windowExtra", c.c_int),
        ("instance", w.HANDLE),
        ("icon", w.HANDLE),
        ("cursor", w.HANDLE),
        ("brush", w.HANDLE),
        ("menu", w.LPCWSTR),
        ("name", w.LPCWSTR),
    ]


class Paint(c.Structure):
    _fields_ = [
        ("dc", w.HDC),
        ("erase", w.BOOL),
        ("r", w.RECT),
        ("restore", w.BOOL),
        ("update", w.BOOL),
        ("reserved", c.c_byte * 32),
    ]


class Bitmap(c.Structure):
    _fields_ = [
        ("size", w.DWORD),
        ("width", w.LONG),
        ("height", w.LONG),
        ("planes", w.WORD),
        ("bits", w.WORD),
        ("comp", w.DWORD),
        ("n", w.DWORD),
        ("resx", w.LONG),
        ("resy", w.LONG),
        ("used", w.DWORD),
        ("imp", w.DWORD),
    ]


K = c.windll.kernel32
K.GetModuleHandleW.restype = w.HANDLE
U.DefWindowProcW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
U.DefWindowProcW.restype = c.c_ssize_t
U.CreateWindowExW.restype = w.HWND
U.CreateWindowExW.argtypes = [
    w.DWORD,
    w.LPCWSTR,
    w.LPCWSTR,
    w.DWORD,
    c.c_int,
    c.c_int,
    c.c_int,
    c.c_int,
    w.HWND,
    w.HMENU,
    w.HINSTANCE,
    c.c_void_p,
]
U.LoadCursorW.restype = w.HANDLE
U.LoadCursorW.argtypes = [w.HANDLE, c.c_void_p]
U.BeginPaint.argtypes = [w.HWND, c.POINTER(Paint)]
U.BeginPaint.restype = w.HDC
U.EndPaint.argtypes = [w.HWND, c.POINTER(Paint)]
U.GetParent.restype = w.HWND
G.CreateRoundRectRgn.restype = w.HANDLE
U.SetWindowRgn.argtypes = [w.HWND, w.HANDLE, w.BOOL]
G.SetDIBitsToDevice.argtypes = [
    w.HDC,
    c.c_int,
    c.c_int,
    w.DWORD,
    w.DWORD,
    c.c_int,
    c.c_int,
    w.UINT,
    w.UINT,
    c.c_void_p,
    c.POINTER(Bitmap),
    w.UINT,
]
U.WindowFromPoint.argtypes = [w.POINT]
U.WindowFromPoint.restype = w.HWND


class Embed:
    def __init__(self, ctl):
        self.ctl = ctl
        self.w = 0
        self.dims = None
        self.pixels = None
        self.active = -1
        self.trigger = 0
        self.proc = WPROC(self.message)
        self.mod = K.GetModuleHandleW(None)
        self.cls = "CodexLensEmbeddedControls" + str(os.getpid())
        self.wc = WNDCLASS(
            3, self.proc, 0, 0, self.mod, None, U.LoadCursorW(None, 32649), None, None, self.cls
        )
        if not U.RegisterClassW(c.byref(self.wc)):
            raise OSError("RegisterClass failed")
        self.last = None
        self.pinned = False

    def message(self, h, m, wp, lp):
        try:
            if m == 0x14:
                return 1
            if m == 0x21:
                return 3  # MA_NOACTIVATE
            if m == 0x0F:
                p = Paint()
                dc = U.BeginPaint(h, c.byref(p))
                try:
                    if self.pixels:
                        pixels, bm, bx, by = self.pixels
                        G.SetDIBitsToDevice(dc, 0, 0, bx, by, 0, 0, 0, by, pixels, c.byref(bm), 0)
                finally:
                    U.EndPaint(h, c.byref(p))
                return 0
            if m in (0x201, 0x202, 0x204, 0x205):
                if m in (0x202, 0x205) and self.dims:
                    seg = self.ctl.strip.part((lp & 65535) / self.dims[4])
                    QTimer.singleShot(0, lambda k=seg, menu=m == 0x205: self.clicked(k, menu))
                return 0
            if m == 0x82 and h == self.w:
                self.w = 0
                self.dims = None
        except Exception:
            log_error()
        return U.DefWindowProcW(h, m, wp, lp)

    def clicked(self, idx, menu):
        self.ctl.strip.peek.hide()
        if menu:
            self.ctl.menu.popup(QCursor.pos())
        else:
            self.ctl.open(idx, True)

    def draw(self):
        if not self.dims or not self.w:
            return
        x, y, width, mode, scale, *_ = self.dims
        st = self.ctl.strip
        st.mode = mode
        st.hover = self.active
        st.resize(width, 26)
        bx, by = round(width * scale), round(26 * scale)
        base = QImage(bx, by, QImage.Format_RGB32)
        base.setDevicePixelRatio(scale)
        pa = QPainter(base)
        st.render(pa, QPoint(0, 0))
        pa.end()
        self.pixels = (
            bytes(base.constBits()),
            Bitmap(40, bx, -by, 1, 32, 0, 0, 0, 0, 0, 0),
            bx,
            by,
        )
        U.InvalidateRect(self.w, None, False)

    def stop(self):
        if self.w and U.IsWindow(self.w) and owner(self.w) == os.getpid():
            U.DestroyWindow(self.w)
        self.w = 0
        self.dims = None
        self.last = None
        self.active = -1
        self.ctl.strip.peek.hide()

    def arrange(self, parent, geometry):
        if self.w and (not U.IsWindow(self.w) or U.GetParent(self.w) != parent):
            self.stop()
        x, y, width, mode, scale, *_ = geometry
        pt = w.POINT(x, y)
        if not U.ScreenToClient(parent, c.byref(pt)):
            return
        bw = round(width * scale)
        bh = round(26 * scale)
        if not self.w:
            self.w = U.CreateWindowExW(
                0x08080004,
                self.cls,
                "Codex Lens",
                0x44000000,
                pt.x,
                pt.y,
                bw,
                bh,
                parent,
                None,
                self.mod,
                None,
            )
            if not self.w:
                return
            self.layer = bool(U.SetLayeredWindowAttributes(self.w, 0, 255, 2))
        if self.dims != geometry or self.last != (pt.x, pt.y):
            self.dims = geometry
            self.last = (pt.x, pt.y)
            U.SetWindowPos(self.w, 0, pt.x, pt.y, bw, bh, 0x50)
            self.draw()
        if not U.IsWindowVisible(self.w) and not U.IsIconic(parent):
            U.ShowWindow(self.w, 4)

    def hover(self):
        st = self.ctl.strip
        pt = w.POINT()
        U.GetCursorPos(c.byref(pt))
        if not self.w or not self.dims:
            return
        x, y, width, mode, scale, *_ = self.dims
        sel = st.part((pt.x - x) / scale) if U.WindowFromPoint(pt) == self.w else -1
        if sel != self.active:
            self.active = sel
            self.draw()
            if sel != -1:
                st.dismiss.stop()
                self.ctl.hintDelay.start()
            else:
                self.ctl.hintDelay.stop()
                st.dismiss.start()

    def showHint(self):
        from widgets import prefs

        if not self.w or self.active < 0 or not prefs.get("hover", True):
            return
        st = self.ctl.strip
        m = st.peek
        m.feed(st.session, st.rows, st.q, st.source)
        sc = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        r = sc.availableGeometry()
        x, y, width, mode, scale, *_ = self.dims
        anchor = QCursor.pos()
        m.move(
            max(r.left(), min(anchor.x() - m.width() // 2, r.right() - m.width())),
            max(r.top(), anchor.y() - m.height() - 25),
        )
        m.show()

    def status(self):
        if not self.w:
            return {}
        b = bounds(self.w)
        p = U.GetParent(self.w)
        if not b or not self.dims:
            return {}
        x, y, width, mode, scale, l, r = self.dims
        point = w.POINT((b[0] + b[2]) // 2, (b[1] + b[3]) // 2)
        return dict(
            child=self.w,
            parent=p,
            rect=b,
            empty=[l, r],
            fits=l <= b[0] and b[2] <= r,
            visible=bool(U.IsWindowVisible(self.w)),
            hit=U.WindowFromPoint(point) == self.w,
            layer=self.layer,
            childStyle=bool(U.GetWindowLongW(self.w, -16) & 0x40000000),
        )
