"""Entry point for python -m searchlight."""

from searchlight.server import mcp


def main():
    mcp.run()


if __name__ == "__main__":
    main()
