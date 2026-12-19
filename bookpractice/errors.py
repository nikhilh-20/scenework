"""The error types that carry a message safe to show to the user."""


class BookError(Exception):
    """The book cannot be split or checked. The message is short, plain and ends with a period."""


class SchemaError(BookError):
    """A file or subagent output does not match its required format.

    problems holds every problem found, so the whole list can be sent back to
    the writer at once. The message joins them and ends with a period.
    """

    def __init__(self, problems):
        """Keep the list of problems and build the one-line message from it."""
        self.problems = list(problems)
        super().__init__("; ".join(self.problems) + ".")
