# NOVA GitHub Knowledge Source Qualification — 2026-12-21

## Result

**Bounded live read-only qualification passed.** The live test exercised the GitHub source adapter against the public ACROWN-System/NOVA repository. It used GitHub Actions' automatically issued token with read-only repository-content, issues, and pull-request permissions. No personal access token was used.

| Evidence | Observed result |
| --- | --- |
| GitHub Actions run | [50759211991](https://github.com/ACROWN-System/NOVA/actions/runs/50759211991) |
| Tested feature-branch commit | 5aaf64e3c94e683a7a468703e4db6f8c95b1db9d |
| Python compile step | Passed |
| Full NOVA unit-test discovery | 301 tests passed |
| Source repository | ACROWN-System/NOVA (public) |
| Page cap | 2 pages per source stream |
| Knowledge records inserted into ephemeral test store | 394 |
| Knowledge relationships inserted | 210 |
| GitHub write operations | 0 |
| Complete repository scan | No — the deliberate two-page cap stopped the scan before all pages were read |

## What this proves

- The standard-library transport can authenticate with the ephemeral Actions token without placing a long-lived credential in the repository.
- The adapter can make live read-only requests to GitHub and parse actual pagination links, including the observed combination of after and page cursors.
- The code can normalize real repository issues, pull-request summaries and comments into bounded, provenance-bearing records.
- The ingestion boundary can create source relationships while respecting the deliberately configured private NOVA access scope.
- The source connector, persistence and relation path work together on a real public source within the bounded test configuration.

## Limits

This was a qualification smoke test, not a full repository import or production certification.

- The two-page-per-stream cap was intentional; complete_scan was false. The result does not represent all issues, pull requests or comments in the repository.
- The database was in-memory/ephemeral and was not exported as an artifact.
- The source-deletion/tombstone and retention reconciliation path is not implemented.
- The test does not prove production-scale performance, encrypted local storage, correctness of automated claim extraction, long-term checkpoint operation, or Slack/other platform integration.
- The test does not activate a scheduled job, webhook, external embedding service, paid resource, or production system.

## Subsequent workflow hardening

After this qualification, the live smoke check was moved into a dedicated CI job with only the permissions it needs. The ordinary compile/unit-test job retains contents: read only. The dedicated job is restricted to this same-repository feature branch, follows the successful unit-test job, and disables checkout credential persistence. The source adapter itself was unchanged by that workflow separation.

The subsequent head must pass CI again before this qualification is treated as the current branch-head check.


## Latest verification after metadata and relationship hardening

The connector and shared record/store validation were re-qualified in [GitHub Actions run 50759853879](https://github.com/ACROWN-System/NOVA/actions/runs/50759853879), on feature-branch commit f06552f897481a543b4c0e598f6fe23cc9dbe1b3.

- Python compilation passed.
- Full NOVA unit-test discovery: **304 tests passed**.
- The isolated live read-only job passed using the short-lived Actions token.
- Live read result: 394 inserted records and 210 graph relationships.
- GitHub write operations: 0.
- Page limit: two pages per source stream.
- Complete scan: false, by design; no full archive was attempted.

The later commits after this run changed only the README and architecture documentation. No implementation changes followed the tested commit.


## Final qualification for the tested implementation revision

The latest complete CI qualification is [GitHub Actions run 50761496768](https://github.com/ACROWN-System/NOVA/actions/runs/50761496768), on feature-branch commit 4308e419bae2f40b8281775ab089d7779e10f8a5.

- Python compilation passed.
- Full NOVA test discovery: **314 tests passed**.
- The isolated live GitHub read-only smoke test passed.
- Live ingestion: 394 records and 210 knowledge relationships.
- GitHub write operations: zero.
- Page cap: two pages per stream; complete_scan=false intentionally.
- The tested revision includes resumable schema-2 checkpoints, legacy schema-1 checkpoint compatibility, checkpoint size/duplicate-key/cursor validation, indexed source metadata with SQLite backfill, and UTC-normalized record timestamps.

This is a bounded integration qualification, not a full repository import or production certification. The live test used an ephemeral Actions token and ephemeral SQLite store; the user's own local CLI has not been run.


## Federation, connector, and profile contract qualification

The latest implementation revision was qualified in [GitHub Actions run 50775374181](https://github.com/ACROWN-System/NOVA/actions/runs/50775374181), on feature-branch commit `ea88daa0b16ae953019f235a6116a0e4a5f8a456`.

- Python compilation passed.
- Full NOVA test discovery: **336 tests passed**.
- The isolated live public-GitHub read-only smoke job passed.
- Live bounded ingestion: 394 records and 210 graph relationships.
- GitHub write operations: zero.
- The smoke job used two pages per stream and reported complete_scan=false intentionally.
- New deterministic tests cover directed HSIAN entity relationships, entity-specific representation scopes, explicit and time-bounded grants, non-transitive access, connector provider-scope and NOVA-capability separation, exact resource allowlists, expiry/confirmation controls, field-level profile visibility, and external-account link revocation.

This qualification tests the new local policy/data contracts and repeats the prior bounded GitHub read-only smoke test. It does **not** qualify a live Slack, Discord, X, Matrix, Mattermost, Zulip or other platform connector. No Slack conversation data was imported and no external write operation or paid API request was made.


## Combined platform and entity authorization qualification

The final policy-gate implementation was tested in [PR CI run 50775922525](https://github.com/ACROWN-System/NOVA/actions/runs/50775922525), on feature-branch commit `02891c3c94a1f0dc5b55727428d0bfa4aae080b1`.

- Python compilation passed.
- Full NOVA test discovery: **341 tests passed**.
- The isolated live public-GitHub read-only smoke job passed.
- Live bounded ingestion: 394 records and 210 graph relationships.
- GitHub write operations: zero.
- The smoke job used two pages per stream and reported complete_scan=false intentionally.
- Five additional gate tests verify that an operation requires both the platform connector authorization and the active entity's own scopes, including exact resource allowlists and separate destructive-action confirmation.

This verifies the deterministic policy gate and the existing bounded GitHub source check. It does not qualify live Slack, Discord, X or other non-GitHub connector implementations, because those adapters are not yet implemented. The run used ephemeral Actions credentials and storage. No Slack messages were imported or published and no paid platform API was called.


## Slack adapter and rate-tier guard implementation (unqualified live connector)

The Slack history/thread adapter now uses documented HTTP GET methods, exact conversation/thread allowlists, required per-conversation history scopes, bounded time windows, bounded message excerpts/hashes, idempotent cursors and revision/parent relations. It has an explicit local CLI and uses an external token supplied by the operator through an environment variable; it cannot read the ChatGPT connector token.

The restricted-tier default is one request per invocation, 15 objects per page and a checkpoint-persisted 60-second interval across invocations. A separate explicit `--verified-tier3` assertion is required before larger pages (up to 999) or zero interval are permitted. Legacy schema-1 Slack checkpoints remain readable; schema-2 checkpoints preserve the last request timestamp.

The adapter has not yet been run against the user's Slack API token. It is therefore implementation-only and is **not live-qualified**. No Slack message data has been imported into NOVA by this adapter.


## Slack reader and rate-tier guard qualification

The Slack adapter, bounded CLI, GET transport, checkpoint cooldown and explicit Tier 3 controls were tested in PR CI run [50781381215](https://github.com/ACROWN-System/NOVA/actions/runs/50781381215), on implementation commit `70edf54f4eb3c1f60df2e32f9bb528f891f4c748`.

- Python compilation passed.
- Full NOVA test discovery: **371 tests passed**.
- The isolated bounded public GitHub read-only smoke test passed: 394 records and 210 relationships; zero GitHub writes; two pages per stream; complete_scan=false by design.
- New offline tests cover the Slack GET transport, fixed API host, token header handling, exact public/private/IM/MPIM scope mapping, bounded message excerpts/hashes, thread linking, cursor resume, stale cursor restart, 429 handling, private-by-default records, persistent cooldown across invocations, and the restricted-vs-verified-Tier-3 configuration.
- The live Slack adapter was **not** run against a user token. No Slack messages were imported into NOVA. The ChatGPT Slack connector token cannot be exported to this repository.

This qualification verifies deterministic behavior using mock Slack responses plus the existing live GitHub smoke job. It is not live Slack API qualification, and it does not qualify an Events API endpoint or a production webhook deployment.
