"""Every constant used by the splitter and the card, recall, profile and ranking checks, defined once."""
from pathlib import Path

# --- Locations -------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = PROJECT_ROOT / "data"
BOOKS_DIR_NAME = "books"
CHAPTERS_DIR_NAME = "chapters"
KEY_LESSONS_DIR_NAME = "key_lessons"
JSON_FILE_SUFFIX = ".json"
BOOK_JSON_NAME = "book" + JSON_FILE_SUFFIX
LOGS_DIR_NAME = "logs"
LOG_FILE_NAME = "debug.log"
LOGGER_NAME = "scenework"
LOG_HANDLER_NAME = "scenework-debug-file"
SCHEMA_VERSION = 1
SLUG_PATTERN = r"^[a-z0-9-]+$"

# --- Output text files: one file per chapter, named by its number ---------
TEXT_FILE_SUFFIX = ".txt"
TEXT_FILE_NAME_FORMAT = "{number:02d}" + TEXT_FILE_SUFFIX

# --- Input file types ------------------------------------------------------
EPUB_SUFFIX = ".epub"
PDF_SUFFIX = ".pdf"
UNSUPPORTED_BOOK_MESSAGE = "Unsupported book file type '{suffix}'. Use an EPUB or a PDF."

# --- Limits for untrusted zip files: EPUB books and DOCX resumes (bytes) ----
MAX_MEMBER_BYTES = 50 * 1024 * 1024
MAX_TOTAL_BYTES = 300 * 1024 * 1024

# --- EPUB structure --------------------------------------------------------
CONTAINER_PATH = "META-INF/container.xml"
XHTML_MEDIA_TYPE = "application/xhtml+xml"
NCX_MEDIA_TYPE = "application/x-dtbncx+xml"
NAV_PROPERTY = "nav"
OPS_NAMESPACE = "http://www.idpf.org/2007/ops"
TOC_NAV_TYPE = "toc"

# --- PDF books ---------------------------------------------------------------
# A book PDF is read page by page into memory. A real book is a few MB; the file limit stops a
# file that is far larger than any book, and the page limit stops a file with an absurd page count
# (extracting text from every page takes time and memory in proportion to the page count).
MAX_BOOK_PDF_BYTES = 100 * 1024 * 1024
MAX_BOOK_PDF_PAGES = 2000
# A PDF has one flat run of pages, so all its text is stored under this one document name.
PDF_DOCUMENT_NAME = "pdf-pages"
# A letter followed by a hyphen at the end of a line is a word split over two lines.
PDF_LINE_HYPHEN_PATTERN = r"[^\W\d_]-$"
PDF_NO_BOOKMARKS_MESSAGE = ("This PDF has no bookmarks, so its chapters cannot be found. "
                            "Use an EPUB, or a PDF with bookmarks.")
PDF_ENCRYPTED_MESSAGE = ("The PDF is encrypted in a way this tool cannot read. "
                         "Save it again without protection, or use an EPUB.")
PDF_UNREADABLE_MESSAGE = "The PDF could not be read. It may be damaged or protected with a password."
# pypdf prints its own warnings (for example about a damaged cross-reference table) through this logger.
PYPDF_LOGGER_NAME = "pypdf"

# --- Blocks of book text ---------------------------------------------------
HEADING_TAGS = frozenset({"h1", "h2", "h3", "h4", "h5", "h6"})
BLOCK_TAGS = HEADING_TAGS | frozenset(
    {"p", "li", "pre", "blockquote", "dd", "dt", "td", "figcaption"}
)
# A container ends the run of text before it and starts a new run after it.
# Every other element is inline: its text flows into the run around it.
CONTAINER_TAGS = BLOCK_TAGS | frozenset(
    {"div", "section", "article", "aside", "header", "footer", "main", "nav", "body", "figure"}
)
BOLD_TAGS = frozenset({"b", "strong"})
LINE_BREAK_TAGS = frozenset({"br"})
# Elements whose content is not book text.
IGNORED_TAGS = frozenset({"head", "script", "style"})
BODY_TAG = "body"

# --- Sections --------------------------------------------------------------
SUBTITLE_SEPARATOR = " | "
SKIPPED_SECTION_TITLES = frozenset({
    "cover", "title page", "dedication", "contents", "table of contents",
    "acknowledgments", "acknowledgements", "notes", "endnotes", "index",
    "credits", "copyright", "bibliography", "references", "also by",
    "about the author", "about the authors", "about the publisher",
})
SKIPPED_SECTION_PREFIXES = ("about the ", "praise for ", "also by ")
SKIP_REASON_MATTER = "front or back matter"
KEY_LESSON_HEADINGS = frozenset({
    "key lessons", "key takeaways", "key points", "chapter summary", "summary",
})

# --- Checks ----------------------------------------------------------------
MIN_CHAPTER_WORDS = 300
TITLE_SEARCH_TOKENS = 60
CHECK_TOC_TARGETS = "toc_targets_exist"
CHECK_TOC_ORDER = "toc_in_reading_order"
CHECK_HAS_CHAPTER = "at_least_one_chapter"
CHECK_MIN_WORDS = "chapter_min_words"
CHECK_TITLE_AT_START = "chapter_title_at_start"


# --- Files of the card and recall checks (all inside the book folder) ------
RAW_DIR_NAME = "raw"
CARDS_DIR_NAME = "cards"
RECALL_DIR_NAME = "recall"
CHECKS_LOG_NAME = "checks.jsonl"
# Files that a newer run replaces are moved here, never deleted.
SUPERSEDED_DIR_NAME = "superseded"
SUPERSEDED_TIME_FORMAT = "%Y%m%dT%H%M%S%f"
SUPERSEDED_PATH_SEPARATOR = "--"    # replaces "/" in the file's path inside the book folder
RAW_ANALYST_NAME_FORMAT = "analyst-{chapter:02d}-a{attempt}" + JSON_FILE_SUFFIX
RAW_RECALL_NAME_FORMAT = "recall-{chapter:02d}" + JSON_FILE_SUFFIX
CHAPTER_JSON_NAME_FORMAT = "{chapter:02d}" + JSON_FILE_SUFFIX
CARD_ID_FORMAT = "c{chapter:02d}-{index:02d}"

# --- Passage matching: characters that are treated as the same ------------
# Matching text is normalized in three steps: these characters are replaced, then
# NFKC is applied, then these characters are replaced again (NFKC itself turns some
# characters, such as U+FE58, into dashes, and U+2033 into two single primes).
SINGLE_QUOTE_CHARS = "\u2018\u2019\u201a\u2032"
DOUBLE_QUOTE_CHARS = "\u201c\u201d\u201e\u2033"
DASH_CHARS = "\u2013\u2014\u2012\u2015"
MATCH_CHAR_MAP = {
    **{ord(char): "'" for char in SINGLE_QUOTE_CHARS},
    **{ord(char): '"' for char in DOUBLE_QUOTE_CHARS},
    **{ord(char): "-" for char in DASH_CHARS},
}
ELLIPSES = ("...", "\u2026")
# Longest piece of a passage that is written into a log line or a message.
PREVIEW_CHARS = 80

# --- Analyst output and card checks ----------------------------------------
MAX_CARDS_PER_CHAPTER = 15
MAX_CARD_FIELD_CHARS = 1500
QUOTE_MIN_WORDS = 6
QUOTE_MAX_WORDS = 80
MAX_ANALYST_ATTEMPTS = 3
ANALYST_KEYS = frozenset({"chapter", "cards"})
CARD_FIELDS = ("technique", "when_to_use", "how", "common_misuse", "quote")
STATUS_ACCEPTED = "accepted"
STATUS_ACCEPTED_WITH_DROPS = "accepted_with_drops"
STATUS_RETRY = "retry"
STATUS_FAILED = "failed"
STATUS_OK = "ok"
STATUS_RESET = "reset"
QUOTE_NOT_FOUND_PROBLEM = "Quote not found in chapter: {quote}"

# --- Recall check ----------------------------------------------------------
RECALL_KEYS = frozenset({"chapter", "lessons"})
LESSON_KEYS = frozenset({"lesson", "practicable", "covered_by"})
LESSON_MIN_WORDS = 6
LESSON_MAX_WORDS = 60

# --- Records in checks.jsonl: the "check" field of each record --------------
CHECK_ANALYST_SCHEMA = "analyst_schema"
CHECK_CARD_QUOTE = "card_quote"
CHECK_CARD_DROPPED = "card_dropped"
CHECK_CARDS_RESULT = "cards_result"
CHECK_FILE_SUPERSEDED = "file_superseded"
CHECK_RECALL_RESULT = "recall_result"
STATUS_REJECTED = "rejected"

# --- Profile ---------------------------------------------------------------
PROFILE_FILE_NAME = "profile" + JSON_FILE_SUFFIX
# The three answers the user gives once, in the order they are asked, each with its longest allowed length.
PROFILE_FIELD_MAX_CHARS = {"work": 2000, "daily_life": 4000, "improve": 2000}
PROFILE_FIELDS = tuple(PROFILE_FIELD_MAX_CHARS)

# --- Resume (data/resume.txt): optional text taken from the user's resume file ----
RESUME_FILE_NAME = "resume" + TEXT_FILE_SUFFIX
MAX_RESUME_CHARS = 20000
# The type of a resume file is decided by its extension (compared in lower case).
RESUME_PDF_SUFFIX = ".pdf"
RESUME_DOCX_SUFFIX = ".docx"
RESUME_TEXT_SUFFIXES = (".txt", ".md")
RESUME_OLD_DOC_SUFFIX = ".doc"
MAX_RESUME_FILE_BYTES = 10 * 1024 * 1024
# The names of the supported types for a message, built from the suffix constants: "PDF, DOCX, TXT and MD".
_RESUME_TYPE_NAMES = [suffix.lstrip(".").upper()
                      for suffix in (RESUME_PDF_SUFFIX, RESUME_DOCX_SUFFIX, *RESUME_TEXT_SUFFIXES)]
RESUME_SUPPORTED_TYPES = ", ".join(_RESUME_TYPE_NAMES[:-1]) + " and " + _RESUME_TYPE_NAMES[-1]
RESUME_PDF_ENCRYPTED_MESSAGE = ("The PDF is encrypted in a way this tool cannot read. "
                                "Save it again without protection, or as DOCX.")
RESUME_OLD_DOC_MESSAGE = "Old .doc files are not supported. Save it as PDF or DOCX and try again."
RESUME_NO_TEXT_MESSAGE = ("No text was found in the file. It may be a scanned image; "
                          "export it as a PDF with text or as DOCX.")
# The text of a Word file is in this part of its zip file.
DOCX_BODY_PATH = "word/document.xml"
WORD_NAMESPACE = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
MARKUP_COMPATIBILITY_NAMESPACE = "http://schemas.openxmlformats.org/markup-compatibility/2006"

# --- Ranking ---------------------------------------------------------------
RANKING_JSON_NAME = "ranking" + JSON_FILE_SUFFIX
RAW_RANKING_NAME_FORMAT = "ranking-a{attempt}" + JSON_FILE_SUFFIX
RAW_RANKING_NAME_PATTERN = "ranking-a*" + JSON_FILE_SUFFIX
MAX_RANKER_ATTEMPTS = 3
RANKING_KEYS = frozenset({"groups"})
GROUP_KEYS = frozenset({"primary", "duplicates", "related", "centrality", "relevance",
                        "profile_quote", "reason"})
SCORE_MIN = 0
SCORE_MAX = 5
PROFILE_QUOTE_MIN_WORDS = 3
PROFILE_QUOTE_MAX_WORDS = 40
RANKING_STATUS_MISSING = "missing"
RANKING_STATUS_CURRENT = "current"
RANKING_STATUS_STALE = "stale"
CHECK_RANKING_PROBLEM = "ranking_problem"
CHECK_RANKING_RESULT = "ranking_result"
RANKING_REJECTED_MESSAGE = ("The ranker's answer was rejected on every attempt. "
                            "The reasons are in " + CHECKS_LOG_NAME + ".")
NO_CARDS_MESSAGE = "There are no cards to rank."

# --- Focus: the situation the user asks to practise (data/books/<slug>/focus.json) ---------
# The focus matcher names the cards that fit the user's words; the check keeps only the primary card
# of each ranking group and writes focus.json. One focus serves one scene.
FOCUS_JSON_NAME = "focus" + JSON_FILE_SUFFIX
RAW_FOCUS_NAME_FORMAT = "focus-a{attempt}" + JSON_FILE_SUFFIX
RAW_FOCUS_NAME_PATTERN = "focus-a*" + JSON_FILE_SUFFIX
MAX_FOCUS_ATTEMPTS = 3
FOCUS_MAX_CHARS = 400
FOCUS_MAX_CARDS = 10
FOCUS_KEYS = frozenset({"focus", "card_ids"})
# The fields of focus.json: the matcher's two fields and the schema version.
FOCUS_FILE_KEYS = frozenset({"schema_version", *FOCUS_KEYS})
STATUS_NO_MATCH = "no_match"
CHECK_FOCUS_PROBLEM = "focus_problem"
CHECK_FOCUS_RESULT = "focus_result"
FOCUS_MISSING_MESSAGE = "There is no focus to practise. Ask for it again."
FOCUS_OUT_OF_DATE_MESSAGE = "The focus does not fit the ranking any more. Ask for it again."

# --- History of practice (data/books/<slug>/history.jsonl) -----------------
HISTORY_LOG_NAME = "history.jsonl"
HISTORY_GRADE = "grade"
HISTORY_UNGRADED = "ungraded"
HISTORY_OVERRULE = "overrule"
HISTORY_UNDO = "undo"
# Record type -> the shapes it may have: each shape lists the fields besides "type" and the "time" the log
# adds. The first shape is the one a new record has. A later shape is an older one that is still read: an
# overrule written before scenes could have two cards has no "card_id" and applies to the scene's only card.
HISTORY_FIELDS = {
    HISTORY_GRADE: (("scene_id", "card_id", "setting", "score"),),
    HISTORY_UNGRADED: (("scene_id", "card_id", "setting"),),
    HISTORY_OVERRULE: (("scene_id", "card_id", "score"), ("scene_id", "score")),
    HISTORY_UNDO: (("scene_id",),),
}
GRADE_SCORE_MIN = 0
GRADE_SCORE_MAX = 3

# --- Scheduler -------------------------------------------------------------
# A card whose latest score is below WEAK_SCORE is weak and is practised again soon.
WEAK_SCORE = 2
# A weak card comes back only after at least this many other graded scenes since its latest grade.
WEAK_REPEAT_GAP = 2
# How many of a card's latest scores are averaged to order weak cards.
RECENT_GRADES = 3
# A scene may practise a second, related card together with the main card. It does so only when at
# least this many graded scenes have happened since the last scene that did (or, when none did, in all).
PAIR_SCENE_GAP = 3
# A scene has one card, or two when it is a pair scene.
MAX_SCENE_CARDS = 2
# The places a scene can be set in. The names are also the profile answers that describe them.
SETTINGS = ("work", "daily_life")

# --- Difficulty ------------------------------------------------------------
# How hard the other person is to move, from the easiest to the hardest. A card's level is never
# stored: difficulty.py works it out from the card's effective scores, which start at DIFFICULTY_START.
# A score of DIFFICULTY_UP_SCORE moves the level one step up, a score of DIFFICULTY_DOWN_SCORE or
# lower moves it one step down, and any other score keeps it.
DIFFICULTY_LEVELS = ("easy", "firm", "hard")
DIFFICULTY_START = "easy"
DIFFICULTY_UP_SCORE = 3
DIFFICULTY_DOWN_SCORE = 1

# --- Scenes ----------------------------------------------------------------
SCENES_DIR_NAME = "scenes"
SCENE_STATE_SUFFIX = ".state.json"
SCENE_KEY_SUFFIX = ".key.json"
SCENE_BRIEF_SUFFIX = ".brief.json"
SCENE_TRANSCRIPT_SUFFIX = ".transcript.jsonl"
ACTIVE_SCENE_FILE_NAME = "active_scene.json"
PENDING_BRIEF_FILE_NAME = "pending_brief.json"
RAW_BRIEF_NAME_FORMAT = "brief-{scene_id}-a{attempt}" + JSON_FILE_SUFFIX
SCENE_ID_PREFIX = "s"
SCENE_ID_TIME_FORMAT = "%Y%m%d-%H%M%S"
SCENE_ID_RANDOM_BYTES = 2
SCENE_ID_BODY = r"s[0-9]{8}-[0-9]{6}-[0-9a-f]{4}"
SCENE_ID_PATTERN = "^" + SCENE_ID_BODY + "$"
SCENE_PENDING = "pending"        # the answer key is written, the brief is not accepted yet
SCENE_READY = "ready"            # the brief is accepted
SCENE_PLAYING = "playing"
SCENE_ENDED = "ended"
SCENE_FINISHED = "finished"
SCENE_ABANDONED = "abandoned"
SCENE_STATUSES = frozenset({SCENE_PENDING, SCENE_READY, SCENE_PLAYING, SCENE_ENDED,
                            SCENE_FINISHED, SCENE_ABANDONED})
# Scenes whose brief was accepted at some point; their "scene" text is used as an earlier scene.
SCENE_BRIEF_ACCEPTED_STATUSES = frozenset({SCENE_READY, SCENE_PLAYING, SCENE_ENDED, SCENE_FINISHED})
# "difficulty" is the level the scene was created with (one of DIFFICULTY_LEVELS). A state file written
# before the field existed has the other set of keys and is read with difficulty null.
SCENE_STATE_KEYS = frozenset({"scene_id", "slug", "card_id", "setting", "difficulty", "status", "brief_attempts",
                              "created", "updated"})
# "cards" lists the full card of the scene (the main card first, then the second card of a pair scene).
# "focus" is the user's own words for the situation to practise, or null. An answer key written before the
# field existed has the other set of keys and is read with focus null. An answer key written before pair
# scenes has one "card" instead of "cards" and is read with "cards" holding that card.
SCENE_KEY_KEYS = frozenset({"schema_version", "scene_id", "cards", "setting", "previous_scenes", "focus"})
SCENE_KEY_KEYS_WITHOUT_FOCUS = SCENE_KEY_KEYS - {"focus"}
# session_id is the Claude Code session that started the scene (null when it could not be read).
# An active scene file written before the field existed has the other set of keys and is read as null.
ACTIVE_SCENE_KEYS = frozenset({"scene_id", "slug", "turn", "status", "end_reason", "session_id"})
ACTIVE_SCENE_KEYS_WITHOUT_SESSION = ACTIVE_SCENE_KEYS - {"session_id"}
# Commands run by Claude Code's Bash tool have this variable; it equals the "session_id" field of every hook input.
SESSION_ID_ENV_VAR = "CLAUDE_CODE_SESSION_ID"
PENDING_BRIEF_KEYS = frozenset({"scene_id", "brief_path"})
MAX_PREVIOUS_SCENES = 5
NO_TECHNIQUES_MESSAGE = "There are no techniques to practise."
# No book passes the readiness check (split, valid profile, current ranking), so there is nothing to practise.
NO_BOOK_READY_MESSAGE = "No book is ready for practice. Type /practice followed by the path of a book."
# Reasons a split book is not ready for practice (written to the debug log).
NOT_READY_NO_PROFILE = "the profile is missing or not valid"
NOT_READY_RANKING = "the ranking is {state}"

# --- Scene brief written by the scenario writer ----------------------------
BRIEF_FIELDS = ("scene_id", "counterpart_role", "scene", "counterpart_wants", "hidden_concern",
                "gives_ground_if", "holds_if", "leaves_if", "how_they_argue", "opening_line",
                "profile_basis")
# The only field that may name the technique or copy the quote is this one,
# and it is never shown to the roleplay partner.
BRIEF_PROFILE_BASIS = "profile_basis"
MAX_BRIEF_FIELD_CHARS = 1500
MAX_BRIEF_ATTEMPTS = 3
BRIEF_MISSING_PROBLEM = "brief file was not written"
BRIEF_WITHHELD_PROBLEM = "a problem message was withheld because it quoted the answer key"
CHECK_SCENE_PREPARED = "scene_prepared"
CHECK_SCENE_STATUS = "scene_status"      # one record per status change of a scene
CHECK_BRIEF_RESULT = "brief_result"

# --- Guards run by Claude Code hooks ---------------------------------------
SCENE_WRITER_AGENT = "scenario-writer"
IDEAL_WRITER_AGENT = "ideal-writer"
FOCUS_MATCHER_AGENT = "focus-matcher"
# Agents that may read the answer key. The ideal writer reads the key and the grade file. The focus
# matcher reads the cards (a protected folder); it runs before a scene is prepared, never during one.
KEY_READER_AGENTS = frozenset({"judge", SCENE_WRITER_AGENT, IDEAL_WRITER_AGENT, FOCUS_MATCHER_AGENT,
                               "ranker", "recall-checker"})
# While a scene is in play (data/active_scene.json or data/pending_brief.json exists) a
# caller that is not a key reader may read nothing inside the data folder. Otherwise it
# may not read the files below, which hold the answer key or reveal the technique:
# cards, raw agent replies, older copies of both, the ranking, the recall results, the
# check log (technique names and quotes), the focus file (card ids), the history (card ids), and each scene's
# state file (card id), key file, grade file and ideal conversation file (its notes name
# the technique).
PROTECTED_BOOK_DIRS = frozenset({CARDS_DIR_NAME, RAW_DIR_NAME, SUPERSEDED_DIR_NAME, RECALL_DIR_NAME})
PROTECTED_BOOK_FILES = frozenset({RANKING_JSON_NAME, FOCUS_JSON_NAME, CHECKS_LOG_NAME, HISTORY_LOG_NAME})
SCENE_GRADE_SUFFIX = ".grade.json"
SCENE_IDEAL_SUFFIX = ".ideal.json"
PROTECTED_SCENE_SUFFIXES = (SCENE_KEY_SUFFIX, SCENE_GRADE_SUFFIX, SCENE_IDEAL_SUFFIX, SCENE_STATE_SUFFIX)
# The only shell commands the main session may run while a scene is in play: the book
# tool, with arguments made only of letters, digits, space, "_", ".", "/" and "-".
# No quote, "$", ";", "&", "|", "<", ">", backtick or newline can appear.
ALLOWED_SCENE_COMMAND_PATTERN = r"\.venv/bin/python -m scenework [A-Za-z0-9 _./-]+"
# The command is split on single spaces. These are its first three words.
SCENE_COMMAND_PREFIX = (".venv/bin/python", "-m", "scenework")
# While a scene is in play only these (group, subcommand) pairs may run. Every other
# command could print the answer key (ranking check prints the practice order) or
# change files the scene depends on. The scene finish, grade, overrule and undo
# commands are allowed because they refuse to run while a scene is in play.
# The scene check-ideal and accept-ideal commands are not listed: they run after
# scene finish has removed active_scene.json, when this guard no longer applies, and
# during a scene they print techniques and grades, so the guard refusing them is correct.
ALLOWED_SCENE_SUBCOMMANDS = frozenset({
    ("scene", "status"), ("scene", "prepare"), ("scene", "start"), ("scene", "check-brief"),
    ("scene", "abandon"), ("scene", "finish"), ("scene", "grade"), ("scene", "overrule"),
    ("scene", "undo"), ("profile", "check"), ("book", "status"), ("book", "list"),
})
# Arguments that start with this are options (such as --data-dir) and are not allowed in a scene.
OPTION_PREFIX = "-"
NOT_DURING_SCENE_MESSAGE = "Not available during a practice scene."

# --- Roleplay: the hooks that run during a scene ---------------------------
PROMPT_HOOK_EVENT = "UserPromptSubmit"
# The text the hooks give to the model is in Markdown files, not in code.
TEMPLATES_DIR = PROJECT_ROOT / ".claude" / "skills" / "practice" / "templates"
PARTNER_TURN_TEMPLATE = "partner_turn.md"
USER_STOPPED_TEMPLATE = "user_stopped.md"
SCENE_OVER_TEMPLATE = "scene_over.md"
# A message that starts with this is a slash command, not a line of the roleplay.
SLASH_PREFIX = "/"
# The user ends a scene by typing this word (compared after strip and lower case).
STOP_WORD = "stop"
# Why a scene ended. The partner's end marker names deal or walk-away.
END_REASON_DEAL = "deal"
END_REASON_WALK_AWAY = "walk-away"
END_REASON_USER_STOP = "user-stop"
END_REASONS = frozenset({END_REASON_DEAL, END_REASON_WALK_AWAY, END_REASON_USER_STOP})
# A line that is only this ends the scene (the partner writes it on its own line).
END_MARKER_PATTERN = rf"^\[SCENE OVER: ({END_REASON_DEAL}|{END_REASON_WALK_AWAY})\]$"
SPEAKER_USER = "user"
SPEAKER_PARTNER = "partner"
SPEAKERS = frozenset({SPEAKER_USER, SPEAKER_PARTNER})
# Fields of one transcript line; the log adds "time".
TRANSCRIPT_KEYS = frozenset({"time", "speaker", "turn", "text"})

# --- Usage log (data/logs/usage.jsonl) -------------------------------------
USAGE_LOG_NAME = "usage.jsonl"
USAGE_RUN_SUBAGENT = "subagent"
USAGE_RUN_ROLEPLAY = "roleplay"
# Claude Code's name for a message it wrote itself (not a model reply); it is not a model that was used.
SYNTHETIC_MODEL = "<synthetic>"
TRANSCRIPT_ASSISTANT_TYPE = "assistant"
TRANSCRIPT_USER_TYPE = "user"
# The "type" of a content block that holds text, in the transcript of a subagent.
TRANSCRIPT_TEXT_BLOCK_TYPE = "text"
TRANSCRIPT_TOOL_USE_BLOCK_TYPE = "tool_use"
USAGE_TOKEN_KEYS = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")

# --- Saving the final message of a subagent --------------------------------
CHECK_OUTPUT_CAPTURE = "output_capture"
# Where a saved final message came from: the hook's own field, or the subagent's transcript file.
CAPTURE_SOURCE_HOOK_FIELD = "hook field"
CAPTURE_SOURCE_TRANSCRIPT = "transcript"
CAPTURE_SOURCE_HANDBACK = "hand-back tool"
# The reason logged when a final message is saved, for each source.
CAPTURE_SAVED_REASONS = {CAPTURE_SOURCE_HOOK_FIELD: "saved", CAPTURE_SOURCE_TRANSCRIPT: "saved (from transcript)",
                         CAPTURE_SOURCE_HANDBACK: "saved (from hand-back tool)"}
# Claude Code adds this to the instructions of a subagent that runs in the background: "Your final
# report is delivered through SubagentHandback: when your work is complete, call
# SubagentHandback({message: <your full report>}). ... Only a SubagentHandback call reaches your caller as
# your result; plain text you write at the end is not delivered." So the last message of such a subagent
# can hold its whole answer only in the "message" input of a call to this tool, with no text block.
HANDBACK_TOOL_NAME = "SubagentHandback"
HANDBACK_MESSAGE_KEY = "message"
# The task message given to a subagent has exactly one line of this form.
OUTPUT_FILE_LINE_PATTERN = r"^Output file: (.+)$"
RAW_GRADE_NAME_FORMAT = "grade-{scene_id}-a{attempt}" + JSON_FILE_SUFFIX
RAW_IDEAL_NAME_FORMAT = "ideal-{scene_id}-a{attempt}" + JSON_FILE_SUFFIX
RAW_IDEAL_TRANSCRIPT_NAME_FORMAT = "ideal-{scene_id}-a{attempt}" + SCENE_TRANSCRIPT_SUFFIX
RAW_IDEAL_GRADE_NAME_FORMAT = "ideal-grade-{scene_id}-a{attempt}" + JSON_FILE_SUFFIX
# Each agent type that is saved, and the only file name it may be saved under (in raw/).
# The judge has two names: grade-... for a real scene and ideal-grade-... for an ideal conversation.
# The ideal writer's name ideal-s... cannot match either judge name, because the judge names
# continue with "grade-" after "ideal-" and the writer's continues with the scene id.
CAPTURE_AGENT_PATTERNS = {
    "book-analyst": r"analyst-[0-9]{2}-a[1-9]\.json",
    "recall-checker": r"recall-[0-9]{2}\.json",
    "ranker": r"ranking-a[1-9]\.json",
    FOCUS_MATCHER_AGENT: r"focus-a[1-9]\.json",
    "judge": r"(grade|ideal-grade)-" + SCENE_ID_BODY + r"-a[1-9]\.json",
    IDEAL_WRITER_AGENT: r"ideal-" + SCENE_ID_BODY + r"-a[1-9]\.json",
}

# --- Grading ---------------------------------------------------------------
MAX_JUDGE_ATTEMPTS = 3
# The judge's two yes/no answers about the partner.
PARTNER_FLAG_FIELDS = ("partner_in_character", "partner_fair")
# The judge's reply names the scene, holds one grade per card of the scene's key (in the key's order)
# and says how the partner did.
GRADE_KEYS = frozenset({"scene_id", "grades", *PARTNER_FLAG_FIELDS, "partner_notes"})
# One grade of the reply: the card it is for, and how the user did with that card.
GRADE_ITEM_KEYS = frozenset({"card_id", "score", "summary", "evidence", "alternative_technique"})
EVIDENCE_KEYS = frozenset({"user_line", "comment"})
# A quoted user line is at least this many words, so a single common word cannot pass as evidence.
MIN_EVIDENCE_WORDS = 3
# A score from this up needs at least one piece of evidence.
EVIDENCE_REQUIRED_FROM_SCORE = 1
CHECK_GRADE_QUOTE = "grade_quote"
CHECK_GRADE_RESULT = "grade_result"
STATUS_UNDONE = "undone"
STATUS_OVERRULED = "overruled"
SUMMARY_SCORE_DIGITS = 2

# --- Ideal conversation after a graded scene -------------------------------
MAX_IDEAL_ATTEMPTS = 3
MAX_IDEAL_LINE_CHARS = 1500
# The ideal conversation is a short model to learn from; this is not a limit on a real scene.
MAX_IDEAL_USER_LINES = 10
IDEAL_KEYS = frozenset({"scene_id", "card_ids", "lines", "takeaway"})
# A partner line has these keys; a user line also has a note (null or one sentence).
IDEAL_PARTNER_LINE_KEYS = frozenset({"speaker", "text"})
IDEAL_USER_LINE_KEYS = frozenset({"speaker", "text", "note", "replaces"})
CHECK_IDEAL_CHECK = "ideal_check"
CHECK_IDEAL_ACCEPT = "ideal_accept"

# --- Context status line (shown by Claude Code at the bottom of the screen) --
# From this share of the context window (a percent) the status line warns that replies may get worse.
CONTEXT_WARN_PERCENT = 65
CONTEXT_WARNING_TEXT = "long conversation, replies may get worse. Finish the scene, then /clear."

# --- Voice: the partner's lines are read aloud (off by default) -----------
VOICE_NAME = "en_US-lessac-medium"
VOICES_DIR_NAME = "voices"
VOICE_MODEL_SUFFIX = ".onnx"
VOICE_SETTINGS_FILE_NAME = "voice.json"
VOICE_SETTINGS_KEYS = frozenset({"enabled"})
# These are tried in this order, and every one found on the PATH is a fallback for the one before it:
# a player that exits with an error is skipped and the next one is tried. Each takes the wav file as its
# only argument. paplay (PulseAudio) also works on PipeWire systems; aplay is plain ALSA.
AUDIO_PLAYERS = ("paplay", "aplay", "pw-play")
# The speaker is a separate process, started as "python -m <this module> <data folder>"; the text arrives on stdin.
SPEAKER_MODULE = "scenework.speaker"
# Files of the speaker, all inside the voices folder.
SPEAKER_PID_FILE_NAME = "speaker.pid"
SPEECH_WAV_FILE_NAME = "speech.wav"
# Which transcript lines of the active scene have been spoken already.
SPOKEN_STATE_FILE_NAME = "spoken.json"
SPOKEN_STATE_KEYS = frozenset({"scene_id", "lines"})
# A pid below this is never signalled (0 is the caller's own group, 1 is init).
MIN_SPEAKER_PID = 2
PROC_CMDLINE_PATH_FORMAT = "/proc/{pid}/cmdline"
VOICE_STATE_ON = "on"
VOICE_STATE_OFF = "off"
SPEAKER_EXIT_OK = 0
SPEAKER_EXIT_FAILED = 1
# Longest part of a player's error output that is written to the debug log (the end of it).
PLAYER_STDERR_LOG_CHARS = 500
VOICE_NO_PLAYER_MESSAGE = ("No audio player was found. Install one of: " + ", ".join(AUDIO_PLAYERS)
                           + ". The voice stays as it was.")
VOICE_DOWNLOAD_FAILED_MESSAGE = "The voice could not be downloaded. Check the internet connection and try again."
