"""Read-only host geometry. All positions on the wire are physical pixels."""

import os, ctypes as C, subprocess, time, threading
from ctypes import wintypes as W
from pathlib import Path
from engine import ROOT
from PySide6.QtCore import QThread, Signal

U = C.windll.user32
K = C.windll.kernel32
K.OpenProcess.restype = W.HANDLE
K.CloseHandle.argtypes = [W.HANDLE]
K.QueryFullProcessImageNameW.argtypes = [W.HANDLE, W.DWORD, W.LPWSTR, C.POINTER(W.DWORD)]
U.GetForegroundWindow.restype = W.HWND


def owner(h):
    v = W.DWORD()
    U.GetWindowThreadProcessId(h, C.byref(v))
    return v.value


def exe(pid):
    ph = K.OpenProcess(0x1000, False, pid)
    if not ph:
        return ""
    try:
        buf = C.create_unicode_buffer(3000)
        n = W.DWORD(len(buf))
        return buf.value.lower() if K.QueryFullProcessImageNameW(ph, 0, buf, C.byref(n)) else ""
    finally:
        K.CloseHandle(ph)


def bounds(h):
    r = W.RECT()
    if U.GetWindowRect(h, C.byref(r)):
        return r.left, r.top, r.right, r.bottom


def locate(previous=0):
    fg = U.GetForegroundWindow()
    if previous and U.IsWindow(previous) and previous == fg:
        return previous
    out = []
    known = {}

    @C.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
    def walk(h, _):
        if not U.IsWindowVisible(h):
            return True
        b = bounds(h)
        if not b or b[2] - b[0] < 380 or b[3] - b[1] < 280:
            return True
        pid = owner(h)
        if pid not in known:
            known[pid] = exe(pid)
        p = known[pid]
        if p.endswith(("\\chatgpt.exe", "\\codex.exe")) and (
            "openai.codex" in p or "\\codex\\" in p
        ):
            out.append(
                ((h == fg, not U.IsIconic(h), h == previous, (b[2] - b[0]) * (b[3] - b[1])), h)
            )
        return True

    U.EnumWindows(walk, 0)
    return max(out)[1] if out else 0


def anchor(line, scale=1):
    controls = []
    for entry in line.strip().split(";"):
        if entry.count(",") != 5:
            continue
        tag, typ, *coords = entry.split(",")
        x, y, w, h = map(int, coords)
        if tag != "-" and 0 < h <= scale * 58 and w > 0:
            controls.append((x, x + w, y + h // 2, tag))
    for item in sorted(controls, key=lambda r: r[2], reverse=True):
        if item[3] not in ("context", "model"):
            continue
        middle = item[2]
        row = sorted({r for r in controls if abs(middle - r[2]) < 10 * scale})
        if len(row) < 3:
            continue
        slots = []
        for a, b in zip(row, row[1:]):
            gap = (b[0] - a[1]) / scale
            if gap < 65:
                continue
            weight = 2 if a[3] == "model" or b[3] in ("context", "model") else 1
            slots.append((weight, gap, a[1], b[0]))
        if not slots:
            continue
        _, g, left, right = max(slots)
        from barstyle import sizes

        size = next(((w, n) for w, n in sizes() if w + 14 <= g), None)
        if not size:
            continue
        width, mode = size
        return (
            int((left + right - width * scale) / 2),
            round(middle - 13 * scale),
            width,
            mode,
            round(scale, 3),
            left,
            right,
        )


def composer(line, scale):
    """Only accept the smallest card containing both editor and toolbar."""
    groups, edits, actions = [], [], []
    for entry in line.strip().split(";"):
        if entry.count(",") != 5:
            continue
        tag, typ, *coords = entry.split(",")
        x, y, w, h = map(int, coords)
        if w <= 0 or h <= 0:
            continue
        if typ == "Group" and w >= 245 * scale and 52 * scale <= h <= 535 * scale:
            groups.append((x, y, w, h))
        if typ == "Edit":
            edits.append((x, y, w, h))
        if tag in ("model", "context", "mic", "send", "add"):
            actions.append((x + w / 2, y + h / 2, tag))
    for x, y, w, h in sorted(groups, key=lambda b: b[2] * b[3]):
        if not any(
            x - 3 <= a and a + c <= x + w + 3 and c > w * 0.45 and b >= y - 3 and b + d <= y + h + 3
            for a, b, c, d in edits
        ):
            continue
        tags = {tag for a, b, tag in actions if x < a < x + w and y + h - 50 * scale < b < y + h}
        if tags.intersection(("context", "model")) and len(tags) >= 2:
            return x, y, w, h, scale
    return None


class Locator(QThread):
    report = Signal(object)

    def __init__(self):
        super().__init__()
        self.proc = None

    def end(self):
        self.requestInterruption()
        if self.proc:
            try:
                self.proc.terminate()
            except OSError:
                pass

    def run(self):
        h = 0
        last = None
        when = 0
        box = None
        card = None
        found = 0
        try:
            while not self.isInterruptionRequested():
                try:
                    old = h
                    h = locate(h)
                    if h != old or bounds(h) != box:
                        last = None
                        card = None
                    box = bounds(h)
                    if h and not U.IsIconic(h) and U.GetForegroundWindow() == h:
                        if self.proc is None or self.proc.poll() != None:
                            self.proc = subprocess.Popen(
                                [str(ROOT / "Dock.exe")],
                                stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE,
                                text=True,
                                creationflags=subprocess.CREATE_NO_WINDOW,
                            )
                        p = self.proc
                        p.stdin.write(str(h) + "\n")
                        p.stdin.flush()
                        limit = threading.Timer(4, p.kill)
                        limit.daemon = True
                        limit.start()
                        try:
                            row = p.stdout.readline()
                        finally:
                            limit.cancel()
                        scale = U.GetDpiForWindow(h) / 96
                        result = anchor(row, scale)
                        frame = composer(row, scale)
                        if frame:
                            card = frame
                            found = time.monotonic()
                        elif time.monotonic() - found > 1.25:
                            card = None
                        if result:
                            last = result
                            when = time.monotonic()
                        elif time.monotonic() - when > 4:
                            last = None
                    self.report.emit((h, owner(h) if h else 0, last, box, card))
                except (OSError, ValueError, AttributeError):
                    pass
                self.msleep(360 if h and U.GetForegroundWindow() == h else 850)
        finally:
            self.end()
