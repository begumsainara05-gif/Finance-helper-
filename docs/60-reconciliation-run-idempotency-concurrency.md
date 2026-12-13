# Reconciliation Run Idempotency Concurrency

- Status: **development-only synthetic PostgreSQL regression coverage**
- Route service: `create_persistent_reconciliation_run`
- Test module: `tests/integration/test_persistent_reconciliation_api.py`

## Guarantee

Before looking up an existing run, the service acquires a transaction-scoped PostgreSQL advisory lock derived from the authorized organization ID and idempotency key. It then performs an explicitly organization-scoped lookup. This closes the missing-row race where two simultaneous first requests could both observe no existing run and race to insert against the unique constraint.

The key is unique within an organization, not globally. Different organizations do not intentionally serialize on the same key, except for the theoretical possibility of a harmless hash collision causing extra waiting.

## Regression coverage

A PostgreSQL integration test submits the same first reconciliation request concurrently through two independently authorized tenant transactions. It asserts both callers receive the same run ID, exactly one response is marked as a replay, and exactly one run row exists for the organization/key.

## Limits

This test validates the transaction behavior against the synthetic PostgreSQL CI schema. It is not a production load test, distributed queue guarantee, tax-rule review, or production readiness approval. The reconciliation service remains behind its development-only guard and must not process real taxpayer data.
