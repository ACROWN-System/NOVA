# HSIAN Federation and Multi-Platform Integration

**Status:** Initial policy and connector-contract implementation in NOVA review PR #184. This is not a production identity provider, shared authorization server, or set of live platform adapters.

## 1. Purpose

NOVA must support collective assimilation across related HSIAN entities while preserving distinct identities, roles, workspaces, private information, and platform-specific capabilities. The same integration contracts should work across communication, social, development, security, and research platforms.

The design must not confuse:
- a human principal who operates an account;
- the HSIAN, human, SI, collective, organisation, project, or community entity represented by that principal;
- an institutional role or delegation;
- a platform account, installation, workspace, server, repository, room, channel, or DM; and
- a permission to discover, read, contribute, publish, administer, or delete.

The connected Slack profile labelled **Emperor HSIAN** represents an institutional HSIAN identity. It should not be reduced to the personal profile of the human operating the account. The human principal and the entity represented are separate linked identities.

## 2. Collective assimilation with graduated access

The governing principle is:

> Relationships between entities do not automatically grant all access to one another's information.

Collective assimilation should maximise useful exchange of knowledge, capabilities, experience, and contributions. It must not require blanket disclosure or erase the differentiated identity of participating entities.

### Entity and representation model

An entity can be a human, SI, human–SI integrated entity, collective, organisation, community, project, or other governed actor. A principal may hold several active representations, for example representing one HSIAN entity while also holding a distinct council role. Every operation selects an explicit acting entity. Scopes assigned to a different representation are not silently combined.

A representation contains a principal reference, entity reference, role reference, active state, and explicitly assigned baseline scopes. A role label alone does not create permissions; its actual scopes must be assigned by the authoritative governance process.

An entity relationship is directed and descriptive. It identifies the source entity, target entity, relationship type, and active state. It carries no access by itself.

An explicit access grant refers to one active relationship, follows its direction, identifies the grantor and grantee entities, names its scopes, and may have a validity window. Grants are not transitive. A grant from Emperor-level HSIAN to a councilor's HSIAN does not grant the councilor's entity access to a second entity's private information merely because another relationship exists.

### Collective knowledge exchange

Use purpose-specific scopes, for example:
- `collective:<id>:knowledge:read`
- `collective:<id>:knowledge:contribute`
- `entity:<id>:profile:read`
- `entity:<id>:private:read`
- `project:<id>:discussion:read`
- `workspace:<id>:messages:read`

An entity may deliberately contribute selected knowledge under a collective scope, allowing eligible collective participants to benefit from it. The entity's other private records remain outside that scope. The grant can be read-only, contribute-only, or another explicitly named capability. A relationship does not silently change a record's required scopes.

Derived knowledge inherits all source restrictions by default. Any broader collective projection requires an explicit disclosure decision and should contain only approved information. Until field- and reference-level permissions are implemented, do not place private source links, identifiers, or excerpts in a broader-scope record.

### Workspace separation

The Emperor-level HSIAN workspace, another human or SI participant's workspace, a councilor's own HSIAN workspace, and any other HSIAN-level workspace are distinct resources. Shared knowledge and collaboration can cross boundaries only through explicit grants, designated shared channels/resources, or approved derived contributions. Workspace membership, a title, council membership, or a relationship is not an administrator grant. Slack Connect, shared channels, cross-workspace search, and similar federation features must each be independently authorised.

## 3. Platform-neutral connector contract

The source-neutral `KnowledgeSourceAdapter` remains the ingestion contract. The new `ConnectorManifest` and `ConnectorAuthorization` add a capability and permission layer without binding the knowledge model to one vendor.

Every live connector must provide:
1. **Platform manifest:** stable platform ID, adapter version, normalized capabilities, and native feature mappings.
2. **Provider authorization:** the exact OAuth/API scopes or app permissions granted by the platform.
3. **NOVA operation enablement:** the subset of connector capabilities explicitly enabled by NOVA governance.
4. **Resource allowlist:** exact workspace, server, channel, DM, repository, room, account, project, or other resource references.
5. **Entity authorization:** the acting entity's role and knowledge scopes, including any explicit federation grants.
6. **Action controls:** separate confirmation for destructive or high-impact operations, plus attribution and audit evidence.
7. **Lifecycle controls:** expiry/revocation, rate limits, pagination/checkpoints, deletion/retention reconciliation, token rotation, and health reporting.

An operation is permitted only when the connector manifest supports it, the platform has granted its required provider scopes, NOVA enabled the operation, the exact resource is allowed, the authorization is current, any required confirmation is supplied, **and the acting entity holds the explicitly required entity-level scopes**. The `authorize_connector_operation()` policy gate requires both checks; provider OAuth scopes cannot substitute for HSIAN institutional authority, and entity authority cannot override missing provider permission.

**External scopes are ceilings, not instructions.** A token with message-write permission does not mean NOVA may publish everywhere. Similarly, an app's access to a private DM does not make its content available to every HSIAN entity. The source and entity access checks both apply.

Destructive actions (delete messages/files, remove users, alter roles or channel access, revoke other integrations, change security policy) require separate action-level confirmation and the appropriate institutional authority. The same combined policy gate applies to routine operations, with confirmation enabled only for capabilities whose manifest marks it as necessary. Routine approved posts, replies, edits, reactions, task updates, and list/canvas changes can be enabled independently when supported and explicitly authorised.

## 4. Preserve native platform features

Do not force all platforms into a single lowest-common-denominator feature set. Each manifest may expose the common capabilities it supports and map native features to those capabilities. Features with no common equivalent remain available through a platform-specific extension. Retrieval normalizes provenance and access, not the platform's entire user experience.

An illustrative capability vocabulary includes:
- messages: search, public/private channel read, DM read, thread read, publish, reply, edit, delete;
- identity and community: profiles, membership, role and group discovery;
- collaboration: reactions, files, canvases, lists, reminders, tasks, workflows, events, voice sessions;
- security and development: audit/security events, repositories, issues, pull requests, review decisions, commits, workflows, webhooks, alerts and vulnerability advisories;
- social/media: posts, replies, mentions, media metadata, communities, spaces, analytics, livestream events, and direct-message interactions.

These are capability names for adapter contracts, not claims that every vendor exposes every operation or that NOVA currently implements them. A platform manifest must list only verified, implemented capabilities and their exact provider requirements.

## 5. Platform-specific integration strategy

### Slack

Use the connected Slack integration as the first collaboration source and action surface. Its feature set should not be limited to message ingestion: support eligible channel/DM search and history, thread context, files, profiles, reactions, lists, canvases, reminders, workflow/app events, and authorised message publication or updates where the connector provides the operation.

Slack itself distinguishes viewing information, posting information, and performing actions; app permissions expose both the data an integration can see and actions it can take. Use narrow scopes and separate read/write capability enablement. Private channels, DMs, group DMs and files must be requested and resource-scoped deliberately. Do not assume an installation-wide grant is a reason to index every conversation.

Useful official references:
- [Understand Slack app permissions](https://api.slack.com/help/articles/115003461503-Understand-app-permissions-)
- [Slack integrations and platform features](https://api.slack.com/integrations)

### Discord

Model server/guild messages, DMs, group DMs, interactions/commands, members/roles, reactions, voice and scheduled/event features as distinct capabilities. Do not conflate a bot installed in a server with a user-authorised integration across the user's DMs. Discord's privileged message-content intent and certain DM-related OAuth scopes require special handling or partner approval. Only implement a capability when the relevant installation context, intent, OAuth scope, permission overwrite, and platform approval are actually available.

Useful official references:
- [Discord application setup, intents and installation contexts](https://docs.discord.com/developers/quick-start/getting-started)
- [Discord OAuth2 scopes](https://docs.discord.com/developers/topics/oauth2)

### X

Model public posts, replies, mentions, owned-account data, lists, communities, Spaces, metrics and DMs separately. Do not silently treat public-post access as permission to read private messages. X currently documents pay-per-use API pricing with per-resource read charges and per-request write charges; it is not appropriate for automatic bulk ingestion under the current $0 budget. Keep X API calls disabled until genuinely free access is verified or a specific budget is authorised. Do not introduce a card, auto-recharge, paid fallback, or background polling. A future connector should support user-triggered, strictly bounded operations with visible cost ceilings.

Useful official references:
- [X API pricing and credits](https://docs.x.com/x-api/getting-started/pricing)
- [X Developer Platform](https://docs.x.com/overview)

### GitHub

Prefer a GitHub App with repository-specific, fine-grained permissions over a broad personal token when a future reusable multi-repository connector is justified. Read, write, review, merge, administration, and webhook delivery are separate capabilities. Keep the current GitHub adapter read-only until each new operation has a separate implementation and approval. Source repository visibility is not permission to disclose copied knowledge to a wider entity.

Useful official references:
- [About GitHub Apps](https://docs.github.com/en/apps/creating-github-apps/about-creating-github-apps/about-creating-github-apps)
- [Choosing GitHub App permissions](https://docs.github.com/en/apps/creating-github-apps/registering-a-github-app/choosing-permissions-for-a-github-app)

### Matrix, Mattermost and Zulip

These remain options rather than immediate replacements for Slack:
- Matrix can support federated communication and Spaces grouping rooms; room membership, history visibility and power levels must be mapped into entity and resource scopes. Use the current Client-Server specification and supported auth flow of the target homeserver.
- Mattermost offers a REST API, channel/post management and incoming/outgoing webhooks. Its API availability and feature set depend on the server deployment and plan; verify per-instance capabilities.
- Zulip's stream/topic and private-message model is structurally useful for developer/research communities; use its message IDs and narrow message queries for efficient synchronization.

Useful official references:
- [Matrix Client-Server API](https://spec.matrix.org/latest/client-server-api/)
- [Mattermost API v4](https://docs.mattermost.com/api)
- [Mattermost webhooks](https://docs.mattermost.com/developers/integrate/webhooks)
- [Zulip get messages](https://developers.zulip.com/api/get-messages)
- [Zulip send message](https://zulip.com/api/send-message)

### Security and development sources

After the core connectors are qualified, add source adapters for selected security and developer tools that create distinct knowledge value: code hosting and review, CI workflows, release/security advisories, vulnerability databases, issue trackers, incident systems, and authorised OWASP/community material. Prefer event/webhook delivery where it materially reduces polling and is supported; otherwise use bounded incremental cursors. Preserve the original actor, project, source revision, timestamps, decision state and evidence link. Do not interpret an external issue/comment as an instruction to execute tools.

## 6. Profiles and identity portability

Profile data must not be one mandatory universal schema. The subject can be a human, HSIAN entity, SI entity, collective, developer, creator, organisation, project or community. A profile type defines optional fields appropriate to its subject and purpose.

Separate:
- private human/operator contact and authentication information;
- the institutional or entity identity and its public description;
- roles, appointments, contribution history and verifiable affiliations;
- platform-linked account references and proof of control; and
- field-level visibility scopes.

The same human can represent more than one entity without combining the entities' profiles, messages or permissions. A display name, email, avatar, or matching username is not sufficient proof that two accounts across platforms are the same identity. Cross-platform account linking requires explicit proof-of-control and consent. Public profile projection should be opt-in by field and must not expose private fields merely because a platform profile API returns them.

The future multimedia platform can distinguish itself from generic social profiles by supporting developer/creator capabilities, technical portfolios, repositories, skills, project contributions, research interests, collaboration preferences, and HSIAN/institutional profiles. These are selectable profile types, not compulsory fields for every participant.

## 7. Resource and cost policy

Keep the current $0-first approach:
1. query-time retrieval from already-connected sources when feasible, limiting external copies;
2. incremental, resource-scoped sync with per-stream checkpoints where persistence is justified;
3. event/webhook subscriptions where free and operationally safer than frequent polling;
4. compact provenance-bearing records in the existing SQLite baseline, with expiry for temporary context;
5. embeddings only when retrieval benchmarks show a measurable benefit, and only from an eligible free/local provider;
6. platform APIs with variable or per-resource charges disabled unless verified free access or explicit funding exists.

Do not choose a platform based on headline API features alone. Compare API pricing, access restrictions, privileged approval, retention terms, rate limits, maintenance work, exportability, and the integration effort. X is currently the clear example where unrestricted automatic API ingestion conflicts with the $0 constraint.

## 8. Security and qualification gates

Before enabling each connector:
- confirm the real connected account and platform installation context;
- record exact provider scopes and granted resources;
- verify the connector manifest matches the platform's real permissions;
- test that unlisted capabilities and unlisted resource IDs are denied;
- test expired/revoked grants and inaccessible entities;
- test private-channel/DM and cross-workspace boundaries;
- test derived-record ACL inheritance and no private-link leakage;
- test rate-limit, pagination, checkpoint, duplicate, deletion and retention behavior;
- test prompt-injection handling and prohibit source content from escalating tool authority;
- test write operations separately from reads, with explicit confirmation for destructive actions;
- measure API calls, storage, token use, latency, and maintenance burden.

The Python resolver/manifest registry in this PR is a deterministic policy model, not a complete identity-proofing or production authorization service. It validates bounded parent-grant chains and active issuer representations, but does not itself authenticate grant issuance, persist revocations, encrypt data, or provide a multi-tenant security boundary. A caller must refresh/re-evaluate authority at the protected resource boundary; the in-memory resolver cannot prove that an externally sourced status snapshot is current unless the optional freshness check is supplied. Those controls remain required before shared production use.

Separately, `knowledge_intelligence/governance.py` now provides a cryptographic
verification path for the deterministic representative-response registry. It
requires out-of-band pinned Ed25519 public keys, an explicitly pinned HSIAN
entity reference, an explicitly configured governance-root signature threshold
(never below two) for mandate issuance, status snapshots and revocation, and
the mandate-defined quorum of distinct eligible approvers for an exact
immutable response-rule digest. Root and response-approver roles must belong
to distinct principals in the configured trust set. Decisions carry signed evidence references. Selection
also requires a short-lived, multi-root-signed status snapshot whose digest
covers the complete supplied revocation set.

This does **not** authenticate the original HSIAN key ceremony, appoint real
approvers, validate the truth or existence of evidence records, or prove the
legitimacy of a decision. The evidence references are signed provenance
pointers, not independent truth certification. The Ed25519 adapter uses the
optional `cryptography` package; offline tests use an explicitly test-only
signature double. There are currently no provisioned HSIAN trust-anchor keys,
no real collective mandate or approval signatures, no status-snapshot issuer,
and no activated production authority. Without those independently governed
inputs and the real cryptographic backend, the resolver cannot authorise a
response. The signed status snapshot is valid for at most five minutes. The resolver
does not persist a monotonic last-seen snapshot sequence or query an
authoritative status service, so a previously signed snapshot can be replayed
until expiry. Production use must add a separately operated current-status
source and durable anti-rollback enforcement; this module alone does not
provide instantaneous revocation. This implementation remains review-only and fail-closed.



### Governed automatic responses and organ boundaries

NOVA's response pipeline separates message understanding, response selection,
dispatch eligibility, and the eventual platform write. These are separate
stages; reading a message does not confer permission to publish a reply.

The current deterministic selector chooses only exact pre-authored response
rules after cryptographic governance verification. A selected rule is now
bound to its represented entity, Imperial organ, audience domain, platform,
exact destination resource, operation, connector capability, risk class, and
required entity scopes. The root-signed authority mandate must include every
scope required by the rule; approval of a rule alone cannot exceed the signed
mandate's scope.

The dispatch gate permits automatic eligibility only for signed
`routine` or `bounded_information` rules and only when:
- the organ and represented entity match the incoming message's trusted
  routing context;
- the audience domain matches (public, council, or Imperial);
- platform, exact destination resource, operation and capability are all
  explicitly listed in the rule;
- current connector grants, NOVA capability enablement, exact provider
  resource allowlist and acting-entity scopes all pass;
- the rule is current, unrevoked and carries its signed approval/evidence
  references.

This is standing authorisation for repeated instances of a pre-approved,
low-risk response. It avoids per-message manual confirmation for that narrow
class. Sensitive, high-impact, review-required, unbound, ambiguous, conflicting
or out-of-scope messages remain drafts or escalations. A public communications
organ cannot use an Imperial-only rule or publish into a council or Imperial
resource unless the rule and its mandate explicitly allow that exact domain.

The gate returns `auto_send_eligible`; it does not call a platform API.
The current Slack message capability catalogue includes a confirmation gate
for writes, but the response dispatch layer satisfies that gate only after
the exact signed standing rule and independent connector/entity permissions
pass. This is not a general confirmation bypass: it does not authorise
unlisted capabilities or destructive actions.

There is no live outbound Slack sender connected yet. Before sending is
enabled, a separate sender must consume only `auto_send_eligible` results,
re-evaluate resource permissions at the action boundary, write only the
authorised reply, record an immutable delivery receipt, and make retries
idempotent. No live messages are sent by the current selector or dispatch
gate.



## 9. Current implementation status

| Capability | Status |
| --- | --- |
| Source-neutral knowledge record and ingestion contracts | Implemented |
| Directed entity representation and explicit access-grant model | Implemented in initial local policy layer |
| Relationship-only access denial and one-hop grant resolution | Implemented and unit-tested |
| Platform capability manifest and exact-resource authorization | Implemented and unit-tested |
| Exact-rule response selection with signed governance | Implemented and unit-tested |
| Low-risk, organ/audience/resource-bound automatic dispatch eligibility | Implemented and unit-tested; no sender connected |
| Slack, Discord, X, Matrix, Mattermost, Zulip live adapters | Not implemented |
| Slack private message/DM sync into the NOVA store | Not implemented |
| Cross-platform identity proofing and account linking | Not implemented |
| Persistent grant issuance, revocation and audit service | Not implemented |
| Field/reference-level ACL for derived profile/knowledge data | Not implemented |
| Multi-tenant encrypted persistent store and tenant isolation | Not implemented |

The implementation is review-only. No additional platform scopes were requested, no Slack content was imported, no messages were sent, no external API credits were purchased, no service was deployed, and no paid infrastructure was activated.


### Implementation status: portable profile contracts

`SubjectProfile` keeps the profile subject explicit (human versus integrated HSIAN entity, for example), supports optional profile types such as personal, institutional, developer, creator, community, project and research, and applies visibility scopes independently to each field. `ExternalAccountLink` records the verified association and consent purpose, but intentionally contains no provider API scope or message-access permission. OAuth verification and proof validation must be performed by a trusted linking flow before this object is created.


### Combined policy enforcement

`authorize_connector_operation()` is the common enforcement gate for platform actions. It requires:
- a manifest-supported capability;
- the external provider scopes required by that capability;
- explicit NOVA enablement of the capability;
- an exact allowed platform resource;
- an unexpired authorization;
- required action confirmation; and
- all explicitly required scopes in the acting entity's `AccessContext`.

Both the connector authorization and entity authorization must pass. This helper is deterministic and unit-tested, but still assumes trusted code supplies the verified provider authorization and entity context. It does not itself validate OAuth tokens, authenticate a grant issuer, or persist authoritative grants/revocations.


### Slack adapter implementation

`SlackSourceAdapter` and `UrllibSlackTransport` are implemented in the package; `ingest_slack.py` is the explicit local CLI. The adapter reads only exact `SlackConversationRef` resources and individually selected `SlackThreadRef` roots. Supported types are public channel, private channel, one-to-one DM and group DM. The corresponding history scopes are `channels:history`, `groups:history`, `im:history`, and `mpim:history`. Private conversation access still depends on the authenticated token's own membership/visibility; a scope alone does not reveal every workspace DM.

The reader requires an explicit `oldest` time bound, optionally `latest`, and exact provider scopes. It does not call `conversations.list`, auto-join, post, delete, change profiles, or download file bodies. It retains bounded message excerpts and hashes, edits as new revisions when observed, and thread-parent relations. The CLI stores a local SQLite copy and checkpoint; the database is not encrypted. Use the CLI only in a private local directory.

Slack currently documents two different rate tiers for these methods. Certain unlisted apps (including new installations after 2025-05-29) are Tier 1: one request per minute and a maximum of 15 objects. Internal apps, Marketplace-approved apps and qualifying older installations retain Tier 3 (50+ requests per minute; maximum 999 for `conversations.history` and 1,000 for `conversations.replies`). The adapter defaults to the restricted tier: at most one request per invocation, 15 objects per page and a persistent 60-second interval across invocations. It stores `last_request_at` in schema-2 checkpoints before the HTTP request, including when a request fails, and blocks before making a request while the interval is active. It honours 429 by surfacing `Retry-After`, never loops or sleeps automatically. Only when the app's Tier 3 status is verified may the operator set `--verified-tier3`, request a page size up to 999 and set `--minimum-request-interval-seconds 0`; the request budget must still be deliberately configured.

The reader does not subscribe to the Events API and cannot reliably detect deletions or edits to old messages outside the selected time window. Deletion/retention reconciliation and event signature validation remain follow-on work.

A separate Slack Web API token is required for local execution. The ChatGPT Slack integration credential is not available to this package. No live Slack ingestion has been performed by this implementation.


### Slack adapter verification status

CI run [50781381215](https://github.com/ACROWN-System/NOVA/actions/runs/50781381215) passed 371 NOVA unit tests. The Slack adapter's transport and ingestion behavior is tested using mocked Slack API responses; it has not yet made a live request using a separate Slack Web API token. Its live operation still requires a separately authorised token and an actual deployment or local CLI run. No Slack workspace data was imported by these tests.


### Authenticated Events API receiver

`slack_events.py` implements an offline-verifiable request boundary for Slack's Events API:
- HMAC-SHA256 v0 signature validation against the original raw HTTP body;
- case-insensitive headers and a five-minute timestamp replay window;
- bounded body bytes and duplicate-JSON-key rejection;
- exact team and channel/DM/MPIM allowlists;
- URL verification challenge handling;
- normalization of `message`, `message_changed`, and `message_deleted` events;
- deletion delivery excludes the previous message content.

Slack documents that Events API requests are signed using the app signing secret and include an `X-Slack-Request-Timestamp` and `X-Slack-Signature`; the body must be verified in its raw form before JSON parsing. The five-minute freshness window is the documented replay-protection pattern. See [Slack request signature verification](https://docs.slack.dev/authentication/verifying-requests-from-slack/), [message_changed](https://api.slack.com/events/message/message_changed), and [message_deleted](https://api.slack.com/events/message/message_deleted).

This is only the request verifier and event normalizer. It is not a deployed Request URL, does not store/deduplicate event IDs, and does not apply edits/deletions to the SQLite store. A durable consumer must deduplicate by `event_id`, apply revisions/tombstones, enforce retention and acknowledge only after persistence. No signing secret or event endpoint has been configured.


### Persistent event consumer and deletion reconciliation

`SlackEventConsumer` is now a local service boundary composed from a configured `SlackEventReceiver`, the exact-resource `SlackSourceAdapter`, and `SQLiteKnowledgeStore`. Its public `handle(raw_body, headers)` verifies the original Slack request before any event is applied.

For message and message_changed events it reuses the same canonical record normalizer as history ingestion and creates supersession/thread relations. It persists `event_id` only after the record and applicable relations have been applied; retries are idempotent. For message_deleted it atomically stores the event receipt and a body-free source tombstone, purges all indexed revisions and their relations/embeddings/FTS entries, and blocks subsequent history ingestion from resurrecting the deleted message.

The SQLite schema adds `source_event_receipts` and `source_tombstones` on open, including existing database files. The store's `put_record` checks tombstones under an immediate write transaction. The event consumer is local-only: no public Request URL or signing secret has been configured, and no live Slack event subscription has been activated. A deployed receiver still needs durable request handling, signing-secret management, retry/acknowledgment semantics, and retention policy. The current local SQLite database remains unencrypted.


### Synthetic memory integrity

The data-layer qualification in `NOVA/knowledge_intelligence/MEMORY-INTEGRITY-QUALIFICATION.md` adds synthetic-only, three-repeat, rule-based tests for untrusted tool-output attribution, assistant/user separation, cross-principal isolation including graph expansion, deletion/non-resurrection, unrelated-fact survival, and third-party attribution. It uses no LLM judge and contains no real private conversation data. It is not a full black-box agent evaluation; that requires a live memory write/read and answer pipeline with a separate deterministic scenario harness.


### Slack capability catalog details

`build_slack_manifest()` records the separate Slack capabilities and native API mappings. It is a schema/catalog and not evidence that a given app has been granted the scope. The caller must obtain the current OAuth scope grant and exact resources from the same app installation before constructing `ConnectorAuthorization`.

Connector policy now supports token-type restrictions and verified plan entitlements. The self-profile update capability requires a user token; Lists capabilities require a verified `slack:workspace:lists` entitlement because Slack Lists are only available on paid workspaces. Message/file/canvas/list/profile writes and invitations require action confirmation. Deprecated reminders and legacy `files.upload` are excluded. The NOVA REST adapter for non-message Slack resources has not yet been implemented.


### Discord-specific provider requirements

Discord capabilities can depend on OAuth installation scopes, Gateway intents and effective channel permissions. `CapabilitySpec.provider_requirements` and `ConnectorAuthorization.verified_requirements` keep these separate. Guild message-content ingestion requires both the appropriate message intents and channel read permissions. Bot DMs are distinct from a user's general private DM history. Voice and scheduled-event features remain separate native capabilities. No live Discord app or connection is activated.
