import hashlib
import json
import os
from datetime import datetime, timezone

import pytest

from scenework import config, storage
from scenework.errors import BookError


# --- slug -----------------------------------------------------------------------------

@pytest.mark.parametrize("title, expected", [
    ("The Art of Asking Questions", "the-art-of-asking-questions"),
    ("  Hello,   World!!  ", "hello-world"),
    ("A/B: C_D", "a-b-c-d"),
    ("Already-slugged-123", "already-slugged-123"),
    ("---X---", "x"),
])
def test_slug_from_title(title, expected):
    assert storage.make_slug(title, "ignored") == expected


def test_slug_falls_back_to_file_stem_when_title_missing():
    assert storage.make_slug(None, "My Book (2nd)") == "my-book-2nd"


def test_slug_falls_back_when_title_has_no_ascii_letters_or_digits():
    assert storage.make_slug("日本語", "file_stem") == "file-stem"


def test_slug_with_no_usable_name_raises():
    with pytest.raises(BookError, match="no usable title"):
        storage.make_slug("###", "...")


def test_slug_with_empty_title_and_empty_stem_raises():
    with pytest.raises(BookError):
        storage.make_slug("", "")


# --- paths ------------------------------------------------------------------------------

def test_paths_are_built_from_the_data_dir(tmp_path):
    assert storage.log_path(tmp_path) == tmp_path / "logs" / "debug.log"
    assert storage.book_dir(tmp_path, "slug") == tmp_path / "books" / "slug"


# --- sha256 -----------------------------------------------------------------------------------

def test_sha256_of_known_content(tmp_path):
    path = tmp_path / "f"
    path.write_bytes(b"abc")
    assert storage.sha256_file(path) == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def test_sha256_of_content_larger_than_one_chunk(tmp_path):
    data = os.urandom(3 * 1024 * 1024 + 7)
    path = tmp_path / "f"
    path.write_bytes(data)
    assert storage.sha256_file(path) == hashlib.sha256(data).hexdigest()


# --- atomic writes ---------------------------------------------------------------------------------

def test_write_creates_parent_folders_and_content(tmp_path):
    path = tmp_path / "a" / "b" / "f.txt"
    storage.write_text_atomic(path, "héllo\nworld\n")
    assert path.read_text(encoding="utf-8") == "héllo\nworld\n"


def test_write_replaces_existing_file_and_leaves_no_temp_files(tmp_path):
    path = tmp_path / "f.txt"
    storage.write_text_atomic(path, "old")
    storage.write_text_atomic(path, "new")
    assert path.read_text() == "new"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["f.txt"]


def test_failed_write_leaves_old_file_and_no_temp_file(tmp_path, monkeypatch):
    path = tmp_path / "f.txt"
    storage.write_text_atomic(path, "old")

    def boom(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(storage.os, "replace", boom)
    with pytest.raises(OSError):
        storage.write_text_atomic(path, "new")
    assert path.read_text() == "old"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["f.txt"]


def test_failure_while_writing_content_removes_temp_file(tmp_path):
    with pytest.raises(TypeError):
        storage.write_text_atomic(tmp_path / "f.txt", 123)   # a non-string cannot be written
    assert list(tmp_path.iterdir()) == []


def test_write_uses_unix_newlines(tmp_path):
    path = tmp_path / "f.txt"
    storage.write_text_atomic(path, "a\nb\n")
    assert path.read_bytes() == b"a\nb\n"


def test_write_json_round_trips_and_keeps_unicode(tmp_path):
    path = tmp_path / "f.json"
    storage.write_json_atomic(path, {"title": "Don’t", "n": [1, None]})
    assert "Don’t" in path.read_text(encoding="utf-8")
    assert storage.read_json(path) == {"title": "Don’t", "n": [1, None]}


def test_read_json_of_damaged_file_raises_book_error(tmp_path):
    path = tmp_path / "f.json"
    path.write_text("{not json")
    with pytest.raises(BookError, match="A saved file is damaged"):
        storage.read_json(path)


# --- remove_unlisted_files ---------------------------------------------------------------------------------

def test_remove_unlisted_keeps_listed_and_non_txt(tmp_path):
    for name in ("01.txt", "02.txt", "03.txt", "other.json"):
        (tmp_path / name).write_text("x")
    storage.remove_unlisted_files(tmp_path, {"01.txt"})
    assert sorted(p.name for p in tmp_path.iterdir()) == ["01.txt", "other.json"]


def test_remove_unlisted_on_missing_folder_does_nothing(tmp_path):
    storage.remove_unlisted_files(tmp_path / "nope", set())


# --- slug validation, card and recall paths, JSON lines ---------------------------------------


@pytest.mark.parametrize("slug", ["abc", "a-b-c", "123", "a1-b2", "-"])
def test_valid_slugs_are_accepted(slug):
    assert storage.validate_slug(slug) == slug


@pytest.mark.parametrize("slug", ["", "A", "a b", "a_b", "../x", "a/b", "a\n", "é", None, 5])
def test_invalid_slugs_are_rejected(slug):
    with pytest.raises(BookError, match="book name is not valid"):
        storage.validate_slug(slug)


def test_trailing_newline_is_not_a_valid_slug():
    # "$" in a regex also matches before a final newline; a slug must not slip through that way.
    with pytest.raises(BookError):
        storage.validate_slug("abc\n")


def test_book_dir_validates_its_slug(tmp_path):
    with pytest.raises(BookError):
        storage.book_dir(tmp_path, "../x")


def test_book_file_paths(tmp_path):
    root = tmp_path / "books" / "demo"
    assert storage.raw_analyst_path(tmp_path, "demo", 3, 2) == root / "raw" / "analyst-03-a2.json"
    assert storage.raw_recall_path(tmp_path, "demo", 3) == root / "raw" / "recall-03.json"
    assert storage.cards_path(tmp_path, "demo", 3) == root / "cards" / "03.json"
    assert storage.recall_path(tmp_path, "demo", 3) == root / "recall" / "03.json"
    assert storage.checks_log_path(tmp_path, "demo") == root / "checks.jsonl"


def test_append_jsonl_adds_time_and_one_line_per_record(tmp_path):
    path = tmp_path / "sub" / "log.jsonl"
    storage.append_jsonl(path, {"check": "a", "n": 1})
    storage.append_jsonl(path, {"check": "b", "text": "é"})
    lines = path.read_text(encoding="utf-8").splitlines()
    first, second = json.loads(lines[0]), json.loads(lines[1])
    assert (first["check"], first["n"], second["text"]) == ("a", 1, "é")
    stamp = datetime.fromisoformat(first["time"])
    assert stamp.utcoffset().total_seconds() == 0
    assert list(first)[0] == "time"


def test_append_jsonl_keeps_earlier_lines(tmp_path):
    path = tmp_path / "log.jsonl"
    for number in range(3):
        storage.append_jsonl(path, {"n": number})
    assert [json.loads(line)["n"] for line in path.read_text().splitlines()] == [0, 1, 2]


def test_json_file_names_are_built_from_one_suffix(tmp_path):
    assert config.JSON_FILE_SUFFIX == ".json"
    for name_format in (config.RAW_ANALYST_NAME_FORMAT, config.RAW_RECALL_NAME_FORMAT,
                        config.CHAPTER_JSON_NAME_FORMAT):
        assert name_format.endswith(config.JSON_FILE_SUFFIX)
    assert config.BOOK_JSON_NAME == "book" + config.JSON_FILE_SUFFIX


def test_supersede_moves_the_file_with_a_utc_stamp_and_keeps_its_content(tmp_path):
    book = tmp_path / "book"
    source = book / "raw" / "analyst-02-a1.json"
    source.parent.mkdir(parents=True)
    source.write_text("agent output")
    target = storage.supersede(source, book)
    assert not source.exists() and target.read_text() == "agent output"
    assert target.parent == book / "superseded"
    stamp, _, name = target.name.partition("-")
    assert name == "raw--analyst-02-a1.json"
    parsed = datetime.strptime(stamp, "%Y%m%dT%H%M%S%f")
    assert abs((datetime.now(timezone.utc).replace(tzinfo=None) - parsed).total_seconds()) < 60


def test_files_with_the_same_name_in_different_folders_get_different_superseded_names(tmp_path):
    for folder in ("cards", "recall"):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "02.json").write_text(folder)
    names = [storage.supersede(tmp_path / folder / "02.json", tmp_path).name.partition("-")[2]
             for folder in ("cards", "recall")]
    assert names == ["cards--02.json", "recall--02.json"]


def test_supersede_of_a_missing_file_does_nothing(tmp_path):
    assert storage.supersede(tmp_path / "nope.json", tmp_path) is None
    assert not (tmp_path / "superseded").exists()


def test_supersede_does_not_move_folders(tmp_path):
    folder = tmp_path / "raw"
    folder.mkdir()
    assert storage.supersede(folder, tmp_path) is None and folder.exists()


def test_supersede_never_overwrites_a_file_that_has_the_same_name(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "_utc_stamp", lambda: "20260101T000000000000")
    moved = []
    for content in ("first", "second", "third"):
        source = tmp_path / "f.json"
        source.write_text(content)
        moved.append(storage.supersede(source, tmp_path))
    assert [p.name for p in moved] == ["20260101T000000000000-f.json", "20260101T000000000000-1-f.json",
                                        "20260101T000000000000-2-f.json"]
    assert [p.read_text() for p in moved] == ["first", "second", "third"]


def test_supersede_keeps_every_earlier_superseded_file(tmp_path):
    for content in ("one", "two"):
        source = tmp_path / "f.json"
        source.write_text(content)
        storage.supersede(source, tmp_path)
    assert sorted(p.read_text() for p in (tmp_path / "superseded").iterdir()) == ["one", "two"]


def test_raw_analyst_paths_lists_all_attempts_of_one_chapter_only(tmp_path):
    raw = tmp_path / "books" / "demo" / "raw"
    raw.mkdir(parents=True)
    for name in ("analyst-02-a1.json", "analyst-02-a3.json", "analyst-20-a1.json", "analyst-03-a1.json",
                 "recall-02.json"):
        (raw / name).write_text("x")
    assert [p.name for p in storage.raw_analyst_paths(tmp_path, "demo", 2)] == [
        "analyst-02-a1.json", "analyst-02-a3.json"]
    assert storage.raw_analyst_paths(tmp_path, "demo", 9) == []
    assert storage.raw_analyst_paths(tmp_path / "other", "demo", 2) == []


def test_read_book_manifest_of_missing_book(tmp_path):
    with pytest.raises(BookError, match="No split book found with the name demo"):
        storage.read_book_manifest(tmp_path, "demo")


def test_find_chapter_record():
    manifest = {"chapters": [{"number": 1}, {"number": 2, "x": 1}]}
    assert storage.find_chapter_record(manifest, 2) == {"number": 2, "x": 1}
    with pytest.raises(BookError, match="has no chapter 3"):
        storage.find_chapter_record(manifest, 3)


# --- profile, ranking and card file helpers ---------------------------------------------

def test_profile_and_ranking_paths(tmp_path):
    folder = tmp_path / "books" / "demo"
    assert storage.profile_path(tmp_path) == tmp_path / "profile.json"
    assert storage.ranking_path(tmp_path, "demo") == folder / "ranking.json"
    assert storage.raw_ranking_path(tmp_path, "demo", 2) == folder / "raw" / "ranking-a2.json"


def test_raw_ranking_paths_lists_every_attempt_and_nothing_else(tmp_path):
    raw = storage.book_dir(tmp_path, "demo") / "raw"
    raw.mkdir(parents=True)
    for name in ("ranking-a1.json", "ranking-a3.json", "analyst-01-a1.json", "recall-01.json"):
        (raw / name).write_text("{}")
    assert [p.name for p in storage.raw_ranking_paths(tmp_path, "demo")] == ["ranking-a1.json", "ranking-a3.json"]


def test_raw_ranking_paths_of_a_book_without_a_raw_folder_is_empty(tmp_path):
    assert storage.raw_ranking_paths(tmp_path, "demo") == []


def test_card_file_paths_are_in_name_order_and_json_only(tmp_path):
    cards = storage.book_dir(tmp_path, "demo") / "cards"
    cards.mkdir(parents=True)
    for name in ("10.json", "02.json", "notes.txt", "01.json"):
        (cards / name).write_text("{}")
    assert [p.name for p in storage.card_file_paths(tmp_path, "demo")] == ["01.json", "02.json", "10.json"]


def _files(tmp_path, contents):
    """Write each (name, bytes) pair under tmp_path and return the paths."""
    paths = []
    for name, data in contents:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(data)
        paths.append(tmp_path / name)
    return paths


def test_sha256_files_is_the_same_for_the_same_files_and_changes_with_content_or_order(tmp_path):
    first, second = _files(tmp_path, [("a.json", b"abc"), ("b.json", b"def")])
    same = storage.sha256_files([first, second])
    assert storage.sha256_files([first, second]) == same
    assert storage.sha256_files([second, first]) != same
    second.write_bytes(b"deg")
    assert storage.sha256_files([first, second]) != same


def test_sha256_files_changes_when_bytes_move_from_one_file_to_the_next(tmp_path):
    one = storage.sha256_files(_files(tmp_path / "x", [("a.json", b"ab"), ("b.json", b"c")]))
    two = storage.sha256_files(_files(tmp_path / "y", [("a.json", b"a"), ("b.json", b"bc")]))
    assert one != two


def test_sha256_files_changes_when_a_file_is_renamed(tmp_path):
    one = storage.sha256_files(_files(tmp_path / "x", [("01.json", b"same")]))
    two = storage.sha256_files(_files(tmp_path / "y", [("02.json", b"same")]))
    assert one != two


def test_sha256_files_of_no_files_is_a_fixed_value(tmp_path):
    assert storage.sha256_files([]) == hashlib.sha256(b"").hexdigest()


def test_sha256_file_still_hashes_the_content_only(tmp_path):
    [path] = _files(tmp_path, [("a.json", b"abc")])
    assert storage.sha256_file(path) == hashlib.sha256(b"abc").hexdigest()


def test_move_file_moves_and_creates_the_folder(tmp_path):
    source = tmp_path / "a.txt"
    source.write_text("one")
    storage.move_file(source, tmp_path / "new" / "b.txt")
    assert not source.exists() and (tmp_path / "new" / "b.txt").read_text() == "one"


def test_move_file_never_overwrites_a_kept_file(tmp_path):
    from scenework.errors import BookError
    source, target = tmp_path / "a.txt", tmp_path / "b.txt"
    source.write_text("new")
    target.write_text("kept")
    with pytest.raises(BookError, match="will not be overwritten"):
        storage.move_file(source, target)
    assert source.read_text() == "new" and target.read_text() == "kept"


# --- write_text_new -----------------------------------------------------------------------------------------

def test_write_text_new_creates_the_file_and_its_folder_and_leaves_no_temporary_file(tmp_path):
    target = tmp_path / "a" / "b.json"
    storage.write_text_new(target, "text é")
    assert target.read_text(encoding="utf-8") == "text é" and [p.name for p in target.parent.iterdir()] == ["b.json"]


def test_write_text_new_never_replaces_an_existing_file(tmp_path):
    target = tmp_path / "b.json"
    target.write_text("first")
    with pytest.raises(FileExistsError):
        storage.write_text_new(target, "second")
    assert target.read_text() == "first" and [p.name for p in tmp_path.iterdir()] == ["b.json"]


def test_write_text_new_refuses_a_link_that_points_nowhere(tmp_path):
    target = tmp_path / "b.json"
    os.symlink(tmp_path / "missing", target)
    with pytest.raises(FileExistsError):
        storage.write_text_new(target, "x")
    assert not (tmp_path / "missing").exists()


# --- append_jsonl_many ----------------------------------------------------------------------------------------

def test_append_jsonl_many_writes_every_record_in_one_write_with_one_time(tmp_path, monkeypatch):
    import builtins
    path = tmp_path / "sub" / "log.jsonl"
    writes = []
    real_open = builtins.open

    class Spy:
        def __init__(self, handle):
            self.handle = handle

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return self.handle.__exit__(*exc)

        def write(self, text):
            writes.append(text)
            return self.handle.write(text)

    monkeypatch.setattr(builtins, "open", lambda *a, **k: Spy(real_open(*a, **k)))
    storage.append_jsonl_many(path, [{"a": 1}, {"b": "é"}])
    monkeypatch.undo()
    assert len(writes) == 1 and writes[0].count("\n") == 2
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert [{k: v for k, v in line.items() if k != "time"} for line in lines] == [{"a": 1}, {"b": "é"}]
    assert lines[0]["time"] == lines[1]["time"]


def test_append_jsonl_many_adds_to_an_existing_file_and_an_empty_list_changes_nothing(tmp_path):
    path = tmp_path / "log.jsonl"
    storage.append_jsonl(path, {"a": 1})
    storage.append_jsonl_many(path, [])
    storage.append_jsonl_many(path, [{"b": 2}])
    assert [json.loads(line)["a" if "a" in line else "b"] for line in path.read_text().splitlines()] == [1, 2]
