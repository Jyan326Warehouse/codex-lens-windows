from fixtures import sample_home

sandbox, _test_tid = sample_home()
from PySide6.QtWidgets import QApplication, QWidget
from PySide6.QtCore import Qt, QPointF, QRectF, QPoint
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen
from neon import *
from engine import DATA
from native import composer
from widgets import Strip, theme
import ctypes as C

app = QApplication([])
theme(False)


def quota(n):
    return {"quota": {10080: (time.time() * 1000, 100 - n, int(time.time() + 200))}}


assert remaining(quota(0)) == 0 and remaining(quota(85)) == 85 and remaining({}) is None
assert remaining({"quota": {10080: (0, 5, 0)}}) is None
assert remaining({"quota": {10080: (0, 58, 900)}}, 901) is None
assert remaining({"quota": {300: (0, 98, 900), 10080: (0, 5, 900)}}, 800) == 95
assert luminous(15, 0, False) == luminous(15, 10, False) and luminous(15, 0.8) != luminous(15, 1.6)
stub = QWidget()
stub.resize(1080, 790)
stub.setAttribute(Qt.WA_DontShowOnScreen)
host = int(stub.winId())
U.GetWindowRgn.argtypes = [w.HWND, w.HANDLE]
G.PtInRegion.argtypes = [w.HANDLE, C.c_int, C.c_int]
gl = Frame()
for h in [147, 238, 405, 147]:
    y = 1505 - h
    line = f"-,Group,-1997,{y},1104,{h};-,Edit,-1979,{y + 21},1068,{h - 87};add,Button,-1985,1451,42,42;control,Button,-1943,1451,116,42;context,Image,-1259,1460,25,24;model,Button,-1229,1451,216,42;send,Button,-947,1451,42,42"
    assert composer(line, 1.5) == (-1997, y, 1104, h, 1.5)
    assert not composer(line.replace("-,Edit", "-,Other"), 1.5)
    rect = QRectF(14, 14, 1104, h)
    route = perimeter(rect, 33)
    assert abs(route.length() - (2 * (1104 + h - 132) + 66 * math.pi)) < 0.25
    for level in [100, 99, 95, 80, 60, 55, 51, 50, 45, 39, 20, 5, 1, 0, None]:
        gl.arrange(host, (70, 120, 1104, h, 1.5), quota(level) if level != None else {}, False)
        app.processEvents()
        stats = gl.status()
        if not level:
            assert not gl.handles and not stats
            continue
        assert (
            stats["transparent"]
            and stats["layers"] == 5
            and stats["remaining"] == stats["lit_percent"] == level
        )
        line = quota_arc(rect, 33, level)
        assert abs(line.length() / route.length() * 100 - level) < 0.015
        assert all(U.GetParent(hwnd) == host for hwnd in gl.handles)
        for hwnd in gl.handles:
            shape = G.CreateRoundRectRgn(0, 0, 1, 1, 1, 1)
            try:
                assert U.GetWindowRgn(hwnd, shape) > 0
                assert G.PtInRegion(shape, 566, h + 14)
                if level <= 95:
                    assert not G.PtInRegion(shape, 566, 14)
                if level == 100:
                    assert G.PtInRegion(shape, 566, 14)
                if hwnd == gl.handles[-1]:
                    # 500 equidistant probes, with one pixel of raster rounding tolerance.
                    hits = 0
                    for j in range(500):
                        pt = route.pointAtPercent(
                            route.percentAtLength(route.length() * (j + 0.5) / 500)
                        )
                        hits += any(
                            G.PtInRegion(shape, round(pt.x()) + a, round(pt.y()) + b)
                            for a, b in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1))
                        )
                    assert abs(hits / 5 - level) < 0.42, (hits / 5, level)
                for x1, y1 in [(500, h // 2), (47, h - 33), (887, h - 33), (1070, h - 33), (0, 0)]:
                    assert not G.PtInRegion(shape, x1 + 14, y1 + 14), (x1, y1, h)
            finally:
                G.DeleteObject(shape)
    print("OK: bounds, hue, hollow, click-through, controls for height", h)
gl.arrange(host, (70, 120, 1104, 147, 1.5), quota(100), False)
gl._change_length(80, True, False)
gl.slide.setCurrentTime(360)
assert abs(gl.displayed - 90) < 0.05, gl.displayed
gl.slide.setCurrentTime(720)
assert gl.displayed == 80, gl.displayed
gl.stop()
assert not gl.handles
print("Verified animated change 100 -> 90 -> 80 and all rounded path lengths")


class Fake:
    def open(*_):
        pass


strip = Strip(Fake())
strip.resize(250, 26)
strip.mode = 3
strip.session = {"window": 475000, "latest": {"i": 244900}}
strip.speed = 51.8


# Offline samples only. No user messages or screenshots in fixtures.
def example(n):
    width = 740
    height = 98
    ox = 14
    im = QImage(1152, 189, QImage.Format_RGB32)
    im.setDevicePixelRatio(1.5)
    im.fill(QColor("#202020"))
    p = QPainter(im)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    rect = QRectF(ox, ox, width, height)
    p.setBrush(QColor("#363636"))
    p.drawRoundedRect(rect, RADIUS, RADIUS)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor("#484848"), 1))
    p.drawRoundedRect(rect, RADIUS, RADIUS)
    arc = quota_arc(rect, RADIUS, n)
    for (a, b, _), v in zip(BANDS, luminous(n, 0.65)):
        path = band_path(arc, a + b)
        p.setOpacity(v / 255)
        p.fillPath(path, gradient(width, n))
    p.setOpacity(1)
    p.setPen(QColor("#ababab"))
    f = QFont("Microsoft YaHei UI")
    f.setPixelSize(16)
    p.setFont(f)
    p.drawText(QPointF(ox + 18, ox + 31), "输入消息")
    f.setPixelSize(15)
    p.setFont(f)
    p.setPen(QColor("#f1f1f1"))
    p.drawText(QPointF(ox + 16, ox + 81), "＋     默认权限  ﹀")
    p.drawText(QPointF(ox + 528, ox + 81), "示例模型  ﹀")
    strip.q = [("周", n, "", "")]
    strip.render(p, QPoint(ox + 212, ox + 63))
    p.setBrush(QColor("#eee"))
    p.setPen(Qt.NoPen)
    p.drawEllipse(QPointF(ox + 715, ox + 76), 14, 14)
    p.setPen(QPen(QColor("#333"), 1.8))
    p.drawLine(ox + 715, ox + 70, ox + 715, ox + 82)
    p.drawLine(ox + 710, ox + 75, ox + 715, ox + 70)
    p.drawLine(ox + 715, ox + 70, ox + 720, ox + 75)
    p.end()
    return im


out = QImage(1152, 189 * 3, QImage.Format_RGB32)
p = QPainter(out)
for i, v in enumerate((80, 50, 15)):
    im = example(v)
    im.setDevicePixelRatio(1)
    p.drawImage(0, i * 189, im)
p.end()
if "--preview" in __import__("sys").argv:
    preview = __import__("pathlib").Path(__file__).resolve().parent / "docs" / "quota-progress.png"
    preview.parent.mkdir(exist_ok=True)
    if not out.save(str(preview)):
        raise OSError("Unable to write demo")
print("all OK")
