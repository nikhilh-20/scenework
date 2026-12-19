"""Guard for the Write, Edit and NotebookEdit tools: the scenario writer may write one file only.

Run by Claude Code before each such tool call, in the main session and inside
subagents. Inside a subagent the hook input has agent_type, the name of the
agent. The scenario writer may write only the brief file that
data/pending_brief.json names. Other agents are not judged here.
"""
import os
import sys

from bookpractice import config, scene_state
from bookpractice.hooks.common import resolve, run_hook

# Write and Edit give the file as file_path, NotebookEdit as notebook_path.
_PATH_FIELDS = ("file_path", "notebook_path")


def _target_path(hook_input):
    """The file the tool call would change, as a real path."""
    tool_input = hook_input.get("tool_input")
    if not isinstance(tool_input, dict):
        raise ValueError("the hook input has no tool_input")
    given = [tool_input[field] for field in _PATH_FIELDS if field in tool_input]
    if len(given) != 1:
        raise ValueError("the tool call does not give exactly one file path")
    return resolve(given[0], hook_input.get("cwd"))


def _allowed_brief_path(data_dir):
    """The brief path the writer may write, or None when no brief is pending.

    pending_brief.json is read with the strict reader, which checks that the
    path is the brief file of the scene it names. A BookError from it makes
    the caller deny. A brief path that is a symbolic link, or that has one in
    its folders, is not allowed: the write would land somewhere else.
    """
    pending = scene_state.read_pending_brief(data_dir)
    if pending is None:
        return None
    brief_path = pending["brief_path"]
    if os.path.islink(brief_path) or os.path.realpath(brief_path) != brief_path:
        return False
    return brief_path


def decide(hook_input, data_dir):
    """None to allow, or the reason to deny.

    Anything that is not the scenario writer is allowed. The scenario writer is
    allowed only when the real path of the file equals the pending brief path.
    The file may already exist: after a failed check the brief is moved away,
    but a brief that was written and not yet checked can be written again.
    """
    if hook_input.get("agent_type") != config.SCENE_WRITER_AGENT:
        return None
    allowed = _allowed_brief_path(data_dir)
    if allowed is None:
        return "There is no scene waiting for a brief, so nothing may be written."
    if allowed is False:
        return "The pending brief path is a symbolic link, so nothing may be written."
    if _target_path(hook_input) != allowed:
        return "The scenario writer may write only the brief file of the scene it was given."
    return None


def main():
    """Run as a hook."""
    return run_hook(decide)


if __name__ == "__main__":
    sys.exit(main())
