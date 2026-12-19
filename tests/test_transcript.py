import json

import pytest

from bookpractice import storage, transcript
from bookpractice.errors import BookError

SLUG = "demo"
SCENE = "s20260101-000001-aaaa"


def path(data_dir):
    return storage.scene_transcript_path(data_dir, SLUG, SCENE)


def test_lines_are_appended_and_read_back_in_order(data_dir):
    transcript.append_line(data_dir, SLUG, SCENE, "partner", 0, "Hello.")
    transcript.append_line(data_dir, SLUG, SCENE, "user", 1, "  Hi \"there\" é  ")
    lines = transcript.read_lines(data_dir, SLUG, SCENE)
    assert [(l["speaker"], l["turn"], l["text"]) for l in lines] == [("partner", 0, "Hello."),
                                                                      ("user", 1, "  Hi \"there\" é  ")]
    assert all("time" in line for line in lines)


def test_an_unknown_speaker_is_rejected(data_dir):
    with pytest.raises(BookError, match="Unknown speaker"):
        transcript.append_line(data_dir, SLUG, SCENE, "narrator", 0, "x")
    assert not path(data_dir).exists()


def test_a_missing_transcript_is_an_error(data_dir):
    with pytest.raises(BookError, match="has no transcript"):
        transcript.read_lines(data_dir, SLUG, SCENE)


def test_an_empty_transcript_has_no_lines(data_dir):
    storage.write_text_atomic(path(data_dir), "")
    assert transcript.read_lines(data_dir, SLUG, SCENE) == []


@pytest.mark.parametrize("line", [
    "not json", "[1]", "{}",
    json.dumps({"time": "t", "speaker": "user", "turn": 1, "text": "x", "extra": 1}),
    json.dumps({"time": "t", "speaker": "bot", "turn": 1, "text": "x"}),
    json.dumps({"time": "t", "speaker": "user", "turn": True, "text": "x"}),
    json.dumps({"time": "t", "speaker": "user", "turn": 1, "text": 5}),
    "",
])
def test_a_damaged_line_is_an_error_naming_the_line(data_dir, line):
    good = json.dumps({"time": "t", "speaker": "user", "turn": 1, "text": "x"})
    storage.write_text_atomic(path(data_dir), good + "\n" + line + "\n")
    with pytest.raises(BookError, match="damaged at line 2"):
        transcript.read_lines(data_dir, SLUG, SCENE)


def test_user_texts_leaves_out_partner_lines():
    lines = [{"speaker": "partner", "text": "a"}, {"speaker": "user", "text": "b"}]
    assert transcript.user_texts(lines) == ["b"]
