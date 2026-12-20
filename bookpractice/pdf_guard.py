"""Turns every error that pypdf raises on a bad PDF into a BookError with a short plain message."""
import logging
from contextlib import contextmanager

from pypdf.errors import DependencyError

from bookpractice.errors import BookError

logger = logging.getLogger(__name__)


@contextmanager
def pdf_errors_as_book_errors(encrypted_message, unreadable_message):
    """Run the block; any library error in it becomes a BookError carrying one of the two messages.

    pypdf raises many kinds of errors on damaged files (not only its own), so any error from the
    library is reported as an unreadable file. A BookError raised inside the block is kept as it is.
    An AES-encrypted PDF (for example one exported with editing restricted) needs the cryptography
    package, which this tool does not install; it has its own message. The detail goes to the debug log.
    """
    try:
        yield
    except BookError:
        raise
    except DependencyError as error:
        logger.debug("PDF needs a missing package: %s", error, exc_info=True)
        raise BookError(encrypted_message) from error
    except Exception as error:
        logger.debug("PDF could not be read: %s: %s", type(error).__name__, error, exc_info=True)
        raise BookError(unreadable_message) from error
