"""Owner-only files: private directories, atomic writes and permission checks.

Everything either program writes to disk (tokens, keys, state, logs, the
admin channel's secret) may only be readable by the owner. Writes go to a
temp file in the same directory, are ``fsync``'d and then ``os.replace``'d
over the target, so a crash never leaves a half-written file behind.
"""

from __future__ import annotations

import contextlib
import os
import stat
import sys
import tempfile
from pathlib import Path

POSIX = sys.platform != "win32"


def private_dir(path: Path) -> None:
    """Create ``path`` as a directory only we can use; refuse anything suspicious."""
    path.mkdir(mode=0o700, parents=True, exist_ok=True)  # never briefly group/world-readable
    st = os.lstat(path)
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
        raise OSError(f"{path} must be a real directory, not a symlink")
    if POSIX:
        if st.st_uid != os.getuid():
            raise OSError(f"{path} is not owned by the current user")
        os.chmod(path, 0o700)


def write_private(path: Path, data: bytes) -> None:
    """Atomically replace ``path`` with ``data``, readable by the owner only."""
    private_dir(path.parent)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        if POSIX:
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise
    if POSIX:
        with contextlib.suppress(OSError):  # make the rename itself durable
            dir_fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)


def permission_problem(path: Path) -> str | None:
    """Why ``path`` is not owner-only, or None if it is (or doesn't exist). POSIX only."""
    if not POSIX or not path.exists():
        return None
    st = os.lstat(path)
    if stat.S_ISLNK(st.st_mode):
        return "is a symlink"
    if st.st_uid != os.getuid():
        return "is owned by another user"
    if st.st_mode & 0o077:
        return f"is accessible by others (mode {stat.S_IMODE(st.st_mode):o})"
    return None
