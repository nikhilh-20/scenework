"""The transcript of a scene: one JSON line per line spoken, written by the hooks and read by the grader."""
import json
import logging

from bookpractice import config, storage
from bookpractice.errors import BookError

logger = logging.getLogger(__name__)


def append_line(data_dir, slug, scene_id, speaker, turn, text):
    """Add one spoken line to the scene's transcript. The log adds the "time" field."""
    if speaker not in config.SPEAKERS:
        raise BookError(f"Unknown speaker: {speaker!r}.")
    storage.append_jsonl(storage.scene_transcript_path(data_dir, slug, scene_id),
                         {"speaker": speaker, "turn": turn, "text": text})
    logger.debug("transcript of %s: %s line, turn %d, %d characters", scene_id, speaker, turn, len(text))


def _parse_line(path, number, line):
    """One transcript line as a dict with exactly the transcript keys, or a BookError that names the line."""
    try:
        record = json.loads(line)
    except json.JSONDecodeError as error:
        logger.debug("damaged transcript line %d in %s: %s", number, path, error)
        raise BookError(f"The transcript is damaged at line {number}.") from error
    valid = (isinstance(record, dict) and set(record) == set(config.TRANSCRIPT_KEYS)
             and record["speaker"] in config.SPEAKERS and isinstance(record["text"], str)
             and isinstance(record["turn"], int) and not isinstance(record["turn"], bool))
    if not valid:
        logger.debug("transcript line %d in %s has unexpected content", number, path)
        raise BookError(f"The transcript is damaged at line {number}.")
    return record


def read_lines(data_dir, slug, scene_id):
    """Every line of the scene's transcript, in order. A missing file is a BookError; an empty file is no lines."""
    path = storage.scene_transcript_path(data_dir, slug, scene_id)
    if not path.is_file():
        raise BookError(f"The scene {scene_id} has no transcript.")
    lines = path.read_text(encoding="utf-8").splitlines()
    return [_parse_line(path, number, line) for number, line in enumerate(lines, start=1)]


def user_texts(lines):
    """The text of each line the user said (not the partner's lines)."""
    return [line["text"] for line in lines if line["speaker"] == config.SPEAKER_USER]


def last_line(data_dir, slug, scene_id):
    """The last line of the scene's transcript, or None when it has no lines."""
    lines = read_lines(data_dir, slug, scene_id)
    return lines[-1] if lines else None
