"""Writing a file that somebody chose: whole, or not at all."""

from __future__ import annotations

import contextlib
import os
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from .lock import replace_retrying


@contextmanager
def replacing(path: Path | str) -> Iterator[Path]:
    """A file next to ``path`` to write to; it takes the place of ``path`` once it is complete.

    When the disk is full or the network folder goes away half-way, the old file stays as it was."""
    path = Path(path)
    fd, name = tempfile.mkstemp(prefix=".rrm-", suffix=path.suffix, dir=path.parent)
    os.close(fd)
    part = Path(name)
    try:
        yield part
        replace_retrying(part, path)
    finally:
        with contextlib.suppress(OSError):
            part.unlink(missing_ok=True)
