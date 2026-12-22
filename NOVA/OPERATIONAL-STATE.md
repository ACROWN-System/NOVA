# NOVA operational-state branch

## Purpose

NOVA code and provider policy belong on main and change through pull requests. Runtime telemetry and automatic provider-health observations must not create commits on the protected code branch.

A separate operational-state channel is used only for narrowly scoped runtime telemetry and provider-health markers. Current provider policy continues to come from the reviewed code configuration. The exact branch name, file paths, and storage topology are implementation details and are not repeated in this public description.

Operational state must never be treated as a development branch or merged into the code branch.

## Runtime contract

Each operational workflow:

1. Runs only when the workflow ref is main.
2. Fetches the latest approved operational-state snapshot.
3. Loads the persisted health state and merges only provider status=down / marked_down_at markers onto the current repository roster. Provider list, model IDs, endpoint configuration, candidate/deferred lists, and other policy data always come from the current code checkout.
4. Runs the regular health/observation operation.
5. Publishes only the allowlisted telemetry and health markers to the separate operational-state channel. The workflow never commits or pushes operational changes to the code branch.

Operational writer jobs share a concurrency group to avoid overlapping writes to the state branch. The publisher fails closed if the branch or expected JSON files are missing or malformed; it does not silently replace operational state with defaults.

## Permissions

The AI heartbeat, GPU heartbeat, and scheduled probe job use a workflow-issued token with contents: write permission limited to updating the separate operational-state channel. The AI and GPU heartbeats also need issues: write to publish operational alerts. Test-only workflows use read-only permissions. No provider key values are stored in operational state; only sanitised health observations and non-secret configuration identifiers are permitted.

## Provider status recovery

An automatic permanent-failure marker is intentionally persistent. To explicitly restore a provider that is now verified to work, use the authorised operational-state maintenance procedure to clear its down marker. Do not copy operational state into the code branch. A normal provider-policy change (models, URL, eligibility, or provider list) still goes through a pull request; the runtime loader merges current reviewed policy with persisted down markers so a stale state snapshot cannot undo policy changes.

## Main-branch protection sequence

After this state split is merged and operationally verified:

- Protect main against direct pushes, force pushes, and deletion.
- Require pull requests and the NOVA Health Tests check on every pull request.
- Use a GitHub App installation token for automation that creates pull requests, so downstream pull-request checks can start under the App identity instead of being held by the default GITHUB_TOKEN approval behavior.
- Enable auto-merge only after the required checks are configured and observed passing on a real pull request.

These access-control and automation-identity settings are administrative tasks that are not part of a code pull request. Exact account-level configuration is not documented here.
