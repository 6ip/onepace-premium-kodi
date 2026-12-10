"""The settings buttons. Launched with RunScript, so it finds its own package."""
import os
import sys

import xbmc
import xbmcgui

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lib import bridge, install, paths, platforms, settings  # noqa: E402
from lib.supervisor import Supervisor  # noqa: E402

NAME = "One Pace P2P Engine"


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
    ]
    if not platforms.is_supported(key):
        lines.append("")
        lines.append(platforms.unsupported_reason(key))
    xbmcgui.Dialog().textviewer(NAME, "\n".join(lines))


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else "status"
    if action == "install":
        _install()
    else:
        _status()
