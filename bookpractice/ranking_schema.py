"""Format check of the ranker's output: groups of duplicate cards with scores and a profile quote."""
import logging

from bookpractice import config, textmatch
from bookpractice.errors import SchemaError
from bookpractice.schema_rules import check_exact_keys, check_passage_shape, check_text

logger = logging.getLogger(__name__)


def _score_problems(value, label):
    """A score is a real integer (not true/false) from SCORE_MIN to SCORE_MAX."""
    if isinstance(value, bool) or not isinstance(value, int):
        return [f"{label} must be an integer, got {value!r}"]
    if not config.SCORE_MIN <= value <= config.SCORE_MAX:
        return [f"{label} must be from {config.SCORE_MIN} to {config.SCORE_MAX}, got {value}"]
    return []


def _id_list_problems(value, label):
    """The value is a list in which every item is a string."""
    if not isinstance(value, list):
        return [f"{label} must be a list"]
    return [f"{label} holds a value that is not a string: {item!r}" for item in value
            if not isinstance(item, str)]


def _profile_quote_problems(quote, relevance, profile_values, label):
    """The quote is empty (allowed only for relevance 0) or a passage found in a profile answer."""
    if not isinstance(quote, str):
        return [f"{label} must be a string"]
    if not quote.strip():
        if relevance == 0 and not isinstance(relevance, bool):
            return []
        return [f"{label} is empty; it may be empty only when relevance is 0"]
    problems = check_passage_shape(quote, label, config.PROFILE_QUOTE_MIN_WORDS,
                                   config.PROFILE_QUOTE_MAX_WORDS)
    if not any(textmatch.contains_passage(value, quote) for value in profile_values):
        problems.append(f"{label} is not found in the profile: {quote}")
    return problems


def _group_problems(group, number, profile_values):
    """Every format problem of one group (keys, types, scores, quote)."""
    label = f"group {number}"
    if not isinstance(group, dict):
        return [f"{label} must be an object"]
    problems = check_exact_keys(group, config.GROUP_KEYS, label)
    if "primary" in group and not isinstance(group["primary"], str):
        problems.append(f"{label} primary must be a string")
    for key in ("duplicates", "related"):
        if key in group:
            problems.extend(_id_list_problems(group[key], f"{label} {key}"))
    for key in ("centrality", "relevance"):
        if key in group:
            problems.extend(_score_problems(group[key], f"{label} {key}"))
    if "reason" in group:
        problems.extend(check_text(group["reason"], f"{label} reason"))
    if "profile_quote" in group:
        problems.extend(_profile_quote_problems(group["profile_quote"], group.get("relevance"),
                                                profile_values, f"{label} profile_quote"))
    return problems


def _ids(group, key):
    """The string ids under key in a group, or [] when the group or the value has the wrong shape."""
    if not isinstance(group, dict):
        return []
    value = group.get(key)
    items = [value] if key == "primary" else value
    if not isinstance(items, list):
        return []
    return [item for item in items if isinstance(item, str)]


def _unknown_id_problems(groups, known_ids):
    """Every id named anywhere (primary, duplicates, related) must be a real card id."""
    problems = []
    for number, group in enumerate(groups, start=1):
        for key in ("primary", "duplicates", "related"):
            for card_id in _ids(group, key):
                if card_id not in known_ids:
                    problems.append(f"group {number} {key} names an unknown card id: {card_id}")
    return problems


def _coverage_problems(groups, known_ids):
    """Every card id appears exactly once across all primaries and duplicates."""
    counts = {}
    for group in groups:
        for card_id in _ids(group, "primary") + _ids(group, "duplicates"):
            counts[card_id] = counts.get(card_id, 0) + 1
    problems = [f"card id {card_id} appears {count} times as a primary or duplicate; it must appear once"
                for card_id, count in sorted(counts.items()) if count > 1 and card_id in known_ids]
    missing = sorted(known_ids - set(counts))
    if missing:
        problems.append(f"card ids missing from every group: {', '.join(missing)}")
    return problems


def _self_related_problems(groups):
    """A group's related list must not hold the group's own primary or duplicates."""
    problems = []
    for number, group in enumerate(groups, start=1):
        own = set(_ids(group, "primary")) | set(_ids(group, "duplicates"))
        for card_id in _ids(group, "related"):
            if card_id in own:
                problems.append(f"group {number} related holds a card of its own group: {card_id}")
    return problems


def validate_ranking(obj, known_ids, profile_values):
    """Return the groups of a well-formed ranker output.

    known_ids is the set of every card id of the book. Collects every problem
    and raises one SchemaError that lists them all.
    """
    problems = check_exact_keys(obj, config.RANKING_KEYS, "output")
    groups = obj.get("groups")
    if "groups" in obj and (not isinstance(groups, list) or not groups):
        problems.append("groups must be a non-empty list")
    elif "groups" in obj:
        for number, group in enumerate(groups, start=1):
            problems.extend(_group_problems(group, number, profile_values))
        problems.extend(_unknown_id_problems(groups, known_ids))
        problems.extend(_coverage_problems(groups, known_ids))
        problems.extend(_self_related_problems(groups))
    if problems:
        logger.debug("ranking output rejected with %d problems", len(problems))
        raise SchemaError(problems)
    return groups
