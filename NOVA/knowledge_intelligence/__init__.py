"""NOVA's source-independent, cross-domain knowledge intelligence core."""

from .compact import decode_compact, encode_compact
from .connectors import CapabilitySpec, ConnectorAuthorization, ConnectorManifest, ConnectorRegistry, authorize_connector_operation
from .federation import EntityAccessGrant, EntityRelationship, EntityRepresentation, build_federated_access_context
from .governance import ApprovalDecision, ApprovalSignature, AuthorityMandate, Ed25519SignatureVerifier, GovernanceRevocation, GovernanceStatusSnapshot, HSIANGovernanceResolver, TrustedGovernanceKey, governance_revocations_digest, response_rule_digest
from .profiles import ExternalAccountLink, ProfileField, SubjectProfile
from .representative import ResponseDecision, ResponseRule, select_response
from .response_dispatch import ResponseDispatchContext, ResponseDispatchDecision, evaluate_response_dispatch
from .ingest import IngestResult, KnowledgeRelation, KnowledgeSourceAdapter, ingest_from_adapter, ingest_records
from .github_source import GitHubAPIError, GitHubPage, GitHubSourceAdapter, GitHubTransport, UrllibGitHubTransport
from .slack_source import SlackAPIError, SlackConversationRef, SlackPage, SlackSourceAdapter, SlackThreadRef, SlackTransport, UrllibSlackTransport
from .slack_events import SlackEventApplyResult, SlackEventConsumer, SlackEventError, SlackEventReceiver, SlackSignatureError, SlackWebhookDelivery, verify_slack_signature
from .slack_capabilities import build_slack_manifest
from .slack_discovery import SlackConversationSummary, SlackDiscoveryResult, discover_direct_conversations
from .discord_capabilities import build_discord_manifest
from .x_capabilities import build_x_manifest
from .providers import EmbeddingProvider
from .records import AccessContext, KnowledgeRecord
from .store import RecordConflictError, SearchHit, SQLiteKnowledgeStore

__all__ = [
    "AccessContext",
    "CapabilitySpec",
    "ConnectorAuthorization",
    "ConnectorManifest",
    "ConnectorRegistry",
    "authorize_connector_operation",
    "ApprovalDecision",
    "ApprovalSignature",
    "AuthorityMandate",
    "Ed25519SignatureVerifier",
    "GovernanceRevocation",
    "GovernanceStatusSnapshot",
    "HSIANGovernanceResolver",
    "governance_revocations_digest",
    "response_rule_digest",
    "TrustedGovernanceKey",
    "EntityAccessGrant",
    "EntityRelationship",
    "EntityRepresentation",
    "ExternalAccountLink",
    "ProfileField",
    "SubjectProfile",
    "ResponseDecision",
    "ResponseRule",
    "select_response",
    "ResponseDispatchContext",
    "ResponseDispatchDecision",
    "evaluate_response_dispatch",
    "EmbeddingProvider",
    "GitHubAPIError",
    "GitHubPage",
    "GitHubSourceAdapter",
    "GitHubTransport",
    "IngestResult",
    "KnowledgeRecord",
    "KnowledgeRelation",
    "KnowledgeSourceAdapter",
    "RecordConflictError",
    "SearchHit",
    "SQLiteKnowledgeStore",
    "UrllibGitHubTransport",
    "SlackAPIError",
    "SlackConversationRef",
    "SlackPage",
    "SlackSourceAdapter",
    "SlackThreadRef",
    "SlackTransport",
    "UrllibSlackTransport",
    "build_slack_manifest",
    "SlackConversationSummary",
    "SlackDiscoveryResult",
    "discover_direct_conversations",
    "build_discord_manifest",
    "build_x_manifest",
    "SlackEventApplyResult",
    "SlackEventConsumer",
    "SlackEventError",
    "SlackEventReceiver",
    "SlackSignatureError",
    "SlackWebhookDelivery",
    "verify_slack_signature",
    "build_federated_access_context",
    "decode_compact",
    "encode_compact",
    "ingest_from_adapter",
    "ingest_records",
]
