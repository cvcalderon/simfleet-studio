from __future__ import annotations

import json
import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .configuration import POLICY_PREFIX, normalize_config


LEGACY_PREDEFINED_POLICIES = {
    POLICY_PREFIX + name for name in (
        "NearRequestBehaviour",
        "FewerCustomersRequestBehaviour",
        "FewerCustomersAndNearRequestBehaviour",
        "NearAndFewerCustomersRequestBehaviour",
    )
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Storage:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.projects_dir = self.root / "projects"
        self.runs_dir = self.root / "runs"
        self.projects_dir.mkdir(parents=True, exist_ok=True)
        self.runs_dir.mkdir(parents=True, exist_ok=True)

    def list_projects(self) -> list[dict[str, Any]]:
        projects = []
        for metadata_path in self.projects_dir.glob("*/project.json"):
            try:
                projects.append(self._read_json(metadata_path))
            except (OSError, ValueError, json.JSONDecodeError):
                continue
        return sorted(projects, key=lambda item: item.get("updated_at", ""), reverse=True)

    def create_project(self, name: str, config: dict[str, Any]) -> dict[str, Any]:
        project_id = uuid.uuid4().hex
        now = utc_now()
        metadata = {
            "id": project_id,
            "name": self._clean_name(name),
            "created_at": now,
            "updated_at": now,
        }
        directory = self.projects_dir / project_id
        directory.mkdir(parents=True)
        self._write_json(directory / "project.json", metadata)
        self._write_json(directory / "scenario.json", normalize_config(config))
        return {**metadata, "config": normalize_config(config)}

    def load_predefined_project(
        self, name: str, config: dict[str, Any]
    ) -> dict[str, Any]:
        candidates = [p for p in self.list_projects() if p.get("kind") == "predefined"]
        if candidates:
            project = self.get_project(min(candidates, key=lambda p: p.get("created_at", ""))["id"])
            if project["config"].get("fleetmanager_strategy") in LEGACY_PREDEFINED_POLICIES:
                directory = self._project_dir(project["id"])
                backup = directory / f"scenario.pre-st08-{uuid.uuid4().hex}.json"
                shutil.copy2(directory / "scenario.json", backup)
                return self.update_project(project["id"], project["name"], config)
            return project
        project = self.create_project(name, config)
        metadata = {key: value for key, value in project.items() if key != "config"}
        metadata["kind"] = "predefined"
        self._write_json(self._project_dir(project["id"]) / "project.json", metadata)
        return {**metadata, "config": project["config"]}

    def ensure_predefined_project(
        self, name: str, config: dict[str, Any]
    ) -> dict[str, Any]:
        projects = self.list_projects()
        candidates = [
            project
            for project in projects
            if project.get("kind") == "predefined" or project.get("name") == name
        ]
        if not candidates:
            project = self.create_project(name, config)
            metadata = {
                key: value for key, value in project.items() if key != "config"
            }
            metadata["kind"] = "predefined"
            directory = self._project_dir(project["id"])
            self._write_json(directory / "project.json", metadata)
            return {**metadata, "config": project["config"]}

        canonical = min(candidates, key=lambda item: item.get("created_at", ""))
        canonical_id = canonical["id"]
        canonical_directory = self._project_dir(canonical_id)
        canonical["name"] = name
        canonical["kind"] = "predefined"
        canonical["updated_at"] = utc_now()
        self._write_json(canonical_directory / "project.json", canonical)
        self._write_json(canonical_directory / "scenario.json", normalize_config(config))

        duplicate_ids = {
            project["id"] for project in candidates if project["id"] != canonical_id
        }
        if duplicate_ids:
            for status_path in self.runs_dir.glob("*/status.json"):
                try:
                    metadata = self._read_json(status_path)
                except (OSError, ValueError, json.JSONDecodeError):
                    continue
                if metadata.get("project_id") in duplicate_ids:
                    metadata["project_id"] = canonical_id
                    metadata["project_name"] = name
                    self._write_json(status_path, metadata)
            for duplicate_id in duplicate_ids:
                shutil.rmtree(self._project_dir(duplicate_id))

        return {**canonical, "config": normalize_config(config)}

    def get_project(self, project_id: str) -> dict[str, Any]:
        directory = self._project_dir(project_id)
        metadata = self._read_json(directory / "project.json")
        config = self._read_json(directory / "scenario.json")
        return {**metadata, "config": config}

    def update_project(
        self, project_id: str, name: str, config: dict[str, Any]
    ) -> dict[str, Any]:
        directory = self._project_dir(project_id)
        metadata = self._read_json(directory / "project.json")
        metadata["name"] = self._clean_name(name)
        metadata["updated_at"] = utc_now()
        self._write_json(directory / "project.json", metadata)
        self._write_json(directory / "scenario.json", normalize_config(config))
        return {**metadata, "config": normalize_config(config)}

    def delete_project(self, project_id: str) -> None:
        directory = self._project_dir(project_id)
        for path in sorted(directory.rglob("*"), reverse=True):
            if path.is_file():
                path.unlink()
            elif path.is_dir():
                path.rmdir()
        directory.rmdir()

    def delete_project_with_runs(self, project_id: str) -> int:
        self._project_dir(project_id)
        run_ids = [
            run["id"]
            for run in self.list_runs()
            if run.get("project_id") == project_id
        ]
        for run_id in run_ids:
            self.delete_run(run_id)
        self.delete_project(project_id)
        return len(run_ids)

    def create_run(
        self,
        project_id: str | None,
        config: dict[str, Any],
        project_name: str | None = None,
        scenario_name: str | None = None,
    ) -> dict[str, Any]:
        run_id = datetime.now().strftime("%Y%m%d_%H%M%S_") + uuid.uuid4().hex[:8]
        now = utc_now()
        normalized = normalize_config(config)
        metadata = {
            "id": run_id,
            "project_id": project_id,
            "project_name": project_name or self._project_name(project_id),
            "scenario_name": (
                scenario_name
                or str(normalized.get("simulation_name", "")).strip()
                or "Untitled simulation"
            ),
            "status": "starting",
            "created_at": now,
            "started_at": None,
            "finished_at": None,
            "return_code": None,
            "error": None,
        }
        directory = self.runs_dir / run_id
        directory.mkdir(parents=True)
        self._write_json(directory / "config.json", normalized)
        self._write_json(directory / "status.json", metadata)
        return metadata

    def list_runs(self) -> list[dict[str, Any]]:
        runs = []
        for status_path in self.runs_dir.glob("*/status.json"):
            try:
                runs.append(self._enrich_run(self._read_json(status_path), status_path.parent))
            except (OSError, ValueError, json.JSONDecodeError):
                continue
        return sorted(runs, key=lambda item: item.get("created_at", ""), reverse=True)

    def get_run(self, run_id: str) -> dict[str, Any]:
        directory = self.run_dir(run_id)
        return self._enrich_run(self._read_json(directory / "status.json"), directory)

    def update_run(self, run_id: str, **changes: Any) -> dict[str, Any]:
        path = self.run_dir(run_id) / "status.json"
        metadata = self._read_json(path)
        metadata.update(changes)
        self._write_json(path, metadata)
        return self._enrich_run(metadata, path.parent)

    def delete_run(self, run_id: str) -> None:
        directory = self.run_dir(run_id)
        shutil.rmtree(directory)

    def delete_all_runs(self) -> int:
        deleted = 0
        for directory in self.runs_dir.iterdir():
            if directory.is_dir():
                shutil.rmtree(directory)
                deleted += 1
            elif directory.is_file():
                directory.unlink()
        return deleted

    def run_dir(self, run_id: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", run_id):
            raise ValueError("Invalid run id.")
        directory = self.runs_dir / run_id
        if not directory.exists():
            raise FileNotFoundError(run_id)
        return directory

    def _project_dir(self, project_id: str) -> Path:
        if not re.fullmatch(r"[a-f0-9]{32}", project_id):
            raise ValueError("Invalid project id.")
        directory = self.projects_dir / project_id
        if not directory.exists():
            raise FileNotFoundError(project_id)
        return directory

    def _project_name(self, project_id: str | None) -> str:
        if not project_id:
            return "Unsaved scenario"
        try:
            return str(self.get_project(project_id).get("name") or "Untitled scenario")
        except (FileNotFoundError, ValueError, OSError, json.JSONDecodeError):
            return "Deleted scenario"

    def _enrich_run(
        self, metadata: dict[str, Any], directory: Path
    ) -> dict[str, Any]:
        enriched = dict(metadata)
        enriched.setdefault("project_name", self._project_name(enriched.get("project_id")))
        if not enriched.get("scenario_name"):
            try:
                config = self._read_json(directory / "config.json")
                enriched["scenario_name"] = (
                    str(config.get("simulation_name", "")).strip()
                    or "Untitled simulation"
                )
            except (OSError, ValueError, json.JSONDecodeError):
                enriched["scenario_name"] = "Untitled simulation"
        return enriched

    @staticmethod
    def _clean_name(name: str) -> str:
        cleaned = str(name or "").strip()
        return cleaned or "Untitled scenario"

    @staticmethod
    def _read_json(path: Path) -> dict[str, Any]:
        with path.open("r", encoding="utf-8") as handle:
            value = json.load(handle)
        if not isinstance(value, dict):
            raise ValueError(f"{path.name} must contain a JSON object.")
        return value

    @staticmethod
    def _write_json(path: Path, value: dict[str, Any]) -> None:
        temporary = path.with_suffix(path.suffix + ".tmp")
        with temporary.open("w", encoding="utf-8") as handle:
            json.dump(value, handle, indent=2, ensure_ascii=False)
        temporary.replace(path)
