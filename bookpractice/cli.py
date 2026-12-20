"""Command line for the book tools.

    python -m bookpractice split <book_path> [--data-dir DIR]
    python -m bookpractice cards reset <slug> <chapter> [--data-dir DIR]
    python -m bookpractice cards check <slug> <chapter> <attempt> [--data-dir DIR]
    python -m bookpractice recall check <slug> <chapter> [--data-dir DIR]
    python -m bookpractice profile check [--data-dir DIR]
    python -m bookpractice profile resume <file_path> [--data-dir DIR]
    python -m bookpractice ranking reset <slug> [--data-dir DIR]
    python -m bookpractice ranking check <slug> <attempt> [--data-dir DIR]
    python -m bookpractice book status <slug> [--data-dir DIR]
    python -m bookpractice scene prepare <slug> [--data-dir DIR]
    python -m bookpractice scene check-brief <scene_id> [--data-dir DIR]
    python -m bookpractice scene start <scene_id> [--data-dir DIR]
    python -m bookpractice scene status [--data-dir DIR]
    python -m bookpractice scene abandon <scene_id> [--data-dir DIR]
    python -m bookpractice scene finish <scene_id> [--data-dir DIR]
    python -m bookpractice scene grade <scene_id> <attempt> [--data-dir DIR]
    python -m bookpractice scene check-ideal <scene_id> <attempt> [--data-dir DIR]
    python -m bookpractice scene accept-ideal <scene_id> <attempt> [--data-dir DIR]
    python -m bookpractice scene overrule <scene_id> <score> [--data-dir DIR]
    python -m bookpractice scene undo <scene_id> [--data-dir DIR]
    python -m bookpractice practice summary <slug> [--data-dir DIR]
    python -m bookpractice book list [--data-dir DIR]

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

from bookpractice import (book_status, brief_check, cards, config, debuglog, grading, ideal, profile, ranking,
                          recall, resume, scenes, splitter, storage)
from bookpractice.errors import BookError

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


def _run_book_status(args, data_dir):
    """Return what exists for each chapter of the book."""
    return book_status.status(data_dir, args.slug)


def _run_scene_prepare(args, data_dir):
    """Pick the next card and setting and write the answer key."""
    return scenes.prepare_scene(data_dir, args.slug)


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
    """Replace a scene's score with the user's score."""
    return grading.overrule_grade(data_dir, args.scene_id, args.score)


def _run_scene_undo(args, data_dir):
    """Make a scene's grade stop counting."""
    return grading.undo_grade(data_dir, args.scene_id)


def _run_practice_summary(args, data_dir):
    """Show how practice has gone for each card chosen for practice."""
    return grading.practice_summary(data_dir, args.slug)


def _run_book_list(args, data_dir):
    """List the books that are split."""
    return book_status.list_books(data_dir)


def _run_scene_status(args, data_dir):
    """Return the active scene, if any."""
    return scenes.scene_status(data_dir)


COMMANDS = {
    "split": Command("split the book", _run_split),
    "cards reset": Command("reset the chapter", _run_cards_reset),
    "cards check": Command("check the cards", _run_cards_check),
    "recall check": Command("check the recall", _run_recall_check),
    "profile check": Command("check the profile", _run_profile_check),
    "profile resume": Command("save the resume", _run_profile_resume),
    "ranking reset": Command("reset the ranking", _run_ranking_reset),
    "ranking check": Command("check the ranking", _run_ranking_check),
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
    "book list": Command("list the books", _run_book_list),
}


def _add_command(subparsers, name, key, help_text, arguments):
    """Add one command to a parser; key selects its entry in COMMANDS."""
    parser = subparsers.add_parser(name, help=help_text)
    for argument, kind in arguments:
        parser.add_argument(argument, type=kind)
    parser.add_argument("--data-dir", default=str(config.DEFAULT_DATA_DIR))
    parser.set_defaults(command_key=key)


def _scene_id_argument(text):
    """argparse type for a scene id: a usage error (exit code 2) if it does not have the scene id form."""
    try:
        return storage.validate_scene_id(text)
    except BookError as error:
        raise argparse.ArgumentTypeError(str(error)) from None


# Commands that sit under a group word: group -> (name, help, arguments) of each.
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
    "book": [
        ("status", "show what exists for each chapter", [("slug", str)]),
        ("list", "list the books that are split", []),
    ],
    "practice": [("summary", "show how practice has gone for each card", [("slug", str)])],
    "scene": [
        ("prepare", "pick the next card and write the scene's answer key", [("slug", str)]),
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
        ("overrule", "replace a scene's score", [("scene_id", _scene_id_argument), ("score", int)]),
        ("undo", "make a scene's grade stop counting", [("scene_id", _scene_id_argument)]),
    ],
}


def _build_parser():
    """The command-line parser for every command in COMMANDS."""
    parser = argparse.ArgumentParser(prog="bookpractice")
    groups = parser.add_subparsers(dest="group", required=True)
    _add_command(groups, "split", "split", "split an EPUB or a PDF into chapter files", [("book_path", str)])
    for group, commands in GROUPED_COMMANDS.items():
        sub = groups.add_parser(group).add_subparsers(dest="action", required=True)
        for name, help_text, arguments in commands:
            _add_command(sub, name, f"{group} {name}", help_text, arguments)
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
