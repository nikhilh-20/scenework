import json

import pytest

from scenework import cards, config, ranking, storage
from scenework.errors import BookError, SchemaError
from tests.book_factory import (PROFILE, PROFILE_QUOTE_LIFE, QUOTE_ACROSS_LINES, QUOTE_CURLY, card, group,
                                make_split_book, write_analyst_reply, write_cards_file, write_profile,
                                write_raw, write_ranking_reply)

SLUG = "demo"


@pytest.fixture
def book(data_dir):
    """A split book with profile and cards c01-01, c01-02, c02-01."""
    make_split_book(data_dir, SLUG)
    write_profile(data_dir)
    write_cards_file(data_dir, SLUG, 1, ["c01-01", "c01-02"])
    write_cards_file(data_dir, SLUG, 2, ["c02-01"])
    return data_dir


def make_ids(count):
    return [f"c{n // 10 + 1:02d}-{n % 10 + 1:02d}" for n in range(count)]


@pytest.fixture
def big_book(data_dir):
    """A book with 20 cards, one card per group is created by the test."""
    make_split_book(data_dir, SLUG)
    write_profile(data_dir)
    ids = make_ids(20)
    write_cards_file(data_dir, SLUG, 1, ids[:10])
    write_cards_file(data_dir, SLUG, 2, ids[10:])
    return data_dir, ids


def saved_ranking(data_dir):
    return json.loads(storage.ranking_path(data_dir, SLUG).read_text())


def check_records(data_dir, name=None):
    path = storage.checks_log_path(data_dir, SLUG)
    records = [json.loads(line) for line in path.read_text().splitlines()] if path.is_file() else []
    return [r for r in records if name is None or r["check"] == name]


def accepted_reply(book):
    write_ranking_reply(book, SLUG, 1, [group("c01-01", ["c02-01"], centrality=4, relevance=5),
                                         group("c01-02", centrality=2, relevance=1)])


# --- accepted ------------------------------------------------------------------------------------------

def test_a_valid_reply_writes_the_ranking(book):
    accepted_reply(book)
    result = ranking.check_ranking(book, SLUG, 1)
    assert result == {"status": "accepted", "attempt": 1,
                      "practice_order": ["Technique c01-01", "Technique c01-02"], "problems": []}
    saved = saved_ranking(book)
    assert saved["schema_version"] == 1
    assert saved["profile_sha256"] == storage.sha256_file(storage.profile_path(book))
    assert saved["cards_sha256"] == storage.sha256_files(storage.card_file_paths(book, SLUG))
    assert [(g["primary"], g["score"]) for g in saved["groups"]] == [("c01-01", 9), ("c01-02", 3)]
    assert "active" not in saved and set(saved) == {"schema_version", "profile_sha256", "cards_sha256", "groups"}
    assert saved["groups"][0]["duplicates"] == ["c02-01"]


def test_the_accepted_result_is_logged(book):
    accepted_reply(book)
    ranking.check_ranking(book, SLUG, 1)
    [record] = check_records(book, "ranking_result")
    assert record["status"] == "accepted" and record["attempt"] == 1 and record["groups"] == 2
    assert record["practice_order"] == ["c01-01", "c01-02"] and "time" in record
    assert check_records(book, "ranking_problem") == []


def test_groups_are_ordered_by_score_then_relevance_then_primary_id(book):
    write_ranking_reply(book, SLUG, 1, [
        group("c02-01", centrality=1, relevance=4),     # score 5, relevance 4
        group("c01-02", centrality=3, relevance=2),     # score 5, relevance 2
        group("c01-01", centrality=0, relevance=2),     # score 2
    ])
    ranking.check_ranking(book, SLUG, 1)
    assert [g["primary"] for g in saved_ranking(book)["groups"]] == ["c02-01", "c01-02", "c01-01"]


def test_equal_score_and_relevance_fall_back_to_primary_id(book):
    write_ranking_reply(book, SLUG, 1, [group("c02-01", relevance=2), group("c01-02", relevance=2),
                                         group("c01-01", relevance=2)])
    ranking.check_ranking(book, SLUG, 1)
    assert [g["primary"] for g in saved_ranking(book)["groups"]] == ["c01-01", "c01-02", "c02-01"]


def test_a_group_with_relevance_zero_stays_in_the_practice_order(book):
    write_ranking_reply(book, SLUG, 1, [group("c01-01", centrality=5, relevance=0, quote=""),
                                         group("c01-02", centrality=0, relevance=1),
                                         group("c02-01", centrality=0, relevance=0, quote="")])
    result = ranking.check_ranking(book, SLUG, 1)
    saved = saved_ranking(book)
    assert [g["primary"] for g in saved["groups"]] == ["c01-01", "c01-02", "c02-01"]
    assert result["practice_order"] == ["Technique c01-01", "Technique c01-02", "Technique c02-01"]


def test_all_groups_relevance_zero_still_gives_a_practice_order(book):
    write_ranking_reply(book, SLUG, 1, [group("c01-01", ["c01-02", "c02-01"], relevance=0, quote="")])
    assert ranking.check_ranking(book, SLUG, 1)["practice_order"] == ["Technique c01-01"]


def test_every_group_is_in_the_practice_order_with_no_cut_off(big_book):
    data_dir, ids = big_book
    groups = [group(card_id, centrality=5 if n < 10 else 4, relevance=5 if n % 2 == 0 else 3)
              for n, card_id in enumerate(ids)]
    write_ranking_reply(data_dir, SLUG, 1, groups)
    result = ranking.check_ranking(data_dir, SLUG, 1)
    saved = saved_ranking(data_dir)
    assert len(saved["groups"]) == 20 and len(result["practice_order"]) == 20
    assert result["practice_order"] == [f"Technique {g['primary']}" for g in saved["groups"]]
    assert "active" not in saved


def test_the_practice_order_has_the_primary_of_each_group_not_its_duplicates(book):
    write_ranking_reply(book, SLUG, 1, [group("c01-01", ["c01-02"], centrality=5), group("c02-01", centrality=1)])
    result = ranking.check_ranking(book, SLUG, 1)
    assert result["practice_order"] == ["Technique c01-01", "Technique c02-01"]


def test_read_groups_returns_the_groups_best_first_and_ignores_an_old_active_list(book):
    accepted_reply(book)
    ranking.check_ranking(book, SLUG, 1)
    saved = saved_ranking(book)
    saved["active"] = ["c01-02"]            # a ranking.json made before the whole book was practised
    storage.write_json_atomic(storage.ranking_path(book, SLUG), saved)
    assert [g["primary"] for g in ranking.read_groups(book, SLUG)] == ["c01-01", "c01-02"]


@pytest.mark.parametrize("content", [[], "x", {"groups": "c01-01"}, {"groups": ["c01-01"]},
                                     {"groups": [{"primary": 5, "duplicates": []}]},
                                     {"groups": [{"primary": "c01-01"}]},
                                     {"groups": [{"primary": "c01-01", "duplicates": "c01-02"}]},
                                     {"groups": [{"primary": "c01-01", "duplicates": [3]}]},
                                     {"groups": [{"primary": "c01-01", "duplicates": [], "score": 8, "relevance": 4}]},
                                     {"groups": [{"primary": "c01-01", "duplicates": [], "related": "c01-02",
                                                  "score": 8, "relevance": 4}]},
                                     {"groups": [{"primary": "c01-01", "duplicates": [], "related": [3],
                                                  "score": 8, "relevance": 4}]}, {}])
def test_read_groups_rejects_a_damaged_file(book, content):
    storage.write_json_atomic(storage.ranking_path(book, SLUG), content)
    with pytest.raises(BookError, match="damaged"):
        ranking.read_groups(book, SLUG)


def test_require_current_names_what_is_wrong(book):
    with pytest.raises(BookError, match="ranking for this book is missing"):
        ranking.require_current(book, SLUG)
    accepted_reply(book)
    ranking.check_ranking(book, SLUG, 1)
    ranking.require_current(book, SLUG)
    write_profile(book, {"work": "a different job entirely, with new words", "daily_life": "x y z",
                         "improve": "p q r"})
    with pytest.raises(BookError, match="out of date"):
        ranking.require_current(book, SLUG)


def test_a_new_accepted_ranking_supersedes_the_old_one(book):
    accepted_reply(book)
    ranking.check_ranking(book, SLUG, 1)
    first = storage.ranking_path(book, SLUG).read_text()
    write_ranking_reply(book, SLUG, 2, [group("c01-01", ["c01-02", "c02-01"], quote=PROFILE_QUOTE_LIFE)])
    ranking.check_ranking(book, SLUG, 2)
    [old] = (storage.book_dir(book, SLUG) / "superseded").glob("*ranking.json")
    assert old.read_text() == first
    assert len(saved_ranking(book)["groups"]) == 1
    assert [r["check"] for r in check_records(book, "file_superseded")] == ["file_superseded"]


# --- retry and failed -----------------------------------------------------------------------------------

def test_a_bad_reply_gives_retry_and_logs_each_problem(book):
    write_ranking_reply(book, SLUG, 1, [group("c01-01", centrality=9, quote="made up words here")])
    result = ranking.check_ranking(book, SLUG, 1)
    assert result["status"] == "retry" and result["attempt"] == 1 and result["practice_order"] == []
    assert len(result["problems"]) == 3     # centrality, quote, missing ids
    logged = [r["problem"] for r in check_records(book, "ranking_problem")]
    assert logged == result["problems"]
    [final] = check_records(book, "ranking_result")
    assert final["status"] == "retry" and final["problems"] == result["problems"]
    assert not storage.ranking_path(book, SLUG).exists()


def test_retry_then_retry_then_failed(book):
    statuses = []
    for attempt in (1, 2, 3):
        write_ranking_reply(book, SLUG, attempt, [group("c01-01")])
        statuses.append(ranking.check_ranking(book, SLUG, attempt)["status"])
    assert statuses == ["retry", "retry", "failed"]
    assert not storage.ranking_path(book, SLUG).exists()


def test_retry_then_a_good_reply_is_accepted(book):
    write_ranking_reply(book, SLUG, 1, [group("c01-01")])
    assert ranking.check_ranking(book, SLUG, 1)["status"] == "retry"
    write_ranking_reply(book, SLUG, 2, [group("c01-01", ["c01-02", "c02-01"])])
    assert ranking.check_ranking(book, SLUG, 2)["status"] == "accepted"


@pytest.mark.parametrize("content, text", [
    (None, "File not found"),
    ("", "File is empty"),
    ('{"groups": [}', "not one clean JSON object"),
    ('```json\n{"groups": []}\n```', "not one clean JSON object"),
    ('{"groups": [], "groups": []}', "repeats the key 'groups'"),
    ("[]", "top level of the JSON is not an object"),
])
def test_a_damaged_or_missing_reply_gives_retry(book, content, text):
    if content is not None:
        write_raw(storage.raw_ranking_path(book, SLUG, 1), content)
    result = ranking.check_ranking(book, SLUG, 1)
    assert result["status"] == "retry" and text in result["problems"][0]


def test_a_failed_check_supersedes_an_older_ranking(book):
    accepted_reply(book)
    ranking.check_ranking(book, SLUG, 1)
    write_ranking_reply(book, SLUG, 2, [group("c01-01")])
    assert ranking.check_ranking(book, SLUG, 2)["status"] == "retry"
    assert not storage.ranking_path(book, SLUG).exists()
    assert len(list((storage.book_dir(book, SLUG) / "superseded").glob("*ranking.json"))) == 1


def test_the_attempt_must_be_in_range(book):
    for attempt in (0, 4, -1):
        with pytest.raises(BookError, match="The attempt number must be from 1 to 3."):
            ranking.check_ranking(book, SLUG, attempt)


# --- inputs the ranker cannot be blamed for ---------------------------------------------------------------

def test_a_missing_profile_is_an_error_not_a_retry(book):
    storage.profile_path(book).unlink()
    accepted_reply(book)
    with pytest.raises(SchemaError, match="File not found"):
        ranking.check_ranking(book, SLUG, 1)
    assert check_records(book) == []


def test_an_invalid_profile_is_an_error_not_a_retry(book):
    write_profile(book, {"work": "x"})
    accepted_reply(book)
    with pytest.raises(SchemaError, match="missing key"):
        ranking.check_ranking(book, SLUG, 1)


def test_a_book_without_cards_is_an_error(data_dir):
    make_split_book(data_dir, SLUG)
    write_profile(data_dir)
    with pytest.raises(BookError, match="^There are no cards to rank.$"):
        ranking.check_ranking(data_dir, SLUG, 1)
    assert check_records(data_dir) == []


def test_a_bad_slug_is_an_error(data_dir):
    with pytest.raises(BookError, match="book name is not valid"):
        ranking.check_ranking(data_dir, "../x", 1)


def test_cards_files_that_hold_no_cards_are_an_error_before_any_attempt_is_used(data_dir):
    make_split_book(data_dir, SLUG)
    write_profile(data_dir)
    write_cards_file(data_dir, SLUG, 1, [])
    write_ranking_reply(data_dir, SLUG, 1, [group("c01-01")])
    with pytest.raises(BookError, match="^There are no cards to rank.$"):
        ranking.check_ranking(data_dir, SLUG, 1)
    assert check_records(data_dir) == []


def test_practice_order_follows_the_ranking_and_is_empty_on_retry(book):
    write_ranking_reply(book, SLUG, 1, [group("c01-01", centrality=1), group("c01-02", centrality=5),
                                         group("c02-01", centrality=3, relevance=0, quote="")])
    result = ranking.check_ranking(book, SLUG, 1)
    assert result["practice_order"] == ["Technique c01-02", "Technique c01-01", "Technique c02-01"]
    write_ranking_reply(book, SLUG, 2, [group("c01-01")])
    retry = ranking.check_ranking(book, SLUG, 2)
    assert retry["practice_order"] == []


# --- reset ---------------------------------------------------------------------------------------------------

def test_reset_supersedes_the_ranking_and_every_reply(book):
    accepted_reply(book)
    ranking.check_ranking(book, SLUG, 1)
    write_ranking_reply(book, SLUG, 2, [group("c01-01")])
    write_raw(storage.book_dir(book, SLUG) / "raw" / "analyst-01-a1.json", "{}")
    result = ranking.reset_ranking(book, SLUG)
    assert result == {"status": "reset", "superseded": 3}
    assert not storage.ranking_path(book, SLUG).exists()
    assert storage.raw_ranking_paths(book, SLUG) == []
    assert (storage.book_dir(book, SLUG) / "raw" / "analyst-01-a1.json").exists()
    assert len(list((storage.book_dir(book, SLUG) / "superseded").iterdir())) == 3
    assert len(check_records(book, "file_superseded")) == 3


def test_reset_with_nothing_to_move(book):
    assert ranking.reset_ranking(book, SLUG) == {"status": "reset", "superseded": 0}


def test_after_a_reset_the_ranker_can_start_at_attempt_one_again(book):
    accepted_reply(book)
    ranking.check_ranking(book, SLUG, 1)
    ranking.reset_ranking(book, SLUG)
    assert ranking.check_ranking(book, SLUG, 1)["status"] == "retry"      # no reply file yet
    accepted_reply(book)
    assert ranking.check_ranking(book, SLUG, 1)["status"] == "accepted"


def test_reset_of_an_unsplit_book_is_an_error(data_dir):
    with pytest.raises(BookError, match="No split book found"):
        ranking.reset_ranking(data_dir, "nothing")


# --- stale detection --------------------------------------------------------------------------------------------

def test_state_is_missing_without_a_ranking(book):
    assert ranking.ranking_state(book, SLUG) == "missing"


def test_state_is_current_after_an_accepted_check(book):
    accepted_reply(book)
    ranking.check_ranking(book, SLUG, 1)
    assert ranking.ranking_state(book, SLUG) == "current"


def test_state_is_stale_after_the_profile_changes(book):
    accepted_reply(book)
    ranking.check_ranking(book, SLUG, 1)
    write_profile(book, {**PROFILE, "improve": "I want to learn to say no."})
    assert ranking.ranking_state(book, SLUG) == "stale"


def test_state_is_stale_after_a_resume_is_added_or_replaced(book):
    accepted_reply(book)
    ranking.check_ranking(book, SLUG, 1)
    storage.write_text_atomic(storage.resume_path(book), "First resume")
    assert ranking.ranking_state(book, SLUG) == "stale"
    ranking.check_ranking(book, SLUG, 1)
    assert ranking.ranking_state(book, SLUG) == "current"
    storage.write_text_atomic(storage.resume_path(book), "Second resume")
    assert ranking.ranking_state(book, SLUG) == "stale"


def test_a_profile_quote_may_come_from_the_resume(book):
    storage.write_text_atomic(storage.resume_path(book), "Ran vendor contract talks\nacross three regions every quarter.")
    write_ranking_reply(book, SLUG, 1, [group("c01-01", quote="vendor contract talks across three regions"),
                                         group("c01-02", relevance=0, quote=""), group("c02-01")])
    assert ranking.check_ranking(book, SLUG, 1)["status"] == "accepted"


def test_a_quote_from_a_resume_that_does_not_exist_is_rejected(book):
    write_ranking_reply(book, SLUG, 1, [group("c01-01", quote="vendor contract talks across three regions"),
                                         group("c01-02", relevance=0, quote=""), group("c02-01")])
    result = ranking.check_ranking(book, SLUG, 1)
    assert result["status"] == "retry" and "not found in the profile" in result["problems"][0]


def test_state_is_stale_when_the_profile_is_gone(book):
    accepted_reply(book)
    ranking.check_ranking(book, SLUG, 1)
    storage.profile_path(book).unlink()
    assert ranking.ranking_state(book, SLUG) == "stale"


def test_state_is_stale_after_a_cards_file_changes(book):
    accepted_reply(book)
    ranking.check_ranking(book, SLUG, 1)
    write_cards_file(book, SLUG, 2, ["c02-01", "c02-02"])
    assert ranking.ranking_state(book, SLUG) == "stale"


def test_state_is_stale_after_a_cards_file_is_added_or_removed(book):
    accepted_reply(book)
    ranking.check_ranking(book, SLUG, 1)
    write_cards_file(book, SLUG, 3, ["c03-01"])
    assert ranking.ranking_state(book, SLUG) == "stale"
    storage.cards_path(book, SLUG, 3).unlink()
    storage.cards_path(book, SLUG, 2).unlink()
    assert ranking.ranking_state(book, SLUG) == "stale"


def test_state_with_a_damaged_ranking_file_is_an_error(book):
    write_raw(storage.ranking_path(book, SLUG), "{not json")
    with pytest.raises(BookError, match="damaged"):
        ranking.ranking_state(book, SLUG)


@pytest.mark.parametrize("content", ["[]", "null", '"text"', "3"])
def test_state_with_a_ranking_file_that_is_not_an_object_is_a_damaged_file_error(book, content):
    write_raw(storage.ranking_path(book, SLUG), content)
    with pytest.raises(BookError, match="A saved file is damaged"):
        ranking.ranking_state(book, SLUG)


def test_state_with_a_ranking_missing_its_hashes_is_stale(book):
    write_raw(storage.ranking_path(book, SLUG), {"groups": []})
    assert ranking.ranking_state(book, SLUG) == "stale"


# --- stale after the real cards commands ------------------------------------------------------------------

def _rank_chapter_two(data_dir):
    """Rank the book after the real cards check wrote chapter 2's cards."""
    write_analyst_reply(data_dir, SLUG, 2, 1, [card(quote=QUOTE_CURLY)])
    assert cards.check_chapter(data_dir, SLUG, 2, 1)["status"] == "accepted"
    write_ranking_reply(data_dir, SLUG, 1, [group("c02-01")])
    assert ranking.check_ranking(data_dir, SLUG, 1)["status"] == "accepted"
    assert ranking.ranking_state(data_dir, SLUG) == "current"


def test_ranking_is_stale_after_a_real_cards_reset(data_dir):
    make_split_book(data_dir, SLUG)
    write_profile(data_dir)
    _rank_chapter_two(data_dir)
    cards.reset_chapter(data_dir, SLUG, 2)
    assert ranking.ranking_state(data_dir, SLUG) == "stale"


def test_ranking_is_stale_after_a_real_cards_check_writes_different_cards(data_dir):
    make_split_book(data_dir, SLUG)
    write_profile(data_dir)
    _rank_chapter_two(data_dir)
    cards.reset_chapter(data_dir, SLUG, 2)
    write_analyst_reply(data_dir, SLUG, 2, 1, [card(technique="Silence", quote=QUOTE_ACROSS_LINES)])
    assert cards.check_chapter(data_dir, SLUG, 2, 1)["status"] == "accepted"
    assert ranking.ranking_state(data_dir, SLUG) == "stale"


def test_ranking_stays_current_when_a_real_cards_check_rewrites_identical_cards(data_dir):
    make_split_book(data_dir, SLUG)
    write_profile(data_dir)
    _rank_chapter_two(data_dir)
    cards.reset_chapter(data_dir, SLUG, 2)
    write_analyst_reply(data_dir, SLUG, 2, 1, [card(quote=QUOTE_CURLY)])
    cards.check_chapter(data_dir, SLUG, 2, 1)
    assert ranking.ranking_state(data_dir, SLUG) == "current"


@pytest.mark.parametrize("name", ["active_scene.json", "pending_brief.json"])
def test_ranking_check_is_refused_while_a_scene_is_in_play(book, name):
    accepted_reply(book)
    (book / name).write_text("{}")
    with pytest.raises(BookError, match="Not available during a practice scene."):
        ranking.check_ranking(book, SLUG, 1)
    assert not storage.ranking_path(book, SLUG).exists()
    assert check_records(book) == []
