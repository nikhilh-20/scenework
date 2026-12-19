import json

import pytest

from bookpractice import storage, usage
from bookpractice.errors import SchemaError


def assistant(message_id, model="claude-opus-5-5", usage_object=None, **extra):
    if usage_object is None:
        usage_object = {"input_tokens": 10, "output_tokens": 5, "cache_creation_input_tokens": 100,
                        "cache_read_input_tokens": 1000}
    return {"type": "assistant", "message": {"id": message_id, "model": model, "usage": usage_object, **extra}}


def write(tmp_path, rows):
    path = tmp_path / "t.jsonl"
    path.write_text("".join((row if isinstance(row, str) else json.dumps(row)) + "\n" for row in rows))
    return path


def test_each_message_id_is_counted_once(tmp_path):
    path = write(tmp_path, [{"type": "user", "message": {}}, assistant("m1"), assistant("m1"), assistant("m2")])
    assert usage.sum_usage(path) == {"assistant_messages": 2, "models": ["claude-opus-5-5"], "input_tokens": 20,
                                     "output_tokens": 10, "cache_creation_input_tokens": 200,
                                     "cache_read_input_tokens": 2000}


def test_several_models_are_listed_sorted(tmp_path):
    path = write(tmp_path, [assistant("m1", "sonnet-x"), assistant("m2", "haiku-x"), assistant("m3", "sonnet-x")])
    assert usage.sum_usage(path)["models"] == ["haiku-x", "sonnet-x"]


def test_a_transcript_without_assistant_messages_is_zero(tmp_path):
    result = usage.sum_usage(write(tmp_path, [{"type": "user"}]))
    assert result["assistant_messages"] == 0 and result["input_tokens"] == 0 and result["models"] == []


def test_a_line_that_is_not_json_is_an_error(tmp_path):
    with pytest.raises(SchemaError, match="line 2 is not JSON"):
        usage.sum_usage(write(tmp_path, [assistant("m1"), "oops"]))


def test_a_blank_line_is_an_error(tmp_path):
    with pytest.raises(SchemaError, match="line 2 is not JSON"):
        usage.sum_usage(write(tmp_path, [assistant("m1"), ""]))


def test_a_line_that_is_not_an_object_is_an_error(tmp_path):
    with pytest.raises(SchemaError, match="not a JSON object"):
        usage.sum_usage(write(tmp_path, ["[1]"]))


def test_missing_token_keys_count_as_zero(tmp_path):
    path = write(tmp_path, [assistant("m1", usage_object={"input_tokens": 7})])
    result = usage.sum_usage(path)
    assert result["input_tokens"] == 7 and result["output_tokens"] == 0 and result["cache_read_input_tokens"] == 0


@pytest.mark.parametrize("row", [
    {"type": "assistant", "message": {"id": "m1", "model": "x"}},                    # no usage object
    {"type": "assistant", "message": {"id": "m1", "model": "x", "usage": [1]}},
    {"type": "assistant", "message": {"model": "x", "usage": {}}},                   # no id
    {"type": "assistant", "message": {"id": "m1", "usage": {}}},                     # no model
    {"type": "assistant"},
    {"type": "assistant", "message": {"id": "m1", "model": "x", "usage": {"input_tokens": "5"}}},
    {"type": "assistant", "message": {"id": "m1", "model": "x", "usage": {"input_tokens": True}}},
])
def test_an_unknown_structure_is_an_error(tmp_path, row):
    with pytest.raises(SchemaError):
        usage.sum_usage(write(tmp_path, [row]))


def test_one_id_with_two_different_usages_is_an_error(tmp_path):
    other = {"input_tokens": 1}
    with pytest.raises(SchemaError, match="different usage"):
        usage.sum_usage(write(tmp_path, [assistant("m1"), assistant("m1", usage_object=other)]))


def test_append_usage_writes_a_record_with_cost_null(data_dir):
    sums = {"assistant_messages": 1, "models": ["m"], "input_tokens": 1, "output_tokens": 2,
            "cache_creation_input_tokens": 3, "cache_read_input_tokens": 4}
    usage.append_usage(data_dir, "subagent", sums, agent_type="judge", agent_id="a1", session_id="s1")
    usage.append_usage(data_dir, "roleplay", sums, session_id="s1", scene_id="s20260101-000001-aaaa")
    first, second = [json.loads(l) for l in storage.usage_log_path(data_dir).read_text().splitlines()]
    assert first["run"] == "subagent" and first["agent_type"] == "judge" and first["cost"] is None
    assert first["scene_id"] is None and first["output_tokens"] == 2 and "time" in first
    assert second["run"] == "roleplay" and second["agent_id"] is None and second["scene_id"].startswith("s2026")


def test_an_unknown_run_is_rejected(data_dir):
    with pytest.raises(SchemaError, match="Unknown usage run"):
        usage.append_usage(data_dir, "other", {})
    assert not storage.usage_log_path(data_dir).exists()


def test_synthetic_messages_are_left_out_of_the_models_but_counted_in_the_tokens(tmp_path):
    path = write(tmp_path, [assistant("m1", "claude-opus-5-5"), assistant("m2", "<synthetic>")])
    result = usage.sum_usage(path)
    assert result["models"] == ["claude-opus-5-5"] and result["assistant_messages"] == 2
    assert result["input_tokens"] == 20


def test_only_synthetic_messages_give_no_models(tmp_path):
    assert usage.sum_usage(write(tmp_path, [assistant("m1", "<synthetic>")]))["models"] == []


def test_a_subagent_record_is_marked_cumulative_and_a_roleplay_record_is_not(data_dir):
    sums = {"assistant_messages": 1, "models": [], "input_tokens": 1, "output_tokens": 1,
            "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
    usage.append_usage(data_dir, "subagent", sums, agent_id="a1")
    usage.append_usage(data_dir, "roleplay", sums, scene_id="s20260101-000001-aaaa")
    subagent, roleplay_record = [json.loads(l) for l in storage.usage_log_path(data_dir).read_text().splitlines()]
    assert subagent["cumulative"] is True and "cumulative" not in roleplay_record
