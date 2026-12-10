"""The settings buttons. Launched with RunScript, so it finds its own package."""
import os
import sys

import xbmc
import xbmcgui

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lib import bridge, install, paths, platforms, settings  # noqa: E402
from lib.api import Api  # noqa: E402
from lib.supervisor import Supervisor  # noqa: E402

NAME = "One Pace P2P Engine"
_SAME = "Same as downloads"
_OWN = "The engine's own folder"


def _install():
    key = platforms.platform_key()
    if not platforms.is_supported(key):
        xbmcgui.Dialog().ok(NAME, platforms.unsupported_reason(key))
        return
    try:
        Supervisor(xbmc.Monitor()).install_engine()
    except install.InstallError as exc:
        xbmcgui.Dialog().ok(NAME, str(exc))
        return
    xbmcgui.Dialog().notification(NAME, "The torrent engine is ready",
                                  xbmcgui.NOTIFICATION_INFO, 4000, False)


def _held():
    """How many torrents the engine has in hand, as far as we can tell."""
    if bridge.state() != bridge.READY or not bridge.port():
        return 0
    try:
        return len(Api(bridge.port()).torrents() or [])
    except Exception:
        return 0


def _storage():
    """Beside the downloads, in our own folder, or somewhere of their own."""
    held = _held()
    if held:
        xbmcgui.Dialog().ok(
            NAME, f"The engine still has {held} torrent"
                  f"{'s' if held != 1 else ''} open. Stop playing, or wait for "
                  "it to let go, and try again.")
        return

    current = settings.get("download_path")
    at_once = 0 if not current else (1 if current == settings.own_downloads() else 2)
    chosen = xbmcgui.Dialog().select(
        "Where files are kept",
        [_SAME + "  (default)", _OWN, "Custom..."], preselect=at_once)
    if chosen < 0:
        return

    if chosen == 0:
        path, shown = "", _SAME
    elif chosen == 1:
        path = shown = settings.own_downloads()
    else:
        picked = xbmcgui.Dialog().browseSingle(
            3, "Where should the engine keep files?", "files",
            defaultt=current or "")
        if not picked:
            return
        path = shown = settings.cache_dir_in(picked)

    # Only the setting moves; whatever is in the old folder stays there.
    settings.put("download_path", path)
    settings.put("storage_display", shown)
    xbmcgui.Dialog().notification(NAME, shown, xbmcgui.NOTIFICATION_INFO,
                                  4000, False)


def _status():
    key = platforms.platform_key()
    directory = paths.engine_dir()
    have = install.installed_version(directory)
    lines = [
        f"System: {key}",
        f"Engine: {('installed, v' + have) if have else 'not downloaded yet'}",
        f"Library: {install.library_path(directory)}",
        f"State: {bridge.state()}",
        f"Port: {bridge.port() or settings.api_port()}",
        f"Files: {settings.download_path()}",
    ]
    if not platforms.is_supported(key):
        lines.append("")
        lines.append(platforms.unsupported_reason(key))
    xbmcgui.Dialog().textviewer(NAME, "\n".join(lines))


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else "status"
    if action == "install":
        _install()
    elif action == "storage":
        _storage()
    else:
        _status()
