import io
import json
import os

import pytest

from bookpractice import scene_state, storage
from bookpractice.hooks import scene_write_guard

SLUG = "demo"
SCENE = "s20260101-000001-aaaa"


@pytest.fixture
def pending(data_dir):
    """data/pending_brief.json naming the brief of SCENE; returns the brief path."""
    brief = storage.scene_brief_path(data_dir, SLUG, SCENE).resolve()
    scene_state.write_pending_brief(data_dir, SCENE, brief)
    return brief


def call(file_path, agent="scenario-writer", tool="Write", field="file_path", **extra):
    hook_input = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": {field: str(file_path)},
                  "cwd": "/", **extra}
    if agent is not None:
        hook_input.update(agent_type=agent, agent_id="a1")
    return hook_input


def denied(hook_input, data_dir):
    return scene_write_guard.decide(hook_input, data_dir) is not None


@pytest.mark.parametrize("tool,field", [("Write", "file_path"), ("Edit", "file_path"),
                                        ("NotebookEdit", "notebook_path")])
def test_the_exact_brief_path_is_allowed(data_dir, pending, tool, field):
    assert scene_write_guard.decide(call(pending, tool=tool, field=field), data_dir) is None


def test_the_brief_may_be_written_again_when_it_already_exists(data_dir, pending):
    pending.parent.mkdir(parents=True, exist_ok=True)
    pending.write_text("{}")
    assert scene_write_guard.decide(call(pending), data_dir) is None


def test_the_path_is_compared_after_removing_dotdot(data_dir, pending):
    roundabout = pending.parent / "x" / ".." / pending.name
    assert scene_write_guard.decide(call(roundabout), data_dir) is None


def test_a_traversal_to_another_file_is_denied(data_dir, pending):
    assert denied(call(pending.parent / ".." / "other.json"), data_dir)
    assert denied(call(pending.parent / ".." / ".." / ".." / ".." / "pending_brief.json"), data_dir)


def test_another_scenes_brief_is_denied(data_dir, pending):
    assert denied(call(storage.scene_brief_path(data_dir, SLUG, "s20260101-000002-bbbb").resolve()), data_dir)


@pytest.mark.parametrize("name", ["data/profile.json", "data/books/demo/scenes/%s.key.json" % SCENE,
                                  "data/books/demo/cards/01.json", "pending_brief.json"])
def test_other_files_are_denied(data_dir, pending, name):
    assert denied(call(data_dir.parent / name), data_dir)


def test_a_symlink_to_elsewhere_is_denied(data_dir, pending, tmp_path):
    elsewhere = tmp_path / "elsewhere.txt"
    elsewhere.write_text("x")
    link = tmp_path / "link.json"
    os.symlink(elsewhere, link)
    assert denied(call(link), data_dir)


def test_a_symlink_in_the_scenes_folder_that_points_elsewhere_is_denied(data_dir, pending, tmp_path):
    pending.parent.mkdir(parents=True, exist_ok=True)
    elsewhere = tmp_path / "elsewhere.txt"
    elsewhere.write_text("x")
    link = pending.parent / "s20260101-000002-bbbb.brief.json"
    os.symlink(elsewhere, link)
    assert denied(call(link), data_dir)


def test_a_missing_pending_file_denies_the_writer(data_dir):
    assert denied(call(storage.scene_brief_path(data_dir, SLUG, SCENE).resolve()), data_dir)


def test_a_damaged_pending_file_is_denied_by_the_wrapper(data_dir, pending):
    storage.pending_brief_path(data_dir).write_text("{broken")
    out = io.StringIO()
    scene_write_guard.run_hook(scene_write_guard.decide, data_dir, io.StringIO(json.dumps(call(pending))), out)
    assert "deny" in out.getvalue()


def run(hook_input, data_dir):
    out = io.StringIO()
    scene_write_guard.run_hook(scene_write_guard.decide, data_dir, io.StringIO(json.dumps(hook_input)), out)
    return out.getvalue()


@pytest.mark.parametrize("content", [
    {"scene_id": SCENE},
    {"scene_id": SCENE, "brief_path": "/x", "extra": 1},
    {"scene_id": SCENE, "brief_path": "/etc/passwd"},
])
def test_a_pending_file_with_the_wrong_keys_or_a_path_that_is_not_a_brief_file_denies(data_dir, pending, content):
    storage.pending_brief_path(data_dir).write_text(json.dumps(content))
    assert "deny" in run(call(pending), data_dir)
    assert "deny" in run(call("/etc/passwd"), data_dir)


def test_a_pending_path_to_another_scenes_brief_file_denies(data_dir, pending):
    other = storage.scene_brief_path(data_dir, SLUG, "s20260101-000002-bbbb").resolve()
    storage.pending_brief_path(data_dir).write_text(json.dumps({"scene_id": SCENE, "brief_path": str(other)}))
    assert "deny" in run(call(other), data_dir)


def test_a_brief_path_that_exists_as_a_symlink_is_denied(data_dir, pending, tmp_path):
    pending.parent.mkdir(parents=True, exist_ok=True)
    elsewhere = tmp_path / "elsewhere.txt"
    elsewhere.write_text("x")
    os.symlink(elsewhere, pending)
    assert os.path.islink(pending)
    assert denied(call(pending), data_dir)
    assert denied(call(elsewhere), data_dir)


def test_a_brief_path_inside_a_symlinked_folder_is_denied(tmp_path):
    real = tmp_path / "real"
    (real / "books" / "demo" / "scenes").mkdir(parents=True)
    link = tmp_path / "data"
    os.symlink(real, link)
    # prepare would write the real path; a planted file names the path through the link instead.
    brief = link / "books" / "demo" / "scenes" / f"{SCENE}.brief.json"
    storage.write_json_atomic(real / "pending_brief.json", {"scene_id": SCENE, "brief_path": str(brief)})
    assert "deny" in run(call(brief), link)


def test_other_agents_and_the_main_session_are_not_judged(data_dir, pending):
    assert scene_write_guard.decide(call("/anywhere/file.txt", agent="judge"), data_dir) is None
    assert scene_write_guard.decide(call("/anywhere/file.txt", agent=None), data_dir) is None


def test_a_writer_call_without_a_path_is_denied_by_the_wrapper(data_dir, pending):
    hook_input = call(pending)
    hook_input["tool_input"] = {}
    out = io.StringIO()
    scene_write_guard.run_hook(scene_write_guard.decide, data_dir, io.StringIO(json.dumps(hook_input)), out)
    assert "deny" in out.getvalue()


def test_a_call_with_both_path_fields_is_denied(data_dir, pending):
    hook_input = call(pending)
    hook_input["tool_input"]["notebook_path"] = str(pending)
    out = io.StringIO()
    scene_write_guard.run_hook(scene_write_guard.decide, data_dir, io.StringIO(json.dumps(hook_input)), out)
    assert "deny" in out.getvalue()


def test_a_relative_path_is_taken_from_cwd(data_dir, pending):
    hook_input = call(pending.name, cwd=str(pending.parent))
    assert scene_write_guard.decide(hook_input, data_dir) is None


def test_the_deny_answer_has_the_hook_format(data_dir):
    out = io.StringIO()
    scene_write_guard.run_hook(scene_write_guard.decide, data_dir,
                               io.StringIO(json.dumps(call("/x/y.json"))), out)
    answer = json.loads(out.getvalue())["hookSpecificOutput"]
    assert answer["hookEventName"] == "PreToolUse" and answer["permissionDecision"] == "deny"
    assert answer["permissionDecisionReason"]
