from __future__ import annotations

import json
import sys
import tempfile
import unittest
from io import BytesIO
from pathlib import Path

from openpyxl import load_workbook

from simfleet_web.configuration import default_config, predefined_config
from simfleet_web.results import (
    build_results_workbook, WorkbookUnavailable,
    metrics_summary,
    results_workbook_filename,
)
from simfleet_web.runner import SimulationManager
from simfleet_web.storage import Storage


class StorageAndResultsTests(unittest.TestCase):
    def test_project_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            storage = Storage(Path(directory))
            project = storage.create_project("Demo", default_config())
            loaded = storage.get_project(project["id"])
            self.assertEqual("Demo", loaded["name"])
            self.assertEqual("", loaded["config"]["simulation_name"])

            loaded["config"]["custom_field"] = "preserved"
            storage.update_project(project["id"], "Updated", loaded["config"])
            updated = storage.get_project(project["id"])
            self.assertEqual("Updated", updated["name"])
            self.assertEqual("preserved", updated["config"]["custom_field"])

    def test_metrics_are_read_without_deleting_sources(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            run_dir = Path(directory)
            taxi_path = run_dir / "simfleet_metrics_taxi.json"
            taxi_path.write_text(
                json.dumps(
                    {
                        "GeneralMetrics": {"Avg Total Distance": "20"},
                        "ElectricTaxiAgent": {
                            "0": {"name": "taxi1", "assignments": 2}
                        },
                    }
                ),
                encoding="utf-8",
            )
            summary = metrics_summary(run_dir)
            self.assertEqual("taxi1", summary["transports"][0]["name"])
            self.assertTrue(taxi_path.exists())

    def test_legacy_excel_results_are_not_exported(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            run_dir = Path(directory)
            (run_dir / "status.json").write_text(
                json.dumps(
                    {
                        "id": "run-1",
                        "project_name": "Valencia logistics",
                        "scenario_name": "Delivery demo",
                        "status": "completed",
                        "created_at": "2026-06-15T10:00:00+00:00",
                    }
                ),
                encoding="utf-8",
            )
            (run_dir / "config.json").write_text(
                json.dumps(
                    {
                        "simulation_name": "Delivery demo",
                        "max_time": 200,
                        "route_host": "http://router.project-osrm.org/",
                    }
                ),
                encoding="utf-8",
            )
            (run_dir / "simfleet_metrics_taxi.json").write_text(
                json.dumps(
                    {
                        "GeneralMetrics": {"Avg Total Distance": "1250.5"},
                        "ElectricTaxiAgent": {
                            "0": {
                                "name": "=unsafe@localhost",
                                "class_type": "TaxiAgent",
                                "assignments": 2,
                                "total_distance": 1500.25,
                                "customer_total_distance": 900.5,
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            (run_dir / "simfleet_metrics_taxicustomer.json").write_text(
                json.dumps(
                    {
                        "GeneralMetrics": {
                            "Avg Waiting Time": "12.5",
                            "Avg Total Time": "30.25",
                        },
                        "TaxiCustomerAgent": {
                            "0": {
                                "name": "customer1@localhost",
                                "class_type": "TaxiCustomerAgent",
                                "waiting_time": 12.5,
                                "total_time": 30.25,
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )

            with self.assertRaises(WorkbookUnavailable):
                build_results_workbook(run_dir)
            self.assertTrue(results_workbook_filename(run_dir).endswith('.xlsx'))

    def test_run_deletion_removes_all_run_files(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            storage = Storage(Path(directory))
            first = storage.create_run(None, default_config())
            second = storage.create_run(None, default_config())
            (storage.run_dir(first["id"]) / "artifact.txt").write_text(
                "result", encoding="utf-8"
            )

            storage.delete_run(first["id"])
            self.assertFalse((storage.runs_dir / first["id"]).exists())
            self.assertEqual(1, storage.delete_all_runs())
            self.assertFalse((storage.runs_dir / second["id"]).exists())

    def test_run_keeps_scenario_labels(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            storage = Storage(Path(directory))
            config = default_config()
            config["simulation_name"] = "Madrid delivery"
            run = storage.create_run(
                None,
                config,
                project_name="Manual scenario",
                scenario_name="Madrid delivery",
            )
            loaded = storage.get_run(run["id"])
            self.assertEqual("Manual scenario", loaded["project_name"])
            self.assertEqual("Madrid delivery", loaded["scenario_name"])

    def test_frozen_application_uses_simfleet_worker(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            package_dir = Path(directory)
            original_frozen = getattr(sys, "frozen", None)
            original_executable = sys.executable
            try:
                sys.frozen = True
                sys.executable = str(package_dir / "SimFleetStudio.exe")
                config_path = package_dir / "config.json"
                self.assertEqual(
                    [str(package_dir.resolve() / "SimFleetWorker.exe"), "simfleet", "--autorun", "-c", str(config_path)],
                    SimulationManager._command(config_path),
                )
            finally:
                sys.executable = original_executable
                if original_frozen is None:
                    del sys.frozen
                else:
                    sys.frozen = original_frozen

    def test_predefined_project_is_consolidated_and_runs_are_reassigned(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            storage = Storage(Path(directory))
            first = storage.create_project(
                "Predefined Valencia scenario", predefined_config()
            )
            second = storage.create_project(
                "Predefined Valencia scenario", predefined_config()
            )
            run = storage.create_run(second["id"], predefined_config())

            canonical = storage.ensure_predefined_project(
                "Predefined Valencia scenario", predefined_config()
            )

            projects = storage.list_projects()
            self.assertEqual(1, len(projects))
            self.assertEqual("predefined", projects[0]["kind"])
            self.assertEqual(first["id"], canonical["id"])
            self.assertEqual(first["id"], storage.get_run(run["id"])["project_id"])

    def test_project_deletion_also_deletes_related_runs(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            storage = Storage(Path(directory))
            project = storage.create_project("Scenario", default_config())
            related = storage.create_run(project["id"], default_config())
            unrelated = storage.create_run(None, default_config())

            deleted_runs = storage.delete_project_with_runs(project["id"])

            self.assertEqual(1, deleted_runs)
            self.assertFalse((storage.projects_dir / project["id"]).exists())
            self.assertFalse((storage.runs_dir / related["id"]).exists())
            self.assertTrue((storage.runs_dir / unrelated["id"]).exists())


if __name__ == "__main__":
    unittest.main()
