import os, runpy, sys, time
from fixtures import sample_home

sandbox, tid = sample_home()
from pathlib import Path
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt, QPoint
from engine import Index, DATA
from native import anchor

x = runpy.run_path("lens.pyw")
app = x["create"]()
ctl = x["Lens"](test=True)
ix = Index()
for j in range(130):
    s = ix.step(0, tid)
    if not s["pending"]:
        break
s["auto"] = tid
s["mode"] = "跟随窗口"
assert len(s["all"]) == 25 and s["sessions"][tid]["turn"]["req"] == 25
print("data", len(s["sessions"]), len(s["all"]), s["total_bad"])
ctl.feed(s)
w = ctl.panel
w.setAttribute(Qt.WA_DontShowOnScreen)
w.resize(980, 676)
w.show()
app.processEvents()
print("panel size", w.size())
for j in [0, 1, 2, 3, 4, 5]:
    w.nav[j].click()
    app.processEvents()
    assert w.stack.currentIndex() == j
    if j == 3:
        for k in [1, 2, 0]:
            w.toolMode.setCurrentIndex(k)
            app.processEvents()
    if j == 2:
        for k in [1, 2, 3, 4, 0]:
            w.span.setCurrentIndex(k)
            app.processEvents()
    if j == 1:
        for k in [1, 2, 3, 0]:
            w.filter.setCurrentIndex(k)
            app.processEvents()
    print(j, w.width(), w.height(), w.minimumSizeHint().width())
    w.grab().save(str(DATA / f"test{j}.png"))
from barstyle import sizes

for wid, mode in sizes():
    ctl.strip.mode = mode
    ctl.strip.resize(wid, 26)
    ctl.strip.grab().save(str(DATA / f"testbar{mode}.png"))
ctl.strip.peek.feed(ctl.strip.session, ctl.strip.rows, ctl.strip.q, ctl.strip.source)
ctl.strip.peek.grab().save(str(DATA / "preview.png"))
for gap in (50, 98, 119, 181, 340):
    line = f"control,Button,0,0,50,42;context,Image,{gap + 50},0,20,42;model,Button,{gap + 80},0,100,42;mic,Button,{gap + 190},0,42,42"
    r = anchor(line)
    assert not r or (r[0] >= r[-2] and r[0] + r[2] <= r[-1])
    print(gap, r)
from engine import Session, counts
from panel import write_csv
import tempfile
from native import U, owner
from pathlib import Path

assert s["sessions"][tid]["total"] >= s["sessions"][tid]["turn"]["usage"]
demo = Session(Path("dummy"), "demo")
u = {
    "input_tokens": 500,
    "cached_input_tokens": 400,
    "output_tokens": 25,
    "reasoning_output_tokens": 10,
}


def push(kind, fields):
    demo.event(dict(timestamp="2026-12-18T11:20:22.000Z", type=kind, payload=fields))


push("event_msg", {"type": "task_started"})
push("token_usage_record", dict(response_id="r1", usage=u, thread_token_usage=u))
push(
    "event_msg",
    dict(
        type="token_count",
        info={"last_token_usage": u, "total_token_usage": dict(u, input_tokens=960)},
    ),
)
assert len(demo.rows) == 1 and demo.total[0] == 500 and demo.turn["usage"] == 525
print("dual event dedup OK")
with tempfile.TemporaryDirectory() as tmp:
    csv = Path(tmp) / "test.csv"
    write_csv(csv, ["field"], [["=2+3"], [123]])
    assert "'=2+3" in csv.read_text(encoding="utf-8-sig")
# Exercise the exact native click handler on a dedicated offline test host.
from PySide6.QtWidgets import QWidget

demo = QWidget()
demo.resize(700, 250)
parent = int(demo.winId())
ctl.embed.arrange(parent, (18, 38, 219, 3, 1.5, 0, 380))
assert ctl.embed.status()["childStyle"] and U.GetParent(ctl.embed.w) == parent
for xval, pg in [(40, 0), (165, 1), (278, 2)]:
    ctl.embed.message(ctl.embed.w, 0x202, 0, xval)
    app.processEvents()
    assert ctl.panel.pg == pg, (pg, ctl.panel.pg)
    print("Native control routed to", pg)
ctl.embed.stop()
print("passed")
ctl.quit()
