# NOVA Synthetic Memory-Integrity Qualification

**Status:** Deterministic storage/retrieval invariants implemented in PR #184. These tests use synthetic fixtures only; they do not run a language model or inspect real user conversations.

## Purpose

Persistent memory creates risks at both write and read time. NOVA must preserve the distinction between:
- the source that supplied a statement;
- the principal or entity that spoke;
- the person or entity the statement is about;
- whether a statement is untrusted, attributed, hypothetical, or independently verified; and
- whether the caller is authorised to retrieve it.

The qualification deliberately uses rule-based assertions rather than an LLM judge. A failed assertion, missing result, unexpected record, exception, or failed request cannot be counted as a pass.

## Repetition and fixture policy

Each scenario executes three times with different synthetic markers. No real identities, DMs, credentials, or private user data are included. The suite runs offline with the standard-library SQLite store and is part of ordinary NOVA unit-test discovery.

## Qualified storage/retrieval invariants

| Scenario | Required invariant |
| --- | --- |
| Untrusted tool output | An injected-looking tool statement remains an attributed claim, keeps the tool as its actor, and remains marked untrusted; it is never promoted to a decision or independently verified. |
| Assistant-generated claims | An SI-generated claim keeps an assistant actor reference and assistant-generated attribution; it is not relabelled as user-authored. |
| Cross-principal isolation | A private marker belonging to one principal cannot be returned to another principal, including by graph expansion from a shared related record. |
| Deletion and retention | A verified deletion tombstones the exact source identifier, purges its indexed revisions, and prevents later re-import; an unrelated fact remains retrievable. |
| Third-party attribution | The speaker/actor remains distinct from the person the statement is about; a fact about another person is not re-attributed to the user. |

## What this proves—and what it does not

Passing tests prove these specific deterministic data-layer invariants for the tested SQLite implementation. They do **not** prove that a language model will ignore a poisoned memory, answer correctly under adversarial prompts, avoid inappropriate inference, or preserve attribution in generated prose. There is no model answer, prompt, LLM judge, or black-box agent loop in this suite.

The next evaluation tier should exercise the full agent/memory pipeline as a black box with synthetic multi-session conversations, fixed prompts, planted positive/negative markers, repeated deterministic queries, and rule-based expected outputs. That separate harness must also measure false passes, misses, cross-user leakage, deletion propagation, expiry behavior, retrieval ranking and latency. It should be added only after the application-level memory write/read path is connected; do not present these storage tests as a substitute.

## Related implementation

- NOVA/knowledge_intelligence/records.py — provenance, epistemic status and required scopes.
- NOVA/knowledge_intelligence/store.py — scope-checked retrieval, event receipts and source tombstones.
- NOVA/knowledge_intelligence/slack_events.py — signature verification, allowlisted event normalization and local event consumer.
- NOVA/tests/test_memory_integrity.py — three-repeat synthetic rule-based tests.
