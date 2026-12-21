"""Chooses which card to practise next and in which setting. Pure functions: no files are read.

A card id is any hashable value that the caller uses the same way in the pool, the grades and the
practised scenes. Practice across several books names a card by the pair (slug, card_id), because
card ids repeat from book to book; this module only compares ids and never looks inside them.

A grade is one card of one scene: it has "scene_id", "card_id" and "score". A scene that practises two
cards has two grades with the same scene id. "Graded scenes" are counted by scene id, not by grade.
"""
import logging

from scenework import config

logger = logging.getLogger(__name__)


def _card_scores(grades, card_id):
    """The scores of one card, oldest first."""
    return [grade["score"] for grade in grades if grade["card_id"] == card_id]


def _mean_of_recent(scores):
    """The mean of the card's last RECENT_GRADES scores."""
    recent = scores[-config.RECENT_GRADES:]
    return sum(recent) / len(recent)


def recent_mean(grades, card_id):
    """The mean of the last RECENT_GRADES scores of a card that has at least one grade."""
    return _mean_of_recent(_card_scores(grades, card_id))


def graded_scene_ids(grades):
    """The ids of the graded scenes, oldest first, each once (a scene with two graded cards counts once)."""
    return list(dict.fromkeys(grade["scene_id"] for grade in grades))


def _last_practice_position(grades, card_id):
    """Where the card's latest graded scene sits among the graded scenes (a smaller number is older)."""
    scene_ids = graded_scene_ids(grades)
    return max(scene_ids.index(grade["scene_id"]) for grade in grades if grade["card_id"] == card_id)


def _scenes_since_latest_grade(grades, card_id):
    """How many graded scenes came after the scene of the card's latest grade (the card's own scene,
    and its other card if it was a pair scene, do not count)."""
    return len(graded_scene_ids(grades)) - 1 - _last_practice_position(grades, card_id)


def _is_weak_and_due(grades, card_id):
    """True if the card's latest score is below WEAK_SCORE and at least WEAK_REPEAT_GAP graded scenes have
    happened since that grade. A weak card that is not due yet waits, so it is not repeated at once."""
    weak = _card_scores(grades, card_id)[-1] < config.WEAK_SCORE
    return weak and _scenes_since_latest_grade(grades, card_id) >= config.WEAK_REPEAT_GAP


def _candidate_order(pool_ids, grades):
    """All cards of the pool in the order they should be picked, best candidate first.

    A book can have many cards, so a weak card must not wait until every
    ungraded card was practised. The order has three tiers:
    1. Weak cards that are due: the latest score is below WEAK_SCORE and at
       least WEAK_REPEAT_GAP other graded scenes came after it. The card whose
       last RECENT_GRADES scores have the lowest mean comes first; ties go to
       the card that is higher in the rank order.
    2. Cards that have no effective grade yet, in rank order.
    3. Every other card (weak but not due yet, and strong cards), the one
       practised longest ago first; ties go to the card that is higher in the
       rank order.
    """
    rank = {card_id: place for place, card_id in enumerate(pool_ids)}
    graded = {grade["card_id"] for grade in grades}
    ungraded = [card_id for card_id in pool_ids if card_id not in graded]
    practised = [card_id for card_id in pool_ids if card_id in graded]
    due = [card_id for card_id in practised if _is_weak_and_due(grades, card_id)]
    others = [card_id for card_id in practised if card_id not in due]
    due.sort(key=lambda card_id: (_mean_of_recent(_card_scores(grades, card_id)), rank[card_id]))
    others.sort(key=lambda card_id: (_last_practice_position(grades, card_id), rank[card_id]))
    return due + ungraded + others


def pick_card(pool_ids_in_rank_order, grades, last_card_id):
    """The id of the card to practise next, from the pool (card ids, best first).

    `grades` lists the graded scenes of every book in the pool, oldest first, so the gap that
    keeps a weak card from repeating at once counts graded scenes of all books.

    The order is: weak cards that are due (lowest mean of the last
    RECENT_GRADES scores first), then cards with no grade (rank order), then
    every other card (practised longest ago first). See _candidate_order.
    The card of the previous scene (last_card_id) is skipped in favour of the
    next candidate; it is returned only when it is the single card in the pool.
    """
    if not pool_ids_in_rank_order:
        raise ValueError("There are no cards to choose from.")
    order = _candidate_order(list(pool_ids_in_rank_order), grades)
    choices = [card_id for card_id in order if card_id != last_card_id] or order
    logger.debug("pick_card: order %s, last card %s, picked %s", order, last_card_id, choices[0])
    return choices[0]


def _setting_counts(card_id, practised):
    """How many scenes this card has had in each setting."""
    return {setting: sum(1 for scene in practised
                         if scene["card_id"] == card_id and scene["setting"] == setting)
            for setting in config.SETTINGS}


def pick_setting(card_id, practised):
    """The setting for the card's next scene: "work" or "daily_life" (config.SETTINGS).

    It is the setting this card has been practised in the fewest times. If
    settings tie, the one that the most recent scene (of any card) did not use
    wins. If that still leaves a tie, or no scene exists yet, the first of
    config.SETTINGS wins. `practised` lists every scene (of every book, when practice spans
    several books), oldest first.
    """
    counts = _setting_counts(card_id, practised)
    fewest = min(counts.values())
    tied = [setting for setting in config.SETTINGS if counts[setting] == fewest]
    if practised and len(tied) > 1:
        tied = [setting for setting in tied if setting != practised[-1]["setting"]] or tied
    logger.debug("pick_setting: counts %s, picked %s", counts, tied[0])
    return tied[0]
