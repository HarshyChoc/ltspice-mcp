from pathlib import Path

import pytest

from ltspice_mcp.config import load_config
from ltspice_mcp.runner import LTSpiceRunner
from ltspice_mcp.workspace import WorkspaceStore


@pytest.mark.integration
def test_batch_simulation_runs_if_ltspice_is_installed(fixture_dir: Path) -> None:
    config = load_config()
    if not config.ltspice_bin or not config.ltspice_bin.exists():
        pytest.skip("LTspice binary not available")

    store = WorkspaceStore(config)
    workspace = store.create_workspace("integration-test")
    store.stage_files(
        workspace.workspace_id,
        [{"source_path": str(fixture_dir / "simple_tran.cir")}],
    )
    runner = LTSpiceRunner(config, store)
    summary = runner.simulate(workspace.workspace_id, "simple_tran.cir", timeout_sec=30.0)
    assert summary.status == "ok"
    assert any(artifact.path.endswith(".raw") for artifact in summary.artifacts)
    assert any(trace.name.lower() == "v(out)" for trace in summary.traces)
