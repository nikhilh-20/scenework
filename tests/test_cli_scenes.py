import json

import pytest

from scenework import cli, scenes, storage
from tests.book_factory import good_brief, make_ranked_book, write_brief

SLUG = "demo"


def run(capsys, *args):
    code = cli.main(list(args))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


@pytest.fixture
def book(data_dir):
    return make_ranked_book(data_dir, SLUG)


def arg(book):
    return ["--data-dir", str(book)]


def test_the_full_flow_through_the_commands(book, capsys):
    code, out, err = run(capsys, "scene", "status", *arg(book))
    assert (code, json.loads(out), err) == (0, {"active": None}, "")

    code, out, err = run(capsys, "scene", "prepare", *arg(book))
    prepared = json.loads(out)
    assert code == 0 and err == "" and out.count("\n") == 1
    assert set(prepared) == {"scene_id", "book", "key_path", "brief_path", "status", "difficulty", "not_ready"}
    assert prepared["status"] == "pending"
    scene_id = prepared["scene_id"]

    code, out, _ = run(capsys, "scene", "check-brief", scene_id, *arg(book))
    assert code == 0 and json.loads(out) == {"status": "retry", "problems": ["brief file was not written"]}

    write_brief(book, SLUG, scene_id, good_brief(scene_id))
    code, out, _ = run(capsys, "scene", "check-brief", scene_id, *arg(book))
    assert code == 0 and json.loads(out) == {"status": "ok"}

    code, out, _ = run(capsys, "scene", "start", scene_id, *arg(book))
    started = json.loads(out)
    assert code == 0 and "turn_limit" not in started and "profile_basis" not in started["brief"]
    assert started["brief"]["opening_line"] == good_brief(scene_id)["opening_line"]

    code, out, _ = run(capsys, "scene", "status", *arg(book))
    assert json.loads(out)["scene_id"] == scene_id and json.loads(out)["status"] == "playing"


def test_a_failed_brief_check_prints_failed_with_exit_zero(book, capsys):
    scene_id = json.loads(run(capsys, "scene", "prepare", *arg(book))[1])["scene_id"]
    outputs = [json.loads(run(capsys, "scene", "check-brief", scene_id, *arg(book))[1]) for _ in range(3)]
    assert [o["status"] for o in outputs] == ["retry", "retry", "failed"]


def test_prepare_error_exits_one_with_a_short_message(book, capsys):
    storage.ranking_path(book, SLUG).unlink()
    code, out, err = run(capsys, "scene", "prepare", *arg(book))
    assert code == 1 and out == ""
    assert err == (f"Could not prepare the scene: No book is ready for practice. "
                   f"Type /practice followed by the path of a book. Details are in {storage.log_path(book)}.\n")


def test_start_error_exits_one(book, capsys):
    code, out, err = run(capsys, "scene", "start", "s20260101-000001-aaaa", *arg(book))
    assert code == 1 and out == "" and err.startswith("Could not start the scene: No scene found")


def test_check_brief_error_message(book, capsys):
    code, _, err = run(capsys, "scene", "check-brief", "s20260101-000001-aaaa", *arg(book))
    assert code == 1 and err.startswith("Could not check the scene brief: No scene found")


def test_a_bad_scene_id_is_a_usage_error(book, capsys):
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["scene", "start", "../etc", *arg(book)])
    assert exit_info.value.code == 2
    assert "scene id is not valid" in capsys.readouterr().err


def test_an_internal_error_exits_three_without_details(book, capsys, monkeypatch):
    def explode(*args):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(scenes, "scene_status", explode)
    code, out, err = run(capsys, "scene", "status", *arg(book))
    assert code == 3 and out == "" and "secret detail" not in err and "Traceback" not in err
    assert err.startswith("Could not read the scene status because of an internal error.")


def test_abandon_prints_the_scene_and_clears_the_pending_file(book, capsys):
    scene_id = json.loads(run(capsys, "scene", "prepare", *arg(book))[1])["scene_id"]
    code, out, err = run(capsys, "scene", "abandon", scene_id, *arg(book))
    assert (code, json.loads(out), err) == (0, {"scene_id": scene_id, "status": "abandoned"}, "")
    assert not storage.pending_brief_path(book).exists()


def test_abandon_of_a_finished_scene_exits_one(book, capsys):
    from scenework import scene_state
    scene_id = json.loads(run(capsys, "scene", "prepare", *arg(book))[1])["scene_id"]
    state = scene_state.load_state(book, SLUG, scene_id)
    state["status"] = "finished"
    scene_state.save_state(book, state)
    code, out, err = run(capsys, "scene", "abandon", scene_id, *arg(book))
    assert code == 1 and out == "" and err.startswith("Could not abandon the scene: ")


# --- practice across books --------------------------------------------------------------------------------------

def test_prepare_takes_no_book_name(book, capsys):
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["scene", "prepare", SLUG, *arg(book)])
    assert exit_info.value.code == 2
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["scene", "prepare", SLUG, "--focused", *arg(book)])
    assert exit_info.value.code == 2


def test_prepare_through_the_command_names_the_book_and_the_books_that_are_not_ready(book, capsys):
    make_ranked_book(book, "other")
    storage.ranking_path(book, "other").unlink()
    code, out, err = run(capsys, "scene", "prepare", *arg(book))
    prepared = json.loads(out)
    assert code == 0 and err == "" and prepared["book"] == SLUG and prepared["not_ready"] == ["other"]
    assert prepared["key_path"] == str(storage.scene_key_path(book, SLUG, prepared["scene_id"]).resolve())


def test_prepare_with_two_ready_books_breaks_a_full_tie_by_the_slug(book, capsys):
    from tests.book_factory import groups_with_scores
    make_ranked_book(book, "zebra", groups_with_scores((5, 5), (5, 5), (5, 5)))
    # demo's c01-01 and zebra's c01-01 both have score 10, relevance 5 and position 0: the slug decides.
    prepared = json.loads(run(capsys, "scene", "prepare", *arg(book))[1])
    assert prepared["book"] == SLUG
    assert prepared["not_ready"] == []
