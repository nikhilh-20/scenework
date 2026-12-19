"""Guard for the Read, Grep and Glob tools: only some agents may read the answer key.

Run by Claude Code before each such tool call, in the main session and inside
subagents. The main session plays the other person in a scene and must not see
the cards, the ranking, the answer keys or the grades, or anything else that
names the technique (state files, the check log, the history, the debug log).
Agents named in config.KEY_READER_AGENTS are allowed everywhere.
"""
import os
import sys

from bookpractice import config, scene_state
from bookpractice.hooks.common import resolve, run_hook

_GLOB_CHARACTERS = frozenset("*?[{")


def _is_protected(parts):
    """True if a path, given as its parts below the data folder, is a protected answer-key file.

    The protected files are listed in config (PROTECTED_BOOK_DIRS,
    PROTECTED_BOOK_FILES and PROTECTED_SCENE_SUFFIXES).
    """
    if len(parts) < 3 or parts[0] != config.BOOKS_DIR_NAME:
        return False
    inside_book = parts[2:]
    if inside_book[0] in config.PROTECTED_BOOK_DIRS:
        return True
    if len(inside_book) == 1:
        return inside_book[0] in config.PROTECTED_BOOK_FILES
    return (inside_book[0] == config.SCENES_DIR_NAME and len(inside_book) == 2
            and inside_book[1].endswith(config.PROTECTED_SCENE_SUFFIXES))


def _below_data_dir(path, data_dir):
    """The parts of the path below the data folder, or None when the path is outside it."""
    root = os.path.realpath(data_dir)
    if path == root:
        return ()
    if path.startswith(root + os.sep):
        return tuple(path[len(root) + 1:].split(os.sep))
    return None


def _is_above_data_dir(path, data_dir):
    """True if the path is a folder that contains the data folder (the project folder, the home folder, "/")."""
    root = os.path.realpath(data_dir)
    return root.startswith(path.rstrip(os.sep) + os.sep)


def _read_denied(path, data_dir, in_play):
    """True if this Read must be blocked.

    While a scene is in play, every file inside the data folder is blocked
    (the commands print everything the main session needs). Otherwise only
    the protected files are blocked.
    """
    parts = _below_data_dir(path, data_dir)
    if parts is None:
        return False
    return in_play or _is_protected(parts)


def _search_denied(root, data_dir, in_play):
    """True if a Grep or Glob that starts at this folder must be blocked.

    A search inside the data folder (or at it) is always blocked, because it
    could list or show answer-key files. A search that starts above the data
    folder (the project folder, the home folder, "/") reaches the data folder
    too, so it is blocked only while a scene is in play. Outside a scene such
    a search is ordinary development work.
    """
    if _below_data_dir(root, data_dir) is not None:
        return True
    return in_play and _is_above_data_dir(root, data_dir)


def _glob_prefix(pattern):
    """The leading parts of a Glob pattern that have no wildcard, as a path ("" when a relative pattern starts with one).

    The pattern is normalized first, so a ".." that climbs out of a folder
    is applied before the prefix is taken: "a/*/../../data/x*" becomes "data/x*".
    """
    kept = []
    for part in os.path.normpath(pattern).split(os.sep):
        if _GLOB_CHARACTERS & set(part):
            break
        kept.append(part)
    return os.sep.join(kept) or (os.sep if os.path.isabs(pattern) else "")


def _search_roots(tool_input, tool_name, cwd):
    """The real folders a Grep or Glob call starts from.

    The folder is `path`, or the working folder when there is none. For a Glob
    the pattern is also joined to that folder (an absolute pattern replaces it),
    so that "../data/books/*/cards/*" with a folder next to data/ is caught.
    """
    base = resolve(tool_input.get("path") or cwd, cwd)
    roots = [base]
    pattern = tool_input.get("pattern")
    if tool_name == "Glob" and isinstance(pattern, str) and pattern:
        roots.append(resolve(os.path.join(base, _glob_prefix(pattern))))
    return roots


def decide(hook_input, data_dir):
    """None to allow, or the reason to deny.

    Agents in KEY_READER_AGENTS are allowed. For everyone else:
    - While a scene is in play (data/active_scene.json or data/pending_brief.json
      exists): a Read of anything inside the data folder is denied, and so is a
      Grep or Glob that starts inside the data folder or in a folder above it.
    - Otherwise: a Read of a protected file is denied, and so is a Grep or Glob
      that starts inside the data folder. A search from above the data folder
      is allowed.
    Any other tool, or input the guard cannot read, raises, and the caller denies.
    """
    if hook_input.get("agent_type") in config.KEY_READER_AGENTS:
        return None
    tool_name = hook_input.get("tool_name")
    tool_input = hook_input.get("tool_input")
    if not isinstance(tool_input, dict) or not isinstance(tool_name, str):
        raise ValueError("the hook input has no tool name or tool_input")
    cwd = hook_input.get("cwd")
    in_play = scene_state.scene_in_play(data_dir)
    if tool_name == "Read":
        blocked = _read_denied(resolve(tool_input.get("file_path"), cwd), data_dir, in_play)
    elif tool_name in ("Grep", "Glob"):
        blocked = any(_search_denied(root, data_dir, in_play)
                      for root in _search_roots(tool_input, tool_name, cwd))
    else:
        raise ValueError(f"the guard does not handle the tool {tool_name!r}")
    return "This agent may not read or search the answer key files." if blocked else None


def main():
    """Run as a hook."""
    return run_hook(decide)


if __name__ == "__main__":
    sys.exit(main())
