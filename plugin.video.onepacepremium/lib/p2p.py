"""Playing a torrent through our own P2P service add-on."""
import re
import time
from urllib import parse

import xbmc
import xbmcaddon
import xbmcgui

from .utils import ADDON_NAME, get_setting, log

SERVICE_ID = "service.onepace.p2p"

# A stream we will only turn into a real URL when someone presses play, so
# drawing a list never joins a swarm.
PREFIX = "p2p:"

# What the engine listens on, for a remote address typed without a port.
DEFAULT_PORT = 65226

_HOME = 10000
_WANT = "onepace.p2p.want"
_STATE = "onepace.p2p.state"
_PORT = "onepace.p2p.port"
_SINCE = "onepace.p2p.since"

# The service downloads its engine the first time, so the first play waits
# on a few megabytes; after that it is a process start.
_READY_TIMEOUT = 90
_ADD_TIMEOUT = 60
# The engine's own state numbers for a file that needs no buffering.
_HAVE_IT = (4, 5)
# How long each stage is given before we stop waiting; there is a Cancel on
# the dialog, so nobody is held here against their will.
_META_TIMEOUT = 120
_BUFFER_TIMEOUT = 300


def enabled():
    # On unless turned off: peer-to-peer is the path without a debrid key.
    return get_setting("p2p_enabled") != "false"


def remote_base():
    """An engine somewhere else on the network, for systems without one."""
    url = (get_setting("p2p_engine_url") or "").strip().rstrip("/")
    if not url:
        return ""
    if "://" not in url:
        url = "http://" + url
    parts = parse.urlsplit(url)
    if not parts.netloc:
        return ""
    # A plain host means the port the engine listens on, not port 80. An
    # https address is left alone, since that is someone's own proxy.
    if parts.scheme == "http" and ":" not in parts.netloc:
        url = parts._replace(netloc=f"{parts.netloc}:{DEFAULT_PORT}").geturl()
    return url.rstrip("/")


def service_installed():
    """On disk. Asked this way because a disabled add-on is still installed."""
    return xbmc.getCondVisibility(f"System.HasAddon({SERVICE_ID})")


def service_enabled():
    """Switched on in Kodi, which a hand-copied add-on often is not."""
    return xbmc.getCondVisibility(f"System.AddonIsEnabled({SERVICE_ID})")


def streaming_on():
    """The engine's own switch, a different thing from Kodi's."""
    try:
        return xbmcaddon.Addon(SERVICE_ID).getSetting("enabled") != "false"
    except Exception:
        return False


def defer(magnet, file_idx=None):
    """What we store for a torrent stream until it is played."""
    url = PREFIX + magnet
    if file_idx is not None:
        url += f"&onepace_idx={int(file_idx)}"
    return url


def is_deferred(url):
    return bool(url) and url.startswith(PREFIX)


def split(url):
    """A deferred URL back into its magnet and file index."""
    body = url[len(PREFIX):]
    idx = None
    marker = "&onepace_idx="
    if marker in body:
        body, _, tail = body.partition(marker)
        try:
            idx = int(tail)
        except ValueError:
            idx = None
    return body, idx


def _want():
    xbmcgui.Window(_HOME).setProperty(_WANT, str(int(time.time())))


def _state():
    return xbmcgui.Window(_HOME).getProperty(_STATE) or "off"


def _port():
    try:
        return int(xbmcgui.Window(_HOME).getProperty(_PORT) or 0)
    except ValueError:
        return 0


def _since():
    try:
        return int(xbmcgui.Window(_HOME).getProperty(_SINCE) or 0)
    except ValueError:
        return 0


def unavailable():
    """Why a torrent could never play as things stand, or "" if it could."""
    if not enabled():
        return "Play Torrents is switched off"
    if remote_base():
        return ""
    if not service_installed():
        return "the torrent engine is not installed"
    if not service_enabled():
        return "the torrent engine is disabled in Kodi"
    if not streaming_on():
        return "torrent streaming is switched off in the engine"
    return ""


def state():
    """Whether a torrent could play right now, and why not."""
    if not enabled():
        return "disabled"
    if remote_base():
        return "ready"
    if not service_installed():
        return "missing"
    if not service_enabled():
        return "disabled in Kodi"
    if not streaming_on():
        return "switched off"
    current = _state()
    return "ready" if current == "ready" else current


def _wait_for_engine(timeout=_READY_TIMEOUT):
    """Asks the service to bring the engine up, and waits for it to say so."""
    monitor = xbmc.Monitor()
    asked_at = int(time.time())
    deadline = time.time() + timeout
    while time.time() < deadline:
        _want()
        current = _state()
        if current == "ready" and _port():
            return f"http://127.0.0.1:{_port()}"
        # A failure from before we asked is history, and the service will
        # try again while we wait; only a fresh one means give up. With no
        # timestamp at all there is nothing to judge, so the state stands.
        told_at = _since()
        if current.startswith("failed") and (not told_at or told_at >= asked_at):
            log(f"[p2p] engine failed: {current}")
            return ""
        if monitor.waitForAbort(0.5):
            return ""
    log("[p2p] engine did not come up in time")
    return ""


def base_url():
    """Where the engine is, starting ours if that is the one we use."""
    return remote_base() or _wait_for_engine()


def session():
    import requests
    opened = requests.Session()
    # Loopback, or a box on the LAN; the system proxy has no part in it.
    opened.trust_env = False
    return opened


def read_timeout():
    """How long a stream of the engine's may go quiet before we give up.

    Longer than the engine's own patience with a stalled piece, or we would
    be calling a download dead while the engine is still working on it.
    """
    try:
        asked = int(xbmcaddon.Addon(SERVICE_ID).getSetting("piece_wait"))
    except Exception:
        asked = 0
    return max(10, asked or 120) + 60


def keep_files():
    """Whether the engine should hold on to what it downloaded."""
    try:
        return xbmcaddon.Addon(SERVICE_ID).getSetting("keep_files") == "true"
    except Exception:
        return False


def _running_base():
    """Where a live engine is, without starting one that is not."""
    if remote_base():
        return remote_base()
    return f"http://127.0.0.1:{_port()}" if _state() == "ready" and _port() else ""


def release(info_hash):
    """Lets go of a torrent once nobody is reading it any more."""
    if not info_hash:
        return
    # Asked here rather than only by whoever stops watching: a download of
    # the episode being played reads the same torrent, and taking it away
    # when the download ends would stop the episode mid-scene.
    if _being_played(info_hash):
        log(f"[p2p] kept {info_hash}, it is still being played")
        return
    base = _running_base()
    if not base:
        return
    opened = session()
    try:
        if keep_files():
            # Kept means kept, not still downloading: the bytes stay where
            # they are and the engine stops pulling more behind our back.
            answer = opened.put(f"{base}/torrents/{info_hash}/stop", timeout=15)
            what = "stopped"
        else:
            answer = opened.delete(f"{base}/torrents/{info_hash}",
                                   params={"delete": "true"}, timeout=15)
            what = "released"
        # Checked, because a torrent left running holds one of the engine's
        # download slots and the next episode queues up behind it.
        if answer.status_code >= 400:
            log(f"[p2p] the engine would not let go of {info_hash} "
                f"({answer.status_code})", xbmc.LOGWARNING)
        else:
            log(f"[p2p] {what} {info_hash}")
    except Exception as exc:
        log(f"[p2p] could not let go of {info_hash}: {exc}")
    finally:
        opened.close()


def _being_played(info_hash):
    """Whether the player is reading this torrent right now."""
    try:
        playing = xbmc.Player().getPlayingFile()
    except Exception:
        playing = ""
    return info_hash.lower() in (playing or "").lower()


_SERVED = re.compile(r"/torrents/([0-9a-fA-F]{20,})/files/")


def served_hash(url):
    """The torrent a serve URL of ours reads from, if it is one."""
    found = _SERVED.search(url or "")
    return found.group(1) if found else ""


def release_served(url):
    """Drops what a finished playback was reading, if nothing else plays it."""
    release(served_hash(url))


def _rate(per_second):
    """Bytes a second, as something a person can read."""
    if per_second < 1024:
        return f"{per_second:.0f} B/s"
    if per_second < 1024 * 1024:
        return f"{per_second / 1024:.0f} KB/s"
    return f"{per_second / (1024 * 1024):.1f} MB/s"


def _peers_line(torrent, seconds=None):
    """What the swarm looks like right now, in one line."""
    waited = f"{int(seconds)}s" if seconds is not None else ""
    if torrent is None:
        return "  ·  ".join(x for x in ("Contacting the engine", waited) if x)
    if not torrent.get("has_metadata", True):
        return "  ·  ".join(x for x in ("Looking for peers", waited) if x)
    return "  ·  ".join(x for x in (
        waited, _rate(torrent.get("download_rate") or 0),
        f"{torrent.get('seeders') or 0} seeds",
        f"{torrent.get('peers') or 0} peers") if x)


def _name_in(magnet):
    """The name a magnet carries, for something to show before the file list."""
    query = parse.parse_qs(magnet.partition("?")[2])
    return (query.get("dn") or ["Torrent"])[0]


def _json(opened, url, timeout=10):
    try:
        answer = opened.get(url, timeout=timeout)
        return answer.json() if answer.ok else None
    except Exception:
        return None


class _Wait:
    """A bounded wait on the engine, narrated if there is a dialog for it."""

    def __init__(self, opened, base, info_hash, dialog=None, began=None,
                 narrate=None, stop=None):
        self.opened, self.base, self.hash = opened, base, info_hash
        self.dialog = dialog
        self.narrate, self.stop = narrate, stop
        self.monitor = xbmc.Monitor()
        self.torrent = None
        self.began = began or time.time()
        self.stages = []
        self.first_peer = None

    def since(self):
        return time.time() - self.began

    def mark(self, stage):
        self.stages.append(f"{stage} {self.since():.1f}s")

    def summary(self):
        """Where the time went, so one engine can be compared with another."""
        parts = list(self.stages)
        if self.first_peer is not None:
            parts.append(f"first peer {self.first_peer:.1f}s")
        return ", ".join(parts + [_peers_line(self.torrent)])

    def say(self, percent, label):
        line = _peers_line(self.torrent, self.since())
        percent = max(0, min(percent, 100))
        if self.dialog:
            self.dialog.update(percent, f"{label}\n{line}")
        elif self.narrate:
            self.narrate(percent, line)

    def cancelled(self):
        if self.dialog and self.dialog.iscanceled():
            return True
        return bool(self.stop and self.stop())

    def until(self, ready, label, seconds):
        """Polls once a second until ready() says so, or we run out."""
        deadline = time.time() + seconds
        while time.time() < deadline:
            if self.cancelled():
                log("[p2p] the viewer cancelled")
                return False
            self.torrent = _json(
                self.opened, f"{self.base}/torrents/{self.hash}/status")
            if self.first_peer is None and self.torrent and (
                    (self.torrent.get("peers") or 0)
                    or (self.torrent.get("seeders") or 0)):
                self.first_peer = self.since()
            percent, done = ready()
            self.say(percent, label)
            if done:
                return True
            if self.monitor.waitForAbort(1):
                return False
        return False


def _await_metadata(wait, label):
    """A magnet is only a name until the swarm hands over the file list."""
    def look():
        return 0, bool(wait.torrent and wait.torrent.get("has_metadata"))

    if wait.until(look, label, _META_TIMEOUT):
        return True
    log("[p2p] the swarm never handed over the metadata")
    return False


def _await_buffer(wait, file_id, label):
    """Waits for a buffer that actually exists to actually be full."""
    def look():
        status = _json(wait.opened,
                       f"{wait.base}/torrents/{wait.hash}/files/{file_id}/status")
        if not status:
            return 0, False
        # Already on disk from a previous watch: there is nothing to buffer.
        if (status.get("progress") or 0) >= 100 or status.get("state") in _HAVE_IT:
            return 100, True
        size = status.get("buffering_total") or 0
        # It reports 100% before the buffer has been set up at all, so the
        # reading means nothing until there are bytes behind it.
        if size <= 0:
            return 0, False
        filled = status.get("buffering_progress") or 0
        return int(filled), filled >= 100

    if wait.until(look, label, _BUFFER_TIMEOUT):
        return True
    log("[p2p] gave up waiting for the buffer")
    return False


def _pick_file(files, wanted_idx):
    """The file to play: the one named, else the largest."""
    if not files:
        return None
    if wanted_idx is not None:
        for entry in files:
            if entry.get("id") == wanted_idx:
                return entry
    return max(files, key=lambda f: f.get("length") or 0)


def resolve(url, for_download=False, narrate=None, stop=None):
    """A deferred URL turned into one a player or our downloader can read."""
    # Checked here too: a widget, a resume point or the download queue can
    # hand us one of these long after the setting that made it was turned off.
    blocked = unavailable()
    if blocked:
        log(f"[p2p] not even trying: {blocked}")
        return None

    magnet, wanted_idx = split(url)
    base = base_url()
    if not base:
        return None

    name = _name_in(magnet)
    began = time.time()
    opened = session()
    dialog, wait = None, None
    info_hash, served = "", None
    try:
        added = opened.post(
            base + "/add/magnet",
            params={"uri": magnet, "ignore_duplicate": "true", "download": "false"},
            timeout=(10, _ADD_TIMEOUT))
        if added.status_code >= 400:
            log(f"[p2p] the engine refused the magnet ({added.status_code})")
            return None
        info_hash = added.json()["info_hash"]

        if not for_download:
            dialog = xbmcgui.DialogProgress()
            dialog.create(ADDON_NAME, name)
        wait = _Wait(opened, base, info_hash, dialog, began, narrate, stop)
        wait.mark("added")

        # A magnet carries no file list, so asking for one before the swarm
        # has handed the metadata over is what used to come back empty.
        if not _await_metadata(wait, name):
            return None
        wait.mark("metadata")

        listed = opened.get(base + f"/torrents/{info_hash}/files",
                             params={"status": "false"}, timeout=(10, 60))
        chosen = _pick_file(listed.json() if listed.ok else [], wanted_idx)
        if chosen is None:
            log("[p2p] the torrent holds no files we could play")
            return None

        # A download buffers too: its first read would otherwise sit on a
        # file with nothing in it and time out before a piece arrived.
        opened.put(
            base + f"/torrents/{info_hash}/files/{chosen['id']}/download",
            params={"buffer": "true"}, timeout=20)
        # A torrent with no file chosen yet looks complete to the engine,
        # which pauses it, and a paused torrent downloads nothing at all.
        opened.put(base + f"/torrents/{info_hash}/resume", timeout=20)

        label = chosen.get("name") or chosen.get("path") or "Torrent"
        if not _await_buffer(wait, chosen["id"], label):
            return None
        wait.mark("buffer")
        served = f"{base}/torrents/{info_hash}/files/{chosen['id']}/serve"
    except Exception as exc:
        log(f"[p2p] could not resolve the torrent: {exc}")
        return None
    finally:
        if dialog is not None:
            dialog.close()
        if wait is not None:
            log(f"[p2p] {name}: {wait.summary()}")
        opened.close()
        # Nothing is going to read it, and a torrent left behind comes back
        # on every engine start from the resume file it leaves on disk.
        if info_hash and served is None:
            release(info_hash)

    log(f"[p2p] serving {chosen.get('name') or chosen.get('path')} from {served}")
    return served


def info_hash_of(url):
    """The hash a deferred URL carries, for matching what we already hold."""
    magnet, _ = split(url) if is_deferred(url) else (url, None)
    query = parse.parse_qs(magnet.partition("?")[2])
    for value in query.get("xt", ()):
        if value.lower().startswith("urn:btih:"):
            return value[9:].lower()
    return ""
