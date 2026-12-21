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


## Current branch-head qualification — 2026-12-21

This addendum supersedes earlier implementation-status statements above wherever they
describe work that has since been implemented. Historical run results remain historical
snapshots; the current head and its checks are recorded below.

| Evidence | Result |
| --- | --- |
| Tested feature branch commit | `1107913d0b25cc6cc37dccaba2a4a650f88ccffb` |
| Pull request CI | [50791167888](https://github.com/ACROWN-System/NOVA/actions/runs/50791167888) |
| Python compilation | Passed |
| Full NOVA test suite | **409 tests passed** |
| Live read-only GitHub smoke | Passed |
| Live records inserted into ephemeral SQLite store | 394 |
| Live graph relationships inserted | 210 |
| Live pages per source stream | 2 (deliberately bounded) |
| Live GitHub write operations | **0** |
| Full repository scan | No; the bounded smoke test intentionally stopped after two pages per stream |

### Local retention implementation

The current branch implements optional record expiry and a local maintenance path:

- Records can carry a UTC-normalized `expires_at` timestamp. New compact writes use NKR2;
  the decoder continues to accept NKR1 records.
- Slack imports may opt into a local TTL using `--retention-days` (1–3650). Omitting
  the option leaves retention unset; this does not delete or modify source-platform data.
- An existing record's expiry may be shortened by a repeated import, but never extended.
- Expired records are excluded from direct lookup, latest-source lookup, lexical search,
  vector search and graph expansion.
- Existing SQLite databases receive a retention-index backfill when opened.
- The maintenance command is dry-run by default. Actual deletion requires `--apply`
  and is limited to a bounded batch.
- Purging removes record content and its FTS, relationship, embedding and source-index
  entries. A body-free record-ID tombstone remains to prevent stale replay from
  re-inserting that same record ID.

The new retention tests cover NKR1 compatibility, NKR2 round-trip, retrieval filtering,
monotonic TTL behavior, purge cleanup/replay prevention, Slack TTL/checkpoint binding and
legacy database backfill. All passed in the 409-test run.

### Platform integration status at this head

- **GitHub:** live bounded public-source read-only smoke passed as above. This does not
  constitute a full repository import or production certification.
- **Slack:** a bounded, read-only conversation/thread history adapter, local CLI,
  native capability manifest and Events API signature/event-consumer components exist.
  The adapter has not been run with a separately authorized Slack API token. No user
  Slack messages or DMs were imported into NOVA, and no Events API endpoint has been
  deployed or subscribed. The ChatGPT connector token is not transferable to NOVA.
- **Discord:** a platform-native capability manifest documents OAuth/bot scopes,
  Gateway intents, permissions and the distinction between bot-directed DMs and a
  user's general DM history. There is no live Discord application or connected data
  adapter yet.
- **HSIAN federation, profiles and connector authorization:** local contracts and
  deterministic tests exist. They do not by themselves issue provider permissions,
  authenticate real-world consent or create live platform access.

### Limits that remain

- SQLite storage is not encrypted by this implementation. It should not be treated as
  a durable archive for sensitive conversations until local data protection is designed
  and separately qualified.
- No live Slack or Discord integration has been qualified; no live Slack data has been
  imported in this work.
- No public webhook endpoint, production scheduler, shared service, user-facing NOVA
  UI, automated claim extraction, production-scale ANN index or externally hosted
  embedding service was activated.
- No paid API, paid infrastructure, provider-credit purchase, merge or deployment was
  used for this qualification.

The live GitHub test used an ephemeral GitHub Actions token with read permissions and
an ephemeral database. It does not prove performance or policy correctness for private
workspaces, sensitive DMs, production-scale data or every source adapter.


## X API cost-gated capability catalog — current implementation

The X manifest was added and requalified in [GitHub Actions run 50792014265](https://github.com/ACROWN-System/NOVA/actions/runs/50792014265), on commit `5745ac2f54254213b02557c3429df9d0382623cd`.

- Python compilation passed.
- Full NOVA test discovery: **416 tests passed**.
- The isolated live public-GitHub read-only smoke passed: 394 records and 210 graph relationships, two pages per source stream, zero write operations, complete scan false intentionally.
- Seven new deterministic X manifest tests cover all-capability billing gates, verified-credit and spending-limit gates, separation of DM/post read scopes, user-context-only DMs, app-only public search, confirmation of writes, no default refresh-token scope, and native endpoint mappings.

### X capability and cost boundary

The X catalog is a permission contract only. It has no HTTP transport, API credentials, OAuth callback, developer-app installation or live connector. No X endpoint was called and no X credits were purchased or consumed.

Every X capability requires all three verified entitlements:
- `x:api:billing-approved` — explicit NOVA/project budget approval.
- `x:api:credits-available-verified` — a verified positive X API credit balance.
- `x:api:spend-limit-verified` — a verified spending limit configured in the X Developer Console.

The provider scopes, NOVA capability enablement, exact resource allowlist, acting-entity scopes, authorization expiry and action confirmation remain separate gates. DM operations require OAuth 2.0 user-context `dm.read` or `dm.write`; public post search may use app-only bearer or user context. `offline.access` is not requested by default.

Official documentation reviewed:
- [OAuth 2.0 PKCE, available scopes and token types](https://docs.x.com/fundamentals/authentication/oauth-2-0/authorization-code) — documents `tweet.read`, `users.read`, `dm.read`, `dm.write`, and app-only bearer tokens for public data.
- [Direct Messages endpoint reference](https://docs.x.com/xdks/python/reference/clients/direct-messages) — documents paginated DM event reads, conversation-specific reads, sends and event deletion.
- [Activity API reference](https://docs.x.com/xdks/python/reference/clients/activity) — documents that OAuth 2.0 user-context DM/chat event subscriptions require `dm.read`.
- [Current X API pricing](https://docs.x.com/x-api/getting-started/pricing) — on 2026-12-21 listed post reads at US$0.005/resource, user and DM event reads at US$0.010/resource, and DM creates at US$0.015/request. The same page describes upfront credits, spend limits and endpoint-specific pricing. Rates may change.
- [Recent-post search](https://docs.x.com/x-api/posts/search-posts-recent) — documents recent search with `tweet.read` and `users.read`.

The pricing page also documents an "Owned Reads" rate of US$0.001/resource for eligible reads of the developer app owner's own account, conditional on both the endpoint user ID and developer-app-owner identity matching. NOVA's catalog does not assume this eligibility or a discounted rate.

This is not live X API qualification. The cost gate is intentionally unpopulated by default, so the capability catalog cannot authorize use in the current no-paid-resource budget.


## Windows-first local operational qualification — current branch head

The current PR head is `082972671abd8c6b29e89e2d34c678744a2c5a2d`. Its latest PR qualification is [GitHub Actions run 50796644595](https://github.com/ACROWN-System/NOVA/actions/runs/50796644595).

| Check | Result |
| --- | --- |
| Python compilation and full NOVA unit suite | Passed; **434 tests** |
| Real Windows DPAPI integration | Passed on `windows-latest` |
| Bounded live GitHub read-only smoke | Passed; 394 records, 210 relationships, two pages per stream, zero write operations |
| PR state | Open, draft, unmerged |

### Local command surface

The new unified local command is `python -m NOVA.knowledge_intelligence.cli`. It provides `init`, `status`, `search`, `discover-slack`, `import-slack`, `import-github`, and `maintain`. The default local store is under the current user's home directory, outside the Git checkout.

On Windows, the local CLI, GitHub importer, Slack importer and retention maintenance now select `DPAPIEncryptedKnowledgeStore` automatically. The database is kept in a SQLite in-memory connection while the process is running and saved as an authenticated Windows DPAPI-protected blob on close. The Windows integration job used the real Windows CryptProtectData/CryptUnprotectData APIs, verified a sensitive marker was absent from the stored file, then reopened and read the record under the same runner user profile.

The DPAPI qualification proves this integration on the GitHub Windows runner. The user's own Windows 10 machine has not yet run the command. DPAPI data is tied to the Windows user profile; moving the encrypted file to another Windows account or computer is not a supported migration. The system does not currently provide cross-account recovery. As with other user-scoped local protections, this does not protect an unlocked account from software already running as that user.

On non-Windows hosts, the factory intentionally falls back to ordinary SQLite unless encryption is explicitly requested with a suitable protector. Do not use the non-Windows fallback to persist sensitive private conversations without separately protected storage.

### Slack DM activation path

The repository now has a distinct, metadata-only DM discovery command requiring a Slack user token and `im:read`/`mpim:read`, plus a bounded importer requiring `im:history`/`mpim:history`. User DM import rejects bot-token prefixes. The CLI can prompt for a token without echoing it or storing it in the repository. Slack imports default to a 30-day local TTL; indefinite retention requires an explicit opt-in.

The local operating procedure is documented in `NOVA/knowledge_intelligence/LOCAL-OPERATIONS.md`. This branch does not contain a Slack token and no Slack message history was imported. To qualify a real workspace integration, the user must create/install a workspace Slack app with the required user-token scopes, then run the local discovery and exact-conversation import commands. No DM IDs or source messages are inferred or imported automatically.

### Current limits

- The actual DPAPI integration was verified on a Windows GitHub runner, not yet on the user's own laptop.
- The Slack code path remains awaiting a separately installed user-token app and first real, selected-conversation import.
- Slack polling is deliberately bounded by the current conservative request budget; no background daemon or public webhook is deployed.
- Discord remains a capability catalogue, not a live connector.
- X remains a cost-gated capability catalogue. No X account, API request or paid credits have been activated.
- No deployment, paid infrastructure, paid API, merge, or external write action was performed.


## Final local-command and Windows DPAPI qualification — 2026-12-21

The current PR head `23ea98c3196f9c5c0913709e041f10af5973414d` passed [GitHub Actions run 50797513921](https://github.com/ACROWN-System/NOVA/actions/runs/50797513921).

- Python compilation and full NOVA suite: **438 tests passed**.
- Windows DPAPI integration on `windows-latest`: **2 tests passed** using the real Windows CryptProtectData/CryptUnprotectData APIs. The tests verify a protected database can be reopened, that a sensitive marker does not appear in the stored file, and that the normal local `init`/`status` commands report `windows_dpapi_user`.
- Unified CLI regression: platform command flags for Slack discovery and import are forwarded in order to their dedicated parsers.
- Bounded live public GitHub smoke: **394 records**, **210 relationships**, two pages per stream, **zero write operations**; complete_scan=false intentionally.

The current Windows-first local procedure is documented in `NOVA/knowledge_intelligence/LOCAL-OPERATIONS.md`. The local command defaults to a home-directory data path outside the repository. Windows uses per-user DPAPI-protected database snapshots; the local file is not portable to a different Windows user profile. The Windows Actions runner passed the real DPAPI test, but the user's own Windows 10 machine still needs its first local `init` and `status` run.

The Slack account installation remains user-authorised and intentionally separate from repository CI: no Slack token is stored in this repository, and no live Slack message or DM history has yet been imported. The next operational action is to create/install a Slack workspace app with the user-token scopes in the local operations guide, then run metadata-only DM discovery and select the exact conversation IDs for bounded import. No public webhook or background sync is required for this first local test.


## Slack app-manifest qualification — current branch head

The current PR head `8eb80cd6665740f21ffc5806affa89ea3fec8367` passed [GitHub Actions run 50798159982](https://github.com/ACROWN-System/NOVA/actions/runs/50798159982):

- Python compilation and complete NOVA unit suite: **439 tests passed**.
- Real Windows DPAPI integration: **2 tests passed**, including local console init/status.
- Slack app manifest scope-policy test passed: exactly the four user scopes required for discovery and selected DM history are present; no bot scopes, message-writing scopes, admin scopes, Events API subscriptions or public Request URL are declared.
- Bounded live public GitHub smoke passed: 394 records and 210 relationships; two pages per stream; zero GitHub write operations.

The manifest is `NOVA/knowledge_intelligence/slack-app-manifest.yaml`. It is a reusable app configuration, not a created or installed Slack app. Its four user scopes are `im:read`, `mpim:read`, `im:history`, and `mpim:history`. The user still has to create/install it in the intended Slack workspace and approve these user scopes. The platform-level user token can access DMs the authorising member belongs to; NOVA's own importer then limits local reading to the exact conversation IDs supplied.

No Slack token was created, stored or used. No Slack messages or DMs were imported. PR #184 remains open/draft/unmerged and no deployment or paid service was activated.


## Retention-test clock-independence correction — 2026-12-21

The prior qualification run `50823335910` reported one failure in `test_repeated_ingest_can_shorten_but_never_extend_expiry`. The test's final expiry timestamp (`2026-12-21T13:00:00Z`) was already in the past when the test executed. The store correctly hid the expired record, so the test was measuring wall-clock expiry rather than only the intended monotonic-expiry update rule.

The fixture now uses three fixed future timestamps in 2099, with the same ordering (initial expiry, later attempted extension, earlier attempted shortening). This keeps the record live throughout the test while preserving the assertion that re-ingestion may shorten but never extend its TTL. **No production retention code was changed.**

The corrected PR head `3c0df6cbc990621d4e913ef2e4d8363fa281dd39` passed [GitHub Actions run 50826085616](https://github.com/ACROWN-System/NOVA/actions/runs/50826085616):

- Python compilation: **passed**.
- Complete NOVA unit suite: **439 tests passed**.
- Real Windows DPAPI integration on `windows-latest`: **2 tests passed**.
- Bounded live public GitHub source smoke: **394 records**, **210 relationships**, two pages per stream, **zero remote write operations**. The scan is intentionally bounded and reports `complete_first_page_scan=false`; no complete-repository crawl is claimed.

This correction is test-only and does not change provider permissions, production code, local retention defaults, or external-source behavior. PR #184 remains open, draft and unmerged; no deployment or paid resource was activated.


## Addendum — Representative response rule registry

**Qualified branch head:** `6b35af16bad994873dc48e40592990859dfca99c`  
**Registry implementation:** `f283075acb39c1e9afe99c1b106f3fcad0d8844a`  
**Audit immutability:** `7e84f34f6cca3c3cc1f33e8f21476a8db12ab8bb`  
**Registry tests:** `1e0066e23e84ad45dc299a149b06163ed724c683`  
**Documentation:** `6b35af16bad994873dc48e40592990859dfca99c`

The deterministic representative response selector now has a SQLite-backed
lifecycle registry that reuses the existing knowledge-store connection.

- Registration requires caller-supplied verified authority and approval
  reference sets. The registry does not authenticate the governance resolver.
- Registered rule IDs and payloads cannot be replaced through the registry.
- Revocation and supersession retain the original rule record and append
  corresponding audit events.
- SQLite triggers reject audit-event updates and deletes.
- Overlapping active trigger phrases are reported; conflicting response
  wording remains an escalation, never an implicit winner.
- The registry does not send messages or create new response wording.

**CI evidence**

- Workflow run [50831771297](https://github.com/ACROWN-System/NOVA/actions/runs/50831771297):
  compilation and **460 tests passed**; Windows DPAPI encrypted-store
  integration passed. The live smoke job was skipped for this push event.
- Workflow run [50831758946](https://github.com/ACROWN-System/NOVA/actions/runs/50831758946):
  compilation and tests passed; Windows DPAPI integration passed; bounded
  live read-only GitHub source smoke test passed.
- The live source smoke test performs read-only ingestion; it does not write
  to the remote GitHub source.

**Qualification boundary:** These results qualify the registry implementation
and its current tests, not the governance resolver, HSIAN decision legitimacy,
or production communication authority. PR #184 remains draft/open/unmerged.


## Addendum — Signed HSIAN governance resolver and response-authority boundary

**Qualified implementation commit:** `56903758639abd42aa1acc44fb820ccf363eda8f`  
**Full PR qualification:** [GitHub Actions run 50837518067](https://github.com/ACROWN-System/NOVA/actions/runs/50837518067)

### Implemented

- Added `knowledge_intelligence/governance.py` with signed mandate, approval-decision, revocation, and status-snapshot records.
- Added an Ed25519 verification adapter backed by the optional `cryptography` package. Verification fails closed when the package is unavailable; no fallback signature algorithm is used.
- Trust keys are supplied separately from signed evidence. The resolver rejects duplicate key IDs and duplicate public keys.
- Resolver configuration pins the expected HSIAN entity reference and an explicit governance-root signature threshold (minimum two). Root and response-approver roles must belong to distinct principals in one trust set.
- A root-signed mandate identifies eligible response approvers, scopes, validity, and its own minimum approval quorum. Each response decision must be signed by that quorum of distinct eligible approvers.
- Approval signatures cover a SHA-256 digest of the complete immutable response rule and signed evidence references. The references are provenance pointers; this resolver does not independently retrieve, validate, or certify the evidence content.
- The resolver requires a multi-root-signed status snapshot covering the canonical supplied revocation set. It checks mandate, decision, key, rule, scope, time, and revocation status before the selector can return pre-authored text.
- Registry registration and lifecycle changes now require resolver-verified evidence. Revocation and supersession require a valid multi-root-signed revocation included in the signed status snapshot.
- The selector accepts no caller-supplied authority/approval reference sets. Exact matching, unchanged authored wording, conflict escalation, and no-send behaviour remain in place.

### CI evidence

Run 50837518067 on the qualified implementation commit completed successfully:

- Python compilation passed.
- **484 tests passed** (2 existing platform-specific skips).
- Windows DPAPI encrypted-store integration passed.
- Bounded live read-only GitHub source smoke test passed.

The test suite uses an explicitly test-only signature-verifier double for governance fixtures. The run does not qualify the optional real Ed25519 adapter against a live HSIAN key ceremony or real governance signatures.

### Explicit activation blockers and limitations

- No HSIAN trust-anchor keys, root-key ceremony, real mandates, real approver signatures, or authoritative status-snapshot issuer are configured.
- No actual HSIAN constitutional root threshold or approver body has been asserted by this implementation. The root threshold and expected entity are configuration inputs, not invented governance facts.
- Status snapshots have a maximum five-minute lifetime. The resolver does not persist a monotonic last-seen snapshot sequence or fetch the authoritative status feed. A still-valid older signed snapshot can be replayed until expiry. Production revocation freshness requires an independently operated current-status source and durable anti-rollback state; instantaneous revocation is not claimed.
- Evidence references are signed pointers, not proof that evidence exists or is true.
- The qualification uses test fixtures and a local SQLite store. It does not qualify identity proofing, distributed key provisioning, multi-tenant isolation, a production governance service, or live communication authority.

**Result:** the deterministic governance verification boundary and tests are implemented, but no real HSIAN authority has been activated or established by this code. Until all external trust, entity, quorum, evidence, current-status, and cryptographic-runtime prerequisites are independently configured and qualified, all operational response selection must remain blocked. PR #184 remains open and draft; no merge or production deployment was performed.
