from __future__ import annotations

import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from simfleet_web.spade_server import SpadeServerController
from simfleet_web.runner import CREATE_NEW_PROCESS_GROUP, CREATE_NO_WINDOW, SimulationManager
from simfleet_web.configuration import default_config
from simfleet_web.storage import Storage


class FakeProcess:
    def __init__(self) -> None:
        self.pid = os.getpid()
        self.stdout = io.StringIO("")
        self.returncode = None

    def poll(self):
        return self.returncode

    def terminate(self):
        self.returncode = 0

    def wait(self, timeout=None):
        self.returncode = 0
        return self.returncode


class SpadeServerControllerTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows process flags are required")
    def test_frozen_simulation_starts_without_console_window(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            manager = SimulationManager(Storage(Path(directory)))
            with patch.object(sys, "frozen", True, create=True), \
                 patch.object(SimulationManager, "_command", return_value=["worker.exe"]), \
                 patch("simfleet_web.runner.subprocess.Popen", return_value=FakeProcess()) as popen, \
                 patch("simfleet_web.runner.threading.Thread.start"):
                manager.start(default_config())
            self.assertEqual(
                CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW,
                popen.call_args.kwargs["creationflags"],
            )
            self.assertEqual(popen.call_args.kwargs["stderr"], subprocess.STDOUT)

    def test_frozen_application_uses_spade_worker(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            controller = SpadeServerController(root, root)
            with patch.object(sys, "frozen", True, create=True), \
                 patch.object(sys, "executable", str(root / "SimFleetStudio.exe")):
                self.assertEqual(
                    [str(root.resolve() / "SimFleetWorker.exe"), "spade", "run", "--host", "localhost"],
                    controller.resolve_command(),
                )

    def test_command_uses_current_python_and_localhost(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            controller = SpadeServerController(Path(directory), Path(directory))
            with patch.dict(os.environ, {"SPADE_PYTHON": "old-python", "SPADE_RUNNER_EXE": "old.exe"}):
                self.assertEqual([sys.executable, "-m", "spade.cli", "run", "--host", "localhost"],
                                 controller.resolve_command())

    def test_missing_spade_reports_unavailable(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            controller = SpadeServerController(Path(directory), Path(directory))
            with patch("simfleet_web.spade_server.importlib.util.find_spec", return_value=None):
                self.assertFalse(controller.status_payload()["available"])
                self.assertFalse(controller.start())
                self.assertIn("not available", controller.status_payload()["last_error"])

    def test_restarts_with_new_database_and_preserves_unrelated_files(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            work = root / "spade"
            work.mkdir()
            old_db = work / "server.db"
            old_db.write_text("user data", encoding="utf-8")
            controller = SpadeServerController(work, root)
            commands = []

            def popen(command, **kwargs):
                commands.append(command)
                Path(command[-1]).write_text("temporary test data", encoding="utf-8")
                return FakeProcess()

            with patch("simfleet_web.spade_server.subprocess.Popen", side_effect=popen), \
                 patch("simfleet_web.spade_server.shutil.which", return_value=None), \
                 patch("simfleet_web.spade_server.os.killpg", create=True):
                self.assertTrue(controller.start())
                first_db = Path(commands[-1][-1])
                self.assertEqual("--db", commands[-1][-2])
                self.assertTrue(first_db.exists())
                controller.stop()
                self.assertFalse(first_db.exists())
                self.assertTrue(controller.start())
                second_db = Path(commands[-1][-1])
                self.assertNotEqual(first_db, second_db)
                controller.stop()
                self.assertFalse(second_db.exists())
            self.assertEqual("user data", old_db.read_text(encoding="utf-8"))

    def test_simfleet_command_uses_current_python(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "scenario.json"
            with patch("simfleet_web.runner.sys.executable", "python-from-studio"):
                self.assertEqual(["python-from-studio", "-m", "simfleet.cli", "--autorun", "-c", str(path)],
                                 SimulationManager._command(path))

    def test_unexpected_exit_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            controller = SpadeServerController(Path(directory), Path(directory))
            process = FakeProcess()
            with patch("simfleet_web.spade_server.subprocess.Popen", return_value=process):
                self.assertTrue(controller.start())
                process.returncode = 1
                status = controller.status_payload()
                self.assertFalse(status["running"])
                self.assertIn("exited with code 1", status["last_error"])
                controller.stop()


if __name__ == "__main__":
    unittest.main()
