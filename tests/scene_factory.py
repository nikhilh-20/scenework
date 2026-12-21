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


def add_second_card(data_dir, scene_id, second_card_id, slug=SLUG):
    """Make a prepared scene a pair scene: its key then holds its card and the card with this id (of the same book)."""
    path = storage.scene_key_path(data_dir, slug, scene_id)
    key = json.loads(path.read_text())
    key["cards"].append(scenes._find_card(data_dir, slug, second_card_id))
    storage.write_json_atomic(path, key)


def prepare_ready_scene(data_dir, slug=SLUG, second_card=None):
    """Prepare a scene and give it a brief that passes the check. Returns the scene id.

    prepare picks the book itself; slug is the book the test expects the scene to be in. With second_card
    (a card id of that book) the scene is a pair scene.
    """
    prepared = scenes.prepare_scene(data_dir)
    assert prepared["book"] == slug
    scene_id = prepared["scene_id"]
    if second_card is not None:
        add_second_card(data_dir, scene_id, second_card, slug)
    write_brief(data_dir, slug, scene_id, good_brief(scene_id))
    assert brief_check.check_brief(data_dir, scene_id) == {"status": "ok"}
    return scene_id


def start_playing_scene(data_dir, slug=SLUG, second_card=None):
    """Prepare and start a scene (status playing, turn 0). Returns the scene id."""
    scene_id = prepare_ready_scene(data_dir, slug, second_card)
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


def card_ids_of(data_dir, scene_id, slug=SLUG):
    """The ids of the cards in the scene's answer key, in order (one, or two for a pair scene)."""
    return [card["id"] for card in json.loads(storage.scene_key_path(data_dir, slug, scene_id).read_text())["cards"]]


def card_id_of(data_dir, scene_id, slug=SLUG):
    """The id of the main (first) card in the scene's answer key."""
    return card_ids_of(data_dir, scene_id, slug)[0]


def grade_item(card_id, score=2, user_line=REAL_USER_LINES[0], **overrides):
    """One grade of a judge's reply, for the card with this id."""
    item = {"card_id": card_id, "score": score, "summary": "Used a label once.",
            "evidence": [{"user_line": user_line, "comment": "A label."}], "alternative_technique": None}
    item.update(overrides)
    return item


def judge_reply(data_dir, scene_id, slug=SLUG, score=2, user_line=REAL_USER_LINES[0], **overrides):
    """A well-formed reply of the judge: one grade (the same score and quote) for each card of the scene's key."""
    reply = {"scene_id": scene_id,
             "grades": [grade_item(card_id, score, user_line) for card_id in card_ids_of(data_dir, scene_id, slug)],
             "partner_in_character": True, "partner_fair": True, "partner_notes": "Fine."}
    reply.update(overrides)
    return reply


def graded_scene(data_dir, slug=SLUG, user_lines=REAL_USER_LINES, second_card=None):
    """A finished scene with an accepted grade. The user said user_lines; the partner answered each. Returns the scene id.

    With second_card (a card id of the book) the scene practised two cards and both were graded 2.
    """
    from scenework import grading, scene_state, transcript
    from tests.book_factory import write_raw
    scene_id = start_playing_scene(data_dir, slug, second_card)
    for number, text in enumerate(user_lines, start=1):
        transcript.append_line(data_dir, slug, scene_id, config.SPEAKER_USER, number, text)
        transcript.append_line(data_dir, slug, scene_id, config.SPEAKER_PARTNER, number, f"Partner answer {number}.")
    scenes.end_scene(data_dir, scene_state.read_active(data_dir), config.END_REASON_DEAL)
    scenes.finish_scene(data_dir, scene_id)
    write_raw(storage.raw_grade_path(data_dir, slug, scene_id, 1),
              judge_reply(data_dir, scene_id, slug, user_line=user_lines[0]))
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
    reply = {"scene_id": scene_id, "card_ids": card_ids_of(data_dir, scene_id, slug), "lines": lines,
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
    """Write raw/ideal-grade-<scene id>-aK.json: the top score for every card with the partner in character and fair.

    Overrides replace fields of the reply, except the fields of one grade (card_id, score, summary,
    evidence, alternative_technique): those are set on every grade. Pass "grades" to give the grades yourself.
    """
    from tests.book_factory import write_raw
    grade = judge_reply(data_dir, scene_id, slug, score=3, user_line=user_line, partner_notes="Realistic.")
    for item in grade["grades"]:
        item["summary"] = "Used it well."
        item["evidence"][0]["comment"] = "Clear."
        item.update({field: overrides[field] for field in config.GRADE_ITEM_KEYS if field in overrides})
    grade.update({field: value for field, value in overrides.items() if field not in config.GRADE_ITEM_KEYS})
    return write_raw(storage.raw_ideal_grade_path(data_dir, slug, scene_id, attempt), grade)
