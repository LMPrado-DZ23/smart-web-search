"""Entry point for ``python -m searchlight`` and the ``searchlight`` script."""

from __future__ import annotations

import argparse
from importlib.metadata import PackageNotFoundError, version

from searchlight.config import load_config
from searchlight.server import mcp
from searchlight.utils.logger import setup_logging


def _version() -> str:
    try:
        return version("searchlight-mcp")
    except PackageNotFoundError:
        return "4.1.0"


def main(argv: list[str] | None = None):
    parser = argparse.ArgumentParser(description="Run the Searchlight MCP server.")
    parser.add_argument("--version", action="version", version=f"searchlight-mcp {_version()}")
    parser.parse_args(argv)
    cfg = load_config()
    if cfg.verbose:
        setup_logging("DEBUG")
    mcp.run()


if __name__ == "__main__":
    main()
