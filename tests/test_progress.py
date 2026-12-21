import pytest

from scenework import config, history, progress, ranking, storage
from scenework.errors import BookError
from tests.book_factory import group, write_profile, make_ranked_book, write_ranking_reply
from tests.scene_factory import start_playing_scene

SLUG = "demo"
# make_ranked_book ranks c01-01 "Mirroring (echo)", c01-02 "Labeling emotions", c02-01 "Calibrated questions".


@pytest.fixture
def book(data_dir):
    return make_ranked_book(data_dir, SLUG)


def grade_cards(data_dir, *card_scores):
    """Append one grade record per (card id, score) pair, oldest first."""
    for number, (card_id, score) in enumerate(card_scores, start=1):
        history.append_record(data_dir, SLUG, "grade", {"scene_id": f"s2026010{number}-000000-aaaa",
                                                        "card_id": card_id, "setting": "work", "score": score})


def test_a_book_without_history(book):
    assert progress.practice_progress(book) == {
        "cards": 3, "practised": 0, "levels": {"easy": 0, "firm": 0, "hard": 0}, "weak": 0, "last_scene": [],
        "not_ready": []}


def test_a_mixed_history(book):
    grade_cards(book, ("c01-01", 3), ("c01-01", 3), ("c01-02", 1), ("c02-01", 2), ("c01-02", 3))
    result = progress.practice_progress(book)
    # c01-01 is "hard" (3, 3), c01-02 is "firm" (1 stays easy, 3 moves up), c02-01 is "easy" (2 keeps it).
    assert result == {"cards": 3, "practised": 3, "levels": {"easy": 1, "firm": 1, "hard": 1}, "weak": 0,
                      "last_scene": [{"card_id": "c01-02", "technique": "Labeling emotions", "score": 3,
                        "level_next": "firm"}], "not_ready": []}


def test_weak_counts_the_cards_whose_latest_score_is_below_the_weak_score(book):
    grade_cards(book, ("c01-01", 0), ("c01-02", 1), ("c02-01", 2), ("c01-02", 2))
    result = progress.practice_progress(book)
    assert result["weak"] == 1 and result["practised"] == 3         # c01-02 recovered, c01-01 is still weak
    assert config.WEAK_SCORE == 2


def test_levels_count_only_practised_cards(book):
    grade_cards(book, ("c01-01", 3))
    result = progress.practice_progress(book)
    assert result["cards"] == 3 and result["practised"] == 1
    assert sum(result["levels"].values()) == 1 and result["levels"]["firm"] == 1


def test_last_scene_is_the_card_of_the_newest_graded_scene_with_the_level_of_its_next_scene(book):
    grade_cards(book, ("c01-01", 3), ("c01-02", 2), ("c01-01", 3))
    assert progress.practice_progress(book)["last_scene"] == [{
        "card_id": "c01-01", "technique": "Mirroring (echo)", "score": 3, "level_next": "hard"}]


def test_an_ungraded_scene_is_not_the_last_scene(book):
    grade_cards(book, ("c01-01", 3))
    history.append_record(book, SLUG, "ungraded", {"scene_id": "s20260109-000000-aaaa", "card_id": "c01-02",
                                                   "setting": "work"})
    result = progress.practice_progress(book)
    assert [item["technique"] for item in result["last_scene"]] == ["Mirroring (echo)"] and result["practised"] == 1


def test_an_overrule_changes_the_report(book):
    grade_cards(book, ("c01-01", 1))
    assert progress.practice_progress(book)["weak"] == 1
    history.append_record(book, SLUG, "overrule", {"scene_id": "s20260101-000000-aaaa", "card_id": "c01-01", "score": 3})
    result = progress.practice_progress(book)
    assert result["weak"] == 0 and result["levels"]["firm"] == 1
    assert result["last_scene"] == [{"card_id": "c01-01", "technique": "Mirroring (echo)", "score": 3,
                                     "level_next": "firm"}]


def test_an_undo_changes_the_report(book):
    grade_cards(book, ("c01-01", 3), ("c01-02", 3))
    history.append_record(book, SLUG, "undo", {"scene_id": "s20260102-000000-aaaa"})
    result = progress.practice_progress(book)
    assert result["practised"] == 1 and result["last_scene"][0]["technique"] == "Mirroring (echo)"
    history.append_record(book, SLUG, "undo", {"scene_id": "s20260101-000000-aaaa"})
    assert progress.practice_progress(book)["last_scene"] == []


def test_a_grade_of_a_card_that_is_not_in_the_pool_is_left_out(data_dir):
    make_ranked_book(data_dir, SLUG)
    grade_cards(data_dir, ("c01-01", 3), ("c02-01", 3))
    ranking.reset_ranking(data_dir, SLUG)
    write_ranking_reply(data_dir, SLUG, 1, [group("c01-01", ["c02-01"], centrality=5, relevance=5),
                                            group("c01-02", centrality=4, relevance=4)])
    ranking.check_ranking(data_dir, SLUG, 1)
    result = progress.practice_progress(data_dir)
    assert result["cards"] == 2 and result["practised"] == 1 and result["last_scene"][0]["technique"] == "Mirroring (echo)"


def test_the_report_is_refused_during_a_scene(book):
    start_playing_scene(book, SLUG)
    with pytest.raises(BookError, match=config.NOT_DURING_SCENE_MESSAGE):
        progress.practice_progress(book)


def test_the_report_is_refused_while_a_brief_is_pending(book):
    from scenework import scenes
    scenes.prepare_scene(book)
    with pytest.raises(BookError, match=config.NOT_DURING_SCENE_MESSAGE):
        progress.practice_progress(book)


def test_the_report_needs_a_split_book_and_a_ranking(data_dir):
    with pytest.raises(BookError, match="No book is ready for practice"):
        progress.practice_progress(data_dir)
    make_ranked_book(data_dir, SLUG)
    storage.ranking_path(data_dir, SLUG).unlink()
    with pytest.raises(BookError, match="No book is ready for practice"):
        progress.practice_progress(data_dir)


def test_the_report_changes_no_file(book):
    before = sorted((p, p.read_bytes()) for p in book.rglob("*") if p.is_file())
    progress.practice_progress(book)
    assert sorted((p, p.read_bytes()) for p in book.rglob("*") if p.is_file()) == before


def test_a_stale_ranking_leaves_every_book_out_and_is_a_plain_error(book):
    grade_cards(book, ("c01-01", 3))
    write_profile(book, {"work": "a different job entirely, with new words", "daily_life": "x y z",
                         "improve": "p q r"})
    with pytest.raises(BookError, match="No book is ready for practice.*/practice"):
        progress.practice_progress(book)


def test_cards_that_changed_after_the_ranking_leave_the_book_out(book):
    grade_cards(book, ("c01-01", 3))
    path = storage.card_file_paths(book, SLUG)[0]
    cards = storage.read_json(path)
    cards["cards"] = [card for card in cards["cards"] if card["id"] != "c01-01"]
    storage.write_json_atomic(path, cards)
    with pytest.raises(BookError, match="No book is ready for practice"):
        progress.practice_progress(book)


# --- several books --------------------------------------------------------------------------------------------

OTHER = "other"


def grade_at(data_dir, slug, number, card_id, score, time):
    from tests.book_factory import write_grade_at
    write_grade_at(data_dir, slug, f"s2026010{number}-000000-aaaa", card_id, score, time)


@pytest.fixture
def two_books(data_dir):
    make_ranked_book(data_dir, SLUG)
    make_ranked_book(data_dir, OTHER)
    return data_dir


def test_two_books_are_summed(two_books):
    grade_at(two_books, SLUG, 1, "c01-01", 3, "2026-01-01T10:00:00+00:00")
    grade_at(two_books, SLUG, 2, "c01-01", 3, "2026-01-01T11:00:00+00:00")          # demo c01-01: hard
    grade_at(two_books, OTHER, 3, "c01-01", 0, "2026-01-01T12:00:00+00:00")         # other c01-01: easy and weak
    grade_at(two_books, OTHER, 4, "c01-02", 3, "2026-01-01T13:00:00+00:00")         # other c01-02: firm
    assert progress.practice_progress(two_books) == {
        "cards": 6, "practised": 3, "levels": {"easy": 1, "firm": 1, "hard": 1}, "weak": 1,
        "last_scene": [{"card_id": "c01-02", "technique": "Labeling emotions", "score": 3,
                        "level_next": "firm"}], "not_ready": []}


def test_the_same_card_id_in_two_books_counts_twice(two_books):
    grade_at(two_books, SLUG, 1, "c01-01", 2, "2026-01-01T10:00:00+00:00")
    grade_at(two_books, OTHER, 2, "c01-01", 2, "2026-01-01T11:00:00+00:00")
    assert progress.practice_progress(two_books)["practised"] == 2


def test_last_is_the_newest_graded_scene_of_any_book(two_books):
    grade_at(two_books, OTHER, 1, "c02-01", 3, "2026-01-01T12:00:00+00:00")
    grade_at(two_books, SLUG, 2, "c01-01", 3, "2026-01-01T10:00:00+00:00")
    assert progress.practice_progress(two_books)["last_scene"] == [{
        "card_id": "c02-01", "technique": "Calibrated questions", "score": 3, "level_next": "firm"}]
    grade_at(two_books, SLUG, 3, "c01-02", 1, "2026-01-01T13:00:00+00:00")
    assert progress.practice_progress(two_books)["last_scene"] == [{
        "card_id": "c01-02", "technique": "Labeling emotions", "score": 1, "level_next": "easy"}]


def test_last_of_equal_times_is_the_later_book(two_books):
    grade_at(two_books, SLUG, 1, "c01-01", 3, "2026-01-01T10:00:00+00:00")
    grade_at(two_books, OTHER, 2, "c01-02", 3, "2026-01-01T10:00:00+00:00")
    assert progress.practice_progress(two_books)["last_scene"][0]["technique"] == "Labeling emotions"


def test_last_scene_is_empty_when_no_book_has_a_grade(two_books):
    assert progress.practice_progress(two_books)["last_scene"] == []


def test_a_book_that_is_not_ready_is_left_out_and_named(two_books):
    grade_at(two_books, SLUG, 1, "c01-01", 3, "2026-01-01T10:00:00+00:00")
    grade_at(two_books, OTHER, 2, "c01-02", 3, "2026-01-01T11:00:00+00:00")
    storage.ranking_path(two_books, OTHER).unlink()
    result = progress.practice_progress(two_books)
    assert result["cards"] == 3 and result["practised"] == 1 and result["not_ready"] == [OTHER]
    assert result["last_scene"][0]["technique"] == "Mirroring (echo)"


def test_a_book_with_a_grade_in_a_card_that_left_its_pool_is_still_counted_per_pool(two_books):
    grade_at(two_books, SLUG, 1, "c01-01", 3, "2026-01-01T10:00:00+00:00")
    ranking.reset_ranking(two_books, OTHER)
    write_ranking_reply(two_books, OTHER, 1, [group("c01-01", ["c01-02", "c02-01"], centrality=5, relevance=5)])
    ranking.check_ranking(two_books, OTHER, 1)
    grade_at(two_books, OTHER, 2, "c02-01", 3, "2026-01-01T11:00:00+00:00")       # not in other's pool
    result = progress.practice_progress(two_books)
    assert result["cards"] == 4 and result["practised"] == 1 and result["last_scene"][0]["technique"] == "Mirroring (echo)"


def test_the_report_of_two_books_is_refused_during_a_scene(two_books):
    start_playing_scene(two_books, SLUG)
    with pytest.raises(BookError, match=config.NOT_DURING_SCENE_MESSAGE):
        progress.practice_progress(two_books)


def test_a_damaged_ranking_in_one_book_is_an_error(two_books):
    storage.write_json_atomic(storage.ranking_path(two_books, OTHER), ["not", "an", "object"])
    with pytest.raises(BookError, match="damaged"):
        progress.practice_progress(two_books)


# --- a scene with two cards ----------------------------------------------------------------------------------

def grade_pair_scene(data_dir, number, *card_scores):
    """One scene (the scene id has the given number) with a grade record for each (card id, score) pair."""
    history.append_records(data_dir, SLUG, "grade", [
        {"scene_id": f"s2026010{number}-000000-aaaa", "card_id": card_id, "setting": "work", "score": score}
        for card_id, score in card_scores])


def test_last_scene_names_both_cards_of_a_pair_scene_in_the_order_graded(book):
    grade_cards(book, ("c02-01", 1))
    grade_pair_scene(book, 5, ("c01-01", 3), ("c01-02", 0))
    assert progress.practice_progress(book)["last_scene"] == [
        {"card_id": "c01-01", "technique": "Mirroring (echo)", "score": 3, "level_next": "firm"},
        {"card_id": "c01-02", "technique": "Labeling emotions", "score": 0, "level_next": "easy"}]


def test_each_card_of_a_pair_scene_has_its_own_level_next(book):
    grade_cards(book, ("c01-01", 3))                          # c01-01 is at firm
    grade_pair_scene(book, 5, ("c01-01", 3), ("c01-02", 2))   # c01-01 goes to hard, c01-02 stays easy
    levels = {item["card_id"]: item["level_next"] for item in progress.practice_progress(book)["last_scene"]}
    assert levels == {"c01-01": "hard", "c01-02": "easy"}


def test_both_cards_of_a_pair_scene_count_as_practised(book):
    grade_pair_scene(book, 1, ("c01-01", 2), ("c01-02", 1))
    result = progress.practice_progress(book)
    assert result["practised"] == 2 and result["weak"] == 1


def test_last_scene_is_only_the_newest_scene_when_the_scene_before_it_was_a_pair(book):
    grade_pair_scene(book, 7, ("c01-01", 2), ("c01-02", 1))
    grade_cards(book, ("c02-01", 3))
    assert [item["card_id"] for item in progress.practice_progress(book)["last_scene"]] == ["c02-01"]


def test_an_overrule_of_one_card_of_a_pair_scene_changes_its_level_next(book):
    grade_pair_scene(book, 1, ("c01-01", 1), ("c01-02", 1))
    history.append_record(book, SLUG, "overrule", {"scene_id": "s20260101-000000-aaaa", "card_id": "c01-02", "score": 3})
    assert {item["card_id"]: (item["score"], item["level_next"])
            for item in progress.practice_progress(book)["last_scene"]} == {"c01-01": (1, "easy"), "c01-02": (3, "firm")}
