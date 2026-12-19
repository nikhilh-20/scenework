import pytest

from bookpractice import jsonstrict
from bookpractice.errors import BookError, SchemaError


def load(tmp_path, content):
    path = tmp_path / "f.json"
    path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
    return jsonstrict.load_object(path)


def problems_of(tmp_path, content):
    with pytest.raises(SchemaError) as error:
        load(tmp_path, content)
    return error.value.problems


def test_valid_object_is_returned(tmp_path):
    assert load(tmp_path, '{"a": 1, "b": [1, 2]}') == {"a": 1, "b": [1, 2]}


def test_surrounding_whitespace_is_allowed(tmp_path):
    assert load(tmp_path, '\n  {"a": 1}  \n\n') == {"a": 1}


def test_missing_file(tmp_path):
    with pytest.raises(SchemaError) as error:
        jsonstrict.load_object(tmp_path / "nope.json")
    assert "File not found" in error.value.problems[0]


@pytest.mark.parametrize("content", ["", "   \n\t "])
def test_empty_file(tmp_path, content):
    assert "File is empty" in problems_of(tmp_path, content)[0]


def test_code_fence_is_rejected(tmp_path):
    assert problems_of(tmp_path, '```json\n{"a": 1}\n```')


def test_text_before_the_object_is_rejected(tmp_path):
    assert problems_of(tmp_path, 'Here is the JSON: {"a": 1}')


def test_text_after_the_object_is_rejected(tmp_path):
    assert problems_of(tmp_path, '{"a": 1} thanks!')


def test_two_objects_are_rejected(tmp_path):
    assert problems_of(tmp_path, '{"a": 1}{"b": 2}')


def test_duplicate_key_is_rejected(tmp_path):
    assert "repeats the key 'a'" in problems_of(tmp_path, '{"a": 1, "a": 2}')[0]


def test_nested_duplicate_key_is_rejected(tmp_path):
    assert "repeats the key 'x'" in problems_of(tmp_path, '{"a": {"x": 1, "x": 2}}')[0]


@pytest.mark.parametrize("content", ["[1, 2]", '"text"', "5", "true", "null"])
def test_top_level_must_be_an_object(tmp_path, content):
    assert problems_of(tmp_path, content) == ["The top level of the JSON is not an object"]


def test_truncated_json_is_rejected(tmp_path):
    assert problems_of(tmp_path, '{"a": [1, 2')


@pytest.mark.parametrize("content", ['{"a": NaN}', '{"a": Infinity}', '{"a": -Infinity}'])
def test_nan_and_infinity_are_rejected(tmp_path, content):
    assert "not allowed" in problems_of(tmp_path, content)[0]


def test_invalid_utf8_is_rejected(tmp_path):
    assert "UTF-8" in problems_of(tmp_path, b'{"a": "\xff"}')[0]


def test_deeply_nested_json_is_rejected_not_crashed(tmp_path):
    assert problems_of(tmp_path, "[" * 100000)


def test_schema_error_is_a_book_error_with_a_period_message():
    error = SchemaError(["first", "second"])
    assert isinstance(error, BookError)
    assert error.problems == ["first", "second"] and str(error) == "first; second."
