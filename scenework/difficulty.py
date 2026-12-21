"""Works out how hard a card's next scene should be. Pure functions: no files are read.

A card's level is never stored. It is replayed from the card's effective scores, oldest first, so
an overrule or an undo (which change the effective grades) change the level too.
"""
import logging

from scenework import config

logger = logging.getLogger(__name__)


def next_level(level, score):
    """The level after one more score: one step up for DIFFICULTY_UP_SCORE, one step down for
    DIFFICULTY_DOWN_SCORE or lower, otherwise the same. The level never leaves DIFFICULTY_LEVELS."""
    if level not in config.DIFFICULTY_LEVELS:
        raise ValueError(f"Unknown difficulty level: {level!r}.")
    position = config.DIFFICULTY_LEVELS.index(level)
    if score >= config.DIFFICULTY_UP_SCORE:
        position += 1
    elif score <= config.DIFFICULTY_DOWN_SCORE:
        position -= 1
    position = max(0, min(position, len(config.DIFFICULTY_LEVELS) - 1))
    return config.DIFFICULTY_LEVELS[position]


def level_for_scores(scores):
    """The level a card is at after these scores (oldest first). No scores gives DIFFICULTY_START."""
    level = config.DIFFICULTY_START
    for score in scores:
        level = next_level(level, score)
    return level


def card_level(grades, card_id):
    """The level of one card, from the effective grades of the book (history.effective_grades, oldest first)."""
    scores = [grade["score"] for grade in grades if grade["card_id"] == card_id]
    level = level_for_scores(scores)
    logger.debug("difficulty of %s after scores %s: %s", card_id, scores, level)
    return level
