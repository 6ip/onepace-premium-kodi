"""The torrent engine, loaded into this process and served on loopback."""
import ctypes
import threading

import xbmc

from .paths import ADDON_ID

# Torrest's own levels, in order, mapped to what Kodi writes.
_LEVELS = (xbmc.LOGDEBUG, xbmc.LOGDEBUG, xbmc.LOGINFO,
           xbmc.LOGWARNING, xbmc.LOGERROR, xbmc.LOGERROR)
_DEFAULT_LEVEL = 2


class _String(ctypes.Structure):
    """How the library takes a string: bytes and a length, never a C string."""
    _fields_ = [("ptr", ctypes.c_char_p), ("size", ctypes.c_size_t)]

    @classmethod
    def from_param(cls, value):
        if not isinstance(value, bytes):
            value = str(value).encode("utf-8")
        return cls(value, len(value))

    def __str__(self):
        return ctypes.string_at(self.ptr, self.size).decode("utf-8", "replace")


_LOG_CALLBACK = ctypes.CFUNCTYPE(None, ctypes.c_int, _String)


def log(message, level=xbmc.LOGINFO):
    xbmc.log(f"[{ADDON_ID}] {message}", level)


class Engine:
    """One loaded library. Starting it blocks, so it runs on its own thread."""

    def __init__(self, library_path):
        self._lib = ctypes.CDLL(library_path)
        self._lib.start.argtypes = [ctypes.c_uint16, _String, ctypes.c_int]
        self._lib.start.restype = ctypes.c_int
        self._lib.add_logging_file_sink.argtypes = [_String, ctypes.c_bool]
        # Held on the instance: ctypes frees a callback it cannot see a use for.
        self._relay = _LOG_CALLBACK(self._on_log)
        self._thread = None
        self._exit = None

    @staticmethod
    def _on_log(level, message):
        xbmc.log(f"[{ADDON_ID}] engine: {message}",
                 _LEVELS[level] if 0 <= level < len(_LEVELS) else xbmc.LOGINFO)

    def start(self, port, settings_path, log_path=None, level=_DEFAULT_LEVEL):
        """Serves on 127.0.0.1:port until stop(); returns once it is running."""
        self._lib.clear_logging_sinks()
        self._lib.add_logging_callback_sink(self._relay)
        if log_path:
            self._lib.add_logging_file_sink(_String.from_param(log_path), True)

        def run():
            self._exit = self._lib.start(port, _String.from_param(settings_path), level)
            log(f"engine stopped with {self._exit}")

        self._thread = threading.Thread(target=run, name=f"{ADDON_ID}-engine",
                                        daemon=True)
        self._thread.start()

    def stop(self, timeout=10):
        """Asks it to close, and says whether its thread actually ended."""
        if self._thread is None:
            return True
        try:
            self._lib.stop()
        except Exception as exc:
            log(f"could not stop the engine: {exc}", xbmc.LOGWARNING)
        self._thread.join(timeout)
        ended = not self._thread.is_alive()
        if ended:
            self._thread = None
        return ended

    @property
    def running(self):
        return self._thread is not None and self._thread.is_alive()

    @property
    def exit_code(self):
        return self._exit
