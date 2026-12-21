import json

import pytest

from scenework import config, grading, history, scene_state, scenes, storage, transcript
from scenework.errors import BookError
from tests.book_factory import make_ranked_book, write_raw
from tests.scene_factory import card_id_of, judge_reply, start_playing_scene

SLUG = "demo"
USER_LINE = "It sounds like you are under a lot of pressure from your client."
PARTNER_LINE = "Honestly the client is furious about the delay."


@pytest.fixture
def finished(data_dir):
    """A finished scene with a transcript of one partner line, one user line and one partner line."""
    make_ranked_book(data_dir, SLUG)
    scene = start_playing_scene(data_dir, SLUG)
    transcript.append_line(data_dir, SLUG, scene, "partner", 0, "I need a straight answer.")
    transcript.append_line(data_dir, SLUG, scene, "user", 1, USER_LINE)
    transcript.append_line(data_dir, SLUG, scene, "partner", 1, PARTNER_LINE)
    scenes.end_scene(data_dir, scene_state.read_active(data_dir), "deal")
    scenes.finish_scene(data_dir, scene)
    return scene


def card_id(data_dir, scene):
    return card_id_of(data_dir, scene, SLUG)


def reply(data_dir, scene, attempt=1, **overrides):
    """Write the judge's reply for the scene's cards. Overrides of the fields of one grade (card_id, score,
    summary, evidence, alternative_technique) are set on every grade; the others go to the reply."""
    grade = judge_reply(data_dir, scene, SLUG, partner_fair=False, partner_notes="Gave in too soon.")
    for item in grade["grades"]:
        item["evidence"] = [{"user_line": "under a lot of pressure from your client", "comment": "A label."}]
        item.update({field: overrides[field] for field in config.GRADE_ITEM_KEYS if field in overrides})
    grade.update({field: value for field, value in overrides.items() if field not in config.GRADE_ITEM_KEYS})
    return write_raw(storage.raw_grade_path(data_dir, SLUG, scene, attempt), grade)


def checks(data_dir, name):
    path = storage.checks_log_path(data_dir, SLUG)
    return [r for r in map(json.loads, path.read_text().splitlines()) if r["check"] == name]


# --- a good grade ----------------------------------------------------------------------------------------

def test_a_good_grade_is_saved_recorded_and_shown(data_dir, finished):
    reply(data_dir, finished)
    result = grading.grade_scene(data_dir, finished, 1)
    technique = json.loads(storage.scene_key_path(data_dir, SLUG, finished).read_text())["cards"][0]["technique"]
    assert result == {"status": "ok",
                      "grades": [{"card_id": "c01-01", "technique": technique, "score": 2,
                                  "summary": "Used a label once.",
                                  "evidence": [{"user_line": "under a lot of pressure from your client",
                                                "comment": "A label."}],
                                  "alternative_technique": None}],
                      "partner_in_character": True, "partner_fair": False, "partner_notes": "Gave in too soon."}
    saved = json.loads(storage.scene_grade_path(data_dir, SLUG, finished).read_text())
    assert saved["grades"][0]["score"] == 2 and saved["scene_id"] == finished and "graded_at" in saved
    [entry] = history.effective_grades(data_dir, SLUG)
    state = scene_state.load_state(data_dir, SLUG, finished)
    assert (entry["scene_id"], entry["score"], entry["setting"]) == (finished, 2, state["setting"])
    assert entry["card_id"] == card_id(data_dir, finished)


def test_the_quote_checks_and_the_result_are_logged(data_dir, finished):
    reply(data_dir, finished)
    grading.grade_scene(data_dir, finished, 1)
    [quote] = checks(data_dir, "grade_quote")
    assert quote["passed"] is True and quote["user_line"].startswith("under a lot") and quote["attempt"] == 1
    [result] = checks(data_dir, "grade_result")
    assert result["status"] == "ok" and result["scores"] == [2] and result["problems"] == []


def test_a_score_of_zero_without_evidence_is_accepted(data_dir, finished):
    reply(data_dir, finished, score=0, evidence=[])
    assert grading.grade_scene(data_dir, finished, 1)["grades"][0]["score"] == 0


def test_an_alternative_technique_is_passed_on(data_dir, finished):
    reply(data_dir, finished, alternative_technique="Active listening")
    assert grading.grade_scene(data_dir, finished, 1)["grades"][0]["alternative_technique"] == "Active listening"


# --- a bad grade -----------------------------------------------------------------------------------------

def test_a_quote_found_only_in_a_partner_line_is_rejected(data_dir, finished):
    reply(data_dir, finished, evidence=[{"user_line": "the client is furious about the delay", "comment": "c"}])
    result = grading.grade_scene(data_dir, finished, 1)
    assert result["status"] == "retry" and "not found in any line the user said" in result["problems"][0]
    assert not storage.scene_grade_path(data_dir, SLUG, finished).exists()
    assert history.read_records(data_dir, SLUG) == []
    assert checks(data_dir, "grade_quote")[0]["passed"] is False


def test_every_problem_is_returned_together(data_dir, finished):
    reply(data_dir, finished, score=7, summary="", partner_fair="no",
          evidence=[{"user_line": "invented", "comment": "c"}])
    problems = grading.grade_scene(data_dir, finished, 1)["problems"]
    assert len(problems) == 4


def test_retry_twice_then_failed_logs_the_scene_as_ungraded(data_dir, finished):
    outcomes = []
    for attempt in (1, 2, 3):
        reply(data_dir, finished, attempt, score=9)
        outcomes.append(grading.grade_scene(data_dir, finished, attempt)["status"])
    assert outcomes == ["retry", "retry", "failed"]
    [record] = history.read_records(data_dir, SLUG)
    assert record["type"] == "ungraded" and record["scene_id"] == finished
    assert history.effective_grades(data_dir, SLUG) == []
    assert [r["status"] for r in checks(data_dir, "grade_result")] == ["retry", "retry", "failed"]


def test_a_missing_reply_file_is_a_problem_not_a_crash(data_dir, finished):
    result = grading.grade_scene(data_dir, finished, 1)
    assert result["status"] == "retry" and "File not found" in result["problems"][0]


def test_a_reply_that_is_not_clean_json_is_rejected(data_dir, finished):
    write_raw(storage.raw_grade_path(data_dir, SLUG, finished, 1), "Here is the grade:\n{}")
    assert grading.grade_scene(data_dir, finished, 1)["status"] == "retry"


def test_a_reply_for_another_card_is_rejected(data_dir, finished):
    reply(data_dir, finished, card_id="c99-99")
    assert grading.grade_scene(data_dir, finished, 1)["problems"] == [
        f"grade 1 card_id must be {card_id(data_dir, finished)}"]


@pytest.mark.parametrize("attempt", [0, 4, -1])
def test_the_attempt_must_be_one_to_three(data_dir, finished, attempt):
    with pytest.raises(BookError, match="attempt number must be from 1 to 3"):
        grading.grade_scene(data_dir, finished, attempt)


def test_a_scene_that_is_not_finished_is_refused(data_dir):
    make_ranked_book(data_dir, SLUG)
    scene = start_playing_scene(data_dir, SLUG)
    # While it is in play the command is refused for that reason first.
    with pytest.raises(BookError, match="Not available during a practice scene"):
        grading.grade_scene(data_dir, scene, 1)


def test_an_unfinished_scene_is_refused_when_no_scene_is_in_play(data_dir):
    make_ranked_book(data_dir, SLUG)
    scene = start_playing_scene(data_dir, SLUG)
    scenes.abandon_scene(data_dir, scene)
    with pytest.raises(BookError, match="abandoned, not finished"):
        grading.grade_scene(data_dir, scene, 1)


def test_a_scene_is_graded_only_once(data_dir, finished):
    reply(data_dir, finished)
    grading.grade_scene(data_dir, finished, 1)
    with pytest.raises(BookError, match="already graded"):
        grading.grade_scene(data_dir, finished, 1)
    assert len(history.read_records(data_dir, SLUG)) == 1


def test_an_ungraded_scene_is_not_graded_again(data_dir, finished):
    for attempt in (1, 2, 3):
        grading.grade_scene(data_dir, finished, attempt)
    reply(data_dir, finished, 1)
    with pytest.raises(BookError, match="already graded"):
        grading.grade_scene(data_dir, finished, 1)


def test_an_unknown_scene_is_an_error(data_dir):
    make_ranked_book(data_dir, SLUG)
    with pytest.raises(BookError, match="No scene found"):
        grading.grade_scene(data_dir, "s20260101-000009-ffff", 1)


def test_a_damaged_transcript_stops_the_grading(data_dir, finished):
    storage.scene_transcript_path(data_dir, SLUG, finished).write_text("oops\n")
    reply(data_dir, finished)
    with pytest.raises(BookError, match="transcript is damaged"):
        grading.grade_scene(data_dir, finished, 1)


# --- not during a scene ----------------------------------------------------------------------------------

def test_every_command_refuses_while_a_scene_is_in_play(data_dir, finished):
    reply(data_dir, finished)
    grading.grade_scene(data_dir, finished, 1)
    start_playing_scene(data_dir, SLUG)
    for call in (lambda: grading.grade_scene(data_dir, finished, 1),
                 lambda: grading.overrule_grade(data_dir, finished, 3),
                 lambda: grading.undo_grade(data_dir, finished),
                 lambda: grading.practice_summary(data_dir, SLUG)):
        with pytest.raises(BookError, match=config.NOT_DURING_SCENE_MESSAGE):
            call()


# --- overrule and undo -----------------------------------------------------------------------------------

def test_overrule_changes_the_effective_score_and_keeps_the_grade_file(data_dir, finished):
    reply(data_dir, finished, score=1)
    grading.grade_scene(data_dir, finished, 1)
    assert grading.overrule_grade(data_dir, finished, 3) == {
        "status": "overruled", "scene_id": finished, "card_id": "c01-01", "score": 3}
    assert [g["score"] for g in history.effective_grades(data_dir, SLUG)] == [3]
    assert json.loads(storage.scene_grade_path(data_dir, SLUG, finished).read_text())["grades"][0]["score"] == 1
    grading.overrule_grade(data_dir, finished, 0)
    assert [g["score"] for g in history.effective_grades(data_dir, SLUG)] == [0]


@pytest.mark.parametrize("score", [-1, 4])
def test_overrule_rejects_a_score_out_of_range(data_dir, finished, score):
    reply(data_dir, finished)
    grading.grade_scene(data_dir, finished, 1)
    with pytest.raises(BookError, match="whole number from 0 to 3"):
        grading.overrule_grade(data_dir, finished, score)
    assert len(history.read_records(data_dir, SLUG)) == 1


def test_overrule_of_an_ungraded_scene_gives_it_a_score(data_dir, finished):
    for attempt in (1, 2, 3):
        grading.grade_scene(data_dir, finished, attempt)
    grading.overrule_grade(data_dir, finished, 2)
    assert [g["score"] for g in history.effective_grades(data_dir, SLUG)] == [2]


def test_undo_removes_the_grade_from_what_counts_and_keeps_the_files(data_dir, finished):
    reply(data_dir, finished)
    grading.grade_scene(data_dir, finished, 1)
    assert grading.undo_grade(data_dir, finished) == {"status": "undone", "scene_id": finished}
    assert history.effective_grades(data_dir, SLUG) == [] and history.practised_scenes(data_dir, SLUG) == []
    assert storage.scene_grade_path(data_dir, SLUG, finished).exists()
    assert [r["type"] for r in history.read_records(data_dir, SLUG)] == ["grade", "undo"]


def test_overrule_and_undo_need_a_grade(data_dir, finished):
    with pytest.raises(BookError, match="has no grade"):
        grading.overrule_grade(data_dir, finished, 2)
    with pytest.raises(BookError, match="has no grade"):
        grading.undo_grade(data_dir, finished)


def test_overrule_or_second_undo_after_an_undo_is_refused(data_dir, finished):
    reply(data_dir, finished)
    grading.grade_scene(data_dir, finished, 1)
    grading.undo_grade(data_dir, finished)
    with pytest.raises(BookError, match="has no grade"):
        grading.overrule_grade(data_dir, finished, 2)
    with pytest.raises(BookError, match="has no grade"):
        grading.undo_grade(data_dir, finished)


def test_overrule_of_an_unknown_scene_is_an_error(data_dir, finished):
    with pytest.raises(BookError, match="No scene found"):
        grading.overrule_grade(data_dir, "s20260101-000009-ffff", 1)


# --- summary ---------------------------------------------------------------------------------------------

def test_summary_lists_every_card_of_the_practice_order_with_its_numbers(data_dir):
    make_ranked_book(data_dir, SLUG)
    for number, (card, score) in enumerate([("c01-01", 1), ("c01-01", 3), ("c01-01", 2), ("c01-01", 3),
                                            ("c02-01", 0)], start=1):
        history.append_record(data_dir, SLUG, "grade", {"scene_id": f"s20260101-00000{number}-aaaa",
                                                        "card_id": card, "setting": "work", "score": score})
    history.append_record(data_dir, SLUG, "overrule", {"scene_id": "s20260101-000005-aaaa", "card_id": "c02-01",
                                                       "score": 2})
    summary = grading.practice_summary(data_dir, SLUG)
    assert summary["book"] == SLUG
    assert summary["cards"] == [
        {"card_id": "c01-01", "technique": "Mirroring (echo)", "times_practised": 4, "last_score": 3,
         "mean_recent": 2.67},
        {"card_id": "c01-02", "technique": "Labeling emotions", "times_practised": 0, "last_score": None,
         "mean_recent": None},
        {"card_id": "c02-01", "technique": "Calibrated questions", "times_practised": 1, "last_score": 2,
         "mean_recent": 2}]


def test_summary_includes_a_card_with_relevance_zero_and_leaves_out_duplicates(data_dir):
    from scenework import ranking
    from tests.book_factory import group, write_ranking_reply
    make_ranked_book(data_dir, SLUG)
    ranking.reset_ranking(data_dir, SLUG)
    write_ranking_reply(data_dir, SLUG, 1, [group("c01-01", ["c02-01"], centrality=5, relevance=5),
                                            group("c01-02", centrality=0, relevance=0, quote="")])
    ranking.check_ranking(data_dir, SLUG, 1)
    assert [c["card_id"] for c in grading.practice_summary(data_dir, SLUG)["cards"]] == ["c01-01", "c01-02"]


def test_summary_ignores_undone_and_ungraded_scenes(data_dir):
    make_ranked_book(data_dir, SLUG)
    history.append_record(data_dir, SLUG, "grade", {"scene_id": "s20260101-000001-aaaa", "card_id": "c01-01",
                                                    "setting": "work", "score": 3})
    history.append_record(data_dir, SLUG, "undo", {"scene_id": "s20260101-000001-aaaa"})
    history.append_record(data_dir, SLUG, "ungraded", {"scene_id": "s20260101-000002-aaaa", "card_id": "c01-01",
                                                       "setting": "work"})
    assert grading.practice_summary(data_dir, SLUG)["cards"][0]["times_practised"] == 0


def test_summary_needs_a_ranking_and_a_book(data_dir):
    with pytest.raises(BookError, match="No split book"):
        grading.practice_summary(data_dir, SLUG)
    make_ranked_book(data_dir, SLUG)
    storage.ranking_path(data_dir, SLUG).unlink()
    with pytest.raises(BookError, match="ranking for this book is missing"):
        grading.practice_summary(data_dir, SLUG)


# --- ids that are not text, and the order of writing --------------------------------------------------------

@pytest.mark.parametrize("field,message", [("scene_id", "scene_id must be"), ("card_id", "grade 1 card_id must be")])
@pytest.mark.parametrize("value", [5, None, ["x"]])
def test_an_id_that_is_not_text_is_a_retry_and_leaves_no_file_and_no_history(data_dir, finished, field, message, value):
    reply(data_dir, finished, **{field: value})
    result = grading.grade_scene(data_dir, finished, 1)
    assert result["status"] == "retry" and result["problems"][0].startswith(message)
    assert not storage.scene_grade_path(data_dir, SLUG, finished).exists()
    assert history.read_records(data_dir, SLUG) == []


def test_a_refused_history_record_leaves_no_grade_file_so_the_scene_can_be_graded_again(data_dir, finished, monkeypatch):
    reply(data_dir, finished)
    real = history.append_records

    def refuse(*args, **kwargs):
        raise BookError("The history is damaged.")
    monkeypatch.setattr(history, "append_records", refuse)
    with pytest.raises(BookError, match="history is damaged"):
        grading.grade_scene(data_dir, finished, 1)
    assert not storage.scene_grade_path(data_dir, SLUG, finished).exists()
    monkeypatch.setattr(history, "append_records", real)
    assert grading.grade_scene(data_dir, finished, 1)["status"] == "ok"


def test_the_history_is_written_before_the_grade_file(data_dir, finished, monkeypatch):
    reply(data_dir, finished)
    order = []
    real_append, real_write = history.append_records, storage.write_json_atomic
    monkeypatch.setattr(history, "append_records", lambda *a, **k: (order.append("history"), real_append(*a, **k)))
    monkeypatch.setattr(storage, "write_json_atomic", lambda *a, **k: (order.append("file"), real_write(*a, **k)))
    grading.grade_scene(data_dir, finished, 1)
    assert order == ["history", "file"]


def test_a_quote_logged_as_failed_when_it_is_too_short_or_cuts_a_word(data_dir, finished):
    reply(data_dir, finished, evidence=[{"user_line": "pressure", "comment": "c"},
                                        {"user_line": "under a lot of pressur", "comment": "c"}])
    grading.grade_scene(data_dir, finished, 1)
    assert [r["passed"] for r in checks(data_dir, "grade_quote")] == [False, False]


# --- a scene with two cards ------------------------------------------------------------------------------

SECOND = "c01-02"
QUOTE = "under a lot of pressure from your client"


@pytest.fixture
def finished_pair(data_dir):
    """A finished scene that practised two cards (c01-01 and c01-02), with the same transcript as `finished`."""
    make_ranked_book(data_dir, SLUG)
    scene = start_playing_scene(data_dir, SLUG, second_card=SECOND)
    transcript.append_line(data_dir, SLUG, scene, "partner", 0, "I need a straight answer.")
    transcript.append_line(data_dir, SLUG, scene, "user", 1, USER_LINE)
    transcript.append_line(data_dir, SLUG, scene, "partner", 1, PARTNER_LINE)
    scenes.end_scene(data_dir, scene_state.read_active(data_dir), "deal")
    scenes.finish_scene(data_dir, scene)
    return scene


def pair_reply(data_dir, scene, scores=(2, 3), attempt=1, **overrides):
    """Write a judge's reply with one grade per card (the given scores) and return it."""
    grade = judge_reply(data_dir, scene, SLUG, partner_notes="Fair.")
    for item, score in zip(grade["grades"], scores):
        item.update(score=score, evidence=[{"user_line": QUOTE, "comment": "A label."}])
    grade.update(overrides)
    write_raw(storage.raw_grade_path(data_dir, SLUG, scene, attempt), grade)
    return grade


def test_a_pair_scene_is_graded_per_card_and_shown_per_card(data_dir, finished_pair):
    pair_reply(data_dir, finished_pair, (1, 3))
    result = grading.grade_scene(data_dir, finished_pair, 1)
    key = json.loads(storage.scene_key_path(data_dir, SLUG, finished_pair).read_text())
    assert result["status"] == "ok" and result["partner_notes"] == "Fair."
    assert [(g["card_id"], g["technique"], g["score"]) for g in result["grades"]] == [
        ("c01-01", key["cards"][0]["technique"], 1), (SECOND, key["cards"][1]["technique"], 3)]
    assert all(set(g) == {"card_id", "technique", "score", "summary", "evidence", "alternative_technique"}
               for g in result["grades"])
    assert set(result) == {"status", "grades", "partner_in_character", "partner_fair", "partner_notes"}


def test_a_pair_scene_writes_one_history_record_per_card_with_the_same_setting(data_dir, finished_pair):
    pair_reply(data_dir, finished_pair, (1, 3))
    grading.grade_scene(data_dir, finished_pair, 1)
    records = history.read_records(data_dir, SLUG)
    setting = scene_state.load_state(data_dir, SLUG, finished_pair)["setting"]
    assert [(r["type"], r["scene_id"], r["card_id"], r["score"], r["setting"]) for r in records] == [
        ("grade", finished_pair, "c01-01", 1, setting), ("grade", finished_pair, SECOND, 3, setting)]
    saved = json.loads(storage.scene_grade_path(data_dir, SLUG, finished_pair).read_text())
    assert [g["score"] for g in saved["grades"]] == [1, 3] and "graded_at" in saved


def test_the_quotes_of_both_grades_are_checked_and_logged(data_dir, finished_pair):
    bad = {"user_line": "never said by anyone here", "comment": "c"}
    grade = pair_reply(data_dir, finished_pair)
    grade["grades"][1]["evidence"] = [bad]
    write_raw(storage.raw_grade_path(data_dir, SLUG, finished_pair, 1), grade)
    result = grading.grade_scene(data_dir, finished_pair, 1)
    assert result["status"] == "retry" and result["problems"][0].startswith("grade 2 evidence 1 user_line is not found")
    assert [r["passed"] for r in checks(data_dir, "grade_quote")] == [True, False]
    assert history.read_records(data_dir, SLUG) == []
    assert not storage.scene_grade_path(data_dir, SLUG, finished_pair).exists()


def test_a_reply_with_one_grade_for_a_pair_scene_is_a_retry_and_writes_nothing(data_dir, finished_pair):
    grade = pair_reply(data_dir, finished_pair)
    grade["grades"] = grade["grades"][:1]
    write_raw(storage.raw_grade_path(data_dir, SLUG, finished_pair, 1), grade)
    result = grading.grade_scene(data_dir, finished_pair, 1)
    assert result["status"] == "retry" and result["problems"][0].startswith("grades must be a list with exactly one")
    assert history.read_records(data_dir, SLUG) == []


def test_a_pair_scene_that_fails_three_times_is_ungraded_for_both_cards(data_dir, finished_pair):
    outcomes = []
    for attempt in (1, 2, 3):
        pair_reply(data_dir, finished_pair, (9, 2), attempt)
        outcomes.append(grading.grade_scene(data_dir, finished_pair, attempt)["status"])
    assert outcomes == ["retry", "retry", "failed"]
    records = history.read_records(data_dir, SLUG)
    assert [(r["type"], r["card_id"]) for r in records] == [("ungraded", "c01-01"), ("ungraded", SECOND)]
    assert history.effective_grades(data_dir, SLUG) == []
    assert [e["card_id"] for e in history.practised_scenes(data_dir, SLUG)] == ["c01-01", SECOND]


def test_a_pair_scene_is_graded_only_once(data_dir, finished_pair):
    pair_reply(data_dir, finished_pair)
    grading.grade_scene(data_dir, finished_pair, 1)
    with pytest.raises(BookError, match="already graded"):
        grading.grade_scene(data_dir, finished_pair, 1)
    assert len(history.read_records(data_dir, SLUG)) == 2


def test_the_result_of_a_pair_scene_is_logged_with_both_scores(data_dir, finished_pair):
    pair_reply(data_dir, finished_pair, (0, 3))
    grading.grade_scene(data_dir, finished_pair, 1)
    [result] = checks(data_dir, "grade_result")
    assert result["status"] == "ok" and result["scores"] == [0, 3]


# --- overrule and undo for a pair scene ----------------------------------------------------------------------

def graded_pair(data_dir, scene, scores=(1, 2)):
    pair_reply(data_dir, scene, scores)
    grading.grade_scene(data_dir, scene, 1)


def test_overrule_of_a_pair_scene_needs_a_card_id(data_dir, finished_pair):
    graded_pair(data_dir, finished_pair)
    with pytest.raises(BookError, match=r"practised more than one technique\. Give the card id .*c01-01, c01-02"):
        grading.overrule_grade(data_dir, finished_pair, 3)
    assert len(history.read_records(data_dir, SLUG)) == 2


@pytest.mark.parametrize("card,expected", [("c01-01", [3, 2]), (SECOND, [1, 3])])
def test_overrule_of_a_pair_scene_changes_only_the_named_card(data_dir, finished_pair, card, expected):
    graded_pair(data_dir, finished_pair)
    assert grading.overrule_grade(data_dir, finished_pair, 3, card) == {
        "status": "overruled", "scene_id": finished_pair, "card_id": card, "score": 3}
    assert [g["score"] for g in history.effective_grades(data_dir, SLUG)] == expected
    assert history.read_records(data_dir, SLUG)[-1]["card_id"] == card


def test_overrule_with_a_card_that_is_not_in_the_scene_is_refused(data_dir, finished_pair):
    graded_pair(data_dir, finished_pair)
    with pytest.raises(BookError, match="card c02-01 was not graded in the scene"):
        grading.overrule_grade(data_dir, finished_pair, 3, "c02-01")
    assert len(history.read_records(data_dir, SLUG)) == 2


def test_overrule_of_a_single_card_scene_may_name_its_card_or_not(data_dir, finished):
    reply(data_dir, finished, score=1)
    grading.grade_scene(data_dir, finished, 1)
    grading.overrule_grade(data_dir, finished, 2, "c01-01")
    assert grading.overrule_grade(data_dir, finished, 3)["card_id"] == "c01-01"
    assert [r.get("card_id") for r in history.read_records(data_dir, SLUG)[1:]] == ["c01-01", "c01-01"]
    assert [g["score"] for g in history.effective_grades(data_dir, SLUG)] == [3]


def test_overrule_of_a_single_card_scene_with_another_card_is_refused(data_dir, finished):
    reply(data_dir, finished)
    grading.grade_scene(data_dir, finished, 1)
    with pytest.raises(BookError, match="was not graded in the scene"):
        grading.overrule_grade(data_dir, finished, 3, SECOND)


def test_overrule_of_a_pair_scene_whose_cards_were_not_graded_gives_a_card_a_score(data_dir, finished_pair):
    for attempt in (1, 2, 3):
        grading.grade_scene(data_dir, finished_pair, attempt)
    grading.overrule_grade(data_dir, finished_pair, 2, SECOND)
    assert [(g["card_id"], g["score"]) for g in history.effective_grades(data_dir, SLUG)] == [(SECOND, 2)]


def test_undo_of_a_pair_scene_removes_both_cards(data_dir, finished_pair):
    graded_pair(data_dir, finished_pair)
    assert grading.undo_grade(data_dir, finished_pair) == {"status": "undone", "scene_id": finished_pair}
    assert history.effective_grades(data_dir, SLUG) == [] and history.practised_scenes(data_dir, SLUG) == []
    with pytest.raises(BookError, match="has no grade"):
        grading.overrule_grade(data_dir, finished_pair, 2, SECOND)


def test_the_summary_counts_both_cards_of_a_pair_scene(data_dir, finished_pair):
    graded_pair(data_dir, finished_pair, (1, 3))
    summary = {c["card_id"]: c for c in grading.practice_summary(data_dir, SLUG)["cards"]}
    assert (summary["c01-01"]["times_practised"], summary["c01-01"]["last_score"]) == (1, 1)
    assert (summary[SECOND]["times_practised"], summary[SECOND]["last_score"]) == (1, 3)
