"""The Downloads manager: what is transferring, and a way to stop it."""
import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

from . import download_queue
from .route_common import end_directory
from .utils import ADDON_ID, build_url, log

_LIST = 2500
_CLOSE_BUTTON = 10
_CANCEL_ALL = 11
_CLOSE_ACTIONS = (9, 10, 92)


class DownloadsManager(xbmcgui.WindowXMLDialog):
    """The transfer in flight redraws itself from window properties."""

    def __init__(self, xml_file, addon_path, default_skin, default_res, **kwargs):
        super().__init__(xml_file, addon_path, default_skin, default_res)
        self.shown = []

    def onInit(self):
        download_queue.publish()
        self._draw(first=True)

    def onAction(self, action):
        if action.getId() in _CLOSE_ACTIONS:
            self.close()
            return
        self._sync()

    def onClick(self, control_id):
        if control_id == _CLOSE_BUTTON:
            self.close()
        elif control_id == _CANCEL_ALL:
            self._cancel_all()
        elif control_id == _LIST:
            self._act_on_selected()

    def _sync(self):
        """Catch the list up, but only when the queue is not what we drew."""
        if [r["ticket"] for r in download_queue.snapshot()] != self.shown:
            self._draw()

    def _draw(self, first=False):
        rows = download_queue.snapshot()
        self.shown = [r["ticket"] for r in rows]
        control = self.getControl(_LIST)
        position = 0 if first else control.getSelectedPosition()
        control.reset()
        items = []
        for row in rows:
            item = xbmcgui.ListItem(offscreen=True)
            item.setProperties({
                "name": row["name"], "detail": row["detail"],
                "percent": str(row["pct"]), "status": row["status"],
                "ticket": row["ticket"], "kind": row["kind"],
                # Which lane's live properties this row reads.
                "slot": str(row["slot"]),
            })
            items.append(item)
        control.addItems(items)
        if not rows:
            self.setFocusId(_CLOSE_BUTTON)
        elif first:
            self.setFocusId(_LIST)
        else:
            control.selectItem(min(max(position, 0), len(rows) - 1))

    def _act_on_selected(self):
        try:
            item = self.getControl(_LIST).getSelectedItem()
        except Exception:
            return
        ticket = item.getProperty("ticket") if item else ""
        if not ticket:
            return
        if item.getProperty("kind") == "failed":
            self._failed_row(ticket, item)
        elif xbmcgui.Dialog().yesno("Cancel Download",
                                    f"Stop {item.getProperty('name')}?",
                                    nolabel="Keep going", yeslabel="Stop"):
            download_queue.request_cancel([ticket])
            self._draw()

    def _failed_row(self, row_id, item):
        """What went wrong, and the two things worth doing about it."""
        name = item.getProperty("name")
        chosen = xbmcgui.Dialog().contextmenu(["Try again", "Remove"])
        if chosen == 0:
            # Not from here: this window holds the invocation that opened it,
            # and a download started inside it would have nothing drawing it.
            xbmc.executebuiltin(
                f"RunPlugin({build_url('retry_download', row=row_id)})")
            log(f"[downloads] asked for another go at {name!r}")
        elif chosen == 1:
            download_queue.forget_failure(row_id)
        if chosen in (0, 1):
            self._draw()

    def _cancel_all(self):
        rows = download_queue.snapshot()
        tickets = [r["ticket"] for r in rows
                   if r["ticket"] and r["kind"] != "failed"]
        if not tickets and not any(r["kind"] == "failed" for r in rows):
            return
        if not xbmcgui.Dialog().yesno("Cancel Downloads",
                                      f"Clear all {len(rows)} of them?",
                                      nolabel="Keep going", yeslabel="Clear all"):
            return
        if tickets:
            download_queue.request_cancel(tickets)
        download_queue.forget_failure()
        self._draw()


def show(_params=None):
    """Open the manager. Called from the Downloads menu."""
    # Before the window: doModal holds this invocation for minutes.
    end_directory(succeeded=False)
    addon = xbmcaddon.Addon(ADDON_ID)
    addon_path = xbmcvfs.translatePath(addon.getAddonInfo("path"))
    window = DownloadsManager("downloads_manager.xml", addon_path, "Default", "1080i")
    try:
        window.doModal()
    except Exception as exc:
        log(f"[downloads] the manager window failed: {exc}")
    finally:
        del window
