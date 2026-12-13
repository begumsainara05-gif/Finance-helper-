"""Bounded ClamAV daemon client using the documented INSTREAM protocol.

This module returns evidence for the exact bytes it receives. It does not
persist evidence or change file state; the database lease-fenced routine does.
The scanner daemon must run in an isolated private network with UTC timezone.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import ipaddress
import os
import re
import socket
import ssl
import struct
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
    tls_ca_file: str | None = None
    tls_cert_file: str | None = None
    tls_key_file: str | None = None

    @classmethod
    def from_env(cls) -> "ClamAVSettings":
        host = os.getenv("FINANCE_HELPER_CLAMAV_HOST", "").strip()
        if not host or "://" in host or any(char.isspace() for char in host):
            raise ValueError("A scanner host name or IP address is required.")
        try:
            port = int(os.getenv("FINANCE_HELPER_CLAMAV_PORT", "3310"))
            timeout = float(os.getenv("FINANCE_HELPER_CLAMAV_TIMEOUT_SECONDS", "15"))
        except ValueError:
            raise ValueError("Scanner port and timeout configuration are invalid.") from None
        ca = os.getenv("FINANCE_HELPER_CLAMAV_TLS_CA_FILE", "").strip() or None
        cert = os.getenv("FINANCE_HELPER_CLAMAV_TLS_CERT_FILE", "").strip() or None
        key = os.getenv("FINANCE_HELPER_CLAMAV_TLS_KEY_FILE", "").strip() or None
        try:
            local = host.lower() == "localhost" or ipaddress.ip_address(host).is_loopback
        except ValueError:
            local = False
        if not local and not (ca and cert and key):
            raise ValueError("Remote scanner endpoints require TLS CA validation and mutual TLS client credentials.")
        if bool(cert) != bool(key):
            raise ValueError("Scanner mutual TLS certificate and key must be configured together.")
        if (cert or key) and not ca:
            raise ValueError("Scanner client credentials require a trusted TLS CA file.")
        return cls(host=host, port=port, timeout_seconds=timeout,
                   tls_ca_file=ca, tls_cert_file=cert, tls_key_file=key)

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
        self._ssl_context = None
        if settings.tls_ca_file:
            try:
                self._ssl_context = ssl.create_default_context(cafile=settings.tls_ca_file)
                if settings.tls_cert_file and settings.tls_key_file:
                    self._ssl_context.load_cert_chain(
                        certfile=settings.tls_cert_file,
                        keyfile=settings.tls_key_file,
                    )
            except (OSError, ssl.SSLError):
                raise ValueError("Scanner TLS configuration could not be loaded.") from None

    def _open_connection(self):
        connection = self._connect(
            (self.settings.host, self.settings.port),
            timeout=self.settings.timeout_seconds,
        )
        if self._ssl_context is not None:
            return self._ssl_context.wrap_socket(
                connection,
                server_hostname=self.settings.host,
            )
        return connection

    def health_check(self) -> None:
        """Verify the daemon responds with parseable engine/signature metadata."""
        self._version()

    def _command(self, command: bytes) -> str:
        try:
            with self._open_connection() as connection:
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
            with self._open_connection() as connection:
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
