"""Shared by every suite."""

from __future__ import annotations

import logging
from collections.abc import Iterator

import pytest


@pytest.fixture(autouse=True)
def _restore_root_logging() -> Iterator[None]:
    """Undo ``logging.basicConfig(force=True)`` from CLI tests once each test ends.

    Otherwise the root logger keeps a handler on that test's captured stderr, which
    pytest closes; a helper thread that logs later then prints "Logging error ...
    I/O operation on closed file" into the run.
    """
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    yield
    root.handlers[:] = handlers
    root.setLevel(level)
