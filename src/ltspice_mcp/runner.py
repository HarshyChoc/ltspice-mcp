"""LTspice batch runner and run summarization."""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

from .config import AppConfig
from .errors import ToolExecutionError, UnsupportedFeatureError, ValidationError
from .io_utils import read_text_auto, safe_relpath, unique_suffix, write_text
from .models import RunSummary, artifact_from_path
from .parsing import INCLUDE_RE, parse_log, summarize_raw
from .workspace import Workspace, WorkspaceStore


class LTSpiceRunner:
    def __init__(self, config: AppConfig, workspace_store: WorkspaceStore) -> None:
        self.config = config
        self.workspace_store = workspace_store

    def _require_binary(self) -> Path:
        if not self.config.ltspice_bin or not self.config.ltspice_bin.exists():
            raise UnsupportedFeatureError("LTspice executable is not available on this machine.")
        return self.config.ltspice_bin

    def _stage_with_includes(
        self,
        source_file: Path,
        source_root: Path,
        run_dir: Path,
        seen: dict[Path, Path] | None = None,
    ) -> Path:
        seen = seen or {}
        source_file = source_file.resolve()
        if source_file in seen:
            return seen[source_file]

        if source_file.is_relative_to(source_root):
            staged_path = run_dir / source_file.relative_to(source_root)
        else:
            staged_path = (
                run_dir / "external" / f"{unique_suffix(str(source_file))}-{source_file.name}"
            )

        seen[source_file] = staged_path
        text = read_text_auto(source_file)
        parent = source_file.parent
        rewritten = []

        for line in text.splitlines():
            match = INCLUDE_RE.match(line)
            if not match:
                rewritten.append(line)
                continue
            include_target = match.group(2).strip().strip('"')
            include_path = Path(include_target).expanduser()
            if not include_path.is_absolute():
                include_path = (parent / include_path).resolve()
            if not include_path.exists():
                raise ValidationError(
                    "Referenced include file does not exist.",
                    details={"include": include_target, "source_file": str(source_file)},
                )
            staged_include = self._stage_with_includes(include_path, source_root, run_dir, seen)
            relative = Path(os.path.relpath(staged_include, start=staged_path.parent))
            rewritten.append(f'.{match.group(1).lower()} "{relative.as_posix()}"')

        write_text(staged_path, "\n".join(rewritten))
        return staged_path

    def _export_netlist_from_asc(self, schematic_path: Path, run_dir: Path) -> Path:
        if self.config.platform_name == "darwin":
            raise UnsupportedFeatureError(
                (
                    "Native macOS LTspice cannot export a netlist from .asc "
                    "through PyLTSpice. Provide a .cir/.net file or export "
                    "the netlist manually from LTspice."
                ),
                details={"schematic_path": str(schematic_path)},
            )
        try:
            from PyLTSpice import SimRunner
        except Exception as exc:  # pragma: no cover - dependency issue
            raise ToolExecutionError(
                "PyLTSpice is required to export a netlist from .asc.", details={"error": str(exc)}
            ) from exc

        try:
            runner = SimRunner(output_folder=str(run_dir), verbose=False)
            runner.create_netlist(str(schematic_path))
        except Exception as exc:
            raise ToolExecutionError(
                (
                    "Failed to export a netlist from the .asc schematic. "
                    "Provide a .cir/.net file or use LTspice manually to "
                    "export the netlist."
                ),
                details={"schematic_path": str(schematic_path), "error": str(exc)},
            ) from exc

        candidates = sorted(run_dir.glob(f"{schematic_path.stem}*.net"))
        if not candidates:
            raise ToolExecutionError(
                "PyLTSpice did not produce a .net file for the schematic.",
                details={"schematic_path": str(schematic_path)},
            )
        return candidates[0]

    def simulate(
        self,
        workspace_id: str,
        entry_file: str,
        *,
        timeout_sec: float = 60.0,
    ) -> RunSummary:
        binary = self._require_binary()
        workspace = self.workspace_store.get_workspace(workspace_id)
        entry_path = self.workspace_store.resolve_workspace_path(workspace, entry_file)
        if not entry_path.exists() or not entry_path.is_file():
            raise ValidationError(
                "entry_file must point to a file inside the workspace.",
                details={"entry_file": entry_file},
            )

        run_id, run_dir = self.workspace_store.create_run_dir(workspace)
        if entry_path.suffix.lower() == ".asc":
            staged_entry = self._export_netlist_from_asc(entry_path, run_dir)
        else:
            staged_entry = self._stage_with_includes(entry_path, workspace.root, run_dir)

        start = time.monotonic()
        try:
            completed = subprocess.run(
                [str(binary), "-b", str(staged_entry)],
                cwd=run_dir,
                capture_output=True,
                timeout=timeout_sec,
                check=False,
            )
            status = "ok" if completed.returncode == 0 else "error"
            exit_code = completed.returncode
            stdout = completed.stdout.decode("utf-8", errors="replace") or None
            stderr = completed.stderr.decode("utf-8", errors="replace") or None
        except subprocess.TimeoutExpired as exc:
            status = "timeout"
            exit_code = None
            stdout = exc.stdout.decode("utf-8", errors="replace") if exc.stdout else None
            stderr = exc.stderr.decode("utf-8", errors="replace") if exc.stderr else None

        duration = round(time.monotonic() - start, 3)
        log_path = run_dir / f"{staged_entry.stem}.log"
        raw_path = run_dir / f"{staged_entry.stem}.raw"
        errors, warnings, measures = parse_log(log_path)
        steps, traces = summarize_raw(raw_path) if raw_path.exists() else ([], [])
        artifacts = [
            artifact_from_path(path, path.suffix.lstrip(".") or "file", workspace.root)
            for path in sorted(run_dir.glob("*"))
            if path.is_file()
        ]
        if status == "timeout":
            errors.append(f"Simulation timed out after {timeout_sec} seconds.")
        return RunSummary(
            workspace_id=workspace.workspace_id,
            run_id=run_id,
            entry_file=safe_relpath(entry_path, workspace.root),
            status=status,
            exit_code=exit_code,
            duration_sec=duration,
            stdout=stdout,
            stderr=stderr,
            errors=errors,
            warnings=warnings,
            measures=measures,
            steps=steps,
            traces=traces,
            artifacts=artifacts,
        )

    def get_run_paths(self, workspace: Workspace, run_id: str) -> tuple[Path, Path | None]:
        run_dir = workspace.runs_dir / run_id
        if not run_dir.exists():
            raise ValidationError("Unknown run_id.", details={"run_id": run_id})
        raw_files = sorted(run_dir.glob("*.raw"))
        if not raw_files:
            return run_dir, None
        preferred = next((path for path in raw_files if not path.stem.endswith(".op")), None)
        return run_dir, preferred or raw_files[0]
