"""The work of the three hooks that must never block: UserPromptSubmit, Stop and SubagentStop.

The entry modules (prompt_context.py, record_reply.py, subagent_stop.py) only call
these functions. The work is kept here, in a module that is imported, and not in
the entry modules, because a module started with "python -m" has the logger name
"__main__", which the debug log does not collect, and its errors would be lost.
Each function takes (hook_input, data_dir) and returns the hook's answer, or None.
"""
import logging

from bookpractice import capture, config, roleplay, scene_state
from bookpractice.hooks import usage_log

logger = logging.getLogger(__name__)


def _status(data_dir):
    """The status of the active scene, or None when there is none."""
    active = scene_state.read_active(data_dir)
    return None if active is None else active["status"]


def _log_roleplay_usage(hook_input, data_dir):
    """Log the main session's usage for the scene that just ended. A failure is only logged."""
    try:
        usage_log.log_roleplay_usage(hook_input, data_dir, scene_state.read_active(data_dir)["scene_id"])
    except Exception:
        logger.exception("could not log the usage of the roleplay")


def on_prompt_submit(hook_input, data_dir):
    """Run the prompt logic. If it ended the scene (the stop word), log the usage."""
    was_playing = _status(data_dir) == config.SCENE_PLAYING
    answer = roleplay.on_prompt(hook_input, data_dir)
    if was_playing and _status(data_dir) == config.SCENE_ENDED:
        _log_roleplay_usage(hook_input, data_dir)
    return answer


def on_stop(hook_input, data_dir):
    """Record the reply. An answer means the scene ended here, and then its usage is logged."""
    answer = roleplay.on_stop(hook_input, data_dir)
    if answer is not None:
        _log_roleplay_usage(hook_input, data_dir)
    return answer


def _run_job(name, job, hook_input, data_dir):
    """Run one job; an error is written to the debug log and nothing else."""
    try:
        job(hook_input, data_dir)
    except Exception:
        logger.exception("subagent stop job failed: %s", name)


def on_subagent_stop(hook_input, data_dir):
    """Log the usage, then save the output file. The two jobs are independent. Never gives an answer."""
    _run_job("usage", usage_log.log_subagent_usage, hook_input, data_dir)
    _run_job("output capture", capture.capture_output, hook_input, data_dir)
    return None
