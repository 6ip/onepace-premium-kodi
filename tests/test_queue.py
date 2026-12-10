"""The download queue: taking a slot, waiting, cancelling, and failing."""
import re
import time
import harness

S = harness.setup()

import kodistub
import xbmc
from lib import download_queue as q

SRC = (harness.ADDON / "lib" / "download_queue.py").read_text(encoding="utf-8")


def fresh(lanes=1):
    kodistub._WINDOW_PROPS.clear()
    q._last_beat = (0, -1)
    S["download_lanes"] = str(lanes)


def queue_up(*entries):
    """Put waiters in the line the way a real one arrives: beating."""
    for entry in entries:
        q._wait_beat(entry["id"])
    q._write(q._WAITING, list(entries))


def held():
    """Who the queue says is running, by label."""
    return [r["label"] for r in q.running()]


print("=== the first caller takes the slot without waiting ===")
fresh()
started = time.time()
one = q.acquire("1x01 Romance Dawn")
assert one, "nobody else was downloading"
assert time.time() - started < 1, "an idle queue made it wait"
assert held() == ["1x01 Romance Dawn"], held()
assert q.waiting() == [], "it should not still be in the line it joined"
print(f"  took the slot in {(time.time() - started) * 1000:.0f} ms  OK")

print()
print("=== a second caller waits, and can be cancelled out of the line ===")
# waitForAbort returns at once in the stub, so the wait spins rather than
# sleeps; cancelling is what has to break it.
calls = {"n": 0}
real_wait = xbmc.Monitor.waitForAbort


def _wait(self, secs=0):
    calls["n"] += 1
    if calls["n"] == 3:
        q.request_cancel([q.waiting()[0]["id"]])
    assert calls["n"] < 50, "the wait never noticed the cancel"
    return False


xbmc.Monitor.waitForAbort = _wait
two = q.acquire("1x02 The Great Swordsman")
xbmc.Monitor.waitForAbort = real_wait
assert two is None, "it should not have taken a slot someone else holds"
assert held() == ["1x01 Romance Dawn"], "the first one was displaced"
assert q.waiting() == [], "a cancelled waiter stayed in the line"
print(f"  waited {calls['n']} turns, then cancelled cleanly  OK")

print()
print("=== cancel all: a waiter must never start, then stop ===")
fresh()
first = q.acquire("1x01")
# Two behind it, both cancelled while the first is still going.
queue_up({"id": "second", "label": "1x02"}, {"id": "third", "label": "1x03"})
q.request_cancel([first, "second", "third"])
q.release(first)

# "second" now reaches the front of an empty queue. Claiming before checking
# the cancel is what made it download the whole file and only then stop.
started = []
for who in ("second", "third"):
    line = [w for w in q.waiting() if w["id"] != who]
    queue_up(*([{"id": who, "label": who}] + line))
    if q.cancelled(who):
        q._leave(who)
    else:
        started.append(who)
print(f"  started anyway: {started or 'none'}")
assert not started, "a cancelled transfer still took the slot"
assert q.waiting() == [], q.waiting()

body = SRC[SRC.index("def acquire("):SRC.index("def run_percent(")]
assert body.index("if cancelled(ticket):") < body.index("_claim("),     "the slot is claimed before the cancel is noticed, so the download begins"
print("  the cancel is read before the slot is taken  OK")

print()
print("=== a row nobody is waiting on cannot survive Cancel All ===")
fresh()
running = q.acquire("1x01")
queue_up({"id": "b", "label": "1x02"}, {"id": "c", "label": "1x03"})

# Two waiters leaving at once: each writes a list it read a moment earlier, so
# the second write puts the first one back. That row belongs to no invocation,
# and pressing Cancel on it does nothing — which is what was seen.
before = q.waiting()
q._leave("b")
q._write(q._WAITING, [w for w in before if w.get("id") != "c"])   # the stale write
listed = q._read(q._WAITING, [])
print(f"  the stale write put back: {[w['label'] for w in listed]}")
assert [w["id"] for w in listed] == ["b"], "the race did not happen"
print(f"  but the queue reads:      {[w['label'] for w in q.waiting()]}")
assert q.waiting() == [], "the resurrected row is listed, and nothing can cancel it"

# And a waiter that dies without ever leaving stops being counted too.
fresh()
running = q.acquire("1x01")
queue_up({"id": "d", "label": "1x04"})
assert len(q.waiting()) == 1
q.xbmcgui.Window(q._HOME).setProperty(
    q._wait_key("d"), str(time.time() - q._WAIT_STALE - 1))
print(f"  after it stops beating:   {[w['label'] for w in q.waiting()]}")
assert q.waiting() == [], "a waiter that died still holds up the queue"
assert not q.busy() or q.running(), "busy should now be the runner alone"
q.release(running)
print("  a row with nobody behind it drops out on its own  OK")

print()
print("=== a runner put back by a stale write does not hold a slot ===")
fresh()
gone = q.acquire("1x01")
listed = q._read(q._RUNNING, [])
q.release(gone)
# Someone else's write, made from a list read before the release landed.
q._write(q._RUNNING, listed)
print(f"  the list still names: {q._read(q._RUNNING, [])}")
assert q.running() == [], "a finished transfer was resurrected and blocks a slot"
assert not q.busy()
next_one = q.acquire("1x02")
assert next_one, "nobody could download again after one lost write"
q.release(next_one)
print("  its own row is gone, so the list heals itself  OK")

print("=== releasing hands the slot to whoever is next ===")
fresh()
one = q.acquire("1x01 Romance Dawn")
q.release(one)
assert q.running() == [], "the slot is still held"
assert not q.busy()
three = q.acquire("1x03 Morgan versus Luffy")
assert three and held() == ["1x03 Morgan versus Luffy"]
print("  the next caller went straight through  OK")

print()
print("=== a cancel sticks until the job ends ===")
q.request_cancel([three])
assert q.cancelled(three), "the running transfer was not told"
assert q.cancelled(three), "asking twice cleared it, so a season cannot see it"
q.release(three)
assert not q.cancelled(three), "the flag outlived the job it belonged to"
print("  read twice, cleared on release  OK")

print()
print("=== a runner that stopped beating is stepped over ===")
fresh()
kodistub._WINDOW_PROPS.setdefault(10000, {})[q._run_key("deadbeef")] = (
    harness.json.dumps({"id": "deadbeef", "label": "killed mid-download",
                        "pct": 40, "beat": time.time() - q._STALE - 5}))
q._write(q._RUNNING, ["deadbeef"])
assert q.running() == [], "a dead runner still blocks the slot"
four = q.acquire("1x04 Luffy's Past")
assert four, "nobody could ever download again after one crash"
# And the dead name goes with the next release, or the list only ever grows.
q.release(four)
assert q._read(q._RUNNING, []) == [], q._read(q._RUNNING, [])
assert not q.xbmcgui.Window(q._HOME).getProperty(q._run_key("deadbeef")),     "its row was left behind for every later session to read"
print(f"  took over from a runner {q._STALE + 5}s silent, and swept it  OK")

print()
print("=== the beat is throttled, not written per chunk ===")
fresh()
five = q.acquire("1x05")
writes = {"n": 0}
real_set = kodistub.Window.setProperty


def _count(self, key, value):
    if key.startswith("onepace.dl.run."):
        writes["n"] += 1
    real_set(self, key, value)


kodistub.Window.setProperty = _count
for pct in [7] * 200:
    q.beat(five, pct)
kodistub.Window.setProperty = real_set
assert writes["n"] == 1, f"the same percentage was written {writes['n']} times"
print("  200 chunks at 7% wrote once  OK")

print()
print("=== nothing here is kept on disk ===")
assert "xbmcvfs" not in SRC, "a file lock would outlive the session that made it"
assert "Window(_HOME)" in SRC
print("  the queue lives in window properties, so Kodi restarting clears it  OK")

print()
print("=== what the manager window is given to draw ===")
fresh()
alpha = q.acquire("6x01 Arlong Park 01")
q.beat(alpha, 42)
queue_up({"id": "later", "label": "6x02 Arlong Park 02"})
rows = q.snapshot()
for row in rows:
    print(f"  {row['name']:<22} {row['pct']:>3}%  {row['status']}")
assert [r["status"] for r in rows] == ["Downloading", "Waiting"]
assert [r["kind"] for r in rows] == ["running", "waiting"]
assert rows[0]["pct"] == 42 and rows[1]["pct"] == 0
assert [r["ticket"] for r in rows] == [alpha, "later"], "no ticket, nothing to cancel"

print()
print("=== the numbers it last reported, until it stops reporting them ===")
fresh()
job = q.acquire("1x05 Baratie 05", detail="One Pace")
q.beat(job, 61, "412 MB of 1.3 GB  ·  8.2 MB/s  ·  2 min left")
row = q.snapshot()[0]
print(f"  {row['detail']}")
assert "8.2 MB/s" in row["detail"] and "One Pace" in row["detail"], row

# A speed from thirty seconds ago is a lie; a transfer gone quiet is not.
mine = q._run_row(job)
mine["beat"] = time.time() - 30
q._write_run(job, mine)
row = q.snapshot()[0]
print(f"  thirty seconds later: {row['detail']}")
assert "Stalled" in row["detail"], row
assert "MB/s" not in row["detail"], "it kept claiming a speed it no longer had"
# Still the running transfer, so the window keeps drawing it.
assert row["status"] == "Downloading" and row["pct"] == 61

print()
print("=== anyone waiting is told where they are in the line ===")
fresh()
q.acquire("1x05 Baratie 05")
queue_up({"id": "b", "label": "1x06"}, {"id": "c", "label": "1x07"})
places = [r["detail"] for r in q.snapshot()[1:]]
print(f"  {places}")
assert places == ["1 in line", "2 in line"], places

print()
print("=== a season row says what cancelling it would stop ===")
fresh()
job = q.acquire("Season 6", total=12)
q.on_item(job, "6x03 Arlong Park 03", 3)
q.beat(job, 55)
row = q.snapshot()[0]
print(f"  {row['name']}  |  {row['detail']}  |  {row['pct']}%")
assert row["name"] == "Season 6", "the episode overwrote the season it belongs to"
assert "3 of 12" in row["detail"] and "6x03 Arlong Park 03" in row["detail"]
# Two episodes in, half way through the third: the bar belongs to the run.
assert row["pct"] == 21, f"the bar showed the episode's own 55%, not {row['pct']}"

# One episode on its own must not be dressed up as a run of many, but its
# filename does not say which series it is, so the band would sit half empty.
fresh()
q.acquire("1x01 Romance Dawn", detail="One Pace")
solo = q.snapshot()[0]
print(f"  {solo['name']}  |  {solo['detail']}")
assert solo["detail"] == "One Pace", solo
assert "of" not in solo["detail"], "a single download read like a run of many"

# And if there is no series to name, the skin closes the gap itself.
assert 'condition="String.IsEmpty(Window(Home).Property(pp.dl.detail))"' in (
    harness.ADDON / "resources" / "skins" / "Default" / "1080i"
    / "downloads_manager.xml").read_text(encoding="utf-8"),     "an empty detail line would leave the name stranded at the top"
print("  a single episode names its series instead  OK")

print()
print("=== a run's bar fills once, instead of resetting every episode ===")
fresh()
job = q.acquire("Season 6", total=12)
climbing = []
for index in (1, 6, 12):
    q.on_item(job, f"6x{index:02d}", index)
    for pct in (0, 50, 100):
        q._last_beat = (0, -1)
        q.beat(job, pct)
        climbing.append(q.snapshot()[0]["pct"])
print(f"  episodes 1, 6 and 12 at 0/50/100%: {climbing}")
assert climbing == sorted(climbing), "the bar went backwards mid-run"
assert climbing[0] == 0 and climbing[-1] == 100, climbing
# What the dialog draws has to be the run as well, not the last episode.
q.publish()
assert q.xbmcgui.Window(q._HOME).getProperty("pp.dl.percent") == "100"

# A run of one is a single episode, and shows its own progress.
fresh()
solo_job = q.acquire("1x01 Romance Dawn")
q.beat(solo_job, 42)
assert q.snapshot()[0]["pct"] == 42, "a lone download was scaled like a run"
assert q.run_of(solo_job) == (), "a lone download read as a run of many"
print("  and a single download is left alone  OK")

print()
print("=== the background bar is told the run, not the episode ===")
DSRC = (harness.ADDON / "lib" / "downloads.py").read_text(encoding="utf-8")
transfer = DSRC[DSRC.index("def _transfer("):DSRC.index('# Not "Subs"')]
assert 'progress.update(percent, "Downloading", said)' in transfer,     "a single episode should still be headed plainly"
# The bar has to outlive the bytes: subtitles and artwork are fetched after
# the file is in place, and it used to vanish and leave a silent gap.
assert "progress.close()" not in transfer,     "the bar closes before the work that follows it is done"
for step in ('show(100, "Subtitles")', 'show(100, "Artwork")'):
    assert step in transfer, f"{step} would run with nothing on the screen"
# Every other update went through show(), or the season heading it just
# wrote is overwritten four times a second and never read.
stray = [line.strip() for line in transfer.splitlines()
         if "progress.update(" in line and "percent, " not in line
         and "run_percent(" not in line]
print(f"  updates that bypass show(): {stray or 'none'}")
assert not stray, stray

ESRC = (harness.ADDON / "lib" / "episode_routes.py").read_text(encoding="utf-8")
assert "download_queue.run_percent(index, len(chosen), 0)" in ESRC,     "the run's own bar and the episode's disagree on where the run is"
print("  one sum, used by the run and by each episode in it  OK")

print()
print("=== more than one at a time, up to what the viewer asked for ===")
for asked, expect in (("", 1), ("0", 1), ("1", 1), ("3", 3), ("4", 4),
                      ("9", 4), ("two", 1)):
    S["download_lanes"] = asked
    got = q.lanes()
    print(f"  setting {asked!r:>6} -> {got} lane(s)")
    assert got == expect, (asked, got, expect)

fresh(lanes=2)
a = q.acquire("1x01")
b = q.acquire("1x02")
assert a and b, "the second one waited even though two lanes were allowed"
assert held() == ["1x01", "1x02"], held()
# And the third waits, rather than splitting the line three ways.
calls["n"] = 0
xbmc.Monitor.waitForAbort = _wait


class _Bar:
    said = []

    def update(self, pct, head, text):
        self.said.append(text)


c = q.acquire("1x03", _Bar())
xbmc.Monitor.waitForAbort = real_wait
assert c is None, "a third started with only two lanes open"
assert len(q.running()) == 2, held()
print(f"  two lanes: {held()}, the third waited  OK")
# What it tells the viewer: both lanes are in front of it, not just one.
print(f"  it was told: {_Bar.said[0]!r}")
assert _Bar.said[0] == "2 ahead — 1x03", _Bar.said

print()
print("=== two at once never lose each other's progress ===")
q._last_beat = (0, -1)
q.beat(a, 20, "100 MB of 500 MB", 2 * 1024 ** 2)
q._last_beat = (0, -1)
q.beat(b, 60, "300 MB of 500 MB", 3 * 1024 ** 2)
rows = [r for r in q.snapshot() if r["kind"] == "running"]
for row in rows:
    print(f"  {row['name']:<8} {row['pct']:>3}%  {row['detail']}")
assert [r["pct"] for r in rows] == [20, 60], "one runner overwrote the other"
assert "100 MB" in rows[0]["detail"] and "300 MB" in rows[1]["detail"], rows
# Each writes a property of its own, which is what makes that impossible.
assert "_run_key(ticket)" in SRC and "def _run_key(" in SRC

print()
print("=== the header counts them and says nothing it cannot mean ===")
q.publish()
window = q.xbmcgui.Window(q._HOME)
summary = (window.getProperty("pp.dl.name"), window.getProperty("pp.dl.detail"),
           window.getProperty("pp.dl.percent"))
print(f"  {summary}")
# A mean of 20 and 60 is 40, which weighs a 4 GB episode and a 300 MB one
# the same, and falls to the survivor's own figure the moment one lands.
assert summary == ("2 downloading", "5.0 MB/s", ""), summary
assert window.getProperty("pp.dl.live") == "2", "the header would undercount"
print("  no blended percentage, so the bar has nothing to fall back from  OK")
q.release(b)
q.publish()
after = window.getProperty("pp.dl.percent")
print(f"  one left: {window.getProperty('pp.dl.name')!r} at {after}%")
assert window.getProperty("pp.dl.name") == "1x01", "it kept summarising one row"
assert after == "20", after
q.release(a)

print()
print("=== a row keeps its own lane, so the skin reads the right one ===")
fresh(lanes=2)
one = q.acquire("6x05", detail="[RD] One Pace")
two = q.acquire("6x06", detail="[RD] One Pace")
lanes_out = {r["ticket"]: r["slot"] for r in q.snapshot()}
print(f"  handed out: {sorted(lanes_out.values())}")
assert sorted(lanes_out.values()) == [1, 2], lanes_out

window = q.xbmcgui.Window(q._HOME)
q._last_beat = (0, -1)
q.beat(one, 40, "200 MB of 500 MB", 2 * 1024 ** 2)
q._last_beat = (0, -1)
q.beat(two, 70, "280 MB of 400 MB", 2 * 1024 ** 2)
live = [window.getProperty(f"pp.dl.{n}.percent") for n in (1, 2, 3, 4)]
print(f"  what the skin reads: {live}")
assert live == ["40", "70", "", ""], live
assert window.getProperty("pp.dl.running") == "2", "the rows would draw nothing"
assert "200 MB" in window.getProperty("pp.dl.1.detail")
# The list is drawn once when the window opens and never again, so the one
# still going must not start reading the lane the finished one had.
q.release(one)
q.publish()
after = {r["ticket"]: r["slot"] for r in q.snapshot()}
print(f"  the first lands; the other held lane {after[two]}")
assert after[two] == lanes_out[two], "the row the list drew now reads the wrong lane"
assert window.getProperty("pp.dl.1.percent") == "", "a transfer that is over still draws"
assert window.getProperty("pp.dl.2.percent") == "70", "the survivor's row went blank"
assert window.getProperty("pp.dl.running") == "1",     "the header draws the only transfer, and the row must not draw it too"
three = q.acquire("6x07")
assert [r["slot"] for r in q.snapshot() if r["ticket"] == three] == [1],     "the lane the finished one left was not reused"
q.release(two)
q.release(three)
assert [window.getProperty(f"pp.dl.{n}.percent") for n in (1, 2)] == ["", ""],     "a lane left drawing with nothing downloading"
print("  it keeps its lane, and the freed one is handed out again  OK")

print()
print("=== the one background bar goes to whoever started first ===")
fresh(lanes=2)
first = q.acquire("1x01")
second = q.acquire("1x02")
print(f"  first drawn by the one that started first: {q.leads(first)}")
print(f"  and not by the other:                      {q.leads(second)}")
assert q.leads(first) and not q.leads(second),     "two background bars, and Kodi swaps between them every two seconds"
q.release(first)
print(f"  it lands, so the other takes the bar over: {q.leads(second)}")
assert q.leads(second), "the one still going would be left with no bar at all"
q.release(second)
assert not q.leads(second), "a bar for a transfer that is over"

print()
print("=== two finishing together take the index one at a time ===")
fresh(lanes=2)
one_of_two = q.acquire("1x01")
other = q.acquire("1x02")
order = []
with q.index_turn():
    order.append("first in")
    mine = q._read(q._TURN, {})
    assert mine.get("who"), "nothing was claimed, so the second would walk in"
    order.append("first out")
assert q._read(q._TURN, {}) == {}, "the turn was never given back"

# A turn an invocation died holding is stepped over, not waited on.
q._write(q._TURN, {"who": "deadbeef", "at": time.time() - q._TURN_STALE - 1})
with q.index_turn():
    assert q._read(q._TURN, {}).get("who") not in ("deadbeef", None),         "a crash would lock the index until Kodi restarted"

# With one lane nothing can race, and the turn costs a real wait each
# time, so the setting turns it off rather than counting what is running:
# that count comes from a list that can lose a write of its own.
S["download_lanes"] = "1"
with q.index_turn():
    assert q._read(q._TURN, {}) == {}, "a single transfer waited on itself"
assert "len(running())" not in SRC[SRC.index("def index_turn("):SRC.index("def failed(")],     "whether the turn is taken must not depend on a count that can be wrong"
# A rescan writes the whole index once rather than a row at a time, which
# is what kept the turn from costing it a wait per file.
assert "remember_into(data, entry[" in (
    harness.ADDON / "lib" / "downloads.py").read_text(encoding="utf-8"),     "a rescan takes a turn for every file it adopts"
q.release(one_of_two)
q.release(other)
print(f"  {order}, and a dead holder is stepped over  OK")
DL = (harness.ADDON / "lib" / "downloads.py").read_text(encoding="utf-8")
assert DL.count("with download_queue.index_turn():") == 2,     "an index write a transfer makes can still lose another transfer's episode"

print()
print("=== a failure leaves a row, and the row can be pressed again ===")
fresh()
q.record_failure("6x05 - Arlong Park.mkv", "The connection dropped",
                 {"video_url": "https://x/f.mkv", "episode_id": "pp_1"})
rows = q.snapshot()
print(f"  {rows[0]['name']}  |  {rows[0]['detail']}  |  {rows[0]['status']}")
assert len(rows) == 1 and rows[0]["kind"] == "failed", rows
assert rows[0]["detail"] == "The connection dropped"
assert "Failed" in rows[0]["status"] and "[COLOR" in rows[0]["status"]
# A failure is not a transfer: nothing should wait on it, and the header
# counts what is moving rather than what has stopped.
assert not q.busy(), "Rescan and Import would refuse to run for ever"
q.publish()
# Rebound: fresh() hands out a new store, and the old handle points at the last.
window = q.xbmcgui.Window(q._HOME)
assert window.getProperty("pp.dl.count") == "1", "the list would not be drawn"
assert window.getProperty("pp.dl.live") == "0", "it would read as in flight"

row_id = rows[0]["ticket"]
again = q.retry_for(row_id)
print(f"  retrying gives back: {sorted(again)}")
assert again["episode_id"] == "pp_1", again
assert q.failed() == [], "the row stayed after it had been taken"
assert q.retry_for(row_id) == {}, "it could be retried twice over"

print()
print("=== the same episode failing twice is still one row ===")
fresh()
for reason in ("The connection dropped", "Download ended early, nothing kept"):
    q.record_failure("6x05 - Arlong Park.mkv", reason, {"episode_id": "pp_1"})
q.record_failure("6x06 - Arlong Park.mkv", "The connection dropped", {})
print(f"  {[(r['label'], r['reason']) for r in q.failed()]}")
assert len(q.failed()) == 2, q.failed()
assert q.failed()[0]["label"] == "6x06 - Arlong Park.mkv", "newest first"
second_go = next(r for r in q.failed() if r["label"] == "6x05 - Arlong Park.mkv")
assert second_go["reason"] == "Download ended early, nothing kept",     "it kept the first reason, not what went wrong last time"

# And one that finally arrives has nothing left to say.
q.forget_label("6x05 - Arlong Park.mkv")
assert [r["label"] for r in q.failed()] == ["6x06 - Arlong Park.mkv"], q.failed()
assert q.forget_failure() == 1, "Clear All left rows behind"
assert q.failed() == []
assert q.forget_failure() == 0, "clearing an empty list wrote anyway"
print("  a success clears its own, and Clear All takes the rest  OK")

print()
print("=== only so many are kept, so a bad night cannot fill the window ===")
fresh()
for number in range(q._KEEP_FAILED + 5):
    q.record_failure(f"6x{number:02d}.mkv", "The connection dropped", {})
print(f"  {q._KEEP_FAILED + 5} failures -> {len(q.failed())} rows kept")
assert len(q.failed()) == q._KEEP_FAILED
assert q.failed()[0]["label"] == f"6x{q._KEEP_FAILED + 4:02d}.mkv", "oldest first"

print()
print("=== the manager leaves the moving parts to the skin ===")
MSRC = (harness.ADDON / "lib" / "downloads_manager.py").read_text(encoding="utf-8")
# A control may only be touched from the thread Kodi calls us on. Doing it
# from a timer thread corrupts the render, so there is no timer at all.
assert "threading" not in MSRC, "a background thread must not touch a control"
assert "setPercent(" not in MSRC, "driving the bar from python needs a thread"
assert "def _sync(" in MSRC, "nothing would ever catch the list up"
# A retry starts a download, and this window is holding its own invocation.
assert "RunPlugin(" in MSRC and "retry_download" in MSRC,     "a download started from inside the dialog would have nothing drawing it"
assert "download" in MSRC[MSRC.index("def _failed_row("):MSRC.index("def _cancel_all(")]
ROUTER = (harness.ADDON / "lib" / "router.py").read_text(encoding="utf-8")
assert '"retry_download"' in ROUTER, "Try again would open the root menu"

skin = (harness.ADDON / "resources" / "skins" / "Default" / "1080i"
        / "downloads_manager.xml").read_text(encoding="utf-8")
assert 'type="progress"' not in skin, "a progress control can only be driven from python"
steps = skin.count("Integer.IsGreaterOrEqual(Window(Home).Property(pp.dl.percent)")
assert steps >= 10, f"only {steps} steps, the bar would jump"
print(f"  the bar is {steps} skin-drawn steps, no control touched from python  OK")
# Each row draws its own, which is why the header needs no average at all.
# Read from the lane, not from the item: a modal window gets no tick to put
# anything new in a list item, so an item's own percent never moves.
assert "ListItem.Property(percent)" not in skin,     "a row would show the figure it had when the window opened, and stop there"
for layout in ("itemlayout", "focusedlayout"):
    part = skin[skin.index(f"<{layout} "):skin.index(f"</{layout}>")]
    for lane in range(1, q._MOST_LANES + 1):
        mine = f"String.IsEqual(ListItem.Property(slot),{lane})"
        lit = part.count(f"{mine} + Integer.IsGreaterOrEqual("
                         f"Window(Home).Property(pp.dl.{lane}.percent)")
        # One transfer is drawn by the header, so the row leaves it alone;
        # past one the header has no figure and every row draws its own.
        assert part.count(f"pp.dl.{lane}.percent") == part.count(
            "Integer.IsGreater(Window(Home).Property(pp.dl.running),1)")             // q._MOST_LANES, f"{layout} lane {lane} would draw the bar twice"
        assert lit == steps, f"{layout} lane {lane}: {lit} steps, not {steps}"
        assert f"$INFO[Window(Home).Property(pp.dl.{lane}.detail)]" in part,             f"{layout} lane {lane} would show a frozen speed"
    assert "<visible>!String.IsEqual(ListItem.Property(kind),running)</visible>" in part,         "a running row would show its own frozen detail as well as the live one"
assert "String.IsEqual(ListItem.Property(kind),running)" in skin,     "a waiting or failed row would carry an empty bar"
rows = steps * q._MOST_LANES
# Hidden rather than nought: an empty bar beside "2 downloading" reads as
# a download that is not moving.
assert skin.count("!String.IsEmpty(Window(Home).Property(pp.dl.percent))") == 2,     "the header bar and its label stay up with nothing true to show"
print(f"  and {rows // 2} steps on every row of the queue  OK")

# What the skin reads, the queue has to write.
reads = set(re.findall(r"Window\(Home\)\.Property\((pp\.dl\.[a-z]+)\)", skin))
writes = set(re.findall(r'setProperty\("(pp\.dl\.[a-z]+)"', SRC))
print(f"  skin reads {sorted(reads)}")
assert reads <= writes, f"the skin reads what nothing sets: {sorted(reads - writes)}"

print()
print("all assertions passed")
