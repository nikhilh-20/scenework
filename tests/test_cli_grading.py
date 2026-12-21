import json

import pytest

from scenework import cli, history, scene_state, scenes, storage, transcript
from tests.book_factory import make_ranked_book, make_split_book, write_raw
from tests.scene_factory import start_playing_scene

SLUG = "demo"


def run(capsys, data_dir, *args):
    code = cli.main([*args, "--data-dir", str(data_dir)])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


@pytest.fixture
def ended(data_dir):
    make_ranked_book(data_dir, SLUG)
    scene = start_playing_scene(data_dir, SLUG)
    transcript.append_line(data_dir, SLUG, scene, "user", 1, "I can see this is stressful for you.")
    scenes.end_scene(data_dir, scene_state.read_active(data_dir), "walk-away")
    return scene


def test_finish_prints_one_json_line_with_the_five_fields(ended, data_dir, capsys):
    code, out, err = run(capsys, data_dir, "scene", "finish", ended)
    assert code == 0 and err == "" and out.count("\n") == 1
    assert set(json.loads(out)) == {"scene_id", "end_reason", "key_path", "brief_path", "transcript_path", "grade_path"}


def test_finish_of_a_playing_scene_exits_one_with_a_short_message(data_dir, capsys):
    make_ranked_book(data_dir, SLUG)
    scene = start_playing_scene(data_dir, SLUG)
    code, out, err = run(capsys, data_dir, "scene", "finish", scene)
    assert code == 1 and out == "" and err.startswith("Could not finish the scene: ")


def test_grade_retry_and_failed_exit_zero_and_ok_prints_the_grade(ended, data_dir, capsys):
    run(capsys, data_dir, "scene", "finish", ended)
    code, out, _ = run(capsys, data_dir, "scene", "grade", ended, "1")
    assert code == 0 and json.loads(out)["status"] == "retry"
    card = json.loads(storage.scene_key_path(data_dir, SLUG, ended).read_text())["cards"][0]["id"]
    write_raw(storage.raw_grade_path(data_dir, SLUG, ended, 2), {
        "scene_id": ended, "grades": [{
            "card_id": card, "score": 3, "summary": "Good.",
            "evidence": [{"user_line": "I can see this is stressful", "comment": "A label."}],
            "alternative_technique": None}],
        "partner_in_character": True, "partner_fair": True, "partner_notes": "Fine."})
    code, out, _ = run(capsys, data_dir, "scene", "grade", ended, "2")
    result = json.loads(out)
    assert code == 0 and result["status"] == "ok"
    assert [(g["card_id"], g["score"]) for g in result["grades"]] == [(card, 3)] and "technique" in result["grades"][0]


def test_grade_failed_on_the_last_attempt_exits_zero(ended, data_dir, capsys):
    run(capsys, data_dir, "scene", "finish", ended)
    statuses = [json.loads(run(capsys, data_dir, "scene", "grade", ended, str(n))[1])["status"] for n in (1, 2, 3)]
    assert statuses == ["retry", "retry", "failed"]


def test_grade_with_an_attempt_out_of_range_exits_one(ended, data_dir, capsys):
    run(capsys, data_dir, "scene", "finish", ended)
    code, _, err = run(capsys, data_dir, "scene", "grade", ended, "9")
    assert code == 1 and err.startswith("Could not grade the scene: ")


def test_overrule_and_undo_flow(ended, data_dir, capsys):
    run(capsys, data_dir, "scene", "finish", ended)
    code, _, err = run(capsys, data_dir, "scene", "overrule", ended, "2")
    assert code == 1 and "has no grade" in err
    for attempt in ("1", "2", "3"):
        run(capsys, data_dir, "scene", "grade", ended, attempt)
    code, out, _ = run(capsys, data_dir, "scene", "overrule", ended, "2")
    assert code == 0 and json.loads(out) == {"status": "overruled", "scene_id": ended, "card_id": "c01-01", "score": 2}
    code, out, _ = run(capsys, data_dir, "scene", "undo", ended)
    assert code == 0 and json.loads(out) == {"status": "undone", "scene_id": ended}


def test_a_score_that_is_not_a_number_is_a_usage_error(ended, data_dir, capsys):
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["scene", "overrule", ended, "high", "--data-dir", str(data_dir)])
    assert exit_info.value.code == 2


def test_a_bad_scene_id_is_a_usage_error_for_the_new_commands(data_dir):
    for command in (["scene", "finish", "../x"], ["scene", "grade", "../x", "1"], ["scene", "undo", "x"]):
        with pytest.raises(SystemExit) as exit_info:
            cli.main([*command, "--data-dir", str(data_dir)])
        assert exit_info.value.code == 2


def test_practice_summary_prints_the_cards(data_dir, capsys):
    make_ranked_book(data_dir, SLUG)
    code, out, _ = run(capsys, data_dir, "practice", "summary", SLUG)
    result = json.loads(out)
    assert code == 0 and result["book"] == SLUG and [c["card_id"] for c in result["cards"]] == [
        "c01-01", "c01-02", "c02-01"]


def test_practice_summary_is_refused_in_a_scene_with_exit_one(data_dir, capsys):
    make_ranked_book(data_dir, SLUG)
    start_playing_scene(data_dir, SLUG)
    code, out, err = run(capsys, data_dir, "practice", "summary", SLUG)
    assert code == 1 and out == "" and "Not available during a practice scene" in err


def test_progress_prints_one_json_line(data_dir, capsys):
    make_ranked_book(data_dir, SLUG)
    code, out, err = run(capsys, data_dir, "progress")
    assert code == 0 and err == "" and out.count("\n") == 1
    assert json.loads(out) == {"cards": 3, "practised": 0, "levels": {"easy": 0, "firm": 0, "hard": 0},
                               "weak": 0, "last_scene": [], "not_ready": []}


def test_progress_after_a_graded_scene_names_the_technique_and_the_next_level(data_dir, capsys):
    make_ranked_book(data_dir, SLUG)
    history.append_record(data_dir, SLUG, "grade", {"scene_id": "s20260101-000001-aaaa", "card_id": "c01-01",
                                                    "setting": "work", "score": 3})
    result = json.loads(run(capsys, data_dir, "progress")[1])
    assert result["practised"] == 1 and result["last_scene"] == [{
        "card_id": "c01-01", "technique": "Mirroring (echo)", "score": 3, "level_next": "firm"}]


def test_progress_is_refused_in_a_scene_with_exit_one(data_dir, capsys):
    make_ranked_book(data_dir, SLUG)
    start_playing_scene(data_dir, SLUG)
    code, out, err = run(capsys, data_dir, "progress")
    assert code == 1 and out == "" and err.startswith("Could not show the progress: Not available during a practice scene")


def test_progress_with_no_ready_book_exits_one(data_dir, capsys):
    code, out, err = run(capsys, data_dir, "progress")
    assert code == 1 and out == "" and err.startswith("Could not show the progress: ")


def test_progress_takes_no_book_name():
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["progress", SLUG])
    assert exit_info.value.code == 2


def test_book_list_with_no_books_or_no_folder(data_dir, capsys):
    assert json.loads(run(capsys, data_dir, "book", "list")[1]) == {"books": []}
    (data_dir / "books").mkdir(parents=True)
    assert json.loads(run(capsys, data_dir, "book", "list")[1]) == {"books": []}


def test_book_list_is_sorted_and_skips_folders_without_a_book_file(data_dir, capsys):
    make_split_book(data_dir, "zeta")
    make_split_book(data_dir, "alpha")
    (data_dir / "books" / "unsplit").mkdir()
    code, out, _ = run(capsys, data_dir, "book", "list")
    assert code == 0 and json.loads(out) == {"books": [{"slug": "alpha", "title": "Book alpha"},
                                                         {"slug": "zeta", "title": "Book zeta"}]}


def test_book_list_with_a_book_file_that_has_no_title_is_an_internal_error(data_dir, capsys):
    make_split_book(data_dir, "alpha")
    path = storage.book_dir(data_dir, "alpha") / "book.json"
    manifest = json.loads(path.read_text())
    del manifest["title"]
    path.write_text(json.dumps(manifest))
    assert run(capsys, data_dir, "book", "list")[0] == 3


# --- a scene with two cards ----------------------------------------------------------------------------------

@pytest.fixture
def graded_pair(data_dir, capsys):
    """A finished pair scene (c01-01 and c01-02) graded 1 and 3 through the commands."""
    make_ranked_book(data_dir, SLUG)
    scene = start_playing_scene(data_dir, SLUG, second_card="c01-02")
    transcript.append_line(data_dir, SLUG, scene, "user", 1, "I can see this is stressful for you.")
    scenes.end_scene(data_dir, scene_state.read_active(data_dir), "walk-away")
    run(capsys, data_dir, "scene", "finish", scene)
    quote = {"user_line": "I can see this is stressful", "comment": "A label."}
    write_raw(storage.raw_grade_path(data_dir, SLUG, scene, 1), {
        "scene_id": scene,
        "grades": [{"card_id": card, "score": score, "summary": "Ok.", "evidence": [quote],
                    "alternative_technique": None} for card, score in (("c01-01", 1), ("c01-02", 3))],
        "partner_in_character": True, "partner_fair": True, "partner_notes": "Fine."})
    code, out, _ = run(capsys, data_dir, "scene", "grade", scene, "1")
    assert code == 0 and [g["card_id"] for g in json.loads(out)["grades"]] == ["c01-01", "c01-02"]
    return scene


def test_overrule_of_a_pair_scene_without_a_card_id_exits_one_and_names_the_card_ids(graded_pair, data_dir, capsys):
    code, out, err = run(capsys, data_dir, "scene", "overrule", graded_pair, "2")
    assert code == 1 and out == "" and err.startswith("Could not overrule the grade: ")
    assert "c01-01, c01-02" in err


def test_overrule_of_a_pair_scene_with_a_card_id_prints_the_card(graded_pair, data_dir, capsys):
    code, out, err = run(capsys, data_dir, "scene", "overrule", graded_pair, "0", "c01-02")
    assert code == 0 and err == "" and json.loads(out) == {
        "status": "overruled", "scene_id": graded_pair, "card_id": "c01-02", "score": 0}
    assert [(g["card_id"], g["score"]) for g in history.effective_grades(data_dir, SLUG)] == [
        ("c01-01", 1), ("c01-02", 0)]


def test_overrule_with_a_card_that_is_not_in_the_scene_exits_one(graded_pair, data_dir, capsys):
    code, _, err = run(capsys, data_dir, "scene", "overrule", graded_pair, "2", "c02-01")
    assert code == 1 and "was not graded in the scene" in err


def test_undo_of_a_pair_scene_removes_both_cards(graded_pair, data_dir, capsys):
    assert run(capsys, data_dir, "scene", "undo", graded_pair)[0] == 0
    assert history.effective_grades(data_dir, SLUG) == []


def test_overrule_takes_at_most_three_arguments(graded_pair, data_dir):
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["scene", "overrule", graded_pair, "2", "c01-01", "extra", "--data-dir", str(data_dir)])
    assert exit_info.value.code == 2


def test_progress_after_a_pair_scene_names_both_cards(graded_pair, data_dir, capsys):
    result = json.loads(run(capsys, data_dir, "progress")[1])
    assert [(i["card_id"], i["score"]) for i in result["last_scene"]] == [("c01-01", 1), ("c01-02", 3)]
