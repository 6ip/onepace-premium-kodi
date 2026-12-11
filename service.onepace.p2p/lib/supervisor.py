"""Keeping the engine installed, running when wanted, and stopped when not."""
import json
import os
import time

import xbmc
import xbmcgui

from . import bridge, install, paths, platforms, settings
from .api import Api
from .engine import Engine, log

_ADDON_NAME = "One Pace P2P Engine"
_CHUNK = 1024 * 256
# Long enough for a slow box to open its listening socket, short enough that
# a viewer waiting on a play does not think nothing is happening.
_READY_TIMEOUT = 30
# How long a failed start is left alone before it is tried again. Short
# enough that someone waiting on a play gets a second attempt, not an error.
_RETRY_AFTER = 15
# And when it is only starting with Kodi, with nobody waiting on it.
_BOOT_RETRY = 600


class Supervisor:
    def __init__(self, monitor):
        self._monitor = monitor
        self._engine = None
        self._api = None
        self._idle_since = None
        self._failed = ""
        self._retry_after = 0
        self._announce_it = False

    # -- installing ------------------------------------------------------

    def _fetch(self, url, progress):
        """The archive's bytes, or None if this source would not give them."""
        import requests
        session = requests.Session()
        session.trust_env = False
        try:
            response = session.get(url, stream=True, timeout=(10, 60))
            if response.status_code != 200:
                log(f"{url} answered {response.status_code}", xbmc.LOGWARNING)
                return None
            total = int(response.headers.get("content-length") or 0)
            body, seen = bytearray(), 0
            for chunk in response.iter_content(chunk_size=_CHUNK):
                if self._monitor.abortRequested():
                    return None
                body += chunk
                seen += len(chunk)
                if total and progress:
                    progress.update(int(seen * 100 / total),
                                    _ADDON_NAME, "Downloading the torrent engine")
            return bytes(body)
        except Exception as exc:
            log(f"{url} failed: {exc}", xbmc.LOGWARNING)
            return None
        finally:
            session.close()

    def install_engine(self, quiet=False):
        """Puts the library in place. Raises InstallError with a reason."""
        key = platforms.platform_key()
        if not platforms.is_supported(key):
            raise install.InstallError(platforms.unsupported_reason(key))

        directory = paths.engine_dir()
        if install.is_installed(directory, key):
            return install.library_path(directory, key)

        progress = None if quiet else xbmcgui.DialogProgressBG()
        try:
            if progress:
                progress.create(_ADDON_NAME, "Downloading the torrent engine")
            for url in install.urls(key):
                body = self._fetch(url, progress)
                if body is None:
                    continue
                install.verify(body, key)
                path = install.unpack(body, directory, key)
                log(f"installed the engine for {key} at {path}")
                return path
        finally:
            if progress:
                progress.close()
        raise install.InstallError("The torrent engine could not be downloaded.")

    # -- running ---------------------------------------------------------

    def _announce(self, message, failed=False):
        """A word at startup, silent: nobody asked for a sound at boot."""
        if not settings.boot_notice():
            return
        xbmcgui.Dialog().notification(
            _ADDON_NAME, message,
            xbmcgui.NOTIFICATION_WARNING if failed else xbmcgui.NOTIFICATION_INFO,
            5000, False)

    def _await_ready(self, api, engine):
        """Up before the timeout, or False. A thread that ended says so now."""
        deadline = time.time() + _READY_TIMEOUT
        while time.time() < deadline:
            if api.ready():
                return True
            if not engine.running:
                return False
            if self._monitor.waitForAbort(0.5):
                return False
        return False

    def start(self, quiet=False):
        """Brings the engine up, or records why it would not come up."""
        if self.ready:
            return True
        port = settings.api_port()
        bridge.publish(bridge.STARTING, port)
        # Only a start with Kodi speaks up: one a play asked for is already
        # narrated by the progress dialog in front of the viewer.
        self._announce_it = quiet
        try:
            library = self.install_engine(quiet=quiet)
        except install.InstallError as exc:
            return self._fail(str(exc))

        os.makedirs(paths.state_dir(), exist_ok=True)
        # On a fresh profile nothing above it exists yet, and the engine will
        # make its own leaf but not a chain of missing parents.
        try:
            os.makedirs(settings.download_path(), exist_ok=True)
        except OSError as exc:
            return self._fail(f"The downloads folder could not be made ({exc}).")

        # Written before it starts, so it comes up already configured rather
        # than on whatever it would have defaulted to for a moment.
        try:
            with open(paths.settings_file(), "w", encoding="utf-8") as handle:
                json.dump(settings.engine_settings(), handle)
        except OSError as exc:
            return self._fail(f"The engine's settings could not be written ({exc}).")

        try:
            engine = Engine(library)
            engine.start(port, paths.settings_file(), paths.log_file())
        except Exception as exc:
            return self._fail(f"The torrent engine would not load ({exc}).")

        api = Api(port)
        if not self._await_ready(api, engine):
            engine.stop()
            code = engine.exit_code
            return self._fail("The torrent engine did not start"
                              + (f" (exit {code})." if code is not None else "."))

        self._engine, self._api = engine, api
        self._failed, self._retry_after = "", 0
        # Nothing is pushed here: it came up on the settings file we just
        # wrote, and a push at this moment is one more thing to go wrong.
        # Before anyone is told it is up: its resume files bring back every
        # torrent an earlier session left behind, and a play that got in
        # first would have its own torrent swept away with them.
        self.sweep()
        bridge.publish(bridge.READY, port)
        log(f"engine ready on 127.0.0.1:{port}")
        if quiet:
            self._announce(f"Ready on port {port}")
        return True

    def sweep(self):
        """Whatever it reloaded at startup: nothing can be reading that yet."""
        if not self._api:
            return
        keep = settings.keep_files()
        try:
            held = self._api.torrents() or []
        except Exception as exc:
            log(f"could not ask what it is holding: {exc}", xbmc.LOGWARNING)
            return
        for entry in held:
            info_hash = entry.get("info_hash") if isinstance(entry, dict) else ""
            if not info_hash:
                continue
            try:
                self._api.remove(info_hash, delete=not keep)
                log(f"let go of {info_hash}, left behind by an earlier session")
            except Exception as exc:
                log(f"could not let go of {info_hash}: {exc}", xbmc.LOGWARNING)

    def push_settings(self):
        """Tells a running engine what our settings say."""
        if not self._api:
            return
        try:
            self._api.apply(settings.engine_settings())
        except Exception as exc:
            log(f"settings not applied: {exc}", xbmc.LOGWARNING)

    def stop(self):
        if self._engine is not None:
            log("stopping the engine")
            self._engine.stop()
        self._engine, self._api = None, None
        self._idle_since = None
        bridge.publish(bridge.OFF)

    def _fail(self, detail):
        # The same reason again, ten minutes later, is not news.
        fresh = detail != self._failed
        self._failed = detail
        self._engine, self._api = None, None
        bridge.publish(bridge.FAILED, 0, detail)
        log(detail, xbmc.LOGERROR)
        # A boot failure has nowhere else to show itself, and used to be
        # noticed only as an episode that would not play hours later.
        if self._announce_it and fresh:
            self._announce(detail, failed=True)
        return False

    @property
    def ready(self):
        return self._engine is not None and self._engine.running

    @property
    def failure(self):
        return self._failed

    # -- the loop --------------------------------------------------------

    def tick(self, now=None):
        """One turn: start when wanted, stop when idle, notice a crash."""
        now = now or time.time()
        asked = bridge.wanted(now)
        if not settings.enabled():
            if self.ready:
                self.stop()
            elif asked:
                # Said out loud, or whoever asked waits on an engine that was
                # never going to come up and calls that buffering.
                bridge.publish(bridge.FAILED, 0,
                               "Torrent streaming is switched off", at=now)
            return

        if asked or settings.start_at_boot():
            self._idle_since = None
            # A bad start waits before being tried again, so a dead network
            # cannot turn into a download attempt every second.
            if not self.ready and now >= self._retry_after:
                if not self.start(quiet=not asked):
                    # Nobody is waiting on a start-with-Kodi attempt, so a
                    # machine it will never work on retries rarely.
                    self._retry_after = now + (_RETRY_AFTER if asked
                                               else _BOOT_RETRY)
            return

        if self.ready:
            if self._idle_since is None:
                self._idle_since = now
            elif now - self._idle_since > settings.idle_minutes() * 60:
                log("nothing has wanted the engine for a while")
                self.stop()
