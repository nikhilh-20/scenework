"""Loads the Markdown templates that hold the text the hooks give to the model."""
import logging
from pathlib import Path

from bookpractice import config
from bookpractice.errors import BookError

logger = logging.getLogger(__name__)


def render(name, values, templates_dir=config.TEMPLATES_DIR):
    """Read the template file and fill its {placeholders} from the values dict.

    The values are put in as they are; braces inside a value are not read as
    placeholders. A missing file, or a placeholder that has no value, is a
    BookError, so a hook never sends the model a half-filled text.
    """
    path = Path(templates_dir) / name
    if not path.is_file():
        logger.debug("template file not found: %s", path)
        raise BookError(f"A prompt template is missing: {name}.")
    try:
        text = path.read_text(encoding="utf-8").format_map(values)
    except (KeyError, IndexError, ValueError) as error:
        logger.debug("template %s could not be filled: %r", path, error)
        raise BookError(f"A prompt template could not be filled: {name}.") from error
    logger.debug("rendered template %s (%d characters)", name, len(text))
    return text
