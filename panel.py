import widgets as colors
from widgets import *
from PySide6.QtNetwork import QLocalServer, QLocalSocket
import native
import winreg

RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"


def startup():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN) as k:
            return bool(winreg.QueryValueEx(k, "CodexLens")[0])
    except OSError:
        return False


def autorun(enable):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN) as k:
        if enable:
            winreg.SetValueEx(
                k,
                "CodexLens",
                0,
                winreg.REG_SZ,
                '"'
                + str(ROOT / ".venv/Scripts/pythonw.exe")
                + '" -B "'
                + str(ROOT / "lens.pyw")
                + '" --quiet',
            )
        elif startup():
            winreg.DeleteValue(k, "CodexLens")


def cols(rows):
    return [
        num(rows["n"]),
        num(rows["total"]),
        pct(rows["cache"]),
        ("≥ " if rows["partial"] else "") + usd(rows["money"]),
    ]


def elide(w, text):
    w.setToolTip(text)
    w.setText(w.fontMetrics().elidedText(text, Qt.ElideRight, max(200, w.width() - 8)))


def write_csv(path, keys, rows):
    def clean(x):
        if isinstance(x, str) and x.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + x
        return x

    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        out = csv.writer(f)
        out.writerow(keys)
        out.writerows([[clean(v) for v in r] for r in rows])


class Panel(QMainWindow):
    tabs = ["会话概览", "请求明细", "用量统计", "工具与协作", "会话库", "偏好设置"]

    def __init__(self, ctl):
        super().__init__()
        self.ctl = ctl
        self.setWindowTitle("Codex Lens · 用量与会话")
        self.setMinimumSize(856, 605)
        self.resize(990, 688)
        self.data = {}
        self.ids = []
        self.pg = 0
        self.page_n = 0
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        layout = box(root, gap=0)
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(169)
        bar = box(side, True, 14, 5)
        layout.addWidget(side)
        mark = lab()
        mark.setPixmap(app_icon().pixmap(26, 26))
        addrow(bar, mark, lab("Codex Lens", "brand"), None)
        bar.addSpacing(22)
        self.nav = []
        for i, name in enumerate(self.tabs):
            if i == 5:
                bar.addStretch(1)
            w = btn(name, lambda i=i: self.go(i), "nav")
            w.setCheckable(True)
            bar.addWidget(w)
            self.nav.append(w)
        bar.addSpacing(7)
        self.state = lab("正在连接…", "mint")
        bar.addWidget(self.state)
        self.sync = lab("加载本地记录", "hint")
        bar.addWidget(self.sync)
        self.dockLabel = lab("定位输入框…", "hint")
        self.dockLabel.setWordWrap(True)
        bar.addWidget(self.dockLabel)
        right = box(None, True, 18, 11)
        layout.addLayout(right, 1)
        self.heading = lab(self.tabs[0], "title")
        self.follow = btn("跟随当前会话", self.reset)
        self.jump = btn("会话库", lambda: self.go(4))
        self.dismiss = btn("×", self.hide)
        self.dismiss.setFixedWidth(35)
        self.dismiss.setToolTip("收起面板  Esc")
        self.mode = lab("", "mint")
        addrow(right, self.heading, None, self.mode, self.follow, self.jump, self.dismiss)
        self.sub = lab("正在读取本机会话…", "hint")
        self.sub.setMinimumWidth(1)
        self.sub.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        right.addWidget(self.sub)
        self.stack = QStackedWidget()
        right.addWidget(self.stack, 1)
        for builder in [
            self.overview,
            self.requests,
            self.usage,
            self.tools,
            self.library,
            self.settings,
        ]:
            w = QWidget()
            w.setObjectName("page")
            self.stack.addWidget(w)
            builder(box(w, True, 0, 11))
        self.nav[0].setChecked(True)

    def reset(self):
        self.ctl.reader.pick = ""
        self.ctl.refreshTarget()

    def go(self, i):
        self.pg = i
        self.stack.setCurrentIndex(i)
        self.heading.setText(self.tabs[i])
        for j, w in enumerate(self.nav):
            w.setChecked(i == j)
        self.render()

    def overview(self, b):
        self.summary = kpis(b, ["上下文占用", "会话累计 Token", "本轮 Token", "近期均速 · tok/s"])
        f, c = pane()
        self.plot = Plot()
        self.peak = lab("", "hint")
        addrow(
            c,
            lab("最近响应", "lead"),
            None,
            lab("●  速度 tok/s", "violet"),
            lab("●  缓存命中率", "mint"),
        )
        c.addWidget(self.plot, 1)
        c.addWidget(self.peak)
        b.addWidget(f, 1)
        h = box()
        b.addLayout(h)
        self.metrics = []
        for title in ["最近一次请求", "本轮活动"]:
            f, c = pane(13)
            h.addWidget(f, 1)
            addrow(c, lab(title, "lead"), None)
            for _ in range(4):
                l = lab("", "hint")
                v = lab()
                self.metrics.append((l, v))
                addrow(c, l, None, v)
        self.balance = lab("", "mint")
        self.balance.setWordWrap(True)
        b.addWidget(self.balance)
        note(b, "上下文按最近请求的输入计算。速度按日志估算，含推理输出。悬停曲线可查看每次采样。")

    def requests(self, b):
        self.filter = select(["全部请求", "缓存回落", "压缩后", "低缓存（< 50%）"])
        self.filter.currentIndexChanged.connect(self.pageReset)
        self.reqNote = lab("", "hint")
        addrow(
            b, self.filter, self.reqNote, None, btn("导出 CSV", lambda: self.export(1), "primary")
        )
        self.req = table(
            ["时间", "模型", "输入", "输出", "推理", "缓存率", "tok/s", "参考 $", "标记"], 1
        )
        b.addWidget(self.req, 1)
        self.req.itemSelectionChanged.connect(self.describe)
        self.detail = lab("选中请求查看精确用量", "hint")
        self.detail.setWordWrap(True)
        b.addWidget(self.detail)
        self.pageNo = lab("", "hint")
        self.prev = btn("上一页", lambda: self.pageMove(-1))
        self.next = btn("下一页", lambda: self.pageMove(1))
        addrow(b, self.pageNo, None, self.prev, self.next)

    def pageReset(self, *a):
        self.page_n = 0
        self.render()

    def pageMove(self, n):
        self.page_n = max(0, self.page_n + n)
        self.render()

    def describe(self):
        i = self.req.currentRow()
        if not hasattr(self, "rpage") or i < 0 or i >= len(self.rpage):
            return
        r = self.rpage[i]
        self.detail.setText(
            f"{at(r['ts'], '%m-%d %H:%M:%S')}    未缓存输入 {r['i'] - r['c']:,}    缓存输入 {r['c']:,}    输出 {r['o']:,}（含推理 {r['r']:,}）    合计 {r['i'] + r['o']:,}"
        )

    def usage(self, b):
        self.span = select(["今天", "近 7 天", "近 30 天", "本机全部记录", "当前会话"])
        self.mod = select(["全部模型"])
        self.mod.setMaximumWidth(186)
        self.span.currentIndexChanged.connect(lambda: self.render())
        self.mod.currentIndexChanged.connect(lambda: self.render())
        addrow(b, self.span, self.mod, None, btn("导出 CSV", lambda: self.export(2), "primary"))
        self.cost = kpis(b, ["请求次数", "总 Token", "输入缓存命中率", "API 参考价 · USD"])
        self.heat = Heat()
        b.addWidget(self.heat)
        self.agg = table(["实际模型", "次数", "总 Token", "缓存输入", "输出", "参考 USD"], 0)
        b.addWidget(self.agg, 1)
        self.quota = lab("", "mint")
        self.quota.setWordWrap(True)
        b.addWidget(self.quota)
        note(
            b,
            "按可读日志逐次去重，含子会话。缺少档位时按标准 API 价估算。未定价的请求未计入估算，实际扣费以账单为准。",
        )

    def tools(self, b):
        self.totals = kpis(b, ["已记录请求", "已结束工具", "失败事件", "关联子任务"])
        self.timeNote = lab("", "hint")
        self.timeNote.setWordWrap(True)
        b.addWidget(self.timeNote)
        self.toolMode = select(["本轮工具调用", "关联子任务", "历轮用量与延迟"])
        self.toolMode.currentIndexChanged.connect(lambda: self.render())
        addrow(b, self.toolMode, None, btn("导出 CSV", lambda: self.export(3)))
        self.events = table(["时间", "工具名称", "时长", "状态"], 1)
        b.addWidget(self.events, 1)
        self.events.cellDoubleClicked.connect(self.pickKid)
        note(
            b,
            "按已记录事件展示进度，不推测完成百分比。耗时按时间区间去重。双击有本地用量的子任务可看详情。",
        )

    def library(self, b):
        self.query = QLineEdit()
        self.query.setPlaceholderText("搜索标题、目录、模型、标签或会话 ID")
        self.kind = select(["主会话", "星标", "含子会话", "子会话"])
        self.kind.currentIndexChanged.connect(lambda: self.render())
        self.query.textChanged.connect(lambda: self.render())
        addrow(b, self.query, self.kind, btn("导出清单", lambda: self.export(4)))
        self.lib = table(["", "会话", "标签", "模型", "累计", "最近更新"], 1)
        b.addWidget(self.lib, 1)
        self.lib.cellDoubleClicked.connect(lambda r, c: self.pickSession())
        self.libnote = lab("", "hint")
        self.libnote.setWordWrap(True)
        b.addWidget(self.libnote)
        addrow(
            b,
            btn("切换星标", self.favorite),
            btn("编辑标签", self.tag),
            btn("复制会话 ID", self.copyid),
            None,
            btn("查看统计", self.pickSession, "primary"),
        )
        note(b, "星标和标签只保存在 Lens。导出仅包含统计和清单，不含对话正文、工具参数或返回内容。")

    def settings(self, b):
        f, c = pane(16)
        b.addWidget(f)
        c.addWidget(lab("输入框与启动", "lead"))
        self.toggles = {}
        for k, text, default in [
            ("bar", "在 Codex 输入框的空白处显示可点击的状态条", True),
            ("hover", "悬停显示会话统计卡片", True),
            ("neon", "沿输入框显示剩余额度，发光长度等于剩余百分比", True),
            ("breathe", "缓慢呼吸光效（关闭后保留按额度变色的静态边框）", True),
            ("light", "浅色面板", False),
            ("startup", "登录 Windows 时启动到系统托盘", startup()),
        ]:
            v = QCheckBox(text)
            v.setChecked(default if k == "startup" else prefs.get(k, default))
            v.toggled.connect(lambda checked, k=k: self.toggle(k, checked))
            self.toggles[k] = v
            c.addWidget(v)
        addrow(
            c,
            btn("找回状态条", self.ctl.rescue),
            btn("打开数据目录", lambda: os.startfile(str(DATA))),
            None,
            btn("退出 Lens", self.ctl.quit),
        )
        f, c = pane()
        b.addWidget(f)
        c.addWidget(lab("数据口径", "lead"))
        for st in [
            "只读本机 Codex 日志。展示最近一次有记录的账号额度，跨项目共享。未提供的额度窗口不显示。",
            "紫色显示最近最多 24 次可测速响应。样本从生成事件开始到请求用量落盘，减去同段工具执行时间。首 token 取最近一次完成轮次的官方记录。",
            "缓存是输入的子集，推理是输出的子集。会话累计用官方计数，参考费仅按当前可读记录计算。两者覆盖的历史长度可能不同。",
            "客户端更新后若无法定位按钮，状态条会让开输入区。可通过系统托盘或搜索 Codex Lens 打开面板。",
        ]:
            note(c, st)
        b.addStretch()

    def toggle(self, k, val):
        if k == "startup":
            try:
                autorun(val)
            except OSError:
                QMessageBox.warning(self, "启动设置", "无法更新启动项。")
            return
        prefs[k] = val
        save()
        if k == "light":
            theme(val)
            self.render()
        if k in ("bar", "hover", "neon", "breathe"):
            self.ctl.strip.peek.hide()
            self.ctl.position()

    def selected(self):
        i = self.lib.currentRow()
        if 0 <= i < len(self.ids):
            return self.ids[i]
        return None

    def favorite(self):
        k = self.selected()
        if k:
            a = set(prefs.get("stars", []))
            a.symmetric_difference_update([k])
            prefs["stars"] = list(a)
            save()
            self.render()

    def tag(self):
        k = self.selected()
        if not k:
            return
        tags = prefs.setdefault("tags", {})
        value, ok = QInputDialog.getText(self, "会话标签", "为空时清除标签", text=tags.get(k, ""))
        if ok:
            tags[k] = value.strip()[:40]
            save()
            self.render()

    def copyid(self):
        k = self.selected()
        if k:
            QApplication.clipboard().setText(k)
            self.libnote.setText("已复制会话 ID")

    def pickSession(self):
        k = self.selected()
        if k:
            self.ctl.pick(k)

    def pickKid(self, i, j):
        if self.toolMode.currentIndex() == 1 and 0 <= i < len(self.childIds):
            k = self.childIds[i]
            if k in self.data["sessions"]:
                self.ctl.pick(k)
            else:
                self.timeNote.setText("这个子任务没有可读的本地用量记录。")

    def export(self, which):
        if not self.data:
            return
        if which in (1, 2):
            keys = [
                "时间",
                "会话 ID",
                "模型",
                "输入",
                "缓存输入",
                "输出",
                "其中推理",
                "速度 tok/s",
                "API 参考美元",
                "标记",
            ]
            rows = [
                (
                    at(r["ts"], "%Y-%m-%d %H:%M:%S"),
                    r["id"],
                    r["model"],
                    r["i"],
                    r["c"],
                    r["o"],
                    r["r"],
                    rate(r["speed"]),
                    r["money"],
                    r["flag"],
                )
                for r in self.filtered
            ]
        elif which == 3:
            keys, rows = self.eventData
        else:
            keys = ["会话 ID", "星标", "会话标题", "标签", "模型", "累计 Token", "最近更新"]
            rows = [
                [
                    i,
                    "★" if i in prefs.get("stars", []) else "",
                    s["title"],
                    prefs.get("tags", {}).get(i, ""),
                    s["model"],
                    s["total"],
                    at(s["ts"], "%Y-%m-%d %H:%M:%S"),
                ]
                for i in self.ids
                for s in [self.data["sessions"][i]]
            ]
        path, _ = QFileDialog.getSaveFileName(
            self,
            "导出 CSV",
            str(
                Path.home()
                / "Downloads"
                / ("Codex Lens " + self.tabs[which] + time.strftime(" %Y%m%d-%H%M%S.csv"))
            ),
            "CSV (*.csv)",
        )
        if path:
            try:
                write_csv(path, keys, rows)
                self.sync.setText(f"已导出 {len(rows)} 条")
            except OSError as e:
                QMessageBox.warning(self, "保存失败", str(e))

    def render(self):
        d = self.data
        if not d:
            return
        key = d["target"]
        s = d["sessions"].get(key, {})
        rows = [x for x in d["all"] if x["id"] == key]
        u = s.get("latest", {})
        t = s.get("turn", {})
        q = quota(d)
        m = d["mode"]
        self.mode.setText(m)
        self.follow.setVisible(m == "手动选择")
        self.jump.setVisible(self.pg != 4)
        self.sync.setText(
            f"剩余 {d['pending']} 个日志"
            if d["pending"]
            else f"已更新  {time.strftime('%H:%M:%S')}"
        )
        self.state.setText("●  正在索引" if d["pending"] else "●  本地监控中")
        desc = s.get("title", "当前页面没有会话记录") + "     ·     " + s.get("model", "")
        if self.pg == 4:
            desc = "按最近活动排序，双击会话查看统计"
        if self.pg == 2:
            desc = "本机可读日志    ·    含主会话和关联子任务"
        if self.pg == 5:
            desc = "Codex Lens    /    Windows    ·    本地版 1.0"
        elide(self.sub, desc)
        self.sub.setToolTip(desc)
        a, avg, peak = samples(rows)
        qText = (
            "      ".join(f"{k}额度剩余 {pct(v)}    {reset} 重置" for k, v, reset, _ in q)
            or "暂无额度快照"
        )
        qTip = "    ".join(f"{k}额度更新于 {updated}" for k, _, _, updated in q)
        if self.pg == 0:
            values(
                self.summary, [pct(context(s)), num(s.get("total")), num(t.get("usage")), rate(avg)]
            )
            for i, n in enumerate([s.get("window"), s.get("total"), t.get("usage"), None]):
                self.summary[i].setToolTip(f"{n:,} tokens" if n else "最近有效样本的加权均速")
            self.plot.updateRows(a)
            self.peak.setText(
                f"最近 {rate(a[-1]['speed'] if a else None)} tok/s     峰值 {rate(peak)} tok/s     {len(a)} 个样本     最近完成轮次首 token {duration(s.get('ttft'))}"
            )
            data = [
                ("输入 / 窗口", num(u.get("i")) + " / " + num(s.get("window"))),
                ("缓存命中", num(u.get("c")) + "   ·   " + pct(u.get("cache"))),
                ("输出 / 其中推理", num(u.get("o")) + " / " + num(u.get("r"))),
                ("本段上下文压缩", str(s.get("compressed", 0)) + " 次"),
                ("请求 / 工具", str(t.get("req", 0)) + " / " + str(len(t.get("tools", [])))),
                ("模型生成用时", duration(t.get("model_ms"))),
                ("工具执行用时", duration(t.get("tool_ms"))),
                ("最近请求参考价", usd(u.get("money"))),
            ]
            for (k, v), (name, val) in zip(self.metrics, data):
                k.setText(name)
                v.setText(val)
            self.balance.setText(qText)
            self.balance.setToolTip(qTip)
        elif self.pg == 1:
            filt = self.filter.currentIndex()
            self.filtered = [
                r
                for r in reversed(rows)
                if not filt
                or (filt == 3 and r["cache"] != None and r["cache"] < 50)
                or r["flag"] == self.filter.currentText()
            ]
            n = len(self.filtered)
            last = max(0, (n - 1) // 80)
            self.page_n = min(last, self.page_n)
            self.rpage = self.filtered[80 * self.page_n : 80 * (self.page_n + 1)]
            self.reqNote.setText(f"{n} 次请求    ·    按时间倒序")
            self.detail.setText("选择一行查看精确用量")
            fill(
                self.req,
                [
                    (
                        at(r["ts"], "%m-%d %H:%M"),
                        r["model"].replace("gpt-", ""),
                        num(r["i"]),
                        num(r["o"]),
                        num(r["r"]),
                        pct(r["cache"]),
                        rate(r["speed"]),
                        usd(r["money"]),
                        r["flag"],
                    )
                    for r in self.rpage
                ],
                5,
            )
            self.pageNo.setText(f"第 {self.page_n + 1} / {last + 1} 页")
            self.prev.setEnabled(self.page_n > 0)
            self.next.setEnabled(self.page_n < last)
            self.describe()
        elif self.pg == 2:
            today = dt.date.today()
            span = self.span.currentIndex()
            start = (
                dt.datetime.combine(today, dt.time.min).timestamp() - 86400 * [0, 6, 29, 0, 0][span]
            ) * 1000
            chosen = rows if span == 4 else [r for r in d["all"] if span == 3 or r["ts"] >= start]
            names = ["全部模型"] + sorted(set(x["model"] for x in chosen if x["model"]))
            old = self.mod.currentText()
            if names != [self.mod.itemText(i) for i in range(self.mod.count())]:
                self.mod.blockSignals(True)
                self.mod.clear()
                self.mod.addItems(names)
                if old in names:
                    self.mod.setCurrentText(old)
                self.mod.blockSignals(False)
            self.filtered = [
                r
                for r in chosen
                if self.mod.currentIndex() == 0 or r["model"] == self.mod.currentText()
            ]
            group = collections.defaultdict(list)
            for r in self.filtered:
                group[r["model"]].append(r)
            result = summarize(self.filtered)
            values(self.cost, cols(result))
            for item, k in zip(self.cost, ["n", "total", "cache", "money"]):
                item.setToolTip(str(result[k]))
            self.heat.build(self.filtered)
            fill(
                self.agg,
                [
                    (
                        name,
                        num(g["n"]),
                        num(g["total"]),
                        num(g["c"]),
                        num(g["o"]),
                        ("≥ " if g["partial"] else "") + usd(g["money"]),
                    )
                    for name, ar in group.items()
                    for g in [summarize(ar)]
                ],
                2,
            )
            self.quota.setText(qText)
            self.quota.setToolTip(qTip)
        elif self.pg == 3:
            kids = s.get("kids", [])
            self.childIds = [x[2] for x in kids]
            values(
                self.totals,
                [
                    str(t.get("req", 0)),
                    str(len(t.get("tools", []))),
                    str(t.get("failed", 0)),
                    str(len(kids)),
                ],
            )
            phase = (
                "本轮进行中"
                if t.get("active")
                else ("已中断" if t.get("aborted") else "本轮已结束")
            )
            self.timeNote.setText(
                f"{phase}    ·    模型 {duration(t.get('model_ms'))}     工具 {duration(t.get('tool_ms'))}     全轮 {duration(t.get('duration'))}     近期首 token {duration(s.get('ttft'))}"
            )
            ix = self.toolMode.currentIndex()
            if ix == 0:
                heads = ["时间", "工具名称", "时长", "状态"]
                items = [
                    (at(ts), name, duration(b - a), "失败" if bad else "已记录")
                    for name, a, b, bad, ts in reversed(t.get("tools", []))
                ]
            elif ix == 1:
                heads = ["会话 ID", "子任务", "状态", "累计用量"]
                items = [
                    (k[:8], nick, status, num(d["sessions"].get(k, {}).get("total")))
                    for nick, status, k in kids
                ]
            else:
                heads = ["轮次开始", "用量", "请求", "首 token", "整轮", "工具"]
                items = [
                    (at(ts, "%m-%d %H:%M"), num(n), a, duration(f), duration(ms), c)
                    for _, ts, n, a, f, ms, c in reversed(s.get("turns", []))
                ]
            self.eventData = heads, items
            self.events.setColumnCount(len(heads))
            self.events.setHorizontalHeaderLabels(heads)
            self.events.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
            self.events.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
            fill(self.events, items, 3)
            if not items:
                self.timeNote.setText(
                    ["这轮尚未记录工具调用。", "这个会话未记录关联子任务。", "尚未记录历史轮次。"][
                        ix
                    ]
                )
        elif self.pg == 4:
            tags = prefs.get("tags", {})
            stars = prefs.get("stars", [])
            search = self.query.text().strip().casefold()
            kind = self.kind.currentIndex()
            prev = self.selected()
            items = []
            for i, v in d["sessions"].items():
                if (
                    kind == 0
                    and v.get("agent")
                    or kind == 1
                    and i not in stars
                    or kind == 3
                    and not v.get("agent")
                ):
                    continue
                if (
                    search
                    and search
                    not in " ".join(
                        [i, v["title"], v["cwd"], v["model"], tags.get(i, "")]
                    ).casefold()
                ):
                    continue
                items.append(v)
            items.sort(key=lambda v: (v["id"] in stars, v["ts"]), reverse=True)
            self.ids = [t["id"] for t in items]
            fill(
                self.lib,
                [
                    (
                        "★" if v["id"] in stars else "·",
                        v["title"],
                        tags.get(v["id"], ""),
                        v["model"].replace("gpt-", ""),
                        num(v["total"]),
                        at(v["ts"], "%m-%d %H:%M"),
                    )
                    for v in items
                ],
                0,
            )
            if items:
                self.lib.selectRow(self.ids.index(prev) if prev in self.ids else 0)
            self.libnote.setText(f"匹配 {len(items)} 条会话     ·     只列出本机有用量记录的会话")

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape and self.ctl.tray.isVisible():
            self.hide()
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event):
        if self.ctl.tray.isVisible():
            event.ignore()
            self.hide()
        else:
            event.accept()
            self.ctl.quit()

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self.render)


class Heat(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(124)
        self.grid = {}
        self.setMouseTracking(True)

    def build(self, rows):
        self.grid = collections.Counter()
        for r in rows:
            t = dt.datetime.fromtimestamp(r["ts"] / 1000)
            self.grid[(t.weekday(), t.hour)] += r["i"] + r["o"]
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setFont(QFont("Microsoft YaHei UI", 8))
        w = (self.width() - 52) / 24
        peak = max(1, max(self.grid.values(), default=1))
        for i in range(7):
            p.setPen(QColor(colors.muted))
            p.drawText(2, 29 + i * 14, "周" + "一二三四五六日"[i])
            for j in range(24):
                if not i and j % 3 == 0:
                    p.setPen(QColor(colors.muted))
                    p.drawText(int(43 + j * w), 12, f"{j:02d}")
                n = self.grid.get((i, j), 0)
                c = QColor(colors.green if n else colors.edge)
                if n:
                    c.setAlpha(int(32 + 223 * math.sqrt(n / peak)))
                p.setBrush(c)
                p.setPen(Qt.NoPen)
                p.drawRoundedRect(QRectF(43 + j * w, 19 + i * 14, w - 3, 11), 3, 3)

    def mouseMoveEvent(self, e):
        i = int((e.position().y() - 19) // 14)
        j = int((e.position().x() - 43) * 24 / (self.width() - 52))
        if 0 <= i < 7 and 0 <= j < 24:
            QToolTip.showText(
                e.globalPosition().toPoint(),
                f"周{'一二三四五六日'[i]} {j:02d} 时   {self.grid.get((i, j), 0):,} tokens",
                self,
            )


def app_icon():
    return QApplication.windowIcon()
