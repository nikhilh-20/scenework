"""Debug logging: every module logs to one file under the data folder."""
import logging
import os

from bookpractice import config, storage

# A library logger with no handler would print records through Python's
# last-resort handler (including tracebacks) on stderr. The null handler stops that.
logging.getLogger(config.LOGGER_NAME).addHandler(logging.NullHandler())

# pypdf reports problems in damaged files as log warnings. With no handler they would reach
# Python's last-resort handler and print on stderr, where the user would see them. Its logger
# does not pass records on to the root logger and only ever writes to the debug file.
_pypdf_logger = logging.getLogger(config.PYPDF_LOGGER_NAME)
_pypdf_logger.addHandler(logging.NullHandler())
_pypdf_logger.propagate = False


def _find_handler(logger):
    """The debug-file handler installed on the logger, or None."""
    for handler in logger.handlers:
        if handler.get_name() == config.LOG_HANDLER_NAME:
            return handler
    return None


def setup(data_dir):
    """Send DEBUG logs to <data_dir>/logs/debug.log.

    Calling it again for the same file does nothing, so the log never doubles.
    Calling it for a different data folder moves the handler to the new file.
    """
    logger = logging.getLogger(config.LOGGER_NAME)
    path = storage.log_path(data_dir)
    existing = _find_handler(logger)
    if existing is not None:
        if existing.baseFilename == os.path.abspath(path):
            return
        shutdown()
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.set_name(config.LOG_HANDLER_NAME)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logger.addHandler(handler)
    _pypdf_logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    logger.debug("debug log started at %s", path)


def shutdown():
    """Remove and close the file handler, if one is installed."""
    logger = logging.getLogger(config.LOGGER_NAME)
    handler = _find_handler(logger)
    if handler is not None:
        logger.removeHandler(handler)
        _pypdf_logger.removeHandler(handler)
        handler.close()
