from fastapi import APIRouter

router = APIRouter(tags=["system"])


@router.get("/health", summary="Check API availability")
def health_check() -> dict[str, str]:
    """Return process health only; this does not imply database readiness."""
    return {"status": "ok", "service": "finance-helper-api"}
