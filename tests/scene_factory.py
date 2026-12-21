"""Builds scenes in the states the roleplay and grading tests need, and test versions of the prompt templates."""
import json

from scenework import brief_check, config, scenes, storage
from tests.book_factory import good_brief, write_brief

SLUG = "demo"

# Short templates with the same placeholders as the real ones, so a test can see exactly what was filled in.
TEMPLATE_TEXT = {
    config.PARTNER_TURN_TEMPLATE: "TURN {turn}\nBRIEF {brief_json}\nRULES",
    config.USER_STOPPED_TEMPLATE: "USER STOPPED",
    config.SCENE_OVER_TEMPLATE: "SCENE {scene_id} OVER BECAUSE {end_reason}",
}


def write_templates(folder):
    """Write the three test templates into the folder and return the folder."""
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in TEMPLATE_TEXT.items():
        (folder / name).write_text(text, encoding="utf-8")
    return folder


def prepare_ready_scene(data_dir, slug=SLUG):
    """Prepare a scene and give it a brief that passes the check. Returns the scene id.

    prepare picks the book itself; slug is the book the test expects the scene to be in.
    """
    prepared = scenes.prepare_scene(data_dir)
    assert prepared["book"] == slug
    scene_id = prepared["scene_id"]
    write_brief(data_dir, slug, scene_id, good_brief(scene_id))
    assert brief_check.check_brief(data_dir, scene_id) == {"status": "ok"}
    return scene_id


def start_playing_scene(data_dir, slug=SLUG):
    """Prepare and start a scene (status playing, turn 0). Returns the scene id."""
    scene_id = prepare_ready_scene(data_dir, slug)
    scenes.start_scene(data_dir, scene_id)
    return scene_id


def read_transcript(data_dir, scene_id, slug=SLUG):
    """The transcript lines of a scene as dicts."""
    path = storage.scene_transcript_path(data_dir, slug, scene_id)
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


# --- Scenes with a grade, and replies for the ideal conversation ------------

OPENING_LINE = "I need a straight answer: when will it ship?"
REAL_USER_LINES = ["It sounds like you are under a lot of pressure from your client.",
                   "What would a safe date look like for you?"]


def card_id_of(data_dir, scene_id, slug=SLUG):
    """The id of the card in the scene's answer key."""
    return json.loads(storage.scene_key_path(data_dir, slug, scene_id).read_text())["card"]["id"]


def graded_scene(data_dir, slug=SLUG, user_lines=REAL_USER_LINES):
    """A finished scene with an accepted grade. The user said user_lines; the partner answered each. Returns the scene id."""
    from scenework import grading, scene_state, transcript
    from tests.book_factory import write_raw
    scene_id = start_playing_scene(data_dir, slug)
    for number, text in enumerate(user_lines, start=1):
        transcript.append_line(data_dir, slug, scene_id, config.SPEAKER_USER, number, text)
        transcript.append_line(data_dir, slug, scene_id, config.SPEAKER_PARTNER, number, f"Partner answer {number}.")
    scenes.end_scene(data_dir, scene_state.read_active(data_dir), config.END_REASON_DEAL)
    scenes.finish_scene(data_dir, scene_id)
    write_raw(storage.raw_grade_path(data_dir, slug, scene_id, 1), {
        "scene_id": scene_id, "card_id": card_id_of(data_dir, scene_id, slug), "score": 2, "summary": "Used a label once.",
        "evidence": [{"user_line": user_lines[0], "comment": "A label."}], "alternative_technique": None,
        "partner_in_character": True, "partner_fair": True, "partner_notes": "Fine."})
    assert grading.grade_scene(data_dir, scene_id, 1)["status"] == config.STATUS_OK
    return scene_id


IDEAL_USER_TEXTS = ["Sorry, I lost you. Is the problem the timing or the cost?",
                    "So the client needs a date by Friday. What would make Friday safe for you?"]


def ideal_reply(data_dir, scene_id, slug=SLUG, user_texts=IDEAL_USER_TEXTS, replaces=REAL_USER_LINES, **overrides):
    """A well-formed reply of the ideal writer: the real opening line, then user and partner lines taking turns.

    replaces[i] is the real line the i-th ideal user line replaces; a user line past the end of the list replaces none.
    """
    lines = [{"speaker": "partner", "text": OPENING_LINE}]
    for number, text in enumerate(user_texts, start=1):
        lines.append({"speaker": "user", "text": text, "note": None if number == 1 else "It keeps them on the point.",
                      "replaces": replaces[number - 1] if number <= len(replaces) else None})
        lines.append({"speaker": "partner", "text": f"Better partner answer {number}."})
    reply = {"scene_id": scene_id, "card_id": card_id_of(data_dir, scene_id, slug), "lines": lines,
             "takeaway": "Ask what is behind the date."}
    reply.update(overrides)
    return reply


def write_ideal_reply(data_dir, scene_id, attempt=1, slug=SLUG, **overrides):
    """Write raw/ideal-<scene id>-aK.json as the capture hook would. Returns the reply."""
    from tests.book_factory import write_raw
    reply = ideal_reply(data_dir, scene_id, slug, **overrides)
    write_raw(storage.raw_ideal_path(data_dir, slug, scene_id, attempt), reply)
    return reply


def write_ideal_grade(data_dir, scene_id, attempt=1, slug=SLUG, user_line=IDEAL_USER_TEXTS[0], **overrides):
    """Write raw/ideal-grade-<scene id>-aK.json: the top score with the partner in character and fair."""
    from tests.book_factory import write_raw
    grade = {"scene_id": scene_id, "card_id": card_id_of(data_dir, scene_id, slug), "score": 3,
             "summary": "Used it well.", "evidence": [{"user_line": user_line, "comment": "Clear."}],
             "alternative_technique": None, "partner_in_character": True, "partner_fair": True,
             "partner_notes": "Realistic."}
    grade.update(overrides)
    return write_raw(storage.raw_ideal_grade_path(data_dir, slug, scene_id, attempt), grade)
