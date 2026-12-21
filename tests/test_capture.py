import json
import os

import pytest

from scenework import capture, config, storage
from tests.book_factory import make_split_book

SLUG = "demo"
SCENE = "s20260101-000001-aaaa"
REPLY = '{"chapter": 2, "cards": []}'


@pytest.fixture
def book(data_dir):
    make_split_book(data_dir, SLUG)
    return data_dir


def raw(data_dir, name):
    return str(storage.book_dir(data_dir, SLUG) / "raw" / name)


def transcript(tmp_path, content, extra_rows=()):
    path = tmp_path / "agent.jsonl"
    rows = [{"type": "attachment"}, {"type": "user", "message": {"role": "user", "content": content}}, *extra_rows]
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    return str(path)


def task(output_path):
    return f"Chapter 2. Chapter text file: x.txt.\nOutput file: {output_path}"


def hook(tmp_path, agent_type, content, message=REPLY, **extra):
    return {"agent_type": agent_type, "agent_id": "a1", "agent_transcript_path": transcript(tmp_path, content),
            "last_assistant_message": message, **extra}


def checks(data_dir):
    path = storage.checks_log_path(data_dir, SLUG)
    return [json.loads(l) for l in path.read_text().splitlines()] if path.exists() else []


@pytest.mark.parametrize("agent,name", [
    ("book-analyst", "analyst-02-a1.json"), ("recall-checker", "recall-02.json"),
    ("ranker", "ranking-a3.json"), ("focus-matcher", "focus-a2.json"), ("judge", f"grade-{SCENE}-a2.json"),
    ("judge", f"ideal-grade-{SCENE}-a2.json"), ("ideal-writer", f"ideal-{SCENE}-a3.json")])
def test_each_agent_type_saves_its_own_file_name_word_for_word(book, tmp_path, agent, name):
    message = "  exact text \n with spaces  \n"
    assert capture.capture_output(hook(tmp_path, agent, task(raw(book, name)), message), book) is True
    assert (storage.book_dir(book, SLUG) / "raw" / name).read_text() == message
    record = checks(book)[-1]
    assert record["check"] == "output_capture" and record["captured"] is True and record["agent_type"] == agent


@pytest.mark.parametrize("agent,name", [
    ("book-analyst", "recall-02.json"), ("book-analyst", "analyst-2-a1.json"), ("book-analyst", "analyst-02-a0.json"),
    ("recall-checker", "analyst-02-a1.json"), ("ranker", "ranking-a1.json.bak"), ("ranker", "other.json"),
    ("judge", "grade-s1-a1.json"), ("judge", f"grade-{SCENE}-a10.json"), ("judge", "../raw/x.json"),
    # The ideal conversation names: each agent can write only its own, and no name fits another agent.
    ("judge", f"ideal-{SCENE}-a1.json"), ("judge", f"ideal-grade-{SCENE}-a10.json"),
    ("judge", "ideal-grade-s1-a1.json"), ("judge", f"ideal-grade-{SCENE}-a1.transcript.jsonl"),
    ("judge", f"ideal-grade-{SCENE}-a0.json"),
    ("ideal-writer", f"ideal-grade-{SCENE}-a1.json"), ("ideal-writer", f"grade-{SCENE}-a1.json"),
    ("ideal-writer", f"ideal-{SCENE}-a1.transcript.jsonl"), ("ideal-writer", f"ideal-{SCENE}-a10.json"),
    ("ideal-writer", f"ideal-{SCENE}-a0.json"), ("ideal-writer", "ideal-s1-a1.json"),
    ("ideal-writer", "analyst-02-a1.json"), ("ranker", f"ideal-{SCENE}-a1.json"),
    # The focus matcher can write only focus-aK.json (K from 1 to 9), and no other agent can write that name.
    ("focus-matcher", "ranking-a1.json"), ("focus-matcher", "focus-a0.json"), ("focus-matcher", "focus-a10.json"),
    ("focus-matcher", "focus-a1.json.bak"), ("focus-matcher", "focus.json"), ("focus-matcher", f"grade-{SCENE}-a1.json"),
    ("ranker", "focus-a1.json"), ("judge", "focus-a1.json"), ("ideal-writer", "focus-a1.json"),
    ("book-analyst", f"ideal-{SCENE}-a1.json")])
def test_a_name_that_is_not_allowed_for_the_agent_is_refused(book, tmp_path, agent, name):
    assert capture.capture_output(hook(tmp_path, agent, task(raw(book, name))), book) is False
    raw_dir = storage.book_dir(book, SLUG) / "raw"
    assert not raw_dir.exists() or list(raw_dir.iterdir()) == []


def test_the_refusal_is_logged_with_its_reason(book, tmp_path):
    from scenework import debuglog
    debuglog.setup(book)
    capture.capture_output(hook(tmp_path, "ranker", task(raw(book, "analyst-02-a1.json"))), book)
    record = checks(book)[-1]
    assert record["captured"] is False and "not allowed for this agent" in record["reason"]
    assert "not allowed for this agent" in (book / "logs" / "debug.log").read_text()


def test_a_path_outside_raw_is_refused(book, tmp_path):
    for path in (str(storage.book_dir(book, SLUG) / "cards" / "analyst-02-a1.json"),
                 str(book / "analyst-02-a1.json"), str(tmp_path / "raw" / "analyst-02-a1.json"),
                 str(storage.book_dir(book, SLUG) / "raw" / "sub" / "analyst-02-a1.json")):
        assert capture.capture_output(hook(tmp_path, "book-analyst", task(path)), book) is False


def test_dotdot_is_refused(book, tmp_path):
    path = raw(book, "x").replace("/raw/x", "/cards/../raw/analyst-02-a1.json")
    assert capture.capture_output(hook(tmp_path, "book-analyst", task(path)), book) is False
    assert not (storage.book_dir(book, SLUG) / "raw").exists()


def test_a_book_name_that_is_not_valid_is_refused(book, tmp_path):
    bad = book / "books" / "Bad_Name" / "raw"
    bad.parent.mkdir(parents=True)
    assert capture.capture_output(hook(tmp_path, "book-analyst", task(str(bad / "analyst-02-a1.json"))), book) is False
    assert not bad.exists()


def test_a_book_that_does_not_exist_is_refused_and_nothing_is_created(data_dir, tmp_path):
    path = str(data_dir / "books" / "ghost" / "raw" / "analyst-02-a1.json")
    assert capture.capture_output(hook(tmp_path, "book-analyst", task(path)), data_dir) is False
    assert not (data_dir / "books" / "ghost").exists()


def test_a_symlinked_raw_folder_is_refused(book, tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    os.symlink(elsewhere, storage.book_dir(book, SLUG) / "raw")
    assert capture.capture_output(hook(tmp_path, "book-analyst", task(raw(book, "analyst-02-a1.json"))), book) is False
    assert list(elsewhere.iterdir()) == []


def test_a_symlinked_book_folder_is_refused(book, tmp_path):
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / "raw").mkdir(parents=True)
    os.symlink(elsewhere, book / "books" / "linked")
    path = str(book / "books" / "linked" / "raw" / "analyst-02-a1.json")
    assert capture.capture_output(hook(tmp_path, "book-analyst", task(path)), book) is False
    assert list((elsewhere / "raw").iterdir()) == []


def test_a_symlink_at_the_file_is_not_followed(book, tmp_path):
    target = tmp_path / "victim.txt"
    target.write_text("keep")
    raw_dir = storage.book_dir(book, SLUG) / "raw"
    raw_dir.mkdir()
    os.symlink(target, raw_dir / "analyst-02-a1.json")
    assert capture.capture_output(hook(tmp_path, "book-analyst", task(raw(book, "analyst-02-a1.json"))), book) is False
    assert target.read_text() == "keep"


def test_an_existing_file_is_never_overwritten(book, tmp_path):
    path = storage.raw_analyst_path(book, SLUG, 2, 1)
    storage.write_text_atomic(path, "first")
    assert capture.capture_output(hook(tmp_path, "book-analyst", task(str(path)), "second"), book) is False
    assert path.read_text() == "first"
    assert "never overwritten" in checks(book)[-1]["reason"]


def test_a_relative_path_is_taken_from_the_project_folder(book, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROJECT_ROOT", book.parent)
    assert capture.capture_output(hook(tmp_path, "book-analyst", task("data/books/demo/raw/analyst-02-a1.json")),
                                  book) is True
    assert storage.raw_analyst_path(book, SLUG, 2, 1).read_text() == REPLY


def test_the_raw_folder_is_created_when_it_is_missing(book, tmp_path):
    assert not (storage.book_dir(book, SLUG) / "raw").exists()
    assert capture.capture_output(hook(tmp_path, "ranker", task(raw(book, "ranking-a1.json"))), book) is True


@pytest.mark.parametrize("content", ["no output line here", "Output file:", f"Output file: a\nOutput file: b"])
def test_zero_or_two_output_lines_are_refused(book, tmp_path, content):
    assert capture.capture_output(hook(tmp_path, "book-analyst", content), book) is False


def test_an_output_line_that_is_not_at_the_start_of_a_line_does_not_count(book, tmp_path):
    content = f"Please write it. Output file: {raw(book, 'analyst-02-a1.json')}"
    assert capture.capture_output(hook(tmp_path, "book-analyst", content), book) is False


def test_a_task_in_the_list_form_is_read(book, tmp_path):
    content = [{"type": "text", "text": "Chapter 2."}, {"type": "text", "text": task(raw(book, "analyst-02-a1.json"))}]
    assert capture.capture_output(hook(tmp_path, "book-analyst", content), book) is True


@pytest.mark.parametrize("content", [[{"type": "image"}], 5, None, [1]])
def test_an_unknown_task_format_is_refused(book, tmp_path, content):
    assert capture.capture_output(hook(tmp_path, "book-analyst", content), book) is False


def test_only_the_first_user_message_is_the_task(book, tmp_path):
    later = [{"type": "user", "message": {"content": task(raw(book, "analyst-02-a1.json"))}}]
    path = tmp_path / "agent.jsonl"
    rows = [{"type": "user", "message": {"content": "no path here"}}, *later]
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    hook_input = {"agent_type": "book-analyst", "agent_transcript_path": str(path), "last_assistant_message": REPLY}
    assert capture.capture_output(hook_input, book) is False


def test_a_transcript_without_a_user_message_or_with_bad_json_is_refused(book, tmp_path):
    path = tmp_path / "agent.jsonl"
    hook_input = {"agent_type": "book-analyst", "agent_transcript_path": str(path), "last_assistant_message": REPLY}
    path.write_text(json.dumps({"type": "attachment"}) + "\n")
    assert capture.capture_output(hook_input, book) is False
    path.write_text("not json\n")
    assert capture.capture_output(hook_input, book) is False


def test_other_agent_types_are_ignored(book, tmp_path):
    for agent in ("scenario-writer", "general-purpose", None, 5):
        assert capture.capture_output(hook(tmp_path, agent, task(raw(book, "analyst-02-a1.json"))), book) is False
    assert not (storage.book_dir(book, SLUG) / "raw").exists() and checks(book) == []


@pytest.mark.parametrize("message", [5, ["x"], {"a": 1}, True])
def test_a_final_message_that_is_not_text_or_null_is_refused_and_the_transcript_is_not_used_for_the_answer(
        book, tmp_path, message):
    hook_input = hook(tmp_path, "book-analyst", task(raw(book, "analyst-02-a1.json")), message)
    assert capture.capture_output(hook_input, book) is False
    assert not (storage.book_dir(book, SLUG) / "raw" / "analyst-02-a1.json").exists()
    assert checks(book)[-1]["reason"] == "the final message is not text"


def test_a_missing_transcript_path_is_refused(book):
    assert capture.capture_output({"agent_type": "ranker", "last_assistant_message": "x"}, book) is False


def test_a_transcript_file_that_does_not_exist_raises_for_the_hook_to_log(book, tmp_path):
    hook_input = {"agent_type": "ranker", "agent_transcript_path": str(tmp_path / "none.jsonl"),
                  "last_assistant_message": "x"}
    with pytest.raises(FileNotFoundError):
        capture.capture_output(hook_input, book)


def test_every_name_format_matches_its_agents_pattern():
    import re
    pairs = {"book-analyst": config.RAW_ANALYST_NAME_FORMAT.format(chapter=2, attempt=1),
             "recall-checker": config.RAW_RECALL_NAME_FORMAT.format(chapter=2),
             "ranker": config.RAW_RANKING_NAME_FORMAT.format(attempt=1),
             "judge": config.RAW_GRADE_NAME_FORMAT.format(scene_id=SCENE, attempt=1)}
    for agent, name in pairs.items():
        assert re.fullmatch(config.CAPTURE_AGENT_PATTERNS[agent], name)


def test_a_file_that_appears_between_the_check_and_the_write_is_not_overwritten(book, tmp_path, monkeypatch):
    path = storage.raw_analyst_path(book, SLUG, 2, 1)
    real_link = os.link

    def link_after_another_writer(source, target, *args, **kwargs):
        path.write_text("other writer")
        return real_link(source, target, *args, **kwargs)
    monkeypatch.setattr(os, "link", link_after_another_writer)
    assert capture.capture_output(hook(tmp_path, "book-analyst", task(str(path)), "mine"), book) is False
    assert path.read_text() == "other writer" and [p.name for p in path.parent.iterdir()] == [path.name]
    assert "never overwritten" in checks(book)[-1]["reason"]


def test_a_dangling_symlink_at_the_file_is_refused(book, tmp_path):
    raw_dir = storage.book_dir(book, SLUG) / "raw"
    raw_dir.mkdir()
    os.symlink(tmp_path / "nowhere", raw_dir / "analyst-02-a1.json")
    assert capture.capture_output(hook(tmp_path, "book-analyst", task(raw(book, "analyst-02-a1.json"))), book) is False
    assert not (tmp_path / "nowhere").exists()


# --- The hook field is null: the answer is read from the transcript ---------

def assistant_row(message_id, *blocks):
    """One transcript line the way Claude Code writes it: one content block per line."""
    return {"type": "assistant", "message": {"id": message_id, "role": "assistant", "stop_reason": "tool_use",
                                             "content": list(blocks)}}


def text_block(text):
    return {"type": "text", "text": text}


TOOL_BLOCK = {"type": "tool_use", "name": "SomeTool", "input": {"message": "NOT THE ANSWER"}}
THINKING_BLOCK = {"type": "thinking", "thinking": ""}


def null_field_hook(tmp_path, book, rows, message=None):
    """A hook input whose last_assistant_message is null and whose transcript ends with the given rows."""
    content = task(raw(book, "analyst-02-a1.json"))
    path = transcript(tmp_path, content, extra_rows=rows)
    return {"agent_type": "book-analyst", "agent_id": "a1", "agent_transcript_path": path,
            "last_assistant_message": message}


def saved(book):
    return storage.raw_analyst_path(book, SLUG, 2, 1)


def test_a_null_field_saves_the_text_of_the_last_message_even_with_a_tool_call_in_the_same_turn(book, tmp_path):
    rows = [assistant_row("msg_A", TOOL_BLOCK), {"type": "user", "message": {"content": [{"type": "tool_result"}]}},
            assistant_row("msg_B", THINKING_BLOCK), assistant_row("msg_B", text_block(REPLY)),
            assistant_row("msg_B", TOOL_BLOCK), {"type": "user", "message": {"content": [{"type": "tool_result"}]}},
            {"type": "api-request"}, {"type": "data-flow-records"}]
    assert capture.capture_output(null_field_hook(tmp_path, book, rows), book) is True
    assert saved(book).read_text() == REPLY
    record = checks(book)[-1]
    assert record["captured"] is True and record["reason"] == "saved (from transcript)"


def test_the_record_keys_are_the_same_for_both_sources(book, tmp_path):
    from_field = hook(tmp_path, "book-analyst", task(raw(book, "analyst-02-a1.json")))
    capture.capture_output(from_field, book)
    from_transcript = null_field_hook(tmp_path, book, [assistant_row("m", text_block("x"))])
    saved(book).unlink()
    capture.capture_output(from_transcript, book)
    first, second = checks(book)[-2:]
    assert set(first) == set(second)
    assert first["reason"] == "saved" and second["reason"] == "saved (from transcript)"


def test_text_blocks_of_one_message_are_joined_with_a_newline_in_order_and_kept_word_for_word(book, tmp_path):
    rows = [assistant_row("msg_B", text_block("  first \n")), assistant_row("msg_B", THINKING_BLOCK),
            assistant_row("msg_B", text_block("second"), TOOL_BLOCK, text_block("third  "))]
    assert capture.capture_output(null_field_hook(tmp_path, book, rows), book) is True
    assert saved(book).read_text() == "  first \n\nsecond\nthird  "


def test_only_the_last_message_id_is_used(book, tmp_path):
    rows = [assistant_row("msg_A", text_block("EARLIER ANSWER")), assistant_row("msg_B", text_block(REPLY))]
    assert capture.capture_output(null_field_hook(tmp_path, book, rows), book) is True
    assert saved(book).read_text() == REPLY


def test_lines_of_the_last_id_are_collected_even_when_another_message_sits_between_them(book, tmp_path):
    rows = [assistant_row("msg_B", text_block("one")), assistant_row("msg_C", text_block("other")),
            assistant_row("msg_B", text_block("two"))]
    assert capture.capture_output(null_field_hook(tmp_path, book, rows), book) is True
    assert saved(book).read_text() == "one\ntwo"


@pytest.mark.parametrize("last_blocks", [[TOOL_BLOCK], [THINKING_BLOCK, TOOL_BLOCK], []])
def test_a_last_message_without_a_text_block_is_refused_and_nothing_is_written(book, tmp_path, last_blocks):
    rows = [assistant_row("msg_A", text_block(REPLY)), assistant_row("msg_B", *last_blocks)]
    assert capture.capture_output(null_field_hook(tmp_path, book, rows), book) is False
    assert not saved(book).exists()
    assert checks(book)[-1]["reason"] == "the final message has no text"


def test_a_transcript_without_an_assistant_message_is_refused(book, tmp_path):
    assert capture.capture_output(null_field_hook(tmp_path, book, [{"type": "attachment"}]), book) is False
    assert not saved(book).exists()
    assert "no assistant message" in checks(book)[-1]["reason"]


def test_a_line_that_is_not_json_is_refused_when_reading_the_answer(book, tmp_path):
    hook_input = null_field_hook(tmp_path, book, [assistant_row("msg_B", text_block(REPLY))])
    with open(hook_input["agent_transcript_path"], "a") as handle:
        handle.write("this is not json\n")
    assert capture.capture_output(hook_input, book) is False
    assert not saved(book).exists()
    assert "not JSON" in checks(book)[-1]["reason"]


@pytest.mark.parametrize("row", [
    {"type": "assistant", "message": "text"},
    {"type": "assistant"},
    {"type": "assistant", "message": {"id": "m", "content": "text"}},
    {"type": "assistant", "message": {"id": "m"}},
    {"type": "assistant", "message": {"content": [text_block("x")]}},
    {"type": "assistant", "message": {"id": 7, "content": [text_block("x")]}},
    {"type": "assistant", "message": {"id": "m", "content": ["x"]}},
    {"type": "assistant", "message": {"id": "m", "content": [{"text": "x"}]}},
    {"type": "assistant", "message": {"id": "m", "content": [{"type": "text"}]}},
    {"type": "assistant", "message": {"id": "m", "content": [{"type": "text", "text": 5}]}}])
def test_an_assistant_line_of_unknown_shape_is_refused(book, tmp_path, row):
    rows = [assistant_row("msg_A", text_block("fine")), row]
    assert capture.capture_output(null_field_hook(tmp_path, book, rows), book) is False
    assert not saved(book).exists()
    assert checks(book)[-1]["captured"] is False


def test_a_line_that_is_not_an_assistant_line_is_not_checked_for_shape(book, tmp_path):
    rows = [assistant_row("msg_B", text_block(REPLY)), {"type": "attachment", "message": "odd"}, [1, 2]]
    assert capture.capture_output(null_field_hook(tmp_path, book, rows), book) is True
    assert saved(book).read_text() == REPLY


def test_a_string_in_the_hook_field_wins_over_the_transcript(book, tmp_path):
    rows = [assistant_row("msg_B", text_block("TRANSCRIPT TEXT"))]
    hook_input = null_field_hook(tmp_path, book, rows, message="FIELD TEXT")
    assert capture.capture_output(hook_input, book) is True
    assert saved(book).read_text() == "FIELD TEXT"
    assert checks(book)[-1]["reason"] == "saved"


def test_a_string_in_the_hook_field_does_not_read_the_transcript_answer(book, tmp_path):
    # An assistant line of unknown shape would be refused if the transcript were read for the answer.
    hook_input = null_field_hook(tmp_path, book, [{"type": "assistant", "message": "odd"}], message="FIELD TEXT")
    assert capture.capture_output(hook_input, book) is True
    assert saved(book).read_text() == "FIELD TEXT"


def test_a_number_in_the_hook_field_is_refused_even_if_the_transcript_has_text(book, tmp_path):
    hook_input = null_field_hook(tmp_path, book, [assistant_row("msg_B", text_block(REPLY))], message=5)
    assert capture.capture_output(hook_input, book) is False
    assert not saved(book).exists()
    assert checks(book)[-1]["reason"] == "the final message is not text"


def test_the_transcript_path_is_checked_before_the_transcript_is_read_for_the_answer(book):
    from scenework import debuglog
    debuglog.setup(book)
    assert capture.capture_output({"agent_type": "ranker", "last_assistant_message": None}, book) is False
    log = (book / "logs" / "debug.log").read_text()
    assert "no transcript path" in log and "reading the final message" not in log


def test_an_absent_final_message_field_falls_back_to_the_transcript_like_null(book, tmp_path):
    hook_input = null_field_hook(tmp_path, book, [assistant_row("msg_B", text_block(REPLY), TOOL_BLOCK)])
    del hook_input["last_assistant_message"]
    assert capture.capture_output(hook_input, book) is True
    assert saved(book).read_text() == REPLY
    assert checks(book)[-1]["reason"] == "saved (from transcript)"


def test_an_absent_final_message_field_with_no_text_in_the_transcript_is_refused(book, tmp_path):
    hook_input = null_field_hook(tmp_path, book, [assistant_row("msg_B", TOOL_BLOCK)])
    del hook_input["last_assistant_message"]
    assert capture.capture_output(hook_input, book) is False
    assert not saved(book).exists()
    assert checks(book)[-1]["reason"] == "the final message has no text"


@pytest.mark.parametrize("blocks", [[text_block("")], [text_block(""), text_block("")], [text_block("  \n ")],
                                    [text_block(""), text_block(" ")]])
def test_a_last_message_with_only_empty_or_blank_text_is_refused_and_no_file_is_made(book, tmp_path, blocks):
    rows = [assistant_row("msg_B", *blocks, TOOL_BLOCK)]
    assert capture.capture_output(null_field_hook(tmp_path, book, rows), book) is False
    assert not saved(book).exists()
    assert checks(book)[-1]["reason"] == "the final message has no text"


def test_empty_text_blocks_are_left_out_when_joining(book, tmp_path):
    rows = [assistant_row("msg_B", text_block(""), text_block("X"), text_block(""))]
    assert capture.capture_output(null_field_hook(tmp_path, book, rows), book) is True
    assert saved(book).read_text() == "X"


def test_a_malformed_earlier_assistant_message_refuses_the_capture_but_its_blocks_are_not_checked(book, tmp_path):
    odd_blocks = {"type": "assistant", "message": {"id": "msg_A", "content": ["x"]}}
    rows = [odd_blocks, assistant_row("msg_B", text_block(REPLY))]
    assert capture.capture_output(null_field_hook(tmp_path, book, rows), book) is True
    no_content = {"type": "assistant", "message": {"id": "msg_A"}}
    rows = [no_content, assistant_row("msg_B", text_block(REPLY))]
    saved(book).unlink()
    assert capture.capture_output(null_field_hook(tmp_path, book, rows), book) is False


def test_the_source_is_written_to_the_debug_log(book, tmp_path):
    from scenework import debuglog
    debuglog.setup(book)
    capture.capture_output(null_field_hook(tmp_path, book, [assistant_row("m", text_block(REPLY))]), book)
    assert config.CAPTURE_SOURCE_TRANSCRIPT in (book / "logs" / "debug.log").read_text()


# --- The answer is only in the hand-back tool call -------------------------

def handback_block(message=REPLY, **overrides):
    block = {"type": "tool_use", "name": config.HANDBACK_TOOL_NAME, "input": {"message": message}}
    return {**block, **overrides}


def test_a_message_with_only_a_handback_call_is_saved_verbatim_with_its_own_source(book, tmp_path):
    answer = '  {"chapter": 2,\n "cards": []}  \n'
    rows = [assistant_row("msg_B", THINKING_BLOCK), assistant_row("msg_B", handback_block(answer))]
    assert capture.capture_output(null_field_hook(tmp_path, book, rows), book) is True
    assert saved(book).read_text() == answer
    assert checks(book)[-1]["reason"] == "saved (from hand-back tool)"


def test_the_handback_call_wins_over_text_in_the_same_message(book, tmp_path):
    rows = [assistant_row("msg_B", text_block("TEXT ANSWER"), handback_block("HANDBACK ANSWER"))]
    assert capture.capture_output(null_field_hook(tmp_path, book, rows), book) is True
    assert saved(book).read_text() == "HANDBACK ANSWER"


def test_a_handback_call_in_an_earlier_message_is_not_used(book, tmp_path):
    rows = [assistant_row("msg_A", handback_block("OLD")), assistant_row("msg_B", text_block("NEW"))]
    assert capture.capture_output(null_field_hook(tmp_path, book, rows), book) is True
    assert saved(book).read_text() == "NEW"


def test_a_handback_call_in_an_earlier_message_does_not_save_a_last_message_without_text(book, tmp_path):
    rows = [assistant_row("msg_A", handback_block("OLD")), assistant_row("msg_B", TOOL_BLOCK)]
    assert capture.capture_output(null_field_hook(tmp_path, book, rows), book) is False
    assert not saved(book).exists()


def test_a_string_in_the_hook_field_wins_over_a_handback_call(book, tmp_path):
    hook_input = null_field_hook(tmp_path, book, [assistant_row("msg_B", handback_block("HB"))], message="FIELD")
    assert capture.capture_output(hook_input, book) is True
    assert saved(book).read_text() == "FIELD"


@pytest.mark.parametrize("block", [
    handback_block(input="text"), handback_block(input=None), handback_block(input=["message"]),
    handback_block(input={}), handback_block(input={"report": "x"}), handback_block(input={"message": 5}),
    handback_block(input={"message": None}), handback_block(input={"message": ["x"]})])
def test_a_handback_call_of_unknown_shape_is_refused_even_with_text_in_the_message(book, tmp_path, block):
    rows = [assistant_row("msg_B", text_block(REPLY), block)]
    assert capture.capture_output(null_field_hook(tmp_path, book, rows), book) is False
    assert not saved(book).exists()
    assert checks(book)[-1]["reason"] == "the hand-back tool call has an unknown format"


def test_a_handback_call_without_an_input_key_is_refused(book, tmp_path):
    block = {"type": "tool_use", "name": config.HANDBACK_TOOL_NAME}
    assert capture.capture_output(null_field_hook(tmp_path, book, [assistant_row("msg_B", block)]), book) is False
    assert not saved(book).exists()


@pytest.mark.parametrize("same_row", [True, False])
def test_two_handback_calls_in_the_last_message_are_refused(book, tmp_path, same_row):
    rows = [assistant_row("msg_B", handback_block("one"), handback_block("two"))] if same_row else \
        [assistant_row("msg_B", handback_block("one")), assistant_row("msg_B", handback_block("two"))]
    assert capture.capture_output(null_field_hook(tmp_path, book, rows), book) is False
    assert not saved(book).exists()
    assert "more than once" in checks(book)[-1]["reason"]


@pytest.mark.parametrize("message", ["", "  \n "])
def test_an_empty_handback_message_is_refused_even_with_text_in_the_message(book, tmp_path, message):
    rows = [assistant_row("msg_B", text_block(REPLY), handback_block(message))]
    assert capture.capture_output(null_field_hook(tmp_path, book, rows), book) is False
    assert not saved(book).exists()
    assert checks(book)[-1]["reason"] == "the hand-back message is empty"


def test_a_tool_call_with_another_name_is_not_a_handback_call(book, tmp_path):
    rows = [assistant_row("msg_B", handback_block("X", name="OtherTool"), text_block(REPLY))]
    assert capture.capture_output(null_field_hook(tmp_path, book, rows), book) is True
    assert saved(book).read_text() == REPLY


def test_a_block_of_unknown_shape_in_the_last_message_is_refused_even_with_a_handback_call(book, tmp_path):
    rows = [assistant_row("msg_B", "odd", handback_block())]
    assert capture.capture_output(null_field_hook(tmp_path, book, rows), book) is False
    assert not saved(book).exists()


def test_the_handback_source_is_written_to_the_debug_log(book, tmp_path):
    from scenework import debuglog
    debuglog.setup(book)
    capture.capture_output(null_field_hook(tmp_path, book, [assistant_row("m", handback_block())]), book)
    assert config.CAPTURE_SOURCE_HANDBACK in (book / "logs" / "debug.log").read_text()
