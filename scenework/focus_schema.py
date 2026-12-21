"""Format check of the focus matcher's output: the user's words and the ids of the cards that fit them."""
import logging

from scenework import config
from scenework.errors import SchemaError
from scenework.schema_rules import check_exact_keys, check_text

logger = logging.getLogger(__name__)


def _id_problems(card_ids, known_ids):
    """The ids are a list of strings, each a real card id, none repeated, at most FOCUS_MAX_CARDS of them."""
    if not isinstance(card_ids, list):
        return ["card_ids must be a list"]
    problems = [f"card_ids holds a value that is not a string: {item!r}" for item in card_ids
                if not isinstance(item, str)]
    texts = [item for item in card_ids if isinstance(item, str)]
    problems += [f"card_ids names an unknown card id: {card_id}" for card_id in texts if card_id not in known_ids]
    repeated = sorted({card_id for card_id in texts if texts.count(card_id) > 1})
    problems += [f"card_ids lists {card_id} more than once" for card_id in repeated]
    if len(card_ids) > config.FOCUS_MAX_CARDS:
        problems.append(f"card_ids has {len(card_ids)} ids; it may have at most {config.FOCUS_MAX_CARDS}")
    return problems


def validate_focus(obj, known_ids):
    """Return (focus text, card ids) of a well-formed matcher output.

    known_ids is the set of every card id of the book. An empty card_ids list is
    valid: it means that no technique of the book fits the focus. Collects every
    problem and raises one SchemaError that lists them all.
    """
    problems = check_exact_keys(obj, config.FOCUS_KEYS, "output")
    if "focus" in obj:
        problems += check_text(obj["focus"], "focus", config.FOCUS_MAX_CHARS)
    if "card_ids" in obj:
        problems += _id_problems(obj["card_ids"], known_ids)
    if problems:
        logger.debug("focus output rejected with %d problems", len(problems))
        raise SchemaError(problems)
    return obj["focus"], obj["card_ids"]
