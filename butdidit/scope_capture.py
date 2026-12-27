"""Local evidence for named files. No background process or filesystem-wide hook."""

import hashlib
import os
from pathlib import Path
import stat

from .collect import read_regular
from .wire import Invalid, encode, require

WRITE_BYTES = 1024 * 1024


def _file(repo, name):
    # The caller has already restricted name to literal relative components.
    # Check spelling too. A case-insensitive checkout could otherwise let the
    # host describe a protected file by a different policy key.
    node = Path(repo).resolve(strict=True)
    parts = name.split("/")
    for index, component in enumerate(parts, 1):
        node = node / component
        try:
            info = node.lstat()
        except FileNotFoundError:
            if index == len(parts):
                return node, None
            raise Invalid("missing_parent") from None
        require(not stat.S_ISLNK(info.st_mode) and node.resolve(strict=True) == node,
                "indirect_path")
        with os.scandir(node.parent) as children:
            require(any(child.name == component for child in children), "noncanonical_path")
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "not_single_file")
    return node, info


def _stamp(info):
    # Equality is a weak signal. Do not export inode numbers or timestamps.
    data = [info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns]
    if os.name != "nt":
        data.append(info.st_ctime_ns)
    return hashlib.sha256(encode(data)).hexdigest()


def file_stamp(repo, name):
    _, info = _file(repo, name)
    require(info is not None, "watched_file_missing")
    return _stamp(info)


def read_state(repo, name):
    """Read one side of a host-observed operation. Only an absent leaf is optional."""
    node, info = _file(repo, name)
    if info is None:
        return None
    require(info.st_size <= WRITE_BYTES, "write_too_large")
    data = read_regular(node, WRITE_BYTES)
    stamp = _stamp(info)
    require(len(data) == info.st_size and file_stamp(repo, name) == stamp, "write_unstable")
    mode = "100755" if info.st_mode & stat.S_IXUSR else "100644"
    return mode, stamp, data
