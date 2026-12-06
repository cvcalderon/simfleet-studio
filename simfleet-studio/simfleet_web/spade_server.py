from __future__ import annotations

import importlib.util
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any


CREATE_NEW_PROCESS_GROUP = 0x00000200
CREATE_NO_WINDOW = 0x08000000


class SpadeServerController:
    def __init__(self, work_dir: Path, project_dir: Path) -> None:
        self.work_dir = Path(work_dir).resolve()
        self.project_dir = Path(project_dir)
        self._process: subprocess.Popen[str] | None = None
        self._session: tempfile.TemporaryDirectory[str] | None = None
        self._reader: threading.Thread | None = None
        self._logs: deque[str] = deque(maxlen=200)
        self._started_at = 0.0
        self._last_error: str | None = None
        self._command: list[str] | None = None
        self._lock = threading.RLock()

    def is_running(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def uptime_seconds(self) -> int:
        return int(time.time() - self._started_at) if self.is_running() else 0

    def status_payload(self) -> dict[str, Any]:
        with self._lock:
            command = self.resolve_command()
            running = self.is_running()
            error = self._last_error
            if self._process is not None and not running and error is None:
                error = f"SPADE server exited with code {self._process.returncode}."
            return {
                "available": command is not None,
                "running": running,
                "uptime_seconds": self.uptime_seconds(),
                "command": self._command if running and self._command else command or [],
                "last_error": error,
            }

    def resolve_command(self) -> list[str] | None:
        if getattr(sys, "frozen", False):
            worker = Path(sys.executable).resolve().parent / "SimFleetWorker.exe"
            return [str(worker), "spade", "run", "--host", "localhost"]
        try:
            if importlib.util.find_spec("spade.cli") is None:
                return None
        except (ImportError, ModuleNotFoundError, ValueError):
            return None
        return [sys.executable, "-m", "spade.cli", "run", "--host", "localhost"]

    def start(self) -> bool:
        with self._lock:
            if self.is_running():
                return True
            command = self.resolve_command()
            if command is None:
                self._last_error = "SPADE is not available in the Studio environment."
                return False
            try:
                self._cleanup_session()
                self.work_dir.mkdir(parents=True, exist_ok=True)
                self._session = tempfile.TemporaryDirectory(prefix="xmpp-", dir=self.work_dir)
                command += ["--db", str(Path(self._session.name) / "server.db")]
                kwargs: dict[str, Any] = {
                    "cwd": self.work_dir,
                    "stdout": subprocess.PIPE,
                    "stderr": subprocess.STDOUT,
                    "text": True,
                    "encoding": "utf-8",
                    "errors": "replace",
                    "bufsize": 1,
                }
                if os.name == "nt":
                    kwargs["creationflags"] = CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
                else:
                    kwargs["start_new_session"] = True
                process = subprocess.Popen(command, **kwargs)
            except Exception as exc:
                self._last_error = str(exc)
                self._process = None
                self._cleanup_session()
                return False

            self._process = process
            self._command = command
            self._last_error = None
            self._started_at = time.time()
            self._reader = threading.Thread(target=self._capture_output, args=(process,), daemon=True)
            self._reader.start()
            return True

    def stop(self, timeout: float = 5.0) -> None:
        with self._lock:
            process = self._process
            if process is None:
                return
            try:
                if process.poll() is None:
                    if os.name == "nt":
                        taskkill = shutil.which("taskkill")
                        if taskkill:
                            subprocess.run([taskkill, "/PID", str(process.pid), "/T", "/F"],
                                           check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                        else:
                            process.terminate()
                    else:
                        os.killpg(process.pid, signal.SIGINT)
                    try:
                        process.wait(timeout=timeout)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=timeout)
                if self._reader:
                    self._reader.join(timeout=timeout)
                self._cleanup_session()
            except (OSError, subprocess.TimeoutExpired) as exc:
                self._last_error = str(exc)
                return
            self._process = None
            self._reader = None
            self._command = None
            self._started_at = 0.0

    def _cleanup_session(self) -> None:
        if self._session is not None:
            self._session.cleanup()
            self._session = None

    def _capture_output(self, process: subprocess.Popen[str]) -> None:
        if process.stdout:
            for line in process.stdout:
                self._logs.append(line.rstrip("\r\n"))
