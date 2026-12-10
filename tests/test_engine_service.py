"""The P2P service: the engine runs when something wants it, and not otherwise."""
import atexit
import json
import os
import shutil
import tempfile

import harness

S = harness.setup_service({})

import xbmc  # noqa: E402
from lib import bridge, install, paths, platforms, supervisor  # noqa: E402

PORT = 65226

# Its own files go somewhere thrown away, not into the fixtures.
_HOME = tempfile.mkdtemp()
atexit.register(shutil.rmtree, _HOME, True)
paths.state_dir = lambda: _HOME
paths.settings_file = lambda: _HOME + "/settings.json"
paths.log_file = lambda: _HOME + "/torrest.log"


class FakeEngine:
    """Stands in for the loaded library, remembering what it was told."""
    log = []

    def __init__(self, path):
        self.path = path
        self.started = None
        self.alive = False
        self.stops = 0
        FakeEngine.log.append(("loaded", path))

    def start(self, port, settings_path, log_path=None, level=2):
        self.started = (port, settings_path, log_path)
        self.alive = True
        FakeEngine.log.append(("start", port))

    def stop(self, timeout=10):
        self.alive = False
        self.stops += 1
        FakeEngine.log.append(("stop", None))
        return True

    @property
    def running(self):
        return self.alive

    @property
    def exit_code(self):
        return None


class FakeApi:
    applied = []

    def __init__(self, port, **kwargs):
        self.port = port

    def ready(self):
        return True

    def apply(self, settings, reset=False):
        FakeApi.applied.append(settings)


supervisor.Engine = FakeEngine
supervisor.Api = FakeApi
# The library is already there, so nothing is downloaded in this suite.
install.is_installed = lambda directory, key=None: True
install.library_path = lambda directory, key=None: "/fake/libtorrest.so"


def fresh(settings=None):
    S.clear()
    S.update(settings or {})
    FakeEngine.log.clear()
    FakeApi.applied.clear()
    bridge.drop_want()
    bridge.publish(bridge.OFF)
    return supervisor.Supervisor(xbmc.Monitor())


print("=== with start-with-Kodi off, nothing runs until it is wanted ===")
sup = fresh({"start_at_boot": "false"})
for tick in range(5):
    sup.tick(now=1000 + tick)
print(f"  five turns with nobody asking -> engine loaded: {bool(FakeEngine.log)}")
print(f"  state: {bridge.state()}")
assert not FakeEngine.log, "nothing may load the engine until it is wanted"
assert bridge.state() == bridge.OFF
assert not sup.ready

print()
print("=== left alone, it starts with Kodi so the first play is not cold ===")
sup = fresh()
sup.tick(now=1000)
print(f"  nobody asked -> ready: {sup.ready}, state: {bridge.state()}")
assert sup.ready, "start-with-Kodi has to be the default now"

print()
print("=== a play asks for it, and it comes up ===")
bridge.want(1000)
sup.tick(now=1001)
print(f"  state: {bridge.state()}, port: {bridge.port()}")
print(f"  engine: {FakeEngine.log}")
assert sup.ready, "a want has to bring it up"
assert bridge.state() == bridge.READY
assert bridge.port() == PORT, f"the port has to be published, got {bridge.port()}"
assert ("start", PORT) in FakeEngine.log
# Nothing is pushed at start: it comes up on the file, and a push here
# would only be one more call to fail at the worst possible moment.
assert not FakeApi.applied, "a fresh engine needs no push, it has the file"
# Its own files go somewhere ours, not next to the library.
port, settings_path, log_path = sup._engine.started
assert settings_path.endswith("settings.json") and log_path.endswith("torrest.log")

# Written before it starts, so it never runs for a moment on other settings.
assert os.path.isfile(settings_path), "the engine needs its settings on disk"
with open(settings_path, encoding="utf-8") as handle:
    on_disk = json.load(handle)
print(f"  settings written: listen_port={on_disk['listen_port']}, "
      f"download_path set: {bool(on_disk['download_path'])}")
assert on_disk["max_upload_rate"] == 256 * 1024
sup.push_settings()
assert FakeApi.applied[0] == on_disk, (
    "the file it starts from and what we push must say the same thing")

print()
print("=== a second turn does not start it twice ===")
starts = FakeEngine.log.count(("start", PORT))
sup.tick(now=1002)
sup.tick(now=1003)
assert FakeEngine.log.count(("start", PORT)) == starts, "once is enough"
print(f"  still {starts} start after three turns  OK")

print()
print("=== it stays up while playback keeps asking ===")
for tick in range(1, 40):
    now = 1003 + tick * 60
    bridge.want(now)
    sup.tick(now=now)
assert sup.ready, "a refreshed want must keep it alive"
print(f"  forty minutes of playing -> still ready ({bridge.state()})")

print()
print("=== and goes away when nothing has wanted it for a while ===")
# Only when it is not meant to be up anyway: starting with Kodi and then
# stopping ten minutes later would leave the next play as cold as before.
S["start_at_boot"] = "false"
bridge.drop_want()
quiet = 1003 + 40 * 60
sup.tick(now=quiet)
sup.tick(now=quiet + 9 * 60)
assert sup.ready, "it waits the idle time out before stopping"
print(f"  nine minutes quiet -> still ready")
sup.tick(now=quiet + 11 * 60)
print(f"  eleven minutes quiet -> state: {bridge.state()}")
assert not sup.ready, "it has to stop after ten idle minutes"
assert bridge.state() == bridge.OFF
assert ("stop", None) in FakeEngine.log

# With start-with-Kodi on it is meant to stay up, idle or not.
sup = fresh()
sup.tick(now=9000)
sup.tick(now=9000 + 60 * 60)
print(f"  an idle hour with start-with-Kodi on -> ready: {sup.ready}")
assert sup.ready, "an engine asked to stay up must not idle out"

print()
print("=== turned off, it never runs, and a running one is stopped ===")
sup = fresh({"enabled": "false"})
bridge.want(2000)
sup.tick(now=2001)
assert not FakeEngine.log, "a want must not override the switch"
print(f"  wanted but disabled -> engine loaded: {bool(FakeEngine.log)}")
# Said out loud, or whoever asked waits the full ninety seconds on an engine
# that was never going to come up, and calls that buffering.
print(f"  and says so: {bridge.state()!r}")
assert bridge.state().startswith(bridge.FAILED), (
    "a want on a disabled engine has to be answered, not ignored")
assert "switched off" in bridge.state()
assert bridge.since() >= 2001, "the answer has to look newer than the want"

sup = fresh()
bridge.want(2000)
sup.tick(now=2001)
assert sup.ready
S["enabled"] = "false"
sup.tick(now=2002)
print(f"  switched off while running -> state: {bridge.state()}")
assert not sup.ready and bridge.state() == bridge.OFF

print()
print("=== start with Kodi, for anyone who wants it waiting ===")
sup = fresh({"start_at_boot": "true"})
sup.tick(now=3000)
print(f"  nobody asked, but it is {bridge.state()}")
assert sup.ready, "start at boot means it comes up on its own"

print()
print("=== a machine with no build is told once, not every second ===")
real_supported = platforms.is_supported
platforms.is_supported = lambda key=None: False
try:
    sup = fresh()
    bridge.want(4000)
    sup.tick(now=4001)
    print(f"  state: {bridge.state()}")
    assert not sup.ready
    assert bridge.state().startswith(bridge.FAILED)
    assert "another machine" in bridge.state()

    attempts = [0]
    real_start = sup.start

    def counted(quiet=False):
        attempts[0] += 1
        return real_start(quiet=quiet)

    sup.start = counted
    wait = supervisor._RETRY_AFTER
    for tick in range(wait - 1):
        bridge.want(4002 + tick)
        sup.tick(now=4002 + tick)
    print(f"  {wait - 1} more turns -> {attempts[0]} further attempt(s)")
    assert attempts[0] == 0, "a failure has to back off, not retry every turn"
    bridge.want(4002 + wait)
    sup.tick(now=4002 + wait)
    print(f"  {wait}s later -> {attempts[0]} attempt(s)")
    assert attempts[0] == 1, "after the backoff it tries once more"
    # The video add-on waits 90s on a play, so the backoff has to be well
    # inside that or a first failure can only ever turn into an error.
    assert wait <= 30, "the backoff is too long for someone waiting on a play"
finally:
    platforms.is_supported = real_supported

print()
print("=== a want from a playback that ended long ago does not count ===")
# Start-with-Kodi off, so a want is the only thing that could start it.
sup = fresh({"start_at_boot": "false"})
bridge.want(5000)
sup.tick(now=5000 + bridge.WANT_STALE + 1)
print(f"  a {bridge.WANT_STALE + 1}s old want -> engine loaded: {bool(FakeEngine.log)}")
assert not FakeEngine.log, "a stale want must not start anything"

print()
print("=== a setting the engine only reads at startup makes it restart ===")
from lib import settings as engine_settings  # noqa: E402

sup = fresh()
bridge.want(6000)
sup.tick(now=6000)
assert sup.ready, "it has to be up before a settings change means anything"

before = engine_settings.snapshot()
# Live settings reach a running engine, so these must not disturb it.
S["seed_hours"] = "2"
assert engine_settings.snapshot() == before, (
    "a seeding limit is applied live and must not force a restart")

# The buffer size is read as it comes up, so changing it has to mean again.
S["buffer_size"] = "3"
after = engine_settings.snapshot()
print(f"  buffer_size {before['buffer_size']!r} -> {after['buffer_size']!r}")
assert after != before, "buffer_size has to count as a restart setting"
for key in ("port", "listen_port", "encryption", "proxy_type"):
    assert key in engine_settings.AT_STARTUP_ONLY, (
        f"{key} is read at startup, so it belongs in the restart list")
print(f"  restart on: {', '.join(engine_settings.AT_STARTUP_ONLY)}")
S["buffer_size"] = before["buffer_size"]
S["seed_hours"] = "0"

print()
print("all assertions passed")
