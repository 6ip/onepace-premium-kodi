"""Our settings, and what the engine should be told about them."""
import os

import xbmcaddon
import xbmcvfs

from . import install, paths

DEFAULT_PORT = 65226
# Whose downloads folder ours sits beside, unless told otherwise.
VIDEO_ADDON = "plugin.video.onepacepremium"
# A dot, so the add-on's own folder walkers step around it wherever it is.
CACHE_DIR = ".p2p"

# Kilobytes a second, by the order of the upload_limit option list.
_UPLOAD = (0, 64, 256, 1024, 4096)
# Megabytes, by the order of the buffer_size option list.
_BUFFER = (10, 20, 40, 80)
# libtorrent's own proxy_type values, by the order of the proxy_type list.
_PROXY = (0, 2, 3, 4, 5)


def _addon():
    return xbmcaddon.Addon(paths.ADDON_ID)


def get(key, default=""):
    value = _addon().getSetting(key)
    return value if value != "" else default


def flag(key, default=False):
    value = _addon().getSetting(key)
    return default if value == "" else value == "true"


def number(key, default=0):
    try:
        return int(_addon().getSetting(key))
    except (TypeError, ValueError):
        return default


def put(key, value):
    _addon().setSetting(key, value)


def enabled():
    # On by default: peer-to-peer is the path for viewers with no debrid key.
    return flag("enabled", True)


def start_at_boot():
    # On by default: a cold libtorrent session has to bootstrap the DHT and
    # announce from scratch, which is most of the wait on a first play.
    return flag("start_at_boot", True)


def api_port():
    return number("port", DEFAULT_PORT) or DEFAULT_PORT


def idle_minutes():
    return max(1, number("idle_minutes", 10))


def own_downloads():
    """Our own folder, for whoever would rather not share the library drive."""
    return os.path.join(paths.state_dir(), "downloads")


def video_downloads():
    """Where the video add-on keeps its downloads, or "" if it is not there."""
    try:
        chosen = xbmcaddon.Addon(VIDEO_ADDON).getSetting("download_folder")
    except Exception:
        return ""
    return xbmcvfs.translatePath(chosen) if chosen else ""


def _tidy(path):
    return (path or "").replace("\\", "/").rstrip("/")


def cache_dir_in(picked):
    """A folder to keep files in, kept out of the library's own tree."""
    downloads = _tidy(video_downloads())
    here = _tidy(picked)
    if downloads and (here == downloads or here.startswith(downloads + "/")):
        return os.path.join(picked, CACHE_DIR)
    return picked


def download_path():
    chosen = get("download_path")
    if chosen:
        return chosen
    beside = video_downloads()
    if beside:
        return os.path.join(beside, CACHE_DIR)
    return own_downloads()


def _choice(key, table, default_index=0):
    index = number(key, default_index)
    return table[index] if 0 <= index < len(table) else table[default_index]


def peer_name():
    """How we introduce ourselves to trackers and other peers."""
    version = _addon().getAddonInfo("version") or "0"
    return f"OnePace-Kodi/{version} libtorrent/{install.LIBTORRENT}"


def keep_files():
    return flag("keep_files", False)


def boot_notice():
    # On by default: a start with Kodi has nothing else to report itself by.
    return flag("boot_notice", True)


# The engine copies only some settings into its live session; the rest are
# read once at startup, so changing one of these means starting it again.
AT_STARTUP_ONLY = ("port", "listen_port", "encryption", "buffer_size",
                   "proxy_type", "proxy_host", "proxy_port", "proxy_user",
                   "proxy_pass")


def snapshot():
    """The settings that only a restart can change, as they stand now."""
    return {key: get(key) for key in AT_STARTUP_ONLY}


def engine_settings():
    """Our settings as the engine's own, ready to push at it."""
    downloads = download_path()
    upload = _choice("upload_limit", _UPLOAD, 2)
    proxy_type = _choice("proxy_type", _PROXY, 0)
    ratio = number("share_ratio", 0)
    hours = number("seed_hours", 0)

    settings = {
        "listen_port": number("listen_port", 6889) or 6889,
        "download_path": downloads,
        "torrents_path": os.path.join(downloads, "torrents"),
        "buffer_size": _choice("buffer_size", _BUFFER, 1) * 1024 * 1024,
        "max_upload_rate": upload * 1024,
        "encryption_policy": number("encryption", 0),
        "user_agent": peer_name(),
        "piece_wait_timeout": max(10, number("piece_wait", 120)),
        # Nothing smaller than what the viewer asked for: the engine calls a
        # torrent with no file chosen yet complete, so a one-second limit
        # paused every torrent a second after it was added.
        "share_ratio_limit": max(0, ratio),
        "seed_time_limit": max(0, hours) * 3600,
        "seed_time_ratio_limit": 0,
        # The engine would otherwise run three torrents at once and queue
        # the fourth, which looks exactly like an episode that never buffers.
        "active_downloads_limit": 10,
        "active_seeds_limit": 10,
        # Only while nothing is buffering, so a cap never stalls a start.
        "limit_after_buffering": True,
        "check_available_space": True,
    }
    if proxy_type:
        settings["proxy"] = {
            "type": proxy_type,
            "hostname": get("proxy_host"),
            "port": number("proxy_port", 1080),
            "username": get("proxy_user"),
            "password": get("proxy_pass"),
        }
    return settings
