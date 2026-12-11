"""Playing with no debrid key: the consent question, and who must not be asked."""
import harness

S = harness.setup({"base_url": "https://onepace.e6ip.com", "secret_string": "",
                   "p2p_ack": "false"})

import kodistub
from lib import episode_routes as er, p2p, utils

D = harness.dialog()

# Something has to play a torrent, so every case says what is installed
# before saying what the viewer answered: our own engine, or Elementum.
SERVICE = [False]
ELEMENTUM = [True]
# Held before the stubs go on, so the block at the end can try the real ones.
REAL = (p2p.service_installed, p2p.service_enabled)
p2p.service_installed = lambda: SERVICE[0]
p2p.service_enabled = lambda: SERVICE[0]
# Kodi's own switch follows the add-on being there; the engine's does not.
p2p.streaming_on = lambda: True
utils.is_elementum_installed_and_enabled = lambda: ELEMENTUM[0]

# The three buttons arrive as customlabel, nolabel, yeslabel and come back as
# 2, 0, 1 — a pairing worth holding still.
SEEN = []
_orig = kodistub.Dialog.yesnocustom
kodistub.Dialog.yesnocustom = lambda self, *a, **k: (
    SEEN.append(a), _orig(self, *a, **k))[1]


def ask(answers, acked=False, elementum=True, silent=False, service=False,
        p2p_enabled=True):
    rec = harness.recorder()
    SEEN.clear()
    D.yesno_answers = list(answers)
    S["p2p_ack"] = "true" if acked else "false"
    S["p2p_enabled"] = "true" if p2p_enabled else "false"
    S["p2p_engine_url"] = ""
    ELEMENTUM[0], SERVICE[0] = elementum, service
    got = utils.ensure_p2p_ready(silent=silent)
    return got, rec, D.yesno_answers


print("=== the question is only ever asked once ===")
got, rec, left = ask([1], acked=True)
print(f"  already agreed      -> {got}, dialogs shown: {len(SEEN)}")
assert got is True and left == [1], "an agreed viewer must not be asked again"

got, rec, left = ask([1])
print(f"  'Play anyway'       -> {got}, p2p_ack={S['p2p_ack']!r}")
assert got is True and S["p2p_ack"] == "true", "consent must be remembered"

print()
print("=== the buttons sit in the slots their return values mean ===")
heading, message, custom, no, yes = SEEN[0]
print(f"  custom={custom!r} no={no!r} yes={yes!r}")
assert (custom, no, yes) == ("Configure", "Not now", "Play anyway")
assert "peer-to-peer" in message, "the question has to name what it is asking"

print()
print("=== Configure sends them to settings and plays nothing ===")
got, rec, left = ask([2])
opened = [b for b in rec.builtins if "OpenSettings" in b]
print(f"  -> {got}, builtins: {opened}")
assert got is False and opened and S["p2p_ack"] != "true"

print()
print("=== every way of saying no leaves it for later ===")
# The dialog does not reopen in place: a button saying "Not now" that does not
# let you not now reads as a click that failed to register. Nothing is stored,
# so clicking the next episode asks again.
for label, answers in [("Not now", [0, 1]), ("Back or Esc", [-1, 1])]:
    got, rec, left = ask(answers)
    print(f"  {label:<12} -> {got} after {len(SEEN)} dialog, "
          f"p2p_ack={S['p2p_ack']!r}")
    assert got is False and len(SEEN) == 1, "it must not come round again"
    assert left == [1] and S["p2p_ack"] != "true"

print()
print("=== with nothing to play a torrent, ours is what we offer ===")
# One step, not two: the engine lives in the repository they already added to
# get this add-on, so InstallAddon can actually find it.
got, rec, left = ask([1], elementum=False)
fired = [b for b in rec.builtins if "InstallAddon" in b]
print(f"  never installed -> {got}, fired: {fired}")
assert got is False and fired, "it has to offer the install"
assert p2p.SERVICE_ID in fired[0], fired
assert "One Pace P2P Engine" in SEEN[0][1], "say what is missing by name"
assert "Elementum" not in SEEN[0][1], "we do not send anyone there any more"

got, rec, left = ask([2], elementum=False)
print(f"  'Configure' instead -> {got}, settings opened: "
      f"{bool([b for b in rec.builtins if 'OpenSettings' in b])}")
assert got is False and [b for b in rec.builtins if "OpenSettings" in b]

print()
print("=== installed but disabled in Kodi offers Enable, not Install ===")
p2p.service_enabled = lambda: False
got, rec, left = ask([1], elementum=False, service=True)
print(f"  disabled -> {got}, fired: {rec.builtins}")
assert got is False, "enabling it is not consent to play"
assert f"EnableAddon({p2p.SERVICE_ID})" in rec.builtins, rec.builtins
assert not [b for b in rec.builtins if "InstallAddon" in b], (
    "Kodi refuses to install what is already on disk, so Install does nothing")
assert "disabled in Kodi" in SEEN[0][1], SEEN[0][1]
assert "repository" in SEEN[0][1], "enabling may not be the whole fix"
p2p.service_enabled = lambda: SERVICE[0]

print()
print("=== switched off is its own answer, and the switch is what moves ===")
got, rec, left = ask([1], elementum=False, p2p_enabled=False)
print(f"  turned off -> {got}, p2p_enabled={S['p2p_enabled']!r}")
assert got is False, "turning it on is not consent to play"
assert S["p2p_enabled"] == "true", "the button has to actually turn it on"
assert "switched off" in SEEN[0][1], SEEN[0][1]
assert not [b for b in rec.builtins if "InstallAddon" in b], (
    "there is nothing to install while it is switched off")

print()
print("=== which engine would play a torrent ===")
for label, service, elementum, remote, want in [
        ("ours installed",      True,  False, "",            "ours"),
        ("ours and Elementum",  True,  True,  "",            "ours"),
        ("Elementum only",      False, True,  "",            "elementum"),
        ("an engine on the LAN", False, False, "10.0.0.2:65226", "ours"),
        ("nothing at all",      False, False, "",            "")]:
    SERVICE[0], ELEMENTUM[0] = service, elementum
    S["p2p_enabled"], S["p2p_engine_url"] = "true", remote
    got = utils.torrent_backend()
    print(f"  {label:<20} -> {got!r}")
    assert got == want, (label, got)

# Off means off, whatever is installed.
SERVICE[0], ELEMENTUM[0] = True, False
S["p2p_enabled"] = "false"
assert utils.torrent_backend() == "", "the switch has the last word"
print(f"  {'switched off':<20} -> {utils.torrent_backend()!r}")
S["p2p_enabled"], S["p2p_engine_url"] = "true", ""

print()
print("=== the silent paths never raise a dialog ===")
for acked, elementum, expect in [(True, True, True), (False, True, False),
                                 (True, False, True)]:
    got, rec, left = ask([1], acked=acked, elementum=elementum, silent=True)
    print(f"  agreed={str(acked):<5} elementum={str(elementum):<5} -> {got}, "
          f"dialogs: {len(SEEN)}")
    assert got is expect and left == [1] and not SEEN

print()
print("=== only a row someone pressed play on gets asked ===")
SILENT = []
er.ensure_p2p_ready = lambda silent=False: SILENT.append(silent) or False
base = {"catalog_type": "series", "video_id": "pp_onepacee"}
cases = [
    ("a row someone pressed play on", {},               {},                False),
    ("a season queue",                {"quiet": True},  {},                True),
    ("the preference survey",         {"survey": True}, {},                True),
    ("the next-episode hand-off",     {},               {"autoplay": "1"}, True),
]
for label, kwargs, extra, want in cases:
    SILENT.clear()
    assert er._choose_stream({**base, **extra}, **kwargs) is None
    print(f"  {label:<30} silent={SILENT[0]}")
    assert SILENT == [want], (label, SILENT)

print()
print("=== a magnet is not a file to fetch, and the reason is worth saying ===")
# "No stream here can be downloaded" is true but sounds like a glitch to the
# one viewer who can never download anything.
er.ensure_p2p_ready = lambda silent=False: True
er.torrent_backend = lambda: "elementum"
er._cache.get = lambda url: {"streams": [
    {"name": "One Pace", "description": "1080p", "infoHash": "abc123",
     "sources": [], "behaviorHints": {}}]}



def refused(**settings):
    """What Download says when it can find nothing to fetch."""
    for key, value in settings.items():
        S[key] = value
    rec = harness.recorder()
    got = er._choose_stream({"catalog_type": "series", "video_id": "pp_onepacee"},
                            downloadable_only=True)
    assert got is None, got
    return rec.notifications[0][0] if rec.notifications else None


# Asked of the streams, not of the key: a peer-to-peer configuration has a key
# and still has no debrid service, so it used to hear the wrong one of these.
for label, secret in [("no key at all", ""), ("a p2p-only key", "p2p")]:
    said = refused(secret_string=secret)
    print(f"  {label:<15} -> {said!r}")
    assert said == "Downloads need a debrid service", (label, said)

# A debrid stream does exist here; the version preference is what ruled it out,
# so the episode is the problem rather than the service.
er._cache.get = lambda url: {"streams": [
    {"name": "Real-Debrid", "description": "1080p", "url": "https://dl/x.mkv",
     "behaviorHints": {"bingeGroup": "onepace|rd|standard"}},
    {"name": "P2P", "description": "1080p", "infoHash": "abc123", "sources": [],
     "behaviorHints": {"bingeGroup": "onepace|p2p|extended"}}]}
said = refused(secret_string="rdkey=X", preferred_version="2")
print(f"  {'extended, p2p only':<15} -> {said!r}")
assert said == "No stream here can be downloaded", said

S["secret_string"], S["preferred_version"] = "", "0"

print()
print("=== a file on disk is never refused for want of a service ===")
# Play Manually used to go through the gates below before the copy on disk was
# ever looked at, so an unconfigured viewer with no Elementum was told to go
# and install things in order to watch a file they already had.
LOCAL = [("[I] Imported  |  Standard  |  216.98 MB",
          {"video_url": "E:/Anime/ep.mkv", "episode_id": "RO_3"})]
er._held_copies = lambda params: list(LOCAL)
er.ensure_p2p_ready = lambda silent=False: (_asked.append(silent), False)[1]
P = {"catalog_type": "series", "video_id": "RO_3"}

for label, settings, streams in [
        ("no config at all",      {"base_url": "", "secret_string": ""},   None),
        ("no debrid key",         {"base_url": "https://x", "secret_string": ""}, None),
        ("the server says no",    {"base_url": "https://x", "secret_string": "k"},
         lambda url: None),
        ("torrents, no engine",   {"base_url": "https://x", "secret_string": "k"},
         lambda url: {"streams": [{"name": "P2P", "infoHash": "abc", "sources": [],
                                   "behaviorHints": {}}]})]:
    _asked = []
    for key, value in settings.items():
        S[key] = value
    er.torrent_backend = lambda: ""
    if streams is not None:
        er._cache.get = streams
    rec = harness.recorder()
    got = er._choose_stream(dict(P))
    print(f"  {label:<22} -> plays {got and got['video_url']!r}")
    assert got and got["video_url"] == "E:/Anime/ep.mkv", (label, got)

print()
print("=== and it is not nagged about peer-to-peer on the way ===")
# Holding a copy means there is nothing to ask, so the gate is read silently.
S["base_url"], S["secret_string"] = "https://x", ""
_asked = []
er.ensure_p2p_ready = lambda silent=False: (_asked.append(silent), False)[1]
er._choose_stream(dict(P))
print(f"  ensure_p2p_ready(silent={_asked[0]})")
assert _asked == [True], _asked

print()
print("=== with nothing on disk it still says what is wrong ===")
er._held_copies = lambda params: []
S["base_url"], S["secret_string"] = "https://x", ""
rec = harness.recorder()
assert er._choose_stream(dict(P)) is None
print(f"  no copy, no key -> asked out loud: {_asked[-1] is False}")
assert _asked[-1] is False, _asked

S["base_url"], S["secret_string"] = "https://onepace.e6ip.com", ""

print()
print("=== direct playback tells Elementum not to ask about resume ===")
from lib import elementum as _el

_asked = {}


class _Session:
    trust_env = True

    def get(self, url, **kwargs):
        _asked["url"] = url
        return type("R", (), {
            "url": "http://127.0.0.1:65220/files/x.mkv", "status_code": 200,
            "close": lambda s: None})()

    def close(self):
        pass


# resolve_stream imports requests inside the call, so it has to be injected.
import sys as _sys, types as _types
_fake = _types.ModuleType("requests")
_fake.Session = _Session
_fake.RequestException = Exception
_sys.modules["requests"] = _fake
_el._connection = lambda: ("http://127.0.0.1:65220", None)
_got = _el.resolve_stream("magnet:?xt=urn:btih:abc", 2)
print(f"  resolved -> {_got}")
print(f"  asked    -> {_asked['url'].split('?', 1)[1]}")
assert _got.endswith("/files/x.mkv"), _got
assert "index=2&oindex=2" in _asked["url"], _asked["url"]
# "false" is not enough: Elementum distrusts it, because Kodi sends
# resume:false on every plain play, so only "never" silences its dialog.
assert "doresume=never" in _asked["url"], _asked["url"]
assert "doresume=false" not in _asked["url"], _asked["url"]
print("  doresume=never, so its dialog stays shut  OK")

print()
print("=== installed, disabled and missing are three states, not two ===")
# The real functions, because a stub cannot catch one that reads Kodi wrong.
real_installed, real_enabled = REAL
kodistub.ROOTS[p2p.SERVICE_ID] = str(harness.SERVICE)
try:
    print(f"  on and enabled    -> installed={real_installed()} "
          f"kodi_enabled={real_enabled()}")
    assert real_installed() and real_enabled()
    kodistub.recorder.disabled.add(p2p.SERVICE_ID)
    print(f"  disabled in Kodi  -> installed={real_installed()} "
          f"kodi_enabled={real_enabled()}")
    assert real_installed(), "a disabled add-on is still installed"
    assert not real_enabled(), "and Kodi will not run it"
finally:
    kodistub.ROOTS.pop(p2p.SERVICE_ID, None)
    kodistub.recorder.disabled.clear()
print(f"  not installed     -> installed={real_installed()} "
      f"kodi_enabled={real_enabled()}")
assert not real_installed() and not real_enabled()

print()
print("=== the engine's own switch is not Kodi's, and both are asked ===")
SERVICE[0] = True
p2p.streaming_on = lambda: False
print(f"  engine switch off -> {p2p.unavailable()!r}")
assert p2p.unavailable() == "torrent streaming is switched off in the engine"
p2p.streaming_on = lambda: True
print(f"  engine switch on  -> {p2p.unavailable()!r}")
assert p2p.unavailable() == ""

print()
print("all assertions passed")
