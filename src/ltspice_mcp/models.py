"""Pydantic models used by LTspice MCP tools."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field


class InstallationStatus(BaseModel):
    platform: str
    ltspice_bin: str | None = None
    ltspice_app: str | None = None
    installed: bool
    version: str | None = None
    gui_enabled: bool
    gui_supported: bool
    pyobjc_available: bool
    accessibility_granted: bool
    supported_transports: list[str] = Field(default_factory=lambda: ["stdio"])
    notes: list[str] = Field(default_factory=list)


class WorkspaceSummary(BaseModel):
    workspace_id: str
    root: str
    managed: bool
    source_path: str | None = None
    runs_dir: str
    artifacts_dir: str


class StageFileSpec(BaseModel):
    source_path: str
    target_subdir: str | None = None


class StagedFileResult(BaseModel):
    source_path: str
    staged_path: str


class StageFilesResult(BaseModel):
    workspace_id: str
    files: list[StagedFileResult]


class WriteNetlistResult(BaseModel):
    workspace_id: str
    path: str
    bytes_written: int


class SchematicSymbol(BaseModel):
    symbol: str
    inst_name: str | None = None
    value: str | None = None
    position: tuple[int, int] | None = None
    rotation: str | None = None


class SchematicDirective(BaseModel):
    kind: Literal["directive", "comment", "text"]
    text: str
    line_number: int


class SchematicSummary(BaseModel):
    workspace_id: str
    schematic_path: str
    symbols: list[SchematicSymbol]
    directives: list[SchematicDirective]
    includes: list[str]
    net_labels: list[str]


class PatchOperation(BaseModel):
    type: Literal[
        "update_component_value",
        "update_parameter",
        "add_directive",
        "remove_directive",
        "add_include",
        "remove_include",
        "change_visible_text",
    ]
    inst_name: str | None = None
    name: str | None = None
    value: str | None = None
    text: str | None = None
    old_text: str | None = None
    new_text: str | None = None
    path: str | None = None


class PatchResult(BaseModel):
    workspace_id: str
    schematic_path: str
    applied_operations: list[str]


class ArtifactRef(BaseModel):
    kind: str
    path: str
    size_bytes: int | None = None


class MeasurementSummary(BaseModel):
    name: str
    value: str


class TraceSummary(BaseModel):
    name: str
    axis_name: str | None = None
    points: int | None = None
    step_count: int = 0
    minimum: float | None = None
    maximum: float | None = None


class RunSummary(BaseModel):
    workspace_id: str
    run_id: str
    entry_file: str
    status: Literal["ok", "error", "timeout"]
    exit_code: int | None = None
    duration_sec: float | None = None
    stdout: str | None = None
    stderr: str | None = None
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    measures: list[MeasurementSummary] = Field(default_factory=list)
    steps: list[str] = Field(default_factory=list)
    traces: list[TraceSummary] = Field(default_factory=list)
    artifacts: list[ArtifactRef] = Field(default_factory=list)


class ExportResult(BaseModel):
    workspace_id: str
    run_id: str
    format: Literal["csv", "json"]
    artifact: ArtifactRef


class PlotResult(BaseModel):
    workspace_id: str
    run_id: str
    artifact: ArtifactRef
    traces: list[str]
    x_trace: str
    step_index: int


class ArtifactList(BaseModel):
    workspace_id: str
    run_id: str | None = None
    artifacts: list[ArtifactRef]


class GuiResult(BaseModel):
    workspace_id: str
    action: str
    ok: bool
    message: str
    artifact: ArtifactRef | None = None


class TraceExportPayload(BaseModel):
    axis_name: str
    step_index: int
    points: int
    traces: dict[str, list[float]]


def artifact_from_path(path: Path, kind: str, root: Path) -> ArtifactRef:
    try:
        rel = str(path.resolve().relative_to(root.resolve()))
    except ValueError:
        rel = str(path)
    size = path.stat().st_size if path.exists() else None
    return ArtifactRef(kind=kind, path=rel, size_bytes=size)
