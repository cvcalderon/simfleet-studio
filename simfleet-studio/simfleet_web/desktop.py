from __future__ import annotations

import threading
import time


class DesktopSessionMonitor:
    def __init__(
        self,
        close_grace_seconds: float = 5.0,
        stale_after_seconds: float = 180.0,
    ) -> None:
        self.close_grace_seconds = close_grace_seconds
        self.stale_after_seconds = stale_after_seconds
        self._lock = threading.RLock()
        self._enabled = False
        self._clients: dict[str, float] = {}
        self._had_client = False
        self._empty_since: float | None = None

    def enable(self) -> None:
        with self._lock:
            self._enabled = True
            self._clients.clear()
            self._had_client = False
            self._empty_since = None

    def disable(self) -> None:
        with self._lock:
            self._enabled = False
            self._clients.clear()
            self._had_client = False
            self._empty_since = None

    def heartbeat(self, client_id: str, now: float | None = None) -> None:
        timestamp = time.monotonic() if now is None else now
        with self._lock:
            if not self._enabled:
                return
            self._clients[client_id] = timestamp
            self._had_client = True
            self._empty_since = None

    def disconnect(self, client_id: str, now: float | None = None) -> None:
        timestamp = time.monotonic() if now is None else now
        with self._lock:
            if not self._enabled:
                return
            self._clients.pop(client_id, None)
            if self._had_client and not self._clients:
                self._empty_since = timestamp

    def should_shutdown(self, now: float | None = None) -> bool:
        timestamp = time.monotonic() if now is None else now
        with self._lock:
            if not self._enabled:
                return False

            stale_clients = [
                client_id
                for client_id, last_seen in self._clients.items()
                if timestamp - last_seen >= self.stale_after_seconds
            ]
            for client_id in stale_clients:
                self._clients.pop(client_id, None)

            if self._clients or not self._had_client:
                return False
            if self._empty_since is None:
                self._empty_since = timestamp
                return False
            return timestamp - self._empty_since >= self.close_grace_seconds


desktop_sessions = DesktopSessionMonitor()
