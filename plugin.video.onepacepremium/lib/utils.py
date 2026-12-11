import os
import sys
import threading
from typing import List
from urllib import parse

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs


class _Handle:
    """A new handle arrives every call, so it is resolved on every use."""

    @staticmethod
    def _resolve():
        try:
            return int(sys.argv[1])
        except (IndexError, ValueError):
            return -1

    def __index__(self):
        return self._resolve()

    def __int__(self):
        return self._resolve()

    def __repr__(self):
        return str(self._resolve())


ADDON_HANDLE = _Handle()
ADDON = xbmcaddon.Addon()
ADDON_ID = ADDON.getAddonInfo("id")
# What a viewer sees. The id above is what Kodi matches on, and never changes.
ADDON_NAME = "One Pace Addon"
ADDON_PATH = f"plugin://{ADDON_ID}/"
ADDON_DIR = xbmcvfs.translatePath(ADDON.getAddonInfo("path"))
ALERT_ICON = os.path.join(ADDON_DIR, "resources", "skins", "Default", "media", "alert.png")

REQUEST_TIMEOUT = 20
_SESSION = None

# Only a fallback now, for viewers who already have it.
ELEMENTUM_ID = "plugin.video.elementum"


def session():
    """requests costs ~400ms to import, so load it only when we really fetch."""
    global _SESSION
    if _SESSION is None:
        import requests
        _SESSION = requests.Session()
    return _SESSION


_DEBUG = None


def log(message: str, level=xbmc.LOGINFO):
    """Info lines are debug-only; warnings and errors always go through."""
    global _DEBUG
    if level == xbmc.LOGINFO:
        if _DEBUG is None:
            _DEBUG = ADDON.getSetting("debug_logging") == "true"
        if not _DEBUG:
            return
    xbmc.log(f"[{ADDON_NAME}] {message}", level)


def build_url(action: str, **params):
    query = parse.urlencode(params)
    return (
        f"{ADDON_PATH}?action={action}&{query}"
        if query
        else f"{ADDON_PATH}?action={action}"
    )


def fetch_data(url: str):
    import requests
    try:
        response = session().get(url, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
        answer = response.json()
        _heard_from_the_server()
        return answer
    except requests.RequestException as exc:
        resp = exc.response
        status_code = resp.status_code if resp is not None else None
        target = parse.urlparse(url).netloc or url
        log(f"Request failed for {url} ({target}): {exc}", xbmc.LOGERROR)
        _say_once(f"The server answered {status_code}." if status_code
                  else "No connection — showing what you have.")
        return None


def convert_info_hash_to_magnet(
    info_hash: str,
    trackers: List[str],
    display_name: str = "",
):
    magnet_parts = [f"magnet:?xt=urn:btih:{info_hash.strip()}"]
    if display_name:
        magnet_parts.append(f"dn={parse.quote(display_name, safe='')}")

    seen = set()
    for source in trackers:
        if source.startswith("tracker:"):
            stype, svalue = "tr", source[8:]
        elif source.startswith("dht:"):
            stype, svalue = "dht", source[4:]
        else:
            stype, svalue = "tr", source

        svalue = svalue.strip()
        if not svalue:
            continue

        key = (stype, svalue)
        if key in seen:
            continue
        seen.add(key)

        magnet_parts.append(f"{stype}={parse.quote(svalue, safe='')}")

    return "&".join(magnet_parts)


def service_mark(code, text):
    """Says which service a download came from: "[RD] One Pace"."""
    code = (code or "").strip()
    return f"[{code.upper()}] {text}" if code and text else text


def get_setting(key):
    return ADDON.getSetting(key)


def set_setting(key, value):
    ADDON.setSetting(key, value)


def background():
    """The picture behind our own menus: the viewer's choice, or the one we ship."""
    chosen = get_setting("background_image")
    if chosen and xbmcvfs.exists(chosen):
        return chosen
    return f"special://home/addons/{ADDON_ID}/resources/fanart.png"


def is_widget():
    """True when a skin is drawing our list on its own screen."""
    return ADDON_ID not in xbmc.getInfoLabel("Container.PluginName")


def ping_widgets():
    """Nudge every shelf on the home screen."""
    xbmc.executebuiltin("UpdateLibrary(video,special://skin/foo)")


def refresh_container():
    """Redraw whatever is showing what we just changed."""
    if is_widget():
        ping_widgets()
        return
    # A refresh redraws our own list; nudging as well just builds it twice.
    xbmc.executebuiltin("Container.Refresh")


# Climbs past 1 only when Kodi reuses the interpreter.
_INVOCATIONS = [0]

# Said once each time the connection goes, not once a screen. The property
# lives on the home window, so it outlasts a plugin call without outlasting
# Kodi, and the prefetch fails in parallel, so the lock settles who speaks.
_HOME = 10000
_OFFLINE = "pp.offline.said"
_TOLD_LOCK = threading.Lock()


def _say_once(message):
    """Tell the viewer the server is away, once, until it answers again."""
    window = xbmcgui.Window(_HOME)
    with _TOLD_LOCK:
        if window.getProperty(_OFFLINE):
            return
        window.setProperty(_OFFLINE, "1")
    xbmcgui.Dialog().notification(
        ADDON_NAME, message, xbmcgui.NOTIFICATION_INFO, 4000, False)


def _heard_from_the_server():
    """A good answer, so the next time it goes quiet is worth saying again."""
    window = xbmcgui.Window(_HOME)
    if window.getProperty(_OFFLINE):
        window.clearProperty(_OFFLINE)


def reset_for_invocation():
    """Drop anything that must not outlive one plugin call."""
    global ADDON, _DEBUG
    ADDON = xbmcaddon.Addon()
    _DEBUG = None
    _INVOCATIONS[0] += 1
    log(f"[boot] invocation {_INVOCATIONS[0]} in pid {os.getpid()}")
    from . import cache as _c
    _c.sweep()
    from . import bookmarks as _b, watched as _w
    _b.invalidate()
    _w.invalidate()


def new_install():
    """True on a fresh install, before anything has been seen or chosen.

    last_seen_version is written the first time the menu is drawn, so an empty
    one means nobody has used this copy yet. An existing install always has it.
    """
    return not get_setting("last_seen_version")


def set_defaults_for_new_install():
    """Switch on what a new viewer should find already there."""
    if not new_install():
        return
    if get_setting("downloads_enabled") != "true":
        set_setting("downloads_enabled", "true")
        log("[boot] first run, so Downloads starts switched on")


def get_base_url():
    return ADDON.getSetting("base_url").rstrip("/")


def get_secret_string():
    return ADDON.getSetting("secret_string")


def get_stremio_api_prefix():
    prefix = ADDON.getSetting("stremio_api_prefix").strip().strip("/")
    return f"{prefix}/" if prefix else ""


def get_config_prefix():
    api_prefix = get_stremio_api_prefix()
    secret = get_secret_string()
    return f"{api_prefix}{secret}/" if secret else api_prefix


def get_catalog_provider_url():
    # The add-on serves its own catalog — always use the base URL
    return get_base_url()


def is_elementum_installed_and_enabled():
    try:
        xbmcaddon.Addon(ELEMENTUM_ID)
        return True
    except Exception:
        return False


def ensure_configured():
    if get_base_url():
        return True

    xbmcgui.Dialog().notification(
        ADDON_NAME,
        "Not configured. Open add-on settings.",
        xbmcgui.NOTIFICATION_INFO, 5000, True,
    )
    xbmc.executebuiltin(
        f"RunScript(special://home/addons/{ADDON_ID}/lib/custom_settings_window.py)"
    )
    return False


def torrent_backend():
    """What would play a torrent now: "ours", "elementum", or "" for nothing."""
    from . import p2p
    if not p2p.unavailable():
        return "ours"
    # Only ever a fallback now, for viewers who already have it.
    if is_elementum_installed_and_enabled():
        return "elementum"
    return ""


def _offer_engine():
    """Nothing can play a torrent yet, so say what would fix that."""
    from . import p2p
    preamble = ("No debrid service is set up, so episodes play over "
                "peer-to-peer")
    if not p2p.enabled():
        message = preamble + ", and Playing Torrents is switched off."
        label, action = "Turn It On", None
    elif p2p.service_installed() and not p2p.service_enabled():
        # Install would do nothing: Kodi refuses what is already on disk.
        message = preamble + (", and One Pace P2P Engine is disabled in "
                              "Kodi.\n\n"
                              "If it still will not play once enabled, "
                              "install it from this add-on's own repository "
                              "so that what it needs comes with it.")
        label, action = "Enable", f"EnableAddon({p2p.SERVICE_ID})"
    elif p2p.service_installed() and not p2p.streaming_on():
        message = preamble + (", and torrent streaming is switched off in "
                              "One Pace P2P Engine.")
        label, action = "Open Its Settings", f"Addon.OpenSettings({p2p.SERVICE_ID})"
    else:
        # One step, because the engine lives in the repository they already have.
        message = preamble + (", which needs the One Pace P2P Engine add-on.\n\n"
                              "It is in this add-on's own repository, so "
                              "installing it is one step.")
        label, action = "Install", f"InstallAddon({p2p.SERVICE_ID})"

    choice = xbmcgui.Dialog().yesnocustom(
        ADDON_NAME, message, "Configure", "Not now", label)
    if choice == 1:
        if action:
            xbmc.executebuiltin(action)
        else:
            set_setting("p2p_enabled", "true")
    elif choice == 2:
        xbmc.executebuiltin(f"Addon.OpenSettings({ADDON_ID})")
    return False


def _ask_p2p():
    """The one-time question. True only when they choose to go ahead."""
    choice = xbmcgui.Dialog().yesnocustom(
        ADDON_NAME,
        "This add-on is not configured, so this episode plays over "
        "peer-to-peer.\n\n"
        "It takes longer to start than a debrid service, and your own "
        "connection joins in sharing the file.",
        "Configure", "Not now", "Play anyway",
    )
    if choice == 1:
        set_setting("p2p_ack", "true")
        return True
    if choice == 2:
        xbmc.executebuiltin(f"Addon.OpenSettings({ADDON_ID})")
    # "Not now", Back and Esc all leave it for later.
    return False


def ensure_p2p_ready(silent=False):
    """Whether a viewer with no debrid key may go ahead over peer-to-peer."""
    if silent:
        return get_setting("p2p_ack") == "true"
    if not torrent_backend():
        return _offer_engine()
    if get_setting("p2p_ack") == "true":
        return True
    return _ask_p2p()
