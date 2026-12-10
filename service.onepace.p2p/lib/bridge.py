"""The window properties the video add-on and this service speak through."""
import time

import xbmcgui

_HOME = 10000

# Refreshed by whoever wants the engine up; the service starts it for them.
WANT = "onepace.p2p.want"
# Published by the service: the port it listens on, and how it is doing.
PORT = "onepace.p2p.port"
STATE = "onepace.p2p.state"
# When that state was published, so nobody acts on a stale failure.
SINCE = "onepace.p2p.since"

OFF = "off"
STARTING = "starting"
READY = "ready"
FAILED = "failed"

# A want this old is from a playback that has long since ended.
WANT_STALE = 90


def _window():
    return xbmcgui.Window(_HOME)


def want(seconds=None):
    """Says the engine is needed now; call it again to keep saying so."""
    _window().setProperty(WANT, str(int(seconds or time.time())))


def wanted(now=None):
    """Whether anyone has asked for the engine recently."""
    raw = _window().getProperty(WANT)
    if not raw:
        return False
    try:
        return (now or time.time()) - int(raw) <= WANT_STALE
    except ValueError:
        return False


def drop_want():
    _window().clearProperty(WANT)


def publish(state, port=0, detail="", at=None):
    window = _window()
    window.setProperty(STATE, f"{state}: {detail}" if detail else state)
    window.setProperty(PORT, str(port or ""))
    window.setProperty(SINCE, str(int(at or time.time())))


def state():
    return _window().getProperty(STATE) or OFF


def since():
    """When the published state was set, or 0 if nothing has published one."""
    try:
        return int(_window().getProperty(SINCE) or 0)
    except ValueError:
        return 0


def port():
    try:
        return int(_window().getProperty(PORT) or 0)
    except ValueError:
        return 0
