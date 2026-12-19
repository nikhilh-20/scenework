"""Token usage of one run, taken from a Claude Code transcript, and the usage log.

A subscription has no exact cost per call, so the log never invents one. Each
record has a "cost" field that stays null; a later version that calls the API
can fill it in.

What one record covers:
- A "subagent" record holds the totals of that agent's whole transcript. The
  SubagentStop hook can fire more than once for the same agent_id (a resumed
  agent), and each later record again holds the totals so far, not only the new
  part. So the latest record of an agent_id is the total for that agent, and
  records of one agent_id must never be added together. The record says so with "cumulative": true.
- A "roleplay" record holds the totals of the whole main session up to the end
  of the scene: the preparation of the scene, the start of the scenario writer
  and the roleplay itself. It is written once per scene.
"""
import json
import logging
from pathlib import Path

from bookpractice import config, storage
from bookpractice.errors import SchemaError

logger = logging.getLogger(__name__)


def _read_rows(path):
    """Every line of the transcript as a JSON object. A line that is not a JSON object is a SchemaError."""
    rows = []
    for number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), start=1):
        try:
            row = json.loads(line)
        except json.JSONDecodeError as error:
            logger.debug("transcript line %d of %s is not JSON: %s", number, path, error)
            raise SchemaError([f"Transcript line {number} is not JSON"]) from error
        if not isinstance(row, dict):
            raise SchemaError([f"Transcript line {number} is not a JSON object"])
        rows.append(row)
    return rows


def _token_counts(message, number):
    """The four token counts of an assistant message. A key missing from the usage object counts as 0."""
    usage = message.get("usage")
    if not isinstance(usage, dict):
        raise SchemaError([f"Assistant message {number} has no usage object"])
    counts = {}
    for key in config.USAGE_TOKEN_KEYS:
        value = usage.get(key, 0)
        if isinstance(value, bool) or not isinstance(value, int):
            raise SchemaError([f"Assistant message {number} has a usage value that is not a number: {key}"])
        if key not in usage:
            logger.debug("assistant message %d: usage has no %s; counted as 0", number, key)
        counts[key] = value
    return counts


def sum_usage(path):
    """The total usage of the assistant messages in a transcript file.

    Claude Code writes one message over several lines with the same message id
    and the same usage, so each id is counted once. Returns {"assistant_messages",
    "models" (sorted), "input_tokens", "output_tokens", "cache_creation_input_tokens",
    "cache_read_input_tokens"}. The "models" list leaves out Claude Code's own
    "<synthetic>" messages, which are not a model that was used. A line that is not JSON, an assistant message
    without an id, model or usage, or one id with two different usages is a SchemaError:
    an unknown structure is not guessed.
    """
    seen, models = {}, set()
    for number, row in enumerate(_read_rows(path), start=1):
        if row.get("type") != config.TRANSCRIPT_ASSISTANT_TYPE:
            continue
        message = row.get("message")
        if not isinstance(message, dict) or not isinstance(message.get("id"), str) \
                or not isinstance(message.get("model"), str):
            raise SchemaError([f"Assistant line {number} has no message id or model"])
        counts = _token_counts(message, number)
        if seen.setdefault(message["id"], counts) != counts:
            raise SchemaError([f"Message {message['id']} appears twice with different usage"])
        if message["model"] != config.SYNTHETIC_MODEL:
            models.add(message["model"])
    totals = {key: sum(counts[key] for counts in seen.values()) for key in config.USAGE_TOKEN_KEYS}
    logger.debug("usage of %s: %d messages, %s", path, len(seen), totals)
    return {"assistant_messages": len(seen), "models": sorted(models), **totals}


def append_usage(data_dir, run, sums, agent_type=None, agent_id=None, session_id=None, scene_id=None):
    """Append one record to data/logs/usage.jsonl: who ran, the token sums, and "cost": null.

    A subagent record also has "cumulative": true (its sums cover the agent's whole
    transcript, so the latest record of an agent_id is that agent's total).
    """
    if run not in (config.USAGE_RUN_SUBAGENT, config.USAGE_RUN_ROLEPLAY):
        raise SchemaError([f"Unknown usage run: {run!r}"])
    cumulative = {"cumulative": True} if run == config.USAGE_RUN_SUBAGENT else {}
    storage.append_jsonl(storage.usage_log_path(data_dir), {
        "run": run, "agent_type": agent_type, "agent_id": agent_id, "session_id": session_id,
        "scene_id": scene_id, **cumulative, **sums, "cost": None})


def roleplay_logged(data_dir, scene_id):
    """True if usage.jsonl already has a roleplay record for this scene.

    A scene can end in the prompt hook (stop word) or in the stop hook (end
    marker); this keeps its usage from being logged twice.
    A line that is not JSON is a SchemaError: the log is not guessed at.
    """
    path = storage.usage_log_path(data_dir)
    if not path.is_file():
        return False
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        try:
            record = json.loads(line)
        except json.JSONDecodeError as error:
            logger.debug("usage log line %d is not JSON: %s", number, error)
            raise SchemaError([f"Usage log line {number} is not JSON"]) from error
        if isinstance(record, dict) and record.get("run") == config.USAGE_RUN_ROLEPLAY \
                and record.get("scene_id") == scene_id:
            return True
    return False
