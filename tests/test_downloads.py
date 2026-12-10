"""Keeping episodes on disk: names, what is fetchable, and the index."""
import re

import harness

store = harness.setup()
from lib import downloads

SRC = (harness.ADDON / "lib" / "downloads.py").read_text(encoding="utf-8")
ER_SRC = (harness.ADDON / "lib" / "episode_routes.py").read_text(encoding="utf-8")
SRC_API = (harness.ADDON / "lib" / "provider_api.py").read_text(encoding="utf-8")
STREAMS = (harness.ADDON / "lib" / "episode_routes.py").read_text(encoding="utf-8")

print("=== only a stream we can fetch ourselves offers Download ===")
for url, want in (
        ("https://dl.example.com/ep.mkv", True),
        ("http://dl.example.com/ep.mkv", True),
        ("plugin://plugin.video.elementum/play?uri=magnet%3A", False),
        ("magnet:?xt=urn:btih:abc", False),
        ("", False)):
    got = downloads.is_downloadable(url)
    print(f"  {(url or '(empty)')[:46]:<48} {'yes' if got else 'no'}")
    assert got is want, url

pick = STREAMS[STREAMS.index("    if downloadable_only:"):]
pick = pick[:pick.index("log(f\"[streams]")]
assert "is_downloadable" in pick, "a magnet could be picked for download"
assert "No stream here can be downloaded" in pick, "an empty picker would just appear"
print("  downloading filters the picker to streams we can fetch  OK")

row = STREAMS[STREAMS.index("        ctx_items.append(("):]
row = row[:row.index("addContextMenuItems")]
assert "download_episode" in row, "Download is not on the episode row"
print("  Download sits on the episode row, beside Mark Watched  OK")

print()
print("=== filenames survive every platform ===")
for raw, want in (
        ("Romance Dawn", "Romance Dawn"),
        ("Luffy: The Beginning", "Luffy The Beginning"),
        ("Who? What/Why", "Who WhatWhy"),
        ("  spaced  ", "spaced"),
        ("...", "Episode"),
        ("", "Episode")):
    got = downloads.safe_name(raw, "Episode")
    print(f"  {raw!r:<26} -> {got!r}")
    assert got == want, raw
assert len(downloads.safe_name("x" * 400)) <= 120, "a 400-char title would break most filesystems"
print("  long titles are trimmed  OK")

print()
print("=== the layout Kodi and a human both read ===")
for params, want_dir, want_name in (
        ({"series_name": "One Pace", "episode_title": "Romance Dawn",
          "season": "1", "episode": "3", "video_url": "https://x/y.mkv"},
         "One Pace/Season 01/", "1x03 - Romance Dawn.mkv"),
        ({"series_name": "One Pace", "episode_title": "A Special",
          "season": "0", "episode": "1", "video_url": "https://x/y.mp4"},
         "One Pace/Season 00/", "0x01 - A Special.mp4"),
        ({"video_url": "https://x/y"},
         "One Pace/Season 00/", "0x00 - Episode.mkv")):
    directory, name = downloads._target(params)
    print(f"  {directory[-22:]:<24} {name}")
    assert directory.endswith(want_dir), directory
    assert name == want_name, name
print("  specials land in Season 00 as 0x01  OK")

print()
print("=== the extension comes from what the provider named ===")
real = "One.Pace.S01E01.Romance.Dawn.1080p.FHD.H265.10bit.AAC.2.0.JPN.ENG.SPA-OnePace.mkv"
for params, want in (
        ({"filename": real, "video_url": "https://x/play/abc123"}, ".mkv"),
        ({"filename": "ep.MP4", "video_url": "https://x/play/abc123"}, ".mp4"),
        ({"video_url": "https://x/y.mkv?token=abc.def"}, ".mkv"),
        ({"video_url": "https://x/play/abc123"}, ".mkv")):
    params.update({"season": "1", "episode": "2", "episode_title": "T"})
    _, name = downloads._target(params)
    src = (params.get("filename") or params["video_url"])[-28:]
    print(f"  ...{src:<30} -> {name}")
    assert name.endswith(want), name
print("  an extensionless debrid link no longer guesses wrong  OK")

print()
print("=== the provider's own byte count is trusted over the header ===")
dl3 = SRC[SRC.index("def download("):SRC.index("def _remove(")]
assert 'params.get("video_size")' in dl3, "a lying Content-Length would truncate the check"
assert '"video_size": params.get("video_size")' in SRC, "nothing to compare on a re-release"
print("  videoSize drives the progress bar and the short-read check  OK")

print()
print("=== a message from the provider is never saved as the episode ===")
import kodistub
for url, want in (
        ("https://srv/api_errors/MAGNET_MUST_BE_PREMIUM.mp4", "MAGNET_MUST_BE_PREMIUM"),
        ("https://srv/api_errors/AUTH_BAD_APIKEY.mp4?x=1", "AUTH_BAD_APIKEY"),
        ("https://srv/play/key/hash/723321457/realdebrid/DI_4", ""),
        ("https://srv/real.mkv", ""),
        ("", "")):
    got = downloads.error_code(url)
    print(f"  {(url or '(empty)')[-46:]:<48} {got or '-'}")
    assert got == want, url

print()
print("  what each group tells you:")
for code, opens_settings, opening in (
        ("AUTH_BAD_APIKEY", True, "Your configuration key was rejected."),
        ("EXPIRED_TOKEN", True, "Your configuration key was rejected."),
        ("MAGNET_MUST_BE_PREMIUM", False, "Your debrid account will not allow this right now."),
        ("MONTHLY_LIMIT", False, "Your debrid account will not allow this right now."),
        ("MAINTENANCE", False, "The server is having trouble."),
        ("LINK_OFFLINE", False, "That stream is not available."),
        ("SOMETHING_BRAND_NEW", False, "The server refused the download.")):
    message, settings_help = downloads.explain_error(code)
    print(f"    {code:<24} settings={str(settings_help):<5} {message.splitlines()[0]}")
    assert settings_help is opens_settings, code
    assert message.startswith(opening), (code, message)
    assert code.replace("_", " ").capitalize() in message, "the raw code is unreadable alone"

# Every video in public/api_errors should land somewhere deliberate.
known = (downloads._FIXABLE_IN_SETTINGS | downloads._ACCOUNT_LIMITS
         | downloads._TEMPORARY | downloads._THIS_STREAM)
overlap = [c for c in known if sum(
    c in g for g in (downloads._FIXABLE_IN_SETTINGS, downloads._ACCOUNT_LIMITS,
                     downloads._TEMPORARY, downloads._THIS_STREAM)) > 1]
assert not overlap, f"a code in two groups gets whichever advice is checked first: {overlap}"
print(f"  {len(known)} codes grouped, none in two groups at once  OK")

dlx = SRC[SRC.index("def download("):SRC.index("def _prune(")]
assert dlx.index("error_code(response.url)") < dlx.index('xbmcvfs.File(partial'),     "the message video would be written to disk before anyone looked at it"
assert "response.url" in dlx, "checking the requested url misses the redirect"
assert dlx.count("return FAILED") + dlx.count("return _gave_up(") >= 4 and     "return BLOCKED" in SRC, "a queue cannot tell a refusal from a network blip"
print("  caught on the redirect, before a byte is written  OK")


class _Blocked:
    """A provider response that redirected to a message instead of a file."""

    def __init__(self, url, length):
        self.url, self.headers = url, {"Content-Length": str(length)}
        self.read = False

    def raise_for_status(self):
        pass

    def iter_content(self, chunk_size=0):
        self.read = True
        yield b"x" * int(self.headers["Content-Length"])


class _Handle:
    def __init__(self, *a, **k):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def write(self, blob):
        return True


_REAL_FOLDER = downloads.folder


def _attempt(url, length, video_size):
    downloads.read_index = lambda: {"files": {}, "series": {}}
    downloads._write_index = lambda data: None
    downloads.folder = lambda: "C:/dl/"
    downloads.xbmcvfs.File = lambda p, mode="r": _Handle()
    downloads.xbmcvfs.exists = lambda p: False
    downloads.xbmcvfs.delete = lambda p: True
    downloads.xbmcvfs.mkdirs = lambda p: True
    downloads.xbmcvfs.rename = lambda a, b: True
    reply = _Blocked(url, length)
    downloads.session = lambda: type("S", (), {"get": lambda s, *a, **k: reply})()
    kodistub.recorder.reset()
    fields = {"video_url": "https://srv/play/k/h/1/realdebrid/DI_4", "episode_id": "DI_4",
              "series_name": "One Pace", "episode_title": "T", "season": "1",
              "episode": "4", "filename": "x.mkv"}
    if video_size:
        fields["video_size"] = video_size
    return downloads.download(fields), reply.read, list(kodistub.recorder.builtins)


ERR = "https://srv/api_errors/MAGNET_MUST_BE_PREMIUM.mp4"
AUTH = "https://srv/api_errors/AUTH_BAD_APIKEY.mp4"
for label, args, want_status, want_read in (
        ("message, size known", (ERR, 388832, 723321457), downloads.BLOCKED, False),
        ("message, size absent", (ERR, 388832, 0), downloads.BLOCKED, False),
        ("a real file", ("https://srv/real.mkv", 10, 10), downloads.OK, True)):
    status, was_read, ran = _attempt(*args)
    print(f"  {label:<22} -> {status}, downloaded={was_read}")
    assert status == want_status, (label, status)
    assert was_read is want_read, "the message video was fetched anyway"

status, _, ran = _attempt(AUTH, 388832, 0)
assert any("OpenSettings" in c for c in ran), "a rejected key should open settings"
status, _, ran = _attempt(ERR, 388832, 0)
assert not any("OpenSettings" in c for c in ran),     "settings cannot fix a plan limit, so opening them just misleads"
print("  settings open for a rejected key, and only then  OK")

print()
print("=== cancelling mid-transfer keeps nothing and frees the slot ===")
from lib import download_queue as _q
kodistub._WINDOW_PROPS.clear()


class _Slow:
    """Ten chunks, with the cancel arriving on the third."""

    url, headers = "https://srv/real.mkv", {"Content-Length": "10"}

    def raise_for_status(self):
        pass

    def iter_content(self, chunk_size=0):
        for n in range(10):
            if n == 3:
                _q.request_cancel([_q.running()[0]["id"]])
            yield b"x"


downloads.read_index = lambda: {"files": {}, "series": {}}
downloads.folder = lambda: "C:/dl/"
downloads.xbmcvfs.File = lambda p, mode="r": _Handle()
downloads.xbmcvfs.exists = lambda p: False
downloads.xbmcvfs.mkdirs = lambda p: True
kept = []
downloads._write_index = lambda data: kept.append(data)
gone = []
downloads.xbmcvfs.delete = lambda p: gone.append(p) or True
downloads.session = lambda: type("S", (), {"get": lambda s, *a, **k: _Slow()})()
outcome = downloads.download({
    "video_url": "https://srv/play/k/h/1/realdebrid/DI_9", "episode_id": "DI_9",
    "series_name": "One Pace", "episode_title": "T", "season": "1",
    "episode": "9", "filename": "x.mkv", "video_size": 10})
print(f"  outcome: {outcome}, deleted: {[p.rsplit('/', 1)[-1] for p in gone]}")
assert outcome == downloads.CANCELLED, outcome
assert any(p.endswith(".part") for p in gone), "the half-written file was left behind"
assert not kept, "a cancelled download was written into the index"
assert _q.running() == [], "the slot is still held, so nothing else can download"
assert not _q.busy()
print("  nothing kept, slot released  OK")
kodistub._WINDOW_PROPS.clear()

print()
print("=== Re-download replaces the copy it was flagged for ===")
import json as _json
import os

_WAS = {k: getattr(downloads, k) for k in
        ("read_index", "_write_index", "folder", "save_subtitles", "write_report",
         "refresh_container", "session")}
_WAS_VFS = {k: getattr(downloads.xbmcvfs, k) for k in
            ("File", "exists", "delete", "mkdirs", "rename")}
_WAS_DIALOG = downloads.xbmcgui.Dialog

_INDEX = {"files": {}, "series": {}}
_FS = set()
_ANSWER = [True]
_ASKED = []


class _FsHandle:
    def __init__(self, path, mode="r"):
        self.path = path

    def __enter__(self):
        return self

    def __exit__(self, *a):
        _FS.add(self.path)
        return False

    def write(self, blob):
        return True


class _Four:
    url, headers = "https://srv/real.mkv", {"Content-Length": "4"}

    def raise_for_status(self):
        pass

    def iter_content(self, chunk_size=0):
        yield b"abcd"


class _Asking:
    def yesno(self, *a, **k):
        _ASKED.append(a[1] if len(a) > 1 else "")
        return _ANSWER[0]

    def ok(self, *a, **k):
        return True

    def notification(self, *a, **k):
        return True


def _rename_fs(a, b):
    if a not in _FS:
        return False
    _FS.discard(a)
    _FS.add(b)
    return True


downloads.read_index = lambda: _json.loads(_json.dumps(_INDEX))
downloads._write_index = lambda d: (_INDEX.clear(),
                                    _INDEX.update(_json.loads(_json.dumps(d))))
downloads.folder = lambda: "C:/dl/"
downloads.xbmcvfs.File = _FsHandle
downloads.xbmcvfs.exists = lambda path: path in _FS
downloads.xbmcvfs.delete = lambda path: (_FS.discard(path), True)[1]
downloads.xbmcvfs.mkdirs = lambda path: True
downloads.xbmcvfs.rename = _rename_fs
downloads.xbmcgui.Dialog = _Asking
downloads.session = lambda: type("S", (), {"get": lambda s, *a, **k: _Four()})()
downloads.save_subtitles = lambda destination, params: []
downloads.write_report = lambda *a, **k: None
downloads.refresh_container = lambda: None


def _fields(title, variant):
    return {"video_url": "https://srv/play/k/" + "a" * 40 + "/4/realdebrid/RO_3",
            "episode_id": "RO_3", "series_name": "One Pace", "episode_title": title,
            "season": "1", "episode": "3", "filename": "x.mkv",
            "video_size": 4, "variant": variant}


def _seed(cuts):
    """Episodes already on disk, every one of them flagged as re-released."""
    _INDEX["files"].clear()
    _FS.clear()
    for variant in cuts:
        fields = _fields("Romance Dawn", variant)
        directory, name = downloads._target(fields)
        _FS.add(directory + name)
        data = downloads.read_index()
        downloads.remember_into(data, directory + name, fields)
        data["files"][directory + name]["outdated"] = True
        downloads._write_index(data)


def _marker():
    on_disk = {m["episode_id"] for m in downloads.read_index()["files"].values()
               if m.get("episode_id")}
    return downloads.mark("1x03. Romance Dawn", "RO_3", on_disk, plain=True,
                          stale=downloads.outdated_ids())


store["downloads_enabled"], store["download_marker"] = "true", "true"
HELD, FLAGGED = "[COLOR FFA8E6A3]", "[COLOR FFFFD166]"
for note, cuts, fetch, answer, files, want in (
        ("same title", ("standard",), ("Romance Dawn", "standard"), True, 1, HELD),
        ("renamed, Replace", ("standard",), ("Romance Dawn Again", "standard"), True, 1, HELD),
        ("renamed, Keep", ("standard",), ("Romance Dawn Again", "standard"), False, 1, FLAGGED),
        ("another cut, Replace", ("standard",), ("Romance Dawn", "extended"), True, 1, HELD),
        ("another cut, Keep both", ("standard",), ("Romance Dawn", "extended"), False, 2, FLAGGED),
        ("one of two cuts", ("standard", "extended"), ("Romance Dawn", "standard"), True, 2, FLAGGED)):
    _seed(cuts)
    assert _marker().startswith(FLAGGED), note
    _ANSWER[0], _ASKED[:] = answer, []
    downloads.download(_fields(*fetch))
    got = _marker()
    print(f"  {note:<22} files={len(_FS)}  asked={'yes' if _ASKED else 'no'}  "
          f"marker={got[:16]}")
    assert len(_FS) == files, (note, sorted(_FS))
    assert got.startswith(want), (note, got)
print("  a replaced copy clears its own flag, a kept one keeps it  OK")

# Twenty-four modal questions in the middle of a run is not a question.
_seed(("standard",))
_ANSWER[0], _ASKED[:] = False, []
downloads.download(dict(_fields("Romance Dawn", "extended"), in_season=True))
print(f"  inside a season run: asked={'yes' if _ASKED else 'no'}, "
      f"files={len(_FS)}")
assert not _ASKED, "a season run would stop on every episode it re-cut"
assert len(_FS) == 1, sorted(_FS)
assert "params.get(\"in_season\") or xbmcgui.Dialog().yesno(" in SRC,     "the prompt is not suppressed for a run"
print("  it replaces its own stale cut and carries on  OK")

# The old cut's subtitles are no more use than the old cut.
_seed(("standard",))
old_path = next(iter(_INDEX["files"]))
sidecar = downloads._subs_dir(old_path) + "1x03 - Romance Dawn.eng.vtt"
_FS.add(sidecar)
data = downloads.read_index()
data["files"][old_path]["subtitles"] = [sidecar]
downloads._write_index(data)
_ANSWER[0] = True
downloads.download(_fields("Romance Dawn", "extended"))
print(f"  the old cut's subtitle: {'kept' if sidecar in _FS else 'gone'}")
assert sidecar not in _FS, "its subtitles outlived the episode they belong to"
assert old_path not in _FS and len(_FS) == 1, sorted(_FS)
print("  replaced, with its subtitles and its picture  OK")

downloads.folder = lambda: "D:/old/One Pace Premium/"
_seed(("standard",))
downloads.folder = lambda: "C:/dl/"
kodistub.recorder.reset()
_ANSWER[0] = True
downloads.download(_fields("Romance Dawn", "extended"))
print("  cleared: " + ", ".join(x.replace("D:/old/", "") for x in kodistub.recorder.rmdirs))
assert "D:/old/One Pace Premium/One Pace/Season 01" in kodistub.recorder.rmdirs,     "the folder the old cut sat in would stand there forever"
assert "D:/old/One Pace Premium/One Pace" in kodistub.recorder.rmdirs,     kodistub.recorder.rmdirs
print("  and the folders it sat in go with it  OK")

_seed(("extended",))
print(f"  the flagged cut here is {downloads.held_cut('RO_3')!r}")
assert downloads.held_cut("RO_3") == "extended", "Re-download cannot ask for the right cut"
assert downloads.held_cut("NOPE") == "", "a first download would be narrowed to nothing"
dl_ep = ER_SRC[ER_SRC.index("def download_episode("):ER_SRC.index("def get_streams(")]
assert "held_cut" in dl_ep and "prefer=" in dl_ep, \
    "Re-download still takes whatever stream comes first"
assert 'get_setting("preferred_service")' in dl_ep, \
    "a re-download would quietly ignore the preferred service"
print("  Re-download asks the picker for the cut it is replacing  OK")


print()
print("=== pictures beside the video, in the names Kodi looks for ===")
_ART_HITS = []


class _Picture:
    url, headers, content = "https://img/x.jpg", {"Content-Length": "4"}, b"img!"

    def raise_for_status(self):
        pass

    def iter_content(self, chunk_size=0):
        yield b"abcd"


downloads.session = lambda: type("S", (), {
    "get": lambda self, url, **k: (_ART_HITS.append(url), _Picture())[1]})()

ART_META = {"name": "One Pace", "poster": "https://img/p.jpg",
            "background": "https://img/b.jpg", "logo": "https://img/l.png"}


def _art_fields(season, episode, title="Romance Dawn"):
    fields = _fields(title, "standard")
    fields["season"], fields["episode"] = str(season), str(episode)
    fields["thumb"] = f"https://img/{title}-{episode}.jpg"
    fields["season_poster"] = f"https://img/s{season}.jpg"
    return fields


def _held(fields):
    """The episode's own path, with the file in place."""
    directory, name = downloads._target(fields)
    _FS.add(directory + name)
    return directory + name


_FS.clear()
_ART_HITS[:] = []
one = _art_fields(1, 3)
kept = downloads.save_artwork(_held(one), one, ART_META)
for shown in sorted(x.replace("C:/dl/", "") for x in _FS if x.endswith((".jpg", ".png"))):
    print(f"  {shown}")
assert "C:/dl/One Pace/Season 01/1x03 - Romance Dawn-thumb.jpg" in _FS
assert "C:/dl/One Pace/season01-poster.jpg" in _FS
for name in ("poster.jpg", "fanart.jpg", "clearlogo.png"):
    assert f"C:/dl/One Pace/{name}" in _FS, name
assert not any(x.endswith(".part") for x in _FS), "a side name was left behind"
assert kept["episode"]["thumb"].endswith("-thumb.jpg"), kept
assert kept["series"]["logo"].endswith("clearlogo.png"), kept

_ART_HITS[:] = []
two = _art_fields(1, 4)
downloads.save_artwork(_held(two), two, ART_META)
print(f"  a second episode of the season fetched {len(_ART_HITS)} picture(s)")
assert len(_ART_HITS) == 1, "the shared pictures were fetched again"

special = _art_fields(0, 1, "A Special")
downloads.save_artwork(_held(special), special, ART_META)
assert "C:/dl/One Pace/season-specials-poster.jpg" in _FS, sorted(_FS)
print("  specials use Kodi's own season-specials name  OK")

_FS.clear()
_INDEX["files"].clear()
for fields in (one, two):
    path = _held(fields)
    data = downloads.read_index()
    downloads.remember_into(data, path, fields, ART_META,
                            artwork=downloads.save_artwork(path, fields, ART_META))
    downloads._write_index(data)
downloads._remove([_held(one)])
print(f"  one of two gone: its thumbnail "
      f"{'kept' if 'C:/dl/One Pace/Season 01/1x03 - Romance Dawn-thumb.jpg' in _FS else 'gone'}"
      f", season poster "
      f"{'kept' if 'C:/dl/One Pace/season01-poster.jpg' in _FS else 'gone'}")
assert "C:/dl/One Pace/Season 01/1x03 - Romance Dawn-thumb.jpg" not in _FS,     "the episode's own picture outlived it"
assert "C:/dl/One Pace/season01-poster.jpg" in _FS,     "the season poster went while an episode still needed it"
downloads._remove([_held(two)])
assert "C:/dl/One Pace/season01-poster.jpg" not in _FS,     "the season poster would block the prune and sit there forever"
assert "C:/dl/One Pace/poster.jpg" not in _FS, "the series pictures were orphaned"
print("  the last one out takes the shared pictures with it  OK")

art_src = SRC[SRC.index("def _fetch_art("):SRC.index("# A public repo")]
assert "_ART_MAX" in art_src, "a picture of any size would be written"
assert "timeout=10" in art_src, "a slow server would hold the download open"
assert "except Exception" in art_src, "a failed picture would fail the download"
assert SRC.index("artwork = save_artwork(destination, params, meta)") >     SRC.index("xbmcvfs.rename(partial, destination)"),     "artwork would be fetched before the video was safely in place"
drop = SRC[SRC.index("def _remove(paths)"):SRC.index("def delete(params)")]
assert drop.index("_drop_artwork(data, row)") < drop.index("_prune(path"),     "rmdir refuses a folder with our pictures still in it"
print("  fetched after the video lands, cleared before the prune  OK")

print()
print("=== the pictures travel with the library ===")
_FS.clear()
_INDEX["files"].clear()
_INDEX["series"].clear()
mover = _art_fields(1, 3)
start = _held(mover)
data = downloads.read_index()
downloads.remember_into(data, start, mover, ART_META,
                        artwork=downloads.save_artwork(start, mover, ART_META))
downloads._write_index(data)

downloads.folder = lambda: "D:/media/"
_ANSWER[0] = True
downloads.move_downloads()
downloads.folder = lambda: "C:/dl/"
for shown in sorted(x for x in _FS if x.startswith("D:/")):
    print(f"  {shown}")
assert "D:/media/One Pace/Season 01/1x03 - Romance Dawn.mkv" in _FS
assert "D:/media/One Pace/Season 01/1x03 - Romance Dawn-thumb.jpg" in _FS
assert "D:/media/One Pace/season01-poster.jpg" in _FS
assert "D:/media/One Pace/clearlogo.png" in _FS
assert not any(x.startswith("C:/dl/") for x in _FS), sorted(_FS)
row = _INDEX["files"]["D:/media/One Pace/Season 01/1x03 - Romance Dawn.mkv"]
assert row["artwork"]["thumb"].startswith("D:/media/"), row["artwork"]
assert row["artwork"]["season_poster"].startswith("D:/media/"), row["artwork"]
assert _INDEX["series"]["One Pace"]["art"]["logo"].startswith("D:/media/")
print("  nothing is left behind, and the index points at the new home  OK")

print()
print("=== a rescan adopts the pictures already there ===")
_FS.clear()
found = _art_fields(2, 7)
downloads.folder = lambda: "C:/dl/"
there = _held(found)
for name in ("C:/dl/One Pace/Season 02/2x07 - Romance Dawn-thumb.jpg",
             "C:/dl/One Pace/season02-poster.jpg",
             "C:/dl/One Pace/poster.jpg", "C:/dl/One Pace/clearlogo.png"):
    _FS.add(name)
_ART_HITS[:] = []
adopted = downloads._adopted_art(there, 2)
print(f"  episode: {sorted(adopted['episode'])}   series: {sorted(adopted['series'])}")
assert adopted["episode"]["thumb"].endswith("2x07 - Romance Dawn-thumb.jpg")
assert adopted["episode"]["season_poster"].endswith("season02-poster.jpg")
assert adopted["series"]["logo"].endswith("clearlogo.png"), "a png logo was missed"
assert "background" not in adopted["series"], "fanart was invented"
assert not _ART_HITS, "a rescan fetched pictures it already had"
rescan_art = SRC[SRC.index("def rescan("):SRC.index("def _dead_imported(")]
assert "_adopted_art(entry[\"path\"]" in rescan_art,     "a rescan would forget every picture on disk"
print("  found on disk, nothing fetched  OK")

print()
print("=== moving out of a folder of our own clears it ===")
_FS.clear()
_INDEX["files"].clear()
_INDEX["series"].clear()
downloads.folder = lambda: "D:/media/One Pace Premium/"
leaving = _art_fields(1, 5)
left_behind = _held(leaving)
data = downloads.read_index()
downloads.remember_into(data, left_behind, leaving, ART_META,
                        artwork=downloads.save_artwork(left_behind, leaving, ART_META))
downloads._write_index(data)
downloads.folder = lambda: "C:/dl/"
kodistub.recorder.reset()
_ANSWER[0] = True
downloads.move_downloads()
for shown in kodistub.recorder.rmdirs:
    print(f"  removed {shown}")
assert "C:/dl/One Pace/Season 01/1x05 - Romance Dawn.mkv" in _FS, sorted(_FS)
assert not any(x.startswith("D:/media/") for x in _FS), sorted(_FS)
for folder_gone in ("D:/media/One Pace Premium/One Pace/Season 01",
                    "D:/media/One Pace Premium/One Pace",
                    "D:/media/One Pace Premium"):
    assert folder_gone in kodistub.recorder.rmdirs, folder_gone
print("  the season, the series and our own folder all go  OK")

print()
print("=== an imported file's pictures live in our folder, never theirs ===")
_was_profile = downloads._profile
downloads._profile = lambda: "C:/profile/"
downloads.folder = lambda: "C:/dl/"
_FS.clear()
_INDEX["files"].clear()
_INDEX["series"].clear()
theirs = _art_fields(1, 9)
theirs["imported"] = True
their_file = "E:/Their Stuff/One Pace 1x09.mkv"
_FS.add(their_file)
data = downloads.read_index()
downloads.remember_into(data, their_file, theirs, ART_META)
downloads._write_index(data)

_ART_HITS[:] = []
filled = downloads.fill_artwork(only={their_file})
for shown in sorted(x for x in _FS if "/art/" in x):
    print(f"  {shown}")
assert filled == 1, filled
assert sorted(_FS) == sorted([their_file] + [x for x in _FS if "/art/" in x]),     "something was written into their folder"
their_row = _INDEX["files"][their_file]
assert their_row["artwork"]["thumb"] == "C:/profile/art/RO_3-thumb.jpg", their_row["artwork"]
assert their_row["artwork"]["season_poster"].endswith("One Pace-season01-poster.jpg"),     their_row["artwork"]

_ART_HITS[:] = []
assert downloads.fill_artwork(only={their_file}) == 0, "it fetched them all again"
assert not _ART_HITS, "a row that already has its pictures was fetched again"
print("  fetched once, and never again  OK")

downloads._remove([their_file])
print(f"  after forgetting it: their file {'kept' if their_file in _FS else 'GONE'}, "
      f"our pictures {'kept' if any('/art/' in x for x in _FS) else 'gone'}")
assert their_file in _FS, "their own file was deleted"
assert not any("/art/" in x for x in _FS), "our pictures were left behind"

# Ours still go beside the video, which is the copy an update reaches.
_FS.clear()
_INDEX["files"].clear()
_INDEX["series"].clear()
ours = _art_fields(1, 2)
our_file = _held(ours)
data = downloads.read_index()
downloads.remember_into(data, our_file, ours, ART_META)
downloads._write_index(data)
assert downloads.fill_artwork(only={our_file}) == 1
assert _INDEX["files"][our_file]["artwork"]["thumb"] ==     "C:/dl/One Pace/Season 01/1x02 - Romance Dawn-thumb.jpg",     _INDEX["files"][our_file]["artwork"]
print("  and ours still sit beside the video  OK")
downloads._profile = _was_profile

_imp_src = (harness.ADDON / "lib" / "import_folder.py").read_text(encoding="utf-8")
assert "_keep_art(" in _imp_src and "fill_artwork" in _imp_src,     "an import would adopt episodes with no pictures at all"
_add_src = _imp_src[_imp_src.index("def _add("):_imp_src.index("def _keep_art(")]
assert _add_src.index("_write_index(data)") < _add_src.index("_keep_art("),     "the rows have to be written before anything slow happens to them"
_imported_drop = SRC[SRC.index("def _remove(paths)"):SRC.index("def delete(params)")]
assert "_drop_artwork(data, data[\"files\"].pop(path, None) or {})" in _imported_drop,     "forgetting an adopted row would orphan the pictures we fetched for it"
print("  the import keeps them, and forgetting a row drops them  OK")

print()
print("=== the episode row draws the picture, not the link ===")
_FS.clear()
_INDEX["files"].clear()
_INDEX["series"].clear()
shown = _art_fields(1, 7)
shown_path = _held(shown)
data = downloads.read_index()
downloads.remember_into(data, shown_path, shown, ART_META,
                        artwork=downloads.save_artwork(shown_path, shown, ART_META))
downloads._write_index(data)
row = _INDEX["files"][shown_path]
on_disk, poster_on_disk = downloads._drawn_art(row)
print(f"  held     -> {on_disk.rsplit('/', 1)[-1]}")
assert on_disk.endswith("1x07 - Romance Dawn-thumb.jpg"), on_disk
assert poster_on_disk.endswith("season01-poster.jpg"), poster_on_disk

# Deleted by hand: the row keeps the path, so it has to check before drawing.
_FS.discard(on_disk)
missing, _ = downloads._drawn_art(row)
print(f"  deleted  -> {missing!r}, so the caller falls back to the link")
assert missing == "", missing

drawer = SRC[SRC.index("        held_thumb, held_poster = _drawn_art(meta)"):]
drawer = drawer[:drawer.index("_set_episode_art(item, drawn, show,") + 200]
assert "held_thumb or drawn.get(\"thumbnail\")" in drawer,     "a kept thumbnail would lose to the link"
assert "held_poster or meta.get(\"season_poster\")" in drawer,     "a kept season poster would lose to the link"
assert "_drawn_art(meta)" in SRC[SRC.index("def list_on_device("):],     "the pictures would be saved and never drawn"
print("  the kept file wins, and a link is only the fallback  OK")

print()
print("=== every picture a row is missing, not only its thumbnail ===")
_was_profile = downloads._profile
downloads._profile = lambda: "C:/profile/"
_FS.clear()
_INDEX["files"].clear()
_INDEX["series"].clear()
whole = _art_fields(1, 8)
whole_path = _held(whole)
data = downloads.read_index()
downloads.remember_into(data, whole_path, whole, ART_META,
                        artwork=downloads.save_artwork(whole_path, whole, ART_META))
downloads._write_index(data)

# Nothing missing: no questions asked of the server.
_ART_HITS[:] = []
assert downloads.fill_artwork() == 0, "it refetched a row that had everything"
assert not _ART_HITS, _ART_HITS

# A thumbnail someone deleted by hand comes back.
thumb = _INDEX["files"][whole_path]["artwork"]["thumb"]
_FS.discard(thumb)
_ART_HITS[:] = []
print(f"  thumbnail deleted by hand -> filled {downloads.fill_artwork()}")
assert thumb in _FS, "Fetch Missing Artwork could not restore it"
assert len(_ART_HITS) == 1, _ART_HITS

# A series picture deleted by hand comes back.
poster = _INDEX["series"]["One Pace"]["art"]["poster"]
_FS.discard(poster)
_ART_HITS[:] = []
again = downloads.fill_artwork()
print(f"  series poster deleted     -> filled {again}, fetched {len(_ART_HITS)}")
assert poster in _FS, "the series poster could never be fetched again"
assert len(_ART_HITS) == 1, _ART_HITS

# Pictures on disk the index has lost: nothing to fetch, but it must be
# written down again, or the sweep bins files that are still in use.
_INDEX["series"]["One Pace"].pop("art")
_ART_HITS[:] = []
downloads.fill_artwork()
print(f"  index lost the series set -> fetched {len(_ART_HITS)}, "
      f"recorded {len((_INDEX['series']['One Pace'].get('art') or {}))}")
assert not _ART_HITS, "it fetched pictures that were already on disk"
assert (_INDEX["series"]["One Pace"].get("art") or {}).get("poster") == poster,     "fetched or found, it was never written down"
assert downloads.sweep_artwork() == 0, "the sweep removed pictures still in use"
downloads._profile = _was_profile
print("  fetched again, written down, and the sweep leaves it alone  OK")

print()
print("=== with no connection it stops instead of grinding ===")
_FS.clear()
_INDEX["files"].clear()
_INDEX["series"].clear()
for number in range(1, 11):
    waiting = _art_fields(1, number)
    data = downloads.read_index()
    downloads.remember_into(data, _held(waiting), waiting, ART_META)
    downloads._write_index(data)
assert len(_INDEX["files"]) == 10, len(_INDEX["files"])


def _no_connection(url, **kwargs):
    _ART_HITS.append(url)
    raise OSError("no connection")


_was_session = downloads.session
downloads.session = lambda: type("S", (), {
    "get": lambda self, url, **k: _no_connection(url, **k)})()
_ART_HITS[:] = []
kodistub.recorder.reset()
bar = downloads.xbmcgui.DialogProgressBG()
stopped = downloads.fill_artwork(progress=bar)
tried = len([p for p in kodistub.recorder.progress if p[0] == "update"])
print(f"  10 rows, no connection -> looked at {tried}, filled {stopped}")
assert tried == 3, f"it went through {tried} of 10 rows with nothing working"
assert stopped == 0, "it counted pictures it never got"
assert not any(x.endswith((".jpg", ".png")) for x in _FS), sorted(_FS)

# A modal bar has a Cancel, and it has to be read.
downloads.session = _was_session
_ART_HITS[:] = []
kodistub.recorder.reset()
downloads.xbmcgui.DialogProgress.cancel_after = 2
try:
    downloads.fill_artwork(progress=downloads.xbmcgui.DialogProgress())
finally:
    downloads.xbmcgui.DialogProgress.cancel_after = None
asked_for = len([p for p in kodistub.recorder.progress if p[0] == "update"])
print(f"  cancelled on the third row -> looked at {asked_for} of 10")
assert asked_for == 2, f"Cancel was ignored for {asked_for} rows"
fetcher = SRC[SRC.index("def fetch_artwork("):SRC.index("# A public repo")]
assert "xbmcgui.DialogProgress()" in fetcher,     "a background bar has no Cancel, so the viewer could not stop it"
print("  Cancel is honoured, and three dead rows end it  OK")

print()
print("=== a season held both ways keeps one set of shared pictures ===")
_was_profile = downloads._profile
_was_listdir = downloads.xbmcvfs.listdir
downloads._profile = lambda: "C:/profile/"
downloads.folder = lambda: "C:/dl/"
downloads.xbmcvfs.listdir = lambda d: ([], [x[len(d):] for x in _FS
                                            if x.startswith(d)
                                            and "/" not in x[len(d):]])
_FS.clear()
_INDEX["files"].clear()
_INDEX["series"].clear()


def _unwanted():
    """Pictures on disk that no row and no series points at."""
    keep = {p for m in _INDEX["files"].values()
            for p in (m.get("artwork") or {}).values() if p}
    keep |= {p for e in _INDEX["series"].values()
             for p in (e.get("art") or {}).values() if p}
    return sorted(x for x in _FS if x.endswith((".jpg", ".png")) and x not in keep)


for number in (1, 2):
    fields = _art_fields(1, number)
    path = _held(fields)
    data = downloads.read_index()
    downloads.remember_into(data, path, fields, ART_META,
                            artwork=downloads.save_artwork(path, fields, ART_META))
    downloads._write_index(data)
adopted = _art_fields(1, 3)
adopted["imported"] = True
their_one = "E:/Their Stuff/One Pace 1x03.mkv"
_FS.add(their_one)
data = downloads.read_index()
downloads.remember_into(data, their_one, adopted, ART_META)
downloads._write_index(data)

_ART_HITS[:] = []
downloads.fill_artwork(only={their_one})
print(f"  the import fetched {len(_ART_HITS)} picture(s), unwanted: {len(_unwanted())}")
assert len(_ART_HITS) == 2, "it fetched a second set of the series' pictures"
assert _unwanted() == [], _unwanted()

for path in [x for x in list(_INDEX["files"]) if not _INDEX["files"][x].get("imported")]:
    downloads._remove([path])
print(f"  every download gone, unwanted: {len(_unwanted())}")
assert _unwanted() == [], _unwanted()
assert not any(x.startswith("C:/dl/") for x in _FS),     "our pictures were left in a folder with nothing of ours in it"
assert all(p.startswith("C:/profile/art/")
           for p in _INDEX["series"]["One Pace"]["art"].values()),     "the series' pictures still point at a folder we have left"
print("  the series' pictures came home with the imported episode  OK")

downloads._remove([their_one])
assert their_one in _FS and not any(x.endswith((".jpg", ".png")) for x in _FS),     sorted(_FS)
print("  and the last row out takes every picture with it  OK")

print()
print("=== the art folder is swept of pictures nothing wants ===")
_FS.add("C:/profile/art/stray-thumb.jpg")
_FS.add("C:/profile/art/One Pace-poster.jpg")
print(f"  before: {len([x for x in _FS if '/art/' in x])} picture(s) in the folder")
assert downloads.sweep_artwork() == 2, "it left pictures nothing points at"
assert not any("/art/" in x for x in _FS), sorted(_FS)
print("  swept, and only ever inside our own folder  OK")
downloads._profile = _was_profile
downloads.xbmcvfs.listdir = _was_listdir

import xml.etree.ElementTree as _ETree
_art_row = next(x for x in _ETree.parse(harness.ADDON / "resources" / "settings.xml")
                .getroot().iter("setting") if x.get("id") == "fetch_artwork")
assert "fetch_artwork" in _art_row.get("action", ""), _art_row.get("action")
_dl_rows = list(next(c for c in _ETree.parse(
    harness.ADDON / "resources" / "settings.xml").getroot().iter("category")
    if c.get("label") == "Downloads"))


def _follows(setting_id):
    """What greys this row out. Resolved, not spelled out: the offset counts
    every row above it, so rearranging the tab changes the number without
    changing what it means."""
    at = [r.get("id") for r in _dl_rows].index(setting_id)
    rule = _dl_rows[at].get("enable") or ""
    return _dl_rows[at - int(rule[4:rule.index(",")])].get("id")


assert _follows("fetch_artwork") == "downloads_enabled", _follows("fetch_artwork")
_fetch_src = SRC[SRC.index("def fetch_artwork("):SRC.index("# A public repo")]
assert "download_queue.busy()" in _fetch_src, "it would fight a transfer for the disk"
assert "write_report(" in _fetch_src, "the summary would vanish with the dialog"
print("  reachable from the settings tab as well as Manage  OK")

print()
print("=== a picture whose link has moved is fetched again ===")
from lib import provider_api as _api
_was_meta = _api._fetch_provider_meta
_was_profile = downloads._profile
downloads._profile = lambda: "C:/profile/"
downloads.folder = lambda: "C:/dl/"
_FS.clear()
_INDEX["files"].clear()
_INDEX["series"].clear()
moving = _art_fields(1, 6)
moving["series_id"] = "pp_onepacee"
moved_path = _held(moving)
data = downloads.read_index()
downloads.remember_into(data, moved_path, moving, ART_META,
                        artwork=downloads.save_artwork(moved_path, moving, ART_META))
downloads._write_index(data)
was_thumb = _INDEX["files"][moved_path]["artwork"]["thumb"]
assert was_thumb in _FS, was_thumb

SHOW = {"name": "One Pace", "poster": ART_META["poster"],
        "background": ART_META["background"], "logo": ART_META["logo"],
        "seasons": [{"season": 1, "poster": moving["season_poster"]}],
        "videos": [{"id": "RO_3", "thumbnail": "https://img/moved-t6.jpg",
                    "season": 1, "episode": 6}]}
_api._fetch_provider_meta = lambda kind, series_id: SHOW
_ART_HITS[:] = []
shifted = downloads.refresh_artwork()
print(f"  links that had moved: {shifted}")
print(f"  fetched: {[u for u in _ART_HITS]}")
assert shifted == 1, shifted
assert _INDEX["files"][moved_path]["thumb"] == "https://img/moved-t6.jpg"
assert "https://img/moved-t6.jpg" in _ART_HITS, "the new picture was never fetched"
assert _INDEX["files"][moved_path]["artwork"]["thumb"] == was_thumb,     "the row lost track of its own thumbnail"
assert was_thumb in _FS, "the thumbnail was forgotten and never replaced"

_ART_HITS[:] = []
assert downloads.refresh_artwork() == 0, "an unchanged link counted as moved"
assert not _ART_HITS, "nothing had changed, yet something was fetched"
print("  changed once, and left alone after that  OK")
_api._fetch_provider_meta = _was_meta
downloads._profile = _was_profile

upd = SRC[SRC.index("def check_updates("):SRC.index("def _prune(")]
assert "refresh_artwork(progress)" in upd, "Check for Updates ignores the pictures"
assert upd.index("_write_index(data)") < upd.index("refresh_artwork("),     "the release findings would be overwritten by the artwork pass"
assert "picture(s) had changed" in upd, "the summary would not mention them"
print("  and Check for Updates asks about them too  OK")


for _k, _v in _WAS.items():
    setattr(downloads, _k, _v)
for _k, _v in _WAS_VFS.items():
    setattr(downloads.xbmcvfs, _k, _v)
downloads.xbmcgui.Dialog = _WAS_DIALOG

downloads.folder = _REAL_FOLDER          # the rest of the suite needs the real one
downloads.xbmcvfs.exists = lambda p: True

print()
print("=== a half-written file is never kept ===")
# Only the transfer: the artwork below it writes through a .part file too.
dl = SRC[SRC.index("def download("):SRC.index("SUBS_DIR = ")]
assert 'xbmcvfs.File(partial, "w")' in dl, "a failed replacement would truncate the good copy"
assert dl.count("xbmcvfs.delete(partial)") == 5, "errors, short reads, a cancel, a blocked swap and a failed swap"

# Deleting it inside the write loop would mean deleting a file still open.
cancel = dl.index("stopped = True")
assert dl.index('with xbmcvfs.File(partial, "w")') < cancel < dl.index("if stopped:"),     "a cancelled transfer deletes its part file while the handle is still open"
assert dl.index("xbmcvfs.rename(partial, destination)") < dl.index("_remember(destination"), "partial indexed"

# Deleting the file already there before the swap would mean a rename that
# fails leaves neither the old copy nor the new one.
assert dl.index("xbmcvfs.rename(destination, backup)") < dl.index("xbmcvfs.rename(partial, destination)"),     "the old copy is destroyed before the new one is safely in place"
assert "xbmcvfs.rename(backup, destination)" in dl, "a failed swap would not put the old copy back"

# Every way out of a transfer has to hand the slot back, or the next download
# waits behind something that finished long ago.
outer = SRC[SRC.index("def download("):SRC.index("def _fetch(")]
assert "finally:" in outer and "download_queue.release(mine)" in outer,     "an early return would leave the slot held forever"
assert "if not ticket:" in outer, "a season owns its slot across many episodes"

season = ER_SRC[ER_SRC.index("def download_season("):]
season = season[:season.index("def download_episode(")]
assert season.count("download_queue.acquire(") == 1, "a season should take the slot once, not per episode"
assert "ticket=ticket" in season, "each episode would queue behind the season itself"
assert "finally:" in season and "download_queue.release(ticket)" in season
# A refresh an episode rebuilds the whole listing while the run is still
# going, and the screen spins every time one lands.
assert season.count("refresh_container()") == 1,     "a season redraws the list once, at the end"

# Which service it came from, so two at once are told apart at a glance.
from lib.utils import service_mark as _mark
assert _mark("rd", "One Pace") == "[RD] One Pace"
assert _mark("p2p", "One Pace") == "[P2P] One Pace", "a torrent should say so too"
assert _mark("", "One Pace") == "One Pace", "an empty mark would read as a fault"
assert _mark("rd", "") == "", "a mark with nothing to mark"
assert "service_mark(params.get(\"service\")" in SRC,     "a single episode would not say where it came from"
assert "marked = service_mark(" in season, "a season run would not say either"
# The short tag goes to the queue row and the bar, where two downloads need
# telling apart; the summary has room to name the service properly.
assert "download_queue.acquire(marked" in season and "Downloading {marked}" in season,     "the queue row would not say which service the run is pulling from"
assert 'write_report(f"{show_title or \'Downloads\'} — {label}"' in season,     "the summary heading would carry [RD] in the middle of it"
assert season.count("report.append(f\"Service: ") == 2,     "one of the two season summaries does not name the service"
# Indented, so it sits inside the "not in_season" arm: at the outer level it
# would run for every episode of a run and spin the screen on each one.
assert dl.count("refresh_container()") == 1 and     chr(10) + " " * 8 + "refresh_container()" in dl,     "an episode of a run refreshes too, and the screen spins on every one"
assert dl.index("xbmcvfs.rename(partial, destination)") < dl.index("xbmcvfs.delete(backup)"),     "the backup goes before the swap is known to have worked"
assert dl.index("xbmcvfs.delete(backup)") < dl.index("xbmcvfs.delete(already)"),     "a differently named old cut goes before the new file is in place"
assert "raise_for_status()" in dl, "a 404 body would be written to disk"
assert "abortRequested()" in dl, "closing Kodi would not stop the transfer"
print("  the real file only appears once the transfer finished  OK")

print()
print("=== the last step survives a Kodi that has the folder wrong ===")
# Deleting a download folder while Kodi runs leaves Kodi answering exists()
# out of a cache that no longer matches the disk. Windows then refuses the
# rename, because the target it was told about is really still there.
_DISK, _CACHE, _REFUSE = set(), set(), {"on": False}


def _win_rename(src, dst):
    if src not in _DISK or (dst in _DISK and _REFUSE["on"]):
        return False
    _DISK.discard(src)
    _DISK.add(dst)
    _CACHE.discard(src)
    _CACHE.add(dst)
    return True


def _win_copy(src, dst):
    if src not in _DISK:
        return False
    _DISK.add(dst)
    _CACHE.add(dst)
    return True


_saved = (downloads.xbmcvfs.rename, downloads.xbmcvfs.copy,
          downloads.xbmcvfs.exists, downloads.xbmcvfs.delete,
          downloads.xbmcvfs.mkdirs)
downloads.xbmcvfs.rename = _win_rename
downloads.xbmcvfs.copy = _win_copy
downloads.xbmcvfs.exists = lambda path: path in _CACHE
downloads.xbmcvfs.delete = lambda path: (_DISK.discard(path),
                                         _CACHE.discard(path), True)[2]
downloads.xbmcvfs.mkdirs = lambda path: (_CACHE.add(path), True)[1]

_DIR, _DEST = "C:/dl/One Pace/Season 1/", "C:/dl/One Pace/Season 1/6x05.mkv"


def _fresh_disk(on_disk=(), in_cache=()):
    _DISK.clear(), _CACHE.clear()
    _DISK.update({_DIR, _DEST + ".part"} | set(on_disk))
    _CACHE.update({_DIR, _DEST + ".part"} | set(in_cache))


# Nothing in the way: the ordinary path, unchanged.
_fresh_disk()
assert downloads._swap_in(_DEST + ".part", _DEST, _DIR) == ""
assert _DEST in _DISK and _DEST + ".part" not in _DISK
print("  nothing in the way: renamed straight into place  OK")

# A copy Kodi knows about: moved aside, replaced, and the spare dropped.
_fresh_disk(on_disk=[_DEST], in_cache=[_DEST])
assert downloads._swap_in(_DEST + ".part", _DEST, _DIR) == ""
assert _DEST in _DISK and _DEST + ".old" not in _DISK, _DISK
print("  a copy it knew about: swapped, and the old one dropped  OK")

# Your bug: the file is on the disk, Kodi's cache says it is not, and
# Windows will not rename over it. This used to throw the download away.
_REFUSE["on"] = True
_fresh_disk(on_disk=[_DEST])
_why = downloads._swap_in(_DEST + ".part", _DEST, _DIR)
print(f"  disk says yes, Kodi says no  -> {_why or 'put in place anyway'}")
assert _why == "", "a finished download thrown away over a stale cache entry"
assert _DEST in _DISK and _DEST + ".part" not in _DISK, _DISK

# The folder itself gone from under a long transfer.
_fresh_disk()
_CACHE.discard(_DIR)
_DISK.discard(_DIR)
assert downloads._swap_in(_DEST + ".part", _DEST, _DIR) == "", "the folder was not put back"
print("  the folder deleted mid-transfer: made again, then placed  OK")

# Nothing works: the old copy has to come back, and the caller hears why.
_fresh_disk(on_disk=[_DEST], in_cache=[_DEST])
downloads.xbmcvfs.rename = lambda a, b: _win_rename(a, b) if b.endswith(".old") else False
downloads.xbmcvfs.copy = lambda a, b: False
_why = downloads._swap_in(_DEST + ".part", _DEST, _DIR)
print(f"  nothing works at all      -> {_why!r}")
assert _why == "Could not put the file in place", _why
# The name itself will not take a rename, so the old copy cannot go back
# either. It must still be on the disk under a name the log gives.
assert _DEST + ".old" in _DISK, "the copy that was already there is gone for good"
assert "is now {backup!r}" in SRC, "nothing would say where it went"
print("  the copy that was there is kept, and the log says where  OK")

_REFUSE["on"] = False
(downloads.xbmcvfs.rename, downloads.xbmcvfs.copy, downloads.xbmcvfs.exists,
 downloads.xbmcvfs.delete, downloads.xbmcvfs.mkdirs) = _saved

print()
print("=== the same cut never lands twice, but a different cut may ===")
sames = SRC[SRC.index("def _existing("):SRC.index("def _remove_rows(")]
assert 'meta.get("episode_id") == episode_id' in sames, "a different extension would slip past"
assert 'cut_of(meta.get("variant"))' in sames, "Extended would overwrite Standard"
# A download writes "standard", a rescan and an import write nothing at all.
# Comparing those as text makes one episode look like two.
for raw, want in (("standard", "standard"), ("", "standard"), (None, "standard"),
                  (" Standard ", "standard"), ("extended", "extended")):
    print(f"  cut_of({raw!r}) -> {downloads.cut_of(raw)!r}")
    assert downloads.cut_of(raw) == want, raw
assert downloads.cut_of("") == downloads.cut_of("standard"), "two spellings, one cut"
assert downloads.cut_of("extended") != downloads.cut_of(""), "but a real cut differs"
swap = SRC[SRC.index("if already and already != destination"):]
assert "xbmcvfs.delete(already)" in swap[:260], "the old file would sit beside the new one"
# A copy they imported is the exception, and test_imported covers that.
assert "not imported(already)" in swap[:120], "replacing would delete their own file"

base = {"series_name": "One Pace", "episode_title": "Arlong Park", "season": "6",
        "episode": "5", "filename": "x.mkv", "video_url": "https://x/play/AR_5"}
names = {}
for variant in ("standard", "extended", "", "director"):
    names[variant] = downloads._target(dict(base, variant=variant))[1]
    print(f"  {variant or '(none)':<10} -> {names[variant]}")
assert names["standard"] == names[""], "a missing bingeGroup must not rename old files"
assert names["standard"] != names["extended"], "both cuts would share one filename"
assert names["director"] == "6x05 - Arlong Park (Director).mkv", names["director"]
print("  the cut comes from bingeGroup, and standard keeps the plain name  OK")

print()
print("=== the display name is not what decides the cut ===")
from lib.episode_routes import _binge_part
for group, name_says, want in (
        ("onepace|rd|extended", "Extended", "extended"),
        ("muhnpace|rd|extended", "Fillerver", "extended"),
        ("muhnpace|rd|standard", "-", "standard")):
    got = _binge_part(group, 2)
    print(f"  {group:<22} name says {name_says:<10} -> {got}")
    assert got == want, group
assert 'playback_params["variant"] = _binge_part' in STREAMS, "the cut never reaches download"
print("  Fillerver is filed as Extended, like the provider says  OK")

print()
print("=== moving downloads follows the folder setting ===")
mv = SRC[SRC.index("def move_downloads("):SRC.index("def _sweep(")]
assert "_relocate(path, destination)" in mv, "nothing is actually moved"
assert "xbmcvfs.copy" in SRC[SRC.index("def _relocate("):SRC.index("def move_downloads(")],     "a rename across drives fails, so a copy has to back it up"
assert 'data["files"][destination] = entry' in mv, "the index would point at the old path"
assert mv.index("if not planned:") < mv.index("Dialog().yesno"), "it would ask with nothing to do"
assert mv.index("xbmcvfs.exists(destination)") < mv.index("_relocate"), "it would overwrite a file already there"
print("  renames, falls back to copy, and re-keys the index  OK")

import kodistub

store["download_folder"] = "E:/Media"
HOME = downloads.folder()
print(f"  a custom folder: {HOME}")
assert HOME == "E:/Media/One Pace Premium/", HOME

# The default is already a folder of ours, so it gets no folder inside it.
store["download_folder"] = ""
print(f"  the default   : ...{downloads.folder()[-30:]}")
assert not downloads.folder().endswith(downloads.CONTAINER + "/"),     "nesting our folder inside our own folder is just noise"
for setting in ("", "D:" + chr(92) + "Downloads", "E:/Media/", "E:/Media"):
    store["download_folder"] = setting
    got = downloads.folder()
    assert chr(92) not in got, (setting, got)
    assert "//" not in got.replace("://", ""), (setting, got)
    assert got.endswith("/"), (setting, got)
    if setting:
        assert got.endswith(downloads.CONTAINER + "/"), (setting, got)
store["download_folder"] = "E:/Media"

files = {
    "D:/old/One Pace/Season 01/1x01 - Romance Dawn.mkv":
        {"series_name": "One Pace", "season": "1", "episode": "1",
         "episode_title": "Romance Dawn", "episode_id": "RO_1", "variant": "standard"},
    HOME + "One Pace/Season 01/1x02 - Swordsman.mkv":
        {"series_name": "One Pace", "season": "1", "episode": "2",
         "episode_title": "Swordsman", "episode_id": "RO_2", "variant": "standard"},
}
downloads.read_index = lambda: {"files": dict(files), "series": {}}
saved = {}
downloads._write_index = lambda data: saved.update(data)
# Only the sources are on disk; nothing waits at the destinations.
downloads.xbmcvfs.exists = lambda p: p in files or p.endswith("/")
kodistub.Dialog.yesno = lambda self, *a, **k: True
kodistub.recorder.reset()
downloads.move_downloads()
for k in sorted(saved["files"]):
    print(f"  {k}")
assert all(k.startswith(HOME) for k in saved["files"]), saved["files"]
assert len(saved["files"]) == 2, "a row was lost in the move"
# A dialog, not a notification: Kodi draws no notification over the settings
# window these are launched from, so the move happened and nothing said so.
assert kodistub.recorder.notifications[-1] == ("Moved 1 file", "OK"),     "the file already in place should not be moved again"

for name in ("def rescan(", "def check_updates(", "def move_downloads("):
    start = SRC.index(name)
    body = SRC[start:SRC.index(chr(10) + "def ", start + 1)]
    assert "_notify_" not in body,         f"{name} still reports where nothing can be seen"
print("  what settings launches is reported in a dialog  OK")
downloads.xbmcvfs.exists = lambda p: True
store["download_folder"] = ""
print("  only what was outside the folder moves, and the index follows  OK")

print()
print("=== the plain track is the one most people want ===")
from lib.playback import _cache_path
for track, expect in (
        ({"url": "u", "lang": "eng"}, "main.eng.vtt"),
        ({"url": "u", "lang": "eng", "label": "English (CC)"}, "CC.eng.vtt"),
        ({"url": "u", "lang": "spa", "label": "Spanish (DUB)"}, "DUB.spa.vtt"),
        ({"lang": "eng"}, None),
        ({"url": "u"}, None)):
    got = _cache_path(track, "RO_1")
    print(f"  {str(track.get('label') or '(no label)'):<18} -> {got.rsplit('/', 1)[-1] if got else '-'}")
    if expect is None:
        assert got is None, (track, got)
    else:
        assert got and got.endswith(expect), (track, got)
subs_src = SRC[SRC.index("def save_subtitles("):SRC.index("def _prune(")]
assert 'track.get("label") or ""' in subs_src, "an unlabelled track would be skipped"
assert 'if not (url and lang)' in subs_src, "a label is not what makes a track usable"

# Saved with no tag for the plain one, and in the order the feed listed them.
import lib.playback as _pb
_real_fetch, _real_session = _pb._fetch_subtitle, downloads.session
FEED = [{"url": "u1", "lang": "eng"},
        {"url": "u2", "lang": "eng", "label": "English (DUB)"},
        {"url": "u3", "lang": "eng", "label": "English (CC)"},
        {"url": "u4", "lang": "eng", "label": "English (ALT)"}]
store["subs_enabled"], store["sub_langs"] = "true", "eng"
downloads.session = lambda: type("S", (), {"get": lambda self, *a, **k: type(
    "R", (), {"raise_for_status": lambda s: None,
              "json": lambda s: {"RO_1": FEED}})()})()
_pb._fetch_subtitle = lambda url, path: path
downloads.xbmcvfs.mkdirs = lambda p: True
saved = downloads.save_subtitles("C:/dl/One Pace/Season 01/1x01 - Romance Dawn.mkv",
                                 {"sub_id": "RO_1"})
for _s in saved:
    print(f"  {_s}")
assert saved[0].endswith("1x01 - Romance Dawn.eng.vtt"), "the plain track was tagged"
assert [_s.split("Dawn")[1] for _s in saved] ==     [".eng.vtt", ".DUB.eng.vtt", ".CC.eng.vtt", ".ALT.eng.vtt"], saved
# Beside the video, Kodi's own folder scan finds them as well as our list,
# and every track shows twice.
assert all("/" + downloads.SUBS_DIR + "/" in _s for _s in saved), (
    "Kodi scans Subs and Subtitles folders, so it would find them too")
assert downloads.SUBS_DIR.lower() not in ("subs", "subtitles", "vobsubs"), (
    "that is one of the folder names Kodi looks in")
assert not any(_s.startswith("C:/dl/One Pace/Season 01/1x01") for _s in saved), saved
_pb._fetch_subtitle, downloads.session = _real_fetch, _real_session

# Kodi sorts a folder by name, which puts ALT above the plain track, so the
# order has to be handed to it rather than left to the filesystem.
downloads.read_index = lambda: {"files": {"C:/dl/a.mkv": {"subtitles": saved}}, "series": {}}
downloads.xbmcvfs.exists = lambda p: True
assert downloads.local_subtitles("C:/dl/a.mkv") == saved, "the stored order was lost"
assert downloads.local_subtitles("https://x/remote.mkv") == [], "a stream has no sidecars"
play_src = (harness.ADDON / "lib" / "playback.py").read_text(encoding="utf-8")
assert "local_subtitles(video_url)" in play_src, "a download would fall back to the feed"
assert play_src.index("local_subtitles(video_url)") < play_src.index('elif sub_id and'),     "the remote list would win over the files already on disk"
print("  plain track untagged, feed order handed to Kodi  OK")

print()
print("=== a re-release is spotted without touching the add-on's server ===")
# Ids exactly as the meta hands them over, each naming a file that really exists.
for eid, want in (("RO_1", "RO_1"), ("MUHN_WC_15", "Muhn/MUHN_WC_15"),
                  ("ONIG_1", "ONIG/ONIG_1"),
                  ("pp_KUMA_SHAVED_3", "KUMA_SHAVED/KUMA_SHAVED_3"),
                  ("pp_special_fan_1", "Specials/special_fan_1"),
                  ("pp_fools17", "Specials/fools17"),
                  ("special_wapol", "Specials/special_wapol")):
    got = downloads.stream_path(eid)
    print(f"  {eid:<16} -> stream/{got}.json")
    assert got == want, (eid, got)

for url, want in (
        ("https://srv/play/k/cdab4a928dbbff643bbe5531f216eb36a60c85af/397698454/realdebrid/RO_1",
         "cdab4a928dbbff643bbe5531f216eb36a60c85af"),
        ("https://srv/real.mkv", "")):
    assert downloads._info_hash_of(url) == want, url
assert '"info_hash": _info_hash_of' in SRC, "nothing to compare a re-release against"

check = SRC[SRC.index("def check_updates("):SRC.index("def _prune(")]
assert "_tree_hashes()" in check, "it would fetch every episode one by one"
assert 'current == meta.get("stream_sha")' in check,     "an unchanged file would still be fetched"
assert check.index("_tree_hashes()") < check.index("_release_of("),     "the cheap list has to come before the per-episode reads"
assert "6ip.github.io" in SRC and "onepace-premium" not in SRC.split("_TREE_URL")[1][:200],     "the check should not run through the add-on's own server"
print("  one list request, then only what actually moved  OK")

# Editing the JSON moves its hash without touching the release, so the hash
# can only decide *whether to look*, never whether something was re-released.
HASH = "5ecc22012328be9e0cc0cc33f4290291effd6a84"
decide = SRC[SRC.index("        was, was_size ="):SRC.index('meta["stream_sha"] = current')]
assert "info_hash != was" in decide, "the release itself is what changed or did not"
assert "size != was_size" in decide, "an older download has only its byte count"
assert "stale = False" in decide, "with no baseline it would guess"
for note, args, want in (
        ("a field added, same release", (HASH, 475296656, HASH, 475296656), False),
        ("a genuine re-release", ("f" * 40, 480000000, HASH, 475296656), True),
        ("older download, size unchanged", (HASH, 475296656, "", 475296656), False),
        ("older download, size changed", (HASH, 480000000, "", 475296656), True),
        ("nothing stored to compare", (HASH, 475296656, "", 0), False)):
    info_hash, size, was, was_size = args
    if info_hash and was:
        got = info_hash != was
    elif size and was_size:
        got = size != was_size
    else:
        got = False
    print(f"  {note:<32} -> outdated={got}")
    assert got is want, note
print("  a cosmetic edit costs one extra read, and flags nothing  OK")

# Held, but the repo moved on: a different colour and a different glyph.
store["downloads_enabled"] = "true"
fresh = downloads.mark("1x01. Romance Dawn", "RO_1", {"RO_1"})
stale = downloads.mark("1x01. Romance Dawn", "RO_1", {"RO_1"}, stale={"RO_1"})
print(f"  current : {fresh.encode('unicode_escape').decode()}")
print(f"  outdated: {stale.encode('unicode_escape').decode()}")
assert fresh.startswith("[COLOR FFA8E6A3]"), fresh
assert stale.startswith("[COLOR FFFFD166]"), "an outdated row looks the same as a current one"
assert "[/B]" not in downloads.mark("x", "RO_1", {"RO_1"}, plain=True, stale={"RO_1"})
for name, src in (("episode list", STREAMS),
                  ("My Lists", (harness.ADDON / "lib" / "my_lists.py").read_text(encoding="utf-8"))):
    assert '"[B]Re-download[/B]" if' in src, f"{name} never says why to fetch it again"
    assert "download_episode" in src, f"{name} cannot download at all"
    print(f"  {name}: Download, and Re-download when stale  OK")

print()
print("=== a reinstall can find the files again ===")
store["download_folder"] = "D:/dl"
HOME2 = downloads.folder()
TREE = {
    HOME2: (["One Pace"], []),
    f"{HOME2}One Pace/": (["Season 01", "Season 06", downloads.SUBS_DIR], []),
    f"{HOME2}One Pace/Season 01/": ([], ["1x01 - Romance Dawn.mkv", "notes.txt"]),
    f"{HOME2}One Pace/Season 06/": ([], ["6x05 - Arlong Park.mkv",
                                         "6x05 - Arlong Park (Extended).mkv",
                                         "weird name.mkv"]),
}
_real_listdir = downloads.xbmcvfs.listdir
downloads.xbmcvfs.listdir = lambda p: TREE.get(p, ([], []))
found = downloads._walk_downloads()
for f in found:
    print(f"  s{f['season']:02d}e{f['episode']:02d} {f['variant']:<9} {f['path'].rsplit('/', 1)[-1]}")
assert len(found) == 3, "a .txt, an unparseable name and the subs folder should be skipped"
# Empty, not "standard": that is what a download writes, and _existing
# compares the two raw.
assert [f["variant"] for f in found] == ["", "", "extended"], found
assert all(f["series_name"] == "One Pace" for f in found), found
assert not any("weird name" in f["path"] for f in found), "it guessed at a name it cannot read"
assert not any(downloads.SUBS_DIR in f["path"] for f in found), "it walked into the subtitles"
downloads.xbmcvfs.listdir = _real_listdir
store["download_folder"] = ""

rescan_src = SRC[SRC.index("def rescan("):SRC.index("def _series_ids(")]
assert "_fetch_provider_meta" in rescan_src, "titles guessed from filenames would be thin"
assert "Dialog().yesno" in rescan_src, "it would rewrite the index unasked"
assert 'f["path"] not in known' in rescan_src, "it would re-add what is already listed"
assert "write_report(" in rescan_src, "no record of what it did"
rebuilt = SRC[SRC.index("def _rebuilt("):SRC.index("def check_updates(")]
assert '"episode_id": video.get("id"' in rebuilt,     "without an id a rebuilt row cannot be marked watched"
print("  season and cut from the name, everything else from the provider  OK")

print()
print("=== the same jumps, whichever list you are standing in ===")
lists_src = (harness.ADDON / "lib" / "my_lists.py").read_text(encoding="utf-8")
for name, src in (("episode list", STREAMS), ("My Lists", lists_src)):
    block = src[src.index("ctx_items = []"):src.index("addContextMenuItems(ctx_items")]
    assert "browse_download" in block, f"{name} cannot open the folder"
    assert "episode_id=" in block.split("browse_download")[1][:60],         f"{name} has no path, so it must pass the episode instead"
    print(f"  {name}: Browse Folder when the copy is held  OK")

# The route has to accept an episode id, since only Downloads knows the path.
route = SRC[SRC.index("def browse(params):"):SRC.index("def _remove(")]
assert 'path_for(params.get("episode_id"' in route, "an id alone would open nothing"

row = SRC[SRC.index('menu.append(("[B]Browse Folder[/B]"'):SRC.index("items.append((play_url")]
assert "Browse Season..." in row, "no way back to the full season from Downloads"
assert "list_episodes" in row and 'season=season' in row, row[:200]
assert 'if meta.get("series_id")' in row, "an entry with no series would build a broken url"
assert "Browse Season..." in lists_src, "the wording should match My Lists"
print("  Downloads: Browse Season back to the whole thing  OK")

print()
print("=== a downloaded episode still offers the picker ===")
store["downloads_enabled"] = "true"
for pref, held, expect in (("true", {"RO_1"}, True), ("false", {"RO_1"}, False),
                           ("true", set(), False)):
    store["prefer_downloads"] = pref
    got = downloads.offer_manual("RO_1", held)
    print(f"  prefer={pref:<5} downloaded={bool(held)} -> {got}")
    assert got is expect, (pref, held)
store["downloads_enabled"] = "false"
store["prefer_downloads"] = "true"
assert downloads.offer_manual("RO_1", {"RO_1"}) is False, "the feature is off"
store["downloads_enabled"] = "true"

for name, src in (("episode list", STREAMS),
                  ("My Lists", (harness.ADDON / "lib" / "my_lists.py").read_text(encoding="utf-8"))):
    block = src[src.index("ctx_items = []"):src.index("ep_ctx_label,")]
    assert "Play Manually" in block, f"{name} does not offer it"
    assert "manual='1'" in block, f"{name} would play the copy on disk anyway"
    print(f"  {name}: sits above Mark Watched  OK")
resume = STREAMS[STREAMS.index("def check_resume(params):"):]
assert 'params.get("manual")' in resume[:400], "the flag would be ignored"

print()
print("=== subtitles live beside the video and travel with it ===")
subs_src = SRC[SRC.index("def save_subtitles("):SRC.index("def _prune(")]
assert "if not wanted:" in subs_src, "'all languages' would write thirty files an episode"
assert 'get_setting("subs_enabled")' in subs_src, "turning subtitles off would not stop it"
assert "_subs_dir(destination)" in subs_src,     "beside the video, Kodi's folder scan doubles our own list"

downloads.xbmcvfs.exists = lambda p: True
relocated = []
_real_relocate = downloads._relocate
downloads._relocate = lambda a, b: relocated.append((a, b)) or True
video = "C:/old/One Pace/S1/1x01 - A. Long. Name.mkv"
sidecars = [f"C:/old/One Pace/S1/{downloads.SUBS_DIR}/1x01 - A. Long. Name.CC.eng.vtt",
            f"C:/old/One Pace/S1/{downloads.SUBS_DIR}/1x01 - A. Long. Name.spa.vtt"]
downloads.xbmcvfs.mkdirs = lambda p: True
out = downloads._move_subtitles(sidecars + ["C:/other/stranger.vtt"], video,
                                "D:/new/One Pace/Season 01/1x01 - A. Long. Name.mkv")
for _, _to in relocated:
    print(f"  -> {_to}")
assert len(out) == 2, out
assert all(x.startswith(f"D:/new/One Pace/Season 01/{downloads.SUBS_DIR}/1x01 - A. Long. Name.")
           for x in out), out
assert "C:/other/stranger.vtt" not in [a for a, _ in relocated],     "a file that was never ours would be dragged along"
downloads._relocate = _real_relocate

gone = SRC[SRC.index("def _remove("):SRC.index("def delete(")]
assert 'get("subtitles", ())' in gone and "xbmcvfs.delete(sidecar)" in gone,     "deleting an episode would leave its subtitles behind"
mv2 = SRC[SRC.index("def move_downloads("):SRC.index("def _sweep(")]
assert "_move_subtitles(" in mv2, "moving an episode would strand its subtitles"
print("  written, moved and deleted alongside the episode  OK")

print()
print("=== the folders we made go when the last file leaves ===")
store["download_folder"] = "E:/Media"
HOME = downloads.folder()
kodistub.recorder.reset()
downloads._prune(HOME + "One Pace/Season 01/1x01 - A.mkv")
print(f"  removed: {kodistub.recorder.rmdirs}")
assert kodistub.recorder.rmdirs == [HOME + "One Pace/Season 01", HOME.rstrip("/") + "/One Pace"],     kodistub.recorder.rmdirs
kodistub.recorder.reset()
downloads._prune("D:/somewhere/else/file.mkv")
assert kodistub.recorder.rmdirs == [], "a path outside the root must be left alone"
kodistub.recorder.reset()
downloads._prune(HOME + "loose.mkv")
assert kodistub.recorder.rmdirs == [], "the download root itself must never go"

# Moving a library out of the old folder leaves its shells behind, which is
# the one job Move exists for. The default folder counts as ours too.
kodistub.recorder.reset()
was = downloads._roots()[-1]
downloads._prune(was + "One Pace/Season 01/1x01 - A.mkv")
print(f"  the folder downloads used to go in: {kodistub.recorder.rmdirs}")
assert kodistub.recorder.rmdirs == [was + "One Pace/Season 01", was.rstrip("/") + "/One Pace"],     kodistub.recorder.rmdirs
kodistub.recorder.reset()
downloads._prune(was + "loose.mkv")
assert kodistub.recorder.rmdirs == [], "the old root itself must never go either"

# translatePath hands back backslashes, the rest of the path is built with
# slashes; rmdir must be given one shape or Windows keeps the folder.
store["download_folder"] = "D:" + chr(92) + "Downloads"
built = "".join(downloads._target({"series_name": "One Pace", "episode_title": "A",
                                   "season": "0", "episode": "1", "filename": "x.mkv"}))
print(f"  built: {built}")
assert chr(92) not in built, "a mixed-separator path is not the one on disk"
kodistub.recorder.reset()
downloads._prune(built)
assert kodistub.recorder.rmdirs == ["D:/Downloads/One Pace Premium/One Pace/Season 00",
                                    "D:/Downloads/One Pace Premium/One Pace"],     kodistub.recorder.rmdirs
print(f"  and prunes: {kodistub.recorder.rmdirs[0]}")
pr = SRC[SRC.index("def _prune("):SRC.index("def _remove(")]
assert "for _ in range(2)" in pr, "an unbounded walk can spin on a drive root"
assert 'startswith(r + "/")' in pr, "it could climb above a download folder"
assert "directory in roots" in pr, "a root itself could be removed"
assert "_prune(path" in SRC[SRC.index("def _remove("):SRC.index("def delete(")], "delete leaves shells"
assert "_prune(path" in SRC[SRC.index("def move_downloads("):], "moving leaves the old shells"
# A library moved out of a folder of ours is outside every current root, so
# the prune has to be told where it came from or the shells stand forever.
store["download_folder"] = ""
_left = "D:/Media/One Pace Premium/"
_was_file = _left + "One Pace/Season 01/x.mkv"
print(f"  root of a folder we have left: {downloads._root_of(_was_file)}")
assert downloads._root_of(_was_file) == _left
assert downloads._root_of(downloads._profile_root() + "One Pace/Season 01/x.mkv") ==     downloads._profile_root(), "the folder downloads start in is a root too"
assert downloads._root_of("D:/Videos/holiday.mkv") == "", "a stranger's folder is not ours"
_nested = "D:/One Pace Premium/One Pace Premium/"
print(f"  theirs named like ours: {downloads._root_of(_nested + 'One Pace/S01/x.mkv')}")
assert downloads._root_of(_nested + "One Pace/S01/x.mkv") == _nested,     "it would try to clear a folder of theirs that happens to share the name"
kodistub.recorder.reset()
downloads._prune(_was_file)
assert kodistub.recorder.rmdirs == [], "it pruned a folder it was not told about"
kodistub.recorder.reset()
downloads._prune(_was_file, downloads._root_of(_was_file))
print(f"  told where it came from: {kodistub.recorder.rmdirs}")
assert kodistub.recorder.rmdirs == [_left + "One Pace/Season 01",
                                    _left.rstrip("/") + "/One Pace"],     kodistub.recorder.rmdirs
mv3 = SRC[SRC.index("def move_downloads("):SRC.index("def _sweep(")]
assert "_root_of(path)" in mv3, "Move would not know which folder it emptied"
assert "left - set(_roots())" in mv3, "our own folder would stand there empty"
assert "xbmcvfs.rmdir(root" in mv3 and "xbmcvfs.delete" not in mv3,     "Move must never delete a file to tidy a folder up"
assert "still" in mv3, "a folder it could not clear would go unmentioned"
print("  and Move clears the tree it emptied  OK")

store["download_folder"] = ""
print("  season then series, never the root, never outside it  OK")

print()
print("=== the default folder is visible before you ever change it ===")
import xml.etree.ElementTree as _ET
_root = _ET.parse(harness.ADDON / "resources" / "settings.xml").getroot()
_folder = next(x for x in _root.iter("setting") if x.get("id") == "download_folder")
_shown = next(x for x in _root.iter("setting") if x.get("id") == "download_folder_display")
print(f"  stored default : {_folder.get('default')}")
print(f"  showing default: {_shown.get('default')}")
assert _folder.get("default", "") == downloads.DEFAULT_FOLDER, "code and settings disagree"
assert _folder.get("visible") == "false", "the raw path should not be an editable row"
assert _shown.get("default") == "Default", "the row would start blank"
_chooser = next(x for x in _root.iter("setting") if x.get("id") == "choose_download_folder")
assert "choose_download_folder" in _chooser.get("action", ""), _chooser.get("action")

tools_src = (harness.ADDON / "lib" / "tools.py").read_text(encoding="utf-8")
chooser = tools_src[tools_src.index("def choose_download_folder("):
                    tools_src.index("def choose_sub_langs(")]
assert '"Custom..."' in chooser and "Default" in chooser, "there is no way back to default"
assert "from ." not in chooser, "RunScript makes this __main__, so relative imports blow up"

# Three copies of one path: the module, the standalone script, and settings.xml.
import re as _re
_tools_default = _re.search(r'DEFAULT_DOWNLOAD_FOLDER = f?"([^"]+)"', tools_src).group(1)
_tools_default = _tools_default.replace("{ADDON_ID}", "plugin.video.onepacepremium")
print(f"  tools.py      : {_tools_default}")
assert _tools_default == downloads.DEFAULT_FOLDER, "the script and the module disagree"
assert "browseSingle" in chooser, "Custom would have nothing to browse with"

# Every script builds its own Addon object and reads the saved file, so an
# uncommitted folder leaves Move and Rescan working on the old one.
assert _chooser.get("option") == "close",     "the folder would only be shown, not saved, until OK was pressed"
assert "Addon.OpenSettings" in chooser, "the viewer would be left outside Settings"
assert chooser.index("_settled()") < chooser.index("_save_settings("),     "the value could land in a window that is still closing"
assert '"download_folder_display"' in chooser, "the Showing row would go stale"
print("  Default or Custom, and the stored path is never typed by hand  OK")
# The first tab, whatever it is called: Kodi always reopens Settings on it.
_front = _root.find("category")
_groups = [x.get("label") for x in _front if x.get("type") == "lsep"]
print(f"  front page is {_front.get('label')!r}, groups: {_groups}")
assert _groups == ["About", "Connection"], _groups

print()
print("=== the index never outlives the files ===")
lst = SRC[SRC.index("def _sweep("):SRC.index("def _empty(")]
assert "not xbmcvfs.exists(p)" in lst, "deleting a file by hand would leave a dead row"
assert "_write_index(data)" in lst, "the sweep would not be saved"
assert "_sweep(read_index())" in SRC, "the list never sweeps"
print("  files removed by hand are swept on the next visit  OK")

print()
print("=== Downloads opens on three ways in ===")
kodistub._WINDOW_PROPS.clear()
kodistub.recorder.reset()
downloads.list_downloads(None)
landing = kodistub.recorder.directories
print("  " + ", ".join(f"{i.label!r} folder={f}" for _, i, f in landing))
assert [i.label for _, i, f in landing] == ["Downloading", "On Device", "Manage"]
assert not landing[0][2], "the manager opens a window, so it must not be a folder"
assert landing[1][2], "On Device is a folder to walk into"
assert landing[2][2], "Manage is a folder to walk into"

# Manage mirrors the settings tab rather than replacing it, so every row has
# to be a route that exists and every job there has to stay in settings too.
kodistub.recorder.reset()
downloads.list_manage(None)
jobs = kodistub.recorder.directories
print("  Manage: " + ", ".join(repr(i.label) for _, i, _ in jobs))
assert len(jobs) == 6, [i.label for _, i, _ in jobs]
assert jobs[0][1].label == "Last Download Summary",     "what the last run did should be read before starting another"
assert not any(f for _, _, f in jobs), "each one does a job, none navigates"
ROUTES = set(re.findall(r'"([a-z_]+)":\s+"', (harness.ADDON / "lib" / "router.py")
                        .read_text(encoding="utf-8")))
MEDIA = harness.ADDON / "resources" / "skins" / "Default" / "media"
for url, item, _ in jobs:
    action = url.split("action=", 1)[1].split("&")[0]
    assert action in ROUTES, (item.label, action)
    # Reporting is not doing, so the one row that only shows looks different.
    wanted = "info.png" if action == "show_download_report" else "tools.png"
    icon = item.art.get("icon", "")
    assert icon.endswith(wanted), (item.label, icon, wanted)
    assert (MEDIA / wanted).exists(), wanted + " has to ship"
    # A plot, because the skin's info panel is what explains the row.
    says = item._tag.calls.get("setPlot", "")
    assert says and says.strip() and len(says) < 80, (item.label, says)
print("  every row is a real route, with an icon and a one-line description")
for url, item, _ in landing:
    icon = item.art.get("icon", "")
    assert (harness.ADDON / "resources" / "skins" / "Default" / "media"
            / icon.rsplit("/", 1)[-1]).exists(), f"missing art: {icon}"
assert "open_downloads_manager" in landing[0][0] and "list_on_device" in landing[1][0]
assert kodistub.recorder.content == "", "an icon menu should carry no content type"

# The count has to be read fresh every time, so the listing cannot be cached.
assert kodistub.recorder.ended == [True]
from lib import download_queue as _queue
kodistub.recorder.reset()   # a reset is a fresh Kodi, so the queue goes with it
_queue.acquire("1x01 Romance Dawn")
downloads.list_downloads(None)
assert kodistub.recorder.directories[0][1].label == "Downloading  (1)",     kodistub.recorder.directories[0][1].label
print(f"  with one running: {kodistub.recorder.directories[0][1].label!r}  OK")
kodistub._WINDOW_PROPS.clear()

# A menu elsewhere linking straight to a series must not land on the menu.
kodistub.recorder.reset()
downloads.list_downloads({"series": "One Pace"})
assert [i.label for _, i, _ in kodistub.recorder.directories] != ["Downloading", "On Device"],     "a deep link fell through to the landing page"
print("  a deep link still goes straight to the series  OK")

print()
print("=== an empty section is dressed like the root menu ===")
downloads.read_index = lambda: {"files": {}, "series": {}}
downloads._write_index = lambda data: None
kodistub.recorder.reset()
downloads.list_on_device(None)
_, blank, is_folder = kodistub.recorder.directories[0]
print(f"  {blank.label!r}, content={kodistub.recorder.content!r}")
print(f"  art: {sorted(v.rsplit('/', 1)[-1] for v in blank.art.values())}")
assert kodistub.recorder.content == "", "a content type draws an episode row with no episode"
assert not is_folder, "it must not be enterable"
for slot in ("icon", "thumb", "poster", "banner", "landscape"):
    assert blank.art.get(slot, "").endswith("/info.png"), (slot, blank.art)
assert blank.art.get("fanart", "").endswith("/fanart.png"), blank.art
icon_file = harness.ADDON / "resources" / "skins" / "Default" / "media" / "info.png"
assert icon_file.exists(), "the icon the empty state points at is missing"
print("  same background and icon slots the root menu uses  OK")

print()
print("=== the walk is series, then season, then episode ===")
import kodistub
FAKE = {
    "/d/One Pace/Season 01/1x01 - Romance Dawn.mkv":
        {"series_name": "One Pace", "season": "1", "episode": "1",
         "episode_title": "Romance Dawn", "season_poster": "s1.jpg", "thumb": "ep.jpg",
         "episode_id": "RO_1", "series_id": "pp_onepacee",
         "video": {"id": "RO_1", "overview": "Luffy sets out.", "runtime": "24",
                   "released": "2026-06-28T00:00:00.000Z", "imdbRating": "8.9",
                   "thumbnail": "ep.jpg", "season": 1, "episode": 1},
         "duration": 1077, "video_size": 397698454},
    "/d/One Pace/Season 01/1x02 - The Great Swordsman.mkv":
        {"series_name": "One Pace", "season": "1", "episode": "2",
         "episode_title": "The Great Swordsman", "season_poster": "s1.jpg",
         "episode_id": "RO_2", "series_id": "pp_onepacee"},
    "/d/One Pace/Season 00/0x01 - A Special.mkv":
        {"series_name": "One Pace", "season": "0", "episode": "1",
         "episode_title": "A Special", "season_poster": "s0.jpg",
         "episode_id": "SP_1", "series_id": "pp_onepacee"},
    "/d/Muhn Pace/Season 03/3x01 - Elsewhere.mkv":
        {"series_name": "Muhn Pace", "season": "3", "episode": "1",
         "episode_title": "Elsewhere", "season_poster": "m3.jpg"},
}
SHOW = {"One Pace": {"name": "One Pace", "poster": "op.jpg", "description": "A crew.",
                     "genres": ["Animation"], "status": "Continuing", "ageRating": "TV-14",
                     "cast": [{"name": "Luffy", "role": "Self"}],
                     "seasons": [{"season": 1, "poster": "op-s1.jpg"}]},
        "Muhn Pace": {"name": "Muhn Pace", "poster": "mp.jpg"}}
downloads.read_index = lambda: {"files": dict(FAKE), "series": dict(SHOW)}
downloads._write_index = lambda data: None
downloads.xbmcvfs.exists = lambda p: True


def walk(**params):
    kodistub.recorder.reset()
    downloads.list_on_device(params or None)
    return [(url, item.label, folder)
            for url, item, folder in kodistub.recorder.directories]


rows = walk()
print("  top level:")
for _, label, folder in rows:
    print(f"    {label:<24} {'folder' if folder else 'file'}")
assert [r[1] for r in rows] == ["Muhn Pace", "One Pace"], rows
assert all(r[2] for r in rows), "series rows must be folders"

rows = walk(series="One Pace")
print("  inside One Pace:")
for _, label, folder in rows:
    print(f"    {label:<24} {'folder' if folder else 'file'}")
assert [r[1] for r in rows] == ["Specials", "Season 1"], rows

rows = walk(series="One Pace", season="1")
print("  inside Season 1:")
for url, label, folder in rows:
    print(f"    {label:<24} {'folder' if folder else 'file'}")
    assert not folder, "an episode must not be a folder"
    assert "action=play_video" in url, "playing off disk skips our watched tracking"
    assert "sub_id" not in url, "fetching the subtitle list would stall offline"
assert [r[1] for r in rows] == ["1x01. Romance Dawn", "1x02. The Great Swordsman"], rows

specials = walk(series="One Pace", season="0")
print(f"  a special is labelled {specials[0][1]!r}, with no number")
assert specials[0][1] == "A Special", specials

rows = walk(series="Muhn Pace")
assert [r[1] for r in rows] == ["3x01. Elsewhere"], "one season should not add a level"
print("  a series with one season skips straight to its episodes  OK")

print()
print("=== folder rows count what has been watched ===")
from lib import watched as _w
_real_watched = _w.get_watched


def _rows(series, sid, plan, seen):
    files = {}
    for season, count in plan:
        for n in range(1, count + 1):
            files[f"/d/{series}/S{season}/{season}x0{n}.mkv"] = {
                "series_name": series, "season": str(season), "episode": str(n),
                "episode_title": f"E{n}", "episode_id": f"{sid}_{season}_{n}",
                "series_id": sid, "variant": "standard"}
    downloads.read_index = lambda: {"files": dict(files),
                                    "series": {series: {"name": series}}}
    downloads._write_index = lambda data: None
    downloads.xbmcvfs.exists = lambda p: True
    _w.get_watched = lambda s: seen
    kodistub.recorder.reset()
    downloads.list_on_device({"series": series})
    return [(i.label, i.properties) for _, i, _ in kodistub.recorder.directories]


for label, props in _rows("One Pace", "pp", [(1, 4), (2, 1)], {"pp_1_1", "pp_1_2", "pp_1_3"}):
    print(f"  {label:<12} {props.get('WatchedEpisodes', '0')}/{props.get('TotalEpisodes')}"
          f" watched, {props.get('UnWatchedEpisodes')} left")
first = _rows("One Pace", "pp", [(1, 4), (2, 1)], {"pp_1_1", "pp_1_2", "pp_1_3"})[0][1]
assert first["TotalEpisodes"] == "4", first
assert first["WatchedEpisodes"] == "3", "the row claimed nothing had been watched"
assert first["UnWatchedEpisodes"] == "1", first

none_seen = _rows("One Pace", "pp", [(1, 2), (2, 1)], set())[0][1]
assert "WatchedEpisodes" not in none_seen, "a zero count is noise the skin has to hide"
_w.get_watched = _real_watched
downloads.read_index = lambda: {"files": dict(FAKE), "series": dict(SHOW)}
print("  counted against the watched store, not assumed unwatched  OK")

print()
print("=== the counts and artwork the season list already uses ===")
kodistub.recorder.reset()
downloads.list_on_device({"series": "One Pace"})
_, first, _ = kodistub.recorder.directories[0]
print(f"  Specials  ->  {first.properties.get('TotalEpisodes')} episode(s), "
      f"poster={first.art.get('poster')}")
assert first.properties.get("TotalEpisodes") == "1", first.properties
assert "(" not in first.label, "counts belong in properties, not the label"

kodistub.recorder.reset()
downloads.list_on_device({"series": "One Pace", "season": "1"})
_, ep, _ = kodistub.recorder.directories[0]
shown = ep._tag.calls
print(f"  episode tags set offline: {sorted(shown)[:6]}")
assert ep.art.get("poster") == "op-s1.jpg" or ep.art.get("poster"), ep.art
assert "_set_show_tags" in SRC and "_set_season_art" in SRC,     "the download lists should use the same helpers browsing does"
print("  same tag and art helpers as normal browsing  OK")

print()
print("=== a held season shows its own text, with no connection ===")
# The index already keeps the whole seasons array (_META_KEYS), so this needs
# neither a fetch nor a new field on the rows.
_held = {}
for _season, _count in ((1, 2), (2, 1)):
    for _n in range(1, _count + 1):
        _held[f"/d/One Pace/S{_season}/e{_n}.mkv"] = {
            "season": _season, "episode": _n, "series_name": "One Pace",
            "episode_title": f"E{_n}", "episode_id": f"pp_{_season}_{_n}",
            "series_id": "pp", "variant": "standard"}
_offline_show = {"name": "One Pace", "description": "The show's own words.",
                 "seasons": [{"season": 1, "overview": "Just this season."},
                             {"season": 2, "overview": None}]}
_real_read = downloads.read_index
_real_exists_d = downloads.xbmcvfs.exists
downloads.read_index = lambda: {"files": dict(_held),
                                "series": {"One Pace": _offline_show}}
downloads._write_index = lambda data: None
downloads.xbmcvfs.exists = lambda p: True
kodistub.recorder.reset()
downloads.list_on_device({"series": "One Pace"})
_season_plots = {i.label: i._tag.calls.get("setPlot")
                 for _, i, _ in kodistub.recorder.directories}
for _lab in sorted(_season_plots):
    print(f"  {_lab:<10} {_season_plots[_lab]!r}")
assert _season_plots.get("Season 1") == "Just this season.", _season_plots
assert _season_plots.get("Season 2") == "The show's own words.", _season_plots

# The same rows, named the way the viewer asked. The names ride in the index,
# so this works with nothing to fetch.
_offline_show["seasons"][0]["name"] = "Romance Dawn"
_offline_show["seasons"][1]["name"] = "Orange Town"
_label_modes = {}
for _mode in ("0", "1", "2"):
    store["season_labels"] = _mode
    kodistub.recorder.reset()
    downloads.list_on_device({"series": "One Pace"})
    _label_modes[_mode] = [i.label for _, i, _ in kodistub.recorder.directories]
    print(f"  mode {_mode} -> {_label_modes[_mode]}")
assert _label_modes["0"] == ["Season 1", "Season 2"], _label_modes["0"]
assert _label_modes["1"] == ["Romance Dawn", "Orange Town"], _label_modes["1"]
assert _label_modes["2"] == ["S1 · Romance Dawn",
                             "S2 · Orange Town"], _label_modes["2"]

# The breadcrumb inside a season has to agree with the row that opened it.
store["season_labels"] = "1"
kodistub.recorder.reset()
downloads.list_on_device({"series": "One Pace", "season": "1"})
print(f"  breadcrumb -> {kodistub.recorder.category!r}")
assert kodistub.recorder.content == "episodes"
assert kodistub.recorder.category == "One Pace - Romance Dawn",     f"the breadcrumb disagrees with the row that opened it: "     f"{kodistub.recorder.category!r}"
store["season_labels"] = "0"

downloads.read_index = _real_read
downloads.xbmcvfs.exists = _real_exists_d
print("  named from the index, with no connection and no new field  OK")

print()
print("=== a downloaded episode carries what the online one does ===")
kodistub.recorder.reset()
downloads.list_on_device({"series": "One Pace", "season": "1"})
_, first, _ = kodistub.recorder.directories[0]
have = set(first._tag.calls)
print(f"  {len(have)} tags set: {', '.join(sorted(have))[:88]}...")
for needed in ("setPlot", "setYear", "setPremiered", "setFirstAired", "setRating",
               "setCast", "setGenres", "setMpaa", "setTvShowStatus", "setDuration"):
    assert needed in have, f"{needed} never runs, so the skin shows a blank there"
assert first.art.get("thumb") == "ep.jpg", first.art
shown = first._tag.calls["setDuration"]
shown = shown[0] if isinstance(shown, (list, tuple)) else shown
print(f"  runtime: {shown}s from the stream, not 1440s from the series")
assert shown == 1077, "the round series runtime would be shown instead"
print("  plot, date, rating, cast, runtime and artwork all present  OK")

print()
print("=== every row can be played and removed ===")
labels = [c[0] for c in first.context]
print(f"  episode:  {labels}")
assert labels[0] == "[B]Mark Watched[/B]", labels
assert labels[-1] == "[B]Delete[/B]", labels
assert "[B]Browse Folder[/B]" in labels, "no way to see the file itself"
browse = next(c for c in first.context if "Browse" in c[0])[1]
assert "action=browse_download" in browse, browse

# Kodi has no builtin for the desktop's file manager, so each platform gets
# its own command and anything else falls back to Kodi's own browser.
import xbmc as _xbmc
_was = _xbmc.getCondVisibility
downloads.xbmcvfs.exists = lambda p: True
for platform, expected in (
        ("System.Platform.Windows", "System.Exec(explorer.exe"),
        ("System.Platform.OSX", "System.Exec(open"),
        ("System.Platform.Linux", "System.Exec(xdg-open"),
        (None, "ActivateWindow(Videos,")):
    _xbmc.getCondVisibility = lambda c, want=platform: c == want
    kodistub.recorder.reset()
    downloads.browse({"path": "D:/Downloads/One Pace Premium/One Pace/Season 01/1x01 - A.mkv"})
    ran = kodistub.recorder.builtins[0]
    print(f"  {platform or 'a TV box with none':<26} -> {ran[:62]}")
    assert ran.startswith(expected), ran
    assert "1x01 - A.mkv" not in ran, "that opens the file, not the folder it is in"
_xbmc.getCondVisibility = lambda c: c == "System.Platform.Windows"
kodistub.recorder.reset()
downloads.browse({"path": "D:/Downloads/One Pace/Season 01/1x01 - A.mkv"})
assert chr(92) in kodistub.recorder.builtins[0], "explorer wants backslashes"
kodistub.recorder.reset()
downloads.xbmcvfs.exists = lambda p: False
downloads.browse({"path": "D:/gone/1x01 - A.mkv"})
assert kodistub.recorder.builtins == [], "it would open a folder that is not there"
downloads.xbmcvfs.exists = lambda p: True
_xbmc.getCondVisibility = _was

kodistub.recorder.reset()
downloads.list_on_device({"series": "One Pace"})
_, season_row, _ = kodistub.recorder.directories[0]
print(f"  season :  {[c[0] for c in season_row.context]}")
assert any("Delete Specials" in t for t, _ in season_row.context), season_row.context
# The row carries the scope, not a folder: a mixed season has two answers,
# and which one is meant can only be asked at the moment it is clicked.
season_browse = next(c for t, c in season_row.context if "Browse Folder" in t)
assert "series=One+Pace" in season_browse and "season=0" in season_browse, season_browse
assert "dir=" not in season_browse, "a folder settled too early cannot ask"
# A season folder holds every episode of it, so that is what it resolves to.
assert downloads._ask_where("One Pace", "0").endswith("Season 00"),     downloads._ask_where("One Pace", "0")

kodistub.recorder.reset()
downloads.list_on_device(None)
_, series_row, _ = kodistub.recorder.directories[0]
print(f"  series :  {[c[0] for c in series_row.context]}")
assert any("Delete Series" in t for t, _ in series_row.context), series_row.context
# The deepest folder holding everything of that series: with one season
# that is the season itself, which saves opening a folder to find one folder.
series_browse = next(c for t, c in series_row.context if "Browse Folder" in t)
assert "series=" in series_browse and "season=" not in series_browse, series_browse
_who = series_browse.split("series=")[1].rstrip(")").replace("+", " ")
print(f"  series folder: {downloads._ask_where(_who, None)}")
assert downloads._ask_where(_who, None), "the series row would open nothing"

print()
print("=== a right-to-left path goes to Kodi's own browser on Windows ===")
for text, want in (("D:/Downloads/One Pace", False),
                   ("D:/\u062a\u062d\u0645\u064a\u0644\u0627\u062a/Video", True),
                   ("D:/\u05e1\u05e8\u05d8\u05d9\u05dd/One Pace", True)):
    got = downloads._right_to_left(text)
    shown = text.encode("unicode_escape").decode()
    print(f"  {shown[:44]:<46} reorders: {got}")
    assert got is want, text

_was_cond = _xbmc.getCondVisibility
for platform, path, wants_shell in (
        ("System.Platform.Windows", "D:/Downloads/One Pace", True),
        ("System.Platform.Windows",
         "D:/\u062a\u062d\u0645\u064a\u0644\u0627\u062a/Video", False),
        ("System.Platform.Linux",
         "D:/\u062a\u062d\u0645\u064a\u0644\u0627\u062a/Video", True)):
    _xbmc.getCondVisibility = lambda c, _p=platform: c == _p
    kodistub.recorder.reset()
    downloads.browse({"dir": path})
    ran = kodistub.recorder.builtins[0]
    print(f"  {platform.split('.')[-1]:<8} "
          f"{path.encode('unicode_escape').decode()[:26]:<28} -> {ran.split('(')[0]}")
    assert ran.startswith("System.Exec") is wants_shell, (platform, path, ran)
    if not wants_shell:
        assert '"' + path + '"' in ran, "the path would be cut at a comma"
ARABIC = "D:/" + "".join(chr(c) for c in (0x62a, 0x62d, 0x645, 0x64a, 0x644, 0x627, 0x62a)) + "/Video"
_xbmc.getCondVisibility = lambda c: c == "System.Platform.Windows"
for choice, name, path, wants_shell in (
        ("0", "latin", "D:/Downloads/One Pace", True),
        ("0", "arabic", ARABIC, False),
        ("1", "latin", "D:/Downloads/One Pace", False),
        ("1", "arabic", ARABIC, False),
        ("2", "latin", "D:/Downloads/One Pace", True),
        ("2", "arabic", ARABIC, True)):
    store["browse_with"] = choice
    kodistub.recorder.reset()
    downloads.browse({"dir": path})
    ran = kodistub.recorder.builtins[0]
    print(f"  {['Automatic', 'Kodi', 'File Manager'][int(choice)]:<13} "
          f"{name:<7} -> {ran.split('(')[0]}")
    assert ran.startswith("System.Exec") is wants_shell, (choice, name, ran)
store["browse_with"] = "0"
_xbmc.getCondVisibility = _was_cond
print("  Kodi and File Manager are honoured, Automatic decides  OK")

_pick = next(x for x in _ETree.parse(harness.ADDON / "resources" / "settings.xml")
             .getroot().iter("setting") if x.get("id") == "browse_with")
assert _pick.get("values") == "Automatic|Kodi|File Manager", _pick.get("values")
assert _pick.get("default") == "0", "it would not start on Automatic"
assert _follows("browse_with") == "downloads_enabled", _follows("browse_with")
assert set(downloads._BROWSE_WITH) == {"0", "1", "2"},     "the code and the row disagree about how many choices there are"
print("  the row offers three, starting on Automatic  OK")

print()
print("=== a row spanning two folders asks which one ===")
_was_read, _was_dialog = downloads.read_index, downloads.xbmcgui.Dialog
MIXED = {
    "C:/dl/One Pace/Season 01/1x01 - A.mkv":
        {"series_name": "One Pace", "season": "1", "episode": "1"},
    "C:/dl/One Pace/Season 01/1x02 - B.mkv":
        {"series_name": "One Pace", "season": "1", "episode": "2"},
    "E:/Their Stuff/One Pace 1x03.mkv":
        {"series_name": "One Pace", "season": "1", "episode": "3", "imported": True},
}
downloads.read_index = lambda: {"files": dict(MIXED), "series": {}}
spots = downloads._destinations(list(MIXED))
print(f"  destinations: {spots}")
assert spots == [("C:/dl/One Pace/Season 01", 2, True),
                 ("E:/Their Stuff", 1, False)], spots

SPLIT = {
    "C:/old/One Pace Premium/One Pace/Season 01/1x01 - A.mkv":
        {"series_name": "One Pace", "season": "1", "episode": "1"},
    "D:/new/One Pace Premium/One Pace/Season 01/1x02 - B.mkv":
        {"series_name": "One Pace", "season": "1", "episode": "2"},
}
downloads.read_index = lambda: {"files": dict(SPLIT), "series": {}}
halves = downloads._destinations(list(SPLIT))
print(f"  a half-finished move: {[(w.split('/')[1], n) for w, n, _ in halves]}")
assert len(halves) == 2, halves
assert all(mine for _, _, mine in halves), "both halves are ours"
assert sum(n for _, n, _ in halves) == 2, "the counts do not add up"
downloads.read_index = lambda: {"files": dict(MIXED), "series": {}}

asked = []
downloads.xbmcgui.Dialog = lambda: type("D", (), {
    "select": lambda s, heading, items, **k: (asked.append((heading, list(items))), 1)[1],
    "ok": lambda s, *a, **k: True,
    "notification": lambda s, *a, **k: True})()
picked = downloads._ask_where("One Pace", "1")
print(f"  asked {asked[0][0]!r} about {len(asked[0][1])} folders -> {picked}")
assert len(asked[0][1]) == 2, asked
assert "(2)" in asked[0][1][0] and "(1)" in asked[0][1][1], asked[0][1]
# A path in another script can draw as empty boxes, so say which side it is.
assert asked[0][1][0].startswith("Downloaded"), asked[0][1]
assert asked[0][1][1].startswith("Imported"), asked[0][1]
assert picked == "E:/Their Stuff", picked

# Everything in one place needs no question.
downloads.read_index = lambda: {"files": {k: v for k, v in MIXED.items()
                                          if not v.get("imported")}, "series": {}}
asked.clear()
assert downloads._ask_where("One Pace", "1") == "C:/dl/One Pace/Season 01"
assert not asked, "it asked about a single folder"

# A row that spans two folders says so before it is pressed.
browse_src = SRC[SRC.index("                spots = _destinations(paths[name]"):]
assert "Browse Folder{'s' if len(spots) > 1 else ''}" in browse_src[:400],     "the label would promise one folder and offer two"
downloads.read_index, downloads.xbmcgui.Dialog = _was_read, _was_dialog
print("  one folder opens itself, two are offered with counts  OK")

print()
print("=== On Device is ordered the way Browse is, not alphabetically ===")
_real_order = downloads.read_index, downloads._write_index
_INDEX = {"files": {
    "/d/Muhn Pace/S1/a.mkv": {"series_name": "Muhn Pace", "series_id": "mp",
                              "season": "1", "episode": "1"},
    "/d/One Pace/S1/b.mkv":  {"series_name": "One Pace", "series_id": "op",
                              "season": "1", "episode": "1"},
    "/d/Zed Pace/S1/c.mkv":  {"series_name": "Zed Pace", "series_id": "zp",
                              "season": "1", "episode": "1"},
}, "series": {}}
downloads.read_index = lambda: _INDEX
saved = []
downloads._write_index = lambda d: saved.append(d)
downloads.xbmcvfs.exists = lambda p: True

import lib.provider_api as _api
_real_series_order = _api.series_order
# The catalog puts One Pace first; alphabetically it would be second.
_api.series_order = lambda: {"op": 0, "mp": 1, "zp": 2}
kodistub.recorder.reset()
downloads.list_on_device(None)
shown = [i.label for _, i, _ in kodistub.recorder.directories]
print(f"  catalog order: {shown}")
assert shown == ["One Pace", "Muhn Pace", "Zed Pace"], shown
assert saved, "the order was not kept, so it would be re-fetched every visit"

# Kept, so the next visit does not need the catalog at all.
_api.series_order = lambda: (_ for _ in ()).throw(AssertionError("asked again"))
kodistub.recorder.reset()
downloads.list_on_device(None)
assert [i.label for _, i, _ in kodistub.recorder.directories] == shown
print("  held on a second visit without asking the catalog again  OK")

# Offline, or a series the catalog does not carry: fall back, never fail.
_INDEX["series"] = {}
_api.series_order = lambda: {}
kodistub.recorder.reset()
downloads.list_on_device(None)
fallback = [i.label for _, i, _ in kodistub.recorder.directories]
print(f"  with no catalog: {fallback}")
assert fallback == ["Muhn Pace", "One Pace", "Zed Pace"], fallback
_api.series_order = _real_series_order

# On Device has to work with no connection. Reading the order must never
# reach the network: two twenty-second timeouts and an error toast would
# land on the one section that is meant to work offline.
import lib.provider_api as _papi
body = SRC_API[SRC_API.index("def series_order("):SRC_API.index("def _catalog_priority(")]
assert "fetch_data" not in body and "_fetch_" not in body,     "the series order fetches, so an offline visit stalls on timeouts"
assert body.count("_cache.get(") == 2, "it should read both the manifest and the catalog from cache"
print("  the order is read from cache only, never fetched  OK")

downloads.read_index, downloads._write_index = _real_order

print()
print("=== a title that ends in a bracket is not a cut ===")
# Real: "Farewell (Filler)" is episode 4 of Oni Pace season 2 and episode 94
# of Muhn Pace season 32. Read off disk it parses as the cut "Filler".
NAMED = downloads._NAMED
for stem, title, cut in (("2x04 - Farewell (Filler)", "Farewell", "Filler"),
                         ("6x05 - Arlong Park (Extended)", "Arlong Park", "Extended")):
    m = NAMED.match(stem)
    assert (m.group(3), m.group(4)) == (title, cut), m.groups()
print("  the filename alone cannot tell them apart")

rescan_body = SRC[SRC.index("def rescan("):]
rescan_body = rescan_body[:rescan_body.index(chr(10) + "def ")]
assert 'f"{entry[' in rescan_body and "entry[\"variant\"] = \"\"" in rescan_body,     "nothing checks the parsed cut against the name the provider gave"

# What the check does, on both cases.
for real_title, stem_title, cut, want in (("Farewell (Filler)", "Farewell", "Filler", ""),
                                          ("Arlong Park", "Arlong Park", "Extended", "extended")):
    variant = cut.lower()
    if cut and f"{stem_title} ({cut})" == downloads.safe_name(real_title):
        variant = ""
    print(f"  provider says {real_title!r:<22} -> variant {variant!r}")
    assert variant == want, (real_title, variant)

print()
print("=== a rescan adopts the subtitles sitting beside the file ===")
# Our folder is named so Kodi will not scan it, which is what stopped the
# duplicates. So a rebuilt row that forgets them leaves them unreachable —
# on the one path meant to recover a library after a reinstall.
_real_listdir = downloads.xbmcvfs.listdir
downloads.xbmcvfs.listdir = lambda p: ([], [
    "1x01 - Romance Dawn.ara.vtt", "1x01 - Romance Dawn.ALT.ara.vtt",
    "1x01 - Romance Dawn.eng.vtt", "1x02 - Other.eng.vtt", "cover.jpg"])
found = downloads._sidecars("C:/dl/One Pace/Season 01/1x01 - Romance Dawn.mkv")
names = [f.rsplit("/", 1)[-1] for f in found]
print("  " + ", ".join(names))
assert all(n.startswith("1x01 ") for n in names), "picked up another episode's"
assert all(n.endswith(".vtt") for n in names), "picked up something that is not a subtitle"
assert names.index("1x01 - Romance Dawn.ara.vtt") < names.index("1x01 - Romance Dawn.ALT.ara.vtt"),     "ALT came first, which is the ordering Kodi gets wrong on its own"
downloads.xbmcvfs.listdir = _real_listdir

start = SRC.index("def rescan(")
rescan_src = SRC[start:SRC.index(chr(10) + "def ", start + 1)]
assert "_sidecars(" in rescan_src, "the rescan rebuilds rows without their subtitles"
print("  adopted in the feed's order, nothing else picked up  OK")

print()
print("=== a rescan looks where downloads used to go, not only where they go now ===")
# Changing the folder leaves the old files working where they are, so a scan
# that only saw the current one found a library of exactly the newest episode.
_real_folder, _real_profile = downloads.folder, downloads._profile
downloads.folder = lambda: "C:/Users/kodi/Downloads/One Pace Premium/"
downloads._profile = lambda: "C:/Users/kodi/AppData/Roaming/Kodi/userdata/addon_data/pp/"
roots = downloads._roots()
for r in roots:
    print(f"  {r}")
assert len(roots) == 2, roots
assert roots[1].endswith("/downloads/"), roots[1]

# Pointed at the default, there is only one place to look.
downloads.folder = lambda: "C:/Users/kodi/AppData/Roaming/Kodi/userdata/addon_data/pp/downloads/"
assert len(downloads._roots()) == 1, downloads._roots()
downloads.folder, downloads._profile = _real_folder, _real_profile
print("  both roots when they differ, one when they do not  OK")

print()
print("=== a rebuilt row knows how big the file is ===")
# video_size was hardcoded to 0, which is what emptied the information panel
# and left the update check with nothing to compare.
downloads.xbmcvfs.Stat.sizes = {"C:/dl/One Pace/Season 01/1x01 - Romance Dawn.mkv": 397698454}
got = downloads._size_on_disk("C:/dl/One Pace/Season 01/1x01 - Romance Dawn.mkv")
print(f"  measured {got / 1_000_000:.2f} MB from disk")
assert got == 397698454, got
assert downloads._size_on_disk("C:/nothing/here.mkv") == 0, "a missing file should measure zero"
_rb = SRC.index("def _rebuilt(")
rebuilt = SRC[_rb:SRC.index(chr(10) + "def ", _rb + 1)]
assert '"video_size": 0' not in rebuilt, "a rebuilt row still claims the file is empty"
assert "_size_on_disk(" in rebuilt, "the size is never measured"
print("  taken from the file rather than assumed to be zero  OK")

print()
print("=== rearranging the library waits for the transfers to stop ===")
# A running download writes to a .part nothing has indexed yet. Moving would
# leave it behind in the old folder; a rescan would adopt it half-written.
from lib import download_queue as _busy_q
for name in ("move_downloads", "rescan"):
    kodistub._WINDOW_PROPS.clear()
    kodistub.recorder.reset()
    _busy_q.acquire("1x01 something big")
    getattr(downloads, name)()
    said = [m for m, kind in kodistub.recorder.notifications]
    print(f"  {name:<16} while downloading -> {said}")
    assert any("Wait for the downloads" in m for m in said), (name, said)
kodistub._WINDOW_PROPS.clear()
print("  both refuse to run mid-transfer  OK")

print()
print("=== the folder a row opens is the one that holds all of it ===")
for label, paths, want in (
        ("two seasons", ["/d/One Pace/Season 01/a.mkv",
                         "/d/One Pace/Season 02/b.mkv"], "/d/One Pace"),
        ("one season",  ["/d/One Pace/Season 01/a.mkv",
                         "/d/One Pace/Season 01/b.mkv"], "/d/One Pace/Season 01"),
        ("one file",    ["/d/One Pace/Season 01/a.mkv"], "/d/One Pace/Season 01"),
        # Changing the download folder without running Move leaves a series
        # split across two roots. They share no folder, so open one that exists
        # rather than splicing the parts that happen to line up.
        ("two drives",  ["C:/a/One Pace/S1/x.mkv",
                         "D:/b/One Pace/S1/y.mkv"], "C:/a/One Pace/S1"),
        ("moved once",  ["C:/old/One Pace/S1/x.mkv",
                         "C:/new/One Pace/S1/y.mkv"], "C:/old/One Pace/S1"),
        # Most in Downloads, one in the profile: they share the home folder,
        # which is no use, and the first one walked is the wrong answer too.
        ("real split",  ["C:/Users/kodi/AppData/Roaming/Kodi/userdata/addon_data/"
                         "plugin.video.onepacepremium/downloads/One Pace/Season 01/new.mkv",
                         "C:/Users/kodi/Downloads/One Pace Premium/One Pace/Season 01/a.mkv",
                         "C:/Users/kodi/Downloads/One Pace Premium/One Pace/Season 01/b.mkv"],
                        "C:/Users/kodi/Downloads/One Pace Premium/One Pace/Season 01"),
        ("none",        [], "")):
    got = downloads._shared_folder(paths)
    print(f"  {label:<12} -> {got!r}")
    assert got == want, (label, got, want)
    assert not got or ":" in got or got.startswith("/"),         f"{label} produced a path that is not rooted anywhere: {got!r}"
    # Never above the series folder: a home folder is not an answer.
    assert not got or got in {f.rsplit("/", 1)[0] for f in paths if f} or any(
        f.startswith(got + "/") and f[len(got) + 1:].count("/") == 1 for f in paths if f),         f"{label} climbed above the library: {got!r}"

taken = []
downloads._remove = lambda paths: taken.extend(paths) or len(paths)
kodistub.Dialog.yesno = lambda self, *a, **k: True

for scope, expect in (
        ({"path": "/d/One Pace/Season 01/1x01 - Romance Dawn.mkv"}, 1),
        ({"series": "One Pace", "season": "1"}, 2),
        ({"series": "One Pace"}, 3),
        ({"series": "Muhn Pace"}, 1)):
    taken.clear()
    downloads.delete(scope)
    print(f"  {str(scope)[:44]:<46} -> {len(taken)} file(s)")
    assert len(taken) == expect, (scope, taken)
print("  one episode, one season, or a whole series  OK")

print()
print("=== a downloaded episode is the same episode everywhere ===")
kodistub.recorder.reset()
downloads.list_on_device({"series": "One Pace", "season": "1"})
_, row, _ = kodistub.recorder.directories[0]
assert row.properties.get("Downloaded") == "true", row.properties
menu = [c[0] for c in row.context]
assert any("Mark" in m for m in menu), menu
print(f"  downloads row: Downloaded property + {menu}")

listing = STREAMS[STREAMS.index("        label = _download_mark("):]
listing = listing[:listing.index("_set_episode_art")]
assert "on_disk" in listing, "the episode list never checks what is on disk"
assert 'setProperty("Downloaded", "true")' in listing, "skins get nothing to key off"
lists_src = (harness.ADDON / "lib" / "my_lists.py").read_text(encoding="utf-8")
assert "_download_mark(display_label" in lists_src, "In Progress and Next Episodes are unmarked"
print("  episode list, In Progress and Next Episodes all use the same mark  OK")

print()
print("=== the mark is one green arrow in front of the title ===")
store["download_marker"] = "true"
store["downloads_enabled"] = "true"
marked = downloads.mark("1x01. Romance Dawn", "RO_1", {"RO_1"})
print("  " + marked.encode("unicode_escape").decode())
assert marked.startswith("[COLOR FFA8E6A3][B]"), "a list renders the bold fine"
plainly = downloads.mark("1x01. Romance Dawn", "RO_1", {"RO_1"}, plain=True)
print("  " + plainly.encode("unicode_escape").decode())
assert "[B]" not in plainly, "a select dialog shows the closing tag as text"
assert plainly.startswith("[COLOR FFA8E6A3]"), plainly
assert "plain=True" in STREAMS, "the season picker would show the bold version"
assert marked.endswith("1x01. Romance Dawn"), "a list view clips the tail, not the head"
assert downloads.mark("x", "RO_9", {"RO_1"}) == "x", "an undownloaded row must stay plain"
store["download_marker"] = "false"
assert downloads.mark("x", "RO_1", {"RO_1"}) == "x", "the marker setting does nothing"
store["download_marker"] = "true"

print()
print("=== off until asked for ===")
store.pop("downloads_enabled", None)
assert downloads.enabled() is False, "a fresh install would rearrange the menu unasked"
store["downloads_enabled"] = "true"
assert downloads.enabled() is True, "turning it on should turn it on"
print("  a fresh install has it off, and only 'true' turns it on  OK")

print()
print("=== turning downloads off hides the whole feature ===")
store["downloads_enabled"] = "false"
assert downloads.downloaded_ids() == set(), "rows would still be marked"
assert downloads.mark("x", "RO_1", {"RO_1"}) == "x", "the mark would still show"
assert downloads.path_for("RO_1") == "", "the local copy would still be preferred"
root = (harness.ADDON / "lib" / "catalog_routes.py").read_text(encoding="utf-8")
assert "if _downloads_enabled():" in root, "the menu entry would stay"
menu = STREAMS[STREAMS.index("        if downloads_on:"):]
assert "Download" in menu[:200], "the Download item would stay on the episode row"
store["downloads_enabled"] = "true"
print("  menu entry, Download item, marks and preference all gone  OK")

print()
print("=== an episode on disk plays from disk, without asking a provider ===")
resume = STREAMS[STREAMS.index("def check_resume(params):"):]
resume = resume[:resume.index("_play_video(chosen)")]
assert "local_playback" in resume, "it would fetch streams for a file we already hold"
assert resume.index("local_playback") < resume.index("_choose_stream"), "asked first"
assert 'get_setting("prefer_downloads")' in SRC, "the preference cannot be turned off"
print("  local copy is checked before any stream request  OK")

print()
print("=== with the preference off, the copy is offered rather than ignored ===")
pickr = STREAMS[STREAMS.index("    choices = _preferred_streams(binge_groups, prefer)"):]
pickr = pickr[:pickr.index("    if downloadable_only:")]
assert "if held:" in pickr, "the download would be invisible in the picker"
assert "valid_streams.insert(offset, fields)" in pickr, "the cuts would not come first"
assert "[i + shift for i in choices]" in pickr, "the other picks would shift onto the wrong stream"

# Read once at the top now, before the gates, so a copy on disk is offered
# even when nothing remote can be reached. Downloading still never sees them:
# it would otherwise offer the file to itself.
opening = STREAMS[STREAMS.index("def _choose_stream("):]
opening = opening[:opening.index("    catalog_type = params[")]
assert "held = [] if downloadable_only else _held_copies(params)" in opening, opening
assert opening.index("held =") < opening.index("ensure_p2p_ready"), "gated before it is read"
assert "_local_only(held" in opening, "the gates would still refuse a file we hold"

downloads.read_index = lambda: {"files": {
    "/d/6x05 - Arlong Park.mkv": {"episode_id": "AR_5", "video_size": 763871543,
                                  "variant": "standard", "series_id": "pp"},
    "/d/6x05 - Arlong Park (Extended).mkv": {"episode_id": "AR_5", "video_size": 783660152,
                                             "variant": "extended", "series_id": "pp"},
}, "series": {}}
held = downloads.local_options("AR_5")
for label, fields in held:
    print("  " + label.encode("unicode_escape").decode())
assert len(held) == 2, "holding both cuts must offer both"
assert "Standard" in held[0][0] and "763.87 MB" in held[0][0], held[0][0]
assert "Extended" in held[1][0] and "783.66 MB" in held[1][0], held[1][0]
assert held[0][0].startswith("[COLOR FFA8E6A3][D]"), "the dialog would show the [/B]"
assert "[/B]" not in held[0][0], "the select dialog shows the closing tag"
assert downloads.local_options("NOPE") == [], "an undownloaded episode must offer nothing"
store["downloads_enabled"] = "false"
assert downloads.local_options("AR_5") == [], "the feature is off, so the picks must go"
store["downloads_enabled"] = "true"
print("  both cuts offered with their sizes, and gone when downloads are off  OK")

print()
print("=== holding both cuts, the version preference decides which plays ===")
store["prefer_downloads"] = "true"
for setting, want in (("2", "extended"), ("1", "standard"), ("", "standard")):
    store["preferred_version"] = setting
    chosen = downloads.local_playback("AR_5")
    got = "extended" if "Extended" in chosen["video_url"] else "standard"
    print(f"  preferred_version={setting or '(unset)'}  ->  {got}")
    assert got == want, (setting, chosen)
store["preferred_version"] = ""
print("  the same setting the stream picker already uses  OK")

print()
print("=== standard leads, whatever order the index happens to be in ===")
downloads.read_index = lambda: {"files": {
    "/d/x/6x05 - Arlong Park (Extended).mkv": {
        "series_name": "One Pace", "season": "6", "episode": "5", "series_id": "pp",
        "episode_title": "Arlong Park", "episode_id": "AR_5", "variant": "extended"},
    "/d/x/6x05 - Arlong Park.mkv": {
        "series_name": "One Pace", "season": "6", "episode": "5", "series_id": "pp",
        "episode_title": "Arlong Park", "episode_id": "AR_5", "variant": "standard"},
    "/d/x/6x06 - Next.mkv": {
        "series_name": "One Pace", "season": "6", "episode": "6", "series_id": "pp",
        "episode_title": "Next", "episode_id": "AR_6", "variant": "standard"},
}, "series": {"One Pace": {"name": "One Pace"}}}
kodistub.recorder.reset()
downloads.list_on_device({"series": "One Pace", "season": "6"})
rows = [i.label for _, i, _ in kodistub.recorder.directories]
for r in rows:
    print(f"  {r}")
assert rows == ["6x05. Arlong Park", "6x05. Arlong Park  (Extended)", "6x06. Next"], rows
assert [l.split("|")[1].strip() for l, _ in downloads.local_options("AR_5")] ==     ["Standard", "Extended"], "extended sorts before standard alphabetically"
print("  both cuts sit together, standard above  OK")

play = SRC[SRC.index("def play_url("):SRC.index("def downloaded_ids(")]
assert '"video_url": path' in play, "the file would play outside the add-on"

# play_video builds its plot from these; with neither it never calls setPlot
# and the info panel reads "Not available".
fields = downloads._play_fields("C:/dl/x.mkv", {
    "series_id": "pp", "episode_id": "AR_5", "season": "6", "episode": "5",
    "variant": "extended", "series_name": "One Pace", "episode_title": "Arlong Park",
    "video_size": 783660152, "video": {"overview": "Nami goes home."}})
print(f"  stream_name : {fields['stream_name']}")
print(f"  episode_plot: {fields['episode_plot']}")
assert fields["episode_plot"] == "Nami goes home.", fields
assert fields["stream_name"] == "Downloaded  |  Extended  |  783.66 MB", fields

# Resolution, chapters, runtime, bitrate and the source hash are composed by
# the provider and cannot be rebuilt offline, so they are kept at download.
DESC = ("Romance Dawn 01 | 1080p" + chr(10) + "Ch. [1] | Dur: 17:57" + chr(10)
        + "Size: 397.70 MB" + chr(10) + "[One Pace] [E5F09F49]")
kept = downloads._play_fields("C:/dl/x.mkv", {
    "episode_id": "RO_1", "variant": "standard", "video_size": 397698454,
    "stream_desc": DESC, "video": {"overview": "Luffy sets out."}})
print("  the player shows:")
print("    [B]" + kept["stream_name"] + "[/B]")
for _line in kept["stream_desc"].split(chr(10)):
    print("    " + _line)
print("    " + kept["episode_plot"])
assert kept["stream_desc"] == DESC, kept
assert '"stream_desc": params.get("stream_desc"' in SRC, "the description is never stored"
assert "stream_desc" not in downloads._play_fields("C:/dl/x.mkv", {"episode_id": "X"}),     "an older download with none stored would send a blank line"
plot_src = STREAMS if False else (harness.ADDON / "lib" / "playback.py").read_text(encoding="utf-8")
assert 'params.get("episode_plot"' in plot_src, "playback stopped reading the plot"
bare = downloads._play_fields("C:/dl/x.mkv", {"episode_id": "X"})
assert "episode_plot" not in bare, "an empty plot would blank the panel instead"
assert "sub_id" not in play.split('"""')[2], "an offline fetch would stall playback"
print("  playing a download runs through play_video, so watched state follows  OK")

print()
print("=== Kodi keeps Play above our Delete ===")
assert "replaceItems=True" not in SRC, "replacing the menu buries Play under Delete"
print("  the Delete item is appended, not a replacement  OK")

print()
print("=== finishing a download redraws the list ===")
dl2 = SRC[SRC.index("def download("):SRC.index("def delete(")]
assert "refresh_container()" in dl2, "the list stays stale until you leave and return"
print("  refresh_container runs once the file is saved  OK")

print()
print("=== the route is reachable and lazy ===")
from lib import router
for action in ("list_downloads", "delete_download", "download_episode"):
    target = router._ACTIONS[action]
    router._resolve(target)
    print(f"  {action:16} -> {target}")

root = (harness.ADDON / "lib" / "catalog_routes.py").read_text(encoding="utf-8")
assert "downloads.png" in root and "list_downloads" in root, "not on the root menu"
media = harness.ADDON / "resources" / "skins" / "Default" / "media" / "downloads.png"
assert media.exists(), "the menu icon is missing"
print("  on the root menu, with its icon present  OK")

print()
print("=== every notification decides about its own sound ===")
import re
q = chr(34)
silent, loud, unset = [], [], []
for f in sorted((harness.ADDON / "lib").glob("*.py")):
    src = f.read_text(encoding="utf-8")
    for m in re.finditer(r"\.notification\(", src):
        depth, i = 0, m.end() - 1
        while i < len(src):
            if src[i] == "(":
                depth += 1
            elif src[i] == ")":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        call = " ".join(src[m.end():i].split())
        label = f"{f.name}: " + (call.split(q)[3] if call.count(q) > 3 else call)[:44]
        if call.rstrip(",").endswith("True"):
            loud.append(label)
        elif call.rstrip(",").endswith("False"):
            silent.append(label)
        else:
            unset.append(label)

print("  with sound:")
for x in loud:
    print(f"    {x}")
print("  silent:")
for x in silent:
    print(f"    {x}")
assert not unset, f"the sound flag defaults to on, so it must be explicit: {unset}"


print()
print("=== a season goes one episode at a time, and stops when refused ===")
from lib import episode_routes as er

META = {"name": "One Pace",
        "seasons": [{"season": 6, "name": "Arlong Park", "poster": "s6.jpg"}],
        "videos": [{"id": f"AR_{n}", "season": 6, "episode": n, "name": f"Arlong Park {n:02d}"}
                   for n in range(1, 5)]}
picks = er._season_episodes(META, "pp_onepacee", "series", 6)
print(f"  the season offers: {[p[1] for p in picks]}")
assert [p[0] for p in picks] == ["AR_1", "AR_2", "AR_3", "AR_4"], picks
assert all(p[2]["video_id"] == p[0] for p in picks), "a pick must carry its own episode"

er._fetch_provider_meta = lambda ct, vid: META
er.ensure_configured = lambda: True
_real_downloaded_ids = downloads.downloaded_ids
downloads.downloaded_ids = lambda: {"AR_1"}
# The picker now asks whether a held file is still there; here it is.
_real_still_held = downloads.still_held
downloads.still_held = lambda ids: {"AR_1"}
downloads.enabled = lambda: True

asked = {}
kodistub.Dialog.multiselect = lambda self, heading, items, preselect=None: (
    asked.update(heading=heading, items=items, preselect=preselect) or [0, 1, 2, 3])

up_front = []
kodistub.Dialog.select = lambda self, heading, items, **k: (
    up_front.append((heading, list(items))) or 0)

attempts, verdicts = [], {}


def _fake_download(stream, meta=None, ticket=None, progress=None):
    attempts.append(stream["video_id"])
    # The run lends its own bar rather than Kodi swapping between two.
    assert progress is not None, "a season put up a second background bar"
    return verdicts.get(stream["video_id"], downloads.OK)


asked_quiet = []
# episode id -> what that episode could offer, before any preference
OFFERS = {}
DEFAULT_OFFER = [("rd", "standard"), ("rd", "extended")]


def _fake_choose(p, downloadable_only=False, quiet=False, prefer=None, survey=False):
    if survey:
        return OFFERS.get(p["video_id"], DEFAULT_OFFER)
    asked_quiet.append(quiet)
    if p["video_id"] == "AR_3":
        return None
    return dict(p, video_url="https://x/y.mkv", service="rd", variant="extended")


er._choose_stream = _fake_choose
import lib.downloads as _dl
_real_download = _dl.download
_dl.download = _fake_download

kodistub.recorder.reset()
er.download_season({"catalog_type": "series", "video_id": "pp_onepacee", "season": "6"})
print(f"  dialog: {asked['heading']!r}, preselected {asked['preselect']} of {len(asked['items'])}")
assert asked["heading"] == "Download Season 6", asked["heading"]
assert asked["preselect"] == [1, 2, 3], "the one already on disk should start unticked"
print(f"  attempted: {attempts}")
assert attempts == ["AR_1", "AR_2", "AR_4"], "AR_3 has no stream, so it is skipped not retried"
# Asked once, up front, then never during the run.
print(f"  quiet on each call: {asked_quiet}")
assert all(asked_quiet), "a picker mid-run is a picker per episode"

# The picker heading, and the questions it leads to, name the season the same
# way the row the viewer pressed does. Season 6 of One Pace is Arlong Park.
_keep = (list(attempts), list(asked_quiet))
store["season_labels"] = "1"
kodistub.recorder.reset()
er.download_season({"catalog_type": "series", "video_id": "pp_onepacee",
                    "season": "6"})
print(f"  arc mode dialog: {asked['heading']!r}")
assert asked["heading"] == "Download Arlong Park", asked["heading"]
store["season_labels"] = "2"
kodistub.recorder.reset()
er.download_season({"catalog_type": "series", "video_id": "pp_onepacee",
                    "season": "6"})
print(f"  both mode dialog: {asked['heading']!r}")
assert asked["heading"] == "Download S6 · Arlong Park", asked["heading"]
store["season_labels"] = "0"
attempts[:], asked_quiet[:] = _keep
kodistub.recorder.reset()

# A sixty-episode arc must not fire sixty listing requests to answer a question.
surveyed = []
_plain_choose = _fake_choose


def _counting_choose(p, downloadable_only=False, quiet=False, prefer=None, survey=False):
    if survey:
        surveyed.append(p["video_id"])
    return _plain_choose(p, downloadable_only, quiet, prefer, survey)


er._choose_stream = _counting_choose
store["preferred_service"] = ""
store["download_cut"] = "0"
up_front.clear()
surveyed.clear()
er.download_season({"catalog_type": "series", "video_id": "pp_onepacee", "season": "6"})
print(f"  episodes surveyed for 4 picked: {surveyed}")
assert len(surveyed) <= 1, "one listing request per episode is a burst nobody asked for"
for heading, options in up_front:
    print(f"  asked: {heading!r} -> {options}")
assert [h for h, _ in up_front] == ["Season 6 — which cut?"],     "one service means nothing to choose between, so it should not ask"
assert up_front[0][1] == ["Standard", "Extended (if available)"], up_front[0]

# Two hosts on the account, so that one is worth asking about.
OFFERS["AR_1"] = [("rd", "standard"), ("pm", "standard"), ("pm", "extended")]
up_front.clear()
surveyed.clear()
er.download_season({"catalog_type": "series", "video_id": "pp_onepacee", "season": "6"})
print(f"  two hosts: surveyed {surveyed}, asked {[h for h, _ in up_front]}")
assert len(surveyed) <= 1, "still only one sample"
assert up_front[0][0] == "Season 6 — which service?", up_front
assert up_front[0][1] == ["Real-Debrid", "Premiumize"], "settings order, not alphabetical"
OFFERS.clear()

# Preferred Version governs downloads too: one setting, no second one to
# contradict it.
for value, expected, asks in (("1", "standard", 0), ("2", "extended", 0), ("0", "", 1)):
    store["preferred_version"] = value
    store["preferred_service"] = "realdebrid"
    up_front.clear()
    prefer = er._season_preference([picks[0][2]], "Season 6")
    print(f"  preferred_version={value} -> asked {len(up_front)}, prefer={prefer}")
    assert len(up_front) == asks, (value, up_front)
    if asks:
        assert up_front[0][1] == ["Standard", "Extended (if available)"]
assert "download_cut" not in STREAMS, "a second cut setting would drift from this one"
settings_xml = (harness.ADDON / "resources" / "settings.xml").read_text(encoding="utf-8")
assert "download_cut" not in settings_xml, "the removed setting is still on the screen"
store["preferred_version"] = "0"
store["preferred_service"] = ""
er._choose_stream = _plain_choose
store["download_cut"] = "0"
store["preferred_service"] = ""
er._choose_stream = _plain_choose

attempts.clear()
verdicts["AR_2"] = downloads.BLOCKED
kodistub.recorder.reset()
er.download_season({"catalog_type": "series", "video_id": "pp_onepacee", "season": "6"})
print(f"  after a refusal: {attempts}")
assert attempts == ["AR_1", "AR_2"], "the queue carried on past a provider refusal"
assert not kodistub.recorder.notifications, "a summary after a refusal buries the real message"

attempts.clear()
verdicts.clear()
kodistub.Dialog.multiselect = lambda self, h, i, preselect=None: []
er.download_season({"catalog_type": "series", "video_id": "pp_onepacee", "season": "6"})
assert attempts == [], "picking nothing should download nothing"
print("  one at a time, skips what it cannot fetch, stops dead on a refusal  OK")

quiet = STREAMS[STREAMS.index("def _choose_stream("):STREAMS.index("def check_resume(")]
assert "len(choices) == 1 or quiet" in quiet, "a season would ask which stream, per episode"
assert "if not quiet:" in quiet, "a season would pop an error for every episode with no stream"
print("  the picker and its errors stay quiet inside a season  OK")

print()
print("=== the last summary outlives its notification ===")
kept = {}


class _Report:
    def __init__(self, path, mode="r"):
        self.path = path

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def write(self, text):
        kept["text"] = text
        return True

    def read(self):
        return kept.get("text", "")


downloads.xbmcvfs.File = _Report
downloads.xbmcvfs.mkdirs = lambda p: True
downloads.xbmcvfs.exists = lambda p: "text" in kept
downloads.write_report("One Pace - Season 6",
                       ["Downloaded 6 of 8 picked", "2 had no stream", "Cut used: extended"])
for _line in kept["text"].split(chr(10)):
    print(f"  {_line}")
assert kept["text"].startswith("[B]One Pace - Season 6[/B]"), kept["text"]
assert "[COLOR FF888899]" in kept["text"], "no date, so two runs look the same"
assert kept["text"].count(chr(8226)) == 3, "the bullets the changelog window expects"

downloads.write_report("One Pace - Season 7", ["Downloaded 1 of 1 picked"])
assert kept["text"].index("Season 7") < kept["text"].index("Season 6"), "newest should lead"

for n in range(80):
    downloads.write_report(f"Run {n}", ["one line"])
blocks = [b for b in kept["text"].split(chr(10) * 3) if b.strip()]
print(f"  after 82 runs the file holds {len(blocks)} of them, newest first:")
print(f"    {blocks[0].splitlines()[0][:52]}")
print(f"    {blocks[-1].splitlines()[0][:52]}")
assert len(blocks) == downloads._REPORT_KEEP, blocks
assert "Run 79" in blocks[0] and "Run 30" in blocks[-1], "the wrong end was trimmed"
print(f"  the last {downloads._REPORT_KEEP} kept, older ones dropped  OK")

# A count is not a size: one import summary runs to forty lines where a
# download is one, so a run of them has to stop on bytes as well.
downloads._write_index = lambda data: None
kept["text"] = ""
for n in range(60):
    downloads.write_report(f"Import {n}", [
        f"  [One Pace][823-{i}] Whole Cake Island {i:02d} [720p][EDB72EE5].mp4"
        for i in range(40)])
blocks = [b for b in kept["text"].split(chr(10) * 3) if b.strip()]
size = len(kept["text"].encode("utf-8"))
print(f"  60 big summaries -> {len(blocks)} kept, {size / 1024:.0f} KB")
assert len(blocks) < downloads._REPORT_KEEP, "the size cap never bit"
assert size <= downloads._REPORT_BYTES, size
assert "Import 59" in blocks[0], "the newest must always survive"

single = SRC[SRC.index("def download("):SRC.index("def _prune(")]
assert 'if not params.get("in_season")' in single, "a season would write a summary per episode"
assert "write_report(name," in single, "a single download would leave no record"
assert 'in_season=True' in STREAMS, "the season never marks its downloads as part of a run"
print("  single downloads are recorded too, a season only once  OK")

print()
print("=== a download that failed on its own leaves a summary too ===")
# A failed row lives in a window property, so it goes with the Kodi session.
# Without this there was nothing left to look at afterwards at all.
kept["text"] = ""
_quiet = downloads._notify_error
downloads._notify_error = lambda *a, **k: None
_alone = {"service": "rd", "series_name": "One Pace", "episode_id": "DI_8"}
assert downloads._gave_up(_alone, "6x05 - Arlong Park.mkv",
                          "Could not put the file in place") == downloads.FAILED
for _line in kept["text"].split(chr(10)):
    print(f"  {_line}")
assert "Could not put the file in place" in kept["text"], kept["text"]
assert "Service: Real-Debrid" in kept["text"], "the summary should name it in full"
assert "[RD]" not in kept["text"], "the short tag belongs in the queue, not here"

kept["text"] = ""
downloads._gave_up(dict(_alone, in_season=True), "6x06.mkv", "The connection dropped")
assert kept["text"] == "", "a season would write a block for every casualty"
print("  and inside a season only the run's own summary is written  OK")

# No service on the stream at all: no line, rather than an empty one.
assert downloads._service_line({}) == [], downloads._service_line({})
assert downloads._service_line({"service": "p2p"}) == ["Service: Torrent"]
downloads._notify_error = _quiet

report_src = SRC[SRC.index("def show_report("):SRC.index("def _remove(")]
assert "show_text" in report_src, "a plain dialog would not match What's New"
assert "Nothing has been downloaded yet" in report_src, "an empty file would open a blank window"
# Opening the window by hand here meant its donate button did nothing.
changelog_src = (harness.ADDON / "lib" / "changelog.py").read_text(encoding="utf-8")
shared = changelog_src[changelog_src.index("def show_text("):
                       changelog_src.index("def show_changelog(")]
assert "dialog.donate" in shared and "show_donate()" in shared,     "the donate button in What's New would do nothing"
assert 'asking=False' in report_src and 'heading="Last Download Summary"' in report_src,     "a download receipt would be headed What's New and ask for money"
_xml_src = (harness.ADDON / "resources" / "skins" / "Default" / "1080i"
            / "changelog.xml").read_text(encoding="utf-8")
assert "Window.Property(pp.heading)" in _xml_src, "the heading is still hardcoded"
assert "String.IsEmpty(Window.Property(pp.asking))" in _xml_src,     "the donate button shows on every window that borrows this one"
assert "show_text(" in changelog_src[changelog_src.index("def show_changelog("):],     "What's New and the report should open the same way"
summary = STREAMS[STREAMS.index('parts = [f"downloaded {done}"]'):]
summary = summary[:summary.index("write_report(")]
assert "Cut used" in summary, "the season summary never records which cut it took"
assert "Service: " in summary, "nor which service it pulled from"

# A drive pulled out or a connection gone fails every remaining episode, one
# timeout and one message at a time. Three in a row is not a blip.
season_run = STREAMS[STREAMS.index("def download_season("):]
assert "_GIVE_UP_AFTER" in season_run, "a broken run works through the whole season"
assert "in_a_row = 0" in season_run, "the counter never resets, so scattered failures stop the run"
print("  a run that keeps failing gives up instead of grinding on  OK")
print("  shown in the same window as What's New  OK")

print()
print("=== a file deleted elsewhere loses its mark, without a full sweep ===")
_big = {"files": {}, "series": {}}
for _i in range(200):
    _big["files"][f"C:/dl/One Pace/Season 01/{_i}.mkv"] = {
        "series_id": "pp", "series_name": "One Pace",
        "episode_id": f"EP_{_i}", "season": "1", "episode": str(_i),
    }
_there = {f"C:/dl/One Pace/Season 01/{_i}.mkv" for _i in range(200)}
_there.add("C:/dl/One Pace/Season 01/")          # the drive is plugged in
_there.discard("C:/dl/One Pace/Season 01/7.mkv")  # this one was deleted

downloads.still_held = _real_still_held      # the genuine article again
_looked = []
_keep3 = (downloads.read_index, downloads.xbmcvfs.exists, downloads.enabled)
downloads.read_index = lambda: _big
downloads.enabled = lambda: True
downloads.xbmcvfs.exists = lambda p: _looked.append(p) or (p in _there)

_kept = downloads.still_held([f"EP_{n}" for n in (5, 6, 7)])
print(f"  asked about 3 of 200 -> kept {sorted(_kept)}, {len(_looked)} lookup(s)")
assert _kept == {"EP_5", "EP_6"}, _kept
# The whole point of doing it this way: a season must not cost a lookup for
# every download ever made.
assert len(_looked) <= 5, f"it went through the whole library: {len(_looked)}"

# A drive that is not plugged in has lost nothing, so the mark stays.
_there.discard("C:/dl/One Pace/Season 01/")
_looked.clear()
_kept = downloads.still_held(["EP_7"])
print(f"  the same file, drive unplugged -> {sorted(_kept)}")
assert _kept == {"EP_7"}, "an unplugged drive must not erase anything"
_there.add("C:/dl/One Pace/Season 01/")

# Nothing is claimed for episodes we never held, or when downloads are off.
assert downloads.still_held(["never_held"]) == set()
assert downloads.still_held([]) == set()
assert downloads.still_held([None, ""]) == set()
downloads.enabled = lambda: False
assert downloads.still_held(["EP_5"]) == set(), "downloads are switched off"
downloads.enabled = lambda: True

# Nothing missing means no folder checks at all.
_looked.clear()
assert downloads.still_held(["EP_5", "EP_6"]) == {"EP_5", "EP_6"}
print(f"  nothing missing -> {len(_looked)} lookup(s) for 2 rows")
assert len(_looked) == 2, _looked

(downloads.read_index, downloads.xbmcvfs.exists, downloads.enabled) = _keep3
print("  only the rows being drawn, and an absent drive is not a deletion  OK")

_src3 = (harness.ADDON / "lib" / "episode_routes.py").read_text(encoding="utf-8")
assert "still_held(video.get(\"id\") for video in season_videos)" in _src3,     "the episode list does not narrow the check to the rows it draws"
assert "_sweep(" not in _src3, "the episode list must not sweep the whole index"
print("  the episode list asks only about its own rows  OK")

print()
print("=== one read of the index gives the same three answers as three did ===")
downloads.downloaded_ids = _real_downloaded_ids
_mix = {"files": {
    "C:/dl/a.mkv": {"episode_id": "A", "series_id": "pp"},
    "C:/dl/b.mkv": {"episode_id": "B", "series_id": "pp", "outdated": True},
    "C:/dl/c.mkv": {"episode_id": "C", "series_id": "pp", "imported": True},
    "C:/dl/d.mkv": {"episode_id": "D", "series_id": "pp", "imported": True},
    "C:/dl/d2.mkv": {"episode_id": "D", "series_id": "pp"},
    "C:/dl/e.mkv": {"series_id": "pp"},
}, "series": {}}
_keep4 = (downloads.read_index, downloads.enabled, downloads.xbmcvfs.exists)
downloads.read_index = lambda: _mix
downloads.enabled = lambda: True
downloads.xbmcvfs.exists = lambda p: True

_on, _stale, _mine = downloads.held_marks()
print(f"  on disk {sorted(_on)}, outdated {sorted(_stale)}, theirs {sorted(_mine)}")
assert _on == downloads.downloaded_ids(), (_on, downloads.downloaded_ids())
assert _stale == downloads.outdated_ids(), (_stale, downloads.outdated_ids())
assert _mine == downloads.imported_ids(), (_mine, downloads.imported_ids())
# D is held both ways, so it counts as ours: that is the copy Delete removes.
assert "D" in _on and "D" not in _mine, (_on, _mine)
assert downloads.held_marks(["A"])[0] == {"A"}, "narrowing should drop the rest"

downloads.enabled = lambda: False
assert downloads.held_marks() == (set(), set(), set()), "downloads are off"
(downloads.read_index, downloads.enabled, downloads.xbmcvfs.exists) = _keep4
print("  the same answers, in one pass  OK")

print()
print("=== the bar is told a few times a second, not once a chunk ===")


class _Many:
    """Two hundred chunks, handed over as fast as the loop will take them."""

    url, headers = "https://srv/big.mkv", {"Content-Length": "200"}

    def raise_for_status(self):
        pass

    def iter_content(self, chunk_size=0):
        for _ in range(200):
            yield b"x"


_told = []


class _Bar:
    """Stands in for the background bar, and counts what it is told."""

    def create(self, *a, **k):
        pass

    def update(self, *a, **k):
        _told.append(a)

    def close(self):
        pass


kodistub._WINDOW_PROPS.clear()
downloads.download = _real_download          # the genuine transfer again
_thrown, _saved = [], []
downloads.read_index = lambda: {"files": {}, "series": {}}
downloads.folder = lambda: "C:/dl/"
downloads.xbmcvfs.File = lambda p, mode="r": _Handle()
downloads.xbmcvfs.exists = lambda p: False
downloads.xbmcvfs.mkdirs = lambda p: True
downloads.xbmcvfs.delete = lambda p: _thrown.append(p) or True
downloads._write_index = lambda data: _saved.append(data)
_real_bar = downloads.xbmcgui.DialogProgressBG
downloads.xbmcgui.DialogProgressBG = _Bar
downloads.session = lambda: type("S", (), {"get": lambda s, *a, **k: _Many()})()
_outcome = downloads.download({
    "video_url": "https://srv/play/k/h/1/realdebrid/DI_8", "episode_id": "DI_8",
    "series_name": "One Pace", "episode_title": "T", "season": "1",
    "episode": "8", "filename": "y.mkv", "video_size": 200})
print(f"  200 chunks -> {len(_told)} update(s), outcome {_outcome}")
assert _outcome == downloads.OK, _outcome
# Every chunk used to reach into Kodi's dialogs from this thread.
assert len(_told) <= 5, f"the bar is still told every chunk: {len(_told)}"
assert _told and _told[-1][0] == 100, f"the bar should end full: {_told[-1:]}"
downloads.xbmcgui.DialogProgressBG = _real_bar
print("  a couple of updates where there used to be two hundred  OK")

print()
print("=== no progress bar can be left on the screen ===")
# Only restarting Kodi clears one, so every bar closes however we leave.
import ast as _ast

_MAKERS = ("DialogProgressBG", "DialogProgress", "SharedBar")
for _name in ("downloads.py", "episode_routes.py", "import_folder.py"):
    _tree = _ast.parse((harness.ADDON / "lib" / _name).read_text(encoding="utf-8"))
    # SharedBar opens and drops Kodi's bar as it changes hands; whoever
    # built the SharedBar is the one that has to close it, and that is the
    # function the scan below holds to account.
    _owned = {n for c in _ast.walk(_tree) if isinstance(c, _ast.ClassDef)
              and c.name == "SharedBar"
              for n in _ast.walk(c) if isinstance(n, _ast.FunctionDef)}
    for _fn in [n for n in _ast.walk(_tree)
                if isinstance(n, _ast.FunctionDef) and n not in _owned]:
        if not [n for n in _ast.walk(_fn) if isinstance(n, _ast.Call)
                and (getattr(n.func, "attr", "") in _MAKERS
                     or getattr(n.func, "id", "") in _MAKERS)]:
            continue
        _safe = [n for t in _ast.walk(_fn) if isinstance(t, _ast.Try)
                 for s in t.finalbody for n in _ast.walk(s)
                 if isinstance(n, _ast.Call) and getattr(n.func, "attr", "") == "close"]
        print(f"  {_name}:{_fn.name}() closes in a finally: {bool(_safe)}")
        assert _safe, f"{_name}:{_fn.name}() can leave its bar on the screen"
assert "def close(self)" in SRC and "self.bar.close()" in SRC,     "SharedBar never lets go of Kodi's own bar"

print()
print("=== what the dialog says while it runs ===")
print(f"  {downloads._progress_line(432013312, 1431655765, 8_600_000)}")
assert downloads._progress_line(432013312, 1431655765, 8_600_000) == (
    "412 MB of 1.3 GB  ·  8.2 MB/s  ·  2 min left")
# No total to go by, and nothing arriving yet: say what is true, not nothing.
assert downloads._progress_line(1_048_576, 0, 0) == "1 MB"
print(f"  {downloads._progress_line(1_048_576, 0, 0)}")
# A thin swarm reads as 0.0 MB/s, which looks like a fault rather than slow.
slow = downloads._progress_line(1_048_576, 10_485_760, 320_000)
print(f"  {slow}")
assert "312 KB/s" in slow, slow
for seconds, want in ((45, "45 s left"), (200, "3 min left"), (7200, "2 h left")):
    assert downloads._left(seconds) == want, (seconds, downloads._left(seconds))

print()
print("=== a failure is said in words, not in exception text ===")


class ReadTimeout(Exception):
    pass


class ConnectionError(Exception):
    pass


for exc, want in ((ReadTimeout("read timed out"), "Nothing came through"),
                  (ConnectionError("broken pipe"), "The connection dropped")):
    said = downloads._why(exc)
    print(f"  {type(exc).__name__:<16} -> {said}")
    assert want in said, said
    assert "timed out" not in said or "Nothing" in said
    assert downloads._resumable(exc), "both of these are worth another ask"
assert not downloads._resumable(ValueError("nonsense")), (
    "a bug of ours is not something to retry")
assert downloads._range_start("bytes 400-999/1000") == 400
assert downloads._range_start("") == -1

print()
print("=== a transfer that goes quiet asks for the rest, and keeps the part ===")


class _Part:
    """One answer: the first dies mid-file, a Range ask serves the rest."""

    def __init__(self, server, start):
        self.server, self.start = server, start
        self.url = "https://srv/real.mkv"
        self.headers = {"Content-Length": str(server.total - start)}
        self.status_code = 200
        if start:
            self.status_code = 206 if server.ranges else 200
            self.headers["Content-Range"] = (
                f"bytes {start}-{server.total - 1}/{server.total}")

    def raise_for_status(self):
        pass

    def close(self):
        pass

    def iter_content(self, chunk_size=0):
        if self.start == 0:
            yield b"x" * self.server.die_at
            raise ReadTimeout("nothing came through")
        yield b"x" * (self.server.total - self.start)


class _Server:
    total, die_at, ranges = 1000, 400, True

    def __init__(self):
        self.asked = []

    def get(self, url, stream=False, timeout=None, headers=None, **kwargs):
        asked = (headers or {}).get("Range", "")
        self.asked.append((asked, timeout))
        return _Part(self, downloads._range_start(asked.replace("=", " ") + "-")
                     if asked else 0)


_wrote = []


class _Counting(_Handle):
    def write(self, blob):
        _wrote.append(len(blob))
        return True


def _run(ranges=True, deferred=False):
    _wrote.clear()
    server = _Server()
    server.ranges = ranges
    downloads.read_index = lambda: {"files": {}, "series": {}}
    downloads._write_index = lambda data: None
    downloads.folder = lambda: "C:/dl/"
    downloads.xbmcvfs.File = lambda p, mode="r": _Counting()
    downloads.xbmcvfs.exists = lambda p: False
    downloads.xbmcvfs.delete = lambda p: True
    downloads.xbmcvfs.mkdirs = lambda p: True
    downloads.xbmcvfs.rename = lambda a, b: True
    downloads.session = lambda: server
    kodistub.recorder.reset()
    fields = {"video_url": "https://srv/real.mkv", "episode_id": "DI_4",
              "series_name": "One Pace", "episode_title": "T", "season": "1",
              "episode": "4", "filename": "x.mkv", "video_size": server.total}
    return downloads.download(fields), server


status, server = _run()
# The index and the sidecars write through the same stub, so only the first
# two writes are the video: what arrived before the stall, and the rest.
print(f"  -> {status}, wrote {_wrote[:2]} of {server.total} bytes, asks: "
      f"{[a for a, _ in server.asked]}")
assert status == downloads.OK, "a stall used to throw the whole file away"
assert _wrote[:2] == [400, 600], "the rest of the file never arrived"
assert server.asked[1][0] == "bytes=400-", server.asked
# The engine is given longer than a debrid link, because it is slower by
# nature and gives up on a stalled piece after two minutes itself.
assert server.asked[0][1] == (10, downloads._READ_TIMEOUT), server.asked[0]

status, server = _run(ranges=False)
said = [m for m, _ in kodistub.recorder.notifications]
print(f"  no Range support -> {status}, {said}")
assert status == downloads.FAILED, "stitching a file the server reopened at 0"
assert any("Nothing came through" in m for m in said), said

print()
print("=== a torrent download hands the torrent back however it ends ===")
_real = (downloads.p2p.is_deferred, downloads.p2p.info_hash_of,
         downloads.p2p.resolve, downloads.p2p.release)
let_go = []
downloads.p2p.is_deferred = lambda url: True
downloads.p2p.info_hash_of = lambda url: "abc123"
downloads.p2p.resolve = lambda url, **k: None
downloads.p2p.release = lambda h: let_go.append(h)
try:
    status, _ = _run()
    print(f"  the torrent would not start -> {status}, let go of {let_go}")
    assert status == downloads.FAILED
    assert let_go == ["abc123"], (
        "a torrent nobody will read holds one of the engine's slots")
finally:
    (downloads.p2p.is_deferred, downloads.p2p.info_hash_of,
     downloads.p2p.resolve, downloads.p2p.release) = _real

print()
print("=== a real failure leaves a row that can be pressed again ===")
_q.forget_failure()


class _Dies:
    """A connection that drops after one chunk."""

    url, headers = "https://srv/real.mkv", {"Content-Length": "10"}

    def raise_for_status(self):
        pass

    def iter_content(self, chunk_size=0):
        yield b"x"
        raise ConnectionError("the other end went away")


_asked = []
downloads.read_index = lambda: {"files": {}, "series": {}}
downloads.folder = lambda: "C:/dl/"
downloads.xbmcvfs.File = lambda p, mode="r": _Handle()
downloads.xbmcvfs.exists = lambda p: False
downloads.xbmcvfs.mkdirs = lambda p: True
downloads.xbmcvfs.delete = lambda p: True
downloads.session = lambda: type("S", (), {"get": lambda s, *a, **k: _Dies()})()
_rest = downloads._rest_of
downloads._rest_of = lambda *a, **k: _asked.append(a) or None
outcome = downloads.download({
    "video_url": "https://srv/play/k/h/1/realdebrid/DI_9", "episode_id": "DI_9",
    "series_id": "pp_onepacee", "series_name": "One Pace", "episode_title": "T",
    "season": "6", "episode": "5", "filename": "x.mkv", "video_size": 10,
    "in_season": True})
downloads._rest_of = _rest
rows = _q.snapshot()
print(f"  outcome: {outcome}, rows: {[(r['name'], r['status']) for r in rows]}")
assert outcome == downloads.FAILED, outcome
assert len(rows) == 1 and rows[0]["kind"] == "failed", rows
assert rows[0]["name"] == "6x05 - T.mkv", rows[0]
assert rows[0]["detail"] == "The connection dropped", rows[0]
assert not _q.busy(), "a failure must not look like a transfer still going"

again = _q.retry_for(rows[0]["ticket"])
print(f"  pressed again: season {again.get('season')}, in_season {'in_season' in again}")
assert again["episode_id"] == "DI_9" and again["series_id"] == "pp_onepacee"
assert "in_season" not in again,     "retried on its own, it would skip its own summary and the replace prompt"
_q.forget_failure()
kodistub._WINDOW_PROPS.clear()

print()
print("=== two finishing at the same instant both reach the list ===")
import contextlib
import json as _json
import os
import threading
import time
import xbmc

S = store
_REAL_TURN = _q.index_turn
_NO_TURN = contextlib.contextmanager(lambda: iter([None]))
# The stub returns at once, and the settle the turn is built on is a real
# wait in Kodi. Without it there is nothing to separate two claims.
_real_abort = xbmc.Monitor.waitForAbort
xbmc.Monitor.waitForAbort = lambda self, secs=0: (time.sleep(secs), False)[1]
_INDEX_FILE, _GATE = {}, [None]


def _two_at_once(serialised):
    """Both transfers reach _remember together, which is the case it is for."""
    _INDEX_FILE.clear()
    _INDEX_FILE.update({"files": {}, "series": {}})
    kodistub._WINDOW_PROPS.clear()
    S["download_lanes"] = "2"
    _q.index_turn = _REAL_TURN if serialised else _NO_TURN
    _GATE[0] = threading.Barrier(2)

    def read_index():
        try:
            _GATE[0].wait(timeout=5)
        except threading.BrokenBarrierError:
            pass
        time.sleep(0.03)
        return _json.loads(_json.dumps(_INDEX_FILE))

    def write_index(data):
        time.sleep(0.03)
        _INDEX_FILE.clear()
        _INDEX_FILE.update(data)

    downloads.read_index, downloads._write_index = read_index, write_index
    rows = [{"episode_id": f"EP{n}", "series_name": "One Pace", "season": "6",
             "episode": str(n), "episode_title": f"Ep {n}"} for n in (1, 2)]
    threads = [threading.Thread(target=downloads._remember,
                                args=(f"C:/dl/6x0{n}.mkv", rows[n - 1]))
               for n in (1, 2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(20)
    return sorted(os.path.basename(p) for p in _INDEX_FILE["files"])


_loose = [len(_two_at_once(False)) for _ in range(3)]
_held_turn = [len(_two_at_once(True)) for _ in range(3)]
print(f"  episodes kept, no turn taken: {_loose}")
print(f"  episodes kept, turn taken:    {_held_turn}")
assert _loose == [1, 1, 1], f"the race did not happen, so this proves nothing: {_loose}"
assert _held_turn == [2, 2, 2],     "one transfer wrote over the other's episode, and it is not in the list"
xbmc.Monitor.waitForAbort = _real_abort
_q.index_turn = _REAL_TURN
kodistub._WINDOW_PROPS.clear()
S["download_lanes"] = "1"

print()
print("=== a Kodi killed mid-download leaves a .part, and it is swept ===")
_DISK = {
    "C:/dl/": (["One Pace"], []),
    "C:/dl/One Pace/": (["Season 06", ".onepace-subs"],
                        ["poster.jpg", "fanart.jpg.part"]),
    "C:/dl/One Pace/Season 06/": ([], ["6x04 - Arlong Park.mkv",
                                       "6x05 - Arlong Park.mkv.part"]),
    "C:/dl/One Pace/.onepace-subs/": ([], ["6x04 - Arlong Park.en.vtt"]),
    "C:/profile/art/": ([], ["One Pace-poster.jpg.part"]),
}
_was = (downloads.folder, downloads._profile_root, downloads._art_dir,
        downloads.xbmcvfs.listdir, downloads.xbmcvfs.delete,
        downloads.download_queue.busy)
swept = []
downloads.folder = lambda: "C:/dl/"
downloads._profile_root = lambda: "C:/dl/"
downloads._art_dir = lambda: "C:/profile/art/"
downloads.xbmcvfs.listdir = lambda d: _DISK.get(d, ([], []))
downloads.xbmcvfs.delete = lambda p: swept.append(p) or True
downloads.download_queue.busy = lambda: False
kodistub._WINDOW_PROPS.clear()
try:
    gone = downloads.sweep_parts()
    print(f"  swept {gone}: {[p.rsplit('/', 1)[-1] for p in swept]}")
    assert gone == 3, f"it missed one, or took something that was not a .part"
    assert all(p.endswith(".part") for p in swept), swept
    assert not any("6x04" in p or ".vtt" in p for p in swept),         "a finished episode or its subtitles were swept away"

    # Once a session, or every visit to the Downloads menu walks the drive.
    swept[:] = []
    assert downloads.sweep_parts(once=True) == 0, "the first sweep did not count"
    print(f"  asked again with once=True: {len(swept)} more")
    assert swept == [], swept

    # And never while something is still writing to one of them.
    kodistub._WINDOW_PROPS.clear()
    downloads.download_queue.busy = lambda: True
    assert downloads.sweep_parts() == 0
    assert swept == [], "it deleted the .part a live transfer was writing to"
    print("  a transfer in flight keeps its own  OK")
finally:
    (downloads.folder, downloads._profile_root, downloads._art_dir,
     downloads.xbmcvfs.listdir, downloads.xbmcvfs.delete,
     downloads.download_queue.busy) = _was
    kodistub._WINDOW_PROPS.clear()

# The screen that cares about the disk sweeps it; the rest never walk it.
_menu = SRC[SRC.index("def list_downloads("):SRC.index("def list_manage(")]
assert "sweep_parts(once=True)" in _menu, "nothing would ever clear them"
assert "sweep_parts()" in SRC[SRC.index("def rescan("):SRC.index("def _series_ids(")],     "Rescan tidies the disk, so it has to tidy this too"

print()
print("all assertions passed")
