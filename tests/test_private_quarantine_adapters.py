from __future__ import annotations

from datetime import timedelta
from io import BytesIO
import hashlib
import socket
from unittest.mock import Mock
from uuid import uuid4

import pytest

from backend.app.storage.aws_s3 import (
    S3QuarantineSettings,
    S3QuarantineStorage,
    StorageConfigurationError,
    StorageIntegrityError,
)
from backend.app.storage.clamav import (
    ClamAVScanner,
    ClamAVSettings,
    ScannerUnavailableError,
)
from backend.app.security.file_scan_policy import ObjectIdentity, validate_clean_scan_evidence


BUCKET = "finance-helper-quarantine-test"
KMS = "arn:aws:kms:ap-south-1:111122223333:key/synthetic-test-key"
REGION = "ap-south-1"


class FakeBody(BytesIO):
    def close(self):
        super().close()


def good_s3_client(content=b"synthetic csv bytes", version="v-17"):
    client = Mock()
    client.head_bucket.return_value = {}
    client.get_bucket_versioning.return_value = {"Status": "Enabled"}
    client.get_public_access_block.return_value = {
        "PublicAccessBlockConfiguration": {
            "BlockPublicAcls": True,
            "IgnorePublicAcls": True,
            "BlockPublicPolicy": True,
            "RestrictPublicBuckets": True,
        }
    }
    client.get_bucket_ownership_controls.return_value = {
        "OwnershipControls": {"Rules": [{"ObjectOwnership": "BucketOwnerEnforced"}]}
    }
    client.get_bucket_encryption.return_value = {
        "ServerSideEncryptionConfiguration": {
            "Rules": [{
                "ApplyServerSideEncryptionByDefault": {
                    "SSEAlgorithm": "aws:kms",
                    "KMSMasterKeyID": KMS,
                }
            }]
        }
    }
    client.put_object.return_value = {"VersionId": version}
    client.get_object.return_value = {
        "VersionId": version,
        "ContentLength": len(content),
        "Body": FakeBody(content),
    }
    client.delete_object.return_value = {
        "VersionId": version,
        "DeleteMarker": False,
        "ResponseMetadata": {"RequestId": "synthetic-request-id"},
    }
    return client


def settings():
    return S3QuarantineSettings(bucket=BUCKET, region=REGION, kms_key_id=KMS)


def ready_storage(client):
    storage = S3QuarantineStorage(settings(), client)
    storage.validate_bucket_security()
    return storage


def test_s3_settings_require_explicit_provider_and_workload_identity(monkeypatch):
    monkeypatch.delenv("FINANCE_HELPER_STORAGE_PROVIDER", raising=False)
    with pytest.raises(StorageConfigurationError, match="disabled"):
        S3QuarantineSettings.from_env()

    monkeypatch.setenv("FINANCE_HELPER_STORAGE_PROVIDER", "aws_s3")
    monkeypatch.setenv("FINANCE_HELPER_S3_BUCKET", BUCKET)
    monkeypatch.setenv("AWS_REGION", REGION)
    monkeypatch.setenv("FINANCE_HELPER_S3_KMS_KEY_ID", KMS)
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "never-a-real-key")
    with pytest.raises(StorageConfigurationError, match="Static/profile AWS credentials"):
        S3QuarantineSettings.from_env()


def test_s3_settings_reject_non_https_custom_endpoint(monkeypatch):
    monkeypatch.setenv("FINANCE_HELPER_STORAGE_PROVIDER", "aws_s3")
    monkeypatch.setenv("FINANCE_HELPER_S3_BUCKET", BUCKET)
    monkeypatch.setenv("AWS_REGION", REGION)
    monkeypatch.setenv("FINANCE_HELPER_S3_KMS_KEY_ID", KMS)
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "")
    monkeypatch.setenv("FINANCE_HELPER_S3_ENDPOINT_URL", "http://storage.invalid")
    with pytest.raises(StorageConfigurationError, match="HTTPS"):
        S3QuarantineSettings.from_env()


def test_bucket_security_requires_all_private_storage_controls():
    client = good_s3_client()
    storage = S3QuarantineStorage(settings(), client)
    storage.validate_bucket_security()
    client.head_bucket.assert_called_once_with(Bucket=BUCKET)
    client.get_bucket_versioning.assert_called_once_with(Bucket=BUCKET)

    client.get_public_access_block.return_value["PublicAccessBlockConfiguration"]["BlockPublicPolicy"] = False
    with pytest.raises(StorageConfigurationError, match="public-access-block"):
        storage.validate_bucket_security()


@pytest.mark.parametrize(
    "method,response",
    [
        ("get_bucket_versioning", {"Status": "Suspended"}),
        ("get_bucket_ownership_controls", {"OwnershipControls": {"Rules": []}}),
        ("get_bucket_encryption", {"ServerSideEncryptionConfiguration": {"Rules": []}}),
    ],
)
def test_bucket_security_rejects_missing_controls(method, response):
    client = good_s3_client()
    getattr(client, method).return_value = response
    with pytest.raises(StorageConfigurationError):
        S3QuarantineStorage(settings(), client).validate_bucket_security()


def test_upload_uses_random_quarantine_key_kms_and_requires_version():
    client = good_s3_client()
    storage = ready_storage(client)
    source_id = uuid4()
    content = b"synthetic csv bytes"
    digest = hashlib.sha256(content).hexdigest()

    result = storage.put_quarantined_object(
        source_file_id=source_id,
        content=content,
        expected_sha256=digest,
    )
    args = client.put_object.call_args.kwargs
    assert args["Bucket"] == BUCKET
    assert args["Key"].startswith(f"quarantine/{source_id}/")
    assert args["ContentType"] == "application/octet-stream"
    assert args["ServerSideEncryption"] == "aws:kms"
    assert args["SSEKMSKeyId"] == KMS
    assert "ACL" not in args
    assert result.version_id == "v-17"
    assert result.sha256 == digest


def test_upload_rejects_digest_mismatch_before_provider_call():
    client = good_s3_client()
    with pytest.raises(StorageIntegrityError):
        ready_storage(client).put_quarantined_object(
            source_file_id=uuid4(), content=b"synthetic", expected_sha256="0" * 64
        )
    client.put_object.assert_not_called()


def test_upload_rejects_missing_immutable_version():
    client = good_s3_client(version="null")
    with pytest.raises(StorageIntegrityError, match="immutable"):
        ready_storage(client).put_quarantined_object(
            source_file_id=uuid4(), content=b"synthetic"
        )


def test_read_requests_exact_version_and_verifies_bytes():
    content = b"synthetic csv bytes"
    client = good_s3_client(content=content)
    digest = hashlib.sha256(content).hexdigest()
    result = ready_storage(client).read_exact_version(
        object_key="quarantine/test/object",
        version_id="v-17",
        expected_sha256=digest,
        expected_size=len(content),
    )
    assert result == content
    client.get_object.assert_called_once_with(
        Bucket=BUCKET, Key="quarantine/test/object", VersionId="v-17"
    )


def test_read_rejects_version_size_and_digest_mismatches():
    content = b"synthetic csv bytes"
    client = good_s3_client(content=content, version="v-18")
    storage = ready_storage(client)
    with pytest.raises(StorageIntegrityError, match="different object version"):
        storage.read_exact_version(
            object_key="key", version_id="v-17",
            expected_sha256=hashlib.sha256(content).hexdigest(),
            expected_size=len(content),
        )

    client = good_s3_client(content=content)
    with pytest.raises(StorageIntegrityError, match="SHA-256"):
        ready_storage(client).read_exact_version(
            object_key="key", version_id="v-17",
            expected_sha256="b" * 64, expected_size=len(content),
        )


def test_delete_requires_exact_version_receipt():
    client = good_s3_client()
    receipt = ready_storage(client).delete_exact_version(
        object_key="quarantine/test/object", version_id="v-17"
    )
    assert receipt["version_id"] == "v-17"
    assert receipt["delete_marker"] is False
    client.delete_object.assert_called_once_with(
        Bucket=BUCKET, Key="quarantine/test/object", VersionId="v-17"
    )

    client.delete_object.return_value = {"VersionId": "another-version"}
    with pytest.raises(StorageIntegrityError, match="receipt"):
        ready_storage(client).delete_exact_version(
            object_key="key", version_id="v-17"
        )


class FakeSocket:
    def __init__(self, response):
        self.response = response
        self.sent = []
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.closed = True

    def sendall(self, data):
        self.sent.append(data)

    def recv(self, size):
        if self.response is None:
            return b""
        response, self.response = self.response, None
        return response


def scanner_identity(content):
    return ObjectIdentity(
        source_file_id=uuid4(),
        provider="aws_s3",
        region=REGION,
        bucket=BUCKET,
        object_key="quarantine/synthetic/object",
        object_version="v-17",
        sha256=hashlib.sha256(content).hexdigest(),
        byte_size=len(content),
    )


def version_response():
    return FakeSocket(b"ClamAV 1.4.2/28000/Sat Dec 12 10:00:00 2026\0")


def run_scan(verdict):
    content = b"synthetic scanner fixture"
    sockets = [version_response(), FakeSocket(verdict.encode("ascii") + b"\0"), version_response()]
    scanner = ClamAVScanner(
        ClamAVSettings(host="scanner.internal"),
        connect=lambda *args, **kwargs: sockets.pop(0),
    )
    identity = scanner_identity(content)
    return scanner, identity, scanner.scan(
        identity, content, correlation_id=uuid4()
    )


def test_clamav_clean_result_binds_exact_bytes_and_signature_metadata():
    scanner, identity, evidence = run_scan("stream: OK")
    assert evidence.verdict == "clean"
    assert evidence.scanner_product == "ClamAV"
    assert evidence.scanner_version == "1.4.2"
    assert evidence.signature_database_version == "28000"
    assert evidence.object_version == evidence.scanned_object_version == "v-17"
    assert evidence.object_sha256 == evidence.scanned_sha256
    validate_clean_scan_evidence(
        identity,
        evidence,
        now=evidence.completed_at + timedelta(seconds=1),
        max_signature_age=timedelta(days=7),
    )


def test_clamav_malware_verdict_is_rejected_not_clean():
    _, _, evidence = run_scan("stream: Eicar-Test-Signature FOUND")
    assert evidence.verdict == "rejected"
    assert evidence.failure_code == "malware_detected"


def test_clamav_unknown_or_malformed_verdict_fails_closed():
    content = b"synthetic scanner fixture"
    sockets = [version_response(), FakeSocket(b"stream: MAYBE\0"), version_response()]
    scanner = ClamAVScanner(
        ClamAVSettings(host="scanner.internal"),
        connect=lambda *args, **kwargs: sockets.pop(0),
    )
    with pytest.raises(ScannerUnavailableError, match="unknown"):
        scanner.scan(scanner_identity(content), content, correlation_id=uuid4())


def test_clamav_refuses_bytes_that_do_not_match_authoritative_identity():
    content = b"synthetic scanner fixture"
    scanner = ClamAVScanner(
        ClamAVSettings(host="scanner.internal"),
        connect=lambda *args, **kwargs: pytest.fail("scanner must not be contacted"),
    )
    identity = scanner_identity(content)
    with pytest.raises(ValueError, match="digest"):
        scanner.scan(identity, b"synthetic scanner fixturE", correlation_id=uuid4())


def test_clamav_signature_change_during_scan_requires_retry():
    content = b"synthetic scanner fixture"
    first = version_response()
    second = FakeSocket(b"stream: OK\0")
    changed = FakeSocket(b"ClamAV 1.4.2/28001/Mon Dec 12 10:00:00 2026\0")
    sockets = [first, second, changed]
    scanner = ClamAVScanner(
        ClamAVSettings(host="scanner.internal"),
        connect=lambda *args, **kwargs: sockets.pop(0),
    )
    with pytest.raises(ScannerUnavailableError, match="changed"):
        scanner.scan(scanner_identity(content), content, correlation_id=uuid4())


def test_clamav_unavailable_service_fails_closed():
    def unavailable(*args, **kwargs):
        raise socket.timeout()
    scanner = ClamAVScanner(ClamAVSettings(host="scanner.internal"), connect=unavailable)
    content = b"synthetic scanner fixture"
    with pytest.raises(ScannerUnavailableError, match="unavailable"):
        scanner.scan(scanner_identity(content), content, correlation_id=uuid4())


def test_object_operations_are_blocked_until_bucket_controls_are_verified():
    client = good_s3_client()
    storage = S3QuarantineStorage(settings(), client)
    with pytest.raises(StorageConfigurationError, match="Validate private bucket"):
        storage.put_quarantined_object(source_file_id=uuid4(), content=b"synthetic")
    client.put_object.assert_not_called()


def test_clamav_environment_requires_mtls_for_remote_scanner(monkeypatch):
    monkeypatch.setenv("FINANCE_HELPER_CLAMAV_HOST", "clamav.private.example")
    monkeypatch.delenv("FINANCE_HELPER_CLAMAV_TLS_CA_FILE", raising=False)
    monkeypatch.delenv("FINANCE_HELPER_CLAMAV_TLS_CERT_FILE", raising=False)
    monkeypatch.delenv("FINANCE_HELPER_CLAMAV_TLS_KEY_FILE", raising=False)
    with pytest.raises(ValueError, match="mutual TLS"):
        ClamAVSettings.from_env()


def test_clamav_environment_allows_loopback_sidecar_without_tls(monkeypatch):
    monkeypatch.setenv("FINANCE_HELPER_CLAMAV_HOST", "127.0.0.1")
    monkeypatch.delenv("FINANCE_HELPER_CLAMAV_TLS_CA_FILE", raising=False)
    monkeypatch.delenv("FINANCE_HELPER_CLAMAV_TLS_CERT_FILE", raising=False)
    monkeypatch.delenv("FINANCE_HELPER_CLAMAV_TLS_KEY_FILE", raising=False)
    config = ClamAVSettings.from_env()
    assert config.host == "127.0.0.1"
    assert config.port == 3310


def test_clamav_environment_requires_client_certificate_and_key_pair(monkeypatch):
    monkeypatch.setenv("FINANCE_HELPER_CLAMAV_HOST", "127.0.0.1")
    monkeypatch.setenv("FINANCE_HELPER_CLAMAV_TLS_CERT_FILE", "/tmp/synthetic-client.crt")
    monkeypatch.delenv("FINANCE_HELPER_CLAMAV_TLS_KEY_FILE", raising=False)
    with pytest.raises(ValueError, match="configured together"):
        ClamAVSettings.from_env()


def test_s3_orphan_inventory_lists_only_old_immutable_versions_in_quarantine_prefix():
    from datetime import datetime, timedelta, timezone

    client = good_s3_client()
    cutoff = datetime.now(timezone.utc) - timedelta(days=2)
    client.get_paginator.return_value.paginate.return_value = [
        {
            "Versions": [
                {
                    "Key": "quarantine/old/object",
                    "VersionId": "old-version",
                    "LastModified": cutoff - timedelta(hours=1),
                },
                {
                    "Key": "quarantine/recent/object",
                    "VersionId": "recent-version",
                    "LastModified": cutoff + timedelta(hours=1),
                },
            ],
            "DeleteMarkers": [
                {
                    "Key": "quarantine/deleted/object",
                    "VersionId": "delete-marker-version",
                    "LastModified": cutoff - timedelta(days=5),
                }
            ],
        }
    ]
    storage = ready_storage(client)
    result = storage.list_quarantine_object_versions(older_than=cutoff, max_items=10)
    assert result == [{
        "object_key": "quarantine/old/object",
        "version_id": "old-version",
        "last_modified": cutoff - timedelta(hours=1),
    }]
    client.get_paginator.assert_called_once_with("list_object_versions")


def test_s3_orphan_inventory_rejects_invalid_provider_version_metadata():
    from datetime import datetime, timedelta, timezone

    client = good_s3_client()
    cutoff = datetime.now(timezone.utc) - timedelta(days=2)
    client.get_paginator.return_value.paginate.return_value = [{
        "Versions": [{
            "Key": "quarantine/invalid/object",
            "VersionId": "null",
            "LastModified": cutoff - timedelta(days=1),
        }]
    }]
    with pytest.raises(StorageIntegrityError, match="invalid quarantine version"):
        ready_storage(client).list_quarantine_object_versions(
            older_than=cutoff, max_items=10
        )


def test_s3_orphan_inventory_requires_aware_cutoff_and_bounded_batch():
    from datetime import datetime, timezone

    storage = ready_storage(good_s3_client())
    with pytest.raises(ValueError, match="aware UTC"):
        storage.list_quarantine_object_versions(
            older_than=datetime.now(), max_items=10
        )
    with pytest.raises(ValueError, match="between 1 and 500"):
        storage.list_quarantine_object_versions(
            older_than=datetime.now(timezone.utc), max_items=501
        )
