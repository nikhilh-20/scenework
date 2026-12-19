"""Status line for Claude Code: shows how full the context window is and warns when it gets long.

A long conversation fills the context window, and the partner's replies can
get worse. Claude Code runs this module as the status line command and sends
one JSON object on stdin. Its field context_window.used_percentage is a number
(measured against the point where Claude Code compacts the conversation), or
null early in a session (https://code.claude.com/docs/en/statusline).
The text goes to stdout and is shown at the bottom of the screen.

The text is made by status_text, which only maps the input dict to the text.
main reads stdin, calls it and prints. Only a bad input opens the debug log; it is
logged there and main exits with 1; nothing is printed, so no error text reaches the screen.
"""
import json
import logging
import math
import sys

from bookpractice import config, debuglog
from bookpractice.hooks.common import read_hook_input

# A module started with "python -m" has the logger name "__main__", which the debug log does
# not collect. The name is written out so the log lines of this module are kept.
logger = logging.getLogger(f"{config.LOGGER_NAME}.hooks.context_status")

CONTEXT_FIELD = "context_window"
PERCENT_FIELD = "used_percentage"


def _used_percentage(status):
    """The used_percentage number from the input, or None when Claude Code has not sent one yet.

    A missing context_window or a null or missing used_percentage means "not known yet".
    A value that is not a number (a bool, text, NaN or infinity) is a ValueError.
    """
    window = status.get(CONTEXT_FIELD)
    if window is None:
        return None
    if not isinstance(window, dict):
        raise ValueError(f"{CONTEXT_FIELD} is not an object")
    value = window.get(PERCENT_FIELD)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{PERCENT_FIELD} is not a number: {value!r}")
    return value


def status_text(status):
    """The status line text for the input dict: "" when the share is not known, else "Context N%" plus a warning.

    N is rounded half up to a whole number. The warning is added from
    config.CONTEXT_WARN_PERCENT up, compared on the rounded number so the
    warning always agrees with the number shown.
    """
    value = _used_percentage(status)
    if value is None:
        return ""
    percent = math.floor(value + 0.5)
    if percent >= config.CONTEXT_WARN_PERCENT:
        return f"Context {percent}%: {config.CONTEXT_WARNING_TEXT}"
    return f"Context {percent}%"


def run(data_dir=config.DEFAULT_DATA_DIR, stdin=None, stdout=None):
    """Read the JSON from stdin, print the status line, and return the exit code (0, or 1 for a bad input)."""
    try:
        text = status_text(read_hook_input(stdin or sys.stdin))
    except (ValueError, json.JSONDecodeError):
        # The status line runs after every reply. The debug log is opened only here, on a
        # bad input, so a normal refresh adds nothing to the log.
        debuglog.setup(data_dir)
        logger.exception("the status line input is not usable; nothing was printed")
        return 1
    if text:
        print(text, file=stdout or sys.stdout)
    return 0


def main():
    """Run as the status line command."""
    return run()


if __name__ == "__main__":
    sys.exit(main())
