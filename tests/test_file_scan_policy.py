from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from backend.app.security.file_scan_policy import (
    ObjectIdentity,
    ScanEvidence,
    validate_clean_scan_evidence,
)


NOW = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)
DIGEST = "a" * 64


def sample():
    source_id = uuid4()
    identity = ObjectIdentity(
        source_file_id=source_id,
        provider="approved-provider",
        region="approved-region",
        bucket="private-quarantine",
        object_key="synthetic-test-object",
        object_version="generation-17",
        sha256=DIGEST,
        byte_size=4096,
    )
    evidence = ScanEvidence(
        source_file_id=source_id,
        object_version="generation-17",
        object_sha256=DIGEST,
        scanned_object_version="generation-17",
        scanned_sha256=DIGEST,
        scanner_product="approved-scanner",
        scanner_version="1.2.3",
        signature_database_version="2026-12-13T11:00Z",
        signature_updated_at=NOW - timedelta(hours=1),
        verdict="clean",
        started_at=NOW - timedelta(seconds=10),
        completed_at=NOW - timedelta(seconds=5),
        correlation_id=uuid4(),
    )
    return identity, evidence


def validate(identity, evidence):
    validate_clean_scan_evidence(
        identity,
        evidence,
        now=NOW,
        max_signature_age=timedelta(hours=24),
    )


def test_accepts_fresh_clean_evidence_for_exact_immutable_object():
    identity, evidence = sample()
    assert validate(identity, evidence) is None


@pytest.mark.parametrize(
    "changes",
    [
        {"source_file_id": uuid4()},
        {"object_version": "generation-18"},
        {"scanned_object_version": "generation-18"},
        {"object_sha256": "b" * 64},
        {"scanned_sha256": "b" * 64},
        {"verdict": "unknown"},
        {"verdict": "rejected"},
        {"failure_code": "scanner_error"},
        {"scanner_product": ""},
        {"scanner_version": ""},
        {"signature_database_version": ""},
    ],
)
def test_rejects_mismatched_or_incomplete_evidence(changes):
    identity, evidence = sample()
    with pytest.raises(ValueError):
        validate(identity, ScanEvidence(**{**evidence.__dict__, **changes}))


def test_rejects_stale_scanner_signatures():
    identity, evidence = sample()
    stale = ScanEvidence(
        **{
            **evidence.__dict__,
            "signature_updated_at": NOW - timedelta(days=3),
        }
    )
    with pytest.raises(ValueError, match="older"):
        validate(identity, stale)


def test_rejects_future_signature_timestamp():
    identity, evidence = sample()
    future = ScanEvidence(
        **{
            **evidence.__dict__,
            "signature_updated_at": NOW + timedelta(hours=1),
        }
    )
    with pytest.raises(ValueError, match="future"):
        validate(identity, future)


def test_rejects_naive_timestamps():
    identity, evidence = sample()
    invalid = ScanEvidence(
        **{**evidence.__dict__, "completed_at": NOW.replace(tzinfo=None)}
    )
    with pytest.raises(ValueError, match="timezone-aware"):
        validate(identity, invalid)


def test_rejects_scan_duration_over_policy():
    identity, evidence = sample()
    slow = ScanEvidence(
        **{
            **evidence.__dict__,
            "started_at": NOW - timedelta(hours=1),
            "completed_at": NOW - timedelta(minutes=1),
        }
    )
    with pytest.raises(ValueError, match="duration"):
        validate(identity, slow)


def test_rejects_oversized_object():
    identity, evidence = sample()
    oversized = ObjectIdentity(**{**identity.__dict__, "byte_size": 4 * 1024 * 1024 + 1})
    with pytest.raises(ValueError, match="byte size"):
        validate(oversized, evidence)


def test_rejects_invalid_authoritative_digest():
    identity, evidence = sample()
    invalid = ObjectIdentity(**{**identity.__dict__, "sha256": "not-a-digest"})
    with pytest.raises(ValueError, match="SHA-256"):
        validate(invalid, evidence)
