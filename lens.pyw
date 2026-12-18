import sys, os, time, traceback, json
from panel import *
from widgets import *
from embed import Embed
from neon import Frame
from PySide6.QtNetwork import QLocalSocket, QLocalServer
from engine import HOME
import tomllib

# Per-user IPC, independent of local account names.
from hashlib import sha256

SERVER = "codex-lens-" + sha256(str(DATA.resolve()).encode()).hexdigest()[:16]


def send(command):
    s = QLocalSocket()
    s.connectToServer(SERVER)
    if not s.waitForConnected(550):
        return False
    s.write(command.encode())
    s.flush()
    s.waitForBytesWritten(250)
    s.disconnectFromServer()
    return True


def tick(interval, slot):
    q = QTimer()
    q.setInterval(interval)
    q.timeout.connect(slot)
    q.start()
    return q


def enabled():
    try:
        cfg = tomllib.loads((HOME / "config.toml").read_text(encoding="utf-8-sig"))
        return cfg.get("plugins", {}).get("codex-lens@lens-local", {}).get("enabled", False)
    except (OSError, ValueError):
        return True


class Lens:
    def __init__(self, test=False):
        self.test = test
        self.reader = Reader()
        self.loc = Locator()
        self.host = 0
        self.rect = None
        self.base = None
        self.data = {}
        self.preview = False
        self.closing = False
        self.connected = True
        self.laststate = 0
        self.menu = QMenu()
        for i, n in enumerate(Panel.tabs):
            act = self.menu.addAction(n)
            act.triggered.connect(lambda _, j=i: self.open(j))
        self.menu.addSeparator()
        self.menu.addAction("找回输入框控件", self.rescue)
        self.menu.addAction("退出 Lens", self.quit)
        self.tray = QSystemTrayIcon(app_icon())
        self.tray.setContextMenu(self.menu)
        self.tray.setToolTip("Codex Lens · 单击查看用量")
        self.tray.activated.connect(
            lambda reason: self.open(0) if reason == QSystemTrayIcon.Trigger else None
        )
        self.strip = Strip(self)
        self.panel = Panel(self)
        self.hintDelay = single(lambda: self.embed.showHint(), 260)
        self.inline = False
        self.popupFocused = False
        self.embed = Embed(self)
        self.glow = Frame()
        self.composer = None
        self.frameRetry = 0
        if test:
            return
        self.tray.show()
        self.server = QLocalServer()
        self.server.setSocketOptions(QLocalServer.UserAccessOption)
        self.server.newConnection.connect(self.incoming)
        if not self.server.listen(SERVER):
            raise RuntimeError("Already running")
        self.loc.report.connect(self.location)
        self.reader.ready.connect(self.feed)
        self.reader.error.connect(lambda t: self.panel.state.setText("读取重试 · " + t))
        self.loc.start()
        self.reader.start()
        self.loops = [
            tick(140, self.position),
            tick(1300, self.telemetry),
            tick(5000, self.pluginState),
        ]
        self.pluginState()

    def pluginState(self):
        if self.test:
            return
        active = enabled()
        if active != self.connected:
            self.connected = active
            if not active:
                self.embed.stop()
                self.glow.stop()
                self.panel.dockLabel.setText("插件已停用")

    def incoming(self):
        while self.server.hasPendingConnections():
            sock = self.server.nextPendingConnection()
            if sock.bytesAvailable() or sock.waitForReadyRead(300):
                msg = bytes(sock.readAll()).decode("utf8", "ignore")[:24]
                if msg == "--quit":
                    QTimer.singleShot(0, self.quit)
                elif msg == "--rescue":
                    self.rescue()
                elif msg != "--quiet":
                    self.open(0)
            sock.disconnectFromServer()
            sock.deleteLater()

    def location(self, loc):
        self.host, self.reader.host, self.rect, self.base, self.composer = loc
        self.position()

    def position(self):
        if self.test or self.closing:
            return
        if not self.connected or not self.host or not U.IsWindow(self.host):
            if self.embed.w:
                self.embed.stop()
            if self.glow.handles:
                self.glow.stop()
            return
        if (
            self.inline
            and self.panel.isVisible()
            and not QApplication.activeModalWidget()
            and not QApplication.activePopupWidget()
        ):
            if self.panel.isActiveWindow():
                self.popupFocused = True
            if (self.popupFocused and U.GetForegroundWindow() == self.host) or U.IsIconic(
                self.host
            ):
                self.panel.hide()
        if U.IsIconic(self.host):
            self.strip.peek.hide()
            return
        still = bounds(self.host) == self.base
        if time.monotonic() >= self.frameRetry:
            try:
                geometry = self.composer if still and prefs.get("neon", True) else None
                self.glow.arrange(self.host, geometry, self.data, prefs.get("breathe", True))
            except Exception:
                log_error()
                self.glow.stop()
                self.frameRetry = time.monotonic() + 10
        if self.rect and still and prefs.get("bar", True):
            self.embed.arrange(self.host, self.rect)
            self.embed.hover()
        elif self.embed.w:
            self.embed.stop()
        if (
            self.strip.peek.isVisible()
            and U.GetForegroundWindow() != self.host
            and owner(U.GetForegroundWindow()) != os.getpid()
        ):
            self.strip.peek.hide()

    def telemetry(self):
        status = self.embed.status()
        if not self.connected:
            label = "插件已停用"
        elif not prefs.get("bar", True):
            label = "输入框控件已关闭"
        elif status.get("childStyle"):
            label = "已嵌入输入框"
        elif not self.host:
            label = "等待 Codex 启动"
        else:
            label = "等待输入栏空位"
        self.panel.dockLabel.setText(label)
        info = {
            "pid": os.getpid(),
            "host": self.host,
            "active": self.connected,
            "state": label,
            "dock": status,
            "updated": int(time.time()),
            "samples": len(self.strip.rows),
            "panel": self.panel.isVisible(),
            "page": self.panel.pg,
            "tray": self.tray.isVisible(),
            "records": len(self.data.get("all", [])),
            "pending": self.data.get("pending"),
            "follow": bool(self.strip.session),
            "clickable": bool(status.get("hit")),
        }
        info["neon"] = self.glow.status()
        tmp = DATA / "live.tmp"
        tmp.write_text(json.dumps(info, ensure_ascii=False), encoding="utf8")
        try:
            tmp.replace(DATA / "live.json")
        except OSError:
            pass

    def rescue(self):
        self.panel.toggles["bar"].setChecked(True)
        self.embed.stop()
        self.position()
        if not self.embed.w:
            self.open(5)

    def open(self, page=0, follow=False):
        self.strip.peek.hide()
        if follow:
            self.reader.pick = ""
            self.refreshTarget()
        if follow and self.panel.isVisible() and self.inline and self.panel.pg == page:
            self.panel.hide()
            return
        self.popupFocused = False
        self.inline = bool(follow and self.embed.w and not self.test)
        flags = (Qt.Tool | Qt.FramelessWindowHint) if self.inline else Qt.Window
        if bool(self.panel.windowFlags() & Qt.FramelessWindowHint) != self.inline:
            self.panel.hide()
            self.panel.setWindowFlags(flags)
        self.panel.dismiss.setVisible(self.inline)
        self.panel.go(page)
        if self.inline:
            sc = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
            r = sc.availableGeometry()
            x, y, width, _, scale, *_ = self.embed.dims
            anchor = QCursor.pos()
            anchor.setY(anchor.y() - 18)
            screenW = r.width()
            screenH = r.height()
            hostW = (self.base[2] - self.base[0]) / scale
            w = int(max(856, min(screenW - 24, 980, hostW - 30)))
            h = int(max(605, min(screenH - 30, 662, anchor.y() - r.top() - 16)))
            self.panel.resize(w, h)
            left = round(anchor.x() - w / 2)
            top = anchor.y() - h - 6
            self.panel.move(
                max(r.left() + 6, min(left, r.right() - w - 6)),
                max(r.top() + 6, min(top, r.bottom() - h - 6)),
            )
        elif not self.panel.isVisible() or self.panel.isMinimized():
            sc = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
            r = sc.availableGeometry()
            w = min(self.panel.width(), r.width() - 24)
            h = min(self.panel.height(), r.height() - 48)
            self.panel.resize(w, h)
            self.panel.move(r.center().x() - w // 2, r.center().y() - h // 2)
        self.panel.showNormal()
        self.panel.raise_()
        self.panel.activateWindow()

    def pick(self, k):
        self.reader.pick = k
        self.refreshTarget()
        self.panel.go(0)

    def refreshTarget(self):
        if not self.data:
            return
        d = self.data.copy()
        target = self.reader.pick or d["auto"]
        d["target"] = target or d["target"]
        d["mode"] = "手动选择" if self.reader.pick else ("跟随窗口" if d["auto"] else "最近活跃")
        self.feed(d)

    def feed(self, d):
        if self.closing:
            return
        self.data = d
        if d.get("pending") and d.get("auto") not in d["sessions"]:
            return
        if d.get("target") != self.panel.data.get("target"):
            self.panel.page_n = 0
        self.panel.data = d
        self.strip.feed(d)
        self.embed.draw()
        if self.panel.isVisible():
            self.panel.render()
        self.tray.setToolTip(
            "Codex Lens   ·   上下文 "
            + pct(context(self.strip.session))
            + "   ·   "
            + rate(self.strip.speed)
            + " tok/s"
        )

    def quit(self):
        if self.closing:
            return
        self.closing = True
        for t in getattr(self, "loops", []):
            t.stop()
        self.glow.stop()
        self.embed.stop()
        self.strip.peek.hide()
        self.tray.hide()
        self.panel.hide()
        if not self.test:
            self.server.close()
            self.reader.requestInterruption()
            self.loc.end()
            self.loc.wait(5000)
            self.reader.wait(5000)
        QApplication.quit()


def create():
    a = QApplication(sys.argv)
    a.setApplicationName("Codex Lens")
    a.setQuitOnLastWindowClosed(False)
    a.setStyle("Fusion")
    a.setWindowIcon(paint_icon())
    theme(prefs.get("light", False))
    return a


if __name__ == "__main__":

    def hook(t, v, tb):
        with (DATA / "error.log").open("a", encoding="utf8") as f:
            f.write(
                time.ctime() + " " + "".join(traceback.format_exception(t, v, tb))[-1500:] + "\n"
            )

    sys.excepthook = hook
    app = create()
    mode = sys.argv[1] if len(sys.argv) > 1 else "--open"
    if send(mode) or mode == "--quit":
        sys.exit(0)
    instance = Lens()
    app.aboutToQuit.connect(instance.quit)
    if mode == "--open":
        QTimer.singleShot(320, lambda: instance.open(0))
    app.exec()
