"""Bounded ClamAV daemon client using the documented INSTREAM protocol.

This module returns evidence for the exact bytes it receives. It does not
persist evidence or change file state; the database lease-fenced routine does.
The scanner daemon must run in an isolated private network with UTC timezone.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import re
import socket
import struct
import time
from typing import Callable
from uuid import UUID

from backend.app.security.file_scan_policy import ObjectIdentity, ScanEvidence


class ScannerUnavailableError(RuntimeError):
    """Scanner is unavailable or returned an invalid protocol response."""


@dataclass(frozen=True)
class ClamAVSettings:
    host: str
    port: int = 3310
    timeout_seconds: float = 15.0
    max_object_bytes: int = 4 * 1024 * 1024
    chunk_bytes: int = 64 * 1024

    def __post_init__(self):
        if not self.host or not 1 <= self.port <= 65535:
            raise ValueError("A scanner host and valid TCP port are required.")
        if not 0.1 <= self.timeout_seconds <= 60:
            raise ValueError("Scanner timeout must be between 0.1 and 60 seconds.")
        if not 1 <= self.max_object_bytes <= 4 * 1024 * 1024:
            raise ValueError("Scanner object limit must be between 1 byte and 4 MiB.")
        if not 1024 <= self.chunk_bytes <= 256 * 1024:
            raise ValueError("Scanner chunk size must be between 1 KiB and 256 KiB.")


_VERSION = re.compile(r"^ClamAV ([^/]+)/([0-9]+)/(.+)$")


@dataclass(frozen=True)
class _Version:
    engine: str
    database: str
    updated_at: datetime


class ClamAVScanner:
    def __init__(
        self,
        settings: ClamAVSettings,
        *,
        connect: Callable = socket.create_connection,
    ):
        self.settings = settings
        self._connect = connect

    def _command(self, command: bytes) -> str:
        try:
            with self._connect(
                (self.settings.host, self.settings.port),
                timeout=self.settings.timeout_seconds,
            ) as connection:
                connection.sendall(command)
                response = bytearray()
                while len(response) <= 1024:
                    chunk = connection.recv(256)
                    if not chunk:
                        break
                    response.extend(chunk)
                    if b"\0" in response:
                        break
        except (OSError, TimeoutError):
            raise ScannerUnavailableError("Scanner service is unavailable.") from None
        if not response.endswith(b"\0"):
            raise ScannerUnavailableError("Scanner returned an incomplete protocol response.")
        try:
            return bytes(response[:-1]).decode("ascii", errors="strict")
        except UnicodeDecodeError:
            raise ScannerUnavailableError("Scanner returned an invalid protocol response.") from None

    def _version(self) -> _Version:
        response = self._command(b"zVERSION\0")
        match = _VERSION.fullmatch(response)
        if not match:
            raise ScannerUnavailableError("Scanner version metadata is invalid.")
        try:
            updated = datetime.strptime(match.group(3), "%a %b %d %H:%M:%S %Y").replace(tzinfo=timezone.utc)
        except ValueError:
            raise ScannerUnavailableError("Scanner signature timestamp is invalid.") from None
        return _Version(match.group(1), match.group(2), updated)

    def scan(
        self,
        identity: ObjectIdentity,
        content: bytes,
        *,
        correlation_id: UUID,
    ) -> ScanEvidence:
        """Scan bounded bytes and return exact-version evidence; never persists state."""
        if not isinstance(content, bytes) or not 1 <= len(content) <= self.settings.max_object_bytes:
            raise ValueError("Scanner input is outside the configured byte limit.")
        if len(content) != identity.byte_size:
            raise ValueError("Scanner input size does not match authoritative object metadata.")
        digest = hashlib.sha256(content).hexdigest()
        if digest != identity.sha256:
            raise ValueError("Scanner input digest does not match authoritative object metadata.")

        started = datetime.now(timezone.utc)
        before = self._version()
        try:
            with self._connect(
                (self.settings.host, self.settings.port),
                timeout=self.settings.timeout_seconds,
            ) as connection:
                connection.sendall(b"zINSTREAM\0")
                for offset in range(0, len(content), self.settings.chunk_bytes):
                    chunk = content[offset : offset + self.settings.chunk_bytes]
                    connection.sendall(struct.pack("!I", len(chunk)) + chunk)
                connection.sendall(struct.pack("!I", 0))
                response = bytearray()
                while len(response) <= 1024:
                    chunk = connection.recv(256)
                    if not chunk:
                        break
                    response.extend(chunk)
                    if b"\0" in response:
                        break
        except (OSError, TimeoutError):
            raise ScannerUnavailableError("Scanner service is unavailable.") from None
        if not response.endswith(b"\0"):
            raise ScannerUnavailableError("Scanner returned an incomplete scan response.")
        try:
            verdict_text = bytes(response[:-1]).decode("ascii", errors="strict")
        except UnicodeDecodeError:
            raise ScannerUnavailableError("Scanner returned an invalid scan response.") from None
        after = self._version()
        if before != after:
            raise ScannerUnavailableError("Scanner signatures changed during the scan; retry required.")
        completed = datetime.now(timezone.utc)

        if verdict_text == "stream: OK":
            verdict, failure = "clean", None
        elif verdict_text.startswith("stream: ") and verdict_text.endswith(" FOUND"):
            verdict, failure = "rejected", "malware_detected"
        elif verdict_text.endswith(" ERROR"):
            verdict, failure = "error", "scanner_error"
        else:
            raise ScannerUnavailableError("Scanner verdict is unknown or malformed.")

        return ScanEvidence(
            source_file_id=identity.source_file_id,
            object_version=identity.object_version,
            object_sha256=identity.sha256,
            scanned_object_version=identity.object_version,
            scanned_sha256=digest,
            scanner_product="ClamAV",
            scanner_version=before.engine,
            signature_database_version=before.database,
            signature_updated_at=before.updated_at,
            verdict=verdict,
            started_at=started,
            completed_at=completed,
            correlation_id=correlation_id,
            failure_code=failure,
        )
