"""Small filesystem helpers for private, atomic output writes."""

from __future__ import annotations

import os
import secrets
from pathlib import Path


def _fsync_directory(directory: Path) -> None:
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
    try:
        fd = os.open(directory, flags)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def atomic_write_private(path: str | os.PathLike[str], data: bytes) -> None:
    """Atomically replace ``path`` with ``data`` using a ``0600`` temp file.

    The temp file is created in the same directory with ``O_EXCL`` and
    ``O_NOFOLLOW`` (when available), fsynced before the replace, and the parent
    directory is fsynced after the replace so the rename is durable. Any failure
    removes the temp file and leaves the existing target untouched.
    """
    target = Path(path)
    directory = target.parent
    temp_path = directory / f".{target.name}.{secrets.token_hex(8)}.tmp"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(temp_path, flags, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            fd = -1
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temp_path, 0o600)
        os.replace(temp_path, target)
    except BaseException:
        if fd != -1:
            os.close(fd)
        try:
            os.unlink(temp_path)
        except OSError:
            pass
        raise
    _fsync_directory(directory)
