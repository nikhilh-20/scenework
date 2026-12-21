import io
import json
import os

import pytest

from scenework import config
from scenework.hooks import answer_key_guard

SCENE = "s20260101-000001-aaaa"
PROTECTED = [
    "books/demo/cards/01.json",
    "books/demo/cards",
    "books/demo/raw/analyst-01-a1.json",
    "books/demo/raw/grade-%s-a1.json" % SCENE,
    "books/demo/ranking.json",
    "books/demo/focus.json",
    "books/demo/raw/focus-a1.json",
    "books/demo/scenes/%s.key.json" % SCENE,
    "books/demo/scenes/%s.grade.json" % SCENE,
    "books/demo/scenes/%s.ideal.json" % SCENE,
    "books/demo/raw/ideal-%s-a1.json" % SCENE,
    "books/demo/raw/ideal-%s-a1.transcript.jsonl" % SCENE,
    "books/demo/raw/ideal-grade-%s-a1.json" % SCENE,
    "books/demo/superseded/20260101T000000000000-cards--01.json",
    "books/demo/checks.jsonl",
    "books/demo/history.jsonl",
    "books/demo/recall",
    "books/demo/recall/01.json",
    "books/demo/scenes/%s.state.json" % SCENE,
]
NOT_PROTECTED = [
    "profile.json",
    "logs/debug.log",
    "books/demo/book.json",
    "books/demo/chapters/01.txt",
    "books/demo/key_lessons/01.txt",
    "books/demo/scenes/%s.brief.json" % SCENE,
    "books/demo/scenes/%s.transcript.jsonl" % SCENE,
    "active_scene.json",
]


def call(tool, agent=None, cwd="/somewhere/else", **tool_input):
    hook_input = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tool_input, "cwd": cwd}
    if agent is not None:
        hook_input.update(agent_type=agent, agent_id="a1")
    return hook_input


def verdict(hook_input, data_dir):
    return answer_key_guard.decide(hook_input, data_dir)


@pytest.mark.parametrize("relative", PROTECTED)
def test_the_main_session_cannot_read_protected_files(data_dir, relative):
    assert verdict(call("Read", file_path=str(data_dir / relative)), data_dir) is not None


@pytest.mark.parametrize("relative", PROTECTED)
@pytest.mark.parametrize("agent", sorted(config.KEY_READER_AGENTS))
def test_the_listed_agents_may_read_protected_files(data_dir, relative, agent):
    assert verdict(call("Read", agent=agent, file_path=str(data_dir / relative)), data_dir) is None


@pytest.mark.parametrize("agent", ["book-analyst", "unknown", ""])
def test_other_agents_are_treated_like_the_main_session(data_dir, agent):
    hook_input = call("Read", agent=agent, file_path=str(data_dir / PROTECTED[0]))
    assert verdict(hook_input, data_dir) is not None


def test_the_listed_agents_are_exactly_the_ones_in_the_design():
    assert config.KEY_READER_AGENTS == {"judge", "scenario-writer", "ideal-writer", "focus-matcher", "ranker",
                                         "recall-checker"}


@pytest.mark.parametrize("relative", NOT_PROTECTED)
def test_unprotected_data_files_are_allowed(data_dir, relative):
    assert verdict(call("Read", file_path=str(data_dir / relative)), data_dir) is None


def test_an_unrelated_path_is_allowed(data_dir, tmp_path):
    assert verdict(call("Read", file_path="/etc/hostname"), data_dir) is None
    assert verdict(call("Read", file_path=str(tmp_path / "notes.txt")), data_dir) is None


def test_a_file_that_merely_starts_with_the_data_folder_name_is_allowed(data_dir):
    other = str(data_dir) + "-copy/books/demo/cards/01.json"
    assert verdict(call("Read", file_path=other), data_dir) is None


def test_dotdot_into_the_cards_is_denied(data_dir):
    sneaky = data_dir / "books" / "demo" / "chapters" / ".." / "cards" / "01.json"
    assert verdict(call("Read", file_path=str(sneaky)), data_dir) is not None


def test_a_symlink_to_a_protected_file_is_denied(data_dir, tmp_path):
    (data_dir / "books" / "demo" / "cards").mkdir(parents=True)
    target = data_dir / "books" / "demo" / "cards" / "01.json"
    target.write_text("{}")
    link = tmp_path / "innocent.json"
    os.symlink(target, link)
    assert verdict(call("Read", file_path=str(link)), data_dir) is not None


def test_a_symlinked_data_folder_is_still_protected(tmp_path):
    real = tmp_path / "real"
    (real / "books" / "demo" / "cards").mkdir(parents=True)
    link = tmp_path / "data"
    os.symlink(real, link)
    assert verdict(call("Read", file_path=str(real / "books/demo/cards/01.json")), link) is not None


# --- Grep and Glob -------------------------------------------------------------------------------------

@pytest.fixture(params=["active", "pending"])
def scene_in_play(request, data_dir):
    """Make a scene count as in play, by either of the two files."""
    name = {"active": "active_scene.json", "pending": "pending_brief.json"}[request.param]
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / name).write_text("{}")


ALL_DATA_PATHS = PROTECTED + NOT_PROTECTED + ["", "books", "books/demo", "books/demo/scenes", "logs",
                                               "books/demo/chapters"]


@pytest.mark.parametrize("tool", ["Grep", "Glob"])
@pytest.mark.parametrize("relative", ALL_DATA_PATHS)
def test_searching_inside_the_data_folder_is_always_denied(data_dir, tool, relative):
    path = str(data_dir / relative) if relative else str(data_dir)
    assert verdict(call(tool, path=path, pattern="x"), data_dir) is not None


@pytest.mark.parametrize("tool", ["Grep", "Glob"])
def test_searching_above_the_data_folder_is_allowed_when_no_scene_is_in_play(data_dir, tool):
    for folder in (data_dir.parent, data_dir.parent.parent, "/"):
        assert verdict(call(tool, path=str(folder), pattern="x"), data_dir) is None


@pytest.mark.parametrize("tool", ["Grep", "Glob"])
def test_searching_above_the_data_folder_is_denied_while_a_scene_is_in_play(data_dir, tool, scene_in_play):
    for folder in (data_dir.parent, data_dir.parent.parent, "/"):
        assert verdict(call(tool, path=str(folder), pattern="x"), data_dir) is not None


@pytest.mark.parametrize("tool", ["Grep", "Glob"])
def test_searching_elsewhere_is_allowed_even_while_a_scene_is_in_play(data_dir, tool, scene_in_play, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    assert verdict(call(tool, path=str(other), pattern="x"), data_dir) is None
    assert verdict(call(tool, path="/etc", pattern="x"), data_dir) is None


@pytest.mark.parametrize("tool", ["Grep", "Glob"])
def test_the_default_path_is_the_working_folder(data_dir, tool):
    assert verdict(call(tool, cwd=str(data_dir), pattern="x"), data_dir) is not None
    assert verdict(call(tool, cwd=str(data_dir.parent), pattern="x"), data_dir) is None
    assert verdict(call(tool, cwd="/etc", pattern="x"), data_dir) is None


@pytest.mark.parametrize("tool", ["Grep", "Glob"])
def test_the_default_path_above_the_data_folder_is_denied_while_a_scene_is_in_play(data_dir, tool, scene_in_play):
    assert verdict(call(tool, cwd=str(data_dir.parent), pattern="x"), data_dir) is not None


@pytest.mark.parametrize("tool", ["Grep", "Glob"])
def test_the_listed_agents_may_search_anywhere(data_dir, tool, scene_in_play):
    for agent in config.KEY_READER_AGENTS:
        assert verdict(call(tool, agent=agent, path=str(data_dir), pattern="x"), data_dir) is None
        assert verdict(call(tool, agent=agent, path=str(data_dir.parent), pattern="x"), data_dir) is None


def test_an_absolute_glob_pattern_into_the_data_folder_is_denied(data_dir):
    pattern = str(data_dir / "books" / "*" / "cards" / "*.json")
    assert verdict(call("Glob", path="/etc", pattern=pattern), data_dir) is not None
    assert verdict(call("Glob", path="/etc", pattern="/etc/*.conf"), data_dir) is None


def test_a_relative_glob_pattern_into_the_data_folder_is_denied_even_outside_a_scene(data_dir):
    hook_input = call("Glob", cwd=str(data_dir.parent), pattern="data/books/*/cards/*.json")
    assert verdict(hook_input, data_dir) is not None


@pytest.mark.parametrize("pattern", [
    "../data/books/*/cards/*",              # from a folder next to data/
    "../data/*",
    "../data/**/*.json",
    "./../data/books/*",
    "x/../../data/books/*",
    "sub/*/../../../data/books/*/cards/*",  # ".." after a wildcard part
    "../data/books/*/cards/../../*/raw/*",
])
def test_a_relative_glob_pattern_that_climbs_into_the_data_folder_is_denied(data_dir, tmp_path, pattern):
    sibling = data_dir.parent / "src"
    sibling.mkdir(parents=True, exist_ok=True)
    hook_input = call("Glob", path=str(sibling), pattern=pattern)
    assert verdict(hook_input, data_dir) is not None


def test_the_glob_pattern_base_is_joined_to_the_default_path_too(data_dir):
    sibling = data_dir.parent / "src"
    sibling.mkdir(parents=True, exist_ok=True)
    hook_input = call("Glob", cwd=str(sibling), pattern="../data/books/*/cards/*")
    assert verdict(hook_input, data_dir) is not None


def test_a_glob_with_dotdot_that_stays_outside_the_data_folder_is_allowed(data_dir):
    sibling = data_dir.parent / "src"
    (data_dir.parent / "other").mkdir(parents=True, exist_ok=True)
    sibling.mkdir(parents=True, exist_ok=True)
    assert verdict(call("Glob", path=str(sibling), pattern="../other/*.py"), data_dir) is None
    assert verdict(call("Glob", path=str(sibling), pattern="**/*.py"), data_dir) is None


def test_a_glob_that_starts_with_a_wildcard_is_checked_from_its_folder(data_dir, scene_in_play):
    assert verdict(call("Glob", path=str(data_dir.parent), pattern="**/cards/*.json"), data_dir) is not None
    assert verdict(call("Glob", path="/etc", pattern="*.conf"), data_dir) is None


def test_a_glob_that_starts_with_a_wildcard_from_above_is_allowed_outside_a_scene(data_dir):
    assert verdict(call("Glob", path=str(data_dir.parent), pattern="**/*.py"), data_dir) is None


def test_the_root_pattern_is_checked_as_the_root(data_dir, scene_in_play):
    assert verdict(call("Glob", path="/etc", pattern="/*"), data_dir) is not None


# --- while a scene is in play --------------------------------------------------------------------------

@pytest.mark.parametrize("relative", ALL_DATA_PATHS + ["logs/debug.log", "profile.json"])
def test_reading_anything_in_the_data_folder_is_denied_while_a_scene_is_in_play(data_dir, scene_in_play, relative):
    path = str(data_dir / relative) if relative else str(data_dir)
    assert verdict(call("Read", file_path=path), data_dir) is not None


def test_reading_outside_the_data_folder_is_allowed_while_a_scene_is_in_play(data_dir, scene_in_play, tmp_path):
    assert verdict(call("Read", file_path="/etc/hostname"), data_dir) is None
    assert verdict(call("Read", file_path=str(data_dir.parent / "README.md")), data_dir) is None


def test_the_data_folder_name_prefix_is_not_the_data_folder_during_a_scene(data_dir, scene_in_play):
    assert verdict(call("Read", file_path=str(data_dir) + "-copy/profile.json"), data_dir) is None


def test_key_readers_may_read_the_data_folder_during_a_scene(data_dir, scene_in_play):
    for agent in config.KEY_READER_AGENTS:
        assert verdict(call("Read", agent=agent, file_path=str(data_dir / "logs/debug.log")), data_dir) is None


def test_a_search_through_a_symlink_into_the_data_folder_is_denied(data_dir, tmp_path):
    data_dir.mkdir(parents=True)
    link = tmp_path / "shortcut"
    os.symlink(data_dir, link)
    assert verdict(call("Grep", path=str(link), pattern="x"), data_dir) is not None


# --- failing closed ------------------------------------------------------------------------------------

def run(hook_input, data_dir):
    out = io.StringIO()
    answer_key_guard.run_hook(answer_key_guard.decide, data_dir, io.StringIO(json.dumps(hook_input)), out)
    return out.getvalue()


def test_a_read_without_a_path_is_denied(data_dir):
    assert "deny" in run(call("Read"), data_dir)


def test_a_relative_read_path_without_cwd_is_denied(data_dir):
    hook_input = call("Read", file_path="books/demo/cards/01.json")
    del hook_input["cwd"]
    assert "deny" in run(hook_input, data_dir)


def test_a_relative_read_path_is_taken_from_cwd(data_dir):
    hook_input = call("Read", cwd=str(data_dir), file_path="books/demo/cards/01.json")
    assert verdict(hook_input, data_dir) is not None


def test_an_unknown_tool_is_denied(data_dir):
    assert "deny" in run(call("Bash", command="cat x"), data_dir)


def test_a_missing_tool_input_is_denied(data_dir):
    hook_input = call("Read")
    del hook_input["tool_input"]
    assert "deny" in run(hook_input, data_dir)


def test_a_missing_cwd_and_path_for_grep_is_denied(data_dir):
    hook_input = call("Grep", pattern="x")
    del hook_input["cwd"]
    assert "deny" in run(hook_input, data_dir)


def test_malformed_input_is_denied(data_dir):
    out = io.StringIO()
    answer_key_guard.run_hook(answer_key_guard.decide, data_dir, io.StringIO("{oops"), out)
    assert "deny" in out.getvalue()


def test_an_allowed_call_prints_nothing(data_dir):
    assert run(call("Read", file_path=str(data_dir / "profile.json")), data_dir) == ""


def test_the_deny_answer_names_no_file_content(data_dir):
    answer = json.loads(run(call("Read", file_path=str(data_dir / PROTECTED[0])), data_dir))
    assert answer["hookSpecificOutput"]["permissionDecision"] == "deny"
