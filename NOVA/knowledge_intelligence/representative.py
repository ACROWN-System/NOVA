"""Deterministic, bounded response selection for HSIAN-authorised communications.

This module selects pre-authored responses; it does not generate positions,
paraphrase answers, or represent NOVA as an independent speaker.

The caller must obtain authority and approval references from a separately
verified governance resolver. This module checks those references; it does
not itself establish who may approve a position.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import re
from typing import Iterable


MAX_TRIGGER_PHRASES = 32
MAX_RESPONSE_BYTES = 4096
MAX_QUERY_BYTES = 2048


def _aware(value: datetime, field: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field} must be a timezone-aware datetime.")
    return value.astimezone(timezone.utc)


def _normalise(value: str, field: str, max_bytes: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string.")
    if len(value.encode("utf-8")) > max_bytes:
        raise ValueError(f"{field} exceeds the {max_bytes}-byte limit.")
    return re.sub(r"\\s+", " ", value).strip().casefold()


def _references(values: Iterable[str], field: str) -> frozenset[str]:
    if isinstance(values, (str, bytes)):
        raise ValueError(f"{field} must be a collection of reference strings.")
    try:
        result = frozenset(values)
    except TypeError as exc:
        raise ValueError(f"{field} must be a collection of reference strings.") from exc
    if any(not isinstance(item, str) or not item.strip() for item in result):
        raise ValueError(f"{field} must contain only non-empty reference strings.")
    return result


@dataclass(frozen=True)
class ResponseRule:
    """A pre-authored response with explicit provenance and bounded authority."""

    rule_id: str
    trigger_phrases: tuple[str, ...]
    response_text: str
    authority_ref: str
    approval_ref: str
    required_scopes: tuple[str, ...] = ("owner:private",)
    status: str = "approved"
    effective_at: datetime | None = None
    expires_at: datetime | None = None

    def __post_init__(self) -> None:
        for name in ("rule_id", "authority_ref", "approval_ref"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a non-empty string.")
        if self.status != "approved":
            raise ValueError("Only explicitly approved response rules may be constructed.")
        if not isinstance(self.trigger_phrases, tuple) or not 1 <= len(self.trigger_phrases) <= MAX_TRIGGER_PHRASES:
            raise ValueError(f"trigger_phrases must be a tuple of 1 to {MAX_TRIGGER_PHRASES} phrases.")
        normalised = tuple(_normalise(item, "trigger phrase", MAX_QUERY_BYTES) for item in self.trigger_phrases)
        if len(set(normalised)) != len(normalised):
            raise ValueError("trigger_phrases must be unique after normalisation.")
        object.__setattr__(self, "trigger_phrases", normalised)
        if not isinstance(self.response_text, str) or not self.response_text.strip():
            raise ValueError("response_text must be a non-empty pre-authored response.")
        if len(self.response_text.encode("utf-8")) > MAX_RESPONSE_BYTES:
            raise ValueError(f"response_text exceeds the {MAX_RESPONSE_BYTES}-byte limit.")
        if not isinstance(self.required_scopes, tuple) or not self.required_scopes:
            raise ValueError("required_scopes must be a non-empty tuple.")
        if any(not isinstance(scope, str) or not scope.strip() for scope in self.required_scopes):
            raise ValueError("required_scopes must contain non-empty strings.")
        if self.effective_at is not None:
            object.__setattr__(self, "effective_at", _aware(self.effective_at, "effective_at"))
        if self.expires_at is not None:
            object.__setattr__(self, "expires_at", _aware(self.expires_at, "expires_at"))
        if self.effective_at and self.expires_at and self.expires_at <= self.effective_at:
            raise ValueError("expires_at must be later than effective_at.")


@dataclass(frozen=True)
class ResponseDecision:
    outcome: str
    response_text: str | None = None
    rule_ids: tuple[str, ...] = ()
    authority_refs: tuple[str, ...] = ()
    approval_refs: tuple[str, ...] = ()
    reason: str = ""


def select_response(
    query: str,
    rules: Iterable[ResponseRule],
    *,
    granted_scopes: Iterable[str],
    authorised_authority_refs: Iterable[str],
    approved_decision_refs: Iterable[str],
    now: datetime,
) -> ResponseDecision:
    """Return an exact-match approved response, or fail closed to escalation.

    Authority/approval references must come from a separately verified
    governance resolver. No fuzzy matching, inferred authority, generated
    wording, or side effects occur here.
    """
    normalised_query = _normalise(query, "query", MAX_QUERY_BYTES)
    current = _aware(now, "now")
    scopes = _references(granted_scopes, "granted_scopes")
    authorities = _references(authorised_authority_refs, "authorised_authority_refs")
    approvals = _references(approved_decision_refs, "approved_decision_refs")
    matches: list[ResponseRule] = []
    for rule in rules:
        if not isinstance(rule, ResponseRule):
            raise ValueError("rules must contain only ResponseRule instances.")
        if rule.authority_ref not in authorities or rule.approval_ref not in approvals:
            continue
        if not set(rule.required_scopes).issubset(scopes):
            continue
        if rule.effective_at is not None and current < rule.effective_at:
            continue
        if rule.expires_at is not None and current >= rule.expires_at:
            continue
        if normalised_query in rule.trigger_phrases:
            matches.append(rule)

    if not matches:
        return ResponseDecision(
            "escalate",
            reason="No exact-match rule has current scope, authority, and approval.",
        )
    responses = {rule.response_text for rule in matches}
    ids = tuple(sorted(rule.rule_id for rule in matches))
    authority_ids = tuple(sorted({rule.authority_ref for rule in matches}))
    approval_ids = tuple(sorted({rule.approval_ref for rule in matches}))
    if len(responses) != 1:
        return ResponseDecision(
            "escalate",
            rule_ids=ids,
            authority_refs=authority_ids,
            approval_refs=approval_ids,
            reason="Conflicting authorised rules match the same query.",
        )
    return ResponseDecision(
        "matched",
        response_text=next(iter(responses)),
        rule_ids=ids,
        authority_refs=authority_ids,
        approval_refs=approval_ids,
        reason="Exact approved response selected; wording is unchanged.",
    )
