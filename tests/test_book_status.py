import json
from pathlib import Path

import pytest

from scenework import book_status, cards, ranking, recall, storage
from scenework.errors import BookError
from tests.book_factory import (PROFILE, QUOTE_CURLY, card, group, make_split_book, write_analyst_reply,
                                write_cards_file, write_profile, write_ranking_reply, write_raw)

SLUG = "demo"
LESSON = "Repeat the last three words of what your counterpart said and then stay silent for a few seconds."


def test_status_before_any_cards(data_dir):
    make_split_book(data_dir, SLUG)
    result = book_status.status(data_dir, SLUG)
    folder = storage.book_dir(data_dir, SLUG).resolve()
    assert result == {"book": SLUG, "chapters": [
        {"number": 1, "text_file": str(folder / "chapters" / "01.txt"), "key_lessons_file": None,
         "cards": False, "recall": False},
        {"number": 2, "text_file": str(folder / "chapters" / "02.txt"),
         "key_lessons_file": str(folder / "key_lessons" / "02.txt"), "cards": False, "recall": False},
    ], "profile": False, "ranking": "missing"}
    assert all(Path(c["text_file"]).is_absolute() for c in result["chapters"])


def test_status_after_cards_and_recall(data_dir):
    make_split_book(data_dir, SLUG)
    write_analyst_reply(data_dir, SLUG, 2, 1, [card(quote=QUOTE_CURLY)])
    cards.check_chapter(data_dir, SLUG, 2, 1)
    chapters = book_status.status(data_dir, SLUG)["chapters"]
    assert [(c["number"], c["cards"], c["recall"]) for c in chapters] == [(1, False, False), (2, True, False)]
    write_raw(storage.raw_recall_path(data_dir, SLUG, 2),
              {"chapter": 2, "lessons": [{"lesson": LESSON, "practicable": True, "covered_by": ["c02-01"]}]})
    recall.check_recall(data_dir, SLUG, 2)
    chapters = book_status.status(data_dir, SLUG)["chapters"]
    assert [(c["number"], c["cards"], c["recall"]) for c in chapters] == [(1, False, False), (2, True, True)]


def test_status_of_a_book_that_was_never_split(data_dir):
    with pytest.raises(BookError, match="No split book found"):
        book_status.status(data_dir, "nothing")


def test_status_rejects_a_bad_slug(data_dir):
    with pytest.raises(BookError, match="book name is not valid"):
        book_status.status(data_dir, "../x")


def test_status_reports_a_valid_profile(data_dir):
    make_split_book(data_dir, SLUG)
    write_profile(data_dir)
    assert book_status.status(data_dir, SLUG)["profile"] is True
    write_profile(data_dir, {"work": "only one answer"})
    assert book_status.status(data_dir, SLUG)["profile"] is False


def test_status_ranking_is_missing_current_then_stale(data_dir):
    make_split_book(data_dir, SLUG)
    write_profile(data_dir)
    write_cards_file(data_dir, SLUG, 2, ["c02-01"])
    assert book_status.status(data_dir, SLUG)["ranking"] == "missing"
    write_ranking_reply(data_dir, SLUG, 1, [group("c02-01")])
    assert ranking.check_ranking(data_dir, SLUG, 1)["status"] == "accepted"
    assert book_status.status(data_dir, SLUG)["ranking"] == "current"
    write_profile(data_dir, {**PROFILE, "work": "I changed jobs."})
    assert book_status.status(data_dir, SLUG)["ranking"] == "stale"


# --- ready_books ---------------------------------------------------------------------------------------------

def test_no_books_means_no_ready_and_no_not_ready_books(data_dir):
    assert book_status.ready_books(data_dir) == {"ready": [], "not_ready": []}


def test_ready_and_not_ready_books_are_listed_in_book_list_order(data_dir):
    from tests.book_factory import make_ranked_book
    for slug in ("charlie", "alpha", "bravo"):
        make_ranked_book(data_dir, slug)
    storage.ranking_path(data_dir, "alpha").unlink()
    assert book_status.ready_books(data_dir) == {"ready": ["bravo", "charlie"], "not_ready": ["alpha"]}


def test_a_book_with_a_stale_ranking_is_not_ready(data_dir):
    from tests.book_factory import make_ranked_book
    make_ranked_book(data_dir, SLUG)
    write_profile(data_dir, {"work": "a different job entirely, with new words", "daily_life": "x y z",
                             "improve": "p q r"})
    assert book_status.ready_books(data_dir) == {"ready": [], "not_ready": [SLUG]}


def test_a_missing_profile_makes_every_book_not_ready(data_dir):
    from tests.book_factory import make_ranked_book
    make_ranked_book(data_dir, "alpha")
    make_ranked_book(data_dir, "bravo")
    storage.profile_path(data_dir).unlink()
    assert book_status.ready_books(data_dir) == {"ready": [], "not_ready": ["alpha", "bravo"]}


def test_a_split_book_without_cards_or_ranking_is_not_ready(data_dir):
    make_split_book(data_dir, SLUG)
    write_profile(data_dir)
    assert book_status.ready_books(data_dir) == {"ready": [], "not_ready": [SLUG]}


def test_a_folder_that_is_not_a_split_book_is_not_listed(data_dir):
    from tests.book_factory import make_ranked_book
    make_ranked_book(data_dir, SLUG)
    (storage.book_dir(data_dir, "half-made") / "chapters").mkdir(parents=True)
    assert book_status.ready_books(data_dir) == {"ready": [SLUG], "not_ready": []}


def test_a_damaged_ranking_file_is_an_error_not_a_not_ready_book(data_dir):
    from tests.book_factory import make_ranked_book
    make_ranked_book(data_dir, SLUG)
    storage.write_json_atomic(storage.ranking_path(data_dir, SLUG), ["not", "an", "object"])
    with pytest.raises(BookError, match="damaged"):
        book_status.ready_books(data_dir)


def test_the_reason_a_book_is_not_ready_goes_to_the_debug_log(data_dir, caplog):
    import logging
    from tests.book_factory import make_ranked_book
    make_ranked_book(data_dir, "alpha")
    make_ranked_book(data_dir, "bravo")
    storage.ranking_path(data_dir, "alpha").unlink()
    with caplog.at_level(logging.DEBUG, logger="scenework.book_status"):
        book_status.ready_books(data_dir)
    assert "book alpha is not ready for practice: the ranking is missing" in caplog.text
    assert "bravo is not ready" not in caplog.text
    storage.profile_path(data_dir).unlink()
    caplog.clear()
    with caplog.at_level(logging.DEBUG, logger="scenework.book_status"):
        book_status.ready_books(data_dir)
    assert "book bravo is not ready for practice: the profile is missing or not valid" in caplog.text


def test_a_ranked_book_with_a_chapter_that_has_no_cards_file_is_ready(data_dir):
    from tests.book_factory import CHAPTER_LINES, groups_with_scores, write_full_cards
    # Chapter 3 exists in the book, but its analyst failed on every attempt, so it has no cards file.
    # A book ranked after that is practised with the cards it has.
    make_split_book(data_dir, "gap", chapters={1: ["CHAPTER 1", "x"], 2: CHAPTER_LINES, 3: ["CHAPTER 3", "y"]})
    write_profile(data_dir)
    write_full_cards(data_dir, "gap")
    write_ranking_reply(data_dir, "gap", 1, groups_with_scores((5, 5), (4, 4), (3, 3)))
    ranking.check_ranking(data_dir, "gap", 1)
    assert not storage.cards_path(data_dir, "gap", 3).exists()
    assert book_status.ready_books(data_dir) == {"ready": ["gap"], "not_ready": []}


def test_a_book_without_a_recall_result_is_still_ready(data_dir):
    from tests.book_factory import make_ranked_book
    make_ranked_book(data_dir, SLUG)
    assert not storage.recall_path(data_dir, SLUG, 2).exists()
    assert book_status.ready_books(data_dir) == {"ready": [SLUG], "not_ready": []}
