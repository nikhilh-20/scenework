"""Which partner line to read aloud next.

Problem: the Stop hook runs after every reply of the model, but only some of
those replies are new lines of the roleplay. The opening line is written to the
transcript before the model's first reply, and a reply to a slash message records
nothing. Speaking "the last partner line" every time would repeat a line.
How: a small state file keeps how many transcript lines of the active scene have
been spoken. A line is taken only when the transcript has more lines than that
and the last line is the partner's.
"""
import logging

from scenework import config, scene_state, storage, transcript
from scenework.errors import BookError

logger = logging.getLogger(__name__)

# The scene is still being played, or ended in this reply (its last line has an end marker and is still spoken).
SPEAKABLE_STATUSES = frozenset({config.SCENE_PLAYING, config.SCENE_ENDED})


def _read_spoken_count(data_dir, scene_id):
    """How many lines of this scene's transcript were spoken. A missing file or another scene's file counts as 0."""
    path = storage.spoken_state_path(data_dir)
    if not path.is_file():
        return 0
    data = storage.read_json(path)
    valid = (isinstance(data, dict) and set(data) == set(config.SPOKEN_STATE_KEYS)
             and isinstance(data["scene_id"], str) and isinstance(data["lines"], int)
             and not isinstance(data["lines"], bool) and data["lines"] >= 0)
    if not valid:
        logger.debug("spoken state file has unexpected content: %s", path)
        raise BookError(f"A saved file is damaged: {path}.")
    return data["lines"] if data["scene_id"] == scene_id else 0


def _write_spoken_count(data_dir, scene_id, count):
    """Save how many lines of the scene have been spoken."""
    storage.voices_dir(data_dir).mkdir(parents=True, exist_ok=True)
    storage.write_json_atomic(storage.spoken_state_path(data_dir), {"scene_id": scene_id, "lines": count})


def take_unspoken_partner_line(data_dir, hook_input):
    """The partner line to speak now, or None. The line is counted as spoken before it is returned.

    Only the session that owns the active scene gets a line: a reply in another session is not spoken.

    It is counted first, so a failure while starting the speech cannot make the
    same line be spoken again on the next reply.
    """
    active = scene_state.read_active_for(data_dir, hook_input)
    if active is None or active["status"] not in SPEAKABLE_STATUSES:
        logger.debug("voice: no scene being played in this session; nothing to speak")
        return None
    lines = transcript.read_lines(data_dir, active["slug"], active["scene_id"])
    already = _read_spoken_count(data_dir, active["scene_id"])
    if len(lines) <= already:
        logger.debug("voice: %d lines in the transcript, %d already spoken; nothing new", len(lines), already)
        return None
    if lines[-1]["speaker"] != config.SPEAKER_PARTNER:
        logger.debug("voice: the last line is not the partner's; nothing to speak")
        return None
    _write_spoken_count(data_dir, active["scene_id"], len(lines))
    logger.debug("voice: speaking line %d of scene %s", len(lines), active["scene_id"])
    return lines[-1]["text"]
