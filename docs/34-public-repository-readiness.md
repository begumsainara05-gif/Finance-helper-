# Public Repository Readiness Review

- Review date: 2026-12-10
- Reviewed snapshot: PR #17 head `194e1458814f64c0c7e27c651241d94c8fcfca8d`, plus the CI-efficiency proposal in PR #18
- Status: **pre-publication review only; this document does not change repository visibility or authorize publication**

## 1. Current product boundary

Finance Helper is still a development prototype. The current reconciliation API is stateless, development-mode-only and intended for synthetic fixtures. Production authentication, account recovery, persistent database integration, route-level tenant authorization, secure file storage, CA-reviewed tax rules, backups and operational incident controls are not complete.

The identity, membership, PostgreSQL RLS, role and pooler work in the open PR stack is engineering groundwork and synthetic proof-of-concept coverage. It is not production authorization or permission to process real taxpayer data.

## 2. Tracked-file and sample review

At the reviewed PR #17 snapshot:
- The tracked file tree contained 122 paths; no tracked `.env`, private-key, PEM, credential-named or customer-data directory/file was found by filename screening.
- The repository `.gitignore` excludes `.env` and `.env.*`, with an explicit exception for `.env.example`. This protects future untracked local files only; it does not remove a file already committed.
- Targeted GitHub code searches on the default branch returned no matches for `BEGIN PRIVATE KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `sk_live_` or `password=`.

**These initial checks were narrow, but the full-history gate has now passed.** GitHub code search covered only the default branch. The Gitleaks job in PR #18 checked out full history and scanned all fetched refs; it passed with no findings on PR #18 head `c26e26d3a5747819c9cb31d1b13ea63fbc703404` in Actions run `48393711186` (run #680). This result applies to the refs fetched at that run; rerun the scan if any branch or tag changes before publication.

The two committed CSV samples are fabricated fixtures. Their GSTIN-like values fail the GSTIN checksum calculation and are not valid taxpayer identifiers. Keep them synthetic; never replace them with real customer records.

## 3. Repository exposure and licensing

- Making the repository public exposes the code, documentation, visible branches, commit history, pull requests and their discussions to the public.
- The open PR stack contains experimental authentication and PostgreSQL security work. Those files are explicitly marked as POC/synthetic-only, but their descriptions and limitations should remain accurate.
- No `LICENSE` file was present in the reviewed tracked tree. Public visibility does **not** automatically grant an open-source license. Decide whether to add a license before inviting reuse; do not add one without an explicit owner decision.
- No credentials, paid provider account, production database or real taxpayer records are intentionally part of this prototype.

## 4. Required checks before changing visibility

1. Run a full-history secret scanner against all reachable branches and tags, not just the default branch. If a credential is found, revoke/rotate it first; deleting the visible line alone is insufficient.
2. Review every open/draft PR, branch, tag, commit, issue and discussion for anything not intended for public view.
3. Confirm all committed samples and screenshots are synthetic and contain no personal or taxpayer information.
4. Decide whether to add an explicit license or keep the repository visible without granting broader reuse rights.
5. Re-check the README, Codespaces instructions, external links and repository metadata after the final visibility decision.
6. Keep the product marked as a development prototype and do not claim production readiness.

## 5. Current recommendation

The reviewed working tree appears intentionally prototype-oriented. The full-history secret scan passed for the fetched refs at the stated commit. The repository currently has 16 open draft PRs (#2–#13, #15–#18), plus the branch left behind by closed PR #14; their code and discussions will become publicly visible. Before changing visibility, finish reviewing those discussions and issues, decide the license question, and rerun the history scan if any refs change.

This review is not a penetration test, compliance assessment, provider integration test or production security certification.
