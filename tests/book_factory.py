"""Builds a split book on disk (book.json and chapter files) without needing an EPUB."""
import json

from scenework import config, storage

# A chapter with curly quotes, an em dash, and a sentence that runs across two lines.
CHAPTER_LINES = [
    "CHAPTER 2",
    "BE A MIRROR",
    "When your counterpart says “I’m angry,” repeat the last few words back to them — then stay quiet.",
    "Silence is the point of the technique. After you repeat the words, wait for the other",
    "person to fill the pause and explain more than they planned to.",
    "Never use it more than a few times in one conversation or it will sound like a trick.",
]
KEY_LESSON_LINES = [
    "KEY LESSONS",
    "Repeat the last three words of what your counterpart said and then stay silent for a few seconds.",
    "Rapport comes from patience and genuine curiosity about the other person in every conversation.",
]

# Quotes that exist in CHAPTER_LINES once normalized.
QUOTE_CURLY = 'When your counterpart says "I\'m angry," repeat the last few words back to them - then stay quiet.'
QUOTE_ACROSS_LINES = ("Silence is the point of the technique. After you repeat the words, wait for the other "
                      "person to fill the pause and explain more than they planned to.")
QUOTE_NOT_IN_BOOK = "This sentence was invented by the analyst and is not in the chapter at all."


def make_split_book(data_dir, slug="demo", chapters=None, key_lessons=None):
    """Write chapters/NN.txt, key_lessons/NN.txt and book.json under <data_dir>/books/<slug>/.

    chapters: {number: [lines]}; key_lessons: {number: [lines]}. Defaults: chapter 2 only,
    with key lessons, plus chapter 1 without key lessons.
    """
    chapters = chapters if chapters is not None else {1: ["CHAPTER 1", "Intro text for the first chapter."],
                                                       2: CHAPTER_LINES}
    key_lessons = key_lessons if key_lessons is not None else {2: KEY_LESSON_LINES}
    folder = storage.book_dir(data_dir, slug)
    records = []
    for number, lines in chapters.items():
        name = config.TEXT_FILE_NAME_FORMAT.format(number=number)
        storage.write_text_atomic(folder / config.CHAPTERS_DIR_NAME / name, "".join(l + "\n" for l in lines))
        lessons_file = None
        if number in key_lessons:
            lessons_file = f"{config.KEY_LESSONS_DIR_NAME}/{name}"
            storage.write_text_atomic(folder / lessons_file, "".join(l + "\n" for l in key_lessons[number]))
        records.append({"number": number, "title": f"Chapter {number}", "subtitle": None,
                        "text_file": f"{config.CHAPTERS_DIR_NAME}/{name}", "key_lessons_file": lessons_file,
                        "word_count": 10})
    storage.write_json_atomic(folder / config.BOOK_JSON_NAME, {"schema_version": 1, "slug": slug,
                                                                "title": f"Book {slug}", "chapters": records})
    return folder


def card(technique="Mirroring", quote=QUOTE_CURLY, **overrides):
    """One raw analyst card (the five fields), with optional overrides."""
    base = {"technique": technique, "when_to_use": "When someone is upset.", "how": "Repeat the last words.",
            "common_misuse": "Overusing it.", "quote": quote}
    base.update(overrides)
    return base


def write_raw(path, content):
    """Write a raw reply file. A dict is written as JSON, a string as it is."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
    return path


def write_analyst_reply(data_dir, slug, chapter, attempt, cards, chapter_value=None):
    """Write raw/analyst-NN-aK.json holding a well-formed reply with the given cards."""
    reply = {"chapter": chapter if chapter_value is None else chapter_value, "cards": cards}
    return write_raw(storage.raw_analyst_path(data_dir, slug, chapter, attempt), reply)


PROFILE = {
    "work": "I manage a small support team and negotiate deadlines with the sales department every week.",
    "daily_life": "I split chores with my partner and argue with my landlord about repairs to the flat.",
    "improve": "I want to stay calm when someone pushes back and ask better questions in tense talks.",
}
# Passages that exist in PROFILE.
PROFILE_QUOTE_WORK = "negotiate deadlines with the sales department every week"
PROFILE_QUOTE_LIFE = "argue with my landlord about repairs to the flat"


def write_profile(data_dir, profile=None):
    """Write data/profile.json (the default profile unless one is given)."""
    return write_raw(storage.profile_path(data_dir), PROFILE if profile is None else profile)


def write_cards_file(data_dir, slug, chapter, ids):
    """Write cards/NN.json holding minimal cards with the given ids."""
    cards = [{"id": card_id, "chapter": chapter, "technique": f"Technique {card_id}"} for card_id in ids]
    storage.write_json_atomic(storage.cards_path(data_dir, slug, chapter),
                              {"schema_version": 1, "chapter": chapter, "cards": cards})


def group(primary, duplicates=(), related=(), centrality=3, relevance=3, quote=PROFILE_QUOTE_WORK,
          reason="It is central and fits the user's work.", **overrides):
    """One ranker group, with optional overrides."""
    base = {"primary": primary, "duplicates": list(duplicates), "related": list(related),
            "centrality": centrality, "relevance": relevance, "profile_quote": quote, "reason": reason}
    base.update(overrides)
    return base


def write_ranking_reply(data_dir, slug, attempt, groups):
    """Write raw/ranking-aK.json holding a reply with the given groups."""
    return write_raw(storage.raw_ranking_path(data_dir, slug, attempt), {"groups": groups})


FOCUS_TEXT = "someone pushes back hard or gives me an ultimatum and I fold"


def write_focus_reply(data_dir, slug, attempt, card_ids, focus=FOCUS_TEXT):
    """Write raw/focus-aK.json holding a reply that names the given cards for the focus text."""
    return write_raw(storage.raw_focus_path(data_dir, slug, attempt), {"focus": focus, "card_ids": list(card_ids)})


# --- Books ready for scenes ------------------------------------------------------------------------------
TECHNIQUES = {"c01-01": "Mirroring (echo)", "c01-02": "Labeling emotions", "c02-01": "Calibrated questions"}
CARD_CHAPTERS = {1: ["c01-01", "c01-02"], 2: ["c02-01"]}


def card_quote(card_id):
    """A quote that is long enough and unique to one card."""
    return f"Quote of {card_id} says to stay calm and curious while the other side keeps talking."


def write_full_cards(data_dir, slug):
    """Write cards/01.json and cards/02.json with complete cards (every field of a stored card)."""
    for chapter, ids in CARD_CHAPTERS.items():
        cards = [{"id": card_id, "chapter": chapter, "technique": TECHNIQUES[card_id],
                  "when_to_use": f"When {card_id} applies.", "how": f"Do {card_id}.",
                  "common_misuse": f"Misusing {card_id}.", "quote": card_quote(card_id)} for card_id in ids]
        storage.write_json_atomic(storage.cards_path(data_dir, slug, chapter),
                                  {"schema_version": 1, "chapter": chapter, "cards": cards})


def make_ranked_book(data_dir, slug="demo", groups=None):
    """A split book with a valid profile, full cards and a current ranking. Active order: c01-01, c01-02, c02-01.

    groups replaces the default ranker groups (centrality and relevance 5, 4 and 3 for the three cards).
    """
    from scenework import ranking
    make_split_book(data_dir, slug)
    write_profile(data_dir)
    write_full_cards(data_dir, slug)
    if groups is None:
        groups = [group("c01-01", centrality=5, relevance=5), group("c01-02", centrality=4, relevance=4),
                  group("c02-01", centrality=3, relevance=3)]
    write_ranking_reply(data_dir, slug, 1, groups)
    ranking.check_ranking(data_dir, slug, 1)
    return data_dir


def good_brief(scene_id, **overrides):
    """A brief that passes every check for any card of make_ranked_book."""
    brief = {"scene_id": scene_id,
             "counterpart_role": "Dana, a sales lead who wants the support team to move faster.",
             "scene": "You meet Dana on Monday morning. She just heard that the release slips by a week.",
             "counterpart_wants": "A firm date she can give to her own boss.",
             "hidden_concern": "She promised the date to a big client and fears losing the account.",
             "gives_ground_if": "She feels her client pressure has been heard and sees a safe next step.",
             "holds_if": "She feels brushed off or given vague promises.",
             "leaves_if": "The talk goes in circles, or you waste her time.",
             "how_they_argue": "She answers what you say and gives her reasons; she eases off once she feels heard.",
             "opening_line": "I need a straight answer: when will it ship?",
             "profile_basis": PROFILE_QUOTE_WORK}
    brief.update(overrides)
    return brief


def write_brief(data_dir, slug, scene_id, brief):
    """Write scenes/<scene id>.brief.json the way the scenario writer would."""
    return write_raw(storage.scene_brief_path(data_dir, slug, scene_id), brief)


def groups_with_scores(*scores):
    """Ranker groups for c01-01, c01-02 and c02-01 (in that order) with the given (centrality, relevance) pairs."""
    return [group(card_id, centrality=centrality, relevance=relevance)
            for card_id, (centrality, relevance) in zip(("c01-01", "c01-02", "c02-01"), scores)]


def write_grade_at(data_dir, slug, scene_id, card_id, score, time, setting="work", record_type="grade"):
    """Append a history record with a chosen "time", so a test can set the order of grades across books.

    record_type "ungraded" writes a scene without a score.
    """
    record = {"type": record_type, "time": time, "scene_id": scene_id, "card_id": card_id, "setting": setting}
    if record_type == "grade":
        record["score"] = score
    storage.append_jsonl(storage.history_path(data_dir, slug), record)
