"""Fail-closed AWS S3 quarantine adapter.

The adapter never creates public ACLs or presigned URLs. Configure a dedicated
private bucket with versioning, account/bucket public-access blocks, KMS
encryption and BucketOwnerEnforced ownership before enabling it.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass
import hashlib
import hmac
import os
import re
from typing import Any
from uuid import UUID, uuid4
from urllib.parse import urlparse


class StorageConfigurationError(ValueError):
    """Raised when private object-storage configuration is absent or unsafe."""


class StorageIntegrityError(RuntimeError):
    """Raised when provider metadata or object bytes fail integrity checks."""


@dataclass(frozen=True)
class S3QuarantineSettings:
    bucket: str
    region: str
    kms_key_id: str
    endpoint_url: str | None = None
    max_object_bytes: int = 4 * 1024 * 1024

    @classmethod
    def from_env(cls) -> "S3QuarantineSettings":
        provider = os.getenv("FINANCE_HELPER_STORAGE_PROVIDER", "").strip().lower()
        if provider != "aws_s3":
            raise StorageConfigurationError(
                "Private storage is disabled; explicitly select the reviewed aws_s3 adapter."
            )
        # Static long-lived IAM keys are prohibited. Use workload identity,
        # web identity federation, or an attached instance/task role.
        if (
            os.getenv("AWS_ACCESS_KEY_ID")
            or os.getenv("AWS_SECRET_ACCESS_KEY")
            or os.getenv("AWS_PROFILE")
            or os.getenv("AWS_SHARED_CREDENTIALS_FILE")
        ):
            raise StorageConfigurationError(
                "Static/profile AWS credentials are not accepted; configure workload identity."
            )
        bucket = os.getenv("FINANCE_HELPER_S3_BUCKET", "").strip()
        region = os.getenv("AWS_REGION", "").strip()
        kms_key_id = os.getenv("FINANCE_HELPER_S3_KMS_KEY_ID", "").strip()
        endpoint = os.getenv("FINANCE_HELPER_S3_ENDPOINT_URL", "").strip() or None
        if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", bucket):
            raise StorageConfigurationError("A valid dedicated S3 bucket is required.")
        if not re.fullmatch(r"[a-z]{2}(-[a-z0-9]+)+-\d", region):
            raise StorageConfigurationError("A valid AWS region is required.")
        if not kms_key_id or len(kms_key_id) > 2048:
            raise StorageConfigurationError("A dedicated KMS key identifier is required.")
        if endpoint:
            parsed = urlparse(endpoint)
            if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
                raise StorageConfigurationError("Custom S3 endpoints must use HTTPS without embedded credentials.")
            if parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
                raise StorageConfigurationError("Custom S3 endpoint must be an origin without path or query.")
        return cls(bucket=bucket, region=region, kms_key_id=kms_key_id, endpoint_url=endpoint)


@dataclass(frozen=True)
class StoredObjectVersion:
    object_key: str
    version_id: str
    sha256: str
    byte_size: int


class S3QuarantineStorage:
    """Small private-object adapter; callers must persist the returned version."""

    def __init__(self, settings: S3QuarantineSettings, client: Any | None = None):
        self.settings = settings
        self._bucket_validated = False
        if client is None:
            try:
                import boto3
            except ImportError as exc:  # pragma: no cover - dependency failure
                raise StorageConfigurationError("The AWS S3 SDK is not installed.") from exc
            session = boto3.Session(region_name=settings.region)
            credentials = session.get_credentials()
            credential_method = getattr(credentials, "method", None)
            if credential_method not in {
                "iam-role",
                "container-role",
                "assume-role-with-web-identity",
            }:
                raise StorageConfigurationError(
                    "S3 adapter requires workload identity from a task, instance or web-identity role."
                )
            client = session.client(
                "s3",
                region_name=settings.region,
                endpoint_url=settings.endpoint_url,
            )
        self._client = client

    def validate_bucket_security(self) -> None:
        """Fail closed unless the bucket's required controls are enabled."""
        self._bucket_validated = False
        self._client.head_bucket(Bucket=self.settings.bucket)
        versioning = self._client.get_bucket_versioning(Bucket=self.settings.bucket)
        if versioning.get("Status") != "Enabled":
            raise StorageConfigurationError("S3 bucket versioning must be enabled.")
        public = self._client.get_public_access_block(Bucket=self.settings.bucket)
        config = public.get("PublicAccessBlockConfiguration", {})
        required = (
            "BlockPublicAcls",
            "IgnorePublicAcls",
            "BlockPublicPolicy",
            "RestrictPublicBuckets",
        )
        if any(config.get(name) is not True for name in required):
            raise StorageConfigurationError("All four S3 public-access-block controls must be enabled.")
        ownership = self._client.get_bucket_ownership_controls(Bucket=self.settings.bucket)
        rules = ownership.get("OwnershipControls", {}).get("Rules", [])
        if not any(rule.get("ObjectOwnership") == "BucketOwnerEnforced" for rule in rules):
            raise StorageConfigurationError("S3 BucketOwnerEnforced ownership is required.")
        encryption = self._client.get_bucket_encryption(Bucket=self.settings.bucket)
        rules = encryption.get("ServerSideEncryptionConfiguration", {}).get("Rules", [])
        valid = any(
            rule.get("ApplyServerSideEncryptionByDefault", {}).get("SSEAlgorithm") == "aws:kms"
            and rule.get("ApplyServerSideEncryptionByDefault", {}).get("KMSMasterKeyID") == self.settings.kms_key_id
            for rule in rules
        )
        if not valid:
            raise StorageConfigurationError("The bucket must enforce the configured dedicated KMS key.")
        self._bucket_validated = True

    def _require_bucket_validated(self) -> None:
        if not self._bucket_validated:
            raise StorageConfigurationError(
                "Validate private bucket controls before any object operation."
            )

    def put_quarantined_object(
        self,
        *,
        source_file_id: UUID,
        content: bytes,
        expected_sha256: str | None = None,
    ) -> StoredObjectVersion:
        """Store bounded bytes under a random key and require a provider version ID."""
        self._require_bucket_validated()
        if not isinstance(content, bytes) or not 1 <= len(content) <= self.settings.max_object_bytes:
            raise ValueError("Object size is outside the configured upload limit.")
        digest = hashlib.sha256(content).hexdigest()
        if expected_sha256 is not None and (
            not re.fullmatch(r"[0-9a-f]{64}", expected_sha256)
            or not hmac.compare_digest(digest, expected_sha256)
        ):
            raise StorageIntegrityError("Upload digest does not match server-computed bytes.")
        key = f"quarantine/{source_file_id}/{uuid4().hex}"
        response = self._client.put_object(
            Bucket=self.settings.bucket,
            Key=key,
            Body=content,
            ContentLength=len(content),
            ContentType="application/octet-stream",
            Metadata={"source-file-id": str(source_file_id), "sha256": digest},
            ServerSideEncryption="aws:kms",
            SSEKMSKeyId=self.settings.kms_key_id,
            BucketKeyEnabled=True,
            ChecksumSHA256=base64.b64encode(bytes.fromhex(digest)).decode("ascii"),
        )
        version_id = response.get("VersionId")
        if not isinstance(version_id, str) or not version_id or version_id == "null":
            raise StorageIntegrityError("Provider did not return an immutable object version.")
        return StoredObjectVersion(key, version_id, digest, len(content))

    def read_exact_version(
        self,
        *,
        object_key: str,
        version_id: str,
        expected_sha256: str,
        expected_size: int,
    ) -> bytes:
        """Read only the specified immutable version and independently verify it."""
        self._require_bucket_validated()
        if not version_id or version_id == "null":
            raise ValueError("An immutable object version is required.")
        if not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
            raise ValueError("A valid expected SHA-256 is required.")
        if not 1 <= expected_size <= self.settings.max_object_bytes:
            raise ValueError("Expected object size is outside the configured limit.")
        response = self._client.get_object(
            Bucket=self.settings.bucket,
            Key=object_key,
            VersionId=version_id,
        )
        if response.get("VersionId") != version_id or response.get("ContentLength") != expected_size:
            response["Body"].close()
            raise StorageIntegrityError("Provider returned a different object version or size.")
        body = response["Body"]
        chunks: list[bytes] = []
        total = 0
        digest = hashlib.sha256()
        try:
            while True:
                chunk = body.read(64 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > self.settings.max_object_bytes or total > expected_size:
                    raise StorageIntegrityError("Stored object exceeded its recorded byte limit.")
                digest.update(chunk)
                chunks.append(chunk)
        finally:
            body.close()
        if total != expected_size or not hmac.compare_digest(digest.hexdigest(), expected_sha256):
            raise StorageIntegrityError("Stored object bytes do not match recorded size and SHA-256.")
        return b"".join(chunks)

    def list_quarantine_object_versions(
        self,
        *,
        older_than: Any,
        max_items: int = 500,
    ) -> list[dict[str, Any]]:
        """List bounded, old, non-delete-marker versions in the quarantine prefix."""
        self._require_bucket_validated()
        if not hasattr(older_than, "tzinfo") or older_than.tzinfo is None:
            raise ValueError("An aware UTC cutoff is required.")
        if not isinstance(max_items, int) or isinstance(max_items, bool) or not 1 <= max_items <= 500:
            raise ValueError("Orphan inventory limit must be between 1 and 500.")

        paginator = self._client.get_paginator("list_object_versions")
        results: list[dict[str, Any]] = []
        pages = paginator.paginate(
            Bucket=self.settings.bucket,
            Prefix="quarantine/",
            PaginationConfig={"PageSize": 1000},
        )
        for page in pages:
            for item in page.get("Versions", []):
                key = item.get("Key")
                version_id = item.get("VersionId")
                modified = item.get("LastModified")
                if (
                    not isinstance(key, str)
                    or not key.startswith("quarantine/")
                    or not isinstance(version_id, str)
                    or not version_id
                    or version_id == "null"
                    or not hasattr(modified, "tzinfo")
                    or modified.tzinfo is None
                ):
                    raise StorageIntegrityError("Provider returned invalid quarantine version metadata.")
                if modified < older_than:
                    results.append({
                        "object_key": key,
                        "version_id": version_id,
                        "last_modified": modified,
                    })
                    if len(results) >= max_items:
                        return results
        return results

    def delete_exact_version(self, *, object_key: str, version_id: str) -> dict[str, Any]:
        """Delete one immutable version; caller must persist and verify the receipt."""
        self._require_bucket_validated()
        if not version_id or version_id == "null":
            raise ValueError("An exact immutable object version is required for deletion.")
        response = self._client.delete_object(
            Bucket=self.settings.bucket,
            Key=object_key,
            VersionId=version_id,
        )
        if response.get("VersionId") != version_id:
            raise StorageIntegrityError("Provider deletion receipt did not identify the requested version.")
        return {
            "version_id": version_id,
            "delete_marker": response.get("DeleteMarker") is True,
            "request_id": response.get("ResponseMetadata", {}).get("RequestId"),
        }
