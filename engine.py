"""Local telemetry. Thread names and paths are indexed only in memory."""

import collections, datetime as dt, os, json, re, sqlite3, time
from pathlib import Path
from contextlib import closing

ROOT = Path(__file__).resolve().parent
HOME = Path(os.getenv("CODEX_HOME") or Path.home() / ".codex")
DATA = Path(os.environ["LOCALAPPDATA"]) / "CodexLens"
RATES = json.loads((ROOT / "rates.json").read_text(encoding="utf-8"))["models"]
UID = re.compile(r"[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}")


def stamp(v):
    try:
        return int(dt.datetime.fromisoformat(v.replace("Z", "+00:00")).timestamp() * 1000)
    except (ValueError, AttributeError):
        return 0


def cost(model, u, tier, retention):
    rate = RATES.get(re.sub(r"-\d{4}-\d\d-\d\d$", "", model or ""))
    multiple = {
        None: 1,
        "": 1,
        "auto": 1,
        "default": 1,
        "standard": 1,
        "priority": 2,
        "fast": 2,
        "batch": 0.5,
    }.get(tier)
    if not rate or multiple is None:
        return None
    i, c, o, r, w = u
    if w > i - c:
        return None
    base = (
        (i - c - w) * rate["input"]
        + c * rate["cached"]
        + w * rate["write_12h" if retention == "12h" else "write"]
    )
    out = o * rate["output"]
    if i > rate["long_threshold"]:
        base *= 2
        out *= 1.5
    return (base + out) * multiple / 1e6


def counts(x):
    if not x or "input_tokens" not in x or "output_tokens" not in x:
        return None
    a = tuple(
        int(x.get(k) or 0)
        for k in (
            "input_tokens",
            "cached_input_tokens",
            "output_tokens",
            "reasoning_output_tokens",
            "cache_write_input_tokens",
        )
    )
    if min(a) < 0 or a[0] < a[1] or a[2] < a[3]:
        return None
    return a


def elapsed(spans):
    ms = 0
    end = 0
    for a, b in sorted(spans):
        ms += max(0, b - max(a, end))
        end = max(end, b)
    return ms


class Focus:
    def __init__(self):
        local = Path(os.environ["LOCALAPPDATA"])
        self.roots = [
            local / "Packages/OpenAI.Codex_2p2nqsd0c76g0/LocalCache/Local/Codex/Logs",
            local / "Codex/Logs",
        ]
        self.pid = 0
        self.focus = ""
        self.routes = {}
        self.off = {}
        self.scan = 0

    def poll(self, pid):
        if not pid:
            return None
        if self.pid != pid:
            self.__init__()
            self.pid = pid
        if time.monotonic() > self.scan:
            self.scan = time.monotonic() + 3
            paths = [
                p for root in self.roots for p in root.glob("*/*/*/*-" + str(pid) + "-t0-*.log")
            ]
            paths.sort(key=lambda f: f.stat().st_mtime)
            if paths:
                prefix = paths[-1].name.split("-t0-")[0]
                self.off = {p: self.off.get(p, 0) for p in paths if p.name.startswith(prefix)}
        for path, off in self.off.items():
            try:
                if path.stat().st_size == off:
                    continue
                with path.open("rb") as f:
                    if path.stat().st_size >= off:
                        f.seek(off)
                    for line in f:
                        if not line.endswith(b"\n"):
                            break
                        self.off[path] = f.tell()
                        if b"ownerRoutePath=" in line and b"IAB_LIFECYCLE" in line:
                            m = re.search(rb"ownerRoutePath=(\S+) windowId=(\d+)", line)
                            if m:
                                k = m[2]
                                tid = re.match(rb"/local/([a-f0-9-]{36})", m[1])
                                if line[:24] >= self.routes.get(k, (b"", None))[0]:
                                    self.routes[k] = (line[:24], tid[1].decode() if tid else None)
                        if b"rendererWindowFocused=true" in line:
                            m = re.search(
                                rb"Appearance=primary rendererWindowFocused=true rendererWindowId=(\d+)",
                                line,
                            )
                            if m:
                                self.focus = m[1]
            except OSError:
                continue
        if self.focus in self.routes:
            return self.routes[self.focus][1]
        if len(self.routes) == 1:
            return next(iter(self.routes.values()))[1]


def catalog():
    rows = {}
    kids = collections.defaultdict(list)
    with closing(
        sqlite3.connect((HOME / "state_5.sqlite").as_uri() + "?mode=ro", uri=True, timeout=0.4)
    ) as db:
        db.execute("pragma query_only=on")
        for id, title, cwd, path, model, ts, agent, archived in db.execute(
            """SELECT id,substr(coalesce(nullif(name,''),title),1,100),cwd,rollout_path,model,recency_at_ms,
                    agent_path,archived FROM threads ORDER BY recency_at_ms DESC"""
        ):
            rows[id] = dict(
                id=id,
                title=" ".join((title or id[:8]).split())[:90],
                cwd=cwd or "",
                path=path,
                model=model or "",
                ts=ts or 0,
                agent=agent,
                archived=archived,
            )
        try:
            for (
                parent,
                child,
                status,
                role,
            ) in db.execute("""SELECT s.parent_thread_id,s.child_thread_id,s.status,
                    coalesce(t.agent_nickname,t.agent_role,t.agent_path,'') FROM thread_spawn_edges s
                    LEFT JOIN threads t ON t.id=s.child_thread_id"""):
                kids[parent].append((role or "子任务", status or "—", child))
        except sqlite3.Error:
            pass
    return rows, kids


class Session:
    def __init__(self, path, tid):
        self.path = path
        self.id = tid
        self.pos = 0
        self.ready = False
        self.rows = []
        self.turns = []
        self.quota = {}
        self.window = 0
        self.model = ""
        self.tier = None
        self.ret = None
        self.total = None
        self.direct = set()
        self.spans = []
        self.lastend = 0
        self.lastsig = None
        self.turn = None
        self.comp = 0
        self.lastcache = None
        self.fresh = 0
        self.bad = 0
        self.pending = False

    def begin(self, ts, key):
        self.turn = dict(
            id=key or str(ts),
            start=ts,
            end=0,
            ttft=None,
            tools=[],
            models=[],
            duration=None,
            closed=False,
            usage=0,
            req=0,
            active=True,
            failed=0,
            plan=[],
        )
        self.turns.append(self.turn)
        self.spans = []

    def event(self, d):
        typ = d.get("type")
        p = d.get("payload")
        if not isinstance(p, dict):
            return
        ts = stamp(d.get("timestamp"))
        self.fresh = max(self.fresh, ts)
        k = p.get("type") if typ == "event_msg" else typ
        if k == "session_meta":
            self.window = p.get("context_window") or self.window
        elif k == "turn_context":
            self.model = p.get("model") or self.model
            self.tier = p.get("service_tier")
            self.ret = p.get("prompt_cache_retention")
        elif k == "task_started":
            self.begin(ts, p.get("turn_id"))
            self.window = p.get("model_context_window") or self.window
        elif k in ("task_complete", "task_completed", "turn_aborted") and self.turn:
            self.turn.update(
                active=False,
                closed=True,
                end=ts,
                duration=p.get("duration_ms") or (ts - self.turn["start"]),
                ttft=p.get("time_to_first_token_ms"),
                aborted=k == "turn_aborted",
            )
        elif k == "compacted":
            self.pending = True
            self.comp += 1
        elif k == "item_completed" and self.turn:
            item = p.get("item") or {}
            kind = item.get("type", "")
            a = p.get("started_at_ms") or 0
            b = p.get("completed_at_ms") or 0
            ms = (a, b) if a and b > a else (0, 0)
            if kind in ("AgentMessage", "Reasoning"):
                if ms[0]:
                    self.spans.append(ms)
                    self.turn["models"].append(ms)
            elif kind in (
                "CommandExecution",
                "McpToolCall",
                "FileChange",
                "ImageView",
                "WebSearch",
                "Extension",
                "CollabAgentToolCall",
                "DynamicToolCall",
            ):
                name = {
                    "CommandExecution": "终端命令",
                    "FileChange": "文件编辑",
                    "ImageView": "图像查看",
                    "WebSearch": "网页搜索",
                    "CollabAgentToolCall": "子智能体",
                    "McpToolCall": item.get("tool") or "MCP",
                    "Extension": item.get("kind") or "扩展工具",
                }.get(kind, kind)
                fail = item.get("status") in ("failed", "error", "declined") or bool(
                    item.get("exit_code")
                )
                self.turn["tools"].append((str(name)[:48], *ms, fail, ts))
                self.turn["failed"] += int(fail)
        elif k in ("token_count", "token_usage_record"):
            native = k == "token_usage_record"
            info = p if native else p.get("info") or {}
            if not native:
                self.window = info.get("model_context_window") or self.window
                q = p.get("rate_limits") or {}
                if q.get("limit_id") in (None, "codex"):
                    for slot in ["primary", "secondary"]:
                        w = q.get(slot) or {}
                        if w.get("window_minutes") and w.get("used_percent") is not None:
                            self.quota[w["window_minutes"]] = (
                                ts,
                                w["used_percent"],
                                w.get("resets_at"),
                            )
            u = counts(info.get("usage" if native else "last_token_usage"))
            cum = counts(info.get("thread_token_usage" if native else "total_token_usage"))
            if native and p.get("thread_id") and p["thread_id"] != self.id:
                return
            if cum and (native or not self.direct):
                self.total = cum
            if not u or not ts:
                return
            if not native and self.turn and self.turn.get("native"):
                return
            sig = (cum, u)
            if native:
                rid = p.get("response_id")
                if rid and rid in self.direct:
                    return
                if rid:
                    self.direct.add(rid)
                self.model = p.get("model") or self.model
            else:
                rid = None
            if sig == self.lastsig:
                if native and self.rows and rid:
                    self.rows[-1]["key"] = rid
                return
            if (
                native
                and self.rows
                and not self.rows[-1].get("native")
                and self.lastsig
                and self.lastsig[1] == u
                and ts - self.lastend < 3000
            ):
                self.rows[-1].update(key=rid or self.rows[-1]["key"], native=True)
                self.turn["native"] = True
                return
            self.lastsig = sig
            if not self.turn:
                self.begin(ts, p.get("turn_id"))
            if native:
                self.turn["native"] = True
            i, c, o, r, w = u
            start = min((a for a, b in self.spans if a >= self.lastend), default=ts)
            blocked = elapsed(
                (max(start, a), min(b, ts))
                for _, a, b, _, _ in self.turn["tools"]
                if b > start and a < ts
            )
            length = max(0, ts - start - blocked)
            if length:
                self.turn["models"].append((start, ts - blocked))
            speed = o * 1000 / length if length >= 350 and o > 0 else None
            self.spans = []
            self.lastend = ts
            cache = c / i * 100 if i else None
            flag = "压缩后" if self.pending else ""
            if (
                not flag
                and self.rows
                and ts - self.rows[-1]["ts"] < 120000
                and i > 4000
                and self.lastcache is not None
                and cache is not None
                and self.lastcache - cache > 35
            ):
                flag = "缓存回落"
            self.lastcache = cache
            self.pending = False
            self.rows.append(
                dict(
                    key=rid or (self.id, ts, u),
                    native=native,
                    id=self.id,
                    ts=ts,
                    model=self.model,
                    i=i,
                    c=c,
                    o=o,
                    r=r,
                    money=cost(self.model, u, self.tier, self.ret),
                    cache=cache,
                    speed=speed,
                    ms=length,
                    flag=flag,
                    turn=self.turn["id"],
                )
            )
            self.turn["req"] += 1
            self.turn["usage"] += i + o

    def poll(self, limit=16 * 1024 * 1024):
        n = self.path.stat().st_size
        if n < self.pos:
            self.__init__(self.path, self.id)
        if n == self.pos:
            self.ready = True
            return
        with self.path.open("rb") as f:
            f.seek(self.pos)
            while f.tell() - self.pos < limit:
                line = f.readline()
                if not line or not line.endswith(b"\n"):
                    break
                p = f.tell()
                head = line[:140]
                if not any(
                    x in head
                    for x in (
                        b'"event_msg"',
                        b'"token_usage_record"',
                        b'"turn_context"',
                        b'"compacted"',
                        b'"session_meta"',
                    )
                ):
                    continue
                try:
                    self.event(json.loads(line))
                except (TypeError, KeyError, AttributeError, ValueError):
                    self.bad += 1
            if "p" in locals():
                self.pos = p
            self.ready = self.pos >= n


def summarize(rows):
    i = sum(t["i"] for t in rows)
    c = sum(t["c"] for t in rows)
    o = sum(t["o"] for t in rows)
    priced = [t["money"] for t in rows if t["money"] is not None]
    return dict(
        i=i,
        c=c,
        o=o,
        total=i + o,
        n=len(rows),
        cache=c * 100 / i if i else None,
        money=sum(priced) if priced else None,
        partial=len(priced) != len(rows),
    )


def summary_turn(t):
    if not t:
        return {}
    out = {k: v for k, v in t.items() if k not in ("models", "tools")}
    out["model_ms"] = elapsed(t["models"])
    out["tool_ms"] = elapsed((a, b) for _, a, b, _, _ in t["tools"])
    out["tools"] = list(t["tools"])
    return out


class Index:
    def __init__(self):
        self.focus = Focus()
        self.entries = {}
        self.threads = {}
        self.kids = {}
        self.check = 0
        self.dirty = True
        self.all = []
        self.mark = None
        self.bind = None
        self.seq = 0

    def scan(self):
        self.threads, self.kids = catalog()
        files = {}
        for folder in ("sessions", "archived_sessions"):
            for p in (HOME / folder).rglob("*.jsonl"):
                key = UID.search(p.name)
                if not key:
                    continue
                files[p] = self.entries.get(p) or Session(p, key[0])
        self.entries = files
        self.check = time.monotonic() + 6
        self.dirty = True

    def step(self, pid, pick=""):
        auto = self.focus.poll(pid)
        if time.monotonic() >= self.check or self.bind != auto:
            self.scan()
            self.bind = auto
        target = pick or auto
        pending = 0
        budget = 32 * 1024 * 1024
        ordered = sorted(
            self.entries.values(),
            key=lambda x: (x.id == target, x.ready, self.threads.get(x.id, {}).get("ts", 0)),
            reverse=True,
        )
        for e in ordered:
            try:
                if e.ready and e.path.stat().st_size == e.pos:
                    continue
                if budget > 0:
                    old = e.pos
                    e.poll(budget)
                    budget -= max(0, e.pos - old)
                    if e.pos != old:
                        self.dirty = True
                if not e.ready:
                    pending += 1
            except OSError:
                continue
        if self.dirty:
            self.dirty = False
            self.seq += 1
            a = {}
            g = collections.defaultdict(list)
            quotas = {}
            for e in ordered:
                if not e.rows:
                    continue
                for r in e.rows:
                    a[r["key"]] = r
                g[e.id].append(e)
                for k, q in e.quota.items():
                    if q[0] > quotas.get(k, (0,))[0]:
                        quotas[k] = q
            self.all = sorted(a.values(), key=lambda r: r["ts"])
            self.sess = {}
            for tid, entries in g.items():
                e = max(entries, key=lambda f: f.rows[-1]["ts"])
                meta = self.threads.get(tid, {})
                u = e.total
                turns = [t for part in entries for t in part.turns]
                turns.sort(key=lambda t: t["start"])
                l = turns[-1] if turns else {}
                last = next((t for t in reversed(turns) if t["closed"]), {})
                self.sess[tid] = dict(
                    id=tid,
                    title=meta.get("title") or ("会话 " + tid[:8]),
                    cwd=meta.get("cwd", ""),
                    model=e.model,
                    ts=e.rows[-1]["ts"],
                    window=e.window,
                    latest=e.rows[-1],
                    turn=summary_turn(l),
                    total=u[0] + u[2] if u else None,
                    totals=u,
                    rounds=len(turns),
                    compressed=sum(f.comp for f in entries),
                    pending=e.pending,
                    ttft=last.get("ttft"),
                    kids=self.kids.get(tid, []),
                    archived=meta.get("archived"),
                    agent=meta.get("agent") not in ("", "/root", None),
                    turns=[
                        (
                            t["id"],
                            t["start"],
                            t["usage"],
                            t["req"],
                            t["ttft"],
                            t["duration"],
                            len(t["tools"]),
                        )
                        for t in turns
                    ],
                    ready=e.ready,
                )
            self.quota = quotas
        target = pick or auto
        mode = "手动选择" if pick else "跟随窗口"
        if not target and self.sess:
            target = max(self.sess, key=lambda k: (not self.sess[k]["agent"], self.sess[k]["ts"]))
            mode = "最近活跃"
        return dict(
            sessions=self.sess,
            all=self.all,
            quota=self.quota,
            mode=mode,
            target=target,
            auto=auto,
            pending=pending,
            files=len(self.entries),
            seq=self.seq,
            total_bad=sum(e.bad for e in ordered),
        )
