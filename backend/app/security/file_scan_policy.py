"""Fail-closed policy checks for provider-backed file scan evidence.

This module validates evidence only. It does not upload, scan, store, authorize,
or transition files. No result from this module can itself make a file processable.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import re
from uuid import UUID
import hmac

_SHA256 = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class ObjectIdentity:
    source_file_id: UUID
    provider: str
    region: str
    bucket: str
    object_key: str
    object_version: str
    sha256: str
    byte_size: int


@dataclass(frozen=True)
class ScanEvidence:
    source_file_id: UUID
    object_version: str
    object_sha256: str
    scanned_object_version: str
    scanned_sha256: str
    scanner_product: str
    scanner_version: str
    signature_database_version: str
    signature_updated_at: datetime
    verdict: str
    started_at: datetime
    completed_at: datetime
    correlation_id: UUID
    failure_code: str | None = None


def _require_text(value: str, field: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} is required.")


def _require_aware(value: datetime, field: str) -> None:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field} must be timezone-aware.")


def validate_clean_scan_evidence(
    identity: ObjectIdentity,
    evidence: ScanEvidence,
    *,
    now: datetime,
    max_signature_age: timedelta,
    max_scan_duration: timedelta = timedelta(minutes=10),
    max_object_bytes: int = 4 * 1024 * 1024,
    allowed_clock_skew: timedelta = timedelta(minutes=2),
) -> None:
    """Raise ValueError unless evidence proves a fresh clean scan of this exact object.

    Callers must still persist evidence immutably and perform an authorized,
    transactional state transition. This function is not an authorization check.
    """
    _require_aware(now, "now")
    _require_aware(identity_time := now, "now")
    _require_aware(evidence.signature_updated_at, "signature_updated_at")
    _require_aware(evidence.started_at, "started_at")
    _require_aware(evidence.completed_at, "completed_at")

    for value, field in (
        (identity.provider, "provider"),
        (identity.region, "region"),
        (identity.bucket, "bucket"),
        (identity.object_key, "object_key"),
        (identity.object_version, "object_version"),
        (evidence.object_version, "evidence.object_version"),
        (evidence.scanned_object_version, "scanned_object_version"),
        (evidence.scanner_product, "scanner_product"),
        (evidence.scanner_version, "scanner_version"),
        (evidence.signature_database_version, "signature_database_version"),
    ):
        _require_text(value, field)

    if identity.byte_size < 1 or identity.byte_size > max_object_bytes:
        raise ValueError("Object byte size is outside the approved scan limit.")
    if not _SHA256.fullmatch(identity.sha256):
        raise ValueError("Authoritative object SHA-256 is invalid.")
    if not _SHA256.fullmatch(evidence.object_sha256) or not _SHA256.fullmatch(evidence.scanned_sha256):
        raise ValueError("Scan evidence SHA-256 is invalid.")

    if evidence.source_file_id != identity.source_file_id:
        raise ValueError("Scan evidence belongs to a different source file.")
    if evidence.object_version != identity.object_version or evidence.scanned_object_version != identity.object_version:
        raise ValueError("Scanner did not inspect the exact immutable object version.")
    if not hmac.compare_digest(evidence.object_sha256, identity.sha256):
        raise ValueError("Scan evidence does not match the authoritative object digest.")
    if not hmac.compare_digest(evidence.scanned_sha256, identity.sha256):
        raise ValueError("Scanner digest does not match the authoritative object digest.")
    if evidence.verdict != "clean" or evidence.failure_code is not None:
        raise ValueError("Only a complete positive clean verdict is admissible.")

    if max_signature_age <= timedelta(0) or max_scan_duration <= timedelta(0):
        raise ValueError("Scan policy durations must be positive.")
    if allowed_clock_skew < timedelta(0):
        raise ValueError("Allowed clock skew cannot be negative.")

    if evidence.signature_updated_at > now + allowed_clock_skew:
        raise ValueError("Scanner signature timestamp is in the future.")
    if now - evidence.signature_updated_at > max_signature_age:
        raise ValueError("Scanner signatures are older than the approved freshness window.")
    if evidence.started_at > now + allowed_clock_skew or evidence.completed_at > now + allowed_clock_skew:
        raise ValueError("Scan timestamps are in the future.")
    if evidence.completed_at < evidence.started_at:
        raise ValueError("Scan completion precedes scan start.")
    if evidence.completed_at - evidence.started_at > max_scan_duration:
        raise ValueError("Scan duration exceeds the approved limit.")
