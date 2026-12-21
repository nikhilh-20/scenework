"""Reads practice data across every ready book: the merged pool of cards, the merged grades, the
scenes practised so far and the card of the newest scene.

Storage stays per book: each book keeps its own ranking, history and scenes. Only the choice of the
next card looks across books. Inside this module and the scheduler a card is named by the pair
(slug, card_id), because card ids are unique only within one book. The functions here read files and
return plain lists; scheduler.py and difficulty.py work on them without reading any file.
"""
import logging

from scenework import config, history, ranking, scene_state

logger = logging.getLogger(__name__)


def practice_card_ids(data_dir, slug):
    """The card ids practice goes through in one book, best first: the primary card of every group in ranking.json.

    Every group counts, also one with relevance 0, so the whole book is practised over time. A
    ranking.json written before that change also has an "active" list; it is ignored (see
    ranking.read_groups).
    """
    return [group["primary"] for group in ranking.read_groups(data_dir, slug)]


def _merge_key(slug, position, group):
    """How one group sorts among the groups of all books: higher score first, then higher relevance,
    then the card's place in its own book's order, then the slug."""
    return (-group["score"], -group["relevance"], position, slug)


def merged_pool(data_dir, slugs, allowed=None):
    """The (slug, card_id) pairs of the books' practice pools in one order, best first.

    The books' scores (centrality + relevance) are on the same scale, so sorting by score
    interleaves the books by how useful each card is. `allowed` maps a slug to the set of card ids
    that may be used; when it is given, a book that is not in it adds no cards.
    """
    keyed = []
    for slug in slugs:
        if allowed is not None and slug not in allowed:
            continue
        for position, group in enumerate(ranking.read_groups(data_dir, slug)):
            if allowed is None or group["primary"] in allowed[slug]:
                keyed.append((_merge_key(slug, position, group), (slug, group["primary"])))
    pool = [pair for _, pair in sorted(keyed, key=lambda item: item[0])]
    logger.debug("merged pool of %s: %d cards", list(slugs), len(pool))
    return pool


def _tagged(entry, slug):
    """A grade or practised scene of one book with its card named by the (slug, card_id) pair."""
    return {**entry, "card_id": (slug, entry["card_id"])}


def _oldest_first(entries):
    """Entries from several books merged by their "time" field, oldest first. Entries with the same
    time keep the order they came in (book order, then the book's own order)."""
    return sorted(entries, key=lambda entry: entry["time"])


def merged_grades(data_dir, slugs):
    """The effective grades of the books merged oldest first, each with its card as (slug, card_id)."""
    grades = _oldest_first([_tagged(grade, slug) for slug in slugs
                            for grade in history.effective_grades(data_dir, slug)])
    logger.debug("merged grades of %s: %d grades", list(slugs), len(grades))
    return grades


def merged_practised(data_dir, slugs):
    """Every scene that still counts as practice in the books, graded or not, merged oldest first."""
    scenes = _oldest_first([_tagged(scene, slug) for slug in slugs
                            for scene in history.practised_scenes(data_dir, slug)])
    logger.debug("merged practised scenes of %s: %d scenes", list(slugs), len(scenes))
    return scenes


def last_card(states_by_slug):
    """The (slug, card_id) of the newest scene that was not abandoned in any book, or None.

    states_by_slug maps each slug to the book's scene states, oldest first. The newest is the one
    with the latest "created" time; equal times keep the order of the books.
    """
    kept = [state for states in states_by_slug.values() for state in states
            if state["status"] != config.SCENE_ABANDONED]
    if not kept:
        return None
    newest = sorted(kept, key=lambda state: state["created"])[-1]
    return (newest["slug"], newest["card_id"])


def read_all_states(data_dir, slugs):
    """The scene states of each book, as {slug: states oldest first}."""
    return {slug: scene_state.list_states(data_dir, slug) for slug in slugs}
