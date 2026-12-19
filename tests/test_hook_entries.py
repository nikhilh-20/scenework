import io
import json

import pytest

from bookpractice import capture, debuglog, roleplay, scene_state, storage, usage
from bookpractice.errors import SchemaError
from bookpractice.hooks import common, handlers, prompt_context, record_reply, subagent_stop, usage_log
from tests.book_factory import make_ranked_book, make_split_book
from tests.scene_factory import start_playing_scene
from tests.test_usage import assistant, write

SLUG = "demo"


def soft(handle, data_dir, payload):
    stdout = io.StringIO()
    text = payload if isinstance(payload, str) else json.dumps(payload)
    code = common.run_soft_hook(handle, data_dir, io.StringIO(text), stdout)
    return code, stdout.getvalue()


# --- the soft runner never blocks --------------------------------------------------------------------------

def test_a_soft_hook_prints_the_answer_as_json(data_dir):
    code, out = soft(lambda hook_input, d: {"a": hook_input["x"]}, data_dir, {"x": 1})
    assert (code, json.loads(out)) == (0, {"a": 1})


def test_a_soft_hook_with_no_answer_prints_nothing(data_dir):
    assert soft(lambda hook_input, d: None, data_dir, {}) == (0, "")


@pytest.mark.parametrize("payload", ["not json", "", "[1]"])
def test_a_soft_hook_with_bad_input_prints_nothing_and_exits_zero(data_dir, payload):
    assert soft(lambda hook_input, d: {"x": 1}, data_dir, payload) == (0, "")
    assert "hook failed" in (data_dir / "logs" / "debug.log").read_text()


def test_a_soft_hook_that_crashes_prints_nothing_and_logs_the_error(data_dir):
    def crash(hook_input, d):
        raise RuntimeError("secret detail")
    assert soft(crash, data_dir, {}) == (0, "")
    assert "secret detail" in (data_dir / "logs" / "debug.log").read_text()


def test_a_soft_hook_still_runs_when_the_log_cannot_start(tmp_path):
    blocker = tmp_path / "data"
    blocker.write_text("a file where the data folder should be")
    assert soft(lambda hook_input, d: {"ok": 1}, blocker, {})[0] == 0


def test_the_prompt_hook_prints_nothing_when_its_work_fails(data_dir):
    make_ranked_book(data_dir, SLUG)
    start_playing_scene(data_dir, SLUG)
    storage.active_scene_path(data_dir).write_text("{}")      # a damaged file makes on_prompt raise
    assert soft(roleplay.on_prompt, data_dir, {"prompt": "hello"}) == (0, "")
    assert "hook failed" in (data_dir / "logs" / "debug.log").read_text()


@pytest.mark.parametrize("module,handler", [(prompt_context, handlers.on_prompt_submit),
                                             (record_reply, handlers.on_stop),
                                             (subagent_stop, handlers.on_subagent_stop)])
def test_each_entry_point_runs_its_own_handler(monkeypatch, module, handler):
    handlers = []
    monkeypatch.setattr(module, "run_soft_hook", lambda handle: handlers.append(handle) or 0)
    assert module.main() == 0
    assert handlers == [handler]


# --- the Stop hook logs the usage when the scene ends -------------------------------------------------------

@pytest.fixture
def playing(data_dir):
    make_ranked_book(data_dir, SLUG)
    return start_playing_scene(data_dir, SLUG)


def usage_records(data_dir):
    path = storage.usage_log_path(data_dir)
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def test_the_scene_end_logs_the_roleplay_usage_once(data_dir, playing, tmp_path):
    session = write(tmp_path, [assistant("m1"), assistant("m1"), assistant("m2")])
    roleplay.on_prompt({"prompt": "hi"}, data_dir)
    hook_input = {"transcript_path": str(session), "session_id": "sess", "last_assistant_message": "ok\n[SCENE OVER: deal]"}
    answer = handlers.on_stop(hook_input, data_dir)
    assert answer["decision"] == "block"
    [record] = usage_records(data_dir)
    assert record["run"] == "roleplay" and record["scene_id"] == playing and record["session_id"] == "sess"
    assert record["assistant_messages"] == 2 and record["cost"] is None


def test_no_usage_is_logged_while_the_scene_goes_on(data_dir, playing, tmp_path):
    session = write(tmp_path, [assistant("m1")])
    assert handlers.on_stop({"transcript_path": str(session), "last_assistant_message": "hello"}, data_dir) is None
    assert usage_records(data_dir) == []


def test_a_usage_failure_does_not_stop_the_scene_from_ending(data_dir, playing, tmp_path):
    session = tmp_path / "bad.jsonl"
    session.write_text("not json\n")
    roleplay.on_prompt({"prompt": "hi"}, data_dir)
    hook_input = {"transcript_path": str(session), "last_assistant_message": "bye\n[SCENE OVER: walk-away]"}
    answer = handlers.on_stop(hook_input, data_dir)
    assert answer is not None and scene_state.read_active(data_dir)["status"] == "ended"
    assert usage_records(data_dir) == []


# --- the SubagentStop hook: two independent jobs -----------------------------------------------------------------

def test_subagent_usage_is_logged_with_the_agent_fields(data_dir, tmp_path):
    transcript_path = write(tmp_path, [assistant("m1", "haiku-x")])
    usage_log.log_subagent_usage({"agent_transcript_path": str(transcript_path), "agent_type": "judge",
                                  "agent_id": "a1", "session_id": "s1"}, data_dir)
    [record] = usage_records(data_dir)
    assert (record["run"], record["agent_type"], record["agent_id"], record["models"]) == (
        "subagent", "judge", "a1", ["haiku-x"])


@pytest.mark.parametrize("hook_input", [{}, {"agent_transcript_path": ""}, {"agent_transcript_path": 5}])
def test_a_usage_job_without_a_transcript_path_raises(data_dir, hook_input):
    with pytest.raises(ValueError, match="agent_transcript_path"):
        usage_log.log_subagent_usage(hook_input, data_dir)


def subagent_input(tmp_path, data_dir, usage_rows):
    path = tmp_path / "agent.jsonl"
    rows = [{"type": "user", "message": {"content": f"Output file: {storage.raw_ranking_path(data_dir, SLUG, 1)}"}},
            *usage_rows]
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    return {"agent_type": "ranker", "agent_id": "a1", "agent_transcript_path": str(path),
            "last_assistant_message": '{"groups": []}'}


def test_both_jobs_run_for_a_subagent(data_dir, tmp_path):
    make_split_book(data_dir, SLUG)
    assert handlers.on_subagent_stop(subagent_input(tmp_path, data_dir, [assistant("m1")]), data_dir) is None
    assert storage.raw_ranking_path(data_dir, SLUG, 1).read_text() == '{"groups": []}'
    assert len(usage_records(data_dir)) == 1


def test_a_failed_usage_job_does_not_stop_the_capture(data_dir, tmp_path):
    debuglog.setup(data_dir)
    make_split_book(data_dir, SLUG)
    hook_input = subagent_input(tmp_path, data_dir, [])
    with open(hook_input["agent_transcript_path"], "a") as handle:
        handle.write("not json\n")
    assert handlers.on_subagent_stop(hook_input, data_dir) is None
    assert storage.raw_ranking_path(data_dir, SLUG, 1).exists() and usage_records(data_dir) == []
    assert "subagent stop job failed: usage" in (data_dir / "logs" / "debug.log").read_text()


def test_a_failed_capture_does_not_stop_the_usage_log(data_dir, tmp_path, monkeypatch):
    make_split_book(data_dir, SLUG)
    monkeypatch.setattr(capture, "capture_output", lambda *args: (_ for _ in ()).throw(RuntimeError("boom")))
    assert handlers.on_subagent_stop(subagent_input(tmp_path, data_dir, [assistant("m1")]), data_dir) is None
    assert len(usage_records(data_dir)) == 1


def test_a_subagent_that_is_not_saved_still_gets_its_usage_logged(data_dir, tmp_path):
    transcript_path = write(tmp_path, [assistant("m1")])
    hook_input = {"agent_type": "scenario-writer", "agent_id": "a2", "agent_transcript_path": str(transcript_path),
                  "last_assistant_message": "done"}
    handlers.on_subagent_stop(hook_input, data_dir)
    assert usage_records(data_dir)[0]["agent_type"] == "scenario-writer"


# --- usage when the prompt hook ends the scene ------------------------------------------------------------------

def test_the_stop_word_logs_the_roleplay_usage(data_dir, playing, tmp_path):
    session = write(tmp_path, [assistant("m1"), assistant("m2")])
    hook_input = {"prompt": " STOP ", "transcript_path": str(session), "session_id": "sess"}
    assert handlers.on_prompt_submit(hook_input, data_dir) is not None
    [record] = usage_records(data_dir)
    assert (record["run"], record["scene_id"], record["assistant_messages"]) == ("roleplay", playing, 2)


def test_a_long_scene_logs_no_usage_until_it_ends(data_dir, playing, tmp_path):
    session = write(tmp_path, [assistant("m1")])
    for number in range(25):
        handlers.on_prompt_submit({"prompt": f"line {number}", "transcript_path": str(session)}, data_dir)
    assert usage_records(data_dir) == []
    handlers.on_prompt_submit({"prompt": "stop", "transcript_path": str(session)}, data_dir)
    assert [r["scene_id"] for r in usage_records(data_dir)] == [playing]


def test_a_normal_turn_or_a_slash_message_logs_no_usage(data_dir, playing, tmp_path):
    session = write(tmp_path, [assistant("m1")])
    handlers.on_prompt_submit({"prompt": "hello", "transcript_path": str(session)}, data_dir)
    handlers.on_prompt_submit({"prompt": "/practice", "transcript_path": str(session)}, data_dir)
    assert usage_records(data_dir) == []


def test_a_message_after_the_scene_ended_does_not_log_usage_again(data_dir, playing, tmp_path):
    session = write(tmp_path, [assistant("m1")])
    for text in ("stop", "stop", "hello"):
        handlers.on_prompt_submit({"prompt": text, "transcript_path": str(session)}, data_dir)
    assert len(usage_records(data_dir)) == 1


def test_the_usage_of_one_scene_is_logged_once_across_both_hooks(data_dir, playing, tmp_path):
    session = write(tmp_path, [assistant("m1")])
    usage_log.log_roleplay_usage({"transcript_path": str(session)}, data_dir, playing)
    usage_log.log_roleplay_usage({"transcript_path": str(session)}, data_dir, playing)
    assert len(usage_records(data_dir)) == 1
    usage_log.log_roleplay_usage({"transcript_path": str(session)}, data_dir, "s20260101-000001-aaaa")
    assert len(usage_records(data_dir)) == 2


def test_a_subagent_record_does_not_count_as_the_roleplay_record(data_dir, playing, tmp_path):
    session = write(tmp_path, [assistant("m1")])
    usage.append_usage(data_dir, "subagent", usage.sum_usage(session), agent_type="judge")
    usage_log.log_roleplay_usage({"transcript_path": str(session)}, data_dir, playing)
    assert [r["run"] for r in usage_records(data_dir)] == ["subagent", "roleplay"]


def test_a_prompt_usage_failure_does_not_stop_the_scene_from_ending(data_dir, playing, tmp_path):
    session = tmp_path / "bad.jsonl"
    session.write_text("not json\n")
    answer = handlers.on_prompt_submit({"prompt": "stop", "transcript_path": str(session)}, data_dir)
    assert answer is not None and scene_state.read_active(data_dir)["status"] == "ended"
    assert usage_records(data_dir) == []


def test_a_damaged_usage_log_is_an_error_not_a_guess(data_dir):
    storage.usage_log_path(data_dir).parent.mkdir(parents=True)
    storage.usage_log_path(data_dir).write_text("oops\n")
    with pytest.raises(SchemaError, match="not JSON"):
        usage.roleplay_logged(data_dir, "s20260101-000001-aaaa")
