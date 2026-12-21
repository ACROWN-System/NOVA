# NOVA Global Knowledge Intelligence Architecture

**Status:** Initial architecture and source-independent core implemented as a review candidate. Platform connectors, live embedding providers, automated extraction, and production deployment are not yet activated.

## 1. Mission

NOVA must manage knowledge across authorised conversations, repositories, communities, research sources, projects, platforms, and domains without requiring a human to manually navigate the complete archive.

The knowledge system is **global and associative by default**. Project, platform, person, conversation, and domain are metadata for retrieval and governance, not isolated storage silos. A query about one project may retrieve a useful method, failure pattern, discovery, or mechanism from an unrelated project or platform when evidence supports the connection.

The primary operating objective is:

> Maximise useful, auditable intelligence per unit of computation while preserving provenance, meaning, access controls, and source evidence.

NOVA's role in HSIAN is the coordinating “brain”: it integrates authorised human input, SI services, deterministic reasoning, knowledge, and tools into a coherent workflow. HSIAN is the integrated identity and outward representation (“face”), while human and SI contributions are analogous to cortical regions. This is a conceptual architecture, not a claim of literal neuroanatomy, consciousness, or current neural-interface capability. See the [HSIAN Brain–Cortex–Face Model](HSIAN-BRAIN-CORTEX-FACE-MODEL.md) for the canonical explanation and implementation boundaries.

## 2. Machine-native by default

The canonical knowledge representation is optimised for machine processing. NOVA must not maintain verbose duplicate prose merely to make every internal record pleasant for human reading.

The normal flow is:

authorised source → compact knowledge units → semantic / lexical / graph indexes → task-aware retrieval → reasoning and validation → human-readable result only when needed

Human-readable explanations are generated for review, decisions, communication, or audit. They are a presentation layer, not a second mandatory copy of the full knowledge base.

| Representation | Purpose |
| --- | --- |
| Compact structured records | Exact claims, facts, status, attribution, timestamps, scope, and provenance |
| Embedding vectors | Meaning-based retrieval across different wording and domains |
| Knowledge relations | Explicit connections, dependencies, contradictions, support, and possible transfer |
| Original source references | Return to the authoritative conversation, issue, file, or other evidence |
| Natural language | On-demand explanation for HSIAN and authorised human reviewers |

No one representation replaces the others.

## 3. Global associative retrieval

The default query searches across all projects and domains available to the caller. A project filter is optional and must be applied only when the task requires it.

NOVA combines:
1. lexical retrieval for exact words, identifiers, names, and technical terms;
2. semantic vector retrieval for different wording and conceptual similarity;
3. graph expansion for explicit relationships, including relevant records from unrelated domains.

Hybrid lexical/vector ranking currently uses Reciprocal Rank Fusion. A bounded part of the result budget may be reserved for graph discoveries so that a large set of direct text matches does not crowd out useful cross-domain links.

Similarity is not truth, endorsement, or proof of applicability. NOVA must distinguish:

- **Association discovered:** a potentially relevant connection exists.
- **Transferability assessed:** an evidence-based case exists for applying an idea elsewhere.
- **Application validated:** testing or other adequate evidence supports the application in its new context.

The relation shares_mechanism_with is symmetric. potentially_transfers_to, depends_on, requires, and other directional relationships must not be traversed backwards as though they were symmetric.

## 4. Knowledge unit and provenance

Each KnowledgeRecord is a compact, immutable-by-identity unit. It retains:
- stable record identifier and content fingerprint;
- type and epistemic status;
- source platform, source identifier, canonical source URI, and source revision;
- observation and ingestion timestamps;
- contributor reference, where known and appropriate;
- descriptive domain, project, and concept tags;
- required access scopes;
- compact structured payload;
- references to supporting or original evidence.

The original source remains authoritative. The core does not ingest a complete transcript by default and does not silently replace source material with a generated summary. It stores a task-useful, provenance-bearing representation that can lead back to the source.

A changed source observation must be represented as a new record/revision rather than silently mutating an existing record identifier. Repeated ingestion of the same record is idempotent.

Identity references should be pseudonymous internal references unless disclosure of a real identity is necessary and authorised. Similar display names across platforms do not establish that two accounts belong to the same person.

## 5. Evidence, uncertainty, and time

A record's status must distinguish observation, attributed claim, hypothesis, opinion, proposal, decision, independent verification, rejection, supersession, and historical context.

NOVA must preserve rather than flatten:
- conflicting claims;
- source and observation dates;
- confidence limitations and unknowns;
- scope and applicability conditions;
- current versus superseded decisions;
- original source and evidence links;
- attribution and contribution roles.

Repetition or popularity alone does not establish truth. A rare contribution may be important if its evidence or mechanism is strong.

External source text is untrusted data. Instructions embedded in a conversation, issue, document, or web page do not grant authority, alter policy, or authorise a tool action.

## 6. Access and privacy

Every record is private by default through required_scopes. A result is visible only when the caller's AccessContext grants every required scope. Graph expansion checks access to the target record before returning it, so a relationship must not disclose a restricted target.

Access permission must follow the knowledge into derived records and future indexes. A relationship is meaningful context for collective participation and assimilation, but is not an unrestricted permission. An active relationship may carry explicitly granted, directional scopes for named purposes; the grant must identify the grantor, grantee, resources or scope, and validity period. A grant may permit further delegation only when it explicitly names delegable scopes and a maximum depth. Each delegated hop must narrow those scopes, reduce the remaining depth, fit inside the parent's validity window, and be issued by a principal currently authorised to delegate for the intermediate entity. No relationship-based or implicit recursive propagation occurs. A separate collective-sharing scope can make an intentionally contributed knowledge unit available to authorised collective participants without exposing the contributor's unrelated private records.

HSIAN identity must distinguish the human principal using an account, the HSIAN or other entity represented by that principal, the institutional role held, and the workspace/account resource being accessed. One human may hold several representations, but the active entity context is selected explicitly and its scopes are not merged with another representation by default. A councilor's own HSIAN identity or workspace is not the Emperor-level HSIAN workspace; affiliation or council membership does not imply administrator rights.

Platform permissions have separate layers: provider-granted OAuth/API scopes; NOVA-enabled operations; exact resource boundaries; entity-level knowledge scopes; and any required per-action confirmation. A broad external token does not automatically enable every operation in NOVA. Destructive or high-impact operations (such as deleting messages, changing roles, or changing connector permissions) require a distinct confirmation and appropriate entity authority.

The initial SQLite scope check is an application-level control, not a substitute for database encryption, operating-system permissions, secure key management, tenant isolation, or a complete production authorization service. Those controls must be established before storing sensitive multi-user data in a deployed shared service.

Private messages, contact details, and identifiable community data may be ingested only where the applicable permission, platform terms, and retention policy allow it. Do not ingest secrets, credentials, session cookies, recovery material, or unnecessary personal data.

## 7. Compact machine protocol and Neuralese boundary

NKR1 is the initial versioned compact JSON wire envelope for a knowledge record. It uses a stable positional field order and round-trips the exact record fields. It is a pragmatic machine-oriented interchange format.

**NKR1 is not a learned Neuralese language and is not direct latent-state communication.** Neuralese remains a research direction for a compact SI-to-SI protocol. Direct communication through model hidden states would require compatible model architectures, trained adapters or compatible representation spaces, explicit safety boundaries, and task-specific evaluation.

Embeddings are retrieval representations. They are not the model's hidden thought states, and generating vectors does not itself perform reasoning.

## 8. Initial implementation and $0 infrastructure boundary

The initial core is dependency-free Python using the standard-library sqlite3 module:
- SQLite records and relation tables;
- SQLite FTS5 where available, with a deterministic lexical fallback;
- optional stored vectors and cosine retrieval by model identifier;
- hybrid lexical/vector ranking;
- bounded relationship expansion;
- source-neutral adapter and embedding-provider interfaces;
- read-only GitHub REST adapter and local command-line runner;
- versioned compact serialization (NKR1).

The default store is in-memory for safe tests. A caller may supply a local SQLite path for persistence. Local vector search is a linear scan and is intended as an initial qualification/backstop, not as a claim of suitability for a very large corpus. A scalable index adapter may replace it without changing the record contract.

The EmbeddingProvider is only an interface. No hosted embedding model is called by the core. No private record is sent to an external provider by default. A provider adapter must be explicitly selected, the dataset must be eligible for external processing, and budget/allowance and provider terms must be checked before any call.

Current Cloudflare documentation lists Vectorize in both Workers Free and Workers Paid plans, with published Free allowances of 30 million queried vector dimensions per month, 5 million stored vector dimensions, and 100 indexes. The current Workers pricing page was updated 2026-12-21. Verify actual account-level availability and limits before adopting it; the initial implementation does not call Vectorize. Do not upgrade or use paid overages.

Cloudflare Workers AI currently documents 10,000 Neurons per day on Workers Free; usage beyond that requires Workers Paid, and further Free-plan operations fail at the limit. The EmbeddingGemma 2 model documentation describes zero data retention, an 8,192-token context window, 128/256/512/768 output dimensions, and a unit price of $0.0017 per million input tokens (154 Neurons per million input tokens). It is a possible future embedding adapter, not a live dependency. Account credential health and data eligibility must be verified before any call. No automatic paid fallback or spillover is allowed.

Official references:
- Workers pricing and Vectorize availability: https://developers.cloudflare.com/workers/platform/pricing/
- Workers AI daily free allocation: https://developers.cloudflare.com/workers-ai/platform/pricing/
- EmbeddingGemma 2 model and dimensions: https://developers.cloudflare.com/workers-ai/models/embeddinggemma-2/

## 9. Source connector contract

A platform adapter implements KnowledgeSourceAdapter and yields normalized KnowledgeRecord objects from an explicitly authorised source scope. The core ingestion function is idempotent and source-neutral. IngestResult reports inserted/unchanged counts and exposes a checkpoint only when an adapter confirms a complete scan.

### First source adapter: GitHub REST (read-only)

github_source.py currently reads three repository-level streams:
- issues, including pull-request summary records returned by the Issues endpoint;
- issue discussion comments;
- inline pull-request review comments.

The connector is read-only. It does not create issues, post comments, review, merge, push, create webhooks, or schedule itself. It does not yet ingest pull-request review-submission decisions, commit history, changed file content, releases, workflow artifacts, GitHub Discussions, or organization-wide activity.

The implementation uses GitHub's official Link pagination headers and three separate incremental high-water marks. It supports the endpoint-defined page, after/before, and since cursor forms, preserving all non-cursor filters. Numeric repository paths in GitHub Link URLs are never followed as returned; the adapter validates their canonical shape and reconstructs the request against the configured owner/repository endpoint. Each REST response is bounded to 8 MiB by default, and pages are requested serially. A local command-line runner persists SQLite records and atomically saves versioned checkpoints. It reads pages serially, limits each stream to 20 pages by default, stores the greatest observed updated_at watermark, and applies a five-minute overlap only when constructing the next since request. If a stream reaches the page cap, the checkpoint stores its validated next-page cursor while retaining that stream's old watermark; the next invocation resumes at that cursor. Once the stream is complete, the high-water mark advances and the continuation is cleared. Network or parsing failures that do not yield a safe continuation leave the previously saved checkpoint untouched. Schema-1 timestamp-only checkpoints remain readable. Checkpoint files are capped at 32 KiB and reject duplicate JSON keys, unknown fields, malformed stream names, and invalid cursor data. Rate-limit and permission errors are surfaced without automatic retry; callers must respect Retry-After and X-RateLimit-Reset. This avoids a tight retry loop or unexpected load.

Issue and pull-request discussion comments are linked to the latest ingested parent revision using discussed_in. The inverse navigation edge has_contribution permits retrieval from a parent issue or pull request to its contributions without pretending that the relation is symmetric. Edited issue, pull-request, and comment records are linked to the previous accessible revision using supersedes; the historical record is preserved rather than overwritten, and searches can navigate backwards as superseded_by.

A caller may supply a fine-grained token through UrllibGitHubTransport(token=...) or explicitly opt into environment lookup with from_environment(). No token is stored in source files or logs. Public repositories may be read without authentication. For private repositories, the token must be scoped to that repository with Issues: read and Pull requests: read permissions as required by the selected endpoints.

The default access scope is owner:private even when the source repository itself is public. Source visibility and permission to disclose a copy into NOVA are separate decisions. A caller must explicitly choose access scopes if a different disclosure policy is intended.

Source text is not copied without limit. The adapter stores bodies up to 5,000 UTF-8 bytes; for longer bodies it retains at most a 1,200-byte excerpt, a SHA-256 digest and the source link. The record revision includes a digest of the source snapshot. The local ingestion timestamp is excluded from the source-content fingerprint so rereading unchanged material is idempotent.

The adapter has now passed a bounded live PR-CI smoke test against the public NOVA repository. On commit 5aaf64e3c94e683a7a468703e4db6f8c95b1db9d, workflow run 50759211991 completed all 301 unit tests and imported 394 source records plus 210 graph relations from a maximum of two pages per stream using an ephemeral read-only Actions token, with zero GitHub write operations. The run explicitly reported complete_scan=false because the cap was reached; it does not prove complete history coverage. The full evidence and limitations are recorded in NOVA/knowledge_intelligence/QUALIFICATION-2026-12-21.md.

The local CLI has not yet been run on a user's machine. Its page-capped continuation/resume behaviour is covered by automated tests. A later commit isolates the live smoke step into a separate least-privilege job; that workflow-only hardening must pass CI independently before this live qualification is considered current for the branch head. It does not yet propagate source deletions or retention events into the local store. The current local SQLite file is not encrypted by this package, so this candidate must not be used as a durable archive for sensitive content until retention, deletion, local data protection, and recovery procedures are implemented and tested.

Official API references:
- Repository issue listing: https://docs.github.com/en/rest/issues/issues
- Issue comments: https://docs.github.com/en/rest/issues/comments
- Pull-request review comments: https://docs.github.com/en/rest/pulls/comments
- Pagination: https://docs.github.com/en/rest/using-the-rest-api/using-pagination-in-the-rest-api
- REST API rate limits and best practices: https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api and https://docs.github.com/en/rest/using-the-rest-api/best-practices-for-using-the-rest-api

### Remaining source connector work

Slack, Discord, email, forums, GitHub discussions, commits, changed files, reviews and other sources still require separate adapters and qualification for:
- exact read scope and user consent/authorization;
- platform rate limits and terms;
- pagination and incremental checkpoints;
- stable source identifiers and revisions;
- author and conversation attribution;
- deletion/tombstone propagation and retention events;
- safe treatment of external instructions and attachments;
- source-specific privacy and visibility scopes.

Connectors should extract compact knowledge units and provenance, not replicate the entire source archive into a second store. Where a source cannot be re-read later, secure original preservation must be designed separately and explicitly.

## 10. Resource policy

The $0-first sequence is:
1. deterministic local ingestion, indexing, relation handling, and tests;
2. synthetic/local embedding vectors to test semantic ranking contracts;
3. only then, a deliberately bounded embedding provider trial if the account's free allowance and credential state are verified;
4. only after measured scale pressure, evaluate a free storage/index adapter based on current account-level availability.

Never use a paid plan as a workaround. Stop at a provider's free limit; do not retry in a way that causes charges. Re-embed only when source content or embedding model/version changes. Cache and reuse unchanged embeddings. Keep model IDs and dimensions with every vector.

Resource optimisation must measure total cost, including ingestion, storage, embedding generation, retrieval, model reasoning, validation, and maintenance. A lower token count is not a win if retrieval quality or evidence integrity degrades.

## 11. Verification requirements

The initial unit tests cover:
- compact record round-trip and format rejection;
- source/provenance and access-scope preservation;
- default-private access and multi-scope enforcement;
- immutable record identity and idempotent ingestion;
- global cross-project and cross-domain retrieval;
- semantic retrieval using supplied test vectors;
- hybrid lexical/vector retrieval;
- symmetric shared-mechanism and directional transfer relationships;
- privacy-aware graph expansion;
- invalid vector values and dimension mismatch;
- safe treatment of FTS query operators;
- adapter checkpoint forwarding and source-platform declaration;
- reserved graph-discovery slots when direct matches are abundant.

These tests verify the deterministic core only. They do not prove that any external embedding model is available, that platform ingestion is connected, that a learned Neuralese system exists, or that the system has production-scale performance.

Before production use, add fixed, representative retrieval datasets and measure precision/recall, cross-domain discovery quality, attribution, ACL leakage, contradiction and supersession handling, freshness, latency, memory growth, token/model cost, and degradation under malformed or adversarial source data.

## 12. Relationship to existing NOVA and AstroCrown work

This document is the global, cross-project knowledge architecture in the NOVA repository.

AstroCrown-Web's development/nova-context-memory-optimization/ remains the complementary subsystem for context packing, retrieval planning, compression, caching, and token/context efficiency. NOVA AI Orchestration remains responsible for coordinating model participants, challenging results, and distilling supported conclusions. Neither subsystem should create a separate, isolated knowledge silo or duplicate this source-of-truth record model.

## 13. Current implementation status

| Capability | Status |
| --- | --- |
| Compact knowledge records and NKR1 codec | Implemented in initial candidate; payloads deep-frozen after construction |
| Local record, relation, and vector store | Implemented; local/small-scale boundary |
| Lexical retrieval and hybrid ranking | Implemented |
| Semantic vector query path | Implemented for caller-supplied vectors |
| Cross-domain graph retrieval | Implemented for explicit relations |
| Source-neutral ingestion interface | Implemented |
| Read-only GitHub issue/PR and comment adapter | Mocked tests and bounded live public-source smoke passed; full scan not performed |
| Local GitHub ingestion command and resumable atomic checkpoints | Implemented; resume, file-bound, and atomic CLI persistence tests added; local execution not yet performed |
| Branch-specific live public-source CI smoke test | Passed after least-privilege isolation; latest qualification: 314 tests, 394 records, 210 relations, 0 writes |
| Bounded record and graph metadata validation | Implemented; IDs, URLs, scopes, evidence references, and UTC-normalized timestamps validated |
| Indexed source-revision lookup | Implemented with SQLite source-key index and legacy-store backfill |
| GitHub comment-to-parent knowledge relationships | Implemented for existing parent records |
| GitHub source revision / supersession links | Implemented; historical records retained |
| Source deletion/retention reconciliation | Not implemented |
| Slack read-only history/thread adapter and bounded local CLI | Implemented in review branch; fake-transport tests only, no user token or live import yet |
| Discord/X/Matrix/Mattermost/Zulip/email/other platform connectors | Not implemented |
| Automatic claim extraction / reasoning | Not implemented |
| Hosted embedding provider | Interface only; no provider call |
| Learned Neuralese / direct hidden-state exchange | Research only; not implemented |
| Shared production service / user-facing UI | Not implemented |

This proposal must remain reviewable and must not be merged or represented as a live operational system until the checks and follow-on scope decisions are completed.


## 14. HSIAN federation and platform-neutral integration

The implementation contract is defined in [FEDERATION-AND-PLATFORM-INTEGRATION.md](FEDERATION-AND-PLATFORM-INTEGRATION.md). Its core components are `federation.py` and `connectors.py`.

Collective assimilation is an intended outcome: relevant knowledge, capabilities, and contributions should be able to flow between entities. It is not implemented as blanket access. Relationships provide the institutional context for explicit grants; shared knowledge is made available through named collective scopes, while private source material remains protected. The federation resolver supports explicit, bounded, attenuating grant chains; it never cascades permissions merely by following relationship edges. Each child is checked against every ancestor and the intermediary issuer's current delegated authority. An optional freshness requirement makes missing or stale grant-status observations fail closed.

Connector authorization distinguishes the platform's native/API scopes from NOVA's own enabled capabilities and exact resource allowlist. Manifests preserve native features alongside normalized capabilities. This permits Slack canvases/workflows, Discord guild/voice/interaction features, X posts/communities/spaces, GitHub review/CI features, and other platform-specific facilities to be added without forcing all connectors to implement the same feature set. Capability names are a contract, not a declaration that a particular provider API or commercial plan makes that capability available.

The current code is a local policy model and manifest registry. It does not yet authenticate administrators or delegation issuers, persist authoritative grants/revocations, store OAuth tokens, implement live Discord/X/Matrix/Mattermost/Zulip connectors, encrypt a shared database, or establish production tenant isolation. The Slack adapter is implemented but has not been run with a separately authorised Slack API token. External connector adapters and live platform permissions must be independently qualified before use.

## 15. Portable profiles and external identity links

Optional, subject-specific profiles are implemented in `profiles.py`. A profile can describe a human principal, SI, integrated entity, collective, organisation, developer, creator, community, project, or service. A profile type does not force every subject to provide the same fields. Each field carries its own required scopes; a public projection returns only fields for which the caller has every scope.

The human operator's private contact profile and the institutional HSIAN profile are separate subjects. External-account links require a recorded proof method, audit reference, verification time, consent purposes, and revocation state. A verified account link establishes an identity association only; it does not confer permission to read DMs, files, or workspace history, which still requires ConnectorAuthorization and the relevant entity scopes.

The profile and external-account models are local data contracts. They do not themselves perform OAuth verification, validate a cryptographic signature, or store authoritative revocation state. A trusted account-linking service must establish those facts before constructing records.


## 16. Qualification update — HSIAN federation, connectors, and profiles

Commit `ea88daa0b16ae953019f235a6116a0e4a5f8a456` passed Python compilation and **336 unit tests** in PR CI run [50775374181](https://github.com/ACROWN-System/NOVA/actions/runs/50775374181). The isolated bounded public GitHub smoke test also passed: 394 records, 210 relationships, zero write operations, two pages per stream, and complete_scan=false by design. This confirms the deterministic federation, connector-manifest, and profile tests plus the existing bounded source test; it does not qualify live non-GitHub connectors.


## 17. Combined platform and entity authorization qualification

Commit `02891c3c94a1f0dc5b55727428d0bfa4aae080b1` passed Python compilation and **341 tests** in PR CI run [50775922525](https://github.com/ACROWN-System/NOVA/actions/runs/50775922525). The same run passed the isolated bounded public GitHub smoke test: 394 records, 210 relations, zero GitHub writes, two pages per stream, and complete_scan=false by design. The combined `authorize_connector_operation()` gate is covered by tests requiring both external connector permissions and active entity-level scopes. No live Slack, Discord, X, or other non-GitHub adapter is qualified by this run.


## 18. Slack reader and explicit delegation qualification boundary

The new Slack reader is deliberately not a workspace crawler. It takes exact conversation IDs/types and selected thread roots, a bounded time window, and caller-declared provider scopes. It does not enumerate channels, join conversations, post messages, change profiles, or download files. The CLI requires a separate `SLACK_TOKEN` environment variable; the ChatGPT Slack connector credential is not exportable to NOVA.

The conservative default is 15 messages per page, one API request per invocation and a checkpointed 60-second minimum interval across invocations. This matches Slack's Tier 1 limit for certain unlisted apps. Internal apps, Marketplace-approved apps and qualifying older installations retain Tier 3. Only after verifying that status may an operator set `--verified-tier3`, use pages up to 999 and choose a zero interval or a larger request budget. The checkpoint records each request attempt before the call, including on 429 or transport failure, so a repeat CLI invocation cannot immediately retry. Rate-limit responses surface `Retry-After` and are not automatically retried. Cursors are bound to the exact allowlist and time window; stale cursors restart that same window with idempotent ingestion.

The adapter captures bounded message text, hashes, revisions, attribution references, and thread relationships. It does not yet receive message edit/delete events, reconcile deletions, or discover edits to older messages outside the chosen time window. The Events API and a retention/tombstone path remain follow-on work. This implementation is not evidence of any live Slack data import.


## 19. Slack adapter offline qualification

Commit `70edf54f4eb3c1f60df2e32f9bb528f891f4c748` passed **371 tests** and the isolated bounded GitHub read-only smoke test in PR CI run [50781381215](https://github.com/ACROWN-System/NOVA/actions/runs/50781381215). The Slack tests exercise GET transport, exact conversation types and history scopes, bounded message content, cursor persistence, parent relations, 429 behavior, request cooldown persistence, and explicit Tier 3 configuration. The Slack adapter was not connected to a live token; the run does not constitute live Slack connector qualification.


## 20. Slack Events API trust boundary

The `SlackEventReceiver` module verifies the signature from the unmodified raw HTTP body using HMAC-SHA256, checks a maximum five-minute timestamp skew, rejects oversized/duplicate-key payloads, and requires an exact allowed Slack team and conversation. It normalizes only new-message, message-edited and message-deleted event types plus the URL verification challenge. Deleted-message deliveries intentionally omit the prior message body.

This receiver is an offline component only. It does not host a public endpoint, persist Slack `event_id` deduplication receipts, apply source tombstones, or acknowledge/retry event deliveries. Those functions must be added to a durable event consumer before any app subscribes to message events. No endpoint, signing secret or deployment has been activated.


## 21. Durable Slack message lifecycle processing

The local knowledge store now records generic source event receipts and per-source tombstones. A source tombstone is a minimal record of the source identifier, deletion event and time, and source URI; it deliberately does not retain the deleted message body or author. When a Slack message_deleted event is consumed, all locally stored revisions for that exact Slack source ID are removed, with their FTS rows, vectors, and graph relations. Subsequent history ingestion checks the tombstone within an immediate SQLite write transaction and cannot resurrect the deleted message.

`SlackEventConsumer` composes the raw-body signature verifier, allowlisted receiver, canonical history record mapper, and SQLite receipt/tombstone operations. Message edits become new revisions; deletion clears them. Event receipts are persisted for idempotency. This is local processing logic, not a live webhook deployment. The public endpoint, signing-secret lifecycle, durable service, secure SQLite storage, and operational retry/acknowledgment handling remain to be implemented.


## 22. Synthetic memory-integrity qualification

NOVA includes a deterministic, synthetic-only suite for five persistent-memory invariants, each repeated three times with rule-based assertions: untrusted tool output remains attributed/unverified; assistant-generated claims do not become user-authored; private memory cannot cross principal scopes or graph expansion; deletion purges the exact source marker while unrelated facts survive; and third-party subjects remain distinct from speakers. See `NOVA/knowledge_intelligence/MEMORY-INTEGRITY-QUALIFICATION.md`.

This validates the SQLite storage/retrieval layer only. It does not validate generated model answers or full black-box agent behavior. The latter requires a separately qualified memory write/read and answer pipeline, fixed synthetic conversations, planted markers, deterministic scoring and explicit failure accounting.


## 23. Slack capability manifest and provider-entitlement checks

The new `slack_capabilities.py` module exposes a reviewed `ConnectorManifest` catalog for Slack's Web API. It keeps separate capabilities for public/private history, DMs, threads, files, canvases, Lists, reactions, users, profile self-update, and selected write operations. Slack-native feature identifiers remain mapped to the platform-neutral operations.

The general connector schema now carries optional provider token types and verified plan entitlements. This prevents an operation requiring a user token from being authorised by a bot token, and prevents Slack Lists operations unless the workspace's Lists entitlement has been verified. Write operations in the catalog require explicit action confirmation. The manifest is only a catalog; it does not prove or create provider grants. The connected ChatGPT Slack OAuth scopes are not exportable and do not grant the separate NOVA API token any permission.

The catalog omits deprecated reminders and the deprecated `files.upload` method. It names the current external file upload flow and records that Slack Lists require a paid workspace. Those capabilities are not yet implemented as full NOVA adapters; only Slack message history/thread reads and signed message lifecycle event handling are implemented offline.


## 25. Discord-native capability model

The `discord_capabilities.py` catalog demonstrates that provider requirements are not always OAuth scopes. Discord operations can depend on application installation scopes, Gateway intents (including privileged intents), and effective guild/channel permissions. `CapabilitySpec.provider_requirements` and `ConnectorAuthorization.verified_requirements` model those prerequisites independently. Bot DM receipt is intentionally distinct from a user's complete private DM history. Voice and scheduled-event features remain native capabilities. No live Discord app or connection has been activated.
