import logging

from bookpractice import config, debuglog, storage


def file_handlers():
    return [h for h in logging.getLogger(config.LOGGER_NAME).handlers if h.get_name() == config.LOG_HANDLER_NAME]


def test_setup_creates_log_file_and_writes_debug_records(data_dir):
    debuglog.setup(data_dir)
    logging.getLogger("bookpractice.something").debug("hello debug")
    for handler in file_handlers():
        handler.flush()
    assert "hello debug" in storage.log_path(data_dir).read_text()


def test_setup_twice_adds_one_handler_and_does_not_duplicate_lines(data_dir):
    debuglog.setup(data_dir)
    debuglog.setup(data_dir)
    assert len(file_handlers()) == 1
    logging.getLogger("bookpractice.x").debug("only-once-marker")
    assert storage.log_path(data_dir).read_text().count("only-once-marker") == 1


def test_setup_for_another_folder_moves_the_handler(tmp_path):
    debuglog.setup(tmp_path / "one")
    debuglog.setup(tmp_path / "two")
    assert len(file_handlers()) == 1
    logging.getLogger("bookpractice.x").debug("moved-marker")
    assert "moved-marker" not in storage.log_path(tmp_path / "one").read_text()
    assert "moved-marker" in storage.log_path(tmp_path / "two").read_text()


def test_shutdown_removes_handler_and_is_safe_to_repeat(data_dir):
    debuglog.setup(data_dir)
    debuglog.shutdown()
    debuglog.shutdown()
    assert file_handlers() == []


def test_log_level_is_debug(data_dir):
    debuglog.setup(data_dir)
    assert logging.getLogger(config.LOGGER_NAME).level == logging.DEBUG


# --- pypdf warnings go to the debug file only ----------------------------------------------------------------

def test_pypdf_warnings_do_not_reach_stderr_even_without_a_debug_file(capsys):
    logging.getLogger("pypdf._reader").warning("incorrect startxref pointer(1)")
    assert capsys.readouterr().err == ""


def test_the_pypdf_logger_does_not_pass_records_to_the_root_logger():
    assert logging.getLogger(config.PYPDF_LOGGER_NAME).propagate is False


def test_pypdf_warnings_are_written_to_the_debug_file(data_dir):
    debuglog.setup(data_dir)
    logging.getLogger("pypdf._reader").warning("incorrect startxref pointer(1)")
    for handler in file_handlers():
        handler.flush()
    assert "incorrect startxref pointer(1)" in storage.log_path(data_dir).read_text()


def test_shutdown_stops_pypdf_records_from_reaching_the_file(data_dir):
    debuglog.setup(data_dir)
    debuglog.shutdown()
    logging.getLogger("pypdf._reader").warning("after-shutdown-marker")
    assert "after-shutdown-marker" not in storage.log_path(data_dir).read_text()
    assert [h for h in logging.getLogger(config.PYPDF_LOGGER_NAME).handlers
            if h.get_name() == config.LOG_HANDLER_NAME] == []
