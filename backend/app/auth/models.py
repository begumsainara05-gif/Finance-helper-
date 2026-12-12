"""Small provider-neutral identity value object shared by auth and repository layers."""
from dataclasses import dataclass


@dataclass(frozen=True)
class VerifiedIdentity:
    """Issuer and subject extracted only after successful access-token verification."""

    subject: str
    issuer: str
    token_fingerprint: str = ""
    expires_at: int = 0
