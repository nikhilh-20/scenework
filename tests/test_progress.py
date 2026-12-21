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
    assert progress.book_progress(book, SLUG) == {
        "cards": 3, "practised": 0, "levels": {"easy": 0, "firm": 0, "hard": 0}, "weak": 0, "last": None}


def test_a_mixed_history(book):
    grade_cards(book, ("c01-01", 3), ("c01-01", 3), ("c01-02", 1), ("c02-01", 2), ("c01-02", 3))
    result = progress.book_progress(book, SLUG)
    # c01-01 is "hard" (3, 3), c01-02 is "firm" (1 stays easy, 3 moves up), c02-01 is "easy" (2 keeps it).
    assert result == {"cards": 3, "practised": 3, "levels": {"easy": 1, "firm": 1, "hard": 1}, "weak": 0,
                      "last": {"technique": "Labeling emotions", "score": 3, "level_next": "firm"}}


def test_weak_counts_the_cards_whose_latest_score_is_below_the_weak_score(book):
    grade_cards(book, ("c01-01", 0), ("c01-02", 1), ("c02-01", 2), ("c01-02", 2))
    result = progress.book_progress(book, SLUG)
    assert result["weak"] == 1 and result["practised"] == 3         # c01-02 recovered, c01-01 is still weak
    assert config.WEAK_SCORE == 2


def test_levels_count_only_practised_cards(book):
    grade_cards(book, ("c01-01", 3))
    result = progress.book_progress(book, SLUG)
    assert result["cards"] == 3 and result["practised"] == 1
    assert sum(result["levels"].values()) == 1 and result["levels"]["firm"] == 1


def test_last_is_the_card_of_the_newest_graded_scene_with_the_level_of_its_next_scene(book):
    grade_cards(book, ("c01-01", 3), ("c01-02", 2), ("c01-01", 3))
    assert progress.book_progress(book, SLUG)["last"] == {
        "technique": "Mirroring (echo)", "score": 3, "level_next": "hard"}


def test_an_ungraded_scene_is_not_the_last_scene(book):
    grade_cards(book, ("c01-01", 3))
    history.append_record(book, SLUG, "ungraded", {"scene_id": "s20260109-000000-aaaa", "card_id": "c01-02",
                                                   "setting": "work"})
    result = progress.book_progress(book, SLUG)
    assert result["last"]["technique"] == "Mirroring (echo)" and result["practised"] == 1


def test_an_overrule_changes_the_report(book):
    grade_cards(book, ("c01-01", 1))
    assert progress.book_progress(book, SLUG)["weak"] == 1
    history.append_record(book, SLUG, "overrule", {"scene_id": "s20260101-000000-aaaa", "score": 3})
    result = progress.book_progress(book, SLUG)
    assert result["weak"] == 0 and result["levels"]["firm"] == 1
    assert result["last"] == {"technique": "Mirroring (echo)", "score": 3, "level_next": "firm"}


def test_an_undo_changes_the_report(book):
    grade_cards(book, ("c01-01", 3), ("c01-02", 3))
    history.append_record(book, SLUG, "undo", {"scene_id": "s20260102-000000-aaaa"})
    result = progress.book_progress(book, SLUG)
    assert result["practised"] == 1 and result["last"]["technique"] == "Mirroring (echo)"
    history.append_record(book, SLUG, "undo", {"scene_id": "s20260101-000000-aaaa"})
    assert progress.book_progress(book, SLUG)["last"] is None


def test_a_grade_of_a_card_that_is_not_in_the_pool_is_left_out(data_dir):
    make_ranked_book(data_dir, SLUG)
    grade_cards(data_dir, ("c01-01", 3), ("c02-01", 3))
    ranking.reset_ranking(data_dir, SLUG)
    write_ranking_reply(data_dir, SLUG, 1, [group("c01-01", ["c02-01"], centrality=5, relevance=5),
                                            group("c01-02", centrality=4, relevance=4)])
    ranking.check_ranking(data_dir, SLUG, 1)
    result = progress.book_progress(data_dir, SLUG)
    assert result["cards"] == 2 and result["practised"] == 1 and result["last"]["technique"] == "Mirroring (echo)"


def test_the_report_is_refused_during_a_scene(book):
    start_playing_scene(book, SLUG)
    with pytest.raises(BookError, match=config.NOT_DURING_SCENE_MESSAGE):
        progress.book_progress(book, SLUG)


def test_the_report_is_refused_while_a_brief_is_pending(book):
    from scenework import scenes
    scenes.prepare_scene(book, SLUG)
    with pytest.raises(BookError, match=config.NOT_DURING_SCENE_MESSAGE):
        progress.book_progress(book, SLUG)


def test_the_report_needs_a_split_book_and_a_ranking(data_dir):
    with pytest.raises(BookError, match="No split book"):
        progress.book_progress(data_dir, SLUG)
    make_ranked_book(data_dir, SLUG)
    storage.ranking_path(data_dir, SLUG).unlink()
    with pytest.raises(BookError, match="ranking for this book is missing"):
        progress.book_progress(data_dir, SLUG)


def test_the_report_changes_no_file(book):
    before = sorted((p, p.read_bytes()) for p in book.rglob("*") if p.is_file())
    progress.book_progress(book, SLUG)
    assert sorted((p, p.read_bytes()) for p in book.rglob("*") if p.is_file()) == before


def test_a_stale_ranking_is_a_plain_error_not_a_crash(book):
    grade_cards(book, ("c01-01", 3))
    write_profile(book, {"work": "a different job entirely, with new words", "daily_life": "x y z",
                         "improve": "p q r"})
    with pytest.raises(BookError, match="out of date.*Run /practice"):
        progress.book_progress(book, SLUG)


def test_cards_that_changed_after_the_ranking_are_a_plain_error(book):
    grade_cards(book, ("c01-01", 3))
    path = storage.card_file_paths(book, SLUG)[0]
    cards = storage.read_json(path)
    cards["cards"] = [card for card in cards["cards"] if card["id"] != "c01-01"]
    storage.write_json_atomic(path, cards)
    with pytest.raises(BookError, match="out of date"):
        progress.book_progress(book, SLUG)
