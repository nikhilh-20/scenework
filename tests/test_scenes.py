import json

import pytest

from scenework import brief_check, config, history, ranking, scene_state, scenes, storage
from scenework.errors import BookError
from tests.book_factory import (PROFILE_QUOTE_WORK, TECHNIQUES, card_quote, good_brief, group, make_ranked_book,
                                write_brief, write_cards_file, write_profile, write_ranking_reply)

SLUG = "demo"


@pytest.fixture
def book(data_dir):
    return make_ranked_book(data_dir, SLUG)


def prepare(data_dir):
    return scenes.prepare_scene(data_dir, SLUG)


def key_of(data_dir, scene_id):
    return json.loads(storage.scene_key_path(data_dir, SLUG, scene_id).read_text())


def state_of(data_dir, scene_id):
    return scene_state.load_state(data_dir, SLUG, scene_id)


def pending(data_dir):
    return json.loads(storage.pending_brief_path(data_dir).read_text())


def checks(data_dir, name):
    path = storage.checks_log_path(data_dir, SLUG)
    return [r for r in map(json.loads, path.read_text().splitlines()) if r["check"] == name]


def ready_scene(data_dir):
    """A prepared scene whose brief passed its check."""
    out = prepare(data_dir)
    write_brief(data_dir, SLUG, out["scene_id"], good_brief(out["scene_id"]))
    assert brief_check.check_brief(data_dir, out["scene_id"]) == {"status": "ok"}
    return out["scene_id"]


# --- prepare: requirements -----------------------------------------------------------------------------

def test_prepare_needs_a_split_book(data_dir):
    with pytest.raises(BookError, match="No split book"):
        prepare(data_dir)


def test_prepare_needs_a_valid_profile(book):
    storage.profile_path(book).unlink()
    with pytest.raises(BookError, match="The profile is missing or not valid"):
        prepare(book)
    write_profile(book, {"work": "", "daily_life": "x", "improve": "y"})
    with pytest.raises(BookError, match="The profile is missing or not valid"):
        prepare(book)


def test_prepare_needs_a_ranking(book):
    storage.ranking_path(book, SLUG).unlink()
    with pytest.raises(BookError, match="ranking for this book is missing"):
        prepare(book)


def test_prepare_refuses_a_stale_ranking(book):
    write_profile(book, {"work": "a different job entirely, with new words", "daily_life": "x y z",
                         "improve": "p q r"})
    with pytest.raises(BookError, match="out of date"):
        prepare(book)


def test_prepare_refuses_when_a_scene_is_active(book):
    scene_state.write_active(book, "s20260101-000001-aaaa", SLUG)
    with pytest.raises(BookError, match="already in progress"):
        prepare(book)
    assert scene_state.list_states(book, SLUG) == []


def test_prepare_with_an_empty_ranking_is_an_error(book):
    ranking = json.loads(storage.ranking_path(book, SLUG).read_text())
    ranking["groups"] = []
    storage.write_json_atomic(storage.ranking_path(book, SLUG), ranking)
    with pytest.raises(BookError, match="There are no techniques to practise for this book."):
        prepare(book)


def test_a_damaged_ranking_groups_list_is_an_error(book):
    ranking = json.loads(storage.ranking_path(book, SLUG).read_text())
    ranking["groups"] = "c01-01"
    storage.write_json_atomic(storage.ranking_path(book, SLUG), ranking)
    with pytest.raises(BookError, match="damaged"):
        prepare(book)


def test_practice_card_ids_are_the_primary_of_every_group_in_stored_order(book):
    assert scenes.practice_card_ids(book, SLUG) == ["c01-01", "c01-02", "c02-01"]


def test_a_group_with_relevance_zero_is_in_the_pool(data_dir):
    make_ranked_book(data_dir, SLUG)
    ranking.reset_ranking(data_dir, SLUG)
    write_ranking_reply(data_dir, SLUG, 1, [group("c01-01", centrality=5, relevance=5),
                                            group("c01-02", centrality=5, relevance=0, quote=""),
                                            group("c02-01", centrality=0, relevance=0, quote="")])
    ranking.check_ranking(data_dir, SLUG, 1)
    assert scenes.practice_card_ids(data_dir, SLUG) == ["c01-01", "c01-02", "c02-01"]


def test_a_ranking_file_with_an_old_active_list_gives_the_full_pool(book):
    saved = json.loads(storage.ranking_path(book, SLUG).read_text())
    saved["active"] = ["c01-02"]
    storage.write_json_atomic(storage.ranking_path(book, SLUG), saved)
    assert scenes.practice_card_ids(book, SLUG) == ["c01-01", "c01-02", "c02-01"]
    assert state_of(book, prepare(book)["scene_id"])["card_id"] == "c01-01"


# --- prepare: what it writes and prints ----------------------------------------------------------------

def test_prepare_prints_only_ids_paths_and_status(book):
    out = prepare(book)
    assert set(out) == {"scene_id", "key_path", "brief_path", "status", "difficulty"} and out["status"] == "pending"
    assert out["key_path"] == str(storage.scene_key_path(book, SLUG, out["scene_id"]).resolve())
    assert out["brief_path"] == str(storage.scene_brief_path(book, SLUG, out["scene_id"]).resolve())
    printed = json.dumps(out)
    for card_id, technique in TECHNIQUES.items():
        assert technique not in printed and card_quote(card_id) not in printed


def test_prepare_writes_the_key_with_the_full_card_and_the_setting(book):
    out = prepare(book)
    key = key_of(book, out["scene_id"])
    assert key["schema_version"] == 1 and key["scene_id"] == out["scene_id"]
    assert key["card"] == {"id": "c01-01", "chapter": 1, "technique": "Mirroring (echo)",
                           "when_to_use": "When c01-01 applies.", "how": "Do c01-01.",
                           "common_misuse": "Misusing c01-01.", "quote": card_quote("c01-01")}
    assert key["setting"] == "work" and key["previous_scenes"] == [] and key["focus"] is None


def test_prepare_writes_a_pending_state_and_the_pending_brief_file(book):
    out = prepare(book)
    state = state_of(book, out["scene_id"])
    assert state["status"] == "pending" and state["card_id"] == "c01-01" and state["brief_attempts"] == 0
    assert pending(book) == {"scene_id": out["scene_id"], "brief_path": out["brief_path"]}


def test_prepare_logs_the_choice(book):
    out = prepare(book)
    [record] = checks(book, "scene_prepared")
    assert record["scene_id"] == out["scene_id"] and record["card_id"] == "c01-01"
    assert record["setting"] == "work"


def test_the_first_scene_uses_the_top_ranked_card_and_the_next_skips_it(book):
    first = ready_scene(book)
    scene_state.transition(book, state_of(book, first), "playing")      # not reusable any more
    second = prepare(book)["scene_id"]
    assert state_of(book, second)["card_id"] == "c01-02"


def grade_cards(data_dir, *card_scores):
    """Append one grade record per (card id, score) pair, oldest first, all in the work setting."""
    for number, (card_id, score) in enumerate(card_scores, start=1):
        history.append_record(data_dir, SLUG, "grade", {"scene_id": f"s2026010{number}-000000-aaaa",
                                                        "card_id": card_id, "setting": "work", "score": score})


def test_the_scheduler_uses_history_for_card_and_setting(book):
    # c01-02 is weak and two graded scenes came after it, so it is due before the ungraded cards.
    grade_cards(book, ("c01-02", 0), ("c01-01", 3), ("c02-01", 3))
    state = state_of(book, prepare(book)["scene_id"])
    assert state["card_id"] == "c01-02" and state["setting"] == "daily_life"


def test_a_weak_card_that_is_not_due_yet_waits_for_the_cards_without_a_grade(book):
    grade_cards(book, ("c01-01", 3), ("c01-02", 0), ("c02-01", 3))      # one graded scene came after c01-02, so it is not due yet
    state = state_of(book, prepare(book)["scene_id"])
    assert state["card_id"] == "c01-01"


def test_a_stale_card_in_the_ranking_but_missing_from_the_cards_is_an_error(book):
    ranking = json.loads(storage.ranking_path(book, SLUG).read_text())
    ranking["groups"][0]["primary"] = "c09-09"
    storage.write_json_atomic(storage.ranking_path(book, SLUG), ranking)
    with pytest.raises(BookError, match="c09-09 is not in the book's cards files"):
        prepare(book)


# --- prepare: previous scenes and reuse ----------------------------------------------------------------

def _find_card_text(data_dir, card_id):
    """The full card with this id from the book's cards files."""
    return scenes._find_card(data_dir, SLUG, card_id)


def accepted_scene(data_dir, card_id, number, status="finished", text=None, focus=None):
    """Write a scene of the given card whose brief was accepted at some time."""
    scene_id = f"s2025010{number}-000000-aaaa"
    state = scene_state.create_state(data_dir, SLUG, scene_id, card_id, "work", "easy")
    scene_state.write_key(data_dir, SLUG, scene_id, _find_card_text(data_dir, card_id), "work", [], focus)
    state["status"] = status
    scene_state.save_state(data_dir, state)
    write_brief(data_dir, SLUG, scene_id, good_brief(scene_id, scene=text or f"Earlier scene {number}."))
    return scene_id


def test_previous_scenes_list_up_to_five_newest_first_for_this_card_only(book):
    for number in range(1, 8):
        accepted_scene(book, "c01-01", number)
    accepted_scene(book, "c01-02", 8, text="Other card scene.")
    key = key_of(book, prepare(book)["scene_id"])
    assert key["previous_scenes"] == [f"Earlier scene {n}." for n in (7, 6, 5, 4, 3)]


def test_previous_scenes_leave_out_unaccepted_and_missing_briefs(book):
    accepted_scene(book, "c01-01", 1, status="abandoned")
    accepted_scene(book, "c01-01", 2, status="finished", text="Kept.")
    storage.scene_brief_path(book, SLUG, accepted_scene(book, "c01-01", 3)).unlink()
    accepted_scene(book, "c01-02", 4)       # the newest scene has another card, so c01-01 is picked
    key = key_of(book, prepare(book)["scene_id"])
    assert key["previous_scenes"] == ["Kept."]


def test_the_last_scene_card_is_avoided_but_an_abandoned_scene_is_not_counted(book):
    accepted_scene(book, "c01-01", 1, status="finished")
    assert state_of(book, prepare(book)["scene_id"])["card_id"] == "c01-02"


def test_an_abandoned_scene_does_not_block_the_same_card(book):
    accepted_scene(book, "c01-01", 1, status="abandoned")
    assert state_of(book, prepare(book)["scene_id"])["card_id"] == "c01-01"


def test_a_pending_scene_is_reused(book):
    first = prepare(book)
    second = prepare(book)
    assert first == second
    assert len(scene_state.list_states(book, SLUG)) == 1
    assert pending(book)["scene_id"] == first["scene_id"]


def test_a_pending_scene_with_an_unchecked_brief_is_reused_and_the_brief_moved_away(book):
    first = prepare(book)
    write_brief(book, SLUG, first["scene_id"], good_brief(first["scene_id"]))
    assert prepare(book) == first
    assert not storage.scene_brief_path(book, SLUG, first["scene_id"]).exists()
    assert len(list((storage.book_dir(book, SLUG) / "superseded").glob("*brief.json"))) == 1
    assert checks(book, "file_superseded")[-1]["scene_id"] == first["scene_id"]
    assert pending(book)["scene_id"] == first["scene_id"]


def test_a_ready_scene_is_reused_unchanged_and_reports_ready(book):
    scene_id = ready_scene(book)
    brief_before = storage.scene_brief_path(book, SLUG, scene_id).read_text()
    out = prepare(book)
    assert out["scene_id"] == scene_id and out["status"] == "ready"
    assert state_of(book, scene_id)["status"] == "ready"
    assert storage.scene_brief_path(book, SLUG, scene_id).read_text() == brief_before
    assert not storage.pending_brief_path(book).exists()
    assert not (storage.book_dir(book, SLUG) / "superseded").exists()
    assert len(scene_state.list_states(book, SLUG)) == 1


def test_a_reused_ready_scene_can_be_started(book):
    scene_id = ready_scene(book)
    assert prepare(book)["status"] == "ready"
    assert "turn_limit" not in scenes.start_scene(book, scene_id)


def test_a_reused_pending_scene_reports_pending(book):
    prepare(book)
    assert prepare(book)["status"] == "pending"


def test_the_newest_waiting_scene_is_reused(book):
    older = accepted_scene(book, "c01-01", 1, status="pending")
    newer = accepted_scene(book, "c01-02", 2, status="ready")
    out = prepare(book)
    assert out["scene_id"] == newer and out["status"] == "ready"
    assert state_of(book, older)["status"] == "pending"


def test_scenes_of_another_book_are_not_reused(book):
    other = make_ranked_book(book, "other")
    assert other == book
    first = scenes.prepare_scene(book, "demo")
    second = scenes.prepare_scene(book, "other")
    assert first["scene_id"] != second["scene_id"]


# --- check-brief ---------------------------------------------------------------------------------------

def test_a_good_brief_makes_the_scene_ready(book):
    out = prepare(book)
    write_brief(book, SLUG, out["scene_id"], good_brief(out["scene_id"]))
    assert brief_check.check_brief(book, out["scene_id"]) == {"status": "ok"}
    assert state_of(book, out["scene_id"])["status"] == "ready"
    assert not storage.pending_brief_path(book).exists()
    assert storage.scene_brief_path(book, SLUG, out["scene_id"]).is_file()
    [record] = checks(book, "brief_result")
    assert record["status"] == "ok" and record["attempt"] == 1 and record["problems"] == []


def test_a_brief_basis_may_come_from_the_resume(book):
    storage.write_text_atomic(storage.resume_path(book), "Handled escalations from angry enterprise clients daily.")
    ranking.reset_ranking(book, SLUG)      # a new resume makes the ranking stale, so rank again
    write_ranking_reply(book, SLUG, 1, [group("c01-01"), group("c01-02"), group("c02-01")])
    ranking.check_ranking(book, SLUG, 1)
    out = prepare(book)
    write_brief(book, SLUG, out["scene_id"],
                good_brief(out["scene_id"], profile_basis="escalations from angry enterprise clients"))
    assert brief_check.check_brief(book, out["scene_id"]) == {"status": "ok"}


def test_a_brief_basis_from_a_missing_resume_is_rejected(book):
    out = prepare(book)
    write_brief(book, SLUG, out["scene_id"],
                good_brief(out["scene_id"], profile_basis="escalations from angry enterprise clients"))
    assert brief_check.check_brief(book, out["scene_id"])["status"] == "retry"


def test_a_missing_brief_is_an_invalid_attempt(book):
    out = prepare(book)
    result = brief_check.check_brief(book, out["scene_id"])
    assert result == {"status": "retry", "problems": ["brief file was not written"]}
    state = state_of(book, out["scene_id"])
    assert state["brief_attempts"] == 1 and state["status"] == "pending"
    assert pending(book)["scene_id"] == out["scene_id"]


def test_an_invalid_brief_is_moved_to_raw_and_counted(book):
    out = prepare(book)
    bad = good_brief(out["scene_id"], opening_line="")
    write_brief(book, SLUG, out["scene_id"], bad)
    result = brief_check.check_brief(book, out["scene_id"])
    assert result == {"status": "retry", "problems": ["opening_line is empty"]}
    assert not storage.scene_brief_path(book, SLUG, out["scene_id"]).exists()
    assert json.loads(storage.raw_brief_path(book, SLUG, out["scene_id"], 1).read_text()) == bad
    assert state_of(book, out["scene_id"])["brief_attempts"] == 1
    [record] = checks(book, "brief_result")
    assert record["status"] == "retry" and record["attempt"] == 1 and record["problems"] == result["problems"]


def test_a_brief_that_is_not_json_is_an_invalid_attempt(book):
    out = prepare(book)
    storage.scene_brief_path(book, SLUG, out["scene_id"]).write_text("Here is your brief: {}")
    result = brief_check.check_brief(book, out["scene_id"])
    assert result["status"] == "retry" and "not one clean JSON object" in result["problems"][0]


def test_every_problem_is_collected(book):
    out = prepare(book)
    bad = good_brief(out["scene_id"], opening_line="", profile_basis="never written by the user")
    del bad["holds_if"]
    write_brief(book, SLUG, out["scene_id"], bad)
    problems = brief_check.check_brief(book, out["scene_id"])["problems"]
    assert len(problems) >= 3


def test_retry_then_retry_then_failed_abandons_the_scene(book):
    out = prepare(book)
    scene_id = out["scene_id"]
    statuses = []
    for attempt in (1, 2, 3):
        write_brief(book, SLUG, scene_id, good_brief(scene_id, opening_line=""))
        statuses.append(brief_check.check_brief(book, scene_id)["status"])
    assert statuses == ["retry", "retry", "failed"]
    assert state_of(book, scene_id)["status"] == "abandoned"
    assert not storage.pending_brief_path(book).exists()
    assert all(storage.raw_brief_path(book, SLUG, scene_id, n).is_file() for n in (1, 2, 3))
    assert [r["attempt"] for r in checks(book, "brief_result")] == [1, 2, 3]


def test_a_missing_brief_three_times_fails(book):
    scene_id = prepare(book)["scene_id"]
    results = [brief_check.check_brief(book, scene_id) for _ in range(3)]
    assert [r["status"] for r in results] == ["retry", "retry", "failed"]


def test_after_a_failure_prepare_makes_a_new_scene(book):
    scene_id = prepare(book)["scene_id"]
    for _ in range(3):
        brief_check.check_brief(book, scene_id)
    assert prepare(book)["scene_id"] != scene_id


def test_a_good_brief_after_a_retry_is_accepted(book):
    scene_id = prepare(book)["scene_id"]
    brief_check.check_brief(book, scene_id)
    write_brief(book, SLUG, scene_id, good_brief(scene_id))
    assert brief_check.check_brief(book, scene_id) == {"status": "ok"}


def test_problems_never_contain_the_technique_name_or_the_quote(book):
    scene_id = prepare(book)["scene_id"]
    technique = "Mirroring"
    bad = good_brief(scene_id, scene=f"Try {technique} on her. {card_quote('c01-01')}",
                     holds_if="uses mirroring (echo)")
    write_brief(book, SLUG, scene_id, bad)
    result = brief_check.check_brief(book, scene_id)
    text = json.dumps(result).lower()
    assert result["problems"] == ["scene names the technique or copies the card's quote",
                                  "holds_if names the technique or copies the card's quote"]
    assert technique.lower() not in text and card_quote("c01-01").lower() not in text
    log = storage.checks_log_path(book, SLUG).read_text().lower()
    assert "mirroring" not in log.split('"brief_result"')[1]


def test_a_problem_message_that_would_echo_the_technique_is_withheld(book):
    scene_id = prepare(book)["scene_id"]
    bad = good_brief(scene_id)
    bad["Mirroring"] = "an extra key named after the technique"
    write_brief(book, SLUG, scene_id, bad)
    result = brief_check.check_brief(book, scene_id)
    assert result["problems"] == [config.BRIEF_WITHHELD_PROBLEM]


def test_check_brief_needs_a_pending_scene(book):
    scene_id = ready_scene(book)
    with pytest.raises(BookError, match="not waiting for a brief"):
        brief_check.check_brief(book, scene_id)


def test_check_brief_of_an_unknown_scene_is_an_error(book):
    with pytest.raises(BookError, match="No scene found"):
        brief_check.check_brief(book, "s20260101-000001-aaaa")


def test_check_brief_needs_a_valid_profile(book):
    scene_id = prepare(book)["scene_id"]
    storage.profile_path(book).unlink()
    with pytest.raises(BookError):
        brief_check.check_brief(book, scene_id)
    assert state_of(book, scene_id)["brief_attempts"] == 0


# --- start ---------------------------------------------------------------------------------------------

def test_start_writes_the_active_scene_and_a_transcript_with_the_opening_line(book):
    scene_id = ready_scene(book)
    result = scenes.start_scene(book, scene_id)
    assert json.loads(storage.active_scene_path(book).read_text()) == {
        "scene_id": scene_id, "slug": SLUG, "turn": 0, "status": "playing",
        "end_reason": None, "session_id": None}
    [line] = [json.loads(l) for l in storage.scene_transcript_path(book, SLUG, scene_id).read_text().splitlines()]
    assert (line["speaker"], line["turn"], line["text"]) == ("partner", 0, good_brief(scene_id)["opening_line"])
    assert state_of(book, scene_id)["status"] == "playing"
    assert "turn_limit" not in result


def test_start_works_with_an_older_brief_without_how_they_argue(book):
    # Briefs written before the field existed are not checked again when the scene starts.
    scene_id = ready_scene(book)
    path = storage.scene_brief_path(book, SLUG, scene_id)
    brief = json.loads(path.read_text())
    del brief["how_they_argue"]
    path.write_text(json.dumps(brief))
    result = scenes.start_scene(book, scene_id)
    assert "how_they_argue" not in result["brief"] and result["brief"]["leaves_if"] == brief["leaves_if"]


def test_start_prints_the_brief_without_profile_basis(book):
    scene_id = ready_scene(book)
    result = scenes.start_scene(book, scene_id)
    expected = good_brief(scene_id)
    del expected["profile_basis"]
    assert result == {"brief": expected} and "leaves_if" in result["brief"]
    assert PROFILE_QUOTE_WORK not in json.dumps(result)


@pytest.mark.parametrize("status", ["pending", "playing", "ended", "finished", "abandoned"])
def test_start_needs_a_ready_scene(book, status):
    scene_id = prepare(book)["scene_id"]
    state = state_of(book, scene_id)
    state["status"] = status
    scene_state.save_state(book, state)
    with pytest.raises(BookError, match=f"is {status}, not ready"):
        scenes.start_scene(book, scene_id)
    assert not storage.active_scene_path(book).exists()


def test_start_refuses_when_another_scene_is_active(book):
    scene_id = ready_scene(book)
    scene_state.write_active(book, "s20260101-000009-ffff", SLUG)
    with pytest.raises(BookError, match="already in progress"):
        scenes.start_scene(book, scene_id)
    assert state_of(book, scene_id)["status"] == "ready"
    assert not storage.scene_transcript_path(book, SLUG, scene_id).exists()


def test_a_started_scene_cannot_be_started_again(book):
    scene_id = ready_scene(book)
    scenes.start_scene(book, scene_id)
    with pytest.raises(BookError):
        scenes.start_scene(book, scene_id)


# --- status --------------------------------------------------------------------------------------------

def test_status_without_an_active_scene(book):
    assert scenes.scene_status(book) == {"active": None}


def test_status_shows_the_active_scene_file(book):
    scene_id = ready_scene(book)
    scenes.start_scene(book, scene_id)
    assert scenes.scene_status(book) == json.loads(storage.active_scene_path(book).read_text())


# --- start order -----------------------------------------------------------------------------------------

def test_start_writes_the_active_file_before_the_status_changes(book, monkeypatch):
    scene_id = ready_scene(book)
    seen = {}
    real_transition = scene_state.transition

    def spy(data_dir, state, new_status):
        seen["active_exists"] = storage.active_scene_path(data_dir).is_file()
        real_transition(data_dir, state, new_status)

    monkeypatch.setattr(scene_state, "transition", spy)
    scenes.start_scene(book, scene_id)
    assert seen == {"active_exists": True}


def test_a_failure_while_writing_the_active_file_leaves_the_scene_ready(book, monkeypatch):
    scene_id = ready_scene(book)

    def explode(*args):
        raise OSError("disk full")

    monkeypatch.setattr(scene_state, "write_active", explode)
    with pytest.raises(OSError):
        scenes.start_scene(book, scene_id)
    assert state_of(book, scene_id)["status"] == "ready"
    assert not storage.active_scene_path(book).exists()


# --- abandon ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize("stage", ["pending", "ready", "playing", "ended"])
def test_abandon_works_from_every_unfinished_status_and_clears_the_files(book, stage):
    scene_id = prepare(book)["scene_id"]
    if stage != "pending":
        write_brief(book, SLUG, scene_id, good_brief(scene_id))
        brief_check.check_brief(book, scene_id)
    if stage in ("playing", "ended"):
        scenes.start_scene(book, scene_id)
    if stage == "ended":
        scene_state.transition(book, state_of(book, scene_id), "ended")
    assert scenes.abandon_scene(book, scene_id) == {"scene_id": scene_id, "status": "abandoned"}
    assert state_of(book, scene_id)["status"] == "abandoned"
    assert not storage.active_scene_path(book).exists()
    assert not storage.pending_brief_path(book).exists()
    last = checks(book, "scene_status")[-1]
    assert (last["scene_id"], last["to"]) == (scene_id, "abandoned") and last["from"] == stage


@pytest.mark.parametrize("status", ["finished", "abandoned"])
def test_abandon_refuses_a_finished_or_abandoned_scene(book, status):
    scene_id = prepare(book)["scene_id"]
    state = state_of(book, scene_id)
    state["status"] = status
    scene_state.save_state(book, state)
    with pytest.raises(BookError, match="cannot become"):
        scenes.abandon_scene(book, scene_id)


def test_abandon_leaves_files_that_name_another_scene(book):
    scene_id = prepare(book)["scene_id"]
    other = "s20260101-000009-ffff"
    scene_state.write_active(book, other, SLUG)
    scenes.abandon_scene(book, scene_id)
    assert scene_state.read_active(book)["scene_id"] == other
    assert not storage.pending_brief_path(book).exists()


def test_abandon_recovers_a_stuck_start(book):
    scene_id = ready_scene(book)
    scene_state.write_active(book, scene_id, SLUG)          # a start that stopped after the active file
    assert state_of(book, scene_id)["status"] == "ready"
    scenes.abandon_scene(book, scene_id)
    assert not storage.active_scene_path(book).exists()
    assert prepare(book)["status"] == "pending"


def test_abandon_of_an_unknown_scene_is_an_error(book):
    with pytest.raises(BookError, match="No scene found"):
        scenes.abandon_scene(book, "s20260101-000001-aaaa")


# --- reuse only for cards that are still in the ranking ----------------------------------------------------

def set_ranking_primaries(data_dir, ids):
    """Keep only the groups whose primary is in ids, in that order (a changed ranking)."""
    saved = json.loads(storage.ranking_path(data_dir, SLUG).read_text())
    by_primary = {g["primary"]: g for g in saved["groups"]}
    saved["groups"] = [by_primary[card_id] for card_id in ids]
    storage.write_json_atomic(storage.ranking_path(data_dir, SLUG), saved)


@pytest.mark.parametrize("stage", ["pending", "ready"])
def test_a_waiting_scene_whose_card_left_the_ranking_is_abandoned_and_a_new_one_made(book, stage):
    old = ready_scene(book) if stage == "ready" else prepare(book)["scene_id"]
    assert state_of(book, old)["card_id"] == "c01-01"
    set_ranking_primaries(book, ["c01-02", "c02-01"])
    out = prepare(book)
    assert out["scene_id"] != old and out["status"] == "pending"
    assert state_of(book, old)["status"] == "abandoned"
    assert state_of(book, out["scene_id"])["card_id"] == "c01-02"
    assert pending(book)["scene_id"] == out["scene_id"]
    last = [r for r in checks(book, "scene_status") if r["scene_id"] == old][-1]
    assert (last["from"], last["to"]) == (stage, "abandoned")


def test_a_waiting_scene_whose_card_is_still_in_the_ranking_is_reused(book):
    first = prepare(book)
    set_ranking_primaries(book, ["c01-02", "c01-01"])
    assert prepare(book) == first


def test_every_waiting_scene_of_a_dropped_card_is_abandoned(book):
    older = accepted_scene(book, "c01-01", 1, status="pending")
    newer = accepted_scene(book, "c01-02", 2, status="ready")
    set_ranking_primaries(book, ["c02-01"])
    out = prepare(book)
    assert state_of(book, older)["status"] == "abandoned" and state_of(book, newer)["status"] == "abandoned"
    assert state_of(book, out["scene_id"])["card_id"] == "c02-01"


def test_with_an_empty_ranking_nothing_is_abandoned(book):
    first = prepare(book)["scene_id"]
    set_ranking_primaries(book, [])
    with pytest.raises(BookError, match="no techniques"):
        prepare(book)
    assert state_of(book, first)["status"] == "pending"


def test_the_status_changes_of_prepare_and_check_brief_are_logged(book):
    scene_id = ready_scene(book)
    [record] = [r for r in checks(book, "scene_status") if r["scene_id"] == scene_id]
    assert (record["from"], record["to"]) == ("pending", "ready")


def test_a_kept_rejected_brief_is_never_overwritten(book):
    scene_id = prepare(book)["scene_id"]
    kept = storage.raw_brief_path(book, SLUG, scene_id, 1)
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_text("kept")
    write_brief(book, SLUG, scene_id, good_brief(scene_id, opening_line=""))
    with pytest.raises(BookError, match="will not be overwritten"):
        brief_check.check_brief(book, scene_id)
    assert kept.read_text() == "kept"
    assert state_of(book, scene_id)["brief_attempts"] == 0


def test_abandon_with_a_damaged_pending_file_still_completes(book):
    scene_id = prepare(book)["scene_id"]
    storage.pending_brief_path(book).write_text("{broken")
    assert scenes.abandon_scene(book, scene_id)["status"] == "abandoned"
    assert state_of(book, scene_id)["status"] == "abandoned"
    assert not storage.pending_brief_path(book).exists()
    assert len(list((book / "superseded").glob("*pending_brief.json"))) == 1


def test_an_accepted_brief_with_a_damaged_pending_file_still_makes_the_scene_ready(book):
    scene_id = prepare(book)["scene_id"]
    write_brief(book, SLUG, scene_id, good_brief(scene_id))
    storage.pending_brief_path(book).write_text('{"scene_id": 5}')
    assert brief_check.check_brief(book, scene_id) == {"status": "ok"}
    assert state_of(book, scene_id)["status"] == "ready"
    assert not storage.pending_brief_path(book).exists()


# --- prepare with a focus ----------------------------------------------------------------------------------

FOCUS_TEXT = "someone pushes back hard or gives me an ultimatum and I fold"


def make_focus(data_dir, card_ids, text=FOCUS_TEXT, attempt=1):
    """Write focus.json for these cards, as the focus check does.

    The check itself is refused while a scene waits for its brief (pending_brief.json exists), so the
    file is written directly. tests/test_focus.py covers the check.
    """
    storage.write_json_atomic(storage.focus_path(data_dir, SLUG), {
        "schema_version": 1, "focus": text, "card_ids": list(card_ids)})


def prepare_focused(data_dir):
    return scenes.prepare_scene(data_dir, SLUG, focused=True)


def test_a_focused_prepare_picks_among_the_focus_cards_and_stores_the_text_in_the_key(book):
    make_focus(book, ["c01-02", "c02-01"])
    out = prepare_focused(book)
    assert state_of(book, out["scene_id"])["card_id"] == "c01-02"       # c01-01 is better ranked but not in the focus
    assert key_of(book, out["scene_id"])["focus"] == FOCUS_TEXT
    assert key_of(book, out["scene_id"])["card"]["id"] == "c01-02"


def test_a_focused_prepare_prints_only_ids_paths_and_status(book):
    make_focus(book, ["c01-02"])
    out = prepare_focused(book)
    assert set(out) == {"scene_id", "key_path", "brief_path", "status", "difficulty"} and out["status"] == "pending"
    printed = json.dumps(out)
    assert FOCUS_TEXT not in printed and "c01-02" not in printed.replace(out["scene_id"], "")
    for technique in TECHNIQUES.values():
        assert technique not in printed


def test_a_focused_prepare_without_a_focus_file_is_an_error(book):
    with pytest.raises(BookError, match="^There is no focus to practise. Ask for it again.$"):
        prepare_focused(book)
    assert scene_state.list_states(book, SLUG) == []


def test_a_focus_file_with_a_card_that_left_the_ranking_is_an_error(book):
    make_focus(book, ["c01-02", "c02-01"])
    set_ranking_primaries(book, ["c01-01", "c01-02"])       # c02-01 dropped out (the profile hash still matches)
    with pytest.raises(BookError, match="does not fit the ranking any more"):
        prepare_focused(book)
    assert scene_state.list_states(book, SLUG) == []


def test_a_damaged_focus_file_is_an_error(book):
    storage.write_json_atomic(storage.focus_path(book, SLUG), {"focus": FOCUS_TEXT})
    with pytest.raises(BookError, match="damaged"):
        prepare_focused(book)


def test_the_focus_file_is_moved_to_superseded_once_the_scene_is_made(book):
    make_focus(book, ["c01-02"])
    out = prepare_focused(book)
    assert not storage.focus_path(book, SLUG).exists()
    [old] = (storage.book_dir(book, SLUG) / "superseded").glob("*focus.json")
    assert json.loads(old.read_text())["focus"] == FOCUS_TEXT
    record = [r for r in checks(book, "file_superseded") if r.get("scene_id") == out["scene_id"]][-1]
    assert record["reason"] == "the focus was used for the scene"


def test_a_second_focused_prepare_needs_a_new_focus(book):
    make_focus(book, ["c01-02"])
    prepare_focused(book)
    with pytest.raises(BookError, match="no focus to practise"):
        prepare_focused(book)


def test_the_prepared_record_says_whether_the_scene_was_focused(book):
    make_focus(book, ["c01-02"])
    prepare_focused(book)
    assert checks(book, "scene_prepared")[-1]["focused"] is True
    scene_state.transition(book, state_of(book, scene_state.list_states(book, SLUG)[-1]["scene_id"]), "abandoned")
    prepare(book)
    assert checks(book, "scene_prepared")[-1]["focused"] is False


def test_a_prepare_without_the_flag_ignores_and_supersedes_a_leftover_focus(book):
    make_focus(book, ["c02-01"])
    out = prepare(book)
    assert state_of(book, out["scene_id"])["card_id"] == "c01-01"       # the top card, not the focus card
    assert key_of(book, out["scene_id"])["focus"] is None
    assert not storage.focus_path(book, SLUG).exists()
    record = [r for r in checks(book, "file_superseded") if r.get("scene_id") == out["scene_id"]][-1]
    assert record["reason"] == "the focus was not asked for"


def test_a_prepare_that_fails_leaves_the_focus_file_alone(book):
    make_focus(book, ["c01-02"])
    scene_state.write_active(book, "s20260101-000001-aaaa", SLUG)
    with pytest.raises(BookError, match="already in progress"):
        prepare_focused(book)
    assert storage.focus_path(book, SLUG).exists()


def test_the_focused_pick_follows_the_scheduler_rules_inside_the_focus_cards(book):
    # c01-01 and c01-02 are in the focus. c01-02 was graded, c01-01 was not: the ungraded card comes first.
    grade_cards(book, ("c01-02", 3))
    make_focus(book, ["c01-01", "c01-02"])
    assert state_of(book, prepare_focused(book)["scene_id"])["card_id"] == "c01-01"


def test_the_card_of_the_previous_scene_is_skipped_inside_a_focus(book):
    accepted_scene(book, "c01-01", 1, status="finished")
    make_focus(book, ["c01-01", "c01-02"])
    assert state_of(book, prepare_focused(book)["scene_id"])["card_id"] == "c01-02"


def test_a_focus_with_one_card_uses_it_even_if_it_was_the_last(book):
    accepted_scene(book, "c01-01", 1, status="finished")
    make_focus(book, ["c01-01"])
    assert state_of(book, prepare_focused(book)["scene_id"])["card_id"] == "c01-01"


# --- reuse of a waiting scene depends on the focus ---------------------------------------------------------

@pytest.mark.parametrize("stage", ["pending", "ready"])
def test_a_waiting_scene_without_a_focus_is_abandoned_by_a_focused_prepare(book, stage):
    old = ready_scene(book) if stage == "ready" else prepare(book)["scene_id"]
    make_focus(book, ["c01-01"])                  # the same card as the waiting scene, but a focus is asked for
    out = prepare_focused(book)
    assert out["scene_id"] != old and out["status"] == "pending"
    assert state_of(book, old)["status"] == "abandoned"
    assert key_of(book, out["scene_id"])["focus"] == FOCUS_TEXT


@pytest.mark.parametrize("stage", ["pending", "ready"])
def test_a_waiting_focused_scene_is_abandoned_by_a_prepare_without_a_focus(book, stage):
    make_focus(book, ["c01-01"])
    first = prepare_focused(book)["scene_id"]
    if stage == "ready":
        write_brief(book, SLUG, first, good_brief(first))
        assert brief_check.check_brief(book, first) == {"status": "ok"}
    out = prepare(book)
    assert out["scene_id"] != first and state_of(book, first)["status"] == "abandoned"
    assert key_of(book, out["scene_id"])["focus"] is None


def test_a_waiting_scene_with_a_different_focus_text_is_abandoned(book):
    make_focus(book, ["c01-01"], text="first situation")
    first = prepare_focused(book)["scene_id"]
    make_focus(book, ["c01-01"], text="second situation", attempt=2)
    out = prepare_focused(book)
    assert out["scene_id"] != first and state_of(book, first)["status"] == "abandoned"
    assert key_of(book, out["scene_id"])["focus"] == "second situation"


def test_a_waiting_scene_with_the_same_focus_text_is_reused(book):
    make_focus(book, ["c01-01"])
    first = prepare_focused(book)
    make_focus(book, ["c01-01"], attempt=2)
    assert prepare_focused(book) == first
    assert len(scene_state.list_states(book, SLUG)) == 1
    assert not storage.focus_path(book, SLUG).exists()          # the focus is used up also when the scene is reused


def test_a_ready_scene_with_the_same_focus_is_reused_unchanged(book):
    make_focus(book, ["c01-01"])
    first = prepare_focused(book)["scene_id"]
    write_brief(book, SLUG, first, good_brief(first))
    assert brief_check.check_brief(book, first) == {"status": "ok"}
    make_focus(book, ["c01-01"], attempt=2)
    out = prepare_focused(book)
    assert out["scene_id"] == first and out["status"] == "ready"
    assert state_of(book, first)["status"] == "ready"


def test_a_waiting_scene_whose_card_is_not_among_the_focus_cards_is_abandoned(book):
    make_focus(book, ["c01-01"])
    first = prepare_focused(book)["scene_id"]
    make_focus(book, ["c01-02"], attempt=2)         # the same text, other cards
    out = prepare_focused(book)
    assert out["scene_id"] != first and state_of(book, first)["status"] == "abandoned"
    assert state_of(book, out["scene_id"])["card_id"] == "c01-02"


def test_a_waiting_unfocused_scene_is_reused_by_a_prepare_without_the_flag(book):
    first = prepare(book)
    assert prepare(book) == first


def test_a_waiting_scene_with_an_old_key_without_a_focus_field_counts_as_unfocused(book):
    first = prepare(book)["scene_id"]
    path = storage.scene_key_path(book, SLUG, first)
    old = json.loads(path.read_text())
    del old["focus"]
    storage.write_json_atomic(path, old)
    assert prepare(book)["scene_id"] == first
    make_focus(book, ["c01-01"])
    assert prepare_focused(book)["scene_id"] != first
    assert state_of(book, first)["status"] == "abandoned"


def test_the_old_key_without_a_focus_field_is_not_changed_by_reuse(book):
    first = prepare(book)["scene_id"]
    path = storage.scene_key_path(book, SLUG, first)
    old = json.loads(path.read_text())
    del old["focus"]
    storage.write_json_atomic(path, old)
    before = path.read_text()
    prepare(book)
    assert path.read_text() == before


# --- difficulty ----------------------------------------------------------------------------------------------

def test_a_card_without_grades_gets_the_start_level(book):
    out = prepare(book)
    assert out["difficulty"] == "easy" and state_of(book, out["scene_id"])["difficulty"] == "easy"


def test_prepare_prints_a_level_name_and_never_the_card(book):
    out = prepare(book)
    assert out["difficulty"] in config.DIFFICULTY_LEVELS
    assert "c01-01" not in json.dumps(out).replace(out["scene_id"], "")


def test_the_level_follows_the_grades_of_the_chosen_card(book):
    # c01-01 was scored 3 twice (it would be "hard"), but c01-02 was practised longest ago, so it is
    # chosen, and its level comes from its own score of 2: "easy".
    grade_cards(book, ("c01-02", 2), ("c02-01", 2), ("c01-01", 3), ("c01-01", 3))
    out = prepare(book)
    assert state_of(book, out["scene_id"])["card_id"] == "c01-02" and out["difficulty"] == "easy"


def test_a_card_that_scored_three_is_prepared_one_level_up(book):
    grade_cards(book, ("c01-01", 3), ("c01-02", 2), ("c02-01", 2), ("c01-02", 2))   # c01-01 is the longest ago
    out = prepare(book)
    assert state_of(book, out["scene_id"])["card_id"] == "c01-01" and out["difficulty"] == "firm"


def test_a_weak_card_that_is_due_stays_at_the_lowest_level(book):
    grade_cards(book, ("c01-02", 0), ("c01-01", 3), ("c02-01", 3))
    out = prepare(book)
    assert state_of(book, out["scene_id"])["card_id"] == "c01-02" and out["difficulty"] == "easy"


def test_a_card_that_scored_three_then_one_comes_back_a_level_down(book):
    grade_cards(book, ("c01-01", 3), ("c01-01", 3), ("c01-01", 1), ("c01-02", 2), ("c02-01", 2))
    out = prepare(book)
    assert state_of(book, out["scene_id"])["card_id"] == "c01-01" and out["difficulty"] == "firm"


def test_an_overrule_or_an_undo_changes_the_level_of_the_next_scene(book):
    grade_cards(book, ("c01-01", 3), ("c01-02", 2), ("c02-01", 2), ("c01-02", 2))
    history.append_record(book, SLUG, "undo", {"scene_id": "s20260101-000000-aaaa"})
    assert prepare(book)["difficulty"] == "easy"       # c01-01's only grade was undone


def test_the_level_is_in_the_state_file_and_the_log_but_not_in_the_key(book):
    grade_cards(book, ("c01-01", 3), ("c01-02", 2), ("c02-01", 2), ("c01-02", 2))
    out = prepare(book)
    key = key_of(book, out["scene_id"])
    assert "difficulty" not in key and "difficulty" not in json.dumps(key)
    assert set(key) == set(config.SCENE_KEY_KEYS)
    assert checks(book, "scene_prepared")[-1]["difficulty"] == "firm"
    assert json.loads(storage.scene_state_path(book, SLUG, out["scene_id"]).read_text())["difficulty"] == "firm"


def test_a_reused_ready_scene_keeps_its_level_when_the_grades_change(book):
    scene_id = ready_scene(book)
    assert state_of(book, scene_id)["difficulty"] == "easy"
    grade_cards(book, ("c01-01", 3))
    out = prepare(book)
    assert out["scene_id"] == scene_id and out["status"] == "ready" and out["difficulty"] == "easy"


def test_a_reused_pending_scene_keeps_its_level_when_the_grades_change(book):
    first = prepare(book)
    grade_cards(book, ("c01-01", 3), ("c01-01", 3))
    again = prepare(book)
    assert again["scene_id"] == first["scene_id"] and again["difficulty"] == "easy"


def test_a_scene_with_an_old_state_file_without_the_level_is_reused_and_prints_null(book):
    out = prepare(book)
    path = storage.scene_state_path(book, SLUG, out["scene_id"])
    state = json.loads(path.read_text())
    del state["difficulty"]
    path.write_text(json.dumps(state))
    again = prepare(book)
    assert again["scene_id"] == out["scene_id"] and again["difficulty"] is None


def test_a_focused_prepare_also_gets_a_level(book):
    make_focus(book, ["c01-02"])
    grade_cards(book, ("c01-02", 3))
    assert prepare_focused(book)["difficulty"] == "firm"
