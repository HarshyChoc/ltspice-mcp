"""Managed LTspice workspaces and artifact tracking."""

from __future__ import annotations

import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path

from .config import AppConfig
from .errors import ValidationError
from .io_utils import (
    assert_within,
    ensure_dir,
    is_relative_to,
    read_json,
    safe_relpath,
    slugify,
    write_json,
    write_text,
)
from .models import (
    ArtifactList,
    ArtifactRef,
    StagedFileResult,
    StageFileSpec,
    StageFilesResult,
    WorkspaceSummary,
    WriteNetlistResult,
    artifact_from_path,
)


@dataclass(slots=True)
class Workspace:
    workspace_id: str
    root: Path
    managed: bool
    source_path: Path | None

    @property
    def metadata_dir(self) -> Path:
        return self.root / ".ltspice-mcp"

    @property
    def runs_dir(self) -> Path:
        return self.metadata_dir / "runs"

    @property
    def artifacts_dir(self) -> Path:
        return self.metadata_dir / "artifacts"

    @property
    def state_path(self) -> Path:
        return self.metadata_dir / "workspace.json"


class WorkspaceStore:
    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self.registry_path = config.state_root / "workspaces.json"

    def _load_registry(self) -> dict[str, dict[str, str | bool | None]]:
        return read_json(self.registry_path, {})

    def _save_registry(self, registry: dict[str, dict[str, str | bool | None]]) -> None:
        write_json(self.registry_path, registry)

    def _is_path_allowed(self, path: Path) -> bool:
        resolved = path.expanduser().resolve()
        return any(is_relative_to(resolved, root) for root in self.config.allowed_roots)

    def _workspace_from_record(
        self, workspace_id: str, record: dict[str, str | bool | None]
    ) -> Workspace:
        return Workspace(
            workspace_id=workspace_id,
            root=Path(str(record["root"])).expanduser().resolve(),
            managed=bool(record["managed"]),
            source_path=Path(str(record["source_path"])).expanduser().resolve()
            if record.get("source_path")
            else None,
        )

    def create_workspace(self, name: str, source_path: str | None = None) -> WorkspaceSummary:
        if source_path:
            root = Path(source_path).expanduser().resolve()
            if not root.exists() or not root.is_dir():
                raise ValidationError(
                    "source_path must be an existing directory.",
                    details={"source_path": source_path},
                )
            if not self._is_path_allowed(root):
                raise ValidationError(
                    "source_path is outside the allowed roots.",
                    details={"source_path": source_path},
                )
            managed = False
        else:
            root_id = uuid.uuid4().hex[:10]
            root = self.config.work_root / f"{slugify(name)}-{root_id}"
            ensure_dir(root)
            managed = True

        workspace_id = uuid.uuid4().hex[:10]
        workspace = Workspace(
            workspace_id=workspace_id,
            root=root,
            managed=managed,
            source_path=root if not managed else None,
        )
        ensure_dir(workspace.metadata_dir)
        ensure_dir(workspace.runs_dir)
        ensure_dir(workspace.artifacts_dir)
        write_json(
            workspace.state_path,
            {
                "workspace_id": workspace_id,
                "root": str(workspace.root),
                "managed": managed,
                "source_path": str(root) if not managed else None,
                "gui_state": {},
            },
        )
        registry = self._load_registry()
        registry[workspace_id] = {
            "root": str(workspace.root),
            "managed": managed,
            "source_path": str(root) if not managed else None,
        }
        self._save_registry(registry)
        return self.describe(workspace)

    def get_workspace(self, workspace_id: str) -> Workspace:
        registry = self._load_registry()
        record = registry.get(workspace_id)
        if not record:
            raise ValidationError("Unknown workspace_id.", details={"workspace_id": workspace_id})
        workspace = self._workspace_from_record(workspace_id, record)
        ensure_dir(workspace.metadata_dir)
        ensure_dir(workspace.runs_dir)
        ensure_dir(workspace.artifacts_dir)
        return workspace

    def describe(self, workspace: Workspace) -> WorkspaceSummary:
        return WorkspaceSummary(
            workspace_id=workspace.workspace_id,
            root=str(workspace.root),
            managed=workspace.managed,
            source_path=str(workspace.source_path) if workspace.source_path else None,
            runs_dir=str(workspace.runs_dir),
            artifacts_dir=str(workspace.artifacts_dir),
        )

    def resolve_workspace_path(self, workspace: Workspace, path_value: str) -> Path:
        candidate = Path(path_value)
        if candidate.is_absolute():
            resolved = candidate.expanduser().resolve()
        else:
            resolved = (workspace.root / candidate).expanduser().resolve()
        assert_within(resolved, workspace.root, label="workspace path")
        return resolved

    def stage_files(self, workspace_id: str, files: list[StageFileSpec]) -> StageFilesResult:
        workspace = self.get_workspace(workspace_id)
        staged: list[StagedFileResult] = []
        specs = [
            spec if isinstance(spec, StageFileSpec) else StageFileSpec.model_validate(spec)
            for spec in files
        ]
        for spec in specs:
            src = Path(spec.source_path).expanduser().resolve()
            if not src.exists() or not src.is_file():
                raise ValidationError(
                    "stage_files requires existing files.",
                    details={"source_path": spec.source_path},
                )
            if not self._is_path_allowed(src):
                raise ValidationError(
                    "source_path is outside the allowed roots.",
                    details={"source_path": spec.source_path},
                )
            target_dir = workspace.root / (spec.target_subdir or "")
            assert_within(target_dir.resolve(), workspace.root, label="target directory")
            ensure_dir(target_dir)
            dest = target_dir / src.name
            shutil.copy2(src, dest)
            staged.append(
                StagedFileResult(
                    source_path=str(src),
                    staged_path=safe_relpath(dest, workspace.root),
                )
            )
        return StageFilesResult(workspace_id=workspace_id, files=staged)

    def write_netlist(self, workspace_id: str, filename: str, content: str) -> WriteNetlistResult:
        workspace = self.get_workspace(workspace_id)
        if not filename.endswith((".cir", ".net", ".sp", ".lib")):
            raise ValidationError(
                "filename must end in .cir, .net, .sp, or .lib.", details={"filename": filename}
            )
        target = self.resolve_workspace_path(workspace, filename)
        ensure_dir(target.parent)
        write_text(target, content)
        return WriteNetlistResult(
            workspace_id=workspace_id,
            path=safe_relpath(target, workspace.root),
            bytes_written=target.stat().st_size,
        )

    def create_run_dir(self, workspace: Workspace) -> tuple[str, Path]:
        run_id = uuid.uuid4().hex[:10]
        run_dir = ensure_dir(workspace.runs_dir / run_id)
        return run_id, run_dir

    def list_artifacts(self, workspace_id: str, run_id: str | None = None) -> ArtifactList:
        workspace = self.get_workspace(workspace_id)
        if run_id:
            base = self.resolve_workspace_path(workspace, f".ltspice-mcp/runs/{run_id}")
            if not base.exists():
                raise ValidationError("Unknown run_id.", details={"run_id": run_id})
        else:
            base = workspace.metadata_dir
        artifacts: list[ArtifactRef] = []
        for file_path in sorted(path for path in base.rglob("*") if path.is_file()):
            kind = file_path.suffix.lstrip(".") or "file"
            artifacts.append(artifact_from_path(file_path, kind=kind, root=workspace.root))
        return ArtifactList(workspace_id=workspace_id, run_id=run_id, artifacts=artifacts)

    def load_gui_state(self, workspace: Workspace) -> dict[str, str]:
        state = read_json(workspace.state_path, {})
        return dict(state.get("gui_state", {}))

    def save_gui_state(self, workspace: Workspace, gui_state: dict[str, str]) -> None:
        current = read_json(workspace.state_path, {})
        current["gui_state"] = gui_state
        write_json(workspace.state_path, current)

    def set_active_document(self, workspace_id: str, path_value: str) -> None:
        workspace = self.get_workspace(workspace_id)
        resolved = self.resolve_workspace_path(workspace, path_value)
        state = self.load_gui_state(workspace)
        state["active_document"] = str(resolved)
        self.save_gui_state(workspace, state)

    def get_active_document(self, workspace_id: str) -> Path:
        workspace = self.get_workspace(workspace_id)
        state = self.load_gui_state(workspace)
        active = state.get("active_document")
        if not active:
            raise ValidationError("No active LTspice document is tracked for this workspace.")
        resolved = Path(active).expanduser().resolve()
        assert_within(resolved, workspace.root, label="active document")
        return resolved
