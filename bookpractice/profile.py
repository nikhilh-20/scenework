"""Reads and checks the user's profile: the three answers in data/profile.json, given once,
and the optional resume text in data/resume.txt."""
import logging

from bookpractice import config, jsonstrict, resume, storage
from bookpractice.errors import SchemaError
from bookpractice.schema_rules import check_exact_keys, check_text

logger = logging.getLogger(__name__)


def _profile_problems(profile):
    """Every problem of the profile: keys that are not exactly the three answers, and bad answers."""
    problems = check_exact_keys(profile, config.PROFILE_FIELDS, "profile")
    for field in config.PROFILE_FIELDS:
        if field in profile:
            problems.extend(check_text(profile[field], f"profile {field}", config.PROFILE_FIELD_MAX_CHARS[field]))
    return problems


def load_profile(data_dir):
    """Return the profile as a dict, or raise SchemaError listing every problem.

    A missing, empty or damaged file, a missing or extra key, and an answer that
    is not text, is empty, or is too long are all rejected. Nothing is repaired.
    """
    path = storage.profile_path(data_dir)
    profile = jsonstrict.load_object(path)
    problems = _profile_problems(profile)
    if problems:
        logger.debug("profile %s rejected with %d problems", path, len(problems))
        raise SchemaError(problems)
    return profile


def has_resume(data_dir):
    """True if the user has saved a resume (data/resume.txt exists)."""
    return storage.resume_path(data_dir).is_file()


def profile_text_values(data_dir):
    """The three answers in the order they are asked, then the resume text if there is one.

    Quote checks search these, so a quote from the ranker or the scenario writer may
    come from the resume. The profile must be valid (see load_profile).
    """
    profile = load_profile(data_dir)
    values = [profile[field] for field in config.PROFILE_FIELDS]
    resume_text = resume.load_resume_text(data_dir)
    return values if resume_text is None else [*values, resume_text]


def profile_sha256(data_dir):
    """Hash of the profile file, or None if there is no profile file.

    When a resume exists the hash covers both files, so a new resume changes it
    and makes an earlier ranking stale. Without a resume the hash is that of the
    profile file's bytes alone.
    """
    path = storage.profile_path(data_dir)
    if not path.is_file():
        return None
    if not has_resume(data_dir):
        return storage.sha256_file(path)
    return storage.sha256_files([path, storage.resume_path(data_dir)])


def is_valid(data_dir):
    """True if the profile file exists and passes every check."""
    try:
        load_profile(data_dir)
    except SchemaError:
        return False
    return True


def check_profile(data_dir):
    """Validate the profile file and return its status, its hash and whether a resume is saved."""
    load_profile(data_dir)
    digest = profile_sha256(data_dir)
    saved = has_resume(data_dir)
    logger.debug("profile is valid, sha256 %s, resume %s", digest, saved)
    return {"status": config.STATUS_OK, "profile_sha256": digest, "resume": saved}
