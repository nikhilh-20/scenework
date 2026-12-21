"""One whole scene, driven the way Claude Code drives it: hook input on stdin, commands through the CLI."""
import io
import json

import pytest

from scenework import cli, config, storage
from scenework.hooks import common, handlers
from tests.book_factory import good_brief, make_ranked_book, write_brief
from tests.test_usage import assistant, write

SLUG = "demo"
SESSION = "11111111-aaaa"


def command(capsys, data_dir, *args):
    code = cli.main([*args, "--data-dir", str(data_dir)])
    captured = capsys.readouterr()
    assert code == 0, captured.err
    return json.loads(captured.out)


def fire(handle, data_dir, payload):
    """Run a hook the way Claude Code does: JSON in, the answer (or nothing) out."""
    stdout = io.StringIO()
    assert common.run_soft_hook(handle, data_dir, io.StringIO(json.dumps(payload)), stdout) == 0
    return json.loads(stdout.getvalue()) if stdout.getvalue() else None


def prompt_hook(data_dir, text):
    return fire(handlers.on_prompt_submit, data_dir, {"session_id": SESSION, "hook_event_name": "UserPromptSubmit",
                                               "prompt": text})


def stop_hook(data_dir, tmp_path, text):
    session = write(tmp_path, [assistant("m1"), assistant("m2")])
    return fire(handlers.on_stop, data_dir, {"session_id": SESSION, "hook_event_name": "Stop",
                                                "stop_hook_active": False, "transcript_path": str(session),
                                                "last_assistant_message": text})


def test_a_whole_scene_from_prepare_to_grade(data_dir, tmp_path, capsys):
    make_ranked_book(data_dir, SLUG)
    prepared = command(capsys, data_dir, "scene", "prepare")
    scene = prepared["scene_id"]
    write_brief(data_dir, SLUG, scene, good_brief(scene))                # stands in for the scenario writer
    assert command(capsys, data_dir, "scene", "check-brief", scene) == {"status": "ok"}
    started = command(capsys, data_dir, "scene", "start", scene)
    opening = started["brief"]["opening_line"]

    # "scene start" wrote the opening line itself. The model's turn-0 message also holds text for the user,
    # and the stop hook records none of it.
    assert stop_hook(data_dir, tmp_path, f"You are talking to Dana.\n{opening}") is None

    user_lines = ["Dana, it sounds like your client is putting a lot of pressure on you.",
                  "What would a safe next step look like for you?",
                  "Let me check with my team and give you a date by Friday."]
    for number, line in enumerate(user_lines, start=1):
        answer = prompt_hook(data_dir, line)
        context = answer["hookSpecificOutput"]["additionalContext"]
        assert f"Turn {number}." in context and started["brief"]["hidden_concern"] in context
        assert "profile_basis" not in context and prepared["key_path"] not in context
        reply = f"Partner reply {number}."
        last = number == len(user_lines)
        result = stop_hook(data_dir, tmp_path, reply + ("\n[SCENE OVER: deal]" if last else ""))
        assert (result is None) == (not last)
    assert result["decision"] == "block" and scene in result["reason"] and "deal" in result["reason"]

    active = command(capsys, data_dir, "scene", "status")
    assert active["status"] == "ended" and active["end_reason"] == "deal" and active["turn"] == 3
    finished = command(capsys, data_dir, "scene", "finish", scene)
    assert set(finished) == {"scene_id", "end_reason", "key_path", "brief_path", "transcript_path", "grade_path"}
    assert command(capsys, data_dir, "scene", "status") == {"active": None}

    lines = [json.loads(line) for line in open(finished["transcript_path"])]
    assert (lines[0]["speaker"], lines[0]["turn"], lines[0]["text"]) == ("partner", 0, opening)
    assert [(l["speaker"], l["turn"]) for l in lines] == [("partner", 0), ("user", 1), ("partner", 1), ("user", 2),
                                                          ("partner", 2), ("user", 3), ("partner", 3)]
    assert [l["text"] for l in lines if l["speaker"] == "user"] == user_lines

    # The judge's final message is saved by the subagent-stop hook, then graded.
    key = json.load(open(finished["key_path"]))
    judge_reply = json.dumps({
        "scene_id": scene, "grades": [{
            "card_id": key["cards"][0]["id"], "score": 3, "summary": "Labelled the pressure.",
            "evidence": [{"user_line": "it sounds like your client is putting a lot of pressure", "comment": "Label."}],
            "alternative_technique": None}],
        "partner_in_character": True, "partner_fair": True, "partner_notes": "Fair."})
    judge_path = storage.raw_grade_path(data_dir, SLUG, scene, 1)
    judge_transcript = tmp_path / "judge.jsonl"
    judge_transcript.write_text(json.dumps({"type": "user", "message": {"content": f"Scene id {scene}.\n"
                                                                        f"Output file: {judge_path}"}}) + "\n"
                                + json.dumps(assistant("j1", "claude-opus-5-5")) + "\n")
    assert fire(handlers.on_subagent_stop, data_dir, {
        "session_id": SESSION, "hook_event_name": "SubagentStop", "agent_type": "judge", "agent_id": "j",
        "agent_transcript_path": str(judge_transcript), "last_assistant_message": judge_reply}) is None
    assert judge_path.read_text() == judge_reply

    graded = command(capsys, data_dir, "scene", "grade", scene, "1")
    assert graded["status"] == "ok"
    assert [(g["score"], g["technique"]) for g in graded["grades"]] == [(3, key["cards"][0]["technique"])]
    assert command(capsys, data_dir, "practice", "summary", SLUG)["cards"][0]["times_practised"] == 1

    usage = [json.loads(line) for line in storage.usage_log_path(data_dir).read_text().splitlines()]
    assert [(u["run"], u["agent_type"], u["scene_id"]) for u in usage] == [("roleplay", None, scene),
                                                                           ("subagent", "judge", None)]
    assert all(u["cost"] is None for u in usage)
    captures = [json.loads(l) for l in storage.checks_log_path(data_dir, SLUG).read_text().splitlines()
                if '"output_capture"' in l]
    assert captures[0]["captured"] is True


def test_the_user_stop_word_ends_a_scene_and_it_can_still_be_finished(data_dir, tmp_path, capsys):
    make_ranked_book(data_dir, SLUG)
    scene = command(capsys, data_dir, "scene", "prepare")["scene_id"]
    write_brief(data_dir, SLUG, scene, good_brief(scene))
    command(capsys, data_dir, "scene", "check-brief", scene)
    command(capsys, data_dir, "scene", "start", scene)
    stop_hook(data_dir, tmp_path, "Opening line.")
    prompt_hook(data_dir, "I am not sure what to say.")
    stop_hook(data_dir, tmp_path, "Take your time.")
    answer = prompt_hook(data_dir, "Stop")
    assert "stop" in answer["hookSpecificOutput"]["additionalContext"].lower()
    assert stop_hook(data_dir, tmp_path, "Follow the steps.") is None        # not playing any more: nothing recorded
    finished = command(capsys, data_dir, "scene", "finish", scene)
    assert finished["end_reason"] == "user-stop"
    assert [json.loads(l)["speaker"] for l in open(finished["transcript_path"])] == ["partner", "user", "partner"]
