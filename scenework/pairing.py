"""Decides whether a scene practises a second, related card together with its main card, and which one.

Pure functions: no files are read. Cards are named the way scheduler.py names them: by the pair
(slug, card_id). The caller gives the related cards of the main card (read from the ranking by
practice_pool.related_primaries); this module only applies the rules:

- the main card has been graded before;
- at least PAIR_SCENE_GAP graded scenes have happened since the last scene that practised two cards
  (or, when none did, in all);
- some related card is in the practice pool and has been graded before.

The second card is the candidate with the lowest mean of its last RECENT_GRADES scores; ties go to the
card that is higher in the pool's order.
"""
import logging

from scenework import config, scheduler

logger = logging.getLogger(__name__)


def pair_scene_ids(practised):
    """The ids of the scenes that practised two cards: those with two entries in the practised scenes
    (graded or not), oldest first."""
    counts = {}
    for scene in practised:
        counts[scene["scene_id"]] = counts.get(scene["scene_id"], 0) + 1
    return [scene_id for scene_id in dict.fromkeys(scene["scene_id"] for scene in practised)
            if counts[scene_id] > 1]


def graded_scenes_since_last_pair(grades, practised):
    """How many graded scenes came after the last pair scene; all graded scenes when there was no pair scene.

    `practised` lists every scene that counts, graded or not, so a pair scene whose cards the judge could
    not grade still counts as the last pair scene. Both lists are oldest first.
    """
    graded = set(scheduler.graded_scene_ids(grades))
    pairs = pair_scene_ids(practised)
    if not pairs:
        return len(graded)
    order = list(dict.fromkeys(scene["scene_id"] for scene in practised))
    after_last_pair = order[order.index(pairs[-1]) + 1:]
    return sum(1 for scene_id in after_last_pair if scene_id in graded)


def _graded_candidates(main, related, pool, grades):
    """The related cards that may be the second card: in the pool, not the main card, graded before.
    Each is listed once, in the pool's order."""
    graded = {grade["card_id"] for grade in grades}
    wanted = set(related)
    return [pair for pair in pool if pair in wanted and pair != main and pair in graded]


def choose_second_card(main, related, pool, grades, practised):
    """The (slug, card_id) of the second card for a scene whose main card is `main`, or None for a single-card scene.

    `related` lists the cards that the main card's ranking group links to (already mapped to the
    primary card of their own group). `pool` is the practice pool in rank order. `grades` and
    `practised` are the merged effective grades and practised scenes of every book, oldest first.
    """
    if not any(grade["card_id"] == main for grade in grades):
        logger.debug("pairing: main card %s has no grade yet", main)
        return None
    since = graded_scenes_since_last_pair(grades, practised)
    if since < config.PAIR_SCENE_GAP:
        logger.debug("pairing: only %d graded scenes since the last pair scene (need %d)", since,
                     config.PAIR_SCENE_GAP)
        return None
    candidates = _graded_candidates(main, related, pool, grades)
    if not candidates:
        logger.debug("pairing: main card %s has no graded related card in the pool", main)
        return None
    rank = {pair: place for place, pair in enumerate(pool)}
    second = min(candidates, key=lambda pair: (scheduler.recent_mean(grades, pair), rank[pair]))
    logger.debug("pairing: main card %s with %s (candidates %s)", main, second, candidates)
    return second
