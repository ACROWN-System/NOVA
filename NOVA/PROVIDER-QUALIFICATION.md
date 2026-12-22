# NOVA Provider Qualification

This diagnostic evaluates configured provider credentials with one bounded, non-sensitive request per eligible endpoint. It reports presence, authentication/response status, latency and allowlisted rate-limit headers only. It never prints credential values, response text, raw error bodies or unapproved headers. It does not modify provider lifecycle, persisted down markers, billing settings or live routing. When the LLM heartbeat's state-persistence mode is enabled, it stores a sanitised snapshot of credential-health metadata separately from provider-routing targets. The snapshot contains status observations only, never credential values; its exact storage path and publication route are omitted from this public document. A passing request is a timestamped observation, not proof of free-tier eligibility, remaining quota, commercial rights or production suitability.

Mistral is probed only for diagnostic health under the current project decision; its production lifecycle remains DEFERRED and it is never used by normal routing. Cerebras is presence-only while the current offer is deferred by the no-payment-method policy; the diagnostic makes no Cerebras inference call. Repository automation credentials are not probed here and are not counted as inference capacity. Workflow-issued automation identity and the separately approved development integration are distinct paths. A manual API 403 from one path is insufficient to claim that another integration is broken. GitHub Models inference was retired on 2026-07-30.

## Heartbeat persistence

The scheduled six-hour LLM heartbeat executes this diagnostic after its regular AI/reasoning tasks and before publishing operational state. It probes the configured primary LLM providers, keeps deferred providers diagnostic-only, and checks other integrations only when their required credential and account context are present. Cerebras is recorded as presence-only/deferred and is not called. The result contains no secret values, raw response bodies or generated response text.

Sanitized snapshots contain readiness and health metadata only. They are published through the designated operational-state mechanism and are separate from provider-routing decisions; they cannot activate providers or clear persistent down markers. Exact state locations and publication paths are not disclosed here.

The GPU heartbeat independently records candidate credential presence and uses provider-specific read-only authentication endpoints when configured. Token validity, model inference health, and actual GPU compute/quota remain independent states.

## Cloudflare provider requalification

The Cloudflare integration requires an authorised credential and matching account context before any relevant diagnostic, manual smoke test, or qualification workflow can use it. The exact credential identifiers, account mapping, and configuration location are intentionally omitted from this public document. Historical model-response evidence does not by itself establish the validity or quota of the currently configured account context. A successful credential verification and bounded Workers AI response from the manual smoke workflow are required before requalification. This report itself does not receive the Cloudflare secret and deliberately makes no duplicate inference request.
