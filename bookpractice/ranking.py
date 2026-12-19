"""Orchestrates the check of the ranker's output and writes ranking.json.

ranking.json always reflects the latest ranker run: a file of an earlier run is
moved to the book's superseded/ folder, never deleted. A ranking also records the
hash of the profile and of the cards it was made from, so a change to either
shows up as "stale".
"""
import logging

from bookpractice import checklog, config, jsonstrict, profile, ranking_schema, scene_state, storage
from bookpractice.errors import BookError, SchemaError

logger = logging.getLogger(__name__)


def _result(status, attempt, active, active_techniques, problems):
    """The result dict that the command prints and the skill reads."""
    return {"status": status, "attempt": attempt, "active": active,
            "active_techniques": active_techniques, "problems": problems}


def _log_check(data_dir, slug, check, attempt, **fields):
    """Append one record to the book's checks.jsonl, tagged with the attempt."""
    checklog.log_check(data_dir, slug, check, attempt=attempt, **fields)


def _check_attempt(attempt):
    """The attempt number must be from 1 to MAX_RANKER_ATTEMPTS."""
    if not 1 <= attempt <= config.MAX_RANKER_ATTEMPTS:
        raise BookError(f"The attempt number must be from 1 to {config.MAX_RANKER_ATTEMPTS}.")


def _supersede_and_log(data_dir, slug, attempt, paths):
    """Move each existing file to superseded/ and log each move in checks.jsonl. Returns how many moved."""
    return checklog.supersede_and_log(data_dir, slug, paths, attempt=attempt)


def card_techniques(data_dir, slug):
    """Map every card id in the book's cards files to its technique name.

    A book with no cards files, or with files that hold no cards, is a BookError:
    there is nothing to rank, and the ranker cannot be blamed for it.
    """
    techniques = {card["id"]: card["technique"]
                  for path in storage.card_file_paths(data_dir, slug)
                  for card in storage.read_json(path)["cards"]}
    if not techniques:
        raise BookError(config.NO_CARDS_MESSAGE)
    logger.debug("book %s: %d cards", slug, len(techniques))
    return techniques


def _cards_sha256(data_dir, slug):
    """One hash over the bytes of all the cards files, in name order."""
    return storage.sha256_files(storage.card_file_paths(data_dir, slug))


def _ranked_groups(groups):
    """Each group with its score (centrality + relevance), best first.

    Ties on the score are broken by higher relevance, then by the primary id.
    """
    scored = [{**group, "score": group["centrality"] + group["relevance"]} for group in groups]
    return sorted(scored, key=lambda g: (-g["score"], -g["relevance"], g["primary"]))


def _active_ids(ranked_groups):
    """Primary ids of the best ACTIVE_CARD_COUNT groups. A group with relevance 0 is never active."""
    relevant = [group["primary"] for group in ranked_groups if group["relevance"] > 0]
    return relevant[:config.ACTIVE_CARD_COUNT]


def _accept(data_dir, slug, attempt, groups, techniques):
    """Write ranking.json from a valid reply, superseding any earlier one."""
    ranked = _ranked_groups(groups)
    active = _active_ids(ranked)
    _supersede_and_log(data_dir, slug, attempt, [storage.ranking_path(data_dir, slug)])
    storage.write_json_atomic(storage.ranking_path(data_dir, slug), {
        "schema_version": config.SCHEMA_VERSION,
        "profile_sha256": profile.profile_sha256(data_dir),
        "cards_sha256": _cards_sha256(data_dir, slug),
        "groups": ranked, "active": active})
    _log_check(data_dir, slug, config.CHECK_RANKING_RESULT, attempt, status=config.STATUS_ACCEPTED,
               groups=len(ranked), active=active, problems=[])
    logger.debug("ranking attempt %d accepted: %d groups, %d active", attempt, len(ranked), len(active))
    return _result(config.STATUS_ACCEPTED, attempt, active, [techniques[card_id] for card_id in active], [])


def _reject(data_dir, slug, attempt, error):
    """A reply that breaks the rules is never repaired: retry while attempts remain, else fail.

    Each problem is logged on its own line. An old ranking.json is superseded so
    that no ranking from an earlier run stays active.
    """
    for problem in error.problems:
        _log_check(data_dir, slug, config.CHECK_RANKING_PROBLEM, attempt, problem=problem)
    status = config.STATUS_FAILED if attempt >= config.MAX_RANKER_ATTEMPTS else config.STATUS_RETRY
    _supersede_and_log(data_dir, slug, attempt, [storage.ranking_path(data_dir, slug)])
    _log_check(data_dir, slug, config.CHECK_RANKING_RESULT, attempt, status=status, groups=0,
               active=[], problems=error.problems)
    logger.debug("ranking attempt %d: %s, %d problems", attempt, status, len(error.problems))
    return _result(status, attempt, [], [], error.problems)


def check_ranking(data_dir, slug, attempt):
    """Check raw/ranking-aK.json and, if it is valid, write ranking.json.

    Statuses: "accepted" (ranking.json written), "retry" (a problem, attempts
    remain) and "failed" (a problem on the last attempt). After "retry" and
    "failed" there is no ranking.json. A missing or invalid profile or a book
    without cards is a BookError, because the ranker cannot be blamed for it.
    So is a call while a practice scene is in play: the result lists the
    active techniques, which the main session must not see.
    """
    if scene_state.scene_in_play(data_dir):
        raise BookError(config.NOT_DURING_SCENE_MESSAGE)
    _check_attempt(attempt)
    techniques = card_techniques(data_dir, slug)
    profile_values = profile.profile_text_values(data_dir)
    try:
        reply = jsonstrict.load_object(storage.raw_ranking_path(data_dir, slug, attempt))
        groups = ranking_schema.validate_ranking(reply, set(techniques), profile_values)
    except SchemaError as error:
        return _reject(data_dir, slug, attempt, error)
    return _accept(data_dir, slug, attempt, groups, techniques)


def reset_ranking(data_dir, slug):
    """Start the ranking afresh: supersede ranking.json and every ranker reply file.

    The skill calls this before the first ranker run. The ranker's replies are
    written to files that never overwrite, so earlier reply files must be moved
    out of the way first, or the next run could not start at attempt 1.
    """
    storage.read_book_manifest(data_dir, slug)
    paths = [storage.ranking_path(data_dir, slug), *storage.raw_ranking_paths(data_dir, slug)]
    moved = _supersede_and_log(data_dir, slug, None, paths)
    logger.debug("ranking of %s reset: %d files superseded", slug, moved)
    return {"status": config.STATUS_RESET, "superseded": moved}


def ranking_state(data_dir, slug):
    """"missing" (no ranking.json), "current", or "stale" (profile or cards changed since it was made)."""
    path = storage.ranking_path(data_dir, slug)
    if not path.is_file():
        return config.RANKING_STATUS_MISSING
    saved = storage.read_json(path)
    if not isinstance(saved, dict):
        logger.debug("ranking file %s holds %s, not an object", path, type(saved).__name__)
        raise BookError(f"A saved file is damaged: {path}.")
    current = (saved.get("profile_sha256") == profile.profile_sha256(data_dir)
               and saved.get("cards_sha256") == _cards_sha256(data_dir, slug))
    state = config.RANKING_STATUS_CURRENT if current else config.RANKING_STATUS_STALE
    logger.debug("ranking of %s is %s", slug, state)
    return state
