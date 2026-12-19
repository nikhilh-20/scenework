"""Runs every hook module the way Claude Code does: as a separate process started with "python -m".

A module started that way has the logger name "__main__", so a hook that logs from its own
module would lose its errors. These tests use a copy of the package, so its data folder is a
throwaway one (the data folder is the "data" folder next to the package).
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from bookpractice import config

SOFT_HOOKS = ["prompt_context", "record_reply", "subagent_stop"]
GUARDS = ["answer_key_guard", "scene_write_guard", "bash_guard"]


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    """A copy of the package and the prompt templates in a throwaway project folder."""
    root = tmp_path_factory.mktemp("project")
    shutil.copytree(config.PROJECT_ROOT / "bookpractice", root / "bookpractice",
                    ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(config.TEMPLATES_DIR, root / config.TEMPLATES_DIR.relative_to(config.PROJECT_ROOT))
    return root


def run_hook(project, module, stdin):
    """Start the hook module in a process whose working folder is not the project; return the result."""
    return subprocess.run([sys.executable, "-m", f"bookpractice.hooks.{module}"], input=stdin, text=True,
                          capture_output=True, cwd=project.parent, env={"PYTHONPATH": str(project)}, timeout=60)


def debug_log(project):
    path = project / "data" / "logs" / "debug.log"
    return path.read_text() if path.exists() else ""


@pytest.mark.parametrize("module", SOFT_HOOKS)
def test_a_soft_hook_with_bad_input_exits_zero_prints_nothing_and_logs_the_error(project, module):
    result = run_hook(project, module, "not json")
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")
    assert "hook failed" in debug_log(project)


@pytest.mark.parametrize("module", GUARDS)
def test_a_guard_with_bad_input_denies_prints_no_error_text_and_logs_the_error(project, module):
    result = run_hook(project, module, "not json")
    assert result.returncode == 0 and result.stderr == ""
    assert json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "guard failed" in debug_log(project)


def test_a_failing_job_inside_the_subagent_stop_hook_is_in_the_debug_log_and_not_on_stderr(project):
    payload = {"agent_type": "ranker", "agent_transcript_path": str(project / "missing.jsonl"),
               "last_assistant_message": "x"}
    result = run_hook(project, "subagent_stop", json.dumps(payload))
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")
    log = debug_log(project)
    assert "subagent stop job failed: usage" in log and "subagent stop job failed: output capture" in log


def test_a_failing_usage_log_in_the_stop_hook_is_in_the_debug_log_and_not_on_stderr(project):
    # A scene that is playing at turn 1 ends on a marker; the transcript path is missing, so the usage job fails.
    from tests.book_factory import make_ranked_book
    from tests.scene_factory import start_playing_scene
    data_dir = project / "data"
    make_ranked_book(data_dir, "demo")
    start_playing_scene(data_dir, "demo")
    run_hook(project, "prompt_context", json.dumps({"prompt": "hi"}))
    payload = {"last_assistant_message": "bye\n[SCENE OVER: deal]", "transcript_path": str(project / "none.jsonl")}
    result = run_hook(project, "record_reply", json.dumps(payload))
    assert result.returncode == 0 and result.stderr == "" and json.loads(result.stdout)["decision"] == "block"
    assert "could not log the usage of the roleplay" in debug_log(project)


def test_the_status_line_process_prints_the_text_and_a_bad_input_exits_one_with_nothing_printed(project):
    ok = run_hook(project, "context_status", json.dumps({"context_window": {"used_percentage": 70}}))
    assert (ok.returncode, ok.stderr) == (0, "") and ok.stdout.startswith("Context 70%: ")
    empty = run_hook(project, "context_status", json.dumps({"context_window": {"used_percentage": None}}))
    assert (empty.returncode, empty.stdout, empty.stderr) == (0, "", "")
    bad = run_hook(project, "context_status", "not json")
    assert (bad.returncode, bad.stdout, bad.stderr) == (1, "", "")
    assert "status line input is not usable" in debug_log(project)
