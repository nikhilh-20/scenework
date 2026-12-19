"""Reports which books are split, and what exists for one split book (files per chapter, the profile,
the ranking), so the skill can see what is left to do."""
import logging
from pathlib import Path

from bookpractice import config, profile, ranking, storage

logger = logging.getLogger(__name__)


def _absolute(book_folder, relative):
    """Absolute path of a file named in book.json, or None when the book has no such file."""
    return str((book_folder / relative).resolve()) if relative else None


def _chapter_status(data_dir, slug, book_folder, record):
    """One chapter's entry: its files and whether its cards and recall result exist."""
    number = record["number"]
    return {
        "number": number,
        "text_file": _absolute(book_folder, record["text_file"]),
        "key_lessons_file": _absolute(book_folder, record["key_lessons_file"]),
        "cards": storage.cards_path(data_dir, slug, number).is_file(),
        "recall": storage.recall_path(data_dir, slug, number).is_file(),
    }


def status(data_dir, slug):
    """What exists for every chapter of the book, whether the profile is valid, and the ranking's state."""
    manifest = storage.read_book_manifest(data_dir, slug)
    book_folder = storage.book_dir(data_dir, slug)
    chapters = [_chapter_status(data_dir, slug, book_folder, record) for record in manifest["chapters"]]
    logger.debug("status of %s: %d chapters", slug, len(chapters))
    return {"book": slug, "chapters": chapters, "profile": profile.is_valid(data_dir),
            "ranking": ranking.ranking_state(data_dir, slug)}


def list_books(data_dir):
    """The slug and title of every split book (a folder under books/ that has a book.json), sorted by slug.

    A folder without a book.json is not a split book and is left out.
    """
    books_dir = Path(data_dir) / config.BOOKS_DIR_NAME
    folders = sorted(books_dir.iterdir()) if books_dir.is_dir() else []
    books = [{"slug": folder.name, "title": storage.read_json(folder / config.BOOK_JSON_NAME)["title"]}
             for folder in folders if (folder / config.BOOK_JSON_NAME).is_file()]
    logger.debug("%d split books", len(books))
    return {"books": books}
