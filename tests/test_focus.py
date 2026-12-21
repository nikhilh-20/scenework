import json

import pytest

from scenework import focus, ranking, storage
from scenework.errors import BookError
from tests.book_factory import (FOCUS_TEXT, group, make_ranked_book, write_profile, write_raw,
                                write_ranking_reply)

SLUG = "demo"


@pytest.fixture
def book(data_dir):
    """A ranked book: c01-01, c01-02 and c02-01 are three groups, best first in that order."""
    return make_ranked_book(data_dir, SLUG)


@pytest.fixture
def merged_book(data_dir):
    """A ranked book where c02-01 is a duplicate of c01-02, and c01-02 ranks above c01-01."""
    make_ranked_book(data_dir, SLUG)
    ranking.reset_ranking(data_dir, SLUG)
    write_ranking_reply(data_dir, SLUG, 1, [group("c01-01", centrality=1, relevance=1),
                                            group("c01-02", ["c02-01"], centrality=5, relevance=5)])
    assert ranking.check_ranking(data_dir, SLUG, 1)["status"] == "accepted"
    return data_dir


def reply(data_dir, card_ids, attempt=1, focus_text=FOCUS_TEXT):
    return write_raw(storage.raw_focus_path(data_dir, SLUG, attempt), {"focus": focus_text, "card_ids": card_ids})


def records(data_dir, name=None):
    path = storage.checks_log_path(data_dir, SLUG)
    found = [json.loads(line) for line in path.read_text().splitlines()]
    return [r for r in found if name is None or r["check"] == name]


def saved_focus(data_dir):
    return json.loads(storage.focus_path(data_dir, SLUG).read_text())


# --- accepted ------------------------------------------------------------------------------------------

def test_a_valid_reply_writes_focus_json_and_prints_only_a_count(book):
    reply(book, ["c01-02", "c02-01"])
    result = focus.check_focus(book, SLUG, 1)
    assert result == {"status": "accepted", "attempt": 1, "matched": 2, "problems": []}
    assert saved_focus(book) == {"schema_version": 1, "focus": FOCUS_TEXT, "card_ids": ["c01-02", "c02-01"]}


def test_the_result_never_holds_card_ids_techniques_or_text(book):
    reply(book, ["c01-02"])
    printed = json.dumps(focus.check_focus(book, SLUG, 1))
    assert "c01-02" not in printed and "Technique" not in printed and FOCUS_TEXT not in printed


def test_the_cards_are_put_in_practice_order_not_the_matchers_order(book):
    reply(book, ["c02-01", "c01-01", "c01-02"])
    focus.check_focus(book, SLUG, 1)
    assert saved_focus(book)["card_ids"] == ["c01-01", "c01-02", "c02-01"]


def test_a_merged_duplicate_maps_to_the_primary_of_its_group(merged_book):
    reply(merged_book, ["c02-01"])
    assert focus.check_focus(merged_book, SLUG, 1)["matched"] == 1
    assert saved_focus(merged_book)["card_ids"] == ["c01-02"]


def test_a_primary_and_its_duplicate_give_one_card(merged_book):
    reply(merged_book, ["c02-01", "c01-02", "c01-01"])
    result = focus.check_focus(merged_book, SLUG, 1)
    assert result["matched"] == 2
    assert saved_focus(merged_book)["card_ids"] == ["c01-02", "c01-01"]


def test_the_accepted_result_is_logged_with_the_focus_text(book):
    reply(book, ["c01-02"], attempt=2)
    focus.check_focus(book, SLUG, 2)
    [record] = records(book, "focus_result")
    assert record["status"] == "accepted" and record["attempt"] == 2 and record["focus"] == FOCUS_TEXT
    assert record["card_ids"] == ["c01-02"] and record["problems"] == [] and "time" in record
    assert records(book, "focus_problem") == []


def test_a_new_accepted_focus_supersedes_the_old_one(book):
    reply(book, ["c01-01"])
    focus.check_focus(book, SLUG, 1)
    first = storage.focus_path(book, SLUG).read_text()
    reply(book, ["c02-01"], attempt=2, focus_text="a second request")
    focus.check_focus(book, SLUG, 2)
    [old] = (storage.book_dir(book, SLUG) / "superseded").glob("*focus.json")
    assert old.read_text() == first
    assert saved_focus(book)["card_ids"] == ["c02-01"]
    assert [r["check"] for r in records(book, "file_superseded")] == ["file_superseded"]


# --- no match ------------------------------------------------------------------------------------------

def test_a_valid_reply_with_no_card_is_no_match_and_leaves_no_focus_file(book):
    reply(book, [])
    result = focus.check_focus(book, SLUG, 1)
    assert result == {"status": "no_match", "attempt": 1, "matched": 0, "problems": []}
    assert not storage.focus_path(book, SLUG).exists()
    [record] = records(book, "focus_result")
    assert record["status"] == "no_match" and record["card_ids"] == []


def test_no_match_supersedes_an_older_focus_file(book):
    reply(book, ["c01-01"])
    focus.check_focus(book, SLUG, 1)
    reply(book, [], attempt=2)
    focus.check_focus(book, SLUG, 2)
    assert not storage.focus_path(book, SLUG).exists()
    assert len(list((storage.book_dir(book, SLUG) / "superseded").glob("*focus.json"))) == 1


# --- retry and failed ----------------------------------------------------------------------------------

def test_a_bad_reply_gives_retry_and_logs_each_problem(book):
    reply(book, ["c09-09", "c09-09"])
    result = focus.check_focus(book, SLUG, 1)
    assert result["status"] == "retry" and result["attempt"] == 1 and result["matched"] == 0
    assert result["problems"] == ["card_ids names an unknown card id: c09-09",
                                  "card_ids names an unknown card id: c09-09",
                                  "card_ids lists c09-09 more than once"]
    assert [r["problem"] for r in records(book, "focus_problem")] == result["problems"]
    [final] = records(book, "focus_result")
    assert final["status"] == "retry" and final["problems"] == result["problems"]
    assert not storage.focus_path(book, SLUG).exists()


def test_retry_then_retry_then_failed(book):
    statuses = []
    for attempt in (1, 2, 3):
        reply(book, ["c09-09"], attempt=attempt)
        statuses.append(focus.check_focus(book, SLUG, attempt)["status"])
    assert statuses == ["retry", "retry", "failed"]


def test_retry_then_a_good_reply_is_accepted(book):
    reply(book, ["c09-09"])
    assert focus.check_focus(book, SLUG, 1)["status"] == "retry"
    reply(book, ["c01-01"], attempt=2)
    assert focus.check_focus(book, SLUG, 2)["status"] == "accepted"


@pytest.mark.parametrize("content, text", [
    (None, "File not found"),
    ("", "File is empty"),
    ('{"focus": "x", "card_ids": [}', "not one clean JSON object"),
    ('```json\n{"focus": "x", "card_ids": []}\n```', "not one clean JSON object"),
    ('{"focus": "x", "focus": "y", "card_ids": []}', "repeats the key 'focus'"),
    ("[]", "top level of the JSON is not an object"),
])
def test_a_damaged_or_missing_reply_gives_retry(book, content, text):
    if content is not None:
        write_raw(storage.raw_focus_path(book, SLUG, 1), content)
    result = focus.check_focus(book, SLUG, 1)
    assert result["status"] == "retry" and text in result["problems"][0]


def test_a_rejected_reply_supersedes_an_older_focus_file(book):
    reply(book, ["c01-01"])
    focus.check_focus(book, SLUG, 1)
    reply(book, ["c09-09"], attempt=2)
    assert focus.check_focus(book, SLUG, 2)["status"] == "retry"
    assert not storage.focus_path(book, SLUG).exists()


def test_the_attempt_must_be_in_range(book):
    for attempt in (0, 4, -1):
        with pytest.raises(BookError, match="The attempt number must be from 1 to 3."):
            focus.check_focus(book, SLUG, attempt)


# --- inputs the matcher cannot be blamed for -----------------------------------------------------------

def test_an_unknown_book_is_an_error(data_dir):
    with pytest.raises(BookError, match="No split book"):
        focus.check_focus(data_dir, SLUG, 1)


def test_a_missing_ranking_is_an_error_not_a_retry(book):
    reply(book, ["c01-01"])
    storage.ranking_path(book, SLUG).unlink()
    with pytest.raises(BookError, match="ranking for this book is missing"):
        focus.check_focus(book, SLUG, 1)
    assert not storage.checks_log_path(book, SLUG).exists() or records(book, "focus_result") == []


def test_a_stale_ranking_is_an_error_not_a_retry(book):
    reply(book, ["c01-01"])
    write_profile(book, {"work": "a different job entirely, with new words", "daily_life": "x y z",
                         "improve": "p q r"})
    with pytest.raises(BookError, match="out of date"):
        focus.check_focus(book, SLUG, 1)


@pytest.mark.parametrize("name", ["active_scene.json", "pending_brief.json"])
def test_check_is_refused_while_a_scene_is_in_play(book, name):
    reply(book, ["c01-01"])
    (book / name).write_text("{}")
    with pytest.raises(BookError, match="^Not available during a practice scene.$"):
        focus.check_focus(book, SLUG, 1)
    assert not storage.focus_path(book, SLUG).exists()


# --- reset ---------------------------------------------------------------------------------------------

def test_reset_supersedes_the_focus_and_every_reply(book):
    reply(book, ["c01-01"])
    focus.check_focus(book, SLUG, 1)
    reply(book, ["c01-02"], attempt=2)
    write_raw(storage.book_dir(book, SLUG) / "raw" / "analyst-01-a1.json", "{}")
    assert focus.reset_focus(book, SLUG) == {"status": "reset", "superseded": 3}
    assert not storage.focus_path(book, SLUG).exists() and storage.raw_focus_paths(book, SLUG) == []
    assert (storage.book_dir(book, SLUG) / "raw" / "analyst-01-a1.json").exists()
    assert len(records(book, "file_superseded")) == 3


def test_reset_with_nothing_to_move_reports_zero(book):
    assert focus.reset_focus(book, SLUG) == {"status": "reset", "superseded": 0}


def test_after_a_reset_the_next_matcher_run_can_start_at_attempt_one(book):
    reply(book, ["c01-01"])
    focus.reset_focus(book, SLUG)
    reply(book, ["c01-02"])
    assert focus.check_focus(book, SLUG, 1)["status"] == "accepted"


def test_reset_of_an_unknown_book_is_an_error(data_dir):
    with pytest.raises(BookError, match="No split book"):
        focus.reset_focus(data_dir, SLUG)


@pytest.mark.parametrize("name", ["active_scene.json", "pending_brief.json"])
def test_reset_is_refused_while_a_scene_is_in_play(book, name):
    reply(book, ["c01-01"])
    (book / name).write_text("{}")
    with pytest.raises(BookError, match="^Not available during a practice scene.$"):
        focus.reset_focus(book, SLUG)
    assert storage.raw_focus_path(book, SLUG, 1).exists()


# --- load_focus ----------------------------------------------------------------------------------------

def test_load_focus_without_a_file_is_none(book):
    assert focus.load_focus(book, SLUG) is None


def test_load_focus_returns_the_text_and_the_ids(book):
    reply(book, ["c01-02", "c01-01"])
    focus.check_focus(book, SLUG, 1)
    assert focus.load_focus(book, SLUG) == {"focus": FOCUS_TEXT, "card_ids": ["c01-01", "c01-02"]}


@pytest.mark.parametrize("content", [
    [], "x", {}, {"schema_version": 1, "focus": FOCUS_TEXT},
    {"schema_version": 1, "focus": FOCUS_TEXT, "card_ids": ["c01-01"], "extra": 1},
    {"schema_version": 1, "focus": "", "card_ids": ["c01-01"]},
    {"schema_version": 1, "focus": 5, "card_ids": ["c01-01"]},
    {"schema_version": 1, "focus": FOCUS_TEXT, "card_ids": []},
    {"schema_version": 1, "focus": FOCUS_TEXT, "card_ids": "c01-01"},
    {"schema_version": 1, "focus": FOCUS_TEXT, "card_ids": ["c01-01", 3]},
])
def test_load_focus_rejects_a_damaged_file(book, content):
    storage.write_json_atomic(storage.focus_path(book, SLUG), content)
    with pytest.raises(BookError, match="damaged"):
        focus.load_focus(book, SLUG)


# --- supersede_focus -----------------------------------------------------------------------------------

def test_supersede_focus_moves_the_file_and_logs_the_context(book):
    reply(book, ["c01-01"])
    focus.check_focus(book, SLUG, 1)
    assert focus.supersede_focus(book, SLUG, scene_id="s1", reason="used") == 1
    assert not storage.focus_path(book, SLUG).exists()
    record = records(book, "file_superseded")[-1]
    assert record["scene_id"] == "s1" and record["reason"] == "used"


def test_supersede_focus_with_no_file_does_nothing(book):
    assert focus.supersede_focus(book, SLUG) == 0
