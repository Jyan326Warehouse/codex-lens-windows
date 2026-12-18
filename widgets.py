from PySide6.QtWidgets import *
from PySide6.QtCore import *
from PySide6.QtGui import *
import sys, os, time, datetime as dt, json, math, csv, collections, subprocess, traceback
from engine import DATA, ROOT, Index, summarize
from native import U, owner, bounds, Locator
from pathlib import Path

DATA.mkdir(exist_ok=True, parents=True)
SET = DATA / "preferences.json"
try:
    prefs = json.loads(SET.read_text(encoding="utf8"))
except Exception:
    prefs = {}


def save():
    p = SET.with_suffix(".tmp")
    p.write_text(json.dumps(prefs, ensure_ascii=False, indent=2), encoding="utf8")
    p.replace(SET)


def log_error():
    with (DATA / "error.log").open("a", encoding="utf8") as f:
        f.write(time.ctime() + " " + traceback.format_exc()[-960:] + "\n")


def num(n):
    if n is None:
        return "—"
    for limit, name in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if n >= limit:
            return ("%.2f" % (n / limit)).rstrip("0").rstrip(".") + name
    return f"{int(n):,}"


def pct(f):
    return "—" if f is None else f"{f:.1f}%"


def rate(f):
    return "—" if not f else f"{f:.1f}"


def duration(n):
    if n is None:
        return "—"
    if n < 60000:
        return f"{n / 1000:.1f} 秒"
    return f"{int(n // 60000)} 分 {int(n // 1000) % 60} 秒"


def usd(v):
    return "—" if v is None else "$" + (f"{v:.4f}" if v < 0.1 else f"{v:,.2f}")


def at(ts, fmt="%H:%M:%S"):
    return dt.datetime.fromtimestamp(ts / 1000).strftime(fmt) if ts else "—"


def quota(data):
    out = []
    for span, (t, used, reset) in sorted(data.get("quota", {}).items()):
        if reset and reset <= time.time():
            continue
        k = {10080: "周", 300: "5 小时"}.get(span, f"{span // 60} 小时")
        out.append((k, 100 - used, at((reset or 0) * 1000, "%m-%d %H:%M"), at(t, "%m-%d %H:%M")))
    return out


def context(s):
    return (
        100 * s["latest"]["i"] / s["window"]
        if s and s.get("window") and not s.get("pending")
        else None
    )


def samples(rows):
    a = [r for r in rows if r["speed"] and r["speed"] > 0][-24:]
    return (
        a,
        (1000 * sum(r["o"] for r in a) / sum(r["ms"] for r in a) if a else None),
        max((r["speed"] for r in a), default=None),
    )


def btn(label, action, kind="normal"):
    w = QPushButton(label)
    w.setObjectName(kind)
    w.setCursor(Qt.PointingHandCursor)
    w.clicked.connect(lambda _=False: action())
    return w


def lab(text="", kind=""):
    w = QLabel(text)
    w.setTextFormat(Qt.PlainText)
    w.setObjectName(kind)
    return w


def box(parent=None, vertical=False, pad=0, gap=9):
    b = QVBoxLayout(parent) if vertical else QHBoxLayout(parent)
    b.setContentsMargins(pad, pad, pad, pad)
    b.setSpacing(gap)
    return b


def pane(pad=15):
    f = QFrame()
    f.setObjectName("card")
    return f, box(f, True, pad)


def addrow(b, *items):
    h = box()
    for x in items:
        if x is None:
            h.addStretch()
        elif isinstance(x, int):
            h.addSpacing(x)
        elif isinstance(x, QLayout):
            h.addLayout(x)
        else:
            h.addWidget(x)
    b.addLayout(h)
    return h


def paint_icon():
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#14273a"))
    p.drawRoundedRect(1, 1, 62, 62, 17, 17)
    p.setPen(QPen(QColor("#51e3b7"), 6, Qt.SolidLine, Qt.RoundCap))
    p.drawArc(QRect(12, 12, 40, 40), 22 * 16, 280 * 16)
    p.setPen(QPen(QColor("#c0a8ff"), 5, Qt.SolidLine, Qt.RoundCap))
    p.drawLine(32, 32, 48, 23)
    p.drawPoint(32, 32)
    p.end()
    return QIcon(pm)


def theme(light=False):
    global fg, shade, green, purple, muted, edge, card
    shade, card, edge, fg, muted, green, purple, active = (
        ("#f4f6fa", "#ffffff", "#dee3ed", "#172237", "#53627b", "#04785e", "#7250be", "#e2f2ed")
        if light
        else (
            "#131720",
            "#1c2230",
            "#30394b",
            "#edf1fb",
            "#a5b2c9",
            "#60dabb",
            "#bfacff",
            "#1e3939",
        )
    )
    QApplication.instance().setStyleSheet(f"""
    QWidget {{color:{fg};font: 13px "Microsoft YaHei UI";}}
    QMainWindow,QWidget#root,QStackedWidget,QWidget#page,QScrollArea {{background:{shade};border:0;}}
    QFrame#card,QFrame#sidebar,QFrame#popup {{background:{card};border:1px solid {edge};border-radius:12px}}
    QFrame#sidebar {{ border-radius:0; border-left:0; border-top:0;border-bottom:0; }}
    QLabel {{background:transparent;border:0;}}
    QLabel#title {{font-size:19px;font-weight:650;}}
    QLabel#brand {{font-size:17px;font-weight:650;}}
    QLabel#kpi {{font: bold 21px "Segoe UI";}}
    QLabel#hint {{color:{muted};font-size:12px}}
    QLabel#lead {{font-size:14px;font-weight:600}}
    QLabel#mint {{color:{green};font-size:13px;font-weight:600;}}
    QLabel#violet {{color:{purple};font-size:13px;font-weight:600;}}
    QPushButton,QComboBox,QLineEdit {{background:{card};border:1px solid {edge};border-radius:7px;min-height:28px;padding:2px 9px;}}
    QPushButton:hover,QComboBox:hover,QLineEdit:focus {{border-color:{green};color:{green};}}
    QPushButton#primary {{background:{green};color:{"#fff" if light else "#10251f"};font-weight:600;border:none;padding:3px 13px;}}
    QPushButton#nav {{border:0;text-align:left;padding:6px 11px;color:{muted};font-weight:550;}}
    QPushButton#nav:checked,QPushButton#nav:hover {{color:{green};background:{active};}}
    QToolTip,QMenu,QComboBox QAbstractItemView {{color:{fg};background:{card};border:1px solid {edge};padding:5px;selection-background-color:{active};}}
    QMenu::item {{padding:7px 18px}} QMenu::item:selected{{background:{active};color:{green}}}
    QCheckBox {{spacing:8px;min-height:26px;}}
    QTableWidget {{background:{card};gridline-color:{edge};border:1px solid {edge};border-radius:10px;selection-background-color:{active};selection-color:{green};outline:0}}
    QTableWidget::item {{padding:4px 7px;border-bottom:1px solid {edge};}}
    QHeaderView::section {{background:{card};color:{muted};border:0;border-bottom:1px solid {edge};padding:8px;font-weight:600;}}
    QScrollBar:vertical {{background:{card};width:9px;}}QScrollBar:horizontal {{background:{card};height:9px;}}
    QScrollBar::handle {{border-radius:4px;background:{muted};min-height:18px;min-width:18px;}}
    QScrollBar::add-line,QScrollBar::sub-line {{width:0;height:0}}
    """)


class Plot(QWidget):
    def __init__(self, small=False):
        super().__init__()
        self.rows = []
        self.small = small
        self.setMinimumHeight(62 if small else 103)
        self.setMouseTracking(True)

    def updateRows(self, a):
        self.rows = a
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        h = self.height()
        if not self.rows:
            p.setPen(QColor(muted))
            p.drawText(self.rect(), Qt.AlignCenter, "等待完整的测速样本")
            return
        peak = max(1, math.ceil(max(x["speed"] for x in self.rows) / 10) * 10)
        pad = 6 if self.small else 44
        tw = w - 2 * pad
        th = h - 16
        p.setFont(QFont("Segoe UI", 8))
        for frac in (0, 0.5, 1):
            y = int(8 + th * frac)
            p.setPen(QPen(QColor(edge), 1, Qt.DashLine))
            p.drawLine(pad, y, w - pad, y)
            if not self.small:
                p.setPen(QColor(purple))
                p.drawText(2, y + 4, f"{peak * (1 - frac):g}")
                p.setPen(QColor(green))
                p.drawText(w - pad + 5, y + 4, f"{100 * (1 - frac):g}%")
        for key, color, limit in [("speed", purple, peak), ("cache", green, 100)]:
            pts = [
                QPointF(
                    pad + i * tw / max(1, len(self.rows) - 1), 8 + th * (1 - (r[key] or 0) / limit)
                )
                for i, r in enumerate(self.rows)
            ]
            if key == "speed":
                g = QLinearGradient(0, 0, 0, h)
                c = QColor(color)
                c.setAlpha(44)
                g.setColorAt(0, c)
                c.setAlpha(0)
                g.setColorAt(1, c)
                p.setBrush(g)
                p.setPen(Qt.NoPen)
                p.drawPolygon(QPolygonF(pts + [QPointF(pts[-1].x(), h), QPointF(pad, h)]))
            p.setPen(QPen(QColor(color), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(Qt.NoBrush)
            p.drawPolyline(QPolygonF(pts))
            p.setBrush(QColor(color))
            p.drawEllipse(pts[-1], 2.4, 2.4)

    def mouseMoveEvent(self, e):
        if not self.rows:
            return
        pad = 6 if self.small else 44
        i = max(
            0,
            min(
                len(self.rows) - 1,
                round(
                    (e.position().x() - pad) / max(1, self.width() - 2 * pad) * (len(self.rows) - 1)
                ),
            ),
        )
        r = self.rows[i]
        QToolTip.showText(
            e.globalPosition().toPoint(),
            f"{at(r['ts'])}    {rate(r['speed'])} tok/s    缓存 {pct(r['cache'])}",
            self,
        )


class Blocks(QWidget):
    def __init__(self):
        super().__init__()
        self.data = []
        self.setFixedHeight(9)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 4, 4)
        p.setClipPath(path)
        p.fillRect(self.rect(), QColor(edge))
        x = 0.0
        for ratio, c in self.data:
            w = self.width() * ratio
            p.fillRect(QRectF(x, 0, w, 9), QColor(c))
            x += w


class Reader(QThread):
    ready = Signal(object)
    error = Signal(str)

    def __init__(self):
        super().__init__()
        self.host = 0
        self.pick = ""

    def run(self):
        ix = Index()
        old = None
        while not self.isInterruptionRequested():
            try:
                snap = ix.step(self.host, self.pick)
                key = snap["seq"], snap["target"], snap["auto"], snap["mode"], snap["pending"]
                if key != old:
                    self.ready.emit(snap)
                    old = key
                self.msleep(12 if snap["pending"] else 890)
            except Exception as e:
                log_error()
                self.error.emit(type(e).__name__)
                self.msleep(2200)


def single(callback, ms):
    t = QTimer()
    t.timeout.connect(callback)
    t.setSingleShot(True)
    t.setInterval(ms)
    return t


class Peek(QFrame):
    def __init__(self, ctl):
        super().__init__(
            None,
            Qt.Tool
            | Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)
        inner = QFrame()
        inner.setObjectName("popup")
        box(self).addWidget(inner)
        self.setFixedWidth(352)
        b = box(inner, True, 16, 8)
        self.ctl = ctl
        self.title = lab("当前会话", "lead")
        self.badge = lab("", "mint")
        addrow(b, self.title, None, self.badge)
        self.fields = []
        for k in ["上下文", "会话累计", "本轮用量", "可读记录 API 估价", "最近均速 / 峰值"]:
            w = lab()
            self.fields.append(w)
            addrow(b, lab(k, "hint"), None, w)
        self.plot = Plot(True)
        b.addWidget(self.plot)
        self.rate = lab("", "violet")
        self.hit = lab("", "mint")
        addrow(b, self.rate, None, self.hit)
        self.info = lab("", "hint")
        b.addWidget(self.info)
        self.more = lab("", "hint")
        b.addWidget(self.more)
        addrow(
            b,
            btn("请求明细", lambda: ctl.open(1, True)),
            btn("工具与协作", lambda: ctl.open(3, True)),
            btn("查看统计", lambda: ctl.open(0, True), "primary"),
        )

    def feed(self, s, rows, q, mode):
        a, avg, peak = samples(rows)
        u = s.get("latest", {})
        t = s.get("turn", {})
        self.title.setText(s.get("model", "Codex Lens")[:25])
        self.badge.setText(
            mode if mode != "跟随窗口" else ("生成中" if t.get("active") else "会话统计")
        )
        z = summarize(rows)
        for k, v in zip(
            self.fields,
            [
                f"{num(u.get('i'))} / {num(s.get('window'))}   {pct(context(s))}",
                num(s.get("total")),
                f"{num(t.get('usage'))}   ·   {t.get('req', 0)} 次请求",
                ("≥ " if z["partial"] else "≈ ") + usd(z["money"]),
                f"{rate(avg)} / {rate(peak)} tok/s",
            ],
        ):
            k.setText(v)
        self.plot.updateRows(a)
        self.rate.setText("速度  " + rate(a[-1]["speed"] if a else None) + " tok/s")
        self.hit.setText("缓存  " + pct(u.get("cache")))
        self.info.setText(
            "首 token  " + duration(s.get("ttft")) + "      工具  " + duration(t.get("tool_ms"))
        )
        self.more.setText("    ".join(k + "额度剩余 " + pct(v) for k, v, *_ in q) or "暂无额度记录")
        self.adjustSize()

    def leaveEvent(self, e):
        self.ctl.strip.dismiss.start()

    def enterEvent(self, e):
        self.ctl.strip.dismiss.stop()


class Strip(QWidget):
    def __init__(self, ctl):
        super().__init__(
            None,
            Qt.Tool
            | Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.WindowDoesNotAcceptFocus,
        )
        self.ctl = ctl
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWindowTitle("Codex Lens • 输入框状态")
        self.setCursor(Qt.PointingHandCursor)
        self.mode = 3
        self.hover = -1
        self.setMouseTracking(True)
        self.peek = Peek(ctl)
        self.delay = single(self.hint, 260)
        self.dismiss = single(self.closehint, 255)
        self.session = {}
        self.rows = []
        self.q = []
        self.source = "等待数据"
        self.speed = None

    def feed(self, d):
        tid = d.get("auto") or (d.get("target") if d.get("mode") == "最近活跃" else None)
        self.session = d.get("sessions", {}).get(tid, {})
        self.rows = [r for r in d.get("all", []) if r["id"] == tid]
        self.source = "跟随窗口" if d.get("auto") else "最近活跃"
        self.q = quota(d)
        self.speed = next((r["speed"] for r in reversed(self.rows) if r["speed"]), None)
        self.update()
        if self.peek.isVisible():
            self.peek.feed(self.session, self.rows, self.q, self.source)

    def hint(self):
        if not self.isVisible() or not self.underMouse() or not prefs.get("hover", True):
            return
        m = self.peek
        m.feed(self.session, self.rows, self.q, self.source)
        r = self.screen().availableGeometry()
        m.move(
            max(r.left(), min(self.x() + (self.width() - m.width()) // 2, r.right() - m.width())),
            max(r.top(), self.y() - m.height() - 5),
        )
        m.show()

    def closehint(self):
        if not self.peek.underMouse() and not self.underMouse():
            self.peek.hide()

    def enterEvent(self, e):
        self.hover = self.part(e.position().x())
        self.delay.start()
        self.dismiss.stop()
        self.update()

    def leaveEvent(self, e):
        self.delay.stop()
        self.dismiss.start()
        self.hover = -1
        self.update()

    def hideEvent(self, e):
        self.peek.hide()
        self.delay.stop()

    def part(self, x):
        from barstyle import part

        return part(self.width(), self.mode, x)

    def mouseMoveEvent(self, e):
        self.hover = self.part(e.position().x())
        self.update()

    def mouseReleaseEvent(self, e):
        self.peek.hide()
        self.delay.stop()
        if e.button() == Qt.RightButton:
            self.ctl.menu.popup(e.globalPosition().toPoint())
            return
        if e.button() == Qt.LeftButton:
            self.ctl.open(self.part(e.position().x()), True)

    def paintEvent(self, e):
        from barstyle import draw

        draw(self, context(self.session), rate(self.speed), self.q)


def table(names, stretch=0):
    w = QTableWidget(0, len(names))
    w.setHorizontalHeaderLabels(names)
    w.setSelectionBehavior(QAbstractItemView.SelectRows)
    w.setSelectionMode(QAbstractItemView.SingleSelection)
    w.setEditTriggers(QAbstractItemView.NoEditTriggers)
    w.setShowGrid(False)
    w.verticalHeader().hide()
    w.verticalHeader().setDefaultSectionSize(35)
    h = w.horizontalHeader()
    h.setSectionResizeMode(QHeaderView.ResizeToContents)
    h.setSectionResizeMode(stretch, QHeaderView.Stretch)
    h.setMinimumSectionSize(53)
    w.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
    return w


def fill(tab, rows, highlight=-1):
    prev = tab.currentRow()
    scroll = tab.verticalScrollBar().value()
    tab.setUpdatesEnabled(False)
    tab.setRowCount(len(rows))
    for i, r in enumerate(rows):
        for j, x in enumerate(r):
            cell = tab.item(i, j)
            if cell is None:
                cell = QTableWidgetItem()
                tab.setItem(i, j, cell)
            cell.setText(str(x))
            cell.setToolTip(str(x))
            if highlight == j:
                cell.setForeground(QColor(green))
    if prev >= 0 and prev < len(rows):
        tab.selectRow(prev)
    tab.verticalScrollBar().setValue(scroll)
    tab.setUpdatesEnabled(True)


def select(options):
    cb = QComboBox()
    cb.addItems(options)
    return cb


def kpis(b, names):
    h = box()
    b.addLayout(h)
    out = []
    for n in names:
        c, l = pane(12)
        v = lab("—", "kpi")
        l.addWidget(lab(n, "hint"))
        l.addWidget(v)
        h.addWidget(c, 1)
        out.append(v)
    return out


def values(items, texts):
    for a, v in zip(items, texts):
        a.setText(v)


def note(layout, line):
    w = lab(line, "hint")
    w.setWordWrap(True)
    layout.addWidget(w)
    return w
