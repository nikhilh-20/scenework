"""Hook for the Stop event: records the partner's reply and ends the scene when it is over.

The work is in handlers.on_stop. This hook never blocks: if anything fails it logs the
error to the debug log and prints nothing.
"""
import sys

from bookpractice.hooks import handlers
from bookpractice.hooks.common import run_soft_hook


def main():
    """Run as a hook."""
    return run_soft_hook(handlers.on_stop)


if __name__ == "__main__":
    sys.exit(main())
