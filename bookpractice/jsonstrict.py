"""Strict reading of a file that must hold exactly one JSON object and nothing else."""
import json
import logging
from pathlib import Path

from bookpractice.errors import SchemaError

logger = logging.getLogger(__name__)


class _DuplicateKey(ValueError):
    """Raised while parsing when an object repeats a key."""


def _reject_duplicate_keys(pairs):
    """Build a dict from (key, value) pairs, refusing a key that appears twice."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateKey(key)
        result[key] = value
    return result


def _reject_constant(name):
    """Refuse NaN and Infinity, which Python accepts but JSON does not have."""
    raise ValueError(f"the constant {name} is not allowed")


def _read_text(path):
    """Read the file as UTF-8 text; a missing, unreadable or empty file is a SchemaError."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        raise SchemaError([f"File not found: {path}"]) from None
    except (OSError, UnicodeDecodeError) as error:
        logger.debug("cannot read %s: %s", path, error)
        raise SchemaError([f"File cannot be read as UTF-8 text: {path}"]) from error
    if not text.strip():
        raise SchemaError([f"File is empty: {path}"])
    return text


def load_object(path):
    """Return the JSON object in the file. Anything else raises SchemaError; nothing is repaired.

    Text before or after the object (a code fence, a sentence), a repeated key,
    a top level that is not an object, and an empty or missing file are all rejected.
    """
    text = _read_text(path)
    try:
        data = json.loads(text, object_pairs_hook=_reject_duplicate_keys, parse_constant=_reject_constant)
    except _DuplicateKey as error:
        raise SchemaError([f"The JSON repeats the key {error.args[0]!r}"]) from None
    except (ValueError, RecursionError) as error:
        logger.debug("not clean JSON in %s: %s", path, error)
        raise SchemaError([f"The file is not one clean JSON object ({error})"]) from error
    if not isinstance(data, dict):
        raise SchemaError(["The top level of the JSON is not an object"])
    logger.debug("loaded JSON object from %s with keys %s", path, sorted(data))
    return data
