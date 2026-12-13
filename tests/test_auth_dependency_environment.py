import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from backend.app.auth.authorization import ALLOWED_PERMISSIONS
from backend.app.auth.dependencies import require_authorized_tenant
from backend.app.auth.models import VerifiedIdentity


@pytest.mark.parametrize("permission", sorted(ALLOWED_PERMISSIONS))
def test_tenant_dependencies_reject_non_development_before_pool_access(
    monkeypatch, permission
):
    monkeypatch.setenv("FINANCE_HELPER_ENV", "production")
    dependency = require_authorized_tenant(permission)
    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(postgres_pool=None))
    )

    async def invoke_dependency():
        generator = dependency(
            request=request,
            organization_id="00000000-0000-4000-8000-000000000001",
            identity=VerifiedIdentity(
                issuer="https://identity.example/",
                subject="synthetic-subject",
            ),
        )
        with pytest.raises(HTTPException) as raised:
            await generator.__anext__()
        assert raised.value.status_code == 503
        assert raised.value.detail == (
            "Tenant persistence is disabled outside the development POC."
        )

    asyncio.run(invoke_dependency())


def test_tenant_dependency_keeps_development_pool_unconfigured_error(monkeypatch):
    monkeypatch.setenv("FINANCE_HELPER_ENV", "development")
    dependency = require_authorized_tenant("clients.read")
    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(postgres_pool=None))
    )

    async def invoke_dependency():
        generator = dependency(
            request=request,
            organization_id="00000000-0000-4000-8000-000000000001",
            identity=VerifiedIdentity(
                issuer="https://identity.example/",
                subject="synthetic-subject",
            ),
        )
        with pytest.raises(HTTPException) as raised:
            await generator.__anext__()
        assert raised.value.status_code == 503
        assert raised.value.detail == "Tenant data access is not configured."

    asyncio.run(invoke_dependency())
