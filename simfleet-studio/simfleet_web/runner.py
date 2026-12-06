from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

from .storage import Storage, utc_now


CREATE_NEW_PROCESS_GROUP = 0x00000200
CREATE_NO_WINDOW = 0x08000000
TERMINAL_STATES = {"completed", "failed", "stopped"}


class SimulationManager:
    def __init__(self, storage: Storage) -> None:
        self.storage = storage
        self._lock = threading.RLock()
        self._processes: dict[str, subprocess.Popen[str]] = {}

    def start(
        self,
        config: dict[str, Any],
        project_id: str | None = None,
        project_name: str | None = None,
        scenario_name: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            active = self.active_run()
            if active:
                raise RuntimeError(f"Run {active['id']} is already active.")

            metadata = self.storage.create_run(
                project_id,
                config,
                project_name=project_name,
                scenario_name=scenario_name,
            )
            run_id = metadata["id"]
            run_dir = self.storage.run_dir(run_id)
            config_path = run_dir / "config.json"
            log_path = run_dir / "process.log"
            command = self._command(config_path)
            kwargs: dict[str, Any] = {
                "cwd": str(run_dir),
                "stdout": subprocess.PIPE,
                "stderr": subprocess.STDOUT,
                "text": True,
                "encoding": "utf-8",
                "errors": "replace",
                "bufsize": 1,
            }
            if os.name == "nt":
                kwargs["creationflags"] = CREATE_NEW_PROCESS_GROUP
                if getattr(sys, "frozen", False):
                    kwargs["creationflags"] |= CREATE_NO_WINDOW
            else:
                kwargs["start_new_session"] = True

            try:
                process = subprocess.Popen(command, **kwargs)
            except Exception as exc:
                self.storage.update_run(
                    run_id,
                    status="failed",
                    finished_at=utc_now(),
                    error=str(exc),
                )
                raise

            self._processes[run_id] = process
            self.storage.update_run(
                run_id,
                status="running",
                started_at=utc_now(),
                command=command,
                pid=process.pid,
            )
            threading.Thread(
                target=self._capture_output,
                args=(run_id, process, log_path),
                daemon=True,
            ).start()
            threading.Thread(
                target=self._wait_for_process,
                args=(run_id, process),
                daemon=True,
            ).start()
            return self.storage.get_run(run_id)

    def stop(self, run_id: str) -> dict[str, Any]:
        with self._lock:
            process = self._processes.get(run_id)
            if not process or process.poll() is not None:
                return self.storage.get_run(run_id)
            self.storage.update_run(run_id, status="stopping")

            try:
                if os.name == "nt":
                    process.send_signal(signal.CTRL_BREAK_EVENT)
                else:
                    os.killpg(process.pid, signal.SIGINT)
                process.wait(timeout=5)
            except (OSError, ValueError, subprocess.TimeoutExpired):
                process.terminate()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()

            return self.storage.update_run(
                run_id, status="stopped", finished_at=utc_now()
            )

    def active_run(self) -> dict[str, Any] | None:
        for run_id, process in list(self._processes.items()):
            if process.poll() is None:
                return self.storage.get_run(run_id)
        return None

    def is_running(self, run_id: str) -> bool:
        process = self._processes.get(run_id)
        return process is not None and process.poll() is None

    def log_lines(self, run_id: str, after: int = 0) -> tuple[list[str], int]:
        path = self.storage.run_dir(run_id) / "process.log"
        if not path.exists():
            return [], after
        with path.open("r", encoding="utf-8", errors="replace") as handle:
            lines = handle.read().splitlines()
        return lines[after:], len(lines)

    def _capture_output(
        self, run_id: str, process: subprocess.Popen[str], log_path: Path
    ) -> None:
        if process.stdout is None:
            return
        with log_path.open("a", encoding="utf-8") as log:
            for line in process.stdout:
                log.write(line)
                log.flush()

    def _wait_for_process(
        self, run_id: str, process: subprocess.Popen[str]
    ) -> None:
        return_code = process.wait()
        with self._lock:
            current = self.storage.get_run(run_id)
            if current["status"] not in {"stopped", "stopping"}:
                status = "completed" if return_code == 0 else "failed"
                self.storage.update_run(
                    run_id,
                    status=status,
                    return_code=return_code,
                    finished_at=utc_now(),
                )
            self._processes.pop(run_id, None)

    @staticmethod
    def _command(config_path: Path) -> list[str]:
        if getattr(sys, "frozen", False):
            worker = Path(sys.executable).resolve().parent / "SimFleetWorker.exe"
            return [str(worker), "simfleet", "--autorun", "-c", str(config_path)]
        try:
            __import__("simfleet")
        except ImportError as exc:
            raise RuntimeError(
                "SimFleet is not available in this Python environment."
            ) from exc
        return [
            sys.executable,
            "-m",
            "simfleet.cli",
            "--autorun",
            "-c",
            str(config_path),
        ]
