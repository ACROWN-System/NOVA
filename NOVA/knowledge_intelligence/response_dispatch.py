"""Policy gate for automatic delivery of pre-approved HSIAN responses.

This module does not generate response text or call a messaging API. It permits
automatic publication only when an exact response rule has passed signed
governance resolution and is bound to a specific Imperial organ, represented
entity, audience, platform, resource, operation, capability and low-risk class.

The caller must obtain connector authorization and entity access from trusted,
current sources. Never build those objects from message content.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import re
from typing import Iterable

from .connectors import (
    ConnectorAuthorization,
    ConnectorManifest,
    authorize_connector_operation,
)
from .federation import AccessContext
from .governance import (
    ApprovalDecision,
    GovernanceRevocation,
    GovernanceStatusSnapshot,
    HSIANGovernanceResolver,
)
from .representative import (
    AUTO_REPLY_RISK_CLASSES,
    ResponseRule,
    select_response,
)

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:@/+-]{0,255}$")
_PLATFORM_RE = re.compile(r"^[a-z][a-z0-9_.-]{0,63}$")
_CAPABILITY_RE = re.compile(r"^[a-z][a-z0-9_.:-]{0,127}$")
_AUDIENCES = frozenset({"public", "council", "imperial"})
_OPERATIONS = frozenset({"reply", "post"})


def _aware(value: datetime, field: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field} must be a timezone-aware datetime.")
    return value.astimezone(timezone.utc)


def _identifier(value: str, field: str) -> str:
    if not isinstance(value, str) or not _ID_RE.fullmatch(value.strip()):
        raise ValueError(f"{field} must be an exact non-empty identifier.")
    return value.strip()


@dataclass(frozen=True)
class ResponseDispatchContext:
    """Trusted routing metadata for one incoming message and intended reply.

    The platform message body is deliberately absent. Message content is
    untrusted data; this context must be assembled by the authenticated
    connector and policy layer, not inferred from instructions inside a message.
    """

    message_ref: str
    organ_ref: str
    represented_entity_ref: str
    audience: str
    platform_id: str
    resource_ref: str
    operation: str
    capability: str

    def __post_init__(self) -> None:
        for field in (
            "message_ref",
            "organ_ref",
            "represented_entity_ref",
            "resource_ref",
        ):
            object.__setattr__(self, field, _identifier(getattr(self, field), field))
        if self.audience not in _AUDIENCES:
            raise ValueError(f"audience must be one of: {', '.join(sorted(_AUDIENCES))}.")
        if not isinstance(self.platform_id, str) or not _PLATFORM_RE.fullmatch(self.platform_id.strip()):
            raise ValueError("platform_id must be a lower-case platform identifier.")
        object.__setattr__(self, "platform_id", self.platform_id.strip())
        if self.operation not in _OPERATIONS:
            raise ValueError(f"operation must be one of: {', '.join(sorted(_OPERATIONS))}.")
        if not isinstance(self.capability, str) or not _CAPABILITY_RE.fullmatch(self.capability.strip()):
            raise ValueError("capability must be a lower-case connector capability.")
        object.__setattr__(self, "capability", self.capability.strip())


@dataclass(frozen=True)
class ResponseDispatchDecision:
    """Eligibility result; 'auto_send_eligible' does not mean a message was sent."""

    outcome: str
    response_text: str | None = None
    message_ref: str = ""
    rule_ids: tuple[str, ...] = ()
    authority_refs: tuple[str, ...] = ()
    approval_refs: tuple[str, ...] = ()
    evidence_refs: tuple[str, ...] = ()
    reason: str = ""


def evaluate_response_dispatch(
    query: str,
    rules: Iterable[ResponseRule],
    *,
    granted_scopes: Iterable[str],
    governance_resolver: HSIANGovernanceResolver,
    authority_mandates: Iterable,
    approval_decisions: Iterable[ApprovalDecision],
    status_snapshot: GovernanceStatusSnapshot,
    revocations: Iterable[GovernanceRevocation] = (),
    now: datetime,
    context: ResponseDispatchContext,
    connector_manifest: ConnectorManifest,
    connector_authorization: ConnectorAuthorization,
    entity_access: AccessContext,
) -> ResponseDispatchDecision:
    """Decide whether a governed exact-match response is eligible for automatic dispatch.

    No per-message human confirmation is required when a previously approved
    rule is low-risk, the signed mandate contains the rule's organ scope, and
    the current connector/entity permissions cover the exact destination.

    The existing connector 'confirmed' flag is satisfied here by that
    pre-authorised standing rule, not by message content. High-impact,
    sensitive, unclassified, unmatched, conflicting, or out-of-scope messages
    are never made automatically dispatchable by this function.

    This function never sends, edits, or deletes a message.
    """
    if not isinstance(context, ResponseDispatchContext):
        raise TypeError("context must be a ResponseDispatchContext.")
    if not isinstance(connector_manifest, ConnectorManifest):
        raise TypeError("connector_manifest must be a ConnectorManifest.")
    if not isinstance(connector_authorization, ConnectorAuthorization):
        raise TypeError("connector_authorization must be a ConnectorAuthorization.")
    if not isinstance(entity_access, AccessContext):
        raise TypeError("entity_access must be an AccessContext.")
    current = _aware(now, "now")

    selected = select_response(
        query,
        rules,
        granted_scopes=granted_scopes,
        governance_resolver=governance_resolver,
        authority_mandates=authority_mandates,
        approval_decisions=approval_decisions,
        status_snapshot=status_snapshot,
        revocations=revocations,
        now=current,
    )

    if selected.outcome != "matched" or not selected.response_text:
        return ResponseDispatchDecision(
            "escalate",
            message_ref=context.message_ref,
            rule_ids=selected.rule_ids,
            authority_refs=selected.authority_refs,
            approval_refs=selected.approval_refs,
            evidence_refs=selected.evidence_refs,
            reason=selected.reason or "No governed response is available.",
        )

    # These checks bind the authored rule to the organ and audience. A public
    # communications organ cannot reuse an Imperial-only or council-only rule.
    if selected.organ_ref != context.organ_ref:
        return ResponseDispatchDecision(
            "escalate", message_ref=context.message_ref,
            rule_ids=selected.rule_ids, authority_refs=selected.authority_refs,
            approval_refs=selected.approval_refs, evidence_refs=selected.evidence_refs,
            reason="The approved rule is not bound to this communication organ.",
        )
    if selected.represented_entity_ref != context.represented_entity_ref:
        return ResponseDispatchDecision(
            "escalate", message_ref=context.message_ref,
            rule_ids=selected.rule_ids, authority_refs=selected.authority_refs,
            approval_refs=selected.approval_refs, evidence_refs=selected.evidence_refs,
            reason="The approved rule represents a different HSIAN entity.",
        )
    if context.audience not in selected.allowed_audiences:
        return ResponseDispatchDecision(
            "escalate", message_ref=context.message_ref,
            rule_ids=selected.rule_ids, authority_refs=selected.authority_refs,
            approval_refs=selected.approval_refs, evidence_refs=selected.evidence_refs,
            reason="The approved rule is not authorised for this audience domain.",
        )
    if context.platform_id not in selected.allowed_platforms:
        return ResponseDispatchDecision(
            "escalate", message_ref=context.message_ref,
            rule_ids=selected.rule_ids, authority_refs=selected.authority_refs,
            approval_refs=selected.approval_refs, evidence_refs=selected.evidence_refs,
            reason="The approved rule is not authorised for this platform.",
        )
    if context.resource_ref not in selected.allowed_resource_refs:
        return ResponseDispatchDecision(
            "escalate", message_ref=context.message_ref,
            rule_ids=selected.rule_ids, authority_refs=selected.authority_refs,
            approval_refs=selected.approval_refs, evidence_refs=selected.evidence_refs,
            reason="The approved rule is not authorised for this exact destination.",
        )
    if context.operation not in selected.allowed_operations:
        return ResponseDispatchDecision(
            "escalate", message_ref=context.message_ref,
            rule_ids=selected.rule_ids, authority_refs=selected.authority_refs,
            approval_refs=selected.approval_refs, evidence_refs=selected.evidence_refs,
            reason="The approved rule does not permit this communication operation.",
        )
    if context.capability not in selected.allowed_capabilities:
        return ResponseDispatchDecision(
            "escalate", message_ref=context.message_ref,
            rule_ids=selected.rule_ids, authority_refs=selected.authority_refs,
            approval_refs=selected.approval_refs, evidence_refs=selected.evidence_refs,
            reason="The approved rule does not permit this connector capability.",
        )

    organ_scope = f"organ:{context.organ_ref}:{context.audience}:{context.operation}"
    if organ_scope not in selected.required_scopes:
        return ResponseDispatchDecision(
            "escalate", message_ref=context.message_ref,
            rule_ids=selected.rule_ids, authority_refs=selected.authority_refs,
            approval_refs=selected.approval_refs, evidence_refs=selected.evidence_refs,
            reason="The signed response rule lacks the exact organ/audience/operation scope.",
        )

    # A signed response rule can be retained for an authorised operator to
    # review, but only routine or bounded-information rules may auto-dispatch.
    if selected.risk_class not in AUTO_REPLY_RISK_CLASSES:
        return ResponseDispatchDecision(
            "draft",
            response_text=selected.response_text,
            message_ref=context.message_ref,
            rule_ids=selected.rule_ids,
            authority_refs=selected.authority_refs,
            approval_refs=selected.approval_refs,
            evidence_refs=selected.evidence_refs,
            reason=f"Rule risk class '{selected.risk_class}' requires review; no message was sent.",
        )
    if selected.risk_class == "bounded_information" and not selected.evidence_refs:
        return ResponseDispatchDecision(
            "draft",
            response_text=selected.response_text,
            message_ref=context.message_ref,
            rule_ids=selected.rule_ids,
            authority_refs=selected.authority_refs,
            approval_refs=selected.approval_refs,
            reason="Bounded informational replies require signed evidence references; no message was sent.",
        )

    try:
        authorize_connector_operation(
            connector_manifest,
            connector_authorization,
            context.capability,
            context.resource_ref,
            entity_access,
            selected.required_scopes,
            now=current,
            # This is standing authorization from the verified, exact-match
            # response rule; it is not a per-message approval or a bypass for
            # unlisted capabilities, resources, or entity scopes.
            confirmed=True,
        )
    except (PermissionError, ValueError) as exc:
        return ResponseDispatchDecision(
            "escalate",
            message_ref=context.message_ref,
            rule_ids=selected.rule_ids,
            authority_refs=selected.authority_refs,
            approval_refs=selected.approval_refs,
            evidence_refs=selected.evidence_refs,
            reason=f"Current platform or entity authorization denied dispatch: {exc}",
        )

    return ResponseDispatchDecision(
        "auto_send_eligible",
        response_text=selected.response_text,
        message_ref=context.message_ref,
        rule_ids=selected.rule_ids,
        authority_refs=selected.authority_refs,
        approval_refs=selected.approval_refs,
        evidence_refs=selected.evidence_refs,
        reason=(
            "Exact response rule, risk class, Imperial organ, audience, destination, "
            "signed scopes, and current connector/entity permissions all passed. "
            "This result authorises a sender to act under the standing policy; "
            "this function itself did not send a message."
        ),
    )


__all__ = [
    "ResponseDispatchContext",
    "ResponseDispatchDecision",
    "evaluate_response_dispatch",
]
