"""Guard for the Bash tool: while a scene is in play, the main session may run only the book tool.

Run by Claude Code before each Bash call. Subagents have no Bash and are not
judged here. The main session plays the other person in a scene, so while a
scene is in play (data/active_scene.json or data/pending_brief.json exists) a
shell command could read the answer key. A command is allowed only if it is
the book tool, one of the subcommands in config.ALLOWED_SCENE_SUBCOMMANDS, with
plain arguments and no options. The tool is started with a relative path, so the
session must also be in the project folder. Outside a scene every command is
allowed, because the project is also developed in this session.
"""
import os
import re
import sys

from bookpractice import config, scene_state
from bookpractice.hooks.common import run_hook

_ALLOWED_COMMAND = re.compile(config.ALLOWED_SCENE_COMMAND_PATTERN)

DENY_REASON = ("While a scene is in play only these book tool commands can be run, from the project folder, "
               "without options: .venv/bin/python -m bookpractice <group> <command> <arguments>.")


def _is_subagent(hook_input):
    """True if the call comes from a subagent (the hook input has a non-empty agent_type).

    An agent_type that is present but empty or not text is treated as the main session, so it is still checked.
    """
    agent_type = hook_input.get("agent_type")
    return isinstance(agent_type, str) and agent_type != ""


def _command_is_allowed(command):
    """True if the command is the book tool with an allowed subcommand and arguments without options.

    The pattern has already limited the characters. The command is split on
    single spaces, so a double space (an empty word) is refused.
    """
    words = command.split(" ")
    prefix_length = len(config.SCENE_COMMAND_PREFIX)
    if tuple(words[:prefix_length]) != config.SCENE_COMMAND_PREFIX:
        return False
    if tuple(words[prefix_length:prefix_length + 2]) not in config.ALLOWED_SCENE_SUBCOMMANDS:
        return False
    arguments = words[prefix_length + 2:]
    return all(argument and not argument.startswith(config.OPTION_PREFIX) for argument in arguments)


def _in_project_folder(hook_input):
    """True if the session's working folder is the project folder (its real path).

    A missing or non-text cwd raises, and the caller denies.
    """
    cwd = hook_input.get("cwd")
    if not isinstance(cwd, str) or not os.path.isabs(cwd):
        raise ValueError("the hook input has no working folder")
    return os.path.realpath(cwd) == os.path.realpath(config.PROJECT_ROOT)


def decide(hook_input, data_dir):
    """None to allow, or the reason to deny."""
    if _is_subagent(hook_input) or not scene_state.scene_in_play(data_dir):
        return None
    tool_input = hook_input.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if not isinstance(command, str):
        raise ValueError("the Bash call has no command text")
    # fullmatch: the whole command must fit the pattern, so nothing can follow it (not even a newline).
    if not _ALLOWED_COMMAND.fullmatch(command) or not _command_is_allowed(command):
        return DENY_REASON
    return None if _in_project_folder(hook_input) else DENY_REASON


def main():
    """Run as a hook."""
    return run_hook(decide)


if __name__ == "__main__":
    sys.exit(main())
