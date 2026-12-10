"""Runs the torrent engine for the One Pace add-on, when something wants it."""
import xbmc

from lib import bridge, settings
from lib.engine import log
from lib.supervisor import Supervisor

_TICK = 1


class Service(xbmc.Monitor):
    def __init__(self):
        super().__init__()
        self.supervisor = Supervisor(self)
        self._fixed = settings.snapshot()

    def onSettingsChanged(self):
        # Some of these the engine only reads as it comes up, so changing one
        # has to stop it; the next thing that wants it gets them applied.
        fixed = settings.snapshot()
        if fixed != self._fixed:
            self._fixed = fixed
            if self.supervisor.ready:
                log("a setting changed that only a restart can apply")
                self.supervisor.stop()
            return
        self.supervisor.push_settings()


def main():
    service = Service()
    bridge.publish(bridge.OFF)
    log("watching for anything that wants the engine")
    while not service.abortRequested():
        try:
            service.supervisor.tick()
        except Exception as exc:
            log(f"the watch loop stumbled: {exc}", xbmc.LOGERROR)
        if service.waitForAbort(_TICK):
            break
    service.supervisor.stop()
    log("stopped")


if __name__ == "__main__":
    main()
