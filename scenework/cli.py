"""Command line for the book tools.

    python -m scenework split <book_path> [--data-dir DIR]
    python -m scenework cards reset <slug> <chapter> [--data-dir DIR]
    python -m scenework cards check <slug> <chapter> <attempt> [--data-dir DIR]
    python -m scenework recall check <slug> <chapter> [--data-dir DIR]
    python -m scenework profile check [--data-dir DIR]
    python -m scenework profile resume <file_path> [--data-dir DIR]
    python -m scenework ranking reset <slug> [--data-dir DIR]
    python -m scenework ranking check <slug> <attempt> [--data-dir DIR]
    python -m scenework book status <slug> [--data-dir DIR]
    python -m scenework focus reset <slug> [--data-dir DIR]
    python -m scenework focus check <slug> <attempt> [--data-dir DIR]
    python -m scenework scene prepare [--focused] [--data-dir DIR]
    python -m scenework scene check-brief <scene_id> [--data-dir DIR]
    python -m scenework scene start <scene_id> [--data-dir DIR]
    python -m scenework scene status [--data-dir DIR]
    python -m scenework scene abandon <scene_id> [--data-dir DIR]
    python -m scenework scene finish <scene_id> [--data-dir DIR]
    python -m scenework scene grade <scene_id> <attempt> [--data-dir DIR]
    python -m scenework scene check-ideal <scene_id> <attempt> [--data-dir DIR]
    python -m scenework scene accept-ideal <scene_id> <attempt> [--data-dir DIR]
    python -m scenework scene overrule <scene_id> <score> [<card_id>] [--data-dir DIR]
    python -m scenework scene undo <scene_id> [--data-dir DIR]
    python -m scenework practice summary <slug> [--data-dir DIR]
    python -m scenework progress [--data-dir DIR]
    python -m scenework book list [--data-dir DIR]
    python -m scenework voice on [--data-dir DIR]
    python -m scenework voice off [--data-dir DIR]
    python -m scenework voice status [--data-dir DIR]
    python -m scenework voice

The last form is the same as "voice status" and always uses the default data folder.

Every command prints its result as one JSON line. Arguments are validated
identifiers and numbers, the path of a book file, and the path of the user's own
resume file; text written by a model is never passed on the command line.
"""
import argparse
import json
import logging
import sys
from collections import namedtuple
from pathlib import Path

from scenework import (book_status, brief_check, cards, config, debuglog, focus, grading, ideal, profile, progress,
                       ranking, recall, resume, scenes, splitter, storage, voice_settings)
from scenework.errors import BookError

logger = logging.getLogger(__name__)

EXIT_OK = 0
EXIT_BOOK_ERROR = 1
# 2 is the code argparse uses for a command-line usage error, so internal errors use 3.
EXIT_INTERNAL_ERROR = 3

# What each command does, in the words used in error messages
# ("Could not <action>: ..."), and the function that runs it.
Command = namedtuple("Command", ["action", "run"])


def _run_split(args, data_dir):
    """Split the book and return the summary."""
    return splitter.split_book(args.book_path, data_dir)


def _run_cards_reset(args, data_dir):
    """Move a chapter's earlier cards, recall files and analyst replies out of the way."""
    return cards.reset_chapter(data_dir, args.slug, args.chapter)


def _run_cards_check(args, data_dir):
    """Check one analyst reply and return the result."""
    return cards.check_chapter(data_dir, args.slug, args.chapter, args.attempt)


def _run_recall_check(args, data_dir):
    """Check one recall report and return the result."""
    return recall.check_recall(data_dir, args.slug, args.chapter)


def _run_profile_check(args, data_dir):
    """Check the profile file and return its hash."""
    return profile.check_profile(data_dir)


def _run_profile_resume(args, data_dir):
    """Save the text of a resume file and return the number of characters."""
    return resume.import_resume(data_dir, args.file_path)


def _run_ranking_reset(args, data_dir):
    """Move the earlier ranking and ranker replies out of the way."""
    return ranking.reset_ranking(data_dir, args.slug)


def _run_ranking_check(args, data_dir):
    """Check one ranker reply and return the result. A reply that failed on the last attempt is an error."""
    result = ranking.check_ranking(data_dir, args.slug, args.attempt)
    if result["status"] == config.STATUS_FAILED:
        raise BookError(config.RANKING_REJECTED_MESSAGE)
    return result


def _run_focus_reset(args, data_dir):
    """Move the earlier focus and focus matcher replies out of the way."""
    return focus.reset_focus(data_dir, args.slug)


def _run_focus_check(args, data_dir):
    """Check one focus matcher reply and return the result (counts only, no card ids)."""
    return focus.check_focus(data_dir, args.slug, args.attempt)


def _run_book_status(args, data_dir):
    """Return what exists for each chapter of the book."""
    return book_status.status(data_dir, args.slug)


def _run_scene_prepare(args, data_dir):
    """Pick the next card and setting across the ready books and write the answer key; with --focused,
    only among the focus cards."""
    return scenes.prepare_scene(data_dir, focused=args.focused)


def _run_scene_check_brief(args, data_dir):
    """Check the scenario writer's brief."""
    return brief_check.check_brief(data_dir, args.scene_id)


def _run_scene_start(args, data_dir):
    """Start a ready scene and return its brief."""
    return scenes.start_scene(data_dir, args.scene_id)


def _run_scene_abandon(args, data_dir):
    """Give a scene up and clear its active and pending files."""
    return scenes.abandon_scene(data_dir, args.scene_id)


def _run_scene_finish(args, data_dir):
    """Finish an ended scene and return the paths the judge needs."""
    return scenes.finish_scene(data_dir, args.scene_id)


def _run_scene_grade(args, data_dir):
    """Check the judge's reply for a finished scene and record the grade."""
    return grading.grade_scene(data_dir, args.scene_id, args.attempt)


def _run_scene_check_ideal(args, data_dir):
    """Check the ideal writer's reply and write the transcript for the judge."""
    return ideal.check_ideal(data_dir, args.scene_id, args.attempt)


def _run_scene_accept_ideal(args, data_dir):
    """Check the judge's reply on the ideal conversation and accept it."""
    return ideal.accept_ideal(data_dir, args.scene_id, args.attempt)


def _run_scene_overrule(args, data_dir):
    """Replace the score of one card of a scene with the user's score."""
    return grading.overrule_grade(data_dir, args.scene_id, args.score, args.card_id)


def _run_scene_undo(args, data_dir):
    """Make a scene's grade stop counting."""
    return grading.undo_grade(data_dir, args.scene_id)


def _run_practice_summary(args, data_dir):
    """Show how practice has gone for each card, in the practice order."""
    return grading.practice_summary(data_dir, args.slug)


def _run_progress(args, data_dir):
    """Show how many techniques were practised across the ready books, at which level, and how many are weak."""
    return progress.practice_progress(data_dir)


def _run_book_list(args, data_dir):
    """List the books that are split."""
    return book_status.list_books(data_dir)


def _run_scene_status(args, data_dir):
    """Return the active scene, if any."""
    return scenes.scene_status(data_dir)


def _run_voice_on(args, data_dir):
    """Turn on reading the partner's lines aloud, after the voice model and an audio player are in place."""
    return voice_settings.turn_on(data_dir)


def _run_voice_off(args, data_dir):
    """Turn off reading the partner's lines aloud."""
    return voice_settings.turn_off(data_dir)


def _run_voice_status(args, data_dir):
    """Say whether the voice is on or off."""
    return voice_settings.status(data_dir)


COMMANDS = {
    "split": Command("split the book", _run_split),
    "cards reset": Command("reset the chapter", _run_cards_reset),
    "cards check": Command("check the cards", _run_cards_check),
    "recall check": Command("check the recall", _run_recall_check),
    "profile check": Command("check the profile", _run_profile_check),
    "profile resume": Command("save the resume", _run_profile_resume),
    "ranking reset": Command("reset the ranking", _run_ranking_reset),
    "ranking check": Command("check the ranking", _run_ranking_check),
    "focus reset": Command("reset the focus", _run_focus_reset),
    "focus check": Command("check the focus", _run_focus_check),
    "book status": Command("read the book status", _run_book_status),
    "scene prepare": Command("prepare the scene", _run_scene_prepare),
    "scene check-brief": Command("check the scene brief", _run_scene_check_brief),
    "scene start": Command("start the scene", _run_scene_start),
    "scene status": Command("read the scene status", _run_scene_status),
    "scene abandon": Command("abandon the scene", _run_scene_abandon),
    "scene finish": Command("finish the scene", _run_scene_finish),
    "scene grade": Command("grade the scene", _run_scene_grade),
    "scene check-ideal": Command("check the ideal conversation", _run_scene_check_ideal),
    "scene accept-ideal": Command("accept the ideal conversation", _run_scene_accept_ideal),
    "scene overrule": Command("overrule the grade", _run_scene_overrule),
    "scene undo": Command("undo the grade", _run_scene_undo),
    "practice summary": Command("summarise the practice", _run_practice_summary),
    "progress": Command("show the progress", _run_progress),
    "book list": Command("list the books", _run_book_list),
    "voice on": Command("turn on the voice", _run_voice_on),
    "voice off": Command("turn off the voice", _run_voice_off),
    "voice status": Command("read the voice setting", _run_voice_status),
}


def _add_command(subparsers, name, key, help_text, arguments, flags=()):
    """Add one command to a parser; key selects its entry in COMMANDS.

    arguments are (name, type) pairs, or (name, type, OPTIONAL) for an argument that may be left out
    (it is then None). flags are names of options without a value (such as "--focused"); each is True
    when it is given and False when it is not.
    """
    parser = subparsers.add_parser(name, help=help_text)
    for argument, kind, *optional in arguments:
        parser.add_argument(argument, type=kind, nargs="?" if optional else None)
    for flag in flags:
        parser.add_argument(flag, action="store_true")
    parser.add_argument("--data-dir", default=str(config.DEFAULT_DATA_DIR))
    parser.set_defaults(command_key=key)


def _scene_id_argument(text):
    """argparse type for a scene id: a usage error (exit code 2) if it does not have the scene id form."""
    try:
        return storage.validate_scene_id(text)
    except BookError as error:
        raise argparse.ArgumentTypeError(str(error)) from None


# Marks a command argument that may be left out (see _add_command).
OPTIONAL = True


# Commands that sit under a group word: group -> (name, help, arguments[, flags]) of each.
GROUPED_COMMANDS = {
    "cards": [
        ("reset", "move a chapter's earlier results out of the way", [("slug", str), ("chapter", int)]),
        ("check", "check an analyst reply", [("slug", str), ("chapter", int), ("attempt", int)]),
    ],
    "recall": [("check", "check a recall report", [("slug", str), ("chapter", int)])],
    "profile": [
        ("check", "check the user's profile", []),
        ("resume", f"save the text of a resume file ({config.RESUME_SUPPORTED_TYPES})",
         [("file_path", str)]),
    ],
    "ranking": [
        ("reset", "move the earlier ranking out of the way", [("slug", str)]),
        ("check", "check a ranker reply", [("slug", str), ("attempt", int)]),
    ],
    "focus": [
        ("reset", "move the earlier focus out of the way", [("slug", str)]),
        ("check", "check a focus matcher reply", [("slug", str), ("attempt", int)]),
    ],
    "book": [
        ("status", "show what exists for each chapter", [("slug", str)]),
        ("list", "list the books that are split", []),
    ],
    "voice": [
        ("on", "read the partner's lines aloud", []),
        ("off", "stop reading the partner's lines aloud", []),
        ("status", "show whether the voice is on or off", []),
    ],
    "practice": [("summary", "show how practice has gone for each card", [("slug", str)])],
    "scene": [
        ("prepare", "pick the next card across the ready books and write the scene's answer key", [],
         ["--focused"]),
        ("check-brief", "check the scenario writer's brief", [("scene_id", _scene_id_argument)]),
        ("start", "start a ready scene and show its brief", [("scene_id", _scene_id_argument)]),
        ("status", "show the active scene", []),
        ("abandon", "give a scene up and clear its active files", [("scene_id", _scene_id_argument)]),
        ("finish", "finish an ended scene and show the paths for the judge", [("scene_id", _scene_id_argument)]),
        ("grade", "check the judge's reply and record the grade",
         [("scene_id", _scene_id_argument), ("attempt", int)]),
        ("check-ideal", "check the ideal writer's reply and prepare it for the judge",
         [("scene_id", _scene_id_argument), ("attempt", int)]),
        ("accept-ideal", "check the judge's reply on the ideal conversation and accept it",
         [("scene_id", _scene_id_argument), ("attempt", int)]),
        ("overrule", "replace the score of one card of a scene (the card id is needed when the scene had two)",
         [("scene_id", _scene_id_argument), ("score", int), ("card_id", str, OPTIONAL)]),
        ("undo", "make a scene's grade stop counting", [("scene_id", _scene_id_argument)]),
    ],
}


# A group word that may be typed without an action, and the action it then means.
DEFAULT_ACTIONS = {"voice": "status"}


def _build_parser():
    """The command-line parser for every command in COMMANDS."""
    parser = argparse.ArgumentParser(prog="scenework")
    groups = parser.add_subparsers(dest="group", required=True)
    _add_command(groups, "split", "split", "split an EPUB or a PDF into chapter files", [("book_path", str)])
    _add_command(groups, "progress", "progress", "show how practice is going across the ready books", [])
    for group, commands in GROUPED_COMMANDS.items():
        group_parser = groups.add_parser(group)
        default_action = DEFAULT_ACTIONS.get(group)
        sub = group_parser.add_subparsers(dest="action", required=default_action is None)
        if default_action is not None:
            group_parser.set_defaults(command_key=f"{group} {default_action}", data_dir=str(config.DEFAULT_DATA_DIR))
        for name, help_text, arguments, *flags in commands:
            _add_command(sub, name, f"{group} {name}", help_text, arguments, *flags)
    return parser


def _start_log(data_dir, action):
    """Start the debug log. If that fails, print one plain line naming the error type; return False."""
    try:
        debuglog.setup(data_dir)
    except Exception as error:
        print(f"Could not {action} because of an internal error. "
              f"The debug log could not be started ({type(error).__name__}).", file=sys.stderr)
        return False
    return True


def main(argv=None):
    """Run the command and return the exit code.

    The user sees only a short message. Tracebacks go to the debug log alone.
    If the debug log itself cannot be started there is no log to point to, so
    the message then names the error type instead of a log file.
    """
    args = _build_parser().parse_args(argv)
    command = COMMANDS[args.command_key]
    data_dir = Path(args.data_dir)
    log_file = storage.log_path(data_dir)
    if not _start_log(data_dir, command.action):
        return EXIT_INTERNAL_ERROR
    try:
        print(json.dumps(command.run(args, data_dir), ensure_ascii=False))
        return EXIT_OK
    except BookError as error:
        logger.debug("book error in %s: %s", args.command_key, error, exc_info=True)
        print(f"Could not {command.action}: {error} Details are in {log_file}.", file=sys.stderr)
        return EXIT_BOOK_ERROR
    except Exception:
        logger.exception("internal error in %s", args.command_key)
        print(f"Could not {command.action} because of an internal error. Details are in {log_file}.",
              file=sys.stderr)
        return EXIT_INTERNAL_ERROR
