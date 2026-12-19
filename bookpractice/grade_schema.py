"""Rules for the judge's grade: its fields, and that every quoted line is one the user really said."""
import logging

from bookpractice import config, textmatch
from bookpractice.schema_rules import check_exact_keys, check_text

logger = logging.getLogger(__name__)


def _is_whole_number(value):
    """True for an int that is not true/false (Python counts bool as int)."""
    return isinstance(value, int) and not isinstance(value, bool)


def _score_problems(score):
    """The score must be a whole number from GRADE_SCORE_MIN to GRADE_SCORE_MAX."""
    if not _is_whole_number(score) or not config.GRADE_SCORE_MIN <= score <= config.GRADE_SCORE_MAX:
        return [f"score must be a whole number from {config.GRADE_SCORE_MIN} to {config.GRADE_SCORE_MAX}"]
    return []


def id_problems(grade, scene_id, card_id):
    """The grade must name the scene it was asked for and the card of that scene's answer key.

    A value that is not text is compared too, so it is a problem like any other wrong id.
    """
    expected = dict(zip(config.GRADE_ID_FIELDS, (scene_id, card_id)))
    return [f"{field} must be {expected[field]}" for field in config.GRADE_ID_FIELDS
            if field in grade and grade[field] != expected[field]]


def _short_line_problems(user_line, label, user_texts):
    """A quote of fewer than MIN_EVIDENCE_WORDS words is accepted only when it is a whole line the user said
    (compared after normalizing), for example a user who typed only "How?"."""
    wanted = textmatch.normalize_for_match(user_line)
    if any(textmatch.normalize_for_match(text) == wanted for text in user_texts):
        return []
    return [f"{label} user_line has fewer than {config.MIN_EVIDENCE_WORDS} words and is not a whole line "
            "the user said"]


def line_problems(user_line, label, user_texts):
    """The problems of one quoted line (empty when it is fine).

    It must be one continuous passage, found inside one line the user said and
    starting and ending at word boundaries. It needs at least MIN_EVIDENCE_WORDS
    words, unless it is a whole line the user said.
    """
    if any(ellipsis in user_line for ellipsis in config.ELLIPSES):
        return [f'{label} user_line contains "..." or an ellipsis; it must be one continuous passage']
    if textmatch.word_count(user_line) < config.MIN_EVIDENCE_WORDS:
        return _short_line_problems(user_line, label, user_texts)
    if not any(textmatch.contains_whole_words(text, user_line) for text in user_texts):
        return [f"{label} user_line is not found in any line the user said: {user_line[:config.PREVIEW_CHARS]}"]
    return []


def _evidence_item_problems(item, number, user_texts):
    """The problems of one evidence item: its keys, its two texts and its quoted line."""
    label = f"evidence {number}"
    if not isinstance(item, dict):
        return [f"{label} must be an object"]
    problems = check_exact_keys(item, config.EVIDENCE_KEYS, label)
    for field in sorted(config.EVIDENCE_KEYS & set(item)):
        problems += check_text(item[field], f"{label} {field}")
    if isinstance(item.get("user_line"), str) and item["user_line"].strip():
        problems += line_problems(item["user_line"], label, user_texts)
    return problems


def _evidence_problems(grade, user_texts):
    """Evidence must be a list of valid items, with at least one item from score 1 up."""
    evidence = grade.get("evidence")
    if not isinstance(evidence, list):
        return ["evidence must be a list"]
    score = grade.get("score")
    if _is_whole_number(score) and score >= config.EVIDENCE_REQUIRED_FROM_SCORE and not evidence:
        return [f"evidence needs at least one item when the score is {config.EVIDENCE_REQUIRED_FROM_SCORE} or more"]
    return [problem for number, item in enumerate(evidence, start=1)
            for problem in _evidence_item_problems(item, number, user_texts)]


def _alternative_problems(grade):
    """alternative_technique is null or a non-empty string."""
    value = grade.get("alternative_technique")
    return [] if value is None else check_text(value, "alternative_technique")


def _flag_problems(grade):
    """The two partner flags are true or false."""
    return [f"{field} must be true or false" for field in config.PARTNER_FLAG_FIELDS
            if field in grade and not isinstance(grade[field], bool)]


def grade_problems(grade, scene_id, card_id, user_texts):
    """Every problem of the judge's grade, as a list of messages (empty when the grade is fine).

    user_texts are the lines the user said in the scene. A quoted line that is
    only in a partner line is not found, because the partner's lines are not given.
    """
    problems = check_exact_keys(grade, config.GRADE_KEYS, "grade")
    problems += id_problems(grade, scene_id, card_id)
    if "score" in grade:
        problems += _score_problems(grade["score"])
    for field in ("summary", "partner_notes"):
        if field in grade:
            problems += check_text(grade[field], field)
    if "evidence" in grade:
        problems += _evidence_problems(grade, user_texts)
    problems += _alternative_problems(grade)
    problems += _flag_problems(grade)
    logger.debug("grade of %s: %d problems", scene_id, len(problems))
    return problems
