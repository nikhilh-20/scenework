"""Turns a hook's input into a usage record: which transcript to read and who ran.

Used by the SubagentStop hook (one record per subagent run), and by the Stop and
UserPromptSubmit hooks (one record for the main session when a scene ends). The sums come from usage.py.
"""
import logging

from bookpractice import config, usage

logger = logging.getLogger(__name__)


def _text_field(hook_input, field):
    """A required field of the hook input; a missing or non-text value raises ValueError."""
    value = hook_input.get(field)
    if not isinstance(value, str) or not value:
        raise ValueError(f"the hook input has no {field}")
    return value


def log_subagent_usage(hook_input, data_dir):
    """Log the tokens of the subagent that just stopped, from its own transcript file.

    The hook can fire again for a resumed agent; the new record then holds the
    totals so far (see usage.py), so the latest record of an agent_id is its total.
    """
    sums = usage.sum_usage(_text_field(hook_input, "agent_transcript_path"))
    usage.append_usage(data_dir, config.USAGE_RUN_SUBAGENT, sums, agent_type=hook_input.get("agent_type"),
                       agent_id=hook_input.get("agent_id"), session_id=hook_input.get("session_id"))


def log_roleplay_usage(hook_input, data_dir, scene_id):
    """Log the tokens of the main session's transcript for the scene that just ended, once per scene.

    The transcript is the whole main session, so the record also covers the
    preparation of the scene and the scenario writer's launch, not only the roleplay.

    The prompt hook and the stop hook both call this when they end a scene.
    A scene that already has a roleplay record is skipped.
    """
    if usage.roleplay_logged(data_dir, scene_id):
        logger.debug("roleplay usage of scene %s is already logged", scene_id)
        return
    sums = usage.sum_usage(_text_field(hook_input, "transcript_path"))
    usage.append_usage(data_dir, config.USAGE_RUN_ROLEPLAY, sums, session_id=hook_input.get("session_id"),
                       scene_id=scene_id)
