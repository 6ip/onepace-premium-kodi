"""Talking to the engine over loopback.

Only what this service needs: the video add-on reads torrents from the
engine's HTTP API directly, so none of that belongs here.
"""
import json

import requests


class ApiError(Exception):
    """The engine answered, and said no."""


class Api:
    def __init__(self, port, host="127.0.0.1", timeout=10, session=None):
        self.base = f"http://{host}:{port}"
        self._timeout = timeout
        # Local, so the system's proxy settings have no business here.
        self._session = session or requests.Session()
        if session is None:
            self._session.trust_env = False

    def _call(self, method, path, **kwargs):
        kwargs.setdefault("timeout", self._timeout)
        response = self._session.request(method, self.base + path, **kwargs)
        if response.status_code >= 400:
            try:
                raise ApiError(response.json()["error"])
            except (ValueError, KeyError):
                raise ApiError(f"the engine answered {response.status_code}")
        return response

    def ready(self):
        """Whether it is listening yet."""
        try:
            self._call("get", "/status", timeout=2)
            return True
        except Exception:
            return False

    def apply(self, settings, reset=False):
        """Pushes settings; only the live ones take effect without a restart."""
        self._call("put", "/settings", params={"reset": "true" if reset else "false"},
                   data=json.dumps(settings).encode("utf-8"),
                   headers={"Content-Type": "application/json"})
