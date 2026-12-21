"""Hook for the UserPromptSubmit event: adds the scene brief and turn number to each message of a roleplay.

The work is in handlers.on_prompt_submit. This hook never blocks: if anything fails it logs the
error to the debug log and prints nothing.
"""
import sys

from scenework.hooks import handlers
from scenework.hooks.common import run_soft_hook


def main():
    """Run as a hook."""
    return run_soft_hook(handlers.on_prompt_submit)


if __name__ == "__main__":
    sys.exit(main())
