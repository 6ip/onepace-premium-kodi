"""Shared setup for the suites: fake Kodi, the add-on on sys.path, fixtures."""
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
ADDON = HERE.parent / "plugin.video.onepacepremium"
SERVICE = HERE.parent / "service.onepace.p2p"
FIXTURES = HERE / "fixtures"

if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))


def setup(settings=None, handle="1", query="?", with_service=False):
    """Install the stubs and return the mutable settings store."""
    import kodistub
    extra = {"service.onepace.p2p": SERVICE} if with_service else None
    store = kodistub.install(ADDON, FIXTURES, settings, roots=extra)
    sys.argv = ["plugin://plugin.video.onepacepremium/", handle, query]
    return store


def setup_service(settings=None, with_addon=False):
    """The same, for the P2P service add-on rather than the video one."""
    import kodistub
    extra = {"plugin.video.onepacepremium": ADDON} if with_addon else None
    return kodistub.install(SERVICE, FIXTURES, settings,
                            addon_id="service.onepace.p2p", roots=extra)


def meta(name):
    """A frozen provider meta: onepace, muhnpace or kuma.

    Strained the same way the real fetch strains it, so a test is never
    handed episodes no screen in the add-on could show.
    """
    from lib.provider_api import _released_only
    raw = json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))
    return _released_only(raw["d"])


def state(name):
    """The frozen watched.json / bookmarks.json."""
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def watched_ids(series_id="pp_onepacee"):
    return set(state("watched").get(series_id, []))


def episodes(meta_dict, season=None):
    """Videos in listing order, optionally for one season."""
    vids = [v for v in meta_dict.get("videos", ()) if v.get("season") is not None]
    if season is not None:
        vids = [v for v in vids if v.get("season") == season]
    return sorted(vids, key=lambda v: (v.get("season") or 0, v.get("episode") or 0))


def recorder():
    import kodistub
    kodistub.recorder.reset()
    return kodistub.recorder


def dialog():
    """Queues that decide what the next dialogs answer."""
    import kodistub
    d = kodistub.Dialog
    d.select_answers, d.multiselect_answers = [], []
    d.yesno_answers, d.browse_answers, d.inputs = [], [], []
    return d
