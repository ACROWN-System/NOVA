# NOVA credential readiness

This public readiness summary distinguishes whether required configuration is present from whether a provider or resource has been independently verified.

## States

- REQUIRED_NOT_CONFIGURED: the expected configuration was absent in that diagnostic run.
- CONFIGURED_NOT_VERIFIED: required configuration was present; authentication, API behavior, licensing, and quota have not been inferred.
- CANDIDATE_NOT_ACTIVATED: lifecycle status is independent of configuration presence. A configured GPU candidate remains inactive until its adapter, account eligibility, and workload path are verified.

The validation workflow reports presence states for selected LLM and GPU integrations. It does not print credential values or call providers. A push affecting readiness logic may generate a current report; the report is also manually dispatchable.

## Account-specific configuration and disclosure boundary

Some integrations require a credential together with matching account or project context. Exact account identifiers, credential names, storage locations, permission lists, cross-project mappings, deployment resource names, and workflow-specific configuration are operational details and are deliberately omitted from this public summary.

Authorised operators must verify that each integration has the minimum required permissions and that its bounded authentication or API smoke test succeeds before marking it requalified. Historical evidence from a different account or configuration does not establish the current configuration's validity or quota.

Cross-project credential reuse is not described here. Where multiple projects require access to the same provider, their credentials and permissions should be separately assessed and narrowly scoped; any deliberate reuse requires an explicit risk decision by the authorised operators.

## Known separations

- An LLM inference credential and a GPU allocation credential are not interchangeable. Inference and GPU workload/market APIs are separate operational paths, even where a supplier account issues related credentials.
- Diagnostic coverage is provider-specific. A provider's presence or diagnostic check does not automatically place it in normal routing or qualify every API operation.
- No GPU candidate is activated merely because a credential is configured.
- Credential presence does not establish $0 eligibility, no-card access, commercial rights, free-tier persistence, or available GPU time. Those require separate evidence and runtime checks.
- Different projects maintain separate configuration and access boundaries. A readiness report for one project cannot see or infer another project's credential values or status.

## Live diagnostic behavior

The LLM heartbeat runs on its configured schedule and selected source changes. Its diagnostic checks are bounded and provider-specific; deferred providers are not automatically restored to normal routing. Additional provider-specific response-contract checks are performed separately where required.

The GPU heartbeat uses allowlisted, read-only authentication endpoints when configured. It does not create GPU jobs or infer available credits or GPU capacity from undocumented fields. A successful credential check is not evidence of zero-cost eligibility or available compute.

This public document intentionally describes readiness states and control principles, not the storage or operational configuration of sensitive credentials.
