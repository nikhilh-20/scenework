import json

import pytest

from scenework import config, grading, history, scene_state, scenes, storage, transcript
from scenework.errors import BookError
from tests.book_factory import make_ranked_book, write_raw
from tests.scene_factory import start_playing_scene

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
    return json.loads(storage.scene_key_path(data_dir, SLUG, scene).read_text())["card"]["id"]


def reply(data_dir, scene, attempt=1, **overrides):
    grade = {"scene_id": scene, "card_id": card_id(data_dir, scene), "score": 2, "summary": "Used a label once.",
             "evidence": [{"user_line": "under a lot of pressure from your client", "comment": "A label."}],
             "alternative_technique": None, "partner_in_character": True, "partner_fair": False,
             "partner_notes": "Gave in too soon."}
    grade.update(overrides)
    return write_raw(storage.raw_grade_path(data_dir, SLUG, scene, attempt), grade)


def checks(data_dir, name):
    path = storage.checks_log_path(data_dir, SLUG)
    return [r for r in map(json.loads, path.read_text().splitlines()) if r["check"] == name]


# --- a good grade ----------------------------------------------------------------------------------------

def test_a_good_grade_is_saved_recorded_and_shown(data_dir, finished):
    reply(data_dir, finished)
    result = grading.grade_scene(data_dir, finished, 1)
    technique = json.loads(storage.scene_key_path(data_dir, SLUG, finished).read_text())["card"]["technique"]
    assert result == {"status": "ok", "technique": technique, "score": 2, "summary": "Used a label once.",
                      "evidence": [{"user_line": "under a lot of pressure from your client", "comment": "A label."}],
                      "alternative_technique": None, "partner_in_character": True, "partner_fair": False,
                      "partner_notes": "Gave in too soon."}
    saved = json.loads(storage.scene_grade_path(data_dir, SLUG, finished).read_text())
    assert saved["score"] == 2 and saved["scene_id"] == finished and "graded_at" in saved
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
    assert result["status"] == "ok" and result["score"] == 2 and result["problems"] == []


def test_a_score_of_zero_without_evidence_is_accepted(data_dir, finished):
    reply(data_dir, finished, score=0, evidence=[])
    assert grading.grade_scene(data_dir, finished, 1)["score"] == 0


def test_an_alternative_technique_is_passed_on(data_dir, finished):
    reply(data_dir, finished, alternative_technique="Active listening")
    assert grading.grade_scene(data_dir, finished, 1)["alternative_technique"] == "Active listening"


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
        f"card_id must be {card_id(data_dir, finished)}"]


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
    assert grading.overrule_grade(data_dir, finished, 3) == {"status": "overruled", "scene_id": finished, "score": 3}
    assert [g["score"] for g in history.effective_grades(data_dir, SLUG)] == [3]
    assert json.loads(storage.scene_grade_path(data_dir, SLUG, finished).read_text())["score"] == 1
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
    history.append_record(data_dir, SLUG, "overrule", {"scene_id": "s20260101-000005-aaaa", "score": 2})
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

@pytest.mark.parametrize("field", ["scene_id", "card_id"])
@pytest.mark.parametrize("value", [5, None, ["x"]])
def test_an_id_that_is_not_text_is_a_retry_and_leaves_no_file_and_no_history(data_dir, finished, field, value):
    reply(data_dir, finished, **{field: value})
    result = grading.grade_scene(data_dir, finished, 1)
    assert result["status"] == "retry" and result["problems"][0].startswith(f"{field} must be")
    assert not storage.scene_grade_path(data_dir, SLUG, finished).exists()
    assert history.read_records(data_dir, SLUG) == []


def test_a_refused_history_record_leaves_no_grade_file_so_the_scene_can_be_graded_again(data_dir, finished, monkeypatch):
    reply(data_dir, finished)
    real = history.append_record

    def refuse(*args, **kwargs):
        raise BookError("The history is damaged.")
    monkeypatch.setattr(history, "append_record", refuse)
    with pytest.raises(BookError, match="history is damaged"):
        grading.grade_scene(data_dir, finished, 1)
    assert not storage.scene_grade_path(data_dir, SLUG, finished).exists()
    monkeypatch.setattr(history, "append_record", real)
    assert grading.grade_scene(data_dir, finished, 1)["status"] == "ok"


def test_the_history_is_written_before_the_grade_file(data_dir, finished, monkeypatch):
    reply(data_dir, finished)
    order = []
    real_append, real_write = history.append_record, storage.write_json_atomic
    monkeypatch.setattr(history, "append_record", lambda *a, **k: (order.append("history"), real_append(*a, **k)))
    monkeypatch.setattr(storage, "write_json_atomic", lambda *a, **k: (order.append("file"), real_write(*a, **k)))
    grading.grade_scene(data_dir, finished, 1)
    assert order == ["history", "file"]


def test_a_quote_logged_as_failed_when_it_is_too_short_or_cuts_a_word(data_dir, finished):
    reply(data_dir, finished, evidence=[{"user_line": "pressure", "comment": "c"},
                                        {"user_line": "under a lot of pressur", "comment": "c"}])
    grading.grade_scene(data_dir, finished, 1)
    assert [r["passed"] for r in checks(data_dir, "grade_quote")] == [False, False]
