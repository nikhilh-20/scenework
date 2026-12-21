import pytest

from scenework import config, scheduler

ACTIVE = ["a", "b", "c", "d"]


def grades(*pairs):
    """Grades oldest first from (card_id, score) pairs; each is a scene of its own."""
    return [{"scene_id": f"scene-{number}", "card_id": card_id, "score": score}
            for number, (card_id, score) in enumerate(pairs)]


def pair_scene_grades(*scenes):
    """Grades oldest first from scenes given as ((card_id, score), ...): a scene with two cards has two grades."""
    return [{"scene_id": f"scene-{number}", "card_id": card_id, "score": score}
            for number, scene in enumerate(scenes) for card_id, score in scene]


def scenes(*pairs):
    return [{"card_id": card_id, "setting": setting} for card_id, setting in pairs]


# --- pick_card -----------------------------------------------------------------------------------------

def test_tier_ungraded_ungraded_cards_first_in_rank_order():
    assert scheduler.pick_card(ACTIVE, grades(("a", 0), ("c", 0)), None) == "b"
    assert scheduler.pick_card(ACTIVE, [], None) == "a"


def test_ungraded_card_beats_a_weak_graded_card():
    assert scheduler.pick_card(["a", "b"], grades(("a", 0)), None) == "b"


def test_tier_due_weak_weak_card_with_the_lowest_recent_mean_first():
    history = grades(("a", 1), ("b", 0), ("c", 1), ("d", 3))
    assert scheduler.pick_card(ACTIVE, history, None) == "b"


def test_tier_due_weak_uses_only_the_last_three_scores():
    # a: 3,3,3 then 1,0 -> last three 3,1,0 = 1.33 (latest 0 is weak); b: 1 -> 1.0
    history = grades(("a", 3), ("a", 3), ("a", 3), ("a", 1), ("a", 0), ("b", 1), ("c", 3), ("d", 3))
    assert scheduler.pick_card(ACTIVE, history, None) == "b"


def test_tier_due_weak_all_scores_old_ones_do_not_count_beyond_three():
    # a: 0,0,0,0,1 -> last three 0,0,1 = 0.33; b: 1,1,1 -> 1.0
    history = grades(("a", 0), ("a", 0), ("a", 0), ("a", 0), ("a", 1), ("b", 1), ("b", 1), ("b", 1),
                     ("c", 3), ("d", 3))
    assert scheduler.pick_card(ACTIVE, history, None) == "a"


def test_tier_due_weak_ties_go_to_the_higher_ranked_card():
    history = grades(("c", 1), ("b", 1), ("a", 3), ("d", 3))
    assert scheduler.pick_card(ACTIVE, history, None) == "b"


def test_a_card_is_weak_by_its_latest_score_not_its_mean():
    # a: 0,0,3 has the lowest mean (1.0) but its latest score is 3, so it is not weak.
    # b: 2,1 has mean 1.5 and its latest score is 1, so it is weak and goes first.
    history = grades(("a", 0), ("a", 0), ("a", 3), ("b", 2), ("b", 1), ("c", 3), ("d", 3))
    assert scheduler.pick_card(ACTIVE, history, None) == "b"


def test_a_score_of_exactly_the_weak_limit_is_not_weak():
    history = grades(("a", 2), ("b", 3), ("c", 3), ("d", 3))
    assert scheduler.pick_card(ACTIVE, history, None) == "a"     # not weak: oldest latest practice


def test_tier_others_oldest_latest_practice_first():
    history = grades(("a", 3), ("b", 3), ("c", 3), ("d", 3), ("a", 3))
    assert scheduler.pick_card(ACTIVE, history, None) == "b"


def test_tier_others_ties_in_rank_order_when_positions_match():
    # Positions are unique per grade, so the tie-break is only a stable fallback; check order is stable.
    assert scheduler.pick_card(["b", "a"], grades(("b", 3), ("a", 3)), None) == "b"


def test_the_last_card_is_skipped_for_the_next_candidate():
    assert scheduler.pick_card(ACTIVE, [], "a") == "b"


def test_the_last_card_is_skipped_across_tiers():
    # c is weak and due (tier 1) and was the last card: the next candidate is the ungraded card a (tier 2).
    history = grades(("c", 0), ("b", 3), ("d", 3))
    assert scheduler.pick_card(["a", "b", "c", "d"], history, "c") == "a"
    assert scheduler.pick_card(["a", "b", "c", "d"], history, None) == "c"


def test_the_last_card_that_is_ungraded_is_skipped_for_the_next_ungraded_card():
    assert scheduler.pick_card(["a", "b", "c"], grades(("c", 3)), "a") == "b"


def test_a_single_active_card_is_returned_even_if_it_was_the_last():
    assert scheduler.pick_card(["a"], [], "a") == "a"


def test_grades_of_cards_that_are_not_active_are_ignored():
    assert scheduler.pick_card(["a", "b"], grades(("z", 0), ("a", 3)), None) == "b"


def test_no_active_cards_is_an_error():
    with pytest.raises(ValueError):
        scheduler.pick_card([], [], None)


# --- the three tiers --------------------------------------------------------------------------------

POOL = ["a", "b", "c", "d", "e"]


def candidate_order(pool, *pairs):
    return scheduler._candidate_order(pool, grades(*pairs))


def test_the_order_has_due_weak_cards_then_ungraded_cards_then_the_others():
    # c: weak, two scenes after it -> due.  e: ungraded.  a, b: strong, a practised before b.  d: weak, not due.
    history = [("a", 3), ("c", 0), ("b", 3), ("d", 1), ("a", 3)]
    # a's latest grade is the last one; b is at position 2; d at 3 (weak, since=1 -> not due); c at 1 (since=3 -> due)
    assert candidate_order(POOL, *history) == ["c", "e", "b", "d", "a"]


def test_a_weak_card_comes_back_before_cards_that_were_never_practised():
    history = [("a", 0), ("b", 3), ("c", 3)]
    assert scheduler.pick_card(POOL, grades(*history), None) == "a"


def test_a_weak_card_waits_while_cards_have_no_grade():
    assert scheduler.pick_card(POOL, grades(("a", 0), ("b", 3)), None) == "c"


def test_weak_cards_not_due_yet_come_after_the_ungraded_cards_in_the_last_tier():
    history = [("a", 3), ("b", 0)]
    assert candidate_order(["a", "b", "c"], *history) == ["c", "a", "b"]


def test_a_card_of_the_last_tier_that_is_weak_but_not_due_sorts_by_how_long_ago_it_was_practised():
    # Every card is graded. b is weak with one scene after it; a and c are strong and older.
    history = [("c", 3), ("a", 3), ("b", 0), ("d", 3)]
    assert candidate_order(["a", "b", "c", "d"], *history) == ["c", "a", "b", "d"]


# The gap: a weak card is due when at least WEAK_REPEAT_GAP graded scenes came after its latest grade.

def test_the_repeat_gap_is_two():
    assert config.WEAK_REPEAT_GAP == 2


def test_a_weak_card_with_one_scene_less_than_the_gap_is_not_due():
    other_scenes = config.WEAK_REPEAT_GAP - 1
    history = [("a", 0)] + [("b", 3)] * other_scenes
    # a is weak but not due: it sits with the other cards of the last tier, practised longest ago first.
    assert candidate_order(["a", "b", "c"], *history) == ["c", "a", "b"]


def test_a_weak_card_with_exactly_the_gap_scenes_after_it_is_due():
    history = [("a", 0)] + [("b", 3)] * config.WEAK_REPEAT_GAP
    assert candidate_order(["a", "b", "c"], *history) == ["a", "c", "b"]


def test_a_weak_card_with_more_than_the_gap_scenes_after_it_is_due():
    history = [("a", 0)] + [("b", 3)] * (config.WEAK_REPEAT_GAP + 3)
    assert candidate_order(["a", "b", "c"], *history)[0] == "a"


def test_a_just_graded_weak_card_is_not_repeated_at_once():
    assert scheduler.pick_card(["a", "b"], grades(("b", 3), ("a", 0)), None) == "b"


def test_scenes_of_cards_outside_the_pool_count_for_the_gap():
    # A focused pool holds only a and b; the two scenes after a's grade were of cards outside the pool.
    history = grades(("a", 0), ("x", 3), ("y", 3))
    assert scheduler._candidate_order(["a", "b"], history) == ["a", "b"]


def test_the_gap_is_counted_from_the_latest_grade_of_the_card():
    # a was weak, then graded weak again just now: the gap restarts.
    history = [("a", 0), ("b", 3), ("c", 3), ("a", 1)]
    assert candidate_order(["a", "b", "c", "d"], *history) == ["d", "b", "c", "a"]


def test_a_card_that_was_weak_and_then_scored_well_is_not_weak_any_more():
    history = [("a", 0), ("a", 3), ("b", 3), ("c", 3)]
    assert candidate_order(["a", "b", "c", "d"], *history) == ["d", "a", "b", "c"]


def test_due_weak_cards_are_ordered_by_the_mean_of_their_recent_scores_then_by_rank():
    history = [("a", 1), ("b", 0), ("c", 1), ("d", 3), ("e", 3)]
    assert candidate_order(POOL, *history) == ["b", "a", "c", "d", "e"]


def test_a_pool_of_one_card_is_that_card():
    assert candidate_order(["a"], ("a", 0)) == ["a"]


def test_a_long_run_does_not_keep_a_weak_card_away():
    # 75 cards: one weak card is practised again after the gap, not after all the ungraded cards.
    pool = [f"c{n:02d}" for n in range(75)]
    history = grades(("c10", 0), ("c00", 3), ("c01", 3))
    assert scheduler.pick_card(pool, history, "c01") == "c10"


# --- pick_setting --------------------------------------------------------------------------------------

def test_no_scenes_gives_the_first_setting():
    assert scheduler.pick_setting("a", []) == "work"


def test_the_setting_practised_least_for_this_card_wins():
    practised = scenes(("a", "work"), ("a", "work"), ("a", "daily_life"))
    assert scheduler.pick_setting("a", practised) == "daily_life"
    practised = scenes(("a", "daily_life"), ("a", "daily_life"), ("a", "work"))
    assert scheduler.pick_setting("a", practised) == "work"


def test_other_cards_do_not_count():
    practised = scenes(("b", "work"), ("b", "work"), ("a", "daily_life"))
    assert scheduler.pick_setting("a", practised) == "work"


def test_a_tie_avoids_the_setting_of_the_most_recent_scene_overall():
    practised = scenes(("a", "work"), ("a", "daily_life"), ("b", "work"))
    assert scheduler.pick_setting("a", practised) == "daily_life"
    practised = scenes(("a", "work"), ("a", "daily_life"), ("b", "daily_life"))
    assert scheduler.pick_setting("a", practised) == "work"


def test_a_new_card_after_a_work_scene_gets_daily_life():
    assert scheduler.pick_setting("b", scenes(("a", "work"))) == "daily_life"


def test_a_new_card_after_a_daily_life_scene_gets_work():
    assert scheduler.pick_setting("b", scenes(("a", "daily_life"))) == "work"


# --- cards named by (book, card id) pairs, as practice across several books does -------------------------

X, Y = "book-x", "book-y"
SAME_ID_POOL = [(X, "c1"), (Y, "c1"), (X, "c2"), (Y, "c2")]     # the same card id exists in both books


def test_the_same_card_id_in_two_books_is_two_cards():
    # Only (X, c1) is graded. (Y, c1) has the same id but no grade, so it is the first ungraded card.
    assert scheduler.pick_card(SAME_ID_POOL, grades(((X, "c1"), 3)), None) == (Y, "c1")


def test_the_last_card_is_a_pair_so_the_same_id_in_another_book_is_allowed():
    assert scheduler.pick_card(SAME_ID_POOL, [], (X, "c1")) == (Y, "c1")


def test_a_weak_card_is_due_after_two_graded_scenes_of_any_book():
    # (X, c1) is weak. One graded scene of book X and one of book Y came after it.
    history = grades(((X, "c1"), 0), ((X, "c2"), 3), ((Y, "c2"), 3))
    assert scheduler.pick_card(SAME_ID_POOL, history, None) == (X, "c1")


def test_a_weak_card_is_not_due_when_only_one_scene_came_after_it():
    history = grades(((X, "c1"), 0), ((Y, "c2"), 3))
    assert scheduler.pick_card(SAME_ID_POOL, history, None) == (Y, "c1")


def test_weak_cards_of_two_books_are_ordered_by_their_recent_scores_then_rank():
    history = grades(((Y, "c1"), 1), ((X, "c1"), 0), ((X, "c2"), 3), ((Y, "c2"), 3))
    assert scheduler.pick_card(SAME_ID_POOL, history, None) == (X, "c1")
    tie = grades(((Y, "c1"), 1), ((X, "c1"), 1), ((X, "c2"), 3), ((Y, "c2"), 3))
    assert scheduler.pick_card(SAME_ID_POOL, tie, None) == (X, "c1")        # equal mean: the higher rank


def test_the_setting_counts_of_a_card_do_not_include_the_same_id_in_another_book():
    practised = scenes(((X, "c1"), "work"), ((X, "c1"), "work"))
    assert scheduler.pick_setting((X, "c1"), practised) == "daily_life"
    assert scheduler.pick_setting((Y, "c1"), practised) == "daily_life"     # no scene yet: tie, avoids the last setting


def test_a_setting_tie_avoids_the_setting_of_the_newest_scene_of_any_book():
    practised = scenes(((X, "c1"), "daily_life"), ((Y, "c2"), "work"))
    assert scheduler.pick_setting((X, "c2"), practised) == "daily_life"


# --- scenes with two cards ----------------------------------------------------------------------------

def test_a_pair_scene_counts_as_one_graded_scene_for_the_weak_repeat_gap():
    # a is weak (latest 1). After it came one scene (b+c), then nothing: only 1 graded scene since a's own
    # scene, which is below WEAK_REPEAT_GAP (2), so a is not due although two grades came after it.
    history = pair_scene_grades((("a", 1),), (("b", 3), ("c", 3)))
    assert scheduler.pick_card(["a", "d"], history, None) == "d"       # d is ungraded; a waits


def test_a_weak_card_is_due_after_two_graded_scenes_even_when_they_are_pair_scenes():
    history = pair_scene_grades((("a", 1),), (("b", 3), ("c", 3)), (("b", 3), ("c", 3)))
    assert scheduler.pick_card(["a", "b", "c", "d"], history, None) == "a"


def test_the_other_card_of_the_same_pair_scene_does_not_count_as_a_scene_after_the_weak_card():
    # a and b were graded in the same scene; a is weak. Nothing came after the scene, so a is not due.
    history = pair_scene_grades((("a", 1), ("b", 3)))
    assert scheduler.pick_card(["a", "b", "c"], history, None) == "c"


def test_cards_of_one_pair_scene_are_practised_in_the_order_of_the_pool_when_nothing_separates_them():
    history = pair_scene_grades((("b", 3), ("a", 3)), (("c", 3),), (("d", 3),))
    # a and b were last practised in the same scene (the oldest): the card higher in the pool goes first.
    assert scheduler.pick_card(ACTIVE, history, None) == "a"


def test_graded_scene_ids_lists_each_scene_once_oldest_first():
    history = pair_scene_grades((("a", 1), ("b", 2)), (("c", 3),))
    assert scheduler.graded_scene_ids(history) == ["scene-0", "scene-1"]


def test_recent_mean_is_the_mean_of_the_last_scores_of_one_card():
    history = grades(("a", 0), ("b", 3), ("a", 2), ("a", 2), ("a", 2))
    assert scheduler.recent_mean(history, "a") == 2.0
    assert scheduler.recent_mean(history, "b") == 3.0
