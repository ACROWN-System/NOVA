# NOVA Local Knowledge Operations (Windows-first)

This guide uses the local NOVA command line. It does not require a hosted NOVA service,
a phone, a paid API, or a deployment. Run commands from the repository root in
Windows PowerShell or Windows Terminal.

## 1. Prepare the local store

Use Python 3.11 or later. From the root of the cloned NOVA repository:

    py -3.11 -m NOVA.knowledge_intelligence.cli init
    py -3.11 -m NOVA.knowledge_intelligence.cli status

The default store is:

    %USERPROFILE%\.nova\knowledge.sqlite3

On Windows, the normal commands use Windows DPAPI to encrypt a database snapshot
for the current Windows user. SQLite is held in process memory and the file written
to disk is the protected DPAPI blob. Status reports the selected encryption mode.
DPAPI protection is tied to this Windows user profile: the file is not independently
portable to another Windows account or another computer. Keep a protected backup
together with the Windows profile-recovery information that your organisation uses.

DPAPI protects the database file at rest. It does not protect an unlocked Windows
session from malware running as the same user, and it is not a substitute for
Windows account security, disk protection, or backups. The current implementation
does not provide cross-account key recovery or a migration utility for an existing
plaintext database. If a database file already exists in plaintext, do not overwrite
it with DPAPI mode; first make a separate backup and plan a reviewed migration.

On non-Windows platforms the default store is plain SQLite. Do not use that fallback
for sensitive private conversations without separately protecting the storage volume.

## 2. Create a Slack app with read-only user permissions

NOVA needs its own Slack API user token. The Slack connection already available inside
ChatGPT is not exportable and cannot be reused by the local NOVA process.

Use the supplied manifest so the scope list is exact:

`NOVA/knowledge_intelligence/slack-app-manifest.yaml`

In the Slack browser on the same desktop:

1. Open the [Slack API app dashboard](https://api.slack.com/apps), choose **Create New App**,
   then choose **From an app manifest**.
2. Select the workspace that contains the conversations you intend to use.
3. Paste the complete contents of `slack-app-manifest.yaml`, review the requested
   permissions, and create the app.
4. Open **OAuth & Permissions**, then install the app to the workspace (or reinstall
   after any scope change) and approve the requested user permissions.
5. In the app's OAuth section, copy the **User OAuth Token**. It normally starts with
   `xoxp-`; do not copy a Bot User OAuth Token (`xoxb-`). NOVA's DM commands require
   the user token, because it represents the authorised member's own workspace access.

The manifest requests only these read scopes, under `oauth_config.scopes.user`:
- `im:read` — discover one-to-one DM conversation IDs.
- `mpim:read` — discover group-DM conversation IDs.
- `im:history` — read messages in permitted one-to-one DMs.
- `mpim:history` — read messages in permitted group DMs.

It defines no bot scopes, message-writing scopes, admin scopes, Events API subscriptions,
Request URL, or public webhook. The user token's Slack permissions cover DMs the
authorising member belongs to; this is the platform permission boundary. NOVA's local
importer applies a narrower second boundary and reads only the exact conversation IDs
you supply on the command line. A relationship or profile link does not expand that
selected list.

The app does not need message-writing scopes for this workflow. Do not add
`chat:write`, file-write, admin, or profile-write scopes for DM discovery/import.
Do not configure an Events API Request URL yet. The current first operational path
uses a deliberate bounded read-only poll; it does not need a public webhook.

Slack's user token scopes, installation and API access rules are documented in the
[Scopes guide](https://docs.slack.dev/reference/scopes/),
[OAuth installation guide](https://docs.slack.dev/authentication/installing-with-oauth/),
[conversation discovery method](https://docs.slack.dev/reference/methods/conversations.list/),
and [conversation history method](https://docs.slack.dev/reference/methods/conversations.history/).

## 3. Discover DM IDs (metadata only)

This command lists one page of DM and group-DM conversation metadata. It does not read
message history and does not import anything.

    py -3.11 -m NOVA.knowledge_intelligence.cli discover-slack --prompt-token --provider-scope im:read --provider-scope mpim:read

When prompted, paste the `xoxp-` user token into the hidden prompt. It is not echoed,
written to the command history, or saved by NOVA. The output shows real conversation
IDs and the next pagination cursor if there are more than 100 conversations.

To discover one-to-one DMs only, omit the group-DM scope and use:

    py -3.11 -m NOVA.knowledge_intelligence.cli discover-slack --prompt-token --no-group-dms --provider-scope im:read

Discovery is deliberately a separate step from import. Choose the exact DMs or group
DMs you want NOVA to use. Do not assume that an account link or an HSIAN relationship
authorises access to a conversation.

## 4. Import only selected conversations

Example: import one selected one-to-one DM from a bounded starting date:

    py -3.11 -m NOVA.knowledge_intelligence.cli import-slack --conversation D123ABC456:im --oldest 2026-12-01T00:00:00Z --provider-scope im:history --prompt-token

Replace the example conversation ID and date with the actual values from discovery.
For a group DM, use its actual `G...` ID, the `mpim` type, and `--provider-scope mpim:history`:

    py -3.11 -m NOVA.knowledge_intelligence.cli import-slack --conversation G123ABC456:mpim --oldest 2026-12-01T00:00:00Z --provider-scope mpim:history --prompt-token

You can select more than one exact conversation by repeating `--conversation` and
providing every corresponding history scope. If you also select a specific thread,
use `--thread CHANNEL_ID:MESSAGE_TS:TYPE`, where TYPE is `im`, `mpim`,
`public_channel`, or `private_channel`.

The import behavior is intentionally conservative:

- Only the exact conversations or threads supplied on the command line are queried.
- The lower time bound is mandatory; an upper time bound can be added with `--latest`.
- The default is **one request per invocation**, **15 messages per page**, and a
  **60-second minimum interval** between requests. These defaults respect Slack's
  Tier 1 limit for new unlisted apps. Do not use `--verified-tier3` unless Slack has
  confirmed that your app is eligible for that tier.
- If a scan is incomplete, its checkpoint is saved locally. Repeat the same command
  after the cooldown; the next run continues from the cursor. Exit code 2 means the
  bounded scan needs another invocation, not that it failed.
- New Slack imports use a **30-day local retention TTL** by default. Expired records
  are excluded from retrieval. The database does not modify or delete Slack's source
  messages. Use `--retention-days N` to choose another TTL (1–3650 days).
  `--retain-indefinitely` disables automatic expiry and should be used only after a
  separate retention decision.
- No messages are posted, edited, deleted, reacted to, or shared by this importer.

The exact Slack rate limits depend on the app's installation and distribution category.
The conservative one-request/15-message settings are the documented limit for new
unlisted apps; see Slack's [non-Marketplace rate-limit notice](https://docs.slack.dev/changelog/2025/05/29/rate-limit-changes-for-non-marketplace-apps/)
and the [current rate-limit guide](https://docs.slack.dev/apis/web-api/rate-limits/).

## 5. Search and inspect local status

    py -3.11 -m NOVA.knowledge_intelligence.cli status
    py -3.11 -m NOVA.knowledge_intelligence.cli search "project decision"
    py -3.11 -m NOVA.knowledge_intelligence.cli search "project decision" --json

Search defaults to records requiring `owner:private`. It will not return records whose
required scopes are not supplied. The ordinary output gives excerpts and source links;
`--json` includes the full compact record payload.

## 6. Preview or apply retention cleanup

Preview only:

    py -3.11 -m NOVA.knowledge_intelligence.cli maintain

Actually purge a bounded batch:

    py -3.11 -m NOVA.knowledge_intelligence.cli maintain --apply

The maintenance command is read-only unless `--apply` is present. A purge removes
expired content and its search, vector, relationship and source indexes while keeping
a minimal record-ID tombstone to prevent stale replay. The default batch is 500 records;
the maximum can be set with `--limit` up to 10000.

## 7. Current operational boundaries

- GitHub ingestion is read-only and has a bounded live CI smoke test.
- Slack DM discovery and history import are local CLI operations and need the separate
  Slack user token created above. No Slack API token is bundled in NOVA or ChatGPT.
- Discord currently has a permission/capability catalogue, not a live data adapter.
- X currently has a catalogue only and remains disabled until separate budget, verified
  credit-balance, and spending-limit gates are supplied.
- Slack Events API signature validation and event consumption code exist, but there is
  no hosted receiver or configured Slack Request URL. Continuous push sync is not part
  of this local first operational path.
- SQLite/DPAPI snapshots are local state, not a multi-device shared database. No
  production service, scheduled background job, public webhook, or paid API is started.

## Official Slack references

- [User token types and access behavior](https://docs.slack.dev/authentication/tokens/)
- [OAuth scopes and installation](https://docs.slack.dev/authentication/installing-with-oauth/)
- [Direct-message discovery: `im:read`](https://docs.slack.dev/reference/scopes/im.read/)
- [Group-DM discovery: `mpim:read`](https://docs.slack.dev/reference/scopes/mpim.read/)
- [Direct-message history: `im:history`](https://docs.slack.dev/reference/scopes/im.history/)
- [Group-DM history: `mpim:history`](https://docs.slack.dev/reference/scopes/mpim.history/)
- [Conversation history method](https://docs.slack.dev/reference/methods/conversations.history/)
