"""What is downloading, what is waiting its turn, and what went wrong."""
import contextlib
import json
import time
import uuid

import xbmc
import xbmcgui

from .utils import get_setting, log

_HOME = 10000
_RUNNING = "onepace.dl.running"
_WAITING = "onepace.dl.waiting"
_CANCEL = "onepace.dl.cancel"
_FAILED = "onepace.dl.failed"
_TURN = "onepace.dl.turn"
# A write to any of these changes what the manager draws.
_DRAWN = (_RUNNING, _WAITING, _FAILED)

# A runner that stopped beating this long ago died without tidying up.
_STALE = 90
# A waiter beats every time round its loop, so this is many turns of silence.
_WAIT_STALE = 15
# A transfer that has not said anything for this long is not moving.
_QUIET = 10
# Two can read a free slot, so the winner is who it still names.
_SETTLE = 0.15
# More than this and the connection is split too many ways to help.
_MOST_LANES = 4
# Failures kept, so a bad night does not fill the window with rows.
_KEEP_FAILED = 10
# A turn at the index nobody gave back was held by an invocation that died.
_TURN_STALE = 30
# Rather go ahead unprotected than leave a finished download unrecorded.
_TURN_WAIT = 10.0
_RED = "FFE05252"

_last_beat = (0, -1)


def _read(key, empty):
    raw = xbmcgui.Window(_HOME).getProperty(key)
    if not raw:
        return empty
    try:
        return json.loads(raw)
    except ValueError:
        return empty


def _write(key, value):
    # default=str: a failed row carries the stream it was for, and one odd
    # value in it must not take the download down with it.
    xbmcgui.Window(_HOME).setProperty(key, json.dumps(value, default=str))
    if key in _DRAWN:
        publish()


def lanes():
    """How many transfers the viewer will have running at once."""
    try:
        asked = int(get_setting("download_lanes") or 1)
    except (TypeError, ValueError):
        asked = 1
    return max(1, min(asked, _MOST_LANES))


def speed_line(rate):
    """Bytes a second, in the unit a person would have chosen."""
    return (f"{rate / 1024 ** 2:.1f} MB/s" if rate >= 1024 ** 2
            else f"{rate / 1024:.0f} KB/s")


def _run_key(ticket):
    """Each runner writes its own, so two can never lose the other's work."""
    return f"onepace.dl.run.{ticket}"


def _run_row(ticket):
    return _read(_run_key(ticket), {})


def _write_run(ticket, row):
    xbmcgui.Window(_HOME).setProperty(_run_key(ticket), json.dumps(row))
    publish()


def _drop_run(ticket):
    """Our own row, and any a crash left behind: the list grows otherwise."""
    window, now, kept = xbmcgui.Window(_HOME), time.time(), []
    window.clearProperty(_run_key(ticket))
    for other in _read(_RUNNING, []):
        if other == ticket:
            continue
        row = _run_row(other)
        if row and now - row.get("beat", 0) <= _STALE:
            kept.append(other)
        elif row:
            window.clearProperty(_run_key(other))
            log(f"[queue] let go of {row.get('label')!r}, silent for too long")
    _write(_RUNNING, kept)


def running():
    """The transfers in flight, in the order they started."""
    live, seen = [], set()
    for ticket in _read(_RUNNING, []):
        if ticket in seen:
            continue
        seen.add(ticket)
        row = _run_row(ticket)
        # One that finished can be put back by a write someone else had
        # already read. Its own row is gone, so the list heals itself
        # instead of holding a slot nobody is using.
        if row and time.time() - row.get("beat", 0) <= _STALE:
            live.append(row)
    return live


def leads(ticket):
    """Whether this transfer is the one to draw the background bar.

    Kodi swaps between two of its own background bars every two seconds,
    so only the transfer that started first puts one up, and the next one
    takes it over when that one is done.
    """
    live = running()
    return bool(live) and live[0].get("id") == ticket


def publish():
    """Flat properties for the skin to read.

    A control may only be touched from the thread Kodi calls us on, so
    the skin binds to these and redraws itself.
    """
    live = running()
    if len(live) > 1:
        # No one number is true for several at once: a mean ignores how big
        # each one is, and it falls back when one of them lands. Each row
        # carries its own, and the header only says how many there are.
        rate = sum(row.get("rate") or 0 for row in live)
        name = f"{len(live)} downloading"
        detail = speed_line(rate) if rate > 0 else ""
        pct = ""
    elif live:
        row = _row_of(live[0])
        name, detail, pct = row["name"], row["detail"], row["pct"]
    else:
        name, detail, pct = "", "", 0
    rows = snapshot()
    window = xbmcgui.Window(_HOME)
    window.setProperty("pp.dl.name", name)
    window.setProperty("pp.dl.detail", detail)
    window.setProperty("pp.dl.percent", str(pct))
    # Every row, so the list draws; then only the ones actually moving,
    # because a row for something that failed is not in flight.
    window.setProperty("pp.dl.count", str(len(rows)))
    window.setProperty("pp.dl.live",
                       str(len([r for r in rows if r["kind"] != "failed"])))
    # The header draws the one transfer itself; past that the rows do, so
    # the same bar is never on the screen twice.
    window.setProperty("pp.dl.running", str(len(live)))
    # A list item's own properties are only ever what python last put there,
    # and a modal window gets no tick to put anything new. These the skin
    # reads for itself, so a row moves without being redrawn.
    for lane in range(1, _MOST_LANES + 1):
        row = next((r for r in rows
                    if r["kind"] == "running" and r["slot"] == lane), {})
        window.setProperty(f"pp.dl.{lane}.name", row.get("name", ""))
        window.setProperty(f"pp.dl.{lane}.detail", row.get("detail", ""))
        window.setProperty(f"pp.dl.{lane}.percent",
                           str(row["pct"]) if row else "")


def _wait_key(ticket):
    return f"onepace.dl.wait.{ticket}"


def _wait_beat(ticket):
    """Kept in a property of its own, not in the shared list."""
    xbmcgui.Window(_HOME).setProperty(_wait_key(ticket), str(time.time()))


def waiting():
    live, now = [], time.time()
    for entry in _read(_WAITING, []):
        raw = xbmcgui.Window(_HOME).getProperty(_wait_key(entry.get("id", "")))
        try:
            beat = float(raw)
        except ValueError:
            beat = 0.0
        if now - beat <= _WAIT_STALE:
            live.append(entry)
        else:
            log(f"[queue] dropping {entry.get('label')!r}, nothing is waiting on it")
    return live


def busy():
    """Whether anything is downloading or about to. A failure is neither."""
    return bool(running()) or bool(waiting())


def _leave(ticket):
    xbmcgui.Window(_HOME).clearProperty(_wait_key(ticket))
    _write(_WAITING, [w for w in waiting() if w.get("id") != ticket])
    _write(_CANCEL, [x for x in _read(_CANCEL, []) if x != ticket])


def _free_lane(others):
    """The lowest lane nobody holds.

    Held for as long as the transfer runs, rather than counted off the
    running list: a row the skin is drawing must not change which lane it
    reads because something ahead of it finished.
    """
    taken = {row.get("lane") for row in others}
    for lane in range(1, _MOST_LANES + 1):
        if lane not in taken:
            return lane
    return _MOST_LANES


def _claim(ticket, row, monitor):
    """Take a slot, and make sure we really have it before downloading."""
    # Our own row first: anything the list names has to be readable at once.
    _write_run(ticket, row)
    held = _read(_RUNNING, [])
    if ticket not in held:
        held.append(ticket)
        _write(_RUNNING, held)
    monitor.waitForAbort(_SETTLE)
    live = running()
    if ticket in [r["id"] for r in live][:lanes()]:
        row["lane"] = _free_lane([r for r in live if r.get("id") != ticket])
        _write_run(ticket, row)
        return True
    # Someone else got there first: leave no row and no claim behind.
    _drop_run(ticket)
    return False


def acquire(label, progress=None, total=1, detail=""):
    """Take a download slot, waiting behind anyone already in line."""
    ticket = uuid.uuid4().hex[:8]
    monitor = xbmc.Monitor()
    while True:
        # Before joining the line, or the entry reads as abandoned at once.
        _wait_beat(ticket)
        line = waiting()
        if ticket not in [w.get("id") for w in line]:
            line.append({"id": ticket, "label": label})
            _write(_WAITING, line)
            continue
        if cancelled(ticket):
            _leave(ticket)
            log(f"[queue] {label!r} was cancelled before it started")
            return None
        room = lanes() - len(running())
        if room > 0 and ticket in [w.get("id") for w in line[:room]]:
            if _claim(ticket, {"id": ticket, "label": label, "pct": 0,
                               "total": total, "index": 1, "now": detail,
                               "rate": 0, "beat": time.time()}, monitor):
                _leave(ticket)
                return ticket
            continue
        # Everything running, plus whoever is in front in the line: with
        # two lanes open, the one at the front still has two ahead of it.
        ahead = len(running()) + [w.get("id") for w in line].index(ticket)
        if progress:
            progress.update(0, "Waiting to download",
                            f"{ahead} ahead — {label}")
        if monitor.waitForAbort(1):
            _leave(ticket)
            return None


def run_percent(index, total, pct):
    """A run's own progress, so the bar fills once instead of per episode."""
    place = max(1, index) - 1 + max(0, min(pct, 100)) / 100.0
    return max(0, min(int(place * 100 / max(1, total)), 100))


def run_of(ticket):
    """(index, total, label) while a run of many is going, or () otherwise."""
    row = _run_row(ticket)
    if row.get("id") != ticket:
        return ()
    total = row.get("total") or 1
    if total <= 1:
        return ()
    return row.get("index") or 1, total, row.get("label", "")


def _row_of(row):
    """One transfer in flight, as the manager wants to draw it."""
    total = row.get("total") or 1
    detail = row.get("now") or ""
    pct = row.get("pct") or 0
    if total > 1:
        # A season: say which episode, and how far through the run it is.
        place = f"{row.get('index') or 1} of {total}"
        detail = f"{place}  ·  {detail}" if detail else place
        pct = run_percent(row.get("index") or 1, total, pct)
    # What it said last, unless it has not said anything for a while:
    # a frozen speed reads as a lie, where "Stalled" reads as the truth.
    line = row.get("line") or ""
    if time.time() - row.get("beat", 0) > _QUIET:
        line = "Stalled"
    if line:
        detail = f"{detail}  ·  {line}" if detail else line
    return {"ticket": row.get("id", ""), "name": row.get("label", ""),
            "detail": detail, "pct": pct, "status": "Downloading",
            "kind": "running", "slot": row.get("lane") or 1}


def snapshot():
    """Rows for the manager: what runs, what waits, and what went wrong."""
    rows = [_row_of(row) for row in running()]
    for index, entry in enumerate(waiting(), 1):
        rows.append({"ticket": entry.get("id", ""),
                     "name": entry.get("label", ""),
                     "detail": f"{index} in line" if rows else "",
                     "pct": 0, "status": "Waiting", "kind": "waiting",
                     "slot": 0})
    for entry in failed():
        rows.append({"ticket": entry.get("id", ""),
                     "name": entry.get("label", ""),
                     "detail": entry.get("reason", ""), "pct": 0,
                     "status": f"[COLOR {_RED}]Failed[/COLOR]",
                     "kind": "failed", "slot": 0})
    return rows


def beat(ticket, pct, line="", rate=0):
    """Keep the slot alive and say how far along it is."""
    global _last_beat
    now = time.time()
    # Once a second: each write redraws the manager, and nobody reads faster.
    if now - _last_beat[0] < 1:
        return
    row = _run_row(ticket)
    if row.get("id") != ticket:
        return
    row.update(pct=pct, line=line, rate=rate, beat=now)
    _write_run(ticket, row)
    _last_beat = (now, pct)


def on_item(ticket, name, index):
    """A season keeps one slot across many episodes; this says which one."""
    row = _run_row(ticket)
    if row.get("id") == ticket:
        row.update(now=name, index=index, pct=0, beat=time.time())
        _write_run(ticket, row)


def release(ticket):
    _drop_run(ticket)
    _leave(ticket)
    publish()


def cancelled(ticket):
    """Whether this transfer was asked to stop."""
    return ticket in _read(_CANCEL, [])


def request_cancel(tickets):
    _write(_CANCEL, sorted(set(_read(_CANCEL, [])) | set(tickets)))
    log(f"[queue] asked {len(tickets)} transfer(s) to stop")


@contextlib.contextmanager
def index_turn():
    """A turn at the downloads index, one transfer at a time.

    Two that finish together each read the index, add their own row and
    write it back, and the second write drops the first one's episode.
    With one lane that cannot happen, and every other job that touches the
    index waits for the transfers to end, so nothing is taken then.
    """
    # The setting, and nothing else. Counting what is running looks cheaper,
    # but the count comes from a list that can itself lose a write, and then
    # neither transfer takes a turn and both write over each other.
    if lanes() <= 1:
        yield
        return
    token = uuid.uuid4().hex[:8]
    monitor = xbmc.Monitor()
    waited = 0.0
    while True:
        held = _read(_TURN, {})
        if not held or time.time() - held.get("at", 0) > _TURN_STALE:
            _write(_TURN, {"who": token, "at": time.time()})
            monitor.waitForAbort(_SETTLE)
            if _read(_TURN, {}).get("who") == token:
                break
        if waited >= _TURN_WAIT:
            log("[queue] took the index without waiting any longer", xbmc.LOGWARNING)
            token = ""
            break
        monitor.waitForAbort(0.1)
        waited += 0.1
    try:
        yield
    finally:
        if token and _read(_TURN, {}).get("who") == token:
            xbmcgui.Window(_HOME).clearProperty(_TURN)


def failed():
    """What went wrong, newest first, until it is retried or dismissed."""
    return _read(_FAILED, [])


def record_failure(label, reason, retry=None):
    """Keep a row for a download that did not finish, so it can be tried again."""
    # One row per episode: three goes at the same one is still one failure.
    rows = [r for r in failed() if r.get("label") != label]
    rows.insert(0, {"id": uuid.uuid4().hex[:8], "label": label,
                    "reason": reason, "retry": retry or {}})
    _write(_FAILED, rows[:_KEEP_FAILED])
    log(f"[queue] kept a failed row for {label!r}: {reason}")


def retry_for(row_id):
    """What a failed row needs to be tried again, and let the row go."""
    for row in failed():
        if row.get("id") == row_id:
            forget_failure(row_id)
            return row.get("retry") or {}
    return {}


def forget_failure(row_id=""):
    """One failed row, or every one of them. Returns how many went."""
    rows = failed()
    kept = [r for r in rows if r.get("id") != row_id] if row_id else []
    if len(kept) != len(rows):
        _write(_FAILED, kept)
    return len(rows) - len(kept)


def forget_label(label):
    """A row for an episode that has since arrived has nothing left to say."""
    rows = failed()
    kept = [r for r in rows if r.get("label") != label]
    if len(kept) != len(rows):
        _write(_FAILED, kept)
