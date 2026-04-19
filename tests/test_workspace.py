from pathlib import Path

from ltspice_mcp.config import AppConfig
from ltspice_mcp.workspace import WorkspaceStore


def test_create_workspace_and_write_netlist(tmp_path: Path) -> None:
    config = AppConfig(
        platform_name="darwin",
        ltspice_bin=None,
        ltspice_app=None,
        work_root=tmp_path / "workspaces",
        state_root=tmp_path / "state",
        gui_enabled=False,
        plot_dpi=150,
        allowed_roots=(tmp_path,),
        pyobjc_available=False,
    )
    store = WorkspaceStore(config)
    workspace = store.create_workspace("Demo")
    assert workspace.managed is True
    result = store.write_netlist(
        workspace.workspace_id,
        "demo.cir",
        "* test\nR1 in out 1k\n.end",
    )
    assert result.path == "demo.cir"
    listed = store.list_artifacts(workspace.workspace_id)
    assert any(item.path.endswith("workspace.json") for item in listed.artifacts)
