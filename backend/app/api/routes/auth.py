from fastapi import APIRouter, Header, HTTPException

from backend.app.core.supabase_auth import (
    SupabaseAuthConfigurationError,
    SupabaseTokenError,
    verify_supabase_access_token,
)

router = APIRouter(prefix="/auth", tags=["development-auth"])


@router.get("/session", summary="Verify a Supabase Auth session")
def verify_session(authorization: str | None = Header(default=None)) -> dict[str, str]:
    """Verify identity only; this endpoint does not authorize organization access."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="A bearer access token is required.")

    token = authorization.removeprefix("Bearer ").strip()
    if not token or len(token) > 16_384:
        raise HTTPException(status_code=401, detail="The access token is invalid.")

    try:
        identity = verify_supabase_access_token(token)
    except SupabaseTokenError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except SupabaseAuthConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    return {"status": "authenticated", **identity}
