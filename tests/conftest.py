import pytest

from scenework import debuglog


@pytest.fixture(autouse=True)
def _close_debug_log():
    """Every test starts and ends with no log file handler installed."""
    debuglog.shutdown()
    yield
    debuglog.shutdown()


@pytest.fixture
def data_dir(tmp_path):
    return tmp_path / "data"


@pytest.fixture
def epub_path(tmp_path):
    return tmp_path / "book.epub"


@pytest.fixture(autouse=True)
def _no_session_id_variable(monkeypatch):
    """Tests run with no Claude Code session id, even when the test run itself is started by Claude Code.

    A scene started in a test then has no owner and applies to every session, unless the test sets the variable.
    """
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
