import json

import pytest

from scenework import cli, storage
from tests.book_factory import FOCUS_TEXT, make_ranked_book, write_focus_reply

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


# --- focus check ---------------------------------------------------------------------------------------

def test_focus_check_accepted_prints_one_json_line_with_a_count_only(book, capsys):
    write_focus_reply(book, SLUG, 1, ["c01-02", "c02-01"])
    code, out, err = run(capsys, "focus", "check", SLUG, "1", *arg(book))
    assert code == 0 and err == "" and out.count("\n") == 1
    assert json.loads(out) == {"status": "accepted", "attempt": 1, "matched": 2, "problems": []}
    for secret in ("c01-02", "c02-01", "Technique", "Labeling", FOCUS_TEXT):
        assert secret not in out


def test_focus_check_no_match_is_a_normal_result_with_exit_zero(book, capsys):
    write_focus_reply(book, SLUG, 1, [])
    code, out, _ = run(capsys, "focus", "check", SLUG, "1", *arg(book))
    assert code == 0 and json.loads(out) == {"status": "no_match", "attempt": 1, "matched": 0, "problems": []}


def test_focus_retry_is_a_normal_result_with_exit_zero(book, capsys):
    write_focus_reply(book, SLUG, 1, ["c09-09"])
    code, out, _ = run(capsys, "focus", "check", SLUG, "1", *arg(book))
    result = json.loads(out)
    assert code == 0 and result["status"] == "retry"
    assert result["problems"] == ["card_ids names an unknown card id: c09-09"]


def test_focus_failed_is_a_normal_result_with_exit_zero(book, capsys):
    write_focus_reply(book, SLUG, 3, ["c09-09"])
    code, out, _ = run(capsys, "focus", "check", SLUG, "3", *arg(book))
    assert code == 0 and json.loads(out)["status"] == "failed"


def test_focus_check_attempt_out_of_range_exits_one(book, capsys):
    code, out, err = run(capsys, "focus", "check", SLUG, "4", *arg(book))
    assert code == 1 and out == ""
    assert err.startswith("Could not check the focus: The attempt number must be from 1 to 3.")


def test_focus_check_of_an_unknown_book_exits_one(data_dir, capsys):
    code, out, err = run(capsys, "focus", "check", "nothing", "1", *arg(data_dir))
    assert code == 1 and out == "" and err.startswith("Could not check the focus: No split book found")


def test_focus_check_without_a_ranking_exits_one(book, capsys):
    storage.ranking_path(book, SLUG).unlink()
    write_focus_reply(book, SLUG, 1, ["c01-01"])
    code, out, err = run(capsys, "focus", "check", SLUG, "1", *arg(book))
    assert code == 1 and out == "" and "ranking for this book is missing" in err


def test_focus_check_during_a_scene_exits_one_with_the_plain_message(book, capsys):
    write_focus_reply(book, SLUG, 1, ["c01-01"])
    (book / "active_scene.json").write_text("{}")
    code, out, err = run(capsys, "focus", "check", SLUG, "1", *arg(book))
    assert code == 1 and out == ""
    assert err.startswith("Could not check the focus: Not available during a practice scene.")


def test_focus_check_needs_a_numeric_attempt(book):
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["focus", "check", SLUG, "one", *arg(book)])
    assert exit_info.value.code == 2


# --- focus reset ---------------------------------------------------------------------------------------

def test_focus_reset_prints_how_many_files_moved(book, capsys):
    write_focus_reply(book, SLUG, 1, ["c01-01"])
    run(capsys, "focus", "check", SLUG, "1", *arg(book))
    code, out, err = run(capsys, "focus", "reset", SLUG, *arg(book))
    assert code == 0 and err == "" and json.loads(out) == {"status": "reset", "superseded": 2}


def test_focus_reset_during_a_scene_exits_one(book, capsys):
    (book / "pending_brief.json").write_text("{}")
    code, out, err = run(capsys, "focus", "reset", SLUG, *arg(book))
    assert code == 1 and out == ""
    assert err.startswith("Could not reset the focus: Not available during a practice scene.")


def test_focus_needs_an_action():
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["focus"])
    assert exit_info.value.code == 2


# --- scene prepare --focused ---------------------------------------------------------------------------

def test_prepare_focused_through_the_command(book, capsys):
    write_focus_reply(book, SLUG, 1, ["c02-01"])
    run(capsys, "focus", "check", SLUG, "1", *arg(book))
    code, out, err = run(capsys, "scene", "prepare", "--focused", *arg(book))
    prepared = json.loads(out)
    assert code == 0 and err == "" and out.count("\n") == 1
    assert set(prepared) == {"scene_id", "book", "key_path", "brief_path", "status", "difficulty", "not_ready"} and prepared["status"] == "pending"
    key = json.loads(open(prepared["key_path"]).read())
    assert key["cards"][0]["id"] == "c02-01" and key["focus"] == FOCUS_TEXT
    assert "c02-01" not in out and FOCUS_TEXT not in out


def test_prepare_focused_without_a_focus_exits_one(book, capsys):
    code, out, err = run(capsys, "scene", "prepare", "--focused", *arg(book))
    assert code == 1 and out == ""
    assert err.startswith("Could not prepare the scene: There is no focus to practise. Ask for it again.")


def test_prepare_without_the_flag_makes_an_unfocused_scene(book, capsys):
    write_focus_reply(book, SLUG, 1, ["c02-01"])
    run(capsys, "focus", "check", SLUG, "1", *arg(book))
    prepared = json.loads(run(capsys, "scene", "prepare", *arg(book))[1])
    key = json.loads(open(prepared["key_path"]).read())
    assert key["cards"][0]["id"] == "c01-01" and key["focus"] is None
    assert not storage.focus_path(book, SLUG).exists()
