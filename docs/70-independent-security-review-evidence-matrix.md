# Independent Security Review Evidence Matrix

Status: review preparation worksheet. Completing this file does **not** constitute an independent security audit.
Scope: Finance Helper v0.1 development POC; synthetic fixtures only.

## Review protocol

The reviewer must inspect the exact release candidate commit, deployment configuration, database grants and provider settings. Automated CI is supporting evidence, not a substitute for manual review or adversarial testing.

For each item record: reviewer, date, commit/config version, evidence link, severity, finding, remediation owner, retest result and residual risk. Do not mark an item passed based only on source-code intent.

## Required review areas

| Area | Required evidence | Minimum adversarial checks | Status |
|---|---|---|---|
| Identity verification | Issuer, audience, JWKS, algorithm and clock configuration | Wrong issuer/audience, expired/not-yet-valid token, key rotation, unknown key, malformed claims | Not independently reviewed |
| Account lifecycle | Registration/invitation, verification, recovery, logout, revocation and account closure | Replay, stale session, revoked membership, role demotion, identity unlink | Provider workflows incomplete |
| Tenant authorization | Route inventory, permission matrix, RLS, grants, runtime DB roles | Cross-tenant reads/writes/counts/search/export, IDOR, pagination leaks | CI-tested; independent review open |
| Privileged SQL | Every SECURITY DEFINER function, owner, search_path, grants and call graph | Role escalation, unsafe search path, caller-controlled settings, unintended execute grants | Code review started; independent review open |
| File ingestion | Upload route, byte/row/column bounds, parser, quarantine, scanner, object storage | MIME spoofing, signature mismatch, parser bombs, duplicate headers, oversized streaming, malware test file | Quarantine/scanner/storage incomplete |
| Session and rate limiting | Redis configuration, HMAC secret lifecycle, TTL and failure behavior | Redis outage, key rotation, distributed concurrency, spoofed forwarding headers | Contract tests present; deployment review open |
| Secrets and supply chain | Full history scan, lockfiles, SBOM, dependency alerts and update policy | Secret leak, vulnerable transitive dependency, untrusted build artifact | CI scans; release SBOM/review open |
| Privacy and deletion | Data-flow map, inventory, notices, retention, deletion and backup expiry | Rights request, partial deletion failure, legal hold, residual backup | Design review open |
| Audit and monitoring | Event schema, access logs, alert rules and support access | Tampering, log injection, sensitive-data leakage, alert bypass | Production monitoring not configured |
| Availability and recovery | Backup policy, restore evidence, RPO/RTO, incident runbooks | Restore corruption, region/provider outage, credential compromise | No production environment |
| Frontend and accessibility | Browser/device test report and supported-browser matrix | Keyboard, focus, screen reader, contrast, small viewport, session expiration | CI browser smoke only; manual device review open |
| Tax-domain correctness | Versioned formats, CA-reviewed rules and independent fixture corpus | Amendments, notes, duplicate invoices, rounding, period mismatch, false matches | CA review not completed |

## Finding severity and release rules

- Critical: immediate exploitable compromise, cross-tenant disclosure at scale, authentication bypass, arbitrary privileged database access. Release blocked.
- High: material confidentiality/integrity impact or reliable privilege escalation. Release blocked.
- Medium: bounded security weakness requiring remediation or explicit risk acceptance by the accountable owner.
- Low/informational: hardening or documentation issue; track with owner and due date.

Do not downgrade a finding solely because the product is a POC if a deployed environment or real data could be affected.

## Evidence checklist for the reviewer

- [ ] Exact commit SHA and dependency lockfiles recorded.
- [ ] Runtime role and all database grants exported from the target environment.
- [ ] Every SECURITY DEFINER routine reviewed for owner, search_path, grants and authorization checks.
- [ ] All protected API routes tested with each role and at least two synthetic tenants.
- [ ] Membership revocation and role changes tested on subsequent requests and background jobs.
- [ ] Upload pipeline tested with adversarial synthetic files before any file retention is enabled.
- [ ] Secrets, logs, telemetry and support exports inspected for sensitive values.
- [ ] Restore and deletion evidence reviewed.
- [ ] Critical/high findings resolved and independently retested.
- [ ] Residual risks accepted in writing by the named release owner.

## Sign-off

Reviewer name/organization: ____________________

Review date and exact commit: ____________________

Critical/high findings outstanding: ____________________

Retest evidence: ____________________

Residual risks and owner acceptance: ____________________

Final recommendation: [ ] Go  [ ] Conditional  [ ] No-go

A "Go" recommendation is valid only for the reviewed commit, configuration and deployment scope.
