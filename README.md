# LTspice MCP

Local Model Context Protocol server for LTspice.

It provides:

- managed workspaces
- batch simulation through LTspice
- `.log` and `.raw` parsing
- trace export and plot rendering
- `.asc` schematic parsing and deterministic text patches
- gated macOS GUI helpers for open, run, export, and capture

## Requirements

- macOS with LTspice installed at `/Applications/LTspice.app`, or
- another platform with `LTSPICE_BIN` set to a compatible LTspice executable

The server is implemented with a macOS-first backend. The simulation core is portable by interface, but GUI automation is macOS-only.

## Install

```bash
cd /path/to/ltspice-mcp
uv sync --extra dev
```

For the optional screenshot and Accessibility-backed GUI helpers:

```bash
uv sync --extra dev --extra gui
```

## Run

```bash
uv run ltspice-mcp
```

This uses stdio transport by default.

## Codex config snippet

```toml
[mcp_servers.ltspice]
command = "uv"
args = ["run", "--directory", "/path/to/ltspice-mcp", "ltspice-mcp"]
```

## Environment

- `LTSPICE_BIN`: override the LTspice executable path
- `LTSPICE_APP`: override the macOS app bundle path
- `LTSPICE_MCP_WORK_ROOT`: override managed workspace root
- `LTSPICE_MCP_ALLOWED_ROOTS`: `:` separated roots allowed for staging or mounting
- `LTSPICE_MCP_ENABLE_GUI`: `true` to enable macOS GUI tools
- `LTSPICE_MCP_PLOT_DPI`: plot DPI, default `150`

## Tools

- `get_installation_status`
- `create_workspace`
- `stage_files`
- `write_netlist`
- `parse_schematic`
- `patch_schematic`
- `simulate`
- `get_run_summary`
- `export_trace_data`
- `render_plot`
- `list_artifacts`
- `gui_open`
- `gui_run_active`
- `gui_export_active_netlist`
- `gui_capture_plot`

## Notes

- The reliable contract is netlist-driven batch simulation.
- `.asc` schematics are supported for parsing and deterministic patching.
- Netlist export from `.asc` is attempted through PyLTSpice and otherwise fails with an explicit structured error.
- On macOS, some LTspice command-line flags discussed online are Windows-only. This server stages models into per-run directories instead of relying on those flags.
