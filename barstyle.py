"""Match the Codex composer, independently of the dashboard palette."""

from functools import lru_cache
from pathlib import Path
import os, re, winreg
from PySide6.QtGui import QPainter, QColor, QFont, QPen, QFontMetricsF
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtWidgets import QApplication
from engine import HOME


@lru_cache(maxsize=2)
def _style(version):
    path = HOME / "config.toml"
    try:
        cfg = path.read_text(encoding="utf-8-sig")
    except OSError:
        cfg = ""
    size = re.search(r"(?m)^\s*sansFontSize\s*=\s*(\d+(?:\.\d+)?)", cfg)
    appearance = re.search(r'(?m)^\s*appearanceTheme\s*=\s*"(light|dark|system)"', cfg)
    light = appearance and appearance[1] == "light"
    if not appearance or appearance[1] == "system":
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            ) as k:
                light = bool(winreg.QueryValueEx(k, "AppsUseLightTheme")[0])
        except OSError:
            light = False
    size = max(11, min(22, round(float(size[1]) * 15 / 16))) if size else 15
    return size, bool(light)


def style():
    try:
        return _style((HOME / "config.toml").stat().st_mtime_ns)
    except OSError:
        return _style(0)


def sizes():
    size, _ = style()
    return [
        (round(width * size / 15), mode) for width, mode in ((250, 3), (182, 2), (108, 1), (48, 0))
    ]


def groups(width, mode):
    if mode == 3:
        a = round(width * 0.324)
        b = round(width * 0.712)
        return [(0, 0, a), (1, a, b - a), (2, b, width - b)]
    if mode == 2:
        a = round(width * 0.45)
        return [(0, 0, a), (1, a, width - a)]
    return [(mode, 0, width)]


def part(width, mode, x):
    for index, left, span in groups(width, mode):
        if x < left + span:
            return index
    return groups(width, mode)[-1][0]


def draw(widget, percent, speed, quota):
    size, light = style()
    ink = QColor("#191919" if light else "#ffffff")
    soft = QColor("#636363" if light else "#bdbdbd")
    track = QColor("#bbbbbb" if light else "#757575")
    p = QPainter(widget)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
    # Same neutral surface as the desktop client's composer.
    p.fillRect(widget.rect(), QColor("#f7f7f7" if light else "#363636"))

    # The model selector aligns numerals to a text baseline, not the cap centre.
    def font(sz, zh=False):
        f = QFont("Microsoft YaHei UI" if zh else "Segoe UI Variable Text")
        if not zh:
            f.setFamilies(["Segoe UI Variable Text", "Segoe UI", "Microsoft YaHei UI"])
        f.setPixelSize(sz)
        f.setWeight(QFont.Normal if zh else QFont.Medium)
        f.setHintingPreference(QFont.PreferNoHinting)
        return f

    for key, left, span in groups(widget.width(), widget.mode):
        if widget.hover == key:
            p.setPen(Qt.NoPen)
            bg = QColor(ink)
            bg.setAlpha(23 if not light else 17)
            p.setBrush(bg)
            p.drawRoundedRect(QRectF(left + 1, 0, span - 2, 26), 6, 6)
        if widget.mode == 0:
            tokens = [("Lens", ink, False)]
        elif key == 0:
            tokens = [("—" if percent is None else f"{percent:.1f}%", ink, False)]
        elif key == 1:
            tokens = [(speed, ink, False), (" tok/s", soft, False)]
        elif quota:
            tokens = [
                ("周 " if quota[-1][0] == "周" else "余 ", soft, True),
                (str(round(quota[-1][1])) + "%", ink, False),
            ]
        else:
            tokens = [("用量", soft, True)]
        ring = key == 0 and widget.mode >= 2
        fs = size
        diam = min(15, round(fs * 0.82))
        gap = diam + 6 if ring else 0
        while True:
            runs = [(txt, c, font(fs - int(zh), zh)) for txt, c, zh in tokens]
            total = sum(QFontMetricsF(f).horizontalAdvance(txt) for txt, _, f in runs) + gap
            if total <= span - 6 or fs <= 10:
                break
            fs -= 1
        x = left + (span - total) / 2
        fm = QFontMetricsF(font(fs))
        baseline = 14 + fm.capHeight() / 2
        if ring:
            r = QRectF(x, 13 - diam / 2, diam, diam)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(track, 1.55))
            p.drawEllipse(r)
            if percent is not None:
                p.setPen(QPen(soft, 1.55, Qt.SolidLine, Qt.RoundCap))
                p.drawArc(r, 90 * 16, -round(min(100, percent) * 57.6))
            x += gap
        for txt, col, f in runs:
            p.setPen(ink if key == widget.hover else col)
            p.setFont(f)
            p.drawText(QPointF(x, baseline), txt)
            x += QFontMetricsF(f).horizontalAdvance(txt)
    p.end()
