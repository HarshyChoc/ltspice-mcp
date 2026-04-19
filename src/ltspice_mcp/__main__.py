"""CLI entrypoint for LTspice MCP."""

from __future__ import annotations

import argparse

from .server import mcp


def main() -> None:
    parser = argparse.ArgumentParser(description="LTspice MCP server")
    parser.add_argument(
        "--transport",
        default="stdio",
        choices=["stdio"],
        help="Transport to run. stdio is the only supported transport in this build.",
    )
    parser.parse_args()
    mcp.run()


if __name__ == "__main__":
    main()
