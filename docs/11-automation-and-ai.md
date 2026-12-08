# Future Automation and AI

**Status: deferred; no AI agent in v0.1.**

## Strategy
AI is an assistance layer, never the source of truth. Deterministic reconciliation and approved workflow rules remain authoritative.

## Candidate capabilities
Plain-language discrepancy explanations, unresolved-case summaries, suggested next steps, draft supplier messages and search across records the user is authorized to access.

## Architecture
A future AI gateway must enforce tenant/user authorization, data minimization, tool allowlists, provider abstraction, rate/cost limits, evaluation, monitoring and sensitive-data controls.

## Permission progression
Begin with read-only retrieval and drafting. Any write action requires a separate explicit approval. External actions remain disabled by default.

## Prohibited autonomous actions
No AI-only ITC eligibility decision, GST filing, IMS acceptance/rejection, supplier message sending, payment initiation/hold, source-record modification or permission changes.

## Evaluation
Test factual grounding, hallucinations, tax/legal misstatements, tenant isolation, prompt injection in uploaded documents, data leakage, tool misuse and human override. Label AI output clearly and link it to supporting records.
