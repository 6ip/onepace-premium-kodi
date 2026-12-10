"""Torrent streams: held as magnets in a list, turned into URLs on play."""
import re
import sys
import time
import types

import harness

S = harness.setup({"p2p_enabled": "true", "p2p_engine_url": ""},
                  with_service=True)

import xbmc  # noqa: E402
import xbmcgui  # noqa: E402
from lib import downloads, p2p  # noqa: E402

HOME = xbmcgui.Window(10000)
MAGNET = ("magnet:?xt=urn:btih:a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0"
          "&dn=One+Pace+S01E01.mkv&tr=udp%3A%2F%2Ftracker%3A80")

print("=== a list holds the magnet and goes nowhere near a swarm ===")
held = p2p.defer(MAGNET, 2)
print(f"  {held[:52]}…")
assert p2p.is_deferred(held)
magnet, idx = p2p.split(held)
assert magnet == MAGNET, magnet
assert idx == 2
# Without an index we say so, rather than pretending it is file 0.
magnet, idx = p2p.split(p2p.defer(MAGNET))
assert magnet == MAGNET and idx is None
print("  the magnet and the file index come back whole  OK")

assert p2p.info_hash_of(held) == "a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0"
print(f"  info hash: {p2p.info_hash_of(held)}")

print()
print("=== Download treats one as a file it can fetch ===")
# It is served over plain HTTP in the end, so the one rule that mattered
# before ("anything we cannot fetch ourselves") no longer rules it out.
assert downloads.is_downloadable(held), "a torrent of ours is downloadable"
assert downloads.is_downloadable("https://dl.example/x.mkv")
assert not downloads.is_downloadable(
    "plugin://plugin.video.elementum/play?uri=magnet%3A"), (
    "Elementum's own URL is still not something we can fetch")
print("  ours yes, a debrid link yes, Elementum's plugin URL no  OK")


class FakeResponse:
    def __init__(self, payload, status=200):
        self._payload = payload
        self.status_code = status

    @property
    def ok(self):
        return self.status_code < 400

    def json(self):
        return self._payload


DEFAULT_FILES = [
    {"id": 0, "name": "sample.mkv", "length": 5_000_000},
    {"id": 1, "name": "One Pace S01E01.mkv", "length": 900_000_000},
    {"id": 2, "name": "extras.mkv", "length": 40_000_000}]


class FakeSession:
    """One engine, remembering every call made to it."""
    calls = []
    files = list(DEFAULT_FILES)
    add_status = 200

    def request(self, *a, **k):
        raise AssertionError("every call has to be a named method")

    def post(self, url, params=None, **kwargs):
        FakeSession.calls.append(("post", url, params))
        return FakeResponse({"info_hash": "A1B2C3"}, FakeSession.add_status)

    # What the status endpoints answer while a test runs.
    buffering = 100.0
    buffering_total = 20_971_520
    file_state = 9
    metadata = True
    deleted = []

    def get(self, url, params=None, **kwargs):
        FakeSession.calls.append(("get", url, params))
        if url.endswith("/status") and "/files/" in url:
            return FakeResponse({"total": 900_000_000, "total_done": 1_000,
                                 "progress": 0.1, "priority": 7,
                                 "buffering_total":
                                     FakeSession.buffering_total,
                                 "buffering_progress": FakeSession.buffering,
                                 "state": FakeSession.file_state})
        if url.endswith("/status"):
            return FakeResponse({"download_rate": 2_621_440, "upload_rate": 0,
                                 "has_metadata": FakeSession.metadata,
                                 "seeders": 8,
                                 "peers": 23, "state": 3, "paused": False})
        return FakeResponse(list(FakeSession.files))

    def put(self, url, params=None, **kwargs):
        FakeSession.calls.append(("put", url, params))
        return FakeResponse({})

    def delete(self, url, params=None, **kwargs):
        FakeSession.calls.append(("delete", url, params))
        FakeSession.deleted.append((url, params))
        return FakeResponse({})

    def close(self):
        pass


sys.modules["requests"] = types.SimpleNamespace(Session=FakeSession)


def engine(state="ready", port=65226):
    HOME.setProperty("onepace.p2p.state", state)
    HOME.setProperty("onepace.p2p.port", str(port))
    # The service stamps every state it publishes, so the stub does too.
    HOME.setProperty("onepace.p2p.since", str(int(time.time())))
    HOME.clearProperty("onepace.p2p.want")
    FakeSession.calls.clear()
    FakeSession.deleted.clear()
    FakeSession.add_status = 200
    FakeSession.files = list(DEFAULT_FILES)
    FakeSession.buffering, FakeSession.file_state = 100.0, 9
    FakeSession.buffering_total, FakeSession.metadata = 20_971_520, True
    xbmcgui.DialogProgress.cancel_after = None


print()
print("=== pressing play is what starts the torrent ===")
engine()
url = p2p.resolve(held)
print(f"  -> {url}")
assert url == "http://127.0.0.1:65226/torrents/A1B2C3/files/2/serve", url
# The engine pauses a torrent it reads as complete, which one with no file
# chosen yet is, and a paused torrent downloads nothing.
assert ("put", "http://127.0.0.1:65226/torrents/A1B2C3/resume", None) in \
    FakeSession.calls, FakeSession.calls
asked = HOME.getProperty("onepace.p2p.want")
print(f"  the service was asked to bring the engine up: {bool(asked)}")
assert asked, "the service only starts the engine when something wants it"

sent = FakeSession.calls[0][2]
print(f"  magnet sent: {sent['uri'][:34]}…")
assert sent["uri"] == MAGNET, "our file index must not travel as part of it"
assert "onepace_idx" not in sent["uri"]
assert sent["ignore_duplicate"] == "true", "playing the same thing twice is free"

print()
print("=== a download buffers too, or its first read times out on nothing ===")
buffered = [c for c in FakeSession.calls if c[0] == "put"][0][2]
print(f"  play     -> buffer={buffered['buffer']}")
assert buffered["buffer"] == "true"

engine()
said = []
p2p.resolve(held, for_download=True, narrate=lambda pct, line: said.append((pct, line)))
plain = [c for c in FakeSession.calls if c[0] == "put"][0][2]
print(f"  download -> buffer={plain['buffer']}")
assert plain["buffer"] == "true", (
    "a download reading a torrent with nothing in it is what timed out")
# No modal dialog in a download, so the bar it does have is told instead.
print(f"  narrated: {said[-1] if said else None}")
assert said, "the download's own progress bar was told nothing"
assert "seeds" in said[-1][1], said[-1]

print()
print("=== a download gives up when the queue says it was cancelled ===")
engine()
FakeSession.metadata = False
p2p._META_TIMEOUT = 5
began = time.time()
url = p2p.resolve(held, for_download=True, stop=lambda: True)
took = time.time() - began
p2p._META_TIMEOUT = 120
FakeSession.metadata = True
print(f"  -> {url!r} in {took:.1f}s")
assert url is None and took < 3, "a cancelled download must not wait it out"

print()
print("=== with no file index, the biggest file is the episode ===")
engine()
url = p2p.resolve(p2p.defer(MAGNET))
print(f"  -> {url}")
assert url.endswith("/files/1/serve"), url

print()
print("=== an engine on another machine is used as it is ===")
S["p2p_engine_url"] = "10.0.0.2:65226"
engine(state="off", port=0)
url = p2p.resolve(held)
print(f"  -> {url}")
assert url == "http://10.0.0.2:65226/torrents/A1B2C3/files/2/serve", url
assert not HOME.getProperty("onepace.p2p.want"), (
    "there is no local engine to start, so nothing should be asked for")
S["p2p_engine_url"] = "https://engine.example"
assert p2p.resolve(held).startswith("https://engine.example/"), "https is kept"

print()
print("=== an address typed without a port still finds the engine ===")
for typed, expected in (
        ("10.0.0.2", f"http://10.0.0.2:{p2p.DEFAULT_PORT}"),
        ("10.0.0.2/", f"http://10.0.0.2:{p2p.DEFAULT_PORT}"),
        ("http://nas.local", f"http://nas.local:{p2p.DEFAULT_PORT}"),
        ("10.0.0.2:8090", "http://10.0.0.2:8090"),
        ("http://10.0.0.2:8090/", "http://10.0.0.2:8090"),
        ("https://engine.example", "https://engine.example"),
        ("", ""),
):
    S["p2p_engine_url"] = typed
    got = p2p.remote_base()
    print(f"  {typed!r:26} -> {got!r}")
    assert got == expected, f"{typed!r} became {got!r}, wanted {expected!r}"
S["p2p_engine_url"] = ""

print()
print("=== when the engine will not come up, nothing is played ===")
engine(state="failed: no build for this machine", port=0)
url = p2p.resolve(held)
print(f"  -> {url!r}")
assert url is None, "a failure has to come back as nothing, not a bad URL"

print()
print("=== and when it refuses the magnet ===")
engine()
FakeSession.add_status = 500
url = p2p.resolve(held)
print(f"  -> {url!r}")
assert url is None

print()
print("=== a torrent with no files at all ===")
engine()
FakeSession.files = []
url = p2p.resolve(held)
print(f"  -> {url!r}")
assert url is None
FakeSession.files = [{"id": 1, "name": "ep.mkv", "length": 1}]

print()
print("=== while it buffers, the viewer is told what is happening ===")
REC = harness.recorder()
engine()
url = p2p.resolve(held)
assert url, "a buffered torrent still plays"
opened = [row for row in REC.progress if row[0] == "create"]
said = [row[2] for row in REC.progress if row[0] == "update"]
assert opened and said, f"nothing was shown while it buffered: {REC.progress}"
print(f"  opens as {opened[0][2]!r}")
print(f"  then     {said[-1]!r}")
# Before the file list arrives, the magnet's own name is all there is.
assert "One Pace S01E01.mkv" in opened[0][2], opened[0]
# Once it does, the dialog names the file actually being played.
assert any("extras.mkv" in line for line in said), said
assert any("8 seeds" in line and "23 peers" in line for line in said), said
assert any("2.5 MB/s" in line for line in said), said
assert ("close",) in REC.progress, "the dialog has to be closed again"
# How long it has been going, which is the whole question when a start
# feels slow and there is nothing to compare it against.
assert any(re.search(r"\b\d+s\b", line) for line in said), said

print()
print("=== and the stages are timed, so a slow start can be compared ===")
engine()
wait = p2p._Wait(FakeSession(), "http://127.0.0.1:65226", "A1B2C3",
                 began=time.time() - 4)
wait.mark("added")
wait.torrent = {"has_metadata": True, "seeders": 8, "peers": 23,
                "download_rate": 2_621_440}
wait.first_peer = 1.5
wait.mark("metadata")
line = wait.summary()
print(f"  {line}")
for piece in ("added", "metadata", "first peer", "8 seeds"):
    assert piece in line, line

print()
print("=== before the metadata lands, it says so instead of lying ===")
assert "Looking for peers" in p2p._peers_line({"has_metadata": False})
assert "Contacting the engine" in p2p._peers_line(None)
print("  no metadata -> 'Looking for peers'  OK")

print()
print("=== the file list is never asked for before the metadata is in ===")
engine()
p2p.resolve(held)
first_status = next(i for i, c in enumerate(FakeSession.calls)
                    if c[0] == "get" and c[1].endswith("/status"))
first_files = next(i for i, c in enumerate(FakeSession.calls)
                   if c[0] == "get" and c[1].endswith("/files"))
print(f"  status asked at #{first_status}, files at #{first_files}")
assert first_status < first_files, (
    "asking for files before the metadata is what came back empty")

print()
print("=== no metadata, no playback, and no empty file list to blame ===")
engine()
FakeSession.metadata = False
p2p._META_TIMEOUT = 2
url = p2p.resolve(held)
p2p._META_TIMEOUT = 120
print(f"  -> {url!r}")
assert url is None, "without a file list there is nothing to play"
assert not any(c[0] == "get" and c[1].endswith("/files")
               for c in FakeSession.calls), (
    "it asked for the files anyway")
# And it is handed back: one left behind returns on every engine start from
# the resume file it writes, and holds a download slot while it is there.
print(f"  handed back: {FakeSession.deleted}")
assert FakeSession.deleted, "a torrent nothing will read was left with the engine"

print()
print("=== a buffer that reports 100% with nothing behind it is not ready ===")
# The engine answers 100 before the buffer is set up at all, which used to
# let playback start on an empty file and then time out in the player.
engine()
FakeSession.buffering_total, FakeSession.file_state = 0, 3
p2p._BUFFER_TIMEOUT = 2
url = p2p.resolve(held)
p2p._BUFFER_TIMEOUT = 300
print(f"  -> {url!r}")
assert url is None, "an empty buffer reading 100% must not count as ready"
engine()
FakeSession.buffering_total, FakeSession.file_state = 0, 4
url = p2p.resolve(held)
print(f"  already downloaded -> {url}")
assert url, "a file already on disk has nothing left to buffer"

print()
print("=== Cancel means cancel, and nothing is played ===")
REC = harness.recorder()
engine()
xbmcgui.DialogProgress.cancel_after = 0
url = p2p.resolve(held)
print(f"  -> {url!r}")
assert url is None, "cancelling has to come back as nothing"
assert ("close",) in REC.progress, "a cancelled dialog is still closed"
assert FakeSession.deleted, "a cancelled torrent was left with the engine"

print()
print("=== a download is never held up by a buffer dialog ===")
REC = harness.recorder()
engine()
assert p2p.resolve(held, for_download=True), "a download still resolves"
assert not REC.progress, f"a download showed a dialog: {REC.progress}"
print("  nothing shown  OK")

print()
print("=== a stale failure no longer kills the next press of play ===")
engine(state="failed: it did not come up", port=65226)
HOME.setProperty("onepace.p2p.since", str(int(time.time()) - 100))
seen = [0]
real_state = p2p._state


def flaky():
    seen[0] += 1
    # The service retries while we wait, which is the whole point.
    return "failed: it did not come up" if seen[0] < 3 else "ready"


p2p._state = flaky
try:
    got = p2p._wait_for_engine(timeout=5)
    print(f"  old failure, then a retry -> {got!r} after {seen[0]} looks")
    assert got == "http://127.0.0.1:65226", got
finally:
    p2p._state = real_state

# A failure published *after* we asked is ours, and is final.
engine(state="failed: no build for this machine", port=0)
HOME.setProperty("onepace.p2p.since", str(int(time.time()) + 1))
got = p2p._wait_for_engine(timeout=5)
print(f"  a fresh failure -> {got!r}")
assert got == "", "a failure from our own attempt has to stop us"

print()
print("=== what nobody is reading any more is handed back ===")
engine()
served = "http://127.0.0.1:65226/torrents/a1b2c3d4e5f6a7b8c9d0/files/2/serve"
assert p2p.served_hash(served) == "a1b2c3d4e5f6a7b8c9d0"
assert p2p.served_hash("https://dl.example/x.mkv") == ""
p2p.release_served(served)
print(f"  {FakeSession.deleted}")
assert FakeSession.deleted, "the torrent was never released"
assert FakeSession.deleted[0][1] == {"delete": "true"}, FakeSession.deleted

# A replay of the same episode is still reading it.
engine()
xbmc.Player.playing_file = served
p2p.release_served(served)
xbmc.Player.playing_file = ""
print("  still playing -> left alone  OK")
assert not FakeSession.deleted, "it was released from under a live playback"

# And someone who asked to keep their files keeps them, without the engine
# going on downloading the rest of an episode nobody is watching.
engine()
S["keep_files"] = "true"
p2p.release_served(served)
S["keep_files"] = "false"
stopped = [url for kind, url, _ in FakeSession.calls
           if kind == "put" and url.endswith("/stop")]
print(f"  keep_files on -> {stopped}")
assert not FakeSession.deleted, "keep_files was ignored"
assert stopped, "the kept torrent was left downloading"

# The engine answers with the hash in whatever case the magnet had, and a
# delete of the other case is a 404, so ours is passed back untouched.
engine()
mixed = "http://127.0.0.1:65226/torrents/A1B2c3D4e5F6a7B8c9D0/files/2/serve"
assert p2p.served_hash(mixed) == "A1B2c3D4e5F6a7B8c9D0"
xbmc.Player.playing_file = mixed.lower()
p2p.release_served(mixed)

xbmc.Player.playing_file = ""
print("  a mixed-case hash is matched against the player, not lowered  OK")
assert not FakeSession.deleted, "the case of the hash decided the comparison"

# A download of the episode being played reads the very same torrent, so
# the guard belongs to release itself and not only to whoever stops watching.
engine()
xbmc.Player.playing_file = served
p2p.release("a1b2c3d4e5f6a7b8c9d0")
print(f"  a download ending while it plays -> deleted: {FakeSession.deleted}")
assert not FakeSession.deleted,     "the finished download took the torrent out from under the player"
xbmc.Player.playing_file = ""
engine()
p2p.release("a1b2c3d4e5f6a7b8c9d0")
assert FakeSession.deleted, "and once nothing plays it, it is handed back"
GUARD = (harness.ADDON / "lib" / "p2p.py").read_text(encoding="utf-8")
assert GUARD.index("_being_played(info_hash)") < GUARD.index("base = _running_base()"),     "it asks the engine before it asks whether anyone is watching"

print()
print("=== a switch that is off is answered at once, not waited out ===")
# Each of these used to wait ninety seconds on an engine that could never
# come up, which looked exactly like a torrent buffering forever.
for label, settings_now, service_on in [
        ("Play Torrents off", {"p2p_enabled": "false"}, True),
        ("engine switched off", {"p2p_enabled": "true"}, False)]:
    engine(state="off", port=0)
    S.update(settings_now)
    p2p.service_enabled = lambda on=service_on: on
    began = time.time()
    url = p2p.resolve(held)
    took = time.time() - began
    print(f"  {label:<20} -> {url!r} in {took:.2f}s")
    assert url is None, f"{label} must not resolve"
    assert took < 2, f"{label} took {took:.0f}s instead of giving up at once"
    assert not FakeSession.calls, "it talked to an engine that is switched off"
S["p2p_enabled"] = "true"
p2p.service_enabled = lambda: True
assert not p2p.unavailable(), "and with both on, nothing is in the way"

print()
print("=== switched off, a torrent is not even offered ===")
S["p2p_enabled"] = "false"
print(f"  enabled: {p2p.enabled()}, state: {p2p.state()!r}")
assert not p2p.enabled() and p2p.state() == "disabled"
S["p2p_enabled"] = "true"

print()
print("all assertions passed")
