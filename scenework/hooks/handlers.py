"""The work of the three hooks that must never block: UserPromptSubmit, Stop and SubagentStop.

The entry modules (prompt_context.py, record_reply.py, subagent_stop.py) only call
these functions. The work is kept here, in a module that is imported, and not in
the entry modules, because a module started with "python -m" has the logger name
"__main__", which the debug log does not collect, and its errors would be lost.
Each function takes (hook_input, data_dir) and returns the hook's answer, or None.
"""
import logging

from scenework import capture, config, roleplay, scene_state, speaker, voice_lines, voice_settings
from scenework.hooks import usage_log

logger = logging.getLogger(__name__)


def _status(hook_input, data_dir):
    """The status of the active scene as this session sees it, or None when there is none (or another session owns it)."""
    active = scene_state.read_active_for(data_dir, hook_input)
    return None if active is None else active["status"]


def _log_roleplay_usage(hook_input, data_dir):
    """Log the main session's usage for the scene that just ended. A failure is only logged."""
    try:
        usage_log.log_roleplay_usage(hook_input, data_dir, scene_state.read_active(data_dir)["scene_id"])
    except Exception:
        logger.exception("could not log the usage of the roleplay")


def _stop_speech(hook_input, data_dir):
    """End any speech that is playing, so that the user's message cuts the partner off. A failure is only logged.

    A message from another session than the one that owns the scene does not cut the voice off.
    """
    try:
        active = scene_state.read_active(data_dir)
        if active is not None and not scene_state.belongs_to_session(active, hook_input):
            logger.debug("the message comes from another session; the speech goes on")
            return
        speaker.stop_speaking(data_dir)
    except Exception:
        logger.exception("could not stop the speech")


def _speak_new_line(hook_input, data_dir):
    """Read the partner's newest line aloud if the voice is on. A failure is only logged.

    This never changes the hook's answer: a broken voice must not break the roleplay.
    """
    try:
        if not voice_settings.is_enabled(data_dir):
            return
        text = voice_lines.take_unspoken_partner_line(data_dir, hook_input)
        if text is not None:
            speaker.start_speaking(data_dir, text)
    except Exception:
        logger.exception("could not speak the partner's line")


def on_prompt_submit(hook_input, data_dir):
    """Cut off any speech, then run the prompt logic. If it ended the scene (the stop word), log the usage."""
    _stop_speech(hook_input, data_dir)
    was_playing = _status(hook_input, data_dir) == config.SCENE_PLAYING
    answer = roleplay.on_prompt(hook_input, data_dir)
    if was_playing and _status(hook_input, data_dir) == config.SCENE_ENDED:
        _log_roleplay_usage(hook_input, data_dir)
    return answer


def on_stop(hook_input, data_dir):
    """Record the reply, then read the partner's new line aloud if the voice is on.

    An answer means the scene ended here, and then its usage is logged. The voice runs
    after the recording, so a last line that ends the scene is spoken too.
    """
    answer = roleplay.on_stop(hook_input, data_dir)
    if answer is not None:
        _log_roleplay_usage(hook_input, data_dir)
    _speak_new_line(hook_input, data_dir)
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
