"""Hook for the SubagentStop event: logs the subagent's token usage and saves its final message.

The work is in handlers.on_subagent_stop. This hook never blocks: if anything fails it logs the
error to the debug log and prints nothing.
"""
import sys

from bookpractice.hooks import handlers
from bookpractice.hooks.common import run_soft_hook


def main():
    """Run as a hook."""
    return run_soft_hook(handlers.on_subagent_stop)


if __name__ == "__main__":
    sys.exit(main())
