"""Saves the final message of a subagent to the file named in its task, word for word.

The /practice skill ends every task for the book analyst, recall checker,
ranker, focus matcher, judge and ideal writer with one line "Output file: <path>". When the subagent stops,
the SubagentStop hook calls capture_output, which writes the subagent's final
message to that path, so no model has to copy the answer. Because the path comes
from a model's text, it is accepted only when it is one allowed file name, in the
raw/ folder of a book, and the file does not exist yet. Every capture and every
refusal is logged.

The final message is the hook's "last_assistant_message" field when that is a
string. When the subagent's last turn ends with a tool call, Claude Code sends null
there or leaves the field out altogether (both seen in live runs), although the
answer is in the transcript. So when the field is null or absent, the answer is
taken from the last assistant message in the transcript, in this order:
1. The "message" input of its call to the hand-back tool (config.HANDBACK_TOOL_NAME).
   Claude Code tells a background subagent "Only a SubagentHandback call reaches
   your caller as your result; plain text you write at the end is not delivered",
   so some subagents put the whole answer only in that call, with no text block.
2. Otherwise its text blocks, joined with a newline.
A field that is present but neither a string nor null is an unknown value and is
refused. Text from every source is saved word for word.
"""
import json
import logging
import os
import re
from pathlib import Path

from scenework import checklog, config, storage
from scenework.errors import BookError

logger = logging.getLogger(__name__)

_OUTPUT_LINE = re.compile(config.OUTPUT_FILE_LINE_PATTERN)


class _Refused(Exception):
    """The final message is not saved. reason says why; slug is the book, when it is known."""

    def __init__(self, reason, slug=None):
        super().__init__(reason)
        self.reason = reason
        self.slug = slug


def _text_of(content):
    """The text of a transcript message: a string, or a list of {"type": "text", "text": ...} blocks."""
    if isinstance(content, str):
        return content
    if isinstance(content, list) and all(isinstance(block, dict) and block.get("type") == config.TRANSCRIPT_TEXT_BLOCK_TYPE
                                         and isinstance(block.get("text"), str) for block in content):
        return "\n".join(block["text"] for block in content)
    raise _Refused("the task message has an unknown format")


def _transcript_rows(transcript_path):
    """Each line of the transcript file that is a JSON object, in order. A line that is not JSON is refused."""
    with open(transcript_path, encoding="utf-8") as handle:
        for line in handle:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                raise _Refused("the transcript has a line that is not JSON") from None
            if isinstance(row, dict):
                yield row


def _task_text(transcript_path):
    """The text of the first user message in the subagent's transcript: the task it was given."""
    for row in _transcript_rows(transcript_path):
        if row.get("type") == config.TRANSCRIPT_USER_TYPE:
            message = row.get("message")
            if not isinstance(message, dict):
                raise _Refused("the task message has an unknown format")
            return _text_of(message.get("content"))
    raise _Refused("the transcript has no user message")


def _assistant_row_parts(row):
    """The message id and the content blocks of one assistant row; an unknown shape is refused.

    This is checked for every assistant row in the transcript, so a malformed
    earlier message also refuses the capture.
    """
    message = row.get("message")
    if not isinstance(message, dict) or not isinstance(message.get("id"), str) \
            or not isinstance(message.get("content"), list):
        raise _Refused("an assistant line in the transcript has an unknown format")
    return message["id"], message["content"]


def _block_text(block):
    """The text of a text block, or None for any other kind of block (thinking, tool call)."""
    if not isinstance(block, dict) or not isinstance(block.get("type"), str):
        raise _Refused("an assistant line in the transcript has an unknown format")
    if block["type"] != config.TRANSCRIPT_TEXT_BLOCK_TYPE:
        return None
    if not isinstance(block.get("text"), str):
        raise _Refused("a text block in the transcript has no text")
    return block["text"]


def _last_message_blocks(transcript_path):
    """The content blocks of the last assistant message in the transcript, in order.

    Claude Code writes one API message over several lines, one content block per
    line, all with the same message id. The last message is the one whose id is on
    the last assistant line; every line with that id belongs to it. The id and
    content of every assistant line are checked (see _assistant_row_parts), so a
    malformed earlier message also refuses the capture. The blocks are checked only
    in _handback_message and _joined_text, and only for the last message.
    """
    parts = [_assistant_row_parts(row) for row in _transcript_rows(transcript_path)
             if row.get("type") == config.TRANSCRIPT_ASSISTANT_TYPE]
    if not parts:
        raise _Refused("the transcript has no assistant message")
    last_id = parts[-1][0]
    return [block for message_id, blocks in parts if message_id == last_id for block in blocks]


def _joined_text(blocks):
    """The non-empty text blocks joined with a newline; no text, or only white space, is refused.

    Refusing an empty answer keeps it from using up a file name.
    """
    joined = "\n".join(text for text in map(_block_text, blocks) if text)
    if not joined.strip():
        raise _Refused("the final message has no text")
    return joined


def _handback_message(blocks):
    """The "message" input of the one hand-back tool call in the blocks, or None when there is no call.

    Two calls, an input that is not an object with a string "message", or a message
    that is empty or only white space is refused.
    """
    calls = [block for block in blocks if isinstance(block, dict)
             and block.get("type") == config.TRANSCRIPT_TOOL_USE_BLOCK_TYPE
             and block.get("name") == config.HANDBACK_TOOL_NAME]
    if not calls:
        return None
    if len(calls) > 1:
        raise _Refused("the final message calls the hand-back tool more than once")
    tool_input = calls[0].get("input")
    if not isinstance(tool_input, dict) or not isinstance(tool_input.get(config.HANDBACK_MESSAGE_KEY), str):
        raise _Refused("the hand-back tool call has an unknown format")
    message = tool_input[config.HANDBACK_MESSAGE_KEY]
    if not message.strip():
        raise _Refused("the hand-back message is empty")
    return message


def _transcript_answer(transcript_path):
    """The answer in the last assistant message and its source: the hand-back call if there is one, else its text."""
    blocks = _last_message_blocks(transcript_path)
    for block in blocks:
        _block_text(block)  # refuses a block of unknown shape, whichever answer is used
    message = _handback_message(blocks)
    if message is not None:
        return message, config.CAPTURE_SOURCE_HANDBACK
    return _joined_text(blocks), config.CAPTURE_SOURCE_TRANSCRIPT


def _final_message(hook_input, transcript_path):
    """The final message and where it came from (config.CAPTURE_SOURCE_*).

    The hook field is used when it is a string. When it is null the answer is read
    from the transcript; a field that is left out is the same as null. Any other
    value is refused, not guessed.
    """
    field = hook_input.get("last_assistant_message")
    if isinstance(field, str):
        logger.debug("output capture: final message taken from the %s", config.CAPTURE_SOURCE_HOOK_FIELD)
        return field, config.CAPTURE_SOURCE_HOOK_FIELD
    if field is not None:
        raise _Refused("the final message is not text")
    logger.debug("output capture: the hook field is empty, reading the final message from the transcript")
    message, source = _transcript_answer(transcript_path)
    logger.debug("output capture: final message taken from the %s", source)
    return message, source


def _output_path_text(task):
    """The path in the task's one "Output file:" line. Zero lines or several lines are refused."""
    paths = [found.group(1).strip() for found in map(_OUTPUT_LINE.match, task.splitlines()) if found]
    if len(paths) != 1:
        raise _Refused(f"the task has {len(paths)} Output file lines, not exactly one")
    return paths[0]


def _book_slug(path, data_dir):
    """The slug if the path has the form <data folder>/books/<slug>/raw/<file>, else a refusal.

    The data folder is compared as an absolute path without following links;
    the checks for links are in _check_no_links.
    """
    raw_dir = path.parent
    book_dir = raw_dir.parent
    books_dir = Path(os.path.abspath(data_dir)) / config.BOOKS_DIR_NAME
    if raw_dir.name != config.RAW_DIR_NAME or book_dir.parent != books_dir:
        raise _Refused("the path is not inside the raw folder of a book")
    try:
        return storage.validate_slug(book_dir.name)
    except BookError:
        raise _Refused("the book name in the path is not valid") from None


def _check_book_folder(path, data_dir, slug):
    """The book folder must exist and no folder on the way to the file may be a symbolic link.

    A refusal here names no book, so nothing is logged inside a folder that is
    not a real book folder.
    """
    books_dir = Path(os.path.abspath(data_dir)) / config.BOOKS_DIR_NAME
    if any(os.path.islink(folder) for folder in (books_dir, books_dir / slug, path.parent)):
        raise _Refused("a folder on the path is a symbolic link")
    if not (books_dir / slug).is_dir():
        raise _Refused("the book folder does not exist")


def _target_path(raw_path, data_dir, name_pattern):
    """The file to write and the book's slug, or a refusal.

    A path with a ".." part is refused. A relative path is taken from the
    project folder, which is where the skill runs. The file name must match
    the one pattern this agent type may write. That the file does not exist
    yet is decided when it is written, in one step (storage.write_text_new).
    """
    path = Path(raw_path)
    if ".." in path.parts:
        raise _Refused("the path has a '..' part")
    if not path.is_absolute():
        path = config.PROJECT_ROOT / path
    slug = _book_slug(path, data_dir)
    _check_book_folder(path, data_dir, slug)
    if not re.fullmatch(name_pattern, path.name):
        raise _Refused("the file name is not allowed for this agent", slug)
    return path, slug


def _write_new(path, message, slug):
    """Save the message in a file that did not exist; a file already there is a refusal, never overwritten."""
    try:
        storage.write_text_new(path, message)
    except FileExistsError:
        raise _Refused("the file already exists and is never overwritten", slug) from None


def _record(data_dir, hook_input, slug, raw_path, captured, reason):
    """Write the outcome to the debug log, and to the book's checks.jsonl when the book is known."""
    logger.debug("output capture for %s: captured=%s, %s (%s)", hook_input.get("agent_type"), captured,
                 reason, raw_path)
    if slug is not None:
        checklog.log_check(data_dir, slug, config.CHECK_OUTPUT_CAPTURE, agent_type=hook_input.get("agent_type"),
                           agent_id=hook_input.get("agent_id"), path=raw_path, captured=captured, reason=reason)


def capture_output(hook_input, data_dir):
    """Save the subagent's final message to its Output file path if every rule allows it.

    Agent types that are not in config.CAPTURE_AGENT_PATTERNS are ignored.
    Returns True when a file was written; a refusal is logged and returns False.
    """
    pattern = config.CAPTURE_AGENT_PATTERNS.get(hook_input.get("agent_type"))
    if pattern is None:
        logger.debug("output capture: agent type %r is not saved", hook_input.get("agent_type"))
        return False
    raw_path, slug = None, None
    try:
        transcript_path = hook_input.get("agent_transcript_path")
        if not isinstance(transcript_path, str) or not transcript_path:
            raise _Refused("the hook input has no transcript path")
        raw_path = _output_path_text(_task_text(transcript_path))
        path, slug = _target_path(raw_path, data_dir, pattern)
        message, source = _final_message(hook_input, transcript_path)
        _write_new(path, message, slug)
    except _Refused as refusal:
        _record(data_dir, hook_input, refusal.slug or slug, raw_path, False, refusal.reason)
        return False
    _record(data_dir, hook_input, slug, raw_path, True, config.CAPTURE_SAVED_REASONS[source])
    return True
