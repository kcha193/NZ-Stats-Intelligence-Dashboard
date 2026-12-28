"""The one expected failure of a model or a diagnostic (Phase 5B). Whatever finds the figures too thin raises it, where it finds out.

Callers leave out what raised it and go on. Any other exception is a defect in the program and is not caught as if it were this."""

from __future__ import annotations


class NotEnoughData(Exception):
    """Not worked out from what was known. The message names a series or a column, never a figure."""
