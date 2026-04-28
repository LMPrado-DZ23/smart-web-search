"""Entry point for python -m searchlight."""

from searchlight.config import load_config
from searchlight.server import mcp
from searchlight.utils.logger import setup_logging


def main():
    cfg = load_config()
    setup_logging(verbose=cfg.verbose)
    mcp.run()


if __name__ == "__main__":
    main()
