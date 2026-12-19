import hashlib
import json

import pytest

from bookpractice import config, profile, storage
from bookpractice.errors import BookError, SchemaError
from tests.book_factory import PROFILE, write_profile, write_raw


def problems_of(data_dir):
    with pytest.raises(SchemaError) as error:
        profile.load_profile(data_dir)
    return error.value.problems


def test_a_good_profile_loads_and_check_returns_its_hash(data_dir):
    write_profile(data_dir)
    assert profile.load_profile(data_dir) == PROFILE
    digest = hashlib.sha256(storage.profile_path(data_dir).read_bytes()).hexdigest()
    assert profile.check_profile(data_dir) == {"status": "ok", "profile_sha256": digest, "resume": False}


def test_the_hash_changes_when_the_file_changes(data_dir):
    write_profile(data_dir)
    before = profile.profile_sha256(data_dir)
    write_profile(data_dir, {**PROFILE, "work": "A different job entirely."})
    assert profile.profile_sha256(data_dir) != before


def test_hash_of_a_missing_profile_is_none(data_dir):
    assert profile.profile_sha256(data_dir) is None


def test_text_values_come_in_the_order_the_questions_are_asked(data_dir):
    write_profile(data_dir)
    assert profile.profile_text_values(data_dir) == [PROFILE["work"], PROFILE["daily_life"], PROFILE["improve"]]


def test_missing_profile_file(data_dir):
    assert problems_of(data_dir)[0].startswith("File not found")


def test_empty_file(data_dir):
    write_raw(storage.profile_path(data_dir), "  \n")
    assert problems_of(data_dir)[0].startswith("File is empty")


def test_text_around_the_json_is_rejected(data_dir):
    write_raw(storage.profile_path(data_dir), "```json\n" + json.dumps(PROFILE) + "\n```")
    assert "not one clean JSON object" in problems_of(data_dir)[0]


def test_top_level_that_is_not_an_object(data_dir):
    write_raw(storage.profile_path(data_dir), "[1, 2]")
    assert problems_of(data_dir) == ["The top level of the JSON is not an object"]


def test_missing_key(data_dir):
    write_profile(data_dir, {"work": "x", "daily_life": "y"})
    assert problems_of(data_dir) == ["profile: missing key(s) improve"]


def test_extra_key_including_a_schema_version(data_dir):
    write_profile(data_dir, {**PROFILE, "schema_version": 1, "hobby": "chess"})
    assert problems_of(data_dir) == ["profile: unexpected key(s) hobby, schema_version"]


@pytest.mark.parametrize("value", ["", "   \n", None, 5, ["a"]])
def test_answer_that_is_empty_or_not_text(data_dir, value):
    write_profile(data_dir, {**PROFILE, "improve": value})
    assert len(problems_of(data_dir)) == 1 and problems_of(data_dir)[0].startswith("profile improve ")


def test_each_answer_has_its_own_limit():
    assert config.PROFILE_FIELD_MAX_CHARS == {"work": 2000, "daily_life": 4000, "improve": 2000}
    assert config.PROFILE_FIELDS == ("work", "daily_life", "improve")


@pytest.mark.parametrize("field", config.PROFILE_FIELDS)
def test_answer_at_the_limit_is_fine_and_one_over_is_not(data_dir, field):
    limit = config.PROFILE_FIELD_MAX_CHARS[field]
    write_profile(data_dir, {**PROFILE, field: "w" * limit})
    profile.load_profile(data_dir)
    write_profile(data_dir, {**PROFILE, field: "w" * (limit + 1)})
    assert problems_of(data_dir) == [f"profile {field} is longer than {limit} characters"]


def test_daily_life_may_be_longer_than_the_other_answers(data_dir):
    write_profile(data_dir, {**PROFILE, "daily_life": "d" * 3999})
    profile.load_profile(data_dir)
    write_profile(data_dir, {**PROFILE, "work": "w" * 2001})
    assert len(problems_of(data_dir)) == 1


# --- the resume as part of the profile -------------------------------------------------------------

def write_resume(data_dir, text="Led a support team of six. Negotiated vendor contracts."):
    storage.write_text_atomic(storage.resume_path(data_dir), text)


def test_text_values_end_with_the_resume_when_there_is_one(data_dir):
    write_profile(data_dir)
    write_resume(data_dir, "Resume text.")
    assert profile.profile_text_values(data_dir) == [*PROFILE.values(), "Resume text."]


def test_text_values_need_a_valid_profile_even_with_a_resume(data_dir):
    write_resume(data_dir)
    with pytest.raises(SchemaError):
        profile.profile_text_values(data_dir)


def test_a_resume_that_is_not_utf8_is_a_plain_error(data_dir):
    write_profile(data_dir)
    storage.resume_path(data_dir).write_bytes(b"\xff\xfe bad")
    with pytest.raises(BookError, match="damaged"):
        profile.profile_text_values(data_dir)


def test_hash_changes_when_a_resume_is_added_and_when_it_changes(data_dir):
    write_profile(data_dir)
    without = profile.profile_sha256(data_dir)
    assert without == storage.sha256_file(storage.profile_path(data_dir))
    write_resume(data_dir, "first")
    first = profile.profile_sha256(data_dir)
    write_resume(data_dir, "second")
    second = profile.profile_sha256(data_dir)
    assert len({without, first, second}) == 3


def test_hash_of_a_resume_without_a_profile_is_none(data_dir):
    write_resume(data_dir)
    assert profile.profile_sha256(data_dir) is None


def test_check_profile_says_whether_a_resume_is_saved(data_dir):
    write_profile(data_dir)
    assert profile.check_profile(data_dir)["resume"] is False
    write_resume(data_dir)
    result = profile.check_profile(data_dir)
    assert result["resume"] is True and result["profile_sha256"] == profile.profile_sha256(data_dir)


def test_every_problem_is_listed_together(data_dir):
    write_profile(data_dir, {"work": "", "daily_life": 3, "extra": "x"})
    assert len(problems_of(data_dir)) == 4


def test_is_valid(data_dir):
    assert profile.is_valid(data_dir) is False
    write_profile(data_dir, {"work": ""})
    assert profile.is_valid(data_dir) is False
    write_profile(data_dir)
    assert profile.is_valid(data_dir) is True


def test_check_profile_of_a_bad_profile_raises(data_dir):
    write_profile(data_dir, {"work": "x"})
    with pytest.raises(SchemaError):
        profile.check_profile(data_dir)
