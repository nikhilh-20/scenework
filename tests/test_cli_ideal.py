import json

import pytest

from bookpractice import cli
from tests.book_factory import make_ranked_book
from tests.scene_factory import REAL_USER_LINES, SLUG, graded_scene, start_playing_scene, write_ideal_grade, write_ideal_reply


def run(capsys, data_dir, *args):
    code = cli.main([*args, "--data-dir", str(data_dir)])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


@pytest.fixture
def scene(data_dir):
    make_ranked_book(data_dir, SLUG)
    return graded_scene(data_dir)


def test_check_ideal_ok_prints_one_json_line_with_the_judge_transcript(scene, data_dir, capsys):
    write_ideal_reply(data_dir, scene)
    code, out, err = run(capsys, data_dir, "scene", "check-ideal", scene, "1")
    result = json.loads(out)
    assert code == 0 and err == "" and out.count("\n") == 1
    assert result["status"] == "ok" and result["judge_transcript"].endswith(f"ideal-{scene}-a1.transcript.jsonl")


def test_check_ideal_retry_and_failed_exit_zero(scene, data_dir, capsys):
    statuses = []
    for attempt in (1, 2, 3):
        code, out, _ = run(capsys, data_dir, "scene", "check-ideal", scene, str(attempt))
        assert code == 0
        statuses.append(json.loads(out)["status"])
    assert statuses == ["retry", "retry", "failed"]


def test_check_ideal_rejects_a_replaces_that_is_not_a_real_line(scene, data_dir, capsys):
    write_ideal_reply(data_dir, scene, replaces=["A line the user never said.", None])
    code, out, _ = run(capsys, data_dir, "scene", "check-ideal", scene, "1")
    result = json.loads(out)
    assert code == 0 and result["status"] == "retry"
    assert result["problems"] == ['line 2 "replaces" is not one of the user\'s real lines, word for word']


def test_check_ideal_with_an_attempt_out_of_range_exits_one(scene, data_dir, capsys):
    code, out, err = run(capsys, data_dir, "scene", "check-ideal", scene, "4")
    assert code == 1 and out == "" and err.startswith("Could not check the ideal conversation: ")


def test_check_ideal_during_a_scene_exits_one(scene, data_dir, capsys):
    start_playing_scene(data_dir, SLUG)
    code, _, err = run(capsys, data_dir, "scene", "check-ideal", scene, "1")
    assert code == 1 and "Not available during a practice scene" in err


def test_accept_ideal_ok_prints_the_conversation(scene, data_dir, capsys):
    write_ideal_reply(data_dir, scene)
    run(capsys, data_dir, "scene", "check-ideal", scene, "1")
    write_ideal_grade(data_dir, scene)
    code, out, err = run(capsys, data_dir, "scene", "accept-ideal", scene, "1")
    result = json.loads(out)
    assert code == 0 and err == "" and out.count("\n") == 1
    assert result["status"] == "ok" and result["takeaway"] and result["lines"][1]["your_line"] == REAL_USER_LINES[0]
    assert {"technique", "counterpart_role"} <= set(result)


def test_accept_ideal_retry_and_failed_exit_zero(scene, data_dir, capsys):
    statuses = []
    for attempt in (1, 2, 3):
        write_ideal_reply(data_dir, scene, attempt)
        run(capsys, data_dir, "scene", "check-ideal", scene, str(attempt))
        write_ideal_grade(data_dir, scene, attempt, score=1)
        code, out, _ = run(capsys, data_dir, "scene", "accept-ideal", scene, str(attempt))
        assert code == 0
        statuses.append(json.loads(out)["status"])
    assert statuses == ["retry", "retry", "failed"]


def test_accept_ideal_before_the_check_exits_one(scene, data_dir, capsys):
    code, out, err = run(capsys, data_dir, "scene", "accept-ideal", scene, "1")
    assert code == 1 and out == "" and err.startswith("Could not accept the ideal conversation: ")


def test_accept_ideal_twice_exits_one(scene, data_dir, capsys):
    write_ideal_reply(data_dir, scene)
    run(capsys, data_dir, "scene", "check-ideal", scene, "1")
    write_ideal_grade(data_dir, scene)
    run(capsys, data_dir, "scene", "accept-ideal", scene, "1")
    code, _, err = run(capsys, data_dir, "scene", "accept-ideal", scene, "1")
    assert code == 1 and "already has an ideal conversation" in err


@pytest.mark.parametrize("command", ["check-ideal", "accept-ideal"])
@pytest.mark.parametrize("args", [["not-a-scene", "1"], ["s20260101-000001-aaaa", "x"], ["s20260101-000001-aaaa"]])
def test_bad_arguments_are_a_usage_error(data_dir, command, args):
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["scene", command, *args, "--data-dir", str(data_dir)])
    assert exit_info.value.code == 2
