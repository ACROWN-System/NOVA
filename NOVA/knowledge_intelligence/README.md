# NOVA Knowledge Intelligence Core

This package is the source-independent implementation of the Global Knowledge Intelligence Architecture in the parent NOVA directory.

## Components

- records.py — compact, provenance-bearing KnowledgeRecord and scope-based AccessContext.
- compact.py — versioned NKR2 compact JSON envelope with NKR1 read compatibility.
- store.py — SQLite records, relations, optional FTS5, stored vectors, hybrid retrieval, and bounded graph expansion.
- ingest.py — source-neutral adapter contract and idempotent ingestion with checkpoint reporting.
- github_source.py — read-only, incremental GitHub adapter for issues/PR summaries, issue comments, and inline PR review comments.
- slack_source.py — read-only, resource-scoped Slack conversation and selected-thread adapter with bounded time windows.
- slack_events.py — Slack Events API raw-body signature verifier and allowlisted message lifecycle event normalizer/consumer.
- slack_capabilities.py — documented Slack API scopes, capability catalog, native feature mappings, and write confirmation defaults.
- discord_capabilities.py — Discord OAuth scopes, Gateway intents, channel permission bits, voice/interactions and bot-DM capability contracts.
- x_capabilities.py — X OAuth scopes, post/DM/Activity API capabilities and mandatory billing/verified-credit gates.
- ingest_slack.py — explicit local CLI for Slack imports; optional `--retention-days` applies a local TTL.
- maintenance.py — dry-run-first local expiry cleanup; deletion requires explicit `--apply`.
- providers.py — model-neutral interface for future embedding providers; it makes no network calls.
- federation.py — entity representations, directed relationships, explicit access grants, and entity-specific access contexts.
- connectors.py — platform capability manifests, exact resource allowlists, provider-scope checks, NOVA operation gates, expiry, and confirmation controls.
- profiles.py — optional human/entity profiles with per-field visibility and verified external-account link records.\n- representative.py — exact-match selection of pre-authored response rules with explicit scope, time, authority-reference, and approval-reference gates.

## Read-only GitHub ingestion

The connector is deliberately opt-in. It does not run automatically and never writes to GitHub.

    from NOVA.knowledge_intelligence import (
        AccessContext,
        GitHubSourceAdapter,
        SQLiteKnowledgeStore,
        UrllibGitHubTransport,
        ingest_from_adapter,
    )

    # For a public repository, an unauthenticated GET is supported.
    # For a private repository, set GITHUB_TOKEN or GH_TOKEN in the
    # process environment and call from_environment() explicitly.
    transport = UrllibGitHubTransport.from_environment()
    adapter = GitHubSourceAdapter(
        "ACROWN-System/NOVA",
        transport=transport,
        # Default: owner-private. This is intentionally not public access.
        required_scopes=("owner:private",),
    )

    with SQLiteKnowledgeStore("nova-knowledge.sqlite3") as store:
        access = AccessContext(frozenset({"owner:private"}))
        result = ingest_from_adapter(adapter, store, checkpoint=None)

        # Persist this checkpoint only when the scan completed.
        if result.complete_scan:
            next_checkpoint = result.checkpoint_after

A checkpoint is a JSON string with independent high-water marks for:
- repository issues (including pull-request summaries);
- issue discussion comments;
- inline pull-request review comments.

When both the source record and its comments are present in the local store, ingestion creates a provenance-bearing discussed_in relationship from each comment to its issue or pull request. Searches from the parent record can navigate to its contributions as has_contribution. Incremental comment-only batches can link to the latest already-ingested parent revision.

The adapter follows GitHub's Link pagination headers, requests pages serially, and accepts the endpoint-supported page, after/before, and since cursor forms. It validates the host, repository endpoint shape, sequential page advancement or cursor advancement, and unchanged non-cursor filters. GitHub sometimes returns a numeric repository URL in Link headers; the adapter rebuilds that request against the configured owner/repository path instead of trusting the returned path. It applies a five-minute overlap to reduce timestamp-boundary misses and stops rather than retrying automatically on rate-limit or permission errors. The default page cap is 20 pages per stream. If any stream is truncated by that cap, complete_scan is false and the caller must not advance its saved checkpoint. The connector does not install webhooks or schedule polling.

A private-repository fine-grained token should be read-only and limited to the repository. GitHub documents Issues: read for issue listing, and Issues: read or Pull requests: read for issue comments; inline review comments require Pull requests: read. Public repositories can be read without a token. Do not place token values in source files, logs, issue text, or the database. The environment helper is opt-in; the constructor never searches the environment automatically.

The connector stores a bounded body excerpt, byte/character counts, a SHA-256 digest of the full source body, author attribution, source revision, timestamps, and a validated source URL. It does not copy an unlimited transcript into NOVA. By default, bodies up to 5,000 UTF-8 bytes are retained; larger bodies retain a 1,200-byte excerpt plus digest and source reference. The complete source remains on GitHub.

**Not included yet:** GitHub commits and changed files, review-submission decisions (approved/changes requested), release and workflow artifacts, discussions, Slack, Discord, email, or other services. The connector is a read-only source adapter, not an autonomous community participant or response/publishing tool.

## Minimal local record use

    from NOVA.knowledge_intelligence import (
        AccessContext,
        KnowledgeRecord,
        SQLiteKnowledgeStore,
        encode_compact,
        ingest_records,
    )

    record = KnowledgeRecord(
        record_id="example:discovery:001",
        kind="discovery",
        status="hypothesis",
        source_platform="github",
        source_id="issue:42",
        source_uri="https://github.com/example/project/issues/42",
        source_revision="comment:123",
        ingested_at="2026-12-21T10:00:00+05:30",
        observed_at="2026-12-21T09:45:00+05:30",
        actor_ref="participant:internal-042",
        domains=("distributed-systems",),
        projects=("project-y",),
        concepts=("idempotency", "retry-control"),
        required_scopes=("owner:private",),
        payload={"mechanism": "persisted idempotency key prevents duplicate execution"},
        evidence_refs=("https://github.com/example/project/issues/42#issuecomment-123",),
    )

    with SQLiteKnowledgeStore("nova-knowledge.sqlite3") as store:
        ingest_records([record], store)
        access = AccessContext(frozenset({"owner:private"}))
        results = store.search("prevent duplicate execution", access)
        compact = encode_compact(record)

The sample uses a local persistent database path; the library does not create a shared service, encrypt the database, or obtain platform authorization. Use SQLiteKnowledgeStore() for an in-memory store.

## Important limits

- No provider/API call or embedding generation occurs in the core, except when a caller explicitly invokes the GitHub read-only adapter.
- add_embedding() accepts vectors supplied by an independently authorized provider or test fixture.
- The local vector path scans stored vectors linearly.
- Records are private by default; pass explicit scopes to access them.
- Record payloads are recursively immutable after construction; serialization returns independent ordinary JSON copies.
- Repeat ingestion of the same source revision is idempotent; the local ingestion timestamp is not part of the source-content fingerprint.
- Original sources remain authoritative; do not replace them with compact records.
- NKR1 is a compact data protocol, not a learned Neuralese language or a model hidden-state channel.

## Local command-line runner

A standard-library command is included for a deliberate local import:

    python -m NOVA.knowledge_intelligence.ingest_github --repository ACROWN-System/NOVA --database ./nova-knowledge.sqlite3 --checkpoint ./nova-github-checkpoint.json

On Windows PowerShell, run from the repository root:

    python -m NOVA.knowledge_intelligence.ingest_github --repository ACROWN-System/NOVA --database .\nova-knowledge.sqlite3 --checkpoint .\nova-github-checkpoint.json

When the command reports complete_scan=false (exit status 2), run the same command again. It resumes from the saved page cursor without rereading the entire stream from page one. A zero exit status indicates all three streams completed their current scan.

The command:
- opens or creates a local SQLite database;
- reads only the configured repository;
- reads GITHUB_TOKEN or GH_TOKEN only through the explicit environment helper;
- uses a separately saved per-stream checkpoint;
- atomically saves the current safe checkpoint after each successful batch; checkpoint files are capped at 32 KiB and are validated for duplicate keys, unknown fields, and unsafe cursor values;
- when a stream hits its page cap, saves a safe continuation cursor but keeps that stream's old timestamp watermark;
- leaves the previous checkpoint unchanged when a transport or parsing failure prevents a safe continuation;
- prints counts and scan status, never source bodies or token values.

For a public repository no token is required. For a private repository, configure a fine-grained read-only token in the process environment and remove it after use. Do not paste a token into a chat, issue, source file, shell history, or log. Keep the local SQLite file and checkpoint in a private location. The SQLite file is not encrypted by this package.

The adapter does not yet propagate source deletions or retention events into the local store. Do not use it as a durable archive for sensitive content until a deletion/retention policy is implemented and tested.

## Live qualification evidence

The PR CI includes a bounded, branch-specific read-only smoke test against the public NOVA repository. It runs only after the full deterministic test job succeeds, uses an ephemeral Actions token with read-only permissions, and uses temporary runner storage. It does not persist or upload the local database or source records.

See [the recorded qualification evidence](QUALIFICATION-2026-12-21.md): the latest full PR CI implementation check (commit 70edf54f4eb3c1f60df2e32f9bb528f891f4c748) passed 371 tests. The same run's bounded GitHub smoke check ingested 394 records and 210 relationships with zero GitHub write operations. The scan was deliberately partial (complete_scan=false), so it is not evidence of a full repository import. The Slack adapter was tested with mock responses only; no live Slack API request was made.


## HSIAN federation and multi-platform integration

See [the federation and platform integration contract](../FEDERATION-AND-PLATFORM-INTEGRATION.md).

The design distinguishes the human principal, the HSIAN/entity represented, the institutional role, and the connected platform account/workspace. A single principal may hold multiple representations, but each request selects one acting entity and does not silently combine the scopes of other representations.

Relationships support collective assimilation, but do not by themselves grant access. An active relationship can carry an explicit directional grant naming the scopes and validity period. A grant may explicitly permit bounded delegation through further entities; every hop must narrow scope, decrease remaining delegation depth, fit within parent validity, and be issued by an authorised principal representing the intermediary. Relationship edges do not create implicit or recursive access. Use named shared-collective scopes for deliberately contributed knowledge; do not copy private source content or links into broader scopes without an explicit disclosure decision.

Use `authorize_connector_operation()` as the combined action gate: the operation must pass both the external connector authorization and the acting entity's AccessContext. Connector authorization is deliberately layered:
1. platform/provider scopes actually granted by the external service;
2. NOVA capabilities enabled for the integration;
3. exact resource identifiers the integration may access;
4. entity-level scopes on records and derived knowledge; and
5. separate confirmation for destructive or high-impact actions.

A platform manifest can expose normalized capabilities and preserve native feature mappings. It is valid for platforms to support different capabilities. The manifest registry does not claim that a live adapter or provider permission exists; each adapter must document, request and qualify its own exact scopes.

The current federation and connector objects are policy contracts; grant persistence, issuer authentication, token storage and production tenant isolation are still absent. The read-only Slack adapter and local CLI are now implemented, but have not been run with a separate Slack API token and do not import from the ChatGPT Slack connector session. Discord, X, Matrix, Mattermost and Zulip adapters remain unimplemented.


### Combined action authorization

A connector action must pass both platform permission and HSIAN/entity authority. Example:

    from NOVA.knowledge_intelligence import (
        AccessContext,
        authorize_connector_operation,
    )

    authorize_connector_operation(
        manifest,
        connector_authorization,
        "messages.publish",
        "slack:channel:C123",
        acting_entity_access,
        ("entity:emperor-hsian:messages:publish",),
    )

The manifest and authorization must be constructed from verified provider scopes, NOVA enablement, and exact resource grants. The entity context must come from the selected active entity representation and applicable explicit federation grants. Do not create either object from untrusted message content.


## Latest combined authorization qualification

The combined `authorize_connector_operation()` implementation at commit `02891c3c94a1f0dc5b55727428d0bfa4aae080b1` passed **341 tests** and the isolated bounded GitHub source smoke test in [PR CI run 50775922525](https://github.com/ACROWN-System/NOVA/actions/runs/50775922525). The live check reported 394 inserted records, 210 relationships, zero GitHub write operations, a two-page-per-stream cap, and complete_scan=false by design. Non-GitHub live adapters are not yet implemented or qualified.


## Slack source adapter

The adapter is an explicit, read-only source connector, not a general workspace export. It requires exact conversation references, a bounded time window, and provider scopes. It supports public channels, private channels, direct messages, group DMs and individually selected threads. Private source records remain `owner:private` by default.

The Slack CLI uses a separate token supplied through `SLACK_TOKEN`; it does not access or export the ChatGPT Slack connector credential. Its safe default is 15 messages per page, one request per invocation, and a persisted 60-second minimum interval across invocations. The timestamp is checkpointed before each request and saved even when the API call fails, preventing rapid retry loops. Only after verifying that the app is an internal app, Marketplace-approved, or otherwise entitled to Tier 3 should the operator set `--verified-tier3`; that flag permits page sizes up to 999 and a zero interval. The connector still defaults to one request per invocation unless `--max-requests` is deliberately increased. See [the federation and platform integration specification](../FEDERATION-AND-PLATFORM-INTEGRATION.md) for scope, cursor, retention and rate-limit constraints.


### Slack rate-tier configuration

Slack's current documentation applies the reduced Tier 1 rate (one request per minute; maximum 15 objects) to certain unlisted apps and new installations created after the 2025-05-29 change. Internal apps, Marketplace-approved apps, and qualifying older installations retain Tier 3. The local adapter intentionally defaults to the restricted tier because it cannot infer the app's distribution status from the token.

- Restricted default: `--max-requests 1 --page-size 15 --minimum-request-interval-seconds 60`.
- Verified Tier 3 only: `--verified-tier3 --page-size 999 --minimum-request-interval-seconds 0`; increase `--max-requests` only after checking the relevant method limit and operational budget.

The cooldown timestamp is persisted in schema-2 Slack checkpoints. A legacy schema-1 checkpoint remains readable once, then new checkpoints carry `last_request_at`. When the cooldown has not elapsed, the adapter blocks before making a network request. A 429 or transport failure still leaves a rate-limit timestamp for the CLI to save.


## Authenticated Slack Events API boundary

`SlackEventReceiver` verifies `X-Slack-Request-Timestamp` and `X-Slack-Signature` over the original raw body using HMAC-SHA256, rejects requests outside a five-minute replay window, applies a bounded body size, and enforces exact team and conversation allowlists. It recognizes URL verification challenges, new messages, message edits and message deletions. A deletion delivery intentionally has no prior message body.

The receiver is not an HTTP server and has not been deployed as a Slack Request URL. `SlackEventConsumer` now combines it with the configured `SlackSourceAdapter` and local SQLite store: new/edited messages reuse the history adapter's canonical record/revision mapping; deletion events atomically deduplicate their event ID, purge all indexed revisions/relations/embeddings for that exact message, and persist a body-free source tombstone that blocks stale history re-import. Non-delete event receipts are stored after the record and relations are applied, making retries idempotent. A future HTTP service must acknowledge only after `consumer.handle()` returns successfully. The service still needs durable hosting, signing-secret management and monitored delivery/retry handling.

To instantiate it in a service, obtain the app's signing secret in the service's secret manager and pass only the allowlisted team/conversations. Never place the signing secret in chat, source code, event payloads, logs or GitHub Actions output.

Official reference: [Verifying requests from Slack](https://docs.slack.dev/authentication/verifying-requests-from-slack/).


## Synthetic memory-integrity qualification

See [MEMORY-INTEGRITY-QUALIFICATION.md](MEMORY-INTEGRITY-QUALIFICATION.md). The offline rule-based suite repeats five synthetic scenarios three times: untrusted tool-output provenance, assistant-vs-user attribution, cross-principal ACL isolation including graph expansion, exact-source deletion and non-resurrection while unrelated facts survive, and third-party subject attribution. It uses no real user messages and no LLM judge.

These tests qualify data-layer invariants only. They do not prove agent-level resistance to poisoned prompts or that generated answers preserve attribution. A separate black-box agent/memory harness is required after the live memory write/read pipeline exists.


## Slack native capability catalog

Use `build_slack_manifest()` to obtain the documented Slack Web API capability catalog. It separates channel/private channel/DM/group-DM history; messages and threads; files; canvases; Lists; reactions; user profiles and email; and supported write operations. Native mappings preserve Slack-specific features rather than flattening them.

The manifest is a capability reference, **not proof that a particular integration has a scope**. Build `ConnectorAuthorization` only from the actual installation's current provider grants, NOVA-enabled operations, exact resource allowlist and selected HSIAN entity scopes. The ChatGPT Slack connector's scope snapshot does not transfer to a different Slack app or to the NOVA CLI token.

The connector model now supports:
- `provider_token_types`, so operations requiring a user token cannot run under a bot token (self-profile update is user-token-only);
- `required_entitlements` and `verified_entitlements`, so plan-dependent features such as Slack Lists are denied until the workspace entitlement is verified;
- confirmation for message writes, file changes, canvas/list changes, profile edits, invitations and destructive operations.

Current capability notes:
- Slack Lists APIs are only available on paid workspaces; the catalog requires the verified entitlement `slack:workspace:lists`.
- File upload uses the current external upload flow under `files:write`; the deprecated `files.upload` method is not advertised.
- Legacy `reminders.add` is deprecated/non-functional and deliberately omitted.
- The profile capability is self-profile only and requires a user token. Workspace-wide custom profile field definitions remain an administrator operation and are not included.
- The current Slack API reader/Event consumer still only handles messages and message lifecycle. File content, canvases, Lists, profile read/write and other features are catalogued but do not yet have NOVA REST adapters.


## Discord capability manifest

Use `build_discord_manifest()` to obtain the Discord-native capability catalog. It distinguishes server messages and threads, member/presence data, interactions, voice state/connect/speak, scheduled events, reactions, and messages sent directly to the installed bot.

The manifest models Gateway intents and Discord channel/server permission bits separately from OAuth scopes. `ConnectorAuthorization.verified_requirements` must be populated from the actual application configuration and resource permissions; bot installation alone is not proof that it can read message content. The private-message capability is deliberately named `bot_dm.receive`: this means messages sent to the bot, not a user's complete private DM history.

The manifest is a policy catalog, not a live connector. No Discord app has been created or installed, no Gateway connection has been opened, and no user/server data has been imported.


## Temporary local retention

Records may carry an optional UTC `expires_at` timestamp. Slack imports can set it with
`--retention-days N` (1–3650); omitting the flag means no automatic expiry. This policy
applies only to NOVA's local SQLite copy and does not alter source-platform history.
Re-importing can shorten an existing TTL but can never extend it.

Expired records are excluded from direct, lexical, vector and relation-expanded retrieval.
Run `python -m NOVA.knowledge_intelligence.maintenance --database PATH` to preview expired
records. Add `--apply` to purge a bounded batch (default 500, maximum 10000). Purging removes
the body, full-text index entry, relationships, embeddings and source index row, while keeping
only a body-free record-ID tombstone to prevent stale replay. New compact encodings use NKR2;
NKR1 records remain readable.


## X API capability catalog (disabled by default)

`x_capabilities.py` is a permission catalog only; NOVA does not create an X developer
app, connect an account, call an endpoint or purchase API credits. Every catalogued
operation requires both verified entitlements:

- `x:api:billing-approved` — an explicit, separately recorded NOVA/project budget approval.
- `x:api:credits-available-verified` — an independently verified positive X API credit balance.
- `x:api:spend-limit-verified` — an independently verified X Developer Console spending limit.

The ordinary provider-scope, NOVA capability, exact resource, authorization-expiry and
acting-entity gates still apply. Writes and destructive actions require per-action
confirmation. Direct-message reads and writes require user-context OAuth scopes
(`dm.read` / `dm.write`); an app-only bearer token cannot satisfy the DM capability.
Public recent-post search can use an app-only bearer token or a user token. No
`offline.access` scope is included by default.

X documents OAuth 2.0 Authorization Code with PKCE for user context and app-only bearer
tokens for public data. The X API is credit-funded pay-per-use. Its published rates on
2026-12-21 list post reads at US$0.005/resource, user reads and DM event reads at
US$0.010/resource, and DM creation at US$0.015/request. Rates may change; consult the
live official price page before any approved usage. Eligible "Owned Reads" can have a
different price only when the endpoint's documented user-ID and developer-app-owner
conditions are both met; NOVA must not assume that discount.

The catalog does not activate paid usage, imply that credit is available, or grant
access to all DMs. It is an implementation contract awaiting separately authorized
credentials and budget approval.


### Official X references reviewed

- [OAuth 2.0 Authorization Code Flow with PKCE and scope mapping](https://docs.x.com/fundamentals/authentication/oauth-2-0/authorization-code)
- [Direct Messages endpoints](https://docs.x.com/xdks/python/reference/clients/direct-messages)
- [Activity API subscriptions](https://docs.x.com/xdks/python/reference/clients/activity)
- [Pay-per-use pricing and credit rules](https://docs.x.com/x-api/getting-started/pricing)
- [Recent-post search endpoint](https://docs.x.com/x-api/posts/search-posts-recent)


## Local operations

See [LOCAL-OPERATIONS.md](LOCAL-OPERATIONS.md) for the Windows-first setup, DM discovery,
the explicit Slack import procedure, search, and local retention maintenance.

On Windows the local console and source-import commands use an authenticated Windows DPAPI
snapshot by default. The encrypted database is tied to the current Windows user profile.


## Deterministic representative response selection

`representative.py` performs bounded exact-match selection of pre-authored
responses. A candidate rule is eligible only when the caller has its required
scopes, its time window is active, and `HSIANGovernanceResolver` verifies the
signed governance evidence supplied for that exact rule.

The selector deliberately does not accept caller-supplied sets of "authorised"
authority and approval references. It requires a configured resolver that
verifies:

- a collective authority mandate signed by the explicitly configured
  minimum number of distinct pinned governance-root principals (never fewer
  than two);
- an explicit `response_rule:approve` mandate scope, named eligible approvers,
  and a minimum quorum of at least two;
- distinct eligible approver signatures on the approval decision;
- a SHA-256 digest binding the decision to the exact immutable rule content;
- validity windows, currently trusted signing keys, and root-signed revocations.

The selected response is returned unchanged with rule, authority, approval, and
evidence provenance. No match, missing or invalid evidence, expired authority,
revoked decision, insufficient quorum, missing data scope, or conflicting
response text results in escalation. The selector itself does not write or send
messages, generate new answers, infer policy, or present NOVA as an independent
speaker.

### Governed automatic response dispatch

`response_dispatch.py` adds a separate dispatch-eligibility gate. It does not
send a message. It only returns `auto_send_eligible` when the exact response
has passed the selector and every dispatch boundary is satisfied:

- the signed response rule declares a low-risk class: `routine` or
  `bounded_information`;
- the rule is bound to one exact Imperial or HSIAN organ, represented entity,
  audience domain (`public`, `council`, or `imperial`), platform, exact
  destination resource, operation, and connector capability;
- the rule's required scopes include the exact
  `organ:{organ_ref}:{audience}:{operation}` scope, and the root-signed
  authority mandate includes every required rule scope;
- current connector-provider permissions, NOVA-enabled capabilities, exact
  resource allowlists, and the acting entity's access scopes all pass.

A previously signed low-risk rule is a standing authorisation for repeated
matching messages. It does not require a separate human confirmation for every
message. The connector's confirmation gate is satisfied only after this exact
rule and all platform/entity permissions have passed. This is not a blanket
permission to publish, and it does not authorise deletes, edits, unrelated
posts, or other capabilities.

Rules marked `review_required`, `sensitive`, or `high_impact` return a
draft for an authorised review path, never automatic dispatch. Unmatched,
conflicting, unbound, expired, revoked, or out-of-scope messages escalate.
A bounded-information rule requires signed evidence references.

The rule defaults are deliberately non-dispatchable. Existing stored payloads
without the new metadata are read as `review_required`; their earlier approval
digests do not authorise the new execution metadata. Rules must be re-approved
under the current digest before they can enter the automatic path.

**Current boundary:** there is still no live outbound Slack sender connected to
this gate. No messages are sent by these modules. The next integration step is
a separately qualified sender that consumes only `auto_send_eligible`,
rechecks the current resource permission at the action boundary, records an
immutable delivery receipt, and treats retries idempotently. This gate is
unit-testable without a platform token or network access.

### Governance trust and activation boundary

`governance.py` defines the signed evidence model and an Ed25519 verification
adapter. Install the maintained optional `cryptography` package in a controlled
runtime to use `Ed25519SignatureVerifier`; there is no insecure fallback.
The unit tests use an explicitly test-only signature double and do not claim
real cryptographic qualification.

Public trust-anchor keys must be pinned through an independently controlled
HSIAN key-provisioning process. They must never be accepted from the same
mandate/decision bundle they are used to verify. At least two distinct pinned
root principals are required to issue a mandate or revocation. The resolver requires an explicit pinned `expected_entity_ref` and
`minimum_root_signatures` setting, provisioned with the root-key policy. A
principal cannot hold both root and response-approver roles in one resolver
trust set. The mandate separately specifies eligible approvers and the
rule-approval quorum. Neither threshold is inferred from key count.

The status snapshot has a maximum five-minute lifetime. The resolver does not
persist a monotonic last-seen snapshot sequence or fetch the authoritative
status feed itself. A previously signed snapshot can therefore be replayed
until its expiry. Production revocation freshness requires an independently
operated current-snapshot source plus durable anti-rollback state; this
implementation does not claim instantaneous revocation.

The code does not invent the HSIAN constitution, appoint real approvers, or
decide whether a proposed root-key ceremony is legitimate.

**No production trust roots, real approval signatures, or governance key
ceremony are currently configured.** Until independently provisioned trust
anchors, the real Ed25519 backend, and the actual HSIAN authority/approval
process are established and qualified, every operational use must remain
blocked. Passing unit tests demonstrates the deterministic verification logic
against test fixtures, not HSIAN's real-world legitimacy or production
communication authority.

### Representative response rule registry

`representative_registry.py` adds a lifecycle registry to the existing
`SQLiteKnowledgeStore` connection; it does not create another database or
require an external service.

- Registration calls the governance resolver and rejects a rule unless its
  mandate and exact-rule approval decision verify.
- Rule IDs and payloads are immutable after registration.
- Revocation and supersession require a verified, multi-root-signed revocation
  record and retain the original rule and audit history.
- Audit events record the decision and verified approvers. SQLite triggers
  reject event updates and deletes.
- Registration reports overlapping active trigger phrases; differing response
  text is escalated, never silently prioritised.
- `active_rules()` returns stored active rules, which still need current
  governance verification during response selection.

On Windows, use the existing DPAPI-backed local store so the registry shares
the encrypted snapshot with the rest of the knowledge store:

```python
from NOVA.knowledge_intelligence.local_store import open_local_knowledge_store
from NOVA.knowledge_intelligence.representative_registry import SQLiteResponseRuleRegistry

store = open_local_knowledge_store("~/.nova/knowledge.sqlite3")
registry = SQLiteResponseRuleRegistry(store)
```

The registry and resolver are local deterministic components. No signing key,
external governance service, public endpoint, or automatic message sender has
been configured.
