"""File and state operations: paths, atomic writes, JSON, JSON-lines logs, hashing and the book slug."""
import hashlib
import json
import logging
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from scenework import config
from scenework.errors import BookError

logger = logging.getLogger(__name__)

_HASH_CHUNK_BYTES = 1024 * 1024


def log_path(data_dir):
    """Where the debug log lives for a data folder."""
    return Path(data_dir) / config.LOGS_DIR_NAME / config.LOG_FILE_NAME


def validate_slug(slug):
    """Return the slug if it is only lowercase letters, digits and '-'; otherwise raise BookError.

    Every path under a book folder is built from a slug, so this keeps a
    slug such as "../x" from pointing outside the books folder.
    """
    if not isinstance(slug, str) or not re.fullmatch(config.SLUG_PATTERN, slug):
        raise BookError(f"The book name is not valid: {slug!r}.")
    return slug


def book_dir(data_dir, slug):
    """The output folder of one book. The slug is validated first."""
    return Path(data_dir) / config.BOOKS_DIR_NAME / validate_slug(slug)


def raw_analyst_path(data_dir, slug, chapter, attempt):
    """Where the main session writes the analyst's reply for one chapter and attempt."""
    name = config.RAW_ANALYST_NAME_FORMAT.format(chapter=chapter, attempt=attempt)
    return book_dir(data_dir, slug) / config.RAW_DIR_NAME / name


def raw_recall_path(data_dir, slug, chapter):
    """Where the main session writes the recall-checker's reply for one chapter."""
    name = config.RAW_RECALL_NAME_FORMAT.format(chapter=chapter)
    return book_dir(data_dir, slug) / config.RAW_DIR_NAME / name


def cards_path(data_dir, slug, chapter):
    """The accepted cards of one chapter."""
    name = config.CHAPTER_JSON_NAME_FORMAT.format(chapter=chapter)
    return book_dir(data_dir, slug) / config.CARDS_DIR_NAME / name


def recall_path(data_dir, slug, chapter):
    """The recall result of one chapter."""
    name = config.CHAPTER_JSON_NAME_FORMAT.format(chapter=chapter)
    return book_dir(data_dir, slug) / config.RECALL_DIR_NAME / name


def checks_log_path(data_dir, slug):
    """The append-only log of every check result of a book."""
    return book_dir(data_dir, slug) / config.CHECKS_LOG_NAME


def profile_path(data_dir):
    """The user's profile: one file for all books."""
    return Path(data_dir) / config.PROFILE_FILE_NAME


def resume_path(data_dir):
    """The text of the user's resume (optional): one file for all books."""
    return Path(data_dir) / config.RESUME_FILE_NAME


def raw_ranking_path(data_dir, slug, attempt):
    """Where the main session writes the ranker's reply for one attempt."""
    name = config.RAW_RANKING_NAME_FORMAT.format(attempt=attempt)
    return book_dir(data_dir, slug) / config.RAW_DIR_NAME / name


def raw_ranking_paths(data_dir, slug):
    """Every ranker reply file that exists for the book, for all attempts."""
    return sorted((book_dir(data_dir, slug) / config.RAW_DIR_NAME).glob(config.RAW_RANKING_NAME_PATTERN))


def ranking_path(data_dir, slug):
    """The accepted ranking of a book."""
    return book_dir(data_dir, slug) / config.RANKING_JSON_NAME


def raw_focus_path(data_dir, slug, attempt):
    """Where the hook saves the focus matcher's reply for one attempt."""
    name = config.RAW_FOCUS_NAME_FORMAT.format(attempt=attempt)
    return book_dir(data_dir, slug) / config.RAW_DIR_NAME / name


def raw_focus_paths(data_dir, slug):
    """Every focus matcher reply file that exists for the book, for all attempts."""
    return sorted((book_dir(data_dir, slug) / config.RAW_DIR_NAME).glob(config.RAW_FOCUS_NAME_PATTERN))


def focus_path(data_dir, slug):
    """The accepted focus of a book: the cards that fit the situation the user asked to practise."""
    return book_dir(data_dir, slug) / config.FOCUS_JSON_NAME


def card_file_paths(data_dir, slug):
    """Every accepted cards file of the book, in name order."""
    return sorted((book_dir(data_dir, slug) / config.CARDS_DIR_NAME).glob(f"*{config.JSON_FILE_SUFFIX}"))


def voice_settings_path(data_dir):
    """The file that says whether the partner's lines are read aloud: one file for all books."""
    return Path(data_dir) / config.VOICE_SETTINGS_FILE_NAME


def voices_dir(data_dir):
    """The folder of the voice model and the speaker's working files."""
    return Path(data_dir) / config.VOICES_DIR_NAME


def voice_model_path(data_dir):
    """The voice model file (its .json settings file sits next to it)."""
    return voices_dir(data_dir) / (config.VOICE_NAME + config.VOICE_MODEL_SUFFIX)


def voice_model_config_path(data_dir):
    """The settings file that belongs to the voice model: the model's path plus the JSON suffix."""
    return voices_dir(data_dir) / (config.VOICE_NAME + config.VOICE_MODEL_SUFFIX + config.JSON_FILE_SUFFIX)


def speaker_pid_path(data_dir):
    """The file that holds the process id of the speaker while it runs."""
    return voices_dir(data_dir) / config.SPEAKER_PID_FILE_NAME


def speech_wav_path(data_dir):
    """The sound file the speaker writes and then plays."""
    return voices_dir(data_dir) / config.SPEECH_WAV_FILE_NAME


def spoken_state_path(data_dir):
    """The file that says how many lines of the active scene's transcript have been spoken."""
    return voices_dir(data_dir) / config.SPOKEN_STATE_FILE_NAME


def utc_now_iso():
    """The current UTC time as an ISO 8601 string with whole seconds."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def validate_scene_id(scene_id):
    """Return the scene id if it has the form sYYYYMMDD-HHMMSS-xxxx; otherwise raise BookError.

    Scene file names are built from the id, so this keeps an id such as
    "../x" from pointing outside the scenes folder.
    """
    if not isinstance(scene_id, str) or not re.fullmatch(config.SCENE_ID_PATTERN, scene_id):
        raise BookError(f"The scene id is not valid: {scene_id!r}.")
    return scene_id


def scenes_dir(data_dir, slug):
    """The folder of one book's scene files (state, key, brief, transcript, grade)."""
    return book_dir(data_dir, slug) / config.SCENES_DIR_NAME


def _scene_file(data_dir, slug, scene_id, suffix):
    """The path of one file of a scene, named by the scene id and the file kind."""
    return scenes_dir(data_dir, slug) / (validate_scene_id(scene_id) + suffix)


def scene_state_path(data_dir, slug, scene_id):
    """The state file of a scene."""
    return _scene_file(data_dir, slug, scene_id, config.SCENE_STATE_SUFFIX)


def scene_key_path(data_dir, slug, scene_id):
    """The answer key of a scene: the card, the setting and earlier scenes."""
    return _scene_file(data_dir, slug, scene_id, config.SCENE_KEY_SUFFIX)


def scene_brief_path(data_dir, slug, scene_id):
    """The brief that the scenario writer writes for a scene."""
    return _scene_file(data_dir, slug, scene_id, config.SCENE_BRIEF_SUFFIX)


def scene_transcript_path(data_dir, slug, scene_id):
    """The transcript of a scene, one JSON line per line spoken."""
    return _scene_file(data_dir, slug, scene_id, config.SCENE_TRANSCRIPT_SUFFIX)


def raw_brief_path(data_dir, slug, scene_id, attempt):
    """Where a brief that failed its check is kept, for one attempt."""
    name = config.RAW_BRIEF_NAME_FORMAT.format(scene_id=validate_scene_id(scene_id), attempt=attempt)
    return book_dir(data_dir, slug) / config.RAW_DIR_NAME / name


def scene_state_paths(data_dir, slug):
    """The state file of every scene of the book, in scene id order (oldest first)."""
    return sorted(scenes_dir(data_dir, slug).glob(f"*{config.SCENE_STATE_SUFFIX}"))


def scene_grade_path(data_dir, slug, scene_id):
    """The accepted grade of a scene."""
    return _scene_file(data_dir, slug, scene_id, config.SCENE_GRADE_SUFFIX)


def raw_grade_path(data_dir, slug, scene_id, attempt):
    """Where the judge's reply for one scene and attempt is saved."""
    name = config.RAW_GRADE_NAME_FORMAT.format(scene_id=validate_scene_id(scene_id), attempt=attempt)
    return book_dir(data_dir, slug) / config.RAW_DIR_NAME / name


def scene_ideal_path(data_dir, slug, scene_id):
    """The accepted ideal conversation of a scene."""
    return _scene_file(data_dir, slug, scene_id, config.SCENE_IDEAL_SUFFIX)


def raw_ideal_path(data_dir, slug, scene_id, attempt):
    """Where the ideal writer's reply for one scene and attempt is saved."""
    name = config.RAW_IDEAL_NAME_FORMAT.format(scene_id=validate_scene_id(scene_id), attempt=attempt)
    return book_dir(data_dir, slug) / config.RAW_DIR_NAME / name


def raw_ideal_transcript_path(data_dir, slug, scene_id, attempt):
    """The ideal conversation written as a transcript, for the judge to read."""
    name = config.RAW_IDEAL_TRANSCRIPT_NAME_FORMAT.format(scene_id=validate_scene_id(scene_id), attempt=attempt)
    return book_dir(data_dir, slug) / config.RAW_DIR_NAME / name


def raw_ideal_grade_path(data_dir, slug, scene_id, attempt):
    """Where the judge's reply on an ideal conversation is saved."""
    name = config.RAW_IDEAL_GRADE_NAME_FORMAT.format(scene_id=validate_scene_id(scene_id), attempt=attempt)
    return book_dir(data_dir, slug) / config.RAW_DIR_NAME / name


def usage_log_path(data_dir):
    """The log of tokens used by each subagent run and each roleplay."""
    return Path(data_dir) / config.LOGS_DIR_NAME / config.USAGE_LOG_NAME


def history_path(data_dir, slug):
    """The append-only practice history of a book."""
    return book_dir(data_dir, slug) / config.HISTORY_LOG_NAME


def active_scene_path(data_dir):
    """The one scene being played now. The file exists only while a scene is active."""
    return Path(data_dir) / config.ACTIVE_SCENE_FILE_NAME


def pending_brief_path(data_dir):
    """Names the one brief file that the scenario writer may write."""
    return Path(data_dir) / config.PENDING_BRIEF_FILE_NAME


def find_scene_book(data_dir, scene_id):
    """The slug of the book that holds the scene, found by its state file. An unknown scene is a BookError."""
    validate_scene_id(scene_id)
    books = Path(data_dir) / config.BOOKS_DIR_NAME
    for folder in sorted(books.iterdir()) if books.is_dir() else []:
        if folder.is_dir() and scene_state_path(data_dir, folder.name, scene_id).is_file():
            return folder.name
    raise BookError(f"No scene found with the id {scene_id}.")


def move_file(source, target):
    """Move a file to a new path in one step. The target's folder is created if needed.

    A file that already exists at the target is never overwritten: kept agent
    output must stay as it was written, so this raises BookError instead.
    """
    target = Path(target)
    if target.exists():
        raise BookError(f"A kept file already exists and will not be overwritten: {target}.")
    target.parent.mkdir(parents=True, exist_ok=True)
    os.replace(source, target)
    logger.debug("moved %s -> %s", source, target)


def append_jsonl(path, record):
    """Append one JSON line holding the record plus a UTC "time" field."""
    append_jsonl_many(path, [record])


def append_jsonl_many(path, records):
    """Append one JSON line for each record (each with a UTC "time" field) in a single write.

    The lines are joined first and written with one call, so a failure cannot leave only some of
    them in the file (the two grade records of a pair scene must not be split).
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    now = utc_now_iso()
    text = "".join(json.dumps({"time": now, **record}, ensure_ascii=False) + "\n" for record in records)
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    logger.debug("appended %d record(s) to %s", len(records), path)


def read_book_manifest(data_dir, slug):
    """Read a book's book.json; a book that was never split is a BookError."""
    path = book_dir(data_dir, slug) / config.BOOK_JSON_NAME
    if not path.is_file():
        raise BookError(f"No split book found with the name {slug}.")
    return read_json(path)


def find_chapter_record(manifest, chapter):
    """The chapter's entry in book.json, or a BookError if the book has no such chapter."""
    for record in manifest["chapters"]:
        if record["number"] == chapter:
            return record
    raise BookError(f"The book has no chapter {chapter}.")


def _digest_and_size(path):
    """SHA-256 hex digest and byte length of a file, read in chunks so a large file is not held in memory."""
    digest = hashlib.sha256()
    size = 0
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(_HASH_CHUNK_BYTES), b""):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def sha256_file(path):
    """Hash a file in chunks so a large book is never held in memory twice."""
    return _digest_and_size(path)[0]


def sha256_files(paths):
    """One hash over a list of files: each file's name, byte length and content hash, in the order given.

    Hashing only the joined bytes would give the same result when bytes move from
    one file to the next, or when a file is renamed; including the name and the
    length makes the hash change in both cases.
    """
    outer = hashlib.sha256()
    for path in paths:
        content_hash, size = _digest_and_size(path)
        outer.update(f"{Path(path).name}\0{size}\0{content_hash}\n".encode("utf-8"))
    return outer.hexdigest()


def _slugify(text):
    """Lowercase, turn every run of non [a-z0-9] characters into one '-', strip the ends."""
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def make_slug(title, fallback_name):
    """Build the book folder name from the title, else from the file stem."""
    for source in (title, fallback_name):
        slug = _slugify(source) if source else ""
        if slug:
            return slug
    raise BookError("The book has no usable title to name its folder.")


def write_text_atomic(path, text):
    """Write a file so a reader never sees half of it.

    The text goes to a temporary file in the same folder first. os.replace then
    swaps it in as one step. On any failure the temporary file is removed.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
    except BaseException:
        if os.path.exists(temp_name):
            os.unlink(temp_name)
        raise
    logger.debug("wrote file %s (%d characters)", path, len(text))


def write_text_new(path, text):
    """Write a file only if nothing exists at the path, and never replace anything.

    The text goes to a temporary file first. os.link then gives it the final
    name in one step and fails with FileExistsError when the name is taken
    (also by a link that points nowhere), so two writers cannot both succeed
    and an existing file is never overwritten. The temporary file is always removed.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.link(temp_name, path)
    finally:
        os.unlink(temp_name)
    logger.debug("wrote new file %s (%d characters)", path, len(text))


def write_json_new(path, data):
    """Write data as readable UTF-8 JSON only if nothing exists at the path (see write_text_new)."""
    write_text_new(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def write_json_atomic(path, data):
    """Write data as readable UTF-8 JSON, with the same all-or-nothing guarantee as text files."""
    write_text_atomic(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def read_json(path):
    """Read a JSON file. A damaged file is reported to the user, not guessed at."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        logger.debug("damaged JSON file %s: %s", path, error)
        raise BookError(f"A saved file is damaged: {path}.") from error


def _utc_stamp():
    """The current UTC time as YYYYmmddTHHMMSSffffff, used in superseded file names."""
    return datetime.now(timezone.utc).strftime(config.SUPERSEDED_TIME_FORMAT)


def _unused_superseded_path(folder, name):
    """A path in the folder that does not exist yet: <stamp>-<name>, or <stamp>-<n>-<name> on a clash."""
    stamp = _utc_stamp()
    candidate = folder / f"{stamp}-{name}"
    counter = 1
    while candidate.exists():
        candidate = folder / f"{stamp}-{counter}-{name}"
        counter += 1
    return candidate


def supersede(path, book_folder):
    """Move a file that a newer run replaces into <book folder>/superseded/.

    Agent output is never deleted, so any card or grade can be traced back.
    The new name is <UTC time>-<path inside the book folder with "/" replaced
    by "--">, for example 20260101T000000000000-cards--02.json, so files of the
    same name in different folders stay apart. A name that is already taken
    gets a counter, so an earlier superseded file is never overwritten.
    Returns the new path, or None if there was no file to move.
    """
    path = Path(path)
    if not path.is_file():
        return None
    folder = Path(book_folder) / config.SUPERSEDED_DIR_NAME
    folder.mkdir(parents=True, exist_ok=True)
    relative = path.relative_to(book_folder).as_posix().replace("/", config.SUPERSEDED_PATH_SEPARATOR)
    target = _unused_superseded_path(folder, relative)
    os.replace(path, target)
    logger.debug("superseded %s -> %s", path, target)
    return target


def raw_analyst_paths(data_dir, slug, chapter):
    """Every analyst reply file that exists for the chapter, for all attempts."""
    name_pattern = config.RAW_ANALYST_NAME_FORMAT.format(chapter=chapter, attempt="*")
    return sorted((book_dir(data_dir, slug) / config.RAW_DIR_NAME).glob(name_pattern))


def remove_unlisted_files(folder, keep_names):
    """Delete text files in a folder that are not in keep_names.

    A re-run can produce fewer chapter or key-lesson files than an earlier run;
    this removes the old ones so the folder matches book.json.
    """
    folder = Path(folder)
    if not folder.is_dir():
        return
    for item in folder.glob(f"*{config.TEXT_FILE_SUFFIX}"):
        if item.name not in keep_names:
            item.unlink()
            logger.debug("removed stale file %s", item)
