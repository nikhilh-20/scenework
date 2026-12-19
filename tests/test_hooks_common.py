import io
import json

from bookpractice.hooks import common


def decide_allow(hook_input, data_dir):
    return None


def decide_deny(hook_input, data_dir):
    return "no"


def decide_crash(hook_input, data_dir):
    raise RuntimeError("secret detail")


def run(decide, text, data_dir):
    stdout = io.StringIO()
    code = common.run_hook(decide, data_dir, io.StringIO(text), stdout)
    return code, stdout.getvalue()


def test_allow_prints_nothing_and_exits_zero(data_dir):
    assert run(decide_allow, "{}", data_dir) == (0, "")


def test_deny_prints_the_deny_answer(data_dir):
    code, out = run(decide_deny, "{}", data_dir)
    assert code == 0
    assert json.loads(out) == {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                                      "permissionDecision": "deny",
                                                      "permissionDecisionReason": "no"}}


def test_decide_receives_the_input_and_data_dir(data_dir):
    seen = []
    run(lambda hook_input, d: seen.append((hook_input, d)), '{"a": 1}', data_dir)
    assert seen == [({"a": 1}, data_dir)]


def test_malformed_json_is_denied(data_dir):
    code, out = run(decide_allow, "{not json", data_dir)
    assert code == 0 and json.loads(out)["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_empty_input_is_denied(data_dir):
    assert json.loads(run(decide_allow, "", data_dir)[1])["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_input_that_is_not_an_object_is_denied(data_dir):
    assert "deny" in run(decide_allow, "[1, 2]", data_dir)[1]


def test_an_exception_in_the_guard_is_denied_without_detail_and_logged(data_dir):
    code, out = run(decide_crash, "{}", data_dir)
    answer = json.loads(out)["hookSpecificOutput"]
    assert answer["permissionDecision"] == "deny" and "secret detail" not in out
    log = (data_dir / "logs" / "debug.log").read_text()
    assert "secret detail" in log and "guard failed" in log


def test_a_log_that_cannot_start_does_not_stop_the_guard(tmp_path):
    blocker = tmp_path / "data"
    blocker.write_text("a file where the data folder should be")
    assert run(decide_allow, "{}", blocker) == (0, "")
    assert "deny" in run(decide_allow, "nope", blocker)[1]


def test_resolve_follows_dotdot_and_needs_a_working_folder_for_relative_paths(tmp_path):
    import pytest
    assert common.resolve(str(tmp_path / "a" / ".." / "b")) == str(tmp_path / "b")
    assert common.resolve("b", str(tmp_path)) == str(tmp_path / "b")
    for bad in ("b", "", None, 5):
        with pytest.raises(ValueError):
            common.resolve(bad)
