import json
import pathlib

import pytest

from bookpractice import cards, config, storage
from bookpractice.errors import BookError
from tests.book_factory import (QUOTE_ACROSS_LINES, QUOTE_CURLY, QUOTE_NOT_IN_BOOK, card, make_split_book,
                                write_analyst_reply, write_raw)

SLUG = "demo"


@pytest.fixture
def book(data_dir):
    make_split_book(data_dir, SLUG)
    return data_dir


def check(data_dir, attempt=1, chapter=2):
    return cards.check_chapter(data_dir, SLUG, chapter, attempt)


def cards_file(data_dir, chapter=2):
    return storage.cards_path(data_dir, SLUG, chapter)


def log_records(data_dir, check=None):
    path = storage.checks_log_path(data_dir, SLUG)
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
    return [r for r in records if check is None or r["check"] == check]


GOOD = [card("Mirroring", QUOTE_CURLY), card("Silence", QUOTE_ACROSS_LINES)]
BAD = card("Invented", QUOTE_NOT_IN_BOOK)


# --- accepted -----------------------------------------------------------------------------

def test_all_quotes_found_writes_cards_with_ids_and_chapter(book):
    write_analyst_reply(book, SLUG, 2, 1, GOOD)
    result = check(book)
    assert result == {"status": "accepted", "chapter": 2, "attempt": 1, "cards_kept": 2, "problems": []}
    data = json.loads(cards_file(book).read_text(encoding="utf-8"))
    assert data["schema_version"] == 1 and data["chapter"] == 2
    assert [c["id"] for c in data["cards"]] == ["c02-01", "c02-02"]
    assert list(data["cards"][0]) == ["id", "chapter", "technique", "when_to_use", "how", "common_misuse", "quote"]
    assert data["cards"][0]["chapter"] == 2
    assert data["cards"][1]["quote"] == QUOTE_ACROSS_LINES


def test_quote_with_straight_quotes_matches_curly_text_and_line_break_spanning(book):
    write_analyst_reply(book, SLUG, 2, 1, [card(quote=QUOTE_CURLY)])
    assert check(book)["status"] == "accepted"


def test_quote_spanning_two_lines_of_the_chapter_file_is_found(book):
    # The last words of one line and the first words of the next line, joined by one space.
    quote = "wait for the other person to fill the pause and explain more than they planned to"
    write_analyst_reply(book, SLUG, 2, 1, [card(quote=quote)])
    assert check(book)["status"] == "accepted"


def test_empty_cards_list_writes_an_empty_cards_file(book):
    write_analyst_reply(book, SLUG, 2, 1, [])
    result = check(book)
    assert result["status"] == "accepted" and result["cards_kept"] == 0
    assert json.loads(cards_file(book).read_text())["cards"] == []


def test_card_ids_use_the_chapter_number_with_two_digits(data_dir):
    make_split_book(data_dir, SLUG, chapters={10: ["alpha beta gamma delta epsilon zeta eta theta"]}, key_lessons={})
    write_analyst_reply(data_dir, SLUG, 10, 1, [card(quote="alpha beta gamma delta epsilon zeta")])
    assert check(data_dir, chapter=10)["status"] == "accepted"
    assert json.loads(cards_file(data_dir, 10).read_text())["cards"][0]["id"] == "c10-01"


def test_one_log_record_per_card_with_pass_flag_and_time(book):
    write_analyst_reply(book, SLUG, 2, 1, GOOD + [BAD])
    check(book)
    records = log_records(book, "card_quote")
    assert [(r["card_index"], r["passed"]) for r in records] == [(1, True), (2, True), (3, False)]
    assert all(r["chapter"] == 2 and r["attempt"] == 1 and "time" in r for r in records)
    assert records[2]["quote"] == QUOTE_NOT_IN_BOOK and records[2]["technique"] == "Invented"


# --- retry on quote failure -----------------------------------------------------------------------

def test_failed_quote_on_early_attempt_retries_and_writes_nothing(book):
    write_analyst_reply(book, SLUG, 2, 1, GOOD + [BAD])
    result = check(book)
    assert result == {"status": "retry", "chapter": 2, "attempt": 1, "cards_kept": 0,
                      "problems": [f"Quote not found in chapter: {QUOTE_NOT_IN_BOOK}"]}
    assert not cards_file(book).exists()


def test_each_failed_quote_gets_its_own_problem(book):
    other = card("Other", "A second invented sentence that is nowhere in the chapter text either.")
    write_analyst_reply(book, SLUG, 2, 2, [BAD, GOOD[0], other])
    result = check(book, attempt=2)
    assert result["status"] == "retry" and len(result["problems"]) == 2


def test_case_difference_in_quote_fails(book):
    write_analyst_reply(book, SLUG, 2, 1, [card(quote=QUOTE_ACROSS_LINES.lower())])
    assert check(book)["status"] == "retry"


# --- last attempt: drops ----------------------------------------------------------------------------

def test_last_attempt_keeps_passing_cards_renumbers_and_logs_drops(book):
    write_analyst_reply(book, SLUG, 2, 3, [BAD, GOOD[0], BAD, GOOD[1]])
    result = check(book, attempt=3)
    assert result["status"] == "accepted_with_drops" and result["cards_kept"] == 2
    assert len(result["problems"]) == 2
    data = json.loads(cards_file(book).read_text())
    assert [(c["id"], c["technique"]) for c in data["cards"]] == [("c02-01", "Mirroring"), ("c02-02", "Silence")]
    drops = log_records(book, "card_dropped")
    assert len(drops) == 2 and all(r["quote"] == QUOTE_NOT_IN_BOOK for r in drops)
    assert len(log_records(book, "card_quote")) == 4


def test_last_attempt_with_every_quote_failing_writes_an_empty_file(book):
    write_analyst_reply(book, SLUG, 2, 3, [BAD])
    result = check(book, attempt=3)
    assert result["status"] == "accepted_with_drops" and result["cards_kept"] == 0
    assert json.loads(cards_file(book).read_text())["cards"] == []


def test_last_attempt_with_all_quotes_found_is_plain_accepted(book):
    write_analyst_reply(book, SLUG, 2, 3, GOOD)
    result = check(book, attempt=3)
    assert result["status"] == "accepted" and result["problems"] == []
    assert log_records(book, "card_dropped") == []


def test_retry_then_final_attempt_end_to_end(book):
    write_analyst_reply(book, SLUG, 2, 1, [BAD])
    assert check(book, attempt=1)["status"] == "retry"
    write_analyst_reply(book, SLUG, 2, 3, [BAD, GOOD[0]])
    assert check(book, attempt=3)["status"] == "accepted_with_drops"
    assert len(json.loads(cards_file(book).read_text())["cards"]) == 1


def test_a_later_accepted_attempt_replaces_an_earlier_cards_file(book):
    write_analyst_reply(book, SLUG, 2, 3, [BAD, GOOD[0]])
    check(book, attempt=3)
    write_analyst_reply(book, SLUG, 2, 2, GOOD)
    check(book, attempt=2)
    assert len(json.loads(cards_file(book).read_text())["cards"]) == 2


# --- schema failures --------------------------------------------------------------------------------------

def test_schema_error_retries_while_attempts_remain_and_logs_every_problem(book):
    write_analyst_reply(book, SLUG, 2, 1, [card(how=""), card(quote="short")])
    result = check(book, attempt=1)
    assert result["status"] == "retry" and result["cards_kept"] == 0
    assert len(result["problems"]) == 2
    assert not cards_file(book).exists()
    record = log_records(book, "analyst_schema")[0]
    assert record["passed"] is False
    assert record["problems"] == result["problems"]


def test_schema_error_on_attempt_two_still_retries(book):
    write_raw(storage.raw_analyst_path(book, SLUG, 2, 2), "not json")
    assert check(book, attempt=2)["status"] == "retry"


def test_schema_error_on_the_last_attempt_fails_with_no_cards_file(book):
    write_raw(storage.raw_analyst_path(book, SLUG, 2, 3), '```json\n{"chapter": 2, "cards": []}\n```')
    result = check(book, attempt=3)
    assert result["status"] == "failed" and result["cards_kept"] == 0 and result["problems"]
    assert not cards_file(book).exists()
    assert log_records(book, "analyst_schema")[-1]["passed"] is False


def test_missing_raw_file_is_a_schema_failure(book):
    result = check(book, attempt=1)
    assert result["status"] == "retry" and "File not found" in result["problems"][0]


def test_wrong_chapter_in_reply_is_a_schema_failure(book):
    write_analyst_reply(book, SLUG, 2, 1, GOOD, chapter_value=1)
    result = check(book)
    assert result["status"] == "retry" and "chapter must be 2, got 1" in result["problems"]


def test_duplicate_keys_in_reply_are_a_schema_failure(book):
    write_raw(storage.raw_analyst_path(book, SLUG, 2, 1), '{"chapter": 2, "chapter": 2, "cards": []}')
    assert check(book)["status"] == "retry"


def test_schema_failure_does_not_check_quotes(book):
    write_analyst_reply(book, SLUG, 2, 1, [card(how="")])
    check(book)
    assert log_records(book, "card_quote") == []


# --- bad arguments -------------------------------------------------------------------------------------------

@pytest.mark.parametrize("attempt", [0, 4, -1])
def test_attempt_out_of_range(book, attempt):
    with pytest.raises(BookError, match="attempt number must be from 1 to 3"):
        check(book, attempt=attempt)


def test_unknown_chapter(book):
    with pytest.raises(BookError, match="has no chapter 9"):
        check(book, chapter=9)


def test_book_that_was_never_split(data_dir):
    with pytest.raises(BookError, match="No split book found with the name nothing"):
        cards.check_chapter(data_dir, "nothing", 2, 1)


@pytest.mark.parametrize("slug", ["../x", "Demo", "a b", "", "a/b", "demo.json"])
def test_bad_slug_is_rejected_before_any_path_is_built(data_dir, slug):
    with pytest.raises(BookError, match="book name is not valid"):
        cards.check_chapter(data_dir, slug, 2, 1)


def test_nothing_is_created_for_a_rejected_slug(data_dir):
    with pytest.raises(BookError):
        cards.check_chapter(data_dir, "../escape", 2, 1)
    assert not data_dir.exists()


# --- the files always reflect the latest run ----------------------------------------------------------

def make_recall_files(data_dir):
    """Create a recall result and a recall report as an earlier recall check would have."""
    write_raw(storage.recall_path(data_dir, SLUG, 2), {"old": True})
    write_raw(storage.raw_recall_path(data_dir, SLUG, 2), {"old": True})


def superseded_names(data_dir):
    folder = data_dir / "books" / SLUG / "superseded"
    return sorted(p.name for p in folder.iterdir()) if folder.exists() else []


def recall_files_exist(data_dir):
    return (storage.recall_path(data_dir, SLUG, 2).exists(), storage.raw_recall_path(data_dir, SLUG, 2).exists())


def test_accepted_then_later_failed_leaves_no_cards_file_and_status_says_so(book):
    write_analyst_reply(book, SLUG, 2, 1, GOOD)
    assert check(book, attempt=1)["status"] == "accepted"
    assert cards_file(book).exists()
    # A new analyst run starts at attempt 1 again and produces a broken reply.
    write_raw(storage.raw_analyst_path(book, SLUG, 2, 1), "not json")
    assert check(book, attempt=1)["status"] == "retry"
    assert not cards_file(book).exists()
    from bookpractice import book_status
    assert [c["cards"] for c in book_status.status(book, SLUG)["chapters"]] == [False, False]


def test_accepted_then_failed_on_the_last_attempt_leaves_no_cards_file(book):
    write_analyst_reply(book, SLUG, 2, 1, GOOD)
    check(book, attempt=1)
    write_raw(storage.raw_analyst_path(book, SLUG, 2, 3), "not json")
    assert check(book, attempt=3)["status"] == "failed"
    assert not cards_file(book).exists()


def test_accepted_then_quote_retry_leaves_no_cards_file(book):
    write_analyst_reply(book, SLUG, 2, 1, GOOD)
    check(book, attempt=1)
    write_analyst_reply(book, SLUG, 2, 2, [BAD])
    assert check(book, attempt=2)["status"] == "retry"
    assert not cards_file(book).exists()


def test_a_failing_attempt_one_supersedes_the_cards_and_recall_files(book):
    write_analyst_reply(book, SLUG, 2, 1, GOOD)
    check(book, attempt=1)
    make_recall_files(book)
    write_raw(storage.raw_analyst_path(book, SLUG, 2, 1), "broken")
    check(book, attempt=1)
    assert not cards_file(book).exists() and recall_files_exist(book) == (False, False)
    assert sorted(n.split("-", 1)[1] for n in superseded_names(book)) == [
        "cards--02.json", "raw--recall-02.json", "recall--02.json"]


def test_rewriting_the_cards_invalidates_the_recall_result_and_report(book):
    write_analyst_reply(book, SLUG, 2, 1, GOOD)
    check(book, attempt=1)
    make_recall_files(book)
    write_analyst_reply(book, SLUG, 2, 1, [GOOD[0]])
    assert check(book, attempt=1)["status"] == "accepted"
    assert recall_files_exist(book) == (False, False)
    assert len(json.loads(cards_file(book).read_text())["cards"]) == 1


def test_accepting_on_a_later_attempt_also_invalidates_recall_files(book):
    make_recall_files(book)
    write_analyst_reply(book, SLUG, 2, 2, GOOD)
    check(book, attempt=2)
    assert recall_files_exist(book) == (False, False)


def test_a_retry_removes_recall_files_too(book):
    make_recall_files(book)
    write_analyst_reply(book, SLUG, 2, 2, [BAD])
    check(book, attempt=2)
    assert recall_files_exist(book) == (False, False)


def test_the_raw_analyst_replies_are_never_moved_by_a_check(book):
    write_analyst_reply(book, SLUG, 2, 1, GOOD)
    check(book, attempt=1)
    write_raw(storage.raw_analyst_path(book, SLUG, 2, 1), "broken")
    check(book, attempt=1)
    assert storage.raw_analyst_path(book, SLUG, 2, 1).read_text() == "broken"


def test_check_never_deletes_anything(book):
    """Every file that exists before a check is either still there or in superseded/."""
    write_analyst_reply(book, SLUG, 2, 1, GOOD)
    check(book, attempt=1)
    make_recall_files(book)
    before = sorted(p.read_bytes() for p in book.rglob("*") if p.is_file() and "logs" not in p.parts
                    and p.name != "checks.jsonl")
    write_analyst_reply(book, SLUG, 2, 2, [BAD])
    check(book, attempt=2)
    after = sorted(p.read_bytes() for p in book.rglob("*") if p.is_file() and "logs" not in p.parts
                   and p.name != "checks.jsonl")
    assert all(content in after for content in before)
    assert len(after) == len(before) + 1          # only the new raw reply was added


def test_cards_written_over_an_earlier_cards_file_keep_the_earlier_one(book):
    write_analyst_reply(book, SLUG, 2, 1, GOOD)
    check(book, attempt=1)
    first = cards_file(book).read_text()
    write_analyst_reply(book, SLUG, 2, 2, [GOOD[0]])
    check(book, attempt=2)
    assert cards_file(book).read_text() != first
    assert first in [(book / "books" / SLUG / "superseded" / n).read_text() for n in superseded_names(book)]


def test_each_move_is_logged_with_old_and_new_path(book):
    write_analyst_reply(book, SLUG, 2, 1, GOOD)
    check(book, attempt=1)
    make_recall_files(book)
    write_raw(storage.raw_analyst_path(book, SLUG, 2, 1), "broken")
    check(book, attempt=1)
    records = log_records(book, "file_superseded")
    assert [r["old_path"].rsplit("/", 2)[-2:] for r in records] == [["cards", "02.json"], ["recall", "02.json"],
                                                                     ["raw", "recall-02.json"]]
    for record in records:
        assert "/superseded/" in record["new_path"] and pathlib.Path(record["new_path"]).exists()
        assert record["attempt"] == 1 and record["chapter"] == 2 and "time" in record


def test_nothing_is_logged_as_superseded_when_nothing_existed(book):
    write_analyst_reply(book, SLUG, 2, 1, GOOD)
    check(book, attempt=1)
    assert log_records(book, "file_superseded") == []
    assert not (book / "books" / SLUG / "superseded").exists()


# --- cards reset ---------------------------------------------------------------------------------------------

def test_reset_moves_cards_recall_files_and_every_analyst_attempt(book):
    write_analyst_reply(book, SLUG, 2, 1, [BAD])
    check(book, attempt=1)
    write_analyst_reply(book, SLUG, 2, 3, GOOD)
    check(book, attempt=3)
    make_recall_files(book)
    result = cards.reset_chapter(book, SLUG, 2)
    assert result == {"status": "reset", "chapter": 2, "superseded": 5}
    assert not cards_file(book).exists() and recall_files_exist(book) == (False, False)
    assert storage.raw_analyst_paths(book, SLUG, 2) == []
    names = sorted(n.split("-", 1)[1] for n in superseded_names(book))
    assert names == ["cards--02.json", "raw--analyst-02-a1.json", "raw--analyst-02-a3.json",
                     "raw--recall-02.json", "recall--02.json"]


def test_reset_keeps_the_content_of_what_it_moved(book):
    write_analyst_reply(book, SLUG, 2, 1, GOOD)
    original = storage.raw_analyst_path(book, SLUG, 2, 1).read_text()
    cards.reset_chapter(book, SLUG, 2)
    moved = [(book / "books" / SLUG / "superseded" / n) for n in superseded_names(book)]
    assert [p.read_text() for p in moved] == [original]


def test_reset_leaves_other_chapters_untouched(data_dir):
    make_split_book(data_dir, SLUG, chapters={1: ["alpha beta gamma delta epsilon zeta eta"], 2: ["one two"]},
                    key_lessons={})
    for chapter in (1, 2):
        write_raw(storage.cards_path(data_dir, SLUG, chapter), {"c": chapter})
        write_raw(storage.recall_path(data_dir, SLUG, chapter), {"c": chapter})
        write_raw(storage.raw_recall_path(data_dir, SLUG, chapter), {"c": chapter})
        write_raw(storage.raw_analyst_path(data_dir, SLUG, chapter, 1), {"c": chapter})
    cards.reset_chapter(data_dir, SLUG, 2)
    assert storage.cards_path(data_dir, SLUG, 1).exists() and storage.recall_path(data_dir, SLUG, 1).exists()
    assert storage.raw_recall_path(data_dir, SLUG, 1).exists()
    assert storage.raw_analyst_path(data_dir, SLUG, 1, 1).exists()


def test_reset_makes_room_for_a_fresh_analyst_reply_at_attempt_one(book):
    write_analyst_reply(book, SLUG, 2, 1, [BAD])
    cards.reset_chapter(book, SLUG, 2)
    assert not storage.raw_analyst_path(book, SLUG, 2, 1).exists()
    write_analyst_reply(book, SLUG, 2, 1, GOOD)
    assert check(book, attempt=1)["status"] == "accepted"


def test_reset_on_a_fresh_chapter_does_nothing_and_logs_nothing(book):
    assert cards.reset_chapter(book, SLUG, 2) == {"status": "reset", "chapter": 2, "superseded": 0}
    assert log_records(book) == []


def test_reset_logs_each_move_without_an_attempt(book):
    write_analyst_reply(book, SLUG, 2, 1, GOOD)
    cards.reset_chapter(book, SLUG, 2)
    [record] = log_records(book, "file_superseded")
    assert record["attempt"] is None and record["chapter"] == 2 and record["old_path"].endswith("analyst-02-a1.json")


def test_reset_of_an_unknown_chapter_or_book(book):
    with pytest.raises(BookError, match="has no chapter 9"):
        cards.reset_chapter(book, SLUG, 9)
    with pytest.raises(BookError, match="No split book found"):
        cards.reset_chapter(book, "nothing", 2)
    with pytest.raises(BookError, match="book name is not valid"):
        cards.reset_chapter(book, "../x", 2)


# --- checks.jsonl outcome records --------------------------------------------------------------------------

def test_one_cards_result_record_per_call_with_kept_ids(book):
    write_analyst_reply(book, SLUG, 2, 3, [BAD, GOOD[0], GOOD[1]])
    check(book, attempt=3)
    [record] = log_records(book, "cards_result")
    assert record["status"] == "accepted_with_drops" and record["attempt"] == 3 and record["chapter"] == 2
    assert record["cards_kept"] == 2 and record["card_ids"] == ["c02-01", "c02-02"]
    assert len(record["problems"]) == 1 and "time" in record


def test_quote_records_carry_the_renumbered_card_id_of_kept_cards(book):
    write_analyst_reply(book, SLUG, 2, 3, [BAD, GOOD[0], GOOD[1]])
    check(book, attempt=3)
    assert [r["card_id"] for r in log_records(book, "card_quote")] == [None, "c02-01", "c02-02"]


def test_quote_records_of_an_accepted_run_carry_ids_in_order(book):
    write_analyst_reply(book, SLUG, 2, 1, GOOD)
    check(book, attempt=1)
    assert [r["card_id"] for r in log_records(book, "card_quote")] == ["c02-01", "c02-02"]


def test_quote_records_of_a_retry_have_no_card_ids(book):
    write_analyst_reply(book, SLUG, 2, 1, [GOOD[0], BAD])
    check(book, attempt=1)
    assert [r["card_id"] for r in log_records(book, "card_quote")] == [None, None]
    [record] = log_records(book, "cards_result")
    assert record["status"] == "retry" and record["card_ids"] == [] and record["cards_kept"] == 0


def test_schema_failure_also_writes_a_cards_result_record(book):
    write_raw(storage.raw_analyst_path(book, SLUG, 2, 3), "broken")
    check(book, attempt=3)
    [record] = log_records(book, "cards_result")
    assert record["status"] == "failed" and record["card_ids"] == [] and record["problems"]


def test_every_call_logs_exactly_one_cards_result(book):
    write_analyst_reply(book, SLUG, 2, 1, [BAD])
    check(book, attempt=1)
    write_analyst_reply(book, SLUG, 2, 2, GOOD)
    check(book, attempt=2)
    assert [r["status"] for r in log_records(book, "cards_result")] == ["retry", "accepted"]


def test_decisions_are_logged_at_debug_level(book, caplog):
    import logging
    write_analyst_reply(book, SLUG, 2, 3, [BAD, GOOD[0]])
    with caplog.at_level(logging.DEBUG, logger="bookpractice"):
        check(book, attempt=3)
    assert "dropping card 'Invented'" in caplog.text
    assert "chapter 2 attempt 3: accepted_with_drops, 1 cards kept" in caplog.text
