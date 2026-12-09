# Security, Privacy and Compliance

Security is a release requirement because the platform handles sensitive business and tax records.

## Controls
- Strong authentication and session revocation.
- Least-privilege, server-side organization/client authorization.
- TLS in transit; encryption at rest for databases, object storage and backups.
- Central secret management and rotation.
- Restricted support access with audit.
- Sensitive identifier masking and redacted logs.
- Upload allowlists, signature checks, size/row limits, malware scanning and isolated parsing.
- Backups, tested restoration, monitoring and incident response.

## Privacy
Obtain qualified review of the DPDP Act, 2023, DPDP Rules, 2025, commencement schedule and other applicable obligations at launch. Define roles, purpose, notices, lawful basis/consent, minimization, retention, deletion, rights requests, breach handling, processors and cross-border considerations.

## Tax responsibility
A match is a data comparison, not a legal conclusion or proof of ITC eligibility. Have a qualified CA review tax logic. Do not claim government approval or affiliation without formal evidence.

## Launch blockers
No production data while critical/high vulnerabilities, cross-tenant leakage, uncontrolled privileged access, unclear retention or missing recovery evidence remain.


## API boundary hardening in the development preview

- The API defaults to no browser CORS origins outside explicit development mode. Production deployments must configure exact trusted origins; an absent allowlist denies browser origins.
- Reconciliation JSON parsing rejects duplicate object keys and non-standard numeric constants.
- These controls reduce ambiguous input and accidental browser exposure; they do not provide identity, authorization, tenant isolation, rate limiting or protection from non-browser clients.
