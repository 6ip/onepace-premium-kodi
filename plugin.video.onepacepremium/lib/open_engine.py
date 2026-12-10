import xbmc
import xbmcgui

SERVICE_ID = "service.onepace.p2p"
# Launched with RunScript, so it carries its own copy of the name.
ADDON_NAME = "One Pace Addon"

# Kodi gives every add-on's settings the same window, so ours has to close
# before the engine's can open.
_WINDOW = "addonsettings"
_OKAY_BUTTON = 28
_CANCEL_BUTTON = 29


def _showing():
    return xbmc.getCondVisibility(f"Window.IsActive({_WINDOW})")


def _wait_for(showing, seconds=5.0):
    waited = 0.0
    while _showing() != showing and waited < seconds:
        xbmc.sleep(100)
        waited += 0.1
    return _showing() == showing


def _warn(message):
    xbmcgui.Dialog().notification(
        ADDON_NAME, message, xbmcgui.NOTIFICATION_ERROR, 5000, True)


def open_engine_settings():
    if not xbmc.getCondVisibility(f"System.HasAddon({SERVICE_ID})"):
        xbmcgui.Dialog().ok(
            ADDON_NAME,
            "One Pace P2P Engine is not installed yet. Install it from "
            "the One Pace repository, then come back here to set it up.")
        return
    if not xbmc.getCondVisibility(f"System.AddonIsEnabled({SERVICE_ID})"):
        xbmcgui.Dialog().ok(
            ADDON_NAME,
            "One Pace P2P Engine is installed but disabled. Enable it "
            "in Add-ons first.")
        return

    choice = xbmcgui.Dialog().yesnocustom(
        ADDON_NAME,
        "The engine settings open in place of this window. "
        "Keep the changes you made here?",
        "Discard", "Cancel", "Save")
    if choice not in (1, 2):
        return

    xbmc.executebuiltin("SendClick({},{})".format(
        _WINDOW, _OKAY_BUTTON if choice == 1 else _CANCEL_BUTTON))
    if not _wait_for(False):
        _warn("Could not close the settings window")
        return

    xbmc.executebuiltin(f"Addon.OpenSettings({SERVICE_ID})")
    if not _wait_for(True):
        _warn("The engine settings would not open")


if __name__ == "__main__":
    open_engine_settings()
