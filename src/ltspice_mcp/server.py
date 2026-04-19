"""MCP tool surface for LTspice MCP."""

from __future__ import annotations

import logging

from mcp.server.fastmcp import FastMCP

from .config import load_config
from .gui import MacOSGuiAdapter
from .models import (
    ExportResult,
    PatchOperation,
    PlotResult,
    RunSummary,
    StageFileSpec,
    artifact_from_path,
)
from .parsing import (
    apply_patch_operations,
    parse_log,
    parse_schematic_file,
    summarize_raw,
)
from .parsing import (
    export_trace_data as export_trace_payload,
)
from .plotting import render_plot as render_raw_plot
from .runner import LTSpiceRunner
from .workspace import WorkspaceStore

logging.getLogger("PyLTSpice").setLevel(logging.WARNING)
logging.getLogger("spicelib").setLevel(logging.WARNING)

config = load_config()
workspace_store = WorkspaceStore(config)
runner = LTSpiceRunner(config, workspace_store)
gui = MacOSGuiAdapter(config, workspace_store, runner)
mcp = FastMCP("ltspice-mcp", json_response=True)


@mcp.tool()
def get_installation_status():
    """Return LTspice installation and capability status."""
    return gui.installation_status()


@mcp.tool()
def create_workspace(name: str, source_path: str | None = None):
    """Create a managed workspace or mount an existing project directory."""
    return workspace_store.create_workspace(name, source_path)


@mcp.tool()
def stage_files(workspace_id: str, files: list[StageFileSpec]):
    """Copy one or more local files into the workspace."""
    return workspace_store.stage_files(workspace_id, files)


@mcp.tool()
def write_netlist(workspace_id: str, filename: str, content: str):
    """Write a netlist or library file inside the workspace."""
    return workspace_store.write_netlist(workspace_id, filename, content)


@mcp.tool()
def parse_schematic(workspace_id: str, schematic_path: str):
    """Parse a text LTspice schematic (.asc) and summarize symbols and directives."""
    workspace = workspace_store.get_workspace(workspace_id)
    absolute = workspace_store.resolve_workspace_path(workspace, schematic_path)
    return parse_schematic_file(workspace_id, schematic_path, absolute)


@mcp.tool()
def patch_schematic(
    workspace_id: str,
    schematic_path: str,
    operations: list[PatchOperation],
):
    """Apply deterministic text patches to a schematic."""
    workspace = workspace_store.get_workspace(workspace_id)
    absolute = workspace_store.resolve_workspace_path(workspace, schematic_path)
    return apply_patch_operations(workspace_id, schematic_path, absolute, operations)


@mcp.tool()
def simulate(workspace_id: str, entry_file: str, timeout_sec: float = 60.0):
    """Run LTspice in batch mode for a workspace entry file."""
    return runner.simulate(workspace_id, entry_file, timeout_sec=timeout_sec)


@mcp.tool()
def get_run_summary(workspace_id: str, run_id: str):
    """Re-summarize an existing run from its log and RAW artifacts."""
    workspace = workspace_store.get_workspace(workspace_id)
    run_dir, raw_path = runner.get_run_paths(workspace, run_id)
    log_files = sorted(run_dir.glob("*.log"))
    entry_candidates = [
        artifact.name for artifact in run_dir.iterdir() if artifact.suffix in {".cir", ".net"}
    ]

    errors, warnings, measures = parse_log(log_files[0]) if log_files else ([], [], [])
    steps, traces = summarize_raw(raw_path) if raw_path else ([], [])
    artifacts = [
        artifact_from_path(path, path.suffix.lstrip(".") or "file", workspace.root)
        for path in sorted(run_dir.glob("*"))
        if path.is_file()
    ]
    return RunSummary(
        workspace_id=workspace_id,
        run_id=run_id,
        entry_file=entry_candidates[0] if entry_candidates else run_dir.name,
        status="ok" if not errors else "error",
        errors=errors,
        warnings=warnings,
        measures=measures,
        steps=steps,
        traces=traces,
        artifacts=artifacts,
    )


@mcp.tool()
def export_trace_data(workspace_id: str, run_id: str, traces: list[str], format: str = "csv"):
    """Export selected traces from a RAW file to csv or json."""
    workspace = workspace_store.get_workspace(workspace_id)
    run_dir, raw_path = runner.get_run_paths(workspace, run_id)
    if raw_path is None:
        raise FileNotFoundError("Run has no RAW artifact.")
    output_path = workspace.artifacts_dir / f"{run_id}-traces.{format}"
    export_trace_payload(raw_path, traces, format, output_path)
    return ExportResult(
        workspace_id=workspace_id,
        run_id=run_id,
        format=format,
        artifact=artifact_from_path(output_path, format, workspace.root),
    )


@mcp.tool()
def render_plot(
    workspace_id: str,
    run_id: str,
    traces: list[str],
    x_trace: str | None = None,
    step_index: int = 0,
):
    """Render a PNG plot from selected traces in a RAW file."""
    workspace = workspace_store.get_workspace(workspace_id)
    _run_dir, raw_path = runner.get_run_paths(workspace, run_id)
    if raw_path is None:
        raise FileNotFoundError("Run has no RAW artifact.")
    output_path = workspace.artifacts_dir / f"{run_id}-plot.png"
    resolved_x, resolved_step = render_raw_plot(
        raw_path,
        traces,
        output_path,
        x_trace=x_trace,
        step_index=step_index,
        dpi=config.plot_dpi,
    )

    return PlotResult(
        workspace_id=workspace_id,
        run_id=run_id,
        artifact=artifact_from_path(output_path, "png", workspace.root),
        traces=traces,
        x_trace=resolved_x,
        step_index=resolved_step,
    )


@mcp.tool()
def list_artifacts(workspace_id: str, run_id: str | None = None):
    """List known workspace or run artifacts."""
    return workspace_store.list_artifacts(workspace_id, run_id)


@mcp.tool()
def gui_open(workspace_id: str, path: str):
    """Open a workspace document in LTspice.app and track it as the active GUI document."""
    return gui.open_document(workspace_id, path)


@mcp.tool()
def gui_run_active(workspace_id: str):
    """Trigger Command-R in LTspice for the active GUI document."""
    return gui.run_active_document(workspace_id)


@mcp.tool()
def gui_export_active_netlist(workspace_id: str, target_name: str = "exported.net"):
    """Export or derive a netlist from the tracked active GUI document."""
    return gui.export_active_netlist(workspace_id, target_name)


@mcp.tool()
def gui_capture_plot(workspace_id: str, label: str | None = None):
    """Capture a best-effort LTspice screenshot."""
    return gui.capture_plot(workspace_id, label)
