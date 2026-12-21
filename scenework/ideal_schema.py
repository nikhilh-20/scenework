"""Rules for the ideal conversation written by the ideal writer: its fields, its lines and their order.

Each user line says which real user line it is the better version of ("replaces", a word-for-word
copy of the real line, or null). The copy is checked against the real transcript, so the
"You said" shown under an ideal line can never be a guess.

Each rule returns a list of problem messages (empty when the part is fine), so
every problem can be sent back to the writer at once.
"""
import logging
import re

from scenework import config
from scenework.grade_schema import scene_id_problems
from scenework.schema_rules import check_exact_keys, check_text

logger = logging.getLogger(__name__)

_END_MARKER = re.compile(config.END_MARKER_PATTERN)

# Line numbers start at 1. The line number divided by two leaves 1 for the partner's lines (1, 3, 5 ...)
# and 0 for the user's lines (2, 4, 6 ...), so this tuple is indexed by that remainder.
_SPEAKER_BY_REMAINDER = (config.SPEAKER_USER, config.SPEAKER_PARTNER)
_KEYS_BY_SPEAKER = {config.SPEAKER_PARTNER: config.IDEAL_PARTNER_LINE_KEYS,
                    config.SPEAKER_USER: config.IDEAL_USER_LINE_KEYS}
# A user line has these two keys; each is null or a non-empty string.
_NULLABLE_USER_KEYS = ("note", "replaces")


def _line_problems(line, number):
    """The problems of one line: it is an object with a known speaker, the keys of that speaker and a text.

    A user line's note and "replaces" are each null or text. Whether "replaces" is a real
    user line is checked across all lines, in _replaces_problems.
    """
    label = f"line {number}"
    if not isinstance(line, dict):
        return [f"{label} must be an object"]
    speaker = line.get("speaker")
    if speaker not in _KEYS_BY_SPEAKER:
        return [f"{label} has an unknown speaker: {speaker!r}"]
    problems = check_exact_keys(line, _KEYS_BY_SPEAKER[speaker], label)
    if "text" in line:
        problems += check_text(line["text"], f"{label} text", config.MAX_IDEAL_LINE_CHARS)
    if speaker == config.SPEAKER_USER:
        for key in _NULLABLE_USER_KEYS:
            if line.get(key) is not None:
                problems += check_text(line[key], f"{label} {key}")
    return problems


def _known_lines(lines):
    """(number, line) of each line that is an object with a known speaker; the numbers start at 1."""
    return [(number, line) for number, line in enumerate(lines, start=1)
            if isinstance(line, dict) and line.get("speaker") in _KEYS_BY_SPEAKER]


def _alternation_problems(lines):
    """The lines must go partner, user, partner, user ... : each line has the speaker its position needs."""
    problems = []
    for number, line in _known_lines(lines):
        expected = _SPEAKER_BY_REMAINDER[number % 2]
        if line["speaker"] != expected:
            problems.append(f"line {number} must be spoken by the {expected}, because the speakers take turns "
                            "(the partner first)")
    return problems


def _opening_problems(lines, opening_line):
    """The first line must be the partner's line with exactly the text of the real transcript's first line."""
    first = lines[0]
    if isinstance(first, dict) and first.get("speaker") == config.SPEAKER_PARTNER \
            and isinstance(first.get("text"), str) and first["text"] != opening_line:
        return ["line 1 must be the other person's opening line of the real conversation, word for word"]
    return []


def _user_line_count_problems(lines):
    """There must be from 1 to MAX_IDEAL_USER_LINES user lines."""
    count = sum(1 for _, line in _known_lines(lines) if line["speaker"] == config.SPEAKER_USER)
    if count < 1:
        return ["the conversation needs at least one user line"]
    if count > config.MAX_IDEAL_USER_LINES:
        return [f"the conversation has {count} user lines; the most allowed is {config.MAX_IDEAL_USER_LINES}"]
    return []


def _end_marker_problems(lines):
    """No line of any text may be a scene end marker such as [SCENE OVER: deal]."""
    return [f"line {number} contains a scene end marker, which is not allowed"
            for number, line in enumerate(lines, start=1)
            if isinstance(line, dict) and isinstance(line.get("text"), str)
            and any(_END_MARKER.match(part.strip()) for part in line["text"].splitlines())]


def _replaced_lines(lines):
    """(number, "replaces" text) of each user line whose "replaces" is a non-empty string, in order."""
    return [(number, line["replaces"]) for number, line in _known_lines(lines)
            if line["speaker"] == config.SPEAKER_USER
            and isinstance(line.get("replaces"), str) and line["replaces"].strip()]


def _replaces_problems(lines, real_user_texts):
    """Each "replaces" must be a real user line, word for word, and they must follow the real order.

    A writer that counts lines can be off by one without noticing, so a copied
    line is checked instead of a number. The real lines are walked with a pointer:
    each "replaces" must equal a real line at or after the pointer, and the pointer
    then moves past that line. So a real line may be skipped, may not be used twice
    (two identical real lines can be used once each) and the order may not go back.
    Spaces and line breaks at the two ends are not compared: the transcript keeps a
    message exactly as typed, often with a trailing newline that a copy leaves off.
    """
    problems = []
    real = [text.strip() for text in real_user_texts]
    pointer, previous_number = 0, None
    for number, text in _replaced_lines(lines):
        text = text.strip()
        try:
            found = real.index(text, pointer)
        except ValueError:
            if text in real:
                problems.append(f'line {number} "replaces" is a real line of the user, but it comes before or is '
                                f"the same line as the one line {previous_number} replaces; the replaced lines "
                                "must follow the real conversation's order and each real line can be used once")
            else:
                problems.append(f'line {number} "replaces" is not one of the user\'s real lines, word for word')
            continue
        logger.debug('line %d "replaces" matches real user line %d', number, found + 1)
        pointer, previous_number = found + 1, number
    return problems


def _lines_problems(lines, opening_line, real_user_texts):
    """The problems of the whole list of lines."""
    if not isinstance(lines, list) or not lines:
        return ["lines must be a list with at least one line"]
    problems = []
    for number, line in enumerate(lines, start=1):
        problems += _line_problems(line, number)
    problems += _alternation_problems(lines)
    problems += _opening_problems(lines, opening_line)
    problems += _user_line_count_problems(lines)
    problems += _end_marker_problems(lines)
    problems += _replaces_problems(lines, real_user_texts)
    return problems


def _card_ids_problems(ideal, card_ids):
    """The reply's card_ids must be the ids of the cards of the scene's key, in the key's order."""
    if "card_ids" in ideal and ideal["card_ids"] != list(card_ids):
        return [f"card_ids must be {list(card_ids)}"]
    return []


def ideal_problems(ideal, scene_id, card_ids, opening_line, real_user_texts):
    """Every problem of the ideal writer's reply, as a list of messages (empty when it is fine).

    card_ids are the ids of the cards of the scene's key (one or two), in the key's order.

    opening_line is the first line of the real transcript, which the ideal
    conversation must start with. real_user_texts are the texts of the user's real
    lines in order; each "replaces" must be one of them.
    """
    problems = check_exact_keys(ideal, config.IDEAL_KEYS, "ideal")
    problems += scene_id_problems(ideal, scene_id)
    problems += _card_ids_problems(ideal, card_ids)
    if "takeaway" in ideal:
        problems += check_text(ideal["takeaway"], "takeaway")
    if "lines" in ideal:
        problems += _lines_problems(ideal["lines"], opening_line, real_user_texts)
    logger.debug("ideal of %s: %d problems", scene_id, len(problems))
    return problems
