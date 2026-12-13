# API observability and log redaction

## Request correlation

Every API response receives a server-generated `X-Request-ID` containing an opaque random identifier. Caller-supplied request IDs are ignored so clients cannot forge or inject correlation values.

## Structured access events

The API emits one JSON-formatted access event for completed responses. The event contains only:

- server-generated request ID
- HTTP method
- registered route template (not the raw URL)
- response status code
- elapsed time in milliseconds

## Explicitly excluded from access logs

Never log request or response bodies, query strings, authorization/cookie headers, raw IP addresses, user-agent strings, organization/customer identifiers, uploaded filenames, CSV values, database URLs, Redis URLs, exception text or provider credentials.

Application and infrastructure error logs must follow the same redaction rules. Do not add debug logging of bearer tokens or taxpayer content to troubleshoot requests.

## Operations still required

This code emits structured records to the process logger; it does not provision a log collector, alert rules, retention policy, access controls, immutable audit storage or incident paging. Those must be configured and tested in the chosen hosting environment before production. Log access and retention durations require the privacy/security review.

## Verification

Synthetic tests verify that the response correlation ID is server-generated, the route template is logged, and query/authorization values are absent from access events. These tests do not establish the security of an external log sink.
