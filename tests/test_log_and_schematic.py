from pathlib import Path

from ltspice_mcp.models import PatchOperation
from ltspice_mcp.parsing import apply_patch_operations, parse_log, parse_schematic_file


def test_parse_log_extracts_messages(tmp_path: Path) -> None:
    log_path = tmp_path / "run.log"
    log_path.write_text(
        "LTspice 17.2.4 for MacOS\n"
        "Warning: singular matrix\n"
        "Fatal Error: device missing\n"
        "vmax: 4.23\n",
        encoding="utf-8",
    )
    errors, warnings, measures = parse_log(log_path)
    assert errors == ["Fatal Error: device missing"]
    assert warnings == ["Warning: singular matrix"]
    assert measures[0].name == "vmax"


def test_parse_and_patch_schematic(fixture_dir: Path, tmp_path: Path) -> None:
    asc_path = tmp_path / "sample.asc"
    asc_path.write_text((fixture_dir / "sample.asc").read_text(encoding="utf-8"), encoding="utf-8")

    summary = parse_schematic_file("ws1", "sample.asc", asc_path)
    assert summary.includes == ["models/opamp.lib"]
    assert "0" in summary.net_labels
    assert summary.symbols[0].inst_name == "R1"

    result = apply_patch_operations(
        "ws1",
        "sample.asc",
        asc_path,
        [
            PatchOperation(type="update_component_value", inst_name="R1", value="2k"),
            PatchOperation(type="update_parameter", name="gain", value="9"),
            PatchOperation(
                type="change_visible_text", old_text="Visible note", new_text="Updated note"
            ),
            PatchOperation(type="add_directive", text=".ac dec 10 1 1e6"),
        ],
    )
    assert len(result.applied_operations) == 4
    patched = asc_path.read_text(encoding="utf-8")
    assert "SYMATTR Value 2k" in patched
    assert "!.param gain=9" in patched
    assert "Updated note" in patched
    assert "!.ac dec 10 1 1e6" in patched
