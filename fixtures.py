"""Generate an offline, deterministic history without opening user data."""

import datetime as dt
import json
import os
import sqlite3
import tempfile
from pathlib import Path


def sample_home():
    temp = tempfile.TemporaryDirectory(prefix="lens-test-")
    base = Path(temp.name)
    home = base / "codex"
    os.environ["LOCALAPPDATA"] = str(base)
    os.environ["CODEX_HOME"] = str(home)
    tid = "00000000-0000-4000-8000-000000000001"
    folder = home / "sessions"
    folder.mkdir(parents=True)
    (home / "config.toml").write_text('appearanceTheme = "dark"\nsansFontSize = 16\n', encoding="utf8")
    path = folder / ("rollout-" + tid + ".jsonl")
    now = dt.datetime(2026, 12, 1, 1, 0, tzinfo=dt.timezone.utc)
    ms = int(now.timestamp() * 1000)
    with sqlite3.connect(home / "state_5.sqlite") as db:
        db.execute(
            "create table threads(id text, name text, title text, cwd text, rollout_path text, model text, recency_at_ms integer,agent_path text,archived integer)"
        )
        db.execute(
            "insert into threads values (?,?,?,?,?,?,?,?,?)",
            (tid, "合成测试会话", "Example", "Demo", str(path), "sample-model", ms, "/root", 0),
        )
    rows = []

    def put(sec, typ, **attrs):
        ts = now + dt.timedelta(seconds=sec)
        if typ in ("turn_context", "token_usage_record"):
            kind = typ
        else:
            kind = "event_msg"
            attrs["type"] = typ
        rows.append(json.dumps({"timestamp": ts.isoformat(), "type": kind, "payload": attrs}))

    put(0, "task_started", model_context_window=100000, turn_id="test")
    put(0, "turn_context", model="sample-model")
    cumulative = {}
    for i in range(1, 26):
        u = dict(
            input_tokens=10000 + i * 1000,
            cached_input_tokens=8000 + i * 1000,
            output_tokens=120 + i % 4 * 30,
            reasoning_output_tokens=30,
        )
        for k, v in u.items():
            cumulative[k] = cumulative.get(k, 0) + v
        put(
            i * 5 - 1,
            "item_completed",
            started_at_ms=ms + (i * 5 - 3) * 1000,
            completed_at_ms=ms + (i * 5 - 1) * 1000,
            item={"type": "AgentMessage"},
        )
        put(
            i * 5,
            "token_usage_record",
            response_id="response-" + str(i),
            usage=u,
            thread_id=tid,
            thread_token_usage=cumulative,
        )
        put(i * 5, "token_count", info={"last_token_usage": u, "total_token_usage": cumulative})
    put(126, "task_complete", duration_ms=126000, time_to_first_token_ms=1050)
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return temp, tid
