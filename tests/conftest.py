import pytest

from bookpractice import debuglog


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
