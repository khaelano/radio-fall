"""Hashes and fingerprints that identify derived results and decide cache validity.

Shared by the checkpointed sequence preprocessing stages, so that every cache
key is computed the same way.
"""

import hashlib
import json
from pathlib import Path


def fingerprint(value: object) -> str:
    """Hash small provenance metadata, never signal arrays.

    Args:
        value: JSON-serializable metadata; mapping key order does not matter.

    Returns:
        A hexadecimal SHA-256 digest of the canonical JSON encoding.
    """
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def stamp(path: Path) -> dict:
    """Identify an unchanged local file without reading its contents.

    Args:
        path: Existing file.

    Returns:
        Size, modification time, inode, and device of the file.
    """
    stat = path.stat()
    return {
        "size": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
        "inode": stat.st_ino,
        "device": stat.st_dev,
    }


def file_hash(path: Path) -> str:
    """Stream an encoded-file checksum without decompressing it.

    Args:
        path: Existing file.

    Returns:
        A hexadecimal SHA-256 digest of the file bytes.
    """
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()
