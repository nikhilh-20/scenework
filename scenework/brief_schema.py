"""Rules for a scene brief: its fields, its basis in the profile, and that it does not give away the card."""
import logging
import re

from scenework import config, textmatch
from scenework.schema_rules import check_exact_keys, check_passage_shape, check_text

logger = logging.getLogger(__name__)

_PARENTHESISED_PART = re.compile(r"\([^)]*\)")


def _fold(text):
    """Text as it is compared for the answer-key check: matching normalization, then lower case."""
    return textmatch.normalize_for_match(text).lower()


def technique_names(technique):
    """The ways a brief may name the technique: the full name and the name without a parenthesised part.

    "Mirroring (echo)" gives "mirroring (echo)" and "mirroring". Names that are empty after folding are dropped.
    """
    names = {_fold(technique), _fold(_PARENTHESISED_PART.sub(" ", technique))}
    return {name for name in names if name}


def gives_away_card(text, card):
    """True if the text contains the technique's name (either form) or the card's quote."""
    folded = _fold(text)
    return any(name in folded for name in technique_names(card["technique"])) \
        or _fold(card["quote"]) in folded


def gives_away_any_card(text, cards):
    """True if the text gives away any of the cards of the scene (see gives_away_card)."""
    return any(gives_away_card(text, card) for card in cards)


def _field_problems(brief):
    """Every field that is present must be a non-empty string of a limited length."""
    problems = []
    for field in config.BRIEF_FIELDS:
        if field in brief:
            problems.extend(check_text(brief[field], field, config.MAX_BRIEF_FIELD_CHARS))
    return problems


def _scene_id_problems(brief, scene_id):
    """The brief must name the scene it was written for."""
    if isinstance(brief.get("scene_id"), str) and brief["scene_id"] != scene_id:
        return [f"scene_id must be {scene_id}"]
    return []


def _basis_problems(brief, profile_values):
    """profile_basis must be a short passage that is found in one of the profile's answers."""
    basis = brief.get(config.BRIEF_PROFILE_BASIS)
    if not isinstance(basis, str) or not basis.strip():
        return []
    problems = check_passage_shape(basis, config.BRIEF_PROFILE_BASIS,
                                   config.PROFILE_QUOTE_MIN_WORDS, config.PROFILE_QUOTE_MAX_WORDS)
    if not any(textmatch.contains_passage(value, basis) for value in profile_values):
        problems.append(f"{config.BRIEF_PROFILE_BASIS} is not found in the profile")
    return problems


def _give_away_problems(brief, cards):
    """No field except profile_basis may name the technique or copy the quote of any card of the scene."""
    return [f"{field} names the technique or copies the card's quote"
            for field in config.BRIEF_FIELDS
            if field != config.BRIEF_PROFILE_BASIS and isinstance(brief.get(field), str)
            and gives_away_any_card(brief[field], cards)]


def brief_problems(brief, scene_id, cards, profile_values):
    """Every problem of a brief, as a list of messages (empty when the brief is fine).

    cards are the one or two cards of the scene's answer key; the brief must give away none of them.
    """
    problems = check_exact_keys(brief, config.BRIEF_FIELDS, "brief")
    problems += _field_problems(brief)
    problems += _scene_id_problems(brief, scene_id)
    problems += _basis_problems(brief, profile_values)
    problems += _give_away_problems(brief, cards)
    logger.debug("brief of %s: %d problems", scene_id, len(problems))
    return problems
