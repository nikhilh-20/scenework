"""Entry point for `python -m scenework`."""
import sys

from scenework import cli

if __name__ == "__main__":
    sys.exit(cli.main())
