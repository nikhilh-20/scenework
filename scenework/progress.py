"""A short progress report across every ready book: how many techniques were practised, at which level, and how many are weak.

Everything is worked out from the effective grades (history.py) and the practice pool of each book's
ranking. Nothing is written. The report names a technique, so it refuses to run while a scene is in play.
A book that is not ready for practice (book_status.ready_books) is left out and named in "not_ready".
"""
import logging

from scenework import book_status, config, difficulty, grading, history, practice_pool, ranking
from scenework.errors import BookError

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
    """The cards of the newest graded scene, each with its id, score and the level its next scene will have.

    A scene that practised two cards gives two items, in the order they were graded. An empty list
    when nothing is graded.
    """
    if not grades:
        return []
    newest = [grade for grade in grades if grade["scene_id"] == grades[-1]["scene_id"]]
    return [{"card_id": grade["card_id"], "technique": techniques[grade["card_id"]], "score": grade["score"],
             "level_next": difficulty.card_level(grades, grade["card_id"])} for grade in newest]


def _book_figures(data_dir, slug):
    """The figures of one book: pool size, practised count, level counts, weak count, the cards of its newest
    graded scene ("last_scene", a list) and the time of that grade ("last_time", None without one). The ranking
    must be current (the technique names come from the cards files, which a stale ranking may no longer match)."""
    pool = practice_pool.practice_card_ids(data_dir, slug)
    grades = _grades_in_pool(data_dir, slug, pool)
    practised_ids = {grade["card_id"] for grade in grades}
    return {"cards": len(pool), "practised": len(practised_ids),
            "levels": _level_counts(grades, practised_ids), "weak": _weak_count(grades, practised_ids),
            "last_scene": _last_scene(grades, ranking.card_techniques(data_dir, slug)),
            "last_time": grades[-1]["time"] if grades else None}


def _newest_last(figures):
    """The "last_scene" of the book whose newest grade is the latest in time (an empty list when no book has a grade).

    Books with the same time keep the order of the list, and the later book wins."""
    graded = [book for book in figures if book["last_scene"]]
    if not graded:
        return []
    return sorted(graded, key=lambda book: book["last_time"])[-1]["last_scene"]


def _combine(figures, not_ready):
    """The report of all books together: counts are summed, "last_scene" is the newest graded scene of any book."""
    levels = {level: sum(book["levels"][level] for book in figures) for level in config.DIFFICULTY_LEVELS}
    return {"cards": sum(book["cards"] for book in figures),
            "practised": sum(book["practised"] for book in figures), "levels": levels,
            "weak": sum(book["weak"] for book in figures), "last_scene": _newest_last(figures),
            "not_ready": not_ready}


def practice_progress(data_dir):
    """The progress report of every ready book together: card counts, the levels, the weak cards, the
    cards of the newest graded scene and the books that are not ready.

    "cards" is the size of the practice pools. "practised" counts the pool cards that have an
    effective grade. "levels" and "weak" count over the practised cards only. "last_scene" lists the
    cards of the newest graded scene (one item, or two for a pair scene) and is empty when nothing is
    graded. Refused while a scene is in play, and when no book is ready.
    """
    grading.require_no_scene(data_dir)
    readiness = book_status.ready_books(data_dir)
    if not readiness["ready"]:
        raise BookError(config.NO_BOOK_READY_MESSAGE)
    figures = [_book_figures(data_dir, slug) for slug in readiness["ready"]]
    report = _combine(figures, readiness["not_ready"])
    logger.debug("progress of %s: %s", readiness["ready"], report)
    return report
