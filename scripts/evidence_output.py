"""Safe, explicit publication for version-controlled test evidence.

Normal test runs must be side-effect free.  A caller has to pass
``--publish-evidence`` before this module will write a receipt.
"""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path
from typing import Iterable


PUBLISH_FLAG = "--publish-evidence"
REPLACE_FLAG = "--replace-evidence"
LEGACY_NO_WRITE_FLAG = "--no-summary-write"


class EvidencePublishError(RuntimeError):
    """Raised when an evidence publication request cannot be completed safely."""


def _arguments(argv: Iterable[str] | None) -> tuple[str, ...]:
    return tuple(sys.argv[1:] if argv is None else argv)


def publication_requested(argv: Iterable[str] | None = None) -> bool:
    """Return true only for an explicit publish request.

    The legacy no-write flag wins if both flags are present.  That preserves old
    automation which added ``--no-summary-write`` as a safety boundary.
    """

    args = _arguments(argv)
    if LEGACY_NO_WRITE_FLAG in args:
        return False
    return PUBLISH_FLAG in args


def _assert_descendant(target: Path, evidence_root: Path) -> None:
    root_resolved = evidence_root.resolve(strict=False)
    target_resolved = target.resolve(strict=False)
    try:
        relative = target_resolved.relative_to(root_resolved)
    except ValueError as exc:
        raise EvidencePublishError("evidence target escapes the allowed root") from exc
    if relative == Path("."):
        raise EvidencePublishError("evidence target must be a file below the allowed root")


def publish_evidence_text(
    target: Path | str,
    content: str,
    *,
    evidence_root: Path | str,
    argv: Iterable[str] | None = None,
) -> bool:
    """Atomically publish UTF-8 evidence when explicitly requested.

    Returns ``False`` without touching the filesystem for an ordinary test run.
    Returns ``True`` after a successful explicit publication.  Unsafe paths and
    write failures raise :class:`EvidencePublishError` and keep any prior receipt.
    """

    if not publication_requested(argv):
        return False
    if not isinstance(content, str):
        raise EvidencePublishError("evidence content must be text")

    target_path = Path(target)
    root_path = Path(evidence_root)
    if root_path.exists() and not root_path.is_dir():
        raise EvidencePublishError("evidence root is not a directory")

    _assert_descendant(target_path, root_path)
    args = _arguments(argv)
    replace_allowed = REPLACE_FLAG in args
    if target_path.exists() and not replace_allowed:
        raise EvidencePublishError("existing evidence requires --replace-evidence")
    try:
        root_path.mkdir(parents=True, exist_ok=True)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        _assert_descendant(target_path, root_path)
    except (OSError, EvidencePublishError) as exc:
        if isinstance(exc, EvidencePublishError):
            raise
        raise EvidencePublishError("cannot prepare evidence directory") from exc

    temp_path = target_path.parent / f".{target_path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp"
    try:
        with temp_path.open("w", encoding="utf-8", newline="") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        if replace_allowed:
            os.replace(temp_path, target_path)
        else:
            # A hard link is an atomic create-if-absent operation.  Unlike
            # os.replace, it cannot overwrite evidence created by a concurrent
            # publisher after the earlier existence check.
            os.link(temp_path, target_path)
            temp_path.unlink()
    except OSError as exc:
        try:
            temp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise EvidencePublishError("evidence publication failed") from exc

    return True
