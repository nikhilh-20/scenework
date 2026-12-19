"""Chooses which card to practise next and in which setting. Pure functions: no files are read."""
import logging

from bookpractice import config

logger = logging.getLogger(__name__)


def _card_scores(grades, card_id):
    """The scores of one card, oldest first."""
    return [grade["score"] for grade in grades if grade["card_id"] == card_id]


def _mean_of_recent(scores):
    """The mean of the card's last RECENT_GRADES scores."""
    recent = scores[-config.RECENT_GRADES:]
    return sum(recent) / len(recent)


def _last_practice_position(grades, card_id):
    """Where the card's latest grade sits in the grades list (a smaller number is older)."""
    return max(position for position, grade in enumerate(grades) if grade["card_id"] == card_id)


def _candidate_order(active_ids, grades):
    """All active cards in the order they should be picked, best candidate first.

    1. Cards that have no effective grade yet, in rank order.
    2. Then weak cards: the latest score is below WEAK_SCORE. The card whose
       last RECENT_GRADES scores have the lowest mean comes first; ties go to
       the card that is higher in the rank order.
    3. Then every other card, the one practised longest ago first; ties go to
       the card that is higher in the rank order.
    """
    graded = {grade["card_id"] for grade in grades}
    ungraded = [card_id for card_id in active_ids if card_id not in graded]
    rank = {card_id: place for place, card_id in enumerate(active_ids)}
    practised = [card_id for card_id in active_ids if card_id in graded]
    weak = [card_id for card_id in practised if _card_scores(grades, card_id)[-1] < config.WEAK_SCORE]
    strong = [card_id for card_id in practised if card_id not in weak]
    weak.sort(key=lambda card_id: (_mean_of_recent(_card_scores(grades, card_id)), rank[card_id]))
    strong.sort(key=lambda card_id: (_last_practice_position(grades, card_id), rank[card_id]))
    return ungraded + weak + strong


def pick_card(active_ids_in_rank_order, grades, last_card_id):
    """The id of the card to practise next.

    Cards with no effective grade come first, in rank order. If every card has
    a grade, weak cards (latest score below WEAK_SCORE) come next, the lowest
    mean of their last RECENT_GRADES scores first, ties in rank order. Then the
    other cards, the one practised longest ago first, ties in rank order.
    The card of the previous scene (last_card_id) is skipped in favour of the
    next candidate; it is returned only when it is the single active card.
    """
    if not active_ids_in_rank_order:
        raise ValueError("There are no active cards to choose from.")
    order = _candidate_order(list(active_ids_in_rank_order), grades)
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
    config.SETTINGS wins. `practised` lists every scene, oldest first.
    """
    counts = _setting_counts(card_id, practised)
    fewest = min(counts.values())
    tied = [setting for setting in config.SETTINGS if counts[setting] == fewest]
    if practised and len(tied) > 1:
        tied = [setting for setting in tied if setting != practised[-1]["setting"]] or tied
    logger.debug("pick_setting: counts %s, picked %s", counts, tied[0])
    return tied[0]
