"""The status line: the text for each context share, bad inputs, and the setting that runs it."""
import io
import json
import logging
import os
import subprocess

import pytest

from bookpractice import config, debuglog
from bookpractice.hooks import context_status

WARNING = f"Context {{}}%: {config.CONTEXT_WARNING_TEXT}"


def status(percent):
    return {"context_window": {"used_percentage": percent}}


# --- status_text -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("data", [{}, {"context_window": None}, status(None), {"context_window": {}},
                                  {"model": {"id": "x"}}])
def test_no_share_known_gives_no_text(data):
    assert context_status.status_text(data) == ""


@pytest.mark.parametrize("percent,text", [(0, "Context 0%"), (12, "Context 12%"), (12.4, "Context 12%"),
                                          (12.5, "Context 13%"), (64, "Context 64%")])
def test_below_the_warning_share_gives_the_share_only(percent, text):
    assert context_status.status_text(status(percent)) == text


def test_the_warning_share_is_65():
    assert config.CONTEXT_WARN_PERCENT == 65


@pytest.mark.parametrize("percent", [65, 65.0, 80, 99.9, 100])
def test_at_or_above_the_warning_share_adds_the_warning(percent):
    shown = int(percent + 0.5)
    assert context_status.status_text(status(percent)) == WARNING.format(shown)


def test_the_warning_text_is_the_agreed_one():
    assert context_status.status_text(status(70)) == \
        "Context 70%: long conversation, replies may get worse. Finish the scene, then /clear."


def test_the_warning_agrees_with_the_rounded_number_shown():
    assert context_status.status_text(status(64.4)) == "Context 64%"
    assert context_status.status_text(status(64.5)) == WARNING.format(65)


@pytest.mark.parametrize("value", ["50", True, False, [50], {"a": 1}, float("nan"), float("inf"), float("-inf")])
def test_a_share_that_is_not_a_number_raises(value):
    with pytest.raises(ValueError, match="used_percentage"):
        context_status.status_text(status(value))


@pytest.mark.parametrize("window", ["x", 5, [1], True])
def test_a_context_window_that_is_not_an_object_raises(window):
    with pytest.raises(ValueError, match="context_window"):
        context_status.status_text({"context_window": window})


# --- run: stdin, stdout, exit code ----------------------------------------------------------------------

def run(data_dir, text):
    out = io.StringIO()
    code = context_status.run(data_dir, io.StringIO(text), out)
    return code, out.getvalue()


def test_run_prints_one_line(data_dir):
    assert run(data_dir, json.dumps(status(30))) == (0, "Context 30%\n")


def test_run_prints_nothing_when_the_share_is_null_or_missing(data_dir):
    assert run(data_dir, json.dumps(status(None))) == (0, "")
    assert run(data_dir, "{}") == (0, "")


@pytest.mark.parametrize("text", ["not json", "", "[1, 2]", '"text"', "5", "null",
                                  json.dumps(status("50")), json.dumps(status(True))])
def test_run_with_a_bad_input_prints_nothing_exits_one_and_logs_it(data_dir, text):
    try:
        assert run(data_dir, text) == (1, "")
        log = storage_log(data_dir)
        assert "status line input is not usable" in log and "Traceback" in log
    finally:
        debuglog.shutdown()


def storage_log(data_dir):
    from bookpractice import storage
    return storage.log_path(data_dir).read_text(encoding="utf-8")


def test_the_module_logs_under_the_package_logger():
    assert context_status.logger.name.startswith(config.LOGGER_NAME + ".")
    assert logging.getLogger(config.LOGGER_NAME) in [context_status.logger, *_parents(context_status.logger)]


def _parents(logger):
    while logger.parent is not None:
        logger = logger.parent
        yield logger


# --- the setting that runs it ---------------------------------------------------------------------------

def test_settings_run_the_status_line_with_the_module():
    settings = json.loads((config.PROJECT_ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
    line = settings["statusLine"]
    assert line["type"] == "command"
    assert line["command"] == ('d="${CLAUDE_PROJECT_DIR:-$PWD}"; PYTHONPATH="$d" "$d"/.venv/bin/python '
                               '-m bookpractice.hooks.context_status')
    assert "hooks" in settings


# The status line docs do not say whether CLAUDE_PROJECT_DIR is set for the status line
# command, so the command falls back to the current folder. Both ways must print the line.
@pytest.mark.parametrize("project_dir_set", [True, False])
def test_settings_command_prints_the_line_with_or_without_the_project_dir_variable(project_dir_set, tmp_path):
    settings = json.loads((config.PROJECT_ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
    env = {key: value for key, value in os.environ.items() if key != "CLAUDE_PROJECT_DIR"}
    if project_dir_set:
        env["CLAUDE_PROJECT_DIR"] = str(config.PROJECT_ROOT)
    cwd = tmp_path if project_dir_set else config.PROJECT_ROOT
    done = subprocess.run(["sh", "-c", settings["statusLine"]["command"]], input='{"context_window":{"used_percentage":12}}',
                          capture_output=True, text=True, env=env, cwd=cwd, timeout=60)
    assert (done.returncode, done.stdout) == (0, "Context 12%\n")
