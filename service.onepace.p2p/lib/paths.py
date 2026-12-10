"""Where the engine's library and its own files live."""
import os

import xbmcaddon
import xbmcvfs

from . import platforms

ADDON_ID = "service.onepace.p2p"


def profile():
    """Our addon_data folder, where everything but the library goes."""
    path = xbmcvfs.translatePath(
        xbmcaddon.Addon(ADDON_ID).getAddonInfo("profile"))
    return path if path.endswith(("/", "\\")) else path + "/"


def _android_app_id():
    """The package Kodi runs as, which names its private folder."""
    try:
        with open("/proc/self/cmdline", encoding="utf-8", errors="ignore") as handle:
            return handle.read().rstrip("\x00").split("\x00")[0]
    except OSError:
        return ""


def _android_candidates():
    app = _android_app_id()
    for root in ("/data/user/0", "/data/data"):
        if app:
            yield os.path.join(root, app, "files", ADDON_ID)
    # Where Kodi keeps its own libraries, if its private folder moved.
    bin_dir = xbmcvfs.translatePath("special://xbmcbin")
    if bin_dir:
        yield os.path.join(bin_dir, ADDON_ID)


def engine_dir():
    """The folder the library goes in, which only Android is fussy about."""
    if platforms.detect()[0] != platforms.ANDROID:
        return os.path.join(profile(), "engine")
    # addon_data is on shared storage there, mounted so nothing may run from
    # it, so the library has to sit in a folder that belongs to the app.
    for candidate in _android_candidates():
        parent = os.path.dirname(candidate)
        if os.path.isdir(parent) or os.path.isdir(os.path.dirname(parent)):
            return candidate
    return os.path.join(profile(), "engine")


def state_dir():
    """Where the engine keeps its settings, logs and part-downloaded files."""
    return os.path.join(profile(), "state")


def settings_file():
    return os.path.join(state_dir(), "settings.json")


def log_file():
    return os.path.join(state_dir(), "torrest.log")
