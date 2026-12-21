"""Pure rules for choosing the second card of a pair scene."""
from scenework import config, pairing

A = "demo"
MAIN, X, Y, Z = (A, "main"), (A, "x"), (A, "y"), (A, "z")
POOL = [MAIN, X, Y, Z]


def grade(scene, card, score=2):
    return {"scene_id": scene, "card_id": card, "score": score}


def scene(scene_id, setting="work", *cards):
    """The practised entries of one scene: one per card."""
    return [{"scene_id": scene_id, "card_id": card, "setting": setting} for card in cards]


def single_scenes(count, card=X, score=2, start=0):
    """count graded single-card scenes: (grades, practised)."""
    ids = [f"s{number:03d}" for number in range(start, start + count)]
    return [grade(scene_id, card, score) for scene_id in ids], \
        [entry for scene_id in ids for entry in scene(scene_id, "work", card)]


def history(*parts):
    """Join several (grades, practised) parts, oldest first."""
    return [g for grades, _ in parts for g in grades], [p for _, practised in parts for p in practised]


def choose(grades, practised, related=(X, Y), pool=POOL, main=MAIN):
    return pairing.choose_second_card(main, list(related), pool, grades, practised)


def main_graded(count=1, start=0):
    return single_scenes(count, MAIN, 2, start)


# --- the gap ------------------------------------------------------------------------------------------------

def test_gap_counts_all_graded_scenes_when_there_was_no_pair_scene():
    grades, practised = history(main_graded(1, 0), single_scenes(config.PAIR_SCENE_GAP - 1, X, 2, 1))
    assert pairing.graded_scenes_since_last_pair(grades, practised) == config.PAIR_SCENE_GAP
    assert choose(grades, practised) is not None


def test_one_scene_short_of_the_gap_gives_no_pair():
    grades, practised = history(main_graded(1, 0), single_scenes(config.PAIR_SCENE_GAP - 2, X, 2, 1))
    assert choose(grades, practised) is None


def test_the_gap_counts_from_the_last_pair_scene():
    pair = ([grade("s000", MAIN), grade("s000", X)], scene("s000", "work", MAIN, X))
    just_enough = history(pair, single_scenes(config.PAIR_SCENE_GAP, Y, 2, 1))
    assert pairing.graded_scenes_since_last_pair(*just_enough) == config.PAIR_SCENE_GAP
    assert choose(*just_enough) is not None
    too_few = history(pair, single_scenes(config.PAIR_SCENE_GAP - 1, Y, 2, 1))
    assert choose(*too_few) is None


def test_only_the_last_pair_scene_matters():
    old_pair = ([grade("s000", MAIN), grade("s000", X)], scene("s000", "work", MAIN, X))
    new_pair = ([grade("s004", MAIN), grade("s004", X)], scene("s004", "work", MAIN, X))
    parts = history(old_pair, single_scenes(3, Y, 2, 1), new_pair, single_scenes(1, Y, 2, 5))
    assert pairing.graded_scenes_since_last_pair(*parts) == 1


def test_a_pair_scene_the_judge_could_not_grade_still_resets_the_gap():
    ungraded_pair = ([], scene("s001", "work", MAIN, X))      # two entries, no effective grade
    grades, practised = history(main_graded(1, 0), ungraded_pair, single_scenes(config.PAIR_SCENE_GAP - 1, Y, 2, 2))
    assert pairing.graded_scenes_since_last_pair(grades, practised) == config.PAIR_SCENE_GAP - 1
    assert choose(grades, practised) is None


def test_ungraded_single_scenes_do_not_count_toward_the_gap():
    grades, practised = history(main_graded(1, 0), single_scenes(config.PAIR_SCENE_GAP - 2, X, 2, 1),
                                ([], scene("s050", "work", Y)))
    assert pairing.graded_scenes_since_last_pair(grades, practised) == config.PAIR_SCENE_GAP - 1
    assert choose(grades, practised) is None


def test_a_pair_scene_sets_the_gap_back_to_zero():
    pair = ([grade("s001", X), grade("s001", Y)], scene("s001", "work", X, Y))
    grades, practised = history(main_graded(1, 0), pair)
    assert pairing.graded_scenes_since_last_pair(grades, practised) == 0


def test_the_gap_counts_scenes_of_other_books_too():
    other = ("other", "c")
    grades = [grade("s000", MAIN), grade("s001", other), grade("s002", other)]
    practised = [{"scene_id": g["scene_id"], "card_id": g["card_id"], "setting": "work"} for g in grades]
    assert choose(grades, practised, related=[other], pool=[MAIN, other]) == other


# --- the other conditions ----------------------------------------------------------------------------------

def ready_history():
    return history(main_graded(1, 0), single_scenes(config.PAIR_SCENE_GAP - 1, X, 2, 1))


def test_no_pair_when_the_main_card_has_no_grade():
    grades, practised = single_scenes(config.PAIR_SCENE_GAP + 1, X)
    assert choose(grades, practised) is None


def test_no_pair_when_no_related_card_is_given():
    assert choose(*ready_history(), related=()) is None


def test_no_pair_when_no_related_card_is_in_the_pool():
    grades, practised = ready_history()
    assert choose(grades, practised, related=[X], pool=[MAIN, Y, Z]) is None


def test_no_pair_when_no_related_card_has_a_grade():
    grades, practised = ready_history()
    assert choose(grades, practised, related=[Y, Z]) is None


def test_the_main_card_is_never_its_own_second_card():
    assert choose(*ready_history(), related=[MAIN]) is None
    assert choose(*ready_history(), related=[MAIN, X]) == X


def test_a_related_card_that_is_not_graded_is_skipped_for_one_that_is():
    assert choose(*ready_history(), related=[Y, X]) == X


# --- the choice of the second card -------------------------------------------------------------------------

def test_the_candidate_with_the_lowest_recent_mean_is_the_second_card():
    grades, practised = history(main_graded(1, 0), single_scenes(1, X, 3, 1), single_scenes(1, Y, 1, 2),
                                single_scenes(1, Z, 2, 3))
    assert choose(grades, practised, related=[X, Y, Z]) == Y


def test_only_the_last_scores_of_a_candidate_count():
    # x: 0, 0, 0, 0 then 3, 3, 3 -> last three 3.0. y: 2, 2, 2 -> 2.0. y is lower.
    xs = single_scenes(4, X, 0, 1)
    more_xs = single_scenes(3, X, 3, 5)
    grades, practised = history(main_graded(1, 0), xs, more_xs, single_scenes(3, Y, 2, 8))
    assert choose(grades, practised, related=[X, Y]) == Y


def test_ties_go_to_the_card_higher_in_the_pool():
    grades, practised = history(main_graded(1, 0), single_scenes(1, X, 2, 1), single_scenes(1, Y, 2, 2),
                                single_scenes(1, Z, 2, 3))
    assert choose(grades, practised, related=[Z, Y, X]) == X
    assert choose(grades, practised, related=[Z, Y, X], pool=[MAIN, Z, Y, X]) == Z


def test_a_related_card_listed_twice_is_one_candidate():
    assert choose(*ready_history(), related=[X, X]) == X
