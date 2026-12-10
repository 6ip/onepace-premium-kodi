"""One transfer at a time, so a second Download waits instead of racing."""
import json
import time
import uuid

import xbmc
import xbmcgui

from .utils import log

_HOME = 10000
_HOLDER = "onepace.dl.holder"
_WAITING = "onepace.dl.waiting"
_CANCEL = "onepace.dl.cancel"

# A holder that stopped beating this long ago died without tidying up.
_STALE = 90
# A waiter beats every time round its loop, so this is many turns of silence.
_WAIT_STALE = 15
# A transfer that has not said anything for this long is not moving.
_QUIET = 10
# Two can read an empty slot, so the winner is who it still names.
_SETTLE = 0.15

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
    xbmcgui.Window(_HOME).setProperty(key, json.dumps(value))
    if key in (_HOLDER, _WAITING):
        publish()


def publish():
    """Flat properties for the skin to read.

    A control may only be touched from the thread Kodi calls us on, so
    the skin binds to these and redraws itself.
    """
    rows = snapshot()
    running = rows[0] if rows and rows[0]["status"] == "Downloading" else None
    window = xbmcgui.Window(_HOME)
    window.setProperty("pp.dl.name", running["name"] if running else "")
    window.setProperty("pp.dl.detail", running["detail"] if running else "")
    window.setProperty("pp.dl.percent", str(running["pct"]) if running else "0")
    window.setProperty("pp.dl.count", str(len(rows)))


def holder():
    """The transfer running right now, or {} when the slot is free."""
    current = _read(_HOLDER, {})
    if current and time.time() - current.get("beat", 0) > _STALE:
        return {}
    return current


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
    return bool(holder()) or bool(waiting())


def _leave(ticket):
    xbmcgui.Window(_HOME).clearProperty(_wait_key(ticket))
    _write(_WAITING, [w for w in waiting() if w.get("id") != ticket])
    _write(_CANCEL, [x for x in _read(_CANCEL, []) if x != ticket])


def acquire(label, progress=None, total=1, detail=""):
    """Take the download slot, waiting behind anyone already in line."""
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
        if not holder() and line[0].get("id") == ticket:
            _write(_HOLDER, {"id": ticket, "label": label, "pct": 0,
                             "total": total, "index": 1, "now": detail,
                             "beat": time.time()})
            monitor.waitForAbort(_SETTLE)
            if _read(_HOLDER, {}).get("id") == ticket:
                _leave(ticket)
                return ticket
            continue
        ahead = [w.get("id") for w in line].index(ticket) + 1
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
    current = _read(_HOLDER, {})
    if current.get("id") != ticket:
        return ()
    total = current.get("total") or 1
    if total <= 1:
        return ()
    return current.get("index") or 1, total, current.get("label", "")


def snapshot():
    """Rows for the manager: the transfer running, then whatever waits."""
    rows = []
    running = holder()
    if running:
        total = running.get("total") or 1
        detail = running.get("now") or ""
        if total > 1:
            # A season: say which episode, and how far through the run it is.
            place = f"{running.get('index') or 1} of {total}"
            detail = f"{place}  ·  {detail}" if detail else place
        # What it said last, unless it has not said anything for a while:
        # a frozen speed reads as a lie, where "Stalled" reads as the truth.
        line = running.get("line") or ""
        if time.time() - running.get("beat", 0) > _QUIET:
            line = "Stalled"
        if line:
            detail = f"{detail}  ·  {line}" if detail else line
        pct = running.get("pct") or 0
        if total > 1:
            pct = run_percent(running.get("index") or 1, total, pct)
        rows.append({"ticket": running.get("id", ""),
                     "name": running.get("label", ""), "detail": detail,
                     "pct": pct, "status": "Downloading"})
    for index, entry in enumerate(waiting(), 1):
        rows.append({"ticket": entry.get("id", ""), "name": entry.get("label", ""),
                     "detail": f"{index} in line" if rows else "",
                     "pct": 0, "status": "Waiting"})
    return rows


def beat(ticket, pct, line=""):
    """Keep the slot alive and say how far along it is."""
    global _last_beat
    now = time.time()
    # Once a second: each write redraws the manager, and nobody reads faster.
    if now - _last_beat[0] < 1:
        return
    current = _read(_HOLDER, {})
    if current.get("id") != ticket:
        return
    current.update(pct=pct, line=line, beat=now)
    _write(_HOLDER, current)
    _last_beat = (now, pct)


def on_item(ticket, name, index):
    """A season keeps one slot across many episodes; this says which one."""
    current = _read(_HOLDER, {})
    if current.get("id") == ticket:
        current.update(now=name, index=index, pct=0, beat=time.time())
        _write(_HOLDER, current)


def release(ticket):
    if _read(_HOLDER, {}).get("id") == ticket:
        xbmcgui.Window(_HOME).clearProperty(_HOLDER)
    _leave(ticket)
    publish()


def cancelled(ticket):
    """Whether this transfer was asked to stop."""
    return ticket in _read(_CANCEL, [])


def request_cancel(tickets):
    _write(_CANCEL, sorted(set(_read(_CANCEL, [])) | set(tickets)))
    log(f"[queue] asked {len(tickets)} transfer(s) to stop")
