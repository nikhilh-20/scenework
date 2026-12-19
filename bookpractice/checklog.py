"""Writes to a book's checks.jsonl: check results and the files that a newer run replaced."""
import logging

from bookpractice import config, storage

logger = logging.getLogger(__name__)


def log_check(data_dir, slug, check, **fields):
    """Append one record to the book's checks.jsonl. "check" names the kind of record."""
    storage.append_jsonl(storage.checks_log_path(data_dir, slug), {"check": check, **fields})


def supersede_and_log(data_dir, slug, paths, **context):
    """Move each existing file to superseded/ and log each move. Returns how many moved.

    context holds the fields (for example chapter and attempt) that are
    written into every record of this call.
    """
    paths = list(paths)
    moved = 0
    for path in paths:
        target = storage.supersede(path, storage.book_dir(data_dir, slug))
        if target is not None:
            moved += 1
            log_check(data_dir, slug, config.CHECK_FILE_SUPERSEDED, **context,
                      old_path=str(path), new_path=str(target))
    logger.debug("superseded %d of %d files for %s", moved, len(paths), slug)
    return moved
