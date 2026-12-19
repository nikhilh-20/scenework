"""Format check of the book-analyst's output for one chapter."""
import logging

from bookpractice import config
from bookpractice.errors import SchemaError
from bookpractice.schema_rules import (check_chapter_number, check_exact_keys, check_passage_shape,
                                       check_text)

logger = logging.getLogger(__name__)


def _card_problems(card, number):
    """Every format problem of one card (keys, text fields, quote shape)."""
    label = f"card {number}"
    if not isinstance(card, dict):
        return [f"{label} must be an object"]
    problems = check_exact_keys(card, config.CARD_FIELDS, label)
    for field in config.CARD_FIELDS:
        if field not in card:
            continue
        field_problems = check_text(card[field], f"{label} {field}", config.MAX_CARD_FIELD_CHARS)
        problems.extend(field_problems)
        if field == "quote" and not field_problems:
            problems.extend(check_passage_shape(card[field], f"{label} quote",
                                                 config.QUOTE_MIN_WORDS, config.QUOTE_MAX_WORDS))
    return problems


def _cards_list_problems(cards):
    """Problems of the cards list itself and of every card in it."""
    if not isinstance(cards, list):
        return ["cards must be a list"]
    problems = []
    if len(cards) > config.MAX_CARDS_PER_CHAPTER:
        problems.append(f"cards has {len(cards)} items; the most allowed is {config.MAX_CARDS_PER_CHAPTER}")
    for number, card in enumerate(cards, start=1):
        problems.extend(_card_problems(card, number))
    return problems


def validate_analyst_output(obj, expected_chapter):
    """Return the raw card dicts of a well-formed analyst output.

    Collects every problem and raises one SchemaError that lists them all. An
    empty cards list is valid: a chapter may teach no technique.
    """
    problems = check_exact_keys(obj, config.ANALYST_KEYS, "output")
    if "chapter" in obj:
        problems.extend(check_chapter_number(obj["chapter"], expected_chapter))
    if "cards" in obj:
        problems.extend(_cards_list_problems(obj["cards"]))
    if problems:
        logger.debug("analyst output rejected with %d problems", len(problems))
        raise SchemaError(problems)
    return obj["cards"]
