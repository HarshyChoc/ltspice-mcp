"""Best-effort macOS LTspice GUI automation."""

from __future__ import annotations

import subprocess

from ..config import AppConfig, installation_status
from ..errors import ToolExecutionError, UnsupportedFeatureError
from ..models import GuiResult, artifact_from_path
from ..runner import LTSpiceRunner
from ..workspace import WorkspaceStore
from .base import GuiAdapter


class MacOSGuiAdapter(GuiAdapter):
    def __init__(
        self, config: AppConfig, workspace_store: WorkspaceStore, runner: LTSpiceRunner
    ) -> None:
        self.config = config
        self.workspace_store = workspace_store
        self.runner = runner

    def _ensure_gui_enabled(self) -> None:
        if not self.config.gui_supported:
            raise UnsupportedFeatureError(
                "GUI automation is only supported on macOS with LTspice.app."
            )
        if not self.config.gui_enabled:
            raise UnsupportedFeatureError(
                "GUI automation is disabled. Set LTSPICE_MCP_ENABLE_GUI=true to enable it."
            )

    def _run_osascript(self, *lines: str) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(
            ["osascript", *sum((["-e", line] for line in lines), [])],
            capture_output=True,
            check=False,
        )

    def _accessibility_granted(self) -> bool:
        probe = self._run_osascript('tell application "System Events" to get name of first process')
        return probe.returncode == 0

    def installation_status(self):
        return installation_status(self.config, accessibility_granted=self._accessibility_granted())

    def open_document(self, workspace_id: str, path_value: str) -> GuiResult:
        self._ensure_gui_enabled()
        workspace = self.workspace_store.get_workspace(workspace_id)
        path_obj = self.workspace_store.resolve_workspace_path(workspace, path_value)
        subprocess.run(["open", "-a", str(self.config.ltspice_app), str(path_obj)], check=True)
        self.workspace_store.set_active_document(workspace_id, str(path_obj))
        return GuiResult(
            workspace_id=workspace_id,
            action="gui_open",
            ok=True,
            message=f"Opened {path_obj.name} in LTspice.",
        )

    def run_active_document(self, workspace_id: str) -> GuiResult:
        self._ensure_gui_enabled()
        probe = self._run_osascript(
            'tell application "LTspice" to activate',
            'tell application "System Events" to keystroke "r" using command down',
        )
        if probe.returncode != 0:
            raise ToolExecutionError(
                "Failed to trigger LTspice run through macOS GUI automation.",
                details={"stderr": probe.stderr.decode("utf-8", errors="replace")},
            )
        return GuiResult(
            workspace_id=workspace_id,
            action="gui_run_active",
            ok=True,
            message="Triggered Command-R in LTspice.",
        )

    def export_active_netlist(self, workspace_id: str, target_name: str) -> GuiResult:
        self._ensure_gui_enabled()
        workspace = self.workspace_store.get_workspace(workspace_id)
        active_document = self.workspace_store.get_active_document(workspace_id)
        target = workspace.root / target_name
        if active_document.suffix.lower() in {".cir", ".net"}:
            target.write_bytes(active_document.read_bytes())
        elif active_document.suffix.lower() == ".asc":
            run_dir = workspace.artifacts_dir / "gui-export"
            run_dir.mkdir(parents=True, exist_ok=True)
            exported = self.runner._export_netlist_from_asc(active_document, run_dir)
            target.write_bytes(exported.read_bytes())
        else:
            raise UnsupportedFeatureError(
                "Only .asc, .cir, and .net documents can be exported as netlists."
            )
        artifact = artifact_from_path(target, "netlist", workspace.root)
        return GuiResult(
            workspace_id=workspace_id,
            action="gui_export_active_netlist",
            ok=True,
            message=f"Exported active document netlist to {artifact.path}.",
            artifact=artifact,
        )

    def capture_plot(self, workspace_id: str, label: str | None = None) -> GuiResult:
        self._ensure_gui_enabled()
        workspace = self.workspace_store.get_workspace(workspace_id)
        name = label or "ltspice-capture"
        output_path = workspace.artifacts_dir / f"{name}.png"

        if self.config.pyobjc_available:
            try:  # pragma: no cover - depends on optional framework
                import Quartz

                windows = Quartz.CGWindowListCopyWindowInfo(
                    Quartz.kCGWindowListOptionOnScreenOnly,
                    Quartz.kCGNullWindowID,
                )
                target = next(
                    (
                        window
                        for window in windows
                        if window.get("kCGWindowOwnerName") == "LTspice"
                        and window.get("kCGWindowBounds")
                    ),
                    None,
                )
                if target:
                    bounds = target["kCGWindowBounds"]
                    rect = ",".join(
                        str(int(bounds[key]))
                        for key in ("X", "Y", "Width", "Height")
                    )
                    subprocess.run(
                        ["screencapture", "-x", "-R", rect, str(output_path)], check=True
                    )
                else:
                    subprocess.run(["screencapture", "-x", str(output_path)], check=True)
            except Exception as exc:
                raise ToolExecutionError(
                    "Failed to capture LTspice screenshot.", details={"error": str(exc)}
                ) from exc
        else:
            subprocess.run(["screencapture", "-x", str(output_path)], check=True)

        artifact = artifact_from_path(output_path, "png", workspace.root)
        return GuiResult(
            workspace_id=workspace_id,
            action="gui_capture_plot",
            ok=True,
            message=f"Captured LTspice screenshot to {artifact.path}.",
            artifact=artifact,
        )
