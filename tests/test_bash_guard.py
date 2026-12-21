import io
import json

import pytest

from scenework import config
from scenework.hooks import bash_guard

PREFIX = ".venv/bin/python -m scenework"
SCENE_ID = "s20260101-000001-aaaa"
ALLOWED = [
    f"{PREFIX} scene status",
    f"{PREFIX} scene prepare the-example-book",
    f"{PREFIX} scene start {SCENE_ID}",
    f"{PREFIX} scene check-brief {SCENE_ID}",
    f"{PREFIX} scene abandon {SCENE_ID}",
    f"{PREFIX} scene finish {SCENE_ID}",
    f"{PREFIX} scene grade {SCENE_ID} 1",
    f"{PREFIX} scene overrule {SCENE_ID} 2",
    f"{PREFIX} scene undo {SCENE_ID}",
    f"{PREFIX} profile check",
    f"{PREFIX} book status the-example-book",
    f"{PREFIX} book list",
]
# Characters are fine, but the subcommand or the arguments are not allowed in a scene.
DENIED_SUBCOMMANDS = [
    f"{PREFIX} ranking check the-example-book 1",       # prints the active techniques
    f"{PREFIX} ranking reset the-example-book",
    f"{PREFIX} focus check the-example-book 1",                 # a focus is asked for before a scene, never in one
    f"{PREFIX} focus reset the-example-book",
    f"{PREFIX} scene prepare the-example-book --focused",       # an option: a focused prepare runs before a scene
    f"{PREFIX} scene check-ideal {SCENE_ID} 1",                   # only used after the scene is finished
    f"{PREFIX} scene accept-ideal {SCENE_ID} 1",
    f"{PREFIX} cards check the-example-book 1 1",
    f"{PREFIX} cards reset the-example-book 1",
    f"{PREFIX} recall check the-example-book 1",
    f"{PREFIX} split book.epub",
    f"{PREFIX} practice summary",
    f"{PREFIX} progress the-example-book",                      # names a technique, so it is not for a scene
    f"{PREFIX} progress",
    f"{PREFIX} scene",                                              # no subcommand
    f"{PREFIX} scene bogus",
    f"{PREFIX} scene-status",
    f"{PREFIX} profile",
    f"{PREFIX} profile status",
    f"{PREFIX} profile resume resume.pdf",                         # reads a file and replaces data/resume.txt
    f"{PREFIX} book check x",
    f"{PREFIX} status scene",                                        # pair in the wrong order
    f"{PREFIX} scene status --data-dir /tmp/other",                  # options are not allowed
    f"{PREFIX} scene start {SCENE_ID} --data-dir ./data",
    f"{PREFIX} scene status -h",
    f"{PREFIX} scene status --help",
    f"{PREFIX} book status -x",
    f"{PREFIX} scene prepare x -",
    f"{PREFIX} scene status ok --data-dir=x",
    f"{PREFIX} scene status  extra",                                 # a double space is an empty word
    f"{PREFIX}  scene status",
    f"{PREFIX} scene status ",                                       # a trailing space is an empty word
    f"{PREFIX} Scene status",
]
DENIED = [
    "cat data/books/demo/cards/01.json",
    "ls",
    "",
    " .venv/bin/python -m scenework scene status",                       # leading space
    ".venv/bin/python -m scenework",                                     # no argument at all
    ".venv/bin/python -m scenework scene status; cat data/profile.json",
    ".venv/bin/python -m scenework scene status && cat x",
    ".venv/bin/python -m scenework scene status || cat x",
    ".venv/bin/python -m scenework scene status | cat",
    ".venv/bin/python -m scenework scene status > out.txt",
    ".venv/bin/python -m scenework scene status < in.txt",
    ".venv/bin/python -m scenework scene status `cat x`",
    ".venv/bin/python -m scenework scene status $(cat x)",
    ".venv/bin/python -m scenework scene status $HOME",
    ".venv/bin/python -m scenework scene status 'x'",
    '.venv/bin/python -m scenework scene status "x"',
    ".venv/bin/python -m scenework scene status\ncat x",
    ".venv/bin/python -m scenework scene status\n",
    ".venv/bin/python -m scenework scene status\r",
    ".venv/bin/python -m scenework scene status &",
    ".venv/bin/python -m scenework scene status *",
    ".venv/bin/python -m scenework scene status ~",
    ".venv/bin/python -m scenework scene status \\",
    ".venv/bin/python -m scenework scene status #",
    ".venv/bin/python -m scenework scene status \t",
    ".venv/bin/python -m scenework scene status \u00e9",
    ".venv/bin/python -m scenework\tscene status",
    "python -m scenework scene status",
    "/usr/bin/env .venv/bin/python -m scenework scene status",
    "FOO=1 .venv/bin/python -m scenework scene status",
    ".venv/bin/python -c 'print(1)'",
    ".venv/bin/python -m scenework2 scene status",
    ".venv/bin/python  -m scenework scene status",
    ".venv/bin/python -m pytest",
]


def hook_input(command, agent=None, cwd=None):
    data = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command},
            "cwd": str(config.PROJECT_ROOT) if cwd is None else cwd}
    if agent is not None:
        data["agent_type"] = agent
    return data


@pytest.fixture(params=["active", "pending"])
def scene_in_play(request, data_dir):
    name = {"active": "active_scene.json", "pending": "pending_brief.json"}[request.param]
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / name).write_text("{}")


def run(data, data_dir, raw=None):
    out = io.StringIO()
    bash_guard.run_hook(bash_guard.decide, data_dir, io.StringIO(raw if raw is not None else json.dumps(data)), out)
    return out.getvalue()


@pytest.mark.parametrize("command", ALLOWED)
def test_the_book_tool_is_allowed_while_a_scene_is_in_play(data_dir, scene_in_play, command):
    assert bash_guard.decide(hook_input(command), data_dir) is None
    assert run(hook_input(command), data_dir) == ""


@pytest.mark.parametrize("command", DENIED + DENIED_SUBCOMMANDS)
def test_everything_else_is_denied_while_a_scene_is_in_play(data_dir, scene_in_play, command):
    assert bash_guard.decide(hook_input(command), data_dir) == bash_guard.DENY_REASON
    assert json.loads(run(hook_input(command), data_dir))["hookSpecificOutput"]["permissionDecision"] == "deny"


@pytest.mark.parametrize("command", ALLOWED + DENIED + DENIED_SUBCOMMANDS)
def test_every_command_is_allowed_outside_a_scene(data_dir, command):
    assert bash_guard.decide(hook_input(command), data_dir) is None
    assert run(hook_input(command), data_dir) == ""


@pytest.mark.parametrize("agent", ["scenario-writer", "judge", "book-analyst"])
def test_subagents_are_not_judged(data_dir, scene_in_play, agent):
    assert bash_guard.decide(hook_input("cat data/profile.json", agent=agent), data_dir) is None


@pytest.mark.parametrize("agent", ["", None, 5])
def test_an_empty_or_odd_agent_type_is_treated_as_the_main_session(data_dir, scene_in_play, agent):
    data = hook_input("cat data/profile.json")
    data["agent_type"] = agent
    assert bash_guard.decide(data, data_dir) == bash_guard.DENY_REASON


@pytest.mark.parametrize("tool_input", [None, {}, {"command": 5}, {"command": None}, "ls"])
def test_a_call_without_command_text_is_denied_while_a_scene_is_in_play(data_dir, scene_in_play, tool_input):
    data = hook_input("x")
    data["tool_input"] = tool_input
    assert "deny" in run(data, data_dir)


@pytest.mark.parametrize("raw", ["{oops", "", "[1]", "null"])
def test_malformed_input_is_denied(data_dir, raw):
    assert "deny" in run(None, data_dir, raw=raw)


def test_the_pattern_comes_from_config():
    assert bash_guard._ALLOWED_COMMAND.pattern == config.ALLOWED_SCENE_COMMAND_PATTERN


@pytest.mark.parametrize("cwd", ["/", "/tmp", "/etc"])
def test_another_working_folder_is_denied_while_a_scene_is_in_play(data_dir, scene_in_play, cwd):
    assert bash_guard.decide(hook_input(ALLOWED[0], cwd=cwd), data_dir) == bash_guard.DENY_REASON


def test_a_subfolder_of_the_project_is_denied_because_the_interpreter_path_is_relative(data_dir, scene_in_play):
    sub = str(config.PROJECT_ROOT / "scenework")
    assert bash_guard.decide(hook_input(ALLOWED[0], cwd=sub), data_dir) == bash_guard.DENY_REASON


def test_the_project_folder_through_a_symlink_is_allowed(data_dir, scene_in_play, tmp_path):
    link = tmp_path / "project-link"
    link.symlink_to(config.PROJECT_ROOT)
    assert bash_guard.decide(hook_input(ALLOWED[0], cwd=str(link)), data_dir) is None


@pytest.mark.parametrize("cwd", [None, 5, "relative/dir", ""])
def test_a_missing_or_odd_working_folder_is_denied(data_dir, scene_in_play, cwd):
    data = hook_input(ALLOWED[0])
    data["cwd"] = cwd
    assert "deny" in run(data, data_dir)


def test_the_working_folder_is_not_checked_outside_a_scene(data_dir):
    assert bash_guard.decide(hook_input("ls", cwd="/tmp"), data_dir) is None


def test_the_allowed_subcommands_are_the_ones_in_the_design():
    assert config.ALLOWED_SCENE_SUBCOMMANDS == {
        ("scene", name) for name in ("status", "prepare", "start", "check-brief", "abandon", "finish",
                                     "grade", "overrule", "undo")} | {("profile", "check"), ("book", "status"),
                                                                       ("book", "list")}
