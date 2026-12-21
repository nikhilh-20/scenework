"""A short progress report for one book: how many techniques were practised, at which level, and how many are weak.

Everything is worked out from the effective grades (history.py) and the practice pool of the
ranking. Nothing is written. The report names a technique, so it refuses to run while a scene is in play.
"""
import logging

from scenework import config, difficulty, grading, history, ranking, scenes, storage

logger = logging.getLogger(__name__)


def _grades_in_pool(data_dir, slug, pool):
    """The effective grades (oldest first) of the cards in the practice pool. A grade of a card that
    is no longer in the pool is left out, as the scheduler leaves it out."""
    pool_ids = set(pool)
    return [grade for grade in history.effective_grades(data_dir, slug) if grade["card_id"] in pool_ids]


def _level_counts(grades, practised_ids):
    """How many practised cards are at each level (every level of DIFFICULTY_LEVELS is listed)."""
    counts = {level: 0 for level in config.DIFFICULTY_LEVELS}
    for card_id in practised_ids:
        counts[difficulty.card_level(grades, card_id)] += 1
    return counts


def _weak_count(grades, practised_ids):
    """How many practised cards have a latest score below WEAK_SCORE."""
    latest = {grade["card_id"]: grade["score"] for grade in grades}
    return sum(1 for card_id in practised_ids if latest[card_id] < config.WEAK_SCORE)


def _last_scene(grades, techniques):
    """The card of the newest graded scene, with its score and the level its next scene will have, or None."""
    if not grades:
        return None
    newest = grades[-1]
    return {"technique": techniques[newest["card_id"]], "score": newest["score"],
            "level_next": difficulty.card_level(grades, newest["card_id"])}


def book_progress(data_dir, slug):
    """The progress report of the book: card counts, the levels, the weak cards and the newest graded scene.

    "cards" is the size of the practice pool. "practised" counts the pool cards that have an
    effective grade. "levels" and "weak" count over the practised cards only. "last" is null
    when nothing is graded. Refused while a scene is in play, and when the ranking is missing or out of
    date (the technique names come from the cards files, which a stale ranking may no longer match).
    """
    grading.require_no_scene(data_dir)
    storage.read_book_manifest(data_dir, slug)
    ranking.require_current(data_dir, slug)
    pool = scenes.practice_card_ids(data_dir, slug)
    grades = _grades_in_pool(data_dir, slug, pool)
    practised_ids = {grade["card_id"] for grade in grades}
    report = {"cards": len(pool), "practised": len(practised_ids),
              "levels": _level_counts(grades, practised_ids), "weak": _weak_count(grades, practised_ids),
              "last": _last_scene(grades, ranking.card_techniques(data_dir, slug))}
    logger.debug("progress of %s: %s", slug, report)
    return report
