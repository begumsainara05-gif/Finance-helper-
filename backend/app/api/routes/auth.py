"""Authentication status endpoint; no account/session management is implemented."""
from fastapi import APIRouter, Depends

from backend.app.auth.identity import VerifiedIdentity, require_verified_identity

router = APIRouter(prefix="/auth", tags=["authentication"])


@router.get("/session", summary="Verify the current access-token identity")
async def verify_session(
    identity: VerifiedIdentity = Depends(require_verified_identity),
) -> dict[str, bool]:
    # Do not return provider subjects or trust client-supplied organization/role claims.
    # Internal-user mapping and active organization membership are separate gates.
    return {"authenticated": True}
