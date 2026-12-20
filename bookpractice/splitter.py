"""Orchestrates the split: read the EPUB or PDF, build chapters, run checks, write the output.

This file only calls the other modules and decides what to write. It has no
parsing logic of its own.
"""
import logging
from pathlib import Path

from bookpractice import book_file, config, contents_check, sections, storage
from bookpractice.errors import BookError

logger = logging.getLogger(__name__)


def _raise_on_failed_check(results):
    """Stop with a short message naming the first failed check and the chapter in it."""
    for result in results:
        if not result["passed"]:
            raise BookError(f"Check '{result['name']}' failed: {result['detail']}.")


def _refuse_different_book(out_dir, slug, sha256):
    """A folder that already holds another book (different hash) is never overwritten."""
    manifest_path = out_dir / config.BOOK_JSON_NAME
    if not manifest_path.exists():
        return
    existing = storage.read_json(manifest_path)["source_sha256"]
    if existing != sha256:
        logger.debug("slug %s already holds a book with hash %s, new hash is %s", slug, existing, sha256)
        raise BookError(f"A different book with the same title is already split: {slug}.")
    logger.debug("slug %s already holds this same book; outputs will be overwritten", slug)


def _relative_path(folder, number):
    """Path of a chapter's text file inside the book folder, e.g. chapters/01.txt."""
    return f"{folder}/{config.TEXT_FILE_NAME_FORMAT.format(number=number)}"


def _blocks_to_text(blocks):
    """One block per line, with a final newline."""
    return "".join(block.text + "\n" for block in blocks)


def _chapter_record(chapter):
    """The book.json entry of a chapter; it holds the only copy of the file paths."""
    return {
        "number": chapter.number,
        "title": chapter.title,
        "subtitle": chapter.subtitle,
        "text_file": _relative_path(config.CHAPTERS_DIR_NAME, chapter.number),
        "key_lessons_file": (_relative_path(config.KEY_LESSONS_DIR_NAME, chapter.number)
                             if chapter.key_lesson_blocks else None),
        "word_count": chapter.word_count,
    }


def _build_manifest(slug, book, book_path, sha256, chapters, skipped, results):
    """The book.json content: book details, chapter records, skipped sections and check results."""
    return {
        "schema_version": config.SCHEMA_VERSION,
        "slug": slug,
        "title": book.title or Path(book_path).stem,
        "author": book.author,
        "source_file": Path(book_path).name,
        "source_sha256": sha256,
        "chapters": [_chapter_record(chapter) for chapter in chapters],
        "skipped_sections": [{"title": s.title, "reason": s.reason} for s in skipped],
        "checks": results,
    }


def _write_outputs(out_dir, chapters, manifest):
    """Write the files named in the manifest, drop stale ones, then book.json last.

    book.json is written last so its presence means the split finished.
    """
    records = manifest["chapters"]
    for chapter, record in zip(chapters, records):
        storage.write_text_atomic(out_dir / record["text_file"], _blocks_to_text(chapter.text_blocks))
        if record["key_lessons_file"]:
            storage.write_text_atomic(out_dir / record["key_lessons_file"],
                                      _blocks_to_text(chapter.key_lesson_blocks))
    text_names = {Path(record["text_file"]).name for record in records}
    lesson_names = {Path(record["key_lessons_file"]).name for record in records if record["key_lessons_file"]}
    storage.remove_unlisted_files(out_dir / config.CHAPTERS_DIR_NAME, text_names)
    storage.remove_unlisted_files(out_dir / config.KEY_LESSONS_DIR_NAME, lesson_names)
    storage.write_json_atomic(out_dir / config.BOOK_JSON_NAME, manifest)


def split_book(book_path, data_dir):
    """Split an EPUB or a PDF into chapter files under <data_dir>/books/<slug>/.

    Returns the summary that the command line prints. Raises BookError when the
    book cannot be split; nothing is written if any check fails.
    """
    read_book = book_file.reader_for(book_path)
    logger.debug("splitting %s into %s", book_path, data_dir)
    book = read_book(book_path)
    resolved = sections.resolve_toc(book)
    chapters, skipped = sections.build_chapters(book, sections.build_sections(book, resolved))
    results = contents_check.run_checks(resolved, chapters)
    _raise_on_failed_check(results)

    slug = storage.make_slug(book.title, Path(book_path).stem)
    sha256 = storage.sha256_file(book_path)
    out_dir = storage.book_dir(data_dir, slug)
    _refuse_different_book(out_dir, slug, sha256)
    manifest = _build_manifest(slug, book, book_path, sha256, chapters, skipped, results)
    _write_outputs(out_dir, chapters, manifest)
    return {
        "book": slug,
        "chapters": len(chapters),
        "chapters_with_key_lessons": sum(1 for c in chapters if c.key_lesson_blocks),
        "skipped": [s.title for s in skipped],
    }
