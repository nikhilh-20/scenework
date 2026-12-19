import json
from pathlib import Path

import pytest

from bookpractice import book_status, cards, ranking, recall, storage
from bookpractice.errors import BookError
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
