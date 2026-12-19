"""What every hook shares: reading the hook input, the deny answer, and what happens on failure.

Claude Code starts a hook, sends one JSON object on stdin and reads the answer
on stdout. A hook never runs a shell command.

A guard (run before a tool) fails closed: any error makes it deny the tool
call. A guard that allows the call prints nothing and exits 0.

The hooks that run on a user message, at the end of a reply and at the end of a
subagent (run_soft_hook) fail open: they must never block the user's message or
the model. An error is written to the debug log, and the hook prints nothing and exits 0.
"""
import json
import logging
import os
import sys

from bookpractice import config, debuglog

logger = logging.getLogger(__name__)

HOOK_EVENT_NAME = "PreToolUse"
FAILURE_REASON = "The guard could not check this action, so it was blocked."


def deny_output(reason):
    """The answer that blocks the tool call, with a short reason that Claude Code shows to the agent."""
    return {"hookSpecificOutput": {"hookEventName": HOOK_EVENT_NAME, "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


def read_hook_input(stream):
    """Parse the hook input from the stream. It must be one JSON object; anything else raises ValueError."""
    data = json.load(stream)
    if not isinstance(data, dict):
        raise ValueError("the hook input is not a JSON object")
    return data


def resolve(path, cwd=None):
    """The real path of a file: symbolic links are followed and ".." is removed.

    A relative path is taken from cwd; without a cwd it raises ValueError,
    because the guard cannot tell where the path points.
    """
    if not isinstance(path, str) or not path:
        raise ValueError("the path is missing or not text")
    if not os.path.isabs(path):
        if not isinstance(cwd, str) or not os.path.isabs(cwd):
            raise ValueError("a relative path came without a working folder")
        path = os.path.join(cwd, path)
    return os.path.realpath(path)


def decide_or_deny(decide, stdin, data_dir):
    """Run decide(hook_input, data_dir) and return the deny answer, or None to allow.

    decide returns None to allow or a reason text to deny. Bad input or any
    error inside the guard also denies (the guard fails closed): the error is
    written to the debug log and the reason names no detail.
    """
    try:
        reason = decide(read_hook_input(stdin), data_dir)
    except Exception:
        logger.exception("guard failed; the action is denied")
        return deny_output(FAILURE_REASON)
    if reason is not None:
        logger.debug("guard denied the action: %s", reason)
        return deny_output(reason)
    return None


def _start_log(data_dir):
    """Start the debug log. A hook must still answer without one, so a failure here is ignored."""
    try:
        debuglog.setup(data_dir)
    except Exception:
        pass    # without a log the hook's own answer is the only trace


def run_hook(decide, data_dir=config.DEFAULT_DATA_DIR, stdin=None, stdout=None):
    """Entry point of a guard: read stdin, print the deny answer if there is one, return the exit code (0).

    If the debug log cannot be started, the guard still runs and still fails closed.
    """
    _start_log(data_dir)
    answer = decide_or_deny(decide, stdin or sys.stdin, data_dir)
    if answer is not None:
        print(json.dumps(answer), file=stdout or sys.stdout)
    return 0


def run_soft_hook(handle, data_dir=config.DEFAULT_DATA_DIR, stdin=None, stdout=None):
    """Entry point of a hook that must never block: run handle(hook_input, data_dir) and print its answer.

    handle returns the answer as a dict, or None for no answer. Bad input or any
    error inside handle is logged and the hook prints nothing, so the user's
    message or the model's reply goes on as if the hook were not there.
    Returns the exit code, which is always 0.
    """
    _start_log(data_dir)
    try:
        answer = handle(read_hook_input(stdin or sys.stdin), data_dir)
    except Exception:
        logger.exception("hook failed; it printed nothing and did not block")
        return 0
    if answer is not None:
        print(json.dumps(answer), file=stdout or sys.stdout)
    return 0
