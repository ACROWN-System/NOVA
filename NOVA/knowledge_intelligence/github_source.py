"""Read-only, incremental GitHub REST source adapter for NOVA knowledge records.

The adapter reads repository issues (including PR summaries), issue discussion
comments, and inline PR review comments. It never writes to GitHub. Original
text is retained only as a bounded excerpt; source URLs and hashes preserve
traceability to the complete source.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
import re
from typing import Any, Iterable, Mapping, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urljoin, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .ingest import KnowledgeRelation
from .records import AccessContext, KnowledgeRecord


API_BASE = "https://api.github.com"
API_VERSION = "2026-03-10"
CHECKPOINT_SCHEMA = 2
MAX_CHECKPOINT_BYTES = 32 * 1024
DEFAULT_MAX_RESPONSE_BYTES = 8 * 1024 * 1024
_LINK_RE = re.compile(r'<([^>]+)>\s*;\s*rel="([^"]+)"', re.IGNORECASE)
_REPO_PART_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")
_ISSUE_API_PATH_RE = re.compile(r"^/repos/([^/]+)/([^/]+)/issues/([0-9]+)$", re.IGNORECASE)
_PULL_API_PATH_RE = re.compile(r"^/repos/([^/]+)/([^/]+)/pulls/([0-9]+)$", re.IGNORECASE)
_LABEL_RE = re.compile(r"[^a-z0-9]+")


class GitHubAPIError(RuntimeError):
    """Sanitized GitHub API failure. Response bodies and credentials are not retained."""

    def __init__(
        self,
        status: int,
        *,
        retry_after: str | None = None,
        rate_limit_reset: str | None = None,
    ) -> None:
        self.status = status
        self.retry_after = retry_after
        self.rate_limit_reset = rate_limit_reset
        detail = f"GitHub REST API returned HTTP {status}."
        if retry_after:
            detail += " Respect the Retry-After header before retrying."
        elif rate_limit_reset:
            detail += " Respect the X-RateLimit-Reset time before retrying."
        elif status in (403, 429):
            detail += " Stop requests and inspect rate-limit or permission state; the adapter does not retry automatically."
        super().__init__(detail)


@dataclass(frozen=True)
class GitHubPage:
    items: list[dict[str, Any]]
    headers: Mapping[str, str]


class GitHubTransport(Protocol):
    def get(self, url: str) -> GitHubPage:
        """Perform one authorized, read-only GET against api.github.com."""
        ...


class _SameHostRedirectHandler(HTTPRedirectHandler):
    """Permit GitHub API redirects only when the destination remains on api.github.com."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urlparse(newurl)
        if (
            parsed.scheme != "https"
            or parsed.hostname != "api.github.com"
            or parsed.port not in (None, 443)
            or parsed.username is not None
            or parsed.password is not None
            or parsed.fragment
        ):
            raise HTTPError(req.full_url, code, "Blocked non-GitHub API redirect", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class UrllibGitHubTransport:
    """Small standard-library GET client; token is supplied by the caller."""

    def __init__(
        self,
        token: str | None = None,
        timeout_seconds: float = 20.0,
        max_response_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
    ) -> None:
        if token is not None and (not isinstance(token, str) or not token.strip()):
            raise ValueError("token must be None or a non-empty string.")
        if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float)) or timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be a positive number.")
        if isinstance(max_response_bytes, bool) or not isinstance(max_response_bytes, int) or max_response_bytes < 1024:
            raise ValueError("max_response_bytes must be an integer of at least 1024.")
        self._token = token.strip() if token else None
        self._timeout = float(timeout_seconds)
        self._max_response_bytes = max_response_bytes
        self._opener = build_opener(_SameHostRedirectHandler())

    @classmethod
    def from_environment(
        cls,
        timeout_seconds: float = 20.0,
        max_response_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
    ) -> "UrllibGitHubTransport":
        """Opt-in environment lookup; no token is read unless this method is called."""
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        return cls(
            token=token,
            timeout_seconds=timeout_seconds,
            max_response_bytes=max_response_bytes,
        )

    def get(self, url: str) -> GitHubPage:
        parsed = urlparse(url)
        if (
            parsed.scheme != "https"
            or parsed.hostname != "api.github.com"
            or parsed.port not in (None, 443)
            or parsed.username is not None
            or parsed.password is not None
            or parsed.fragment
        ):
            raise ValueError("Only HTTPS api.github.com REST URLs are permitted.")

        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": API_VERSION,
            "User-Agent": "NOVA-Knowledge-Intelligence/1.0",
        }
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"

        request = Request(url, headers=headers, method="GET")
        try:
            with self._opener.open(request, timeout=self._timeout) as response:
                raw = response.read(self._max_response_bytes + 1)
                if len(raw) > self._max_response_bytes:
                    raise RuntimeError("GitHub REST API response exceeded the configured byte limit.")
                response_headers = {key.lower(): value for key, value in response.headers.items()}
        except HTTPError as exc:
            response_headers = {key.lower(): value for key, value in (exc.headers.items() if exc.headers else [])}
            raise GitHubAPIError(
                exc.code,
                retry_after=response_headers.get("retry-after"),
                rate_limit_reset=response_headers.get("x-ratelimit-reset"),
            ) from None
        except URLError as exc:
            # Do not expose a potentially credential-bearing URL or raw exception text.
            raise RuntimeError(f"GitHub REST transport failed ({type(exc.reason).__name__}).") from None

        try:
            payload = json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError, RecursionError):
            raise RuntimeError("GitHub REST API returned an invalid JSON response.") from None
        if not isinstance(payload, list) or any(not isinstance(item, dict) for item in payload):
            raise RuntimeError("GitHub REST API returned an unexpected response shape.")
        return GitHubPage(items=payload, headers=response_headers)


def _parse_iso(value: Any, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"GitHub source record is missing {field}.")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"GitHub source record has an invalid {field}.") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"GitHub source record {field} must include a timezone.")
    return parsed.astimezone(timezone.utc)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _json_digest(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _body_fields(body: Any, *, stored_limit: int, excerpt_limit: int) -> dict[str, Any]:
    if body is None:
        body = ""
    if not isinstance(body, str):
        raise ValueError("GitHub source body must be text or null.")
    encoded = body.encode("utf-8")
    digest = hashlib.sha256(encoded).hexdigest()
    truncated = len(encoded) > stored_limit
    excerpt_bytes = encoded[:excerpt_limit] if truncated else encoded
    excerpt = excerpt_bytes.decode("utf-8", errors="ignore")
    return {
        "body_excerpt": excerpt,
        "body_sha256": digest,
        "body_char_count": len(body),
        "body_byte_count": len(encoded),
        "body_truncated": truncated,
    }


def _actor_ref(user: Any) -> str | None:
    if user is None:
        return None
    if not isinstance(user, dict):
        raise ValueError("GitHub author field has an invalid shape.")
    user_id = user.get("id")
    if isinstance(user_id, int) and not isinstance(user_id, bool) and user_id > 0:
        return f"github:user:{user_id}"
    login = user.get("login")
    if isinstance(login, str) and login.strip():
        return f"github:login:{login.strip().casefold()}"
    return None


def _actor_login(user: Any) -> str | None:
    if user is None:
        return None
    if not isinstance(user, dict):
        raise ValueError("GitHub author field has an invalid shape.")
    login = user.get("login")
    return login.strip()[:100] if isinstance(login, str) and login.strip() else None


def _label_tags(labels: Any) -> tuple[str, ...]:
    if labels is None:
        return ()
    if not isinstance(labels, list):
        raise ValueError("GitHub labels field has an invalid shape.")
    result: list[str] = []
    for item in labels:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            continue
        slug = _LABEL_RE.sub("-", item["name"].strip().casefold()).strip("-")
        if slug:
            tag = f"label-{slug[:110]}"
            if tag not in result:
                result.append(tag)
    return tuple(sorted(result))


class _DuplicateCheckpointKey(ValueError):
    pass


def _checkpoint_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateCheckpointKey("GitHub checkpoint contains duplicate JSON keys.")
        result[key] = value
    return result


def _parse_checkpoint(
    checkpoint: str | None, repository: str
) -> tuple[dict[str, str], dict[str, dict[str, str]]]:
    if checkpoint is None:
        return {}, {}
    if not isinstance(checkpoint, str) or not checkpoint.strip():
        raise ValueError("checkpoint must be None or a non-empty JSON string.")
    if len(checkpoint.encode("utf-8")) > MAX_CHECKPOINT_BYTES:
        raise ValueError(f"GitHub checkpoint exceeds the {MAX_CHECKPOINT_BYTES}-byte limit.")
    try:
        payload = json.loads(checkpoint, object_pairs_hook=_checkpoint_object)
    except _DuplicateCheckpointKey:
        raise
    except (json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("GitHub checkpoint is not valid JSON.") from exc
    version = payload.get("schema_version") if isinstance(payload, dict) else None
    if (
        not isinstance(payload, dict)
        or type(version) is not int
        or version not in (1, CHECKPOINT_SCHEMA)
        or payload.get("repository") != repository
        or not isinstance(payload.get("streams"), dict)
        or set(payload) - {"schema_version", "repository", "streams", "continuations"}
    ):
        raise ValueError("GitHub checkpoint schema or repository does not match this adapter.")

    allowed = {"issues", "issue_comments", "review_comments"}
    streams: dict[str, str] = {}
    for name, value in payload["streams"].items():
        if name not in allowed:
            raise ValueError("GitHub checkpoint contains an unknown stream.")
        parsed = _parse_iso(value, f"checkpoint {name}")
        streams[name] = _iso(parsed)

    continuations: dict[str, dict[str, str]] = {}
    raw_continuations = payload.get("continuations", {})
    if version == 1 and raw_continuations:
        raise ValueError("Version 1 checkpoints cannot contain continuation cursors.")
    if not isinstance(raw_continuations, dict):
        raise ValueError("GitHub checkpoint continuations must be an object.")
    allowed_cursors = {"page", "after", "before", "since"}
    for name, cursor in raw_continuations.items():
        if name not in allowed or not isinstance(cursor, dict) or not cursor:
            raise ValueError("GitHub checkpoint contains an invalid continuation stream.")
        if set(cursor) - allowed_cursors:
            raise ValueError("GitHub checkpoint contains an unknown continuation cursor.")
        if "after" in cursor and "before" in cursor:
            raise ValueError("GitHub checkpoint cannot contain both after and before cursors.")
        normalized: dict[str, str] = {}
        if "page" in cursor:
            value = cursor["page"]
            if not isinstance(value, str) or len(value) > 12 or not value.isdigit() or int(value) < 2:
                raise ValueError("GitHub checkpoint page cursor must be a page number of at least 2.")
            normalized["page"] = value
        for key in ("after", "before"):
            if key in cursor:
                value = cursor[key]
                if (
                    not isinstance(value, str)
                    or not value
                    or len(value.encode("utf-8")) > 4096
                    or any(ord(character) < 32 or ord(character) == 127 for character in value)
                ):
                    raise ValueError(f"GitHub checkpoint {key} cursor is invalid.")
                normalized[key] = value
        if "since" in cursor:
            normalized["since"] = _iso(_parse_iso(cursor["since"], "checkpoint since cursor"))
        continuations[name] = normalized

    return streams, continuations


def _parse_next_link(header: str | None) -> str | None:
    if not header:
        return None
    for url, relation in _LINK_RE.findall(header):
        if relation.casefold() == "next":
            return url
    return None


def _cursor_params(url: str) -> dict[str, str]:
    try:
        query = parse_qs(urlparse(url).query, keep_blank_values=True, strict_parsing=True)
    except ValueError as exc:
        raise ValueError("GitHub pagination URL contains an invalid query.") from exc
    if any(len(values) != 1 for values in query.values()):
        raise ValueError("GitHub pagination URL contains duplicate query parameters.")
    cursors = {
        key: query[key][0]
        for key in ("page", "after", "before")
        if key in query
    }
    if "after" in cursors and "before" in cursors:
        raise ValueError("GitHub pagination URL cannot contain both after and before cursors.")
    if not cursors and "since" in query:
        cursors["since"] = query["since"][0]
    if not cursors:
        raise ValueError("GitHub pagination URL does not contain a resumable cursor.")
    return cursors


class GitHubSourceAdapter:
    """Read-only repository adapter with independent incremental stream cursors.

    Checkpoints are versioned JSON strings with independent stream watermarks
    and, when a page cap is reached, a validated continuation cursor. Incomplete
    streams keep their prior watermark until the final page is ingested. A short
    overlap reduces timestamp-boundary misses; record identities make repeated
    reads idempotent. Schema-1 timestamp-only checkpoints remain supported.
    """

    source_platform = "github"

    def __init__(
        self,
        repository_full_name: str,
        *,
        transport: GitHubTransport | None = None,
        required_scopes: tuple[str, ...] = ("owner:private",),
        domain: str = "software-development",
        max_pages_per_stream: int = 20,
        stored_body_limit: int = 5_000,
        excerpt_limit: int = 1_200,
        checkpoint_overlap_seconds: int = 300,
        now_factory=None,
    ) -> None:
        if not isinstance(repository_full_name, str) or repository_full_name.count("/") != 1:
            raise ValueError("repository_full_name must use owner/repository form.")
        owner, repo = repository_full_name.split("/")
        if not _REPO_PART_RE.fullmatch(owner) or not _REPO_PART_RE.fullmatch(repo):
            raise ValueError("repository_full_name contains an invalid owner or repository.")
        if not required_scopes or any(not isinstance(scope, str) or not scope.strip() for scope in required_scopes):
            raise ValueError("required_scopes must contain at least one non-empty scope.")
        if not isinstance(domain, str) or not _REPO_PART_RE.fullmatch(domain):
            raise ValueError("domain must be a simple non-empty tag.")
        if isinstance(max_pages_per_stream, bool) or not isinstance(max_pages_per_stream, int) or max_pages_per_stream < 1:
            raise ValueError("max_pages_per_stream must be a positive integer.")
        if isinstance(stored_body_limit, bool) or not isinstance(stored_body_limit, int) or not 1 <= stored_body_limit <= 8192:
            raise ValueError("stored_body_limit must be between 1 and 8192 UTF-8 bytes.")
        if isinstance(excerpt_limit, bool) or not isinstance(excerpt_limit, int) or not 1 <= excerpt_limit <= stored_body_limit:
            raise ValueError("excerpt_limit must be between 1 and stored_body_limit UTF-8 bytes.")
        if isinstance(checkpoint_overlap_seconds, bool) or not isinstance(checkpoint_overlap_seconds, int) or not 0 <= checkpoint_overlap_seconds <= 3600:
            raise ValueError("checkpoint_overlap_seconds must be between 0 and 3600.")
        self.owner = owner
        self.repo = repo
        self.repository_full_name = f"{owner}/{repo}"
        self.repository_path = f"/repos/{owner}/{repo}"
        self.transport = transport or UrllibGitHubTransport()
        self.required_scopes = tuple(required_scopes)
        self.domain = domain
        self.max_pages_per_stream = max_pages_per_stream
        self.stored_body_limit = stored_body_limit
        self.excerpt_limit = excerpt_limit
        self.checkpoint_overlap_seconds = checkpoint_overlap_seconds
        self.now_factory = now_factory or (lambda: datetime.now(timezone.utc))
        self.checkpoint_after: str | None = None
        self.complete_scan = False
        self._pending_relations: list[tuple[str, str, str, str]] = []
        self._pending_revisions: list[tuple[str, str, str, str]] = []
        self._scan_ingested_at: str | None = None

    def _validated_next(self, url: str, expected_path: str, current_url: str) -> str:
        parsed = urlparse(url)
        suffix = expected_path[len(self.repository_path) + 1 :]
        canonical_repo_path = re.fullmatch(
            rf"/repositories/[0-9]+/{re.escape(suffix)}",
            parsed.path,
        )
        if (
            parsed.scheme != "https"
            or parsed.hostname != "api.github.com"
            or parsed.port not in (None, 443)
            or (parsed.path != expected_path and canonical_repo_path is None)
            or parsed.username is not None
            or parsed.password is not None
            or parsed.fragment
        ):
            raise ValueError("GitHub pagination link escaped the configured repository endpoint.")

        try:
            current_query = parse_qs(urlparse(current_url).query, keep_blank_values=True, strict_parsing=True)
            next_query = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True)
        except ValueError as exc:
            raise ValueError("GitHub pagination link contains an invalid query.") from exc
        if any(len(values) != 1 for values in (*current_query.values(), *next_query.values())):
            raise ValueError("GitHub pagination link contains duplicate query parameters.")

        current_params = {key: values[0] for key, values in current_query.items()}
        next_params = {key: values[0] for key, values in next_query.items()}
        page_cursor_names = {"page", "after", "before"}
        page_cursors = {
            key: next_params[key] for key in page_cursor_names if key in next_params
        }
        if "after" in page_cursors and "before" in page_cursors:
            raise ValueError("GitHub next-page link cannot use both after and before cursors.")

        # "since" is usually an update-time filter. Treat it as a cursor only
        # when GitHub supplies no page/after/before cursor and advances it.
        since_is_cursor = (
            not page_cursors
            and "since" in next_params
            and next_params["since"] != current_params.get("since")
        )
        cursor_keys = page_cursor_names | ({"since"} if since_is_cursor else set())
        next_cursors = dict(page_cursors)
        if since_is_cursor:
            next_cursors["since"] = next_params["since"]
        if not next_cursors:
            raise ValueError("GitHub next-page link must contain an advancing supported pagination cursor.")

        # Non-cursor query scope must be preserved. Omitted parameters are
        # retained from the current request; unexpected or modified filters fail closed.
        current_scope = {
            key: value for key, value in current_params.items()
            if key not in cursor_keys
        }
        next_scope = {
            key: value for key, value in next_params.items()
            if key not in cursor_keys
        }
        changed_keys = sorted(
            key for key, value in next_scope.items()
            if key not in current_scope or current_scope[key] != value
        )
        if changed_keys:
            raise ValueError(
                "GitHub pagination link changed the configured query scope "
                f"(unexpected or changed parameter names: {', '.join(changed_keys)})."
            )

        advanced: list[str] = []
        if "page" in next_cursors:
            try:
                current_page = int(current_params.get("page", "1"))
                next_page = int(next_cursors["page"])
            except ValueError as exc:
                raise ValueError("GitHub pagination page cursor must be numeric.") from exc
            if next_page != current_page + 1:
                raise ValueError("GitHub pagination page cursor is not the next sequential page.")
            advanced.append("page")

        for name in ("after", "before"):
            if name in next_cursors:
                value = next_cursors[name]
                if not value:
                    raise ValueError(f"GitHub {name} cursor must not be empty.")
                if value == current_params.get(name):
                    raise ValueError(f"GitHub {name} cursor did not advance.")
                advanced.append(name)

        if "since" in next_cursors:
            next_since = _parse_iso(next_cursors["since"], "GitHub pagination since cursor")
            current_since = current_params.get("since")
            if current_since:
                current_since_dt = _parse_iso(current_since, "current since cursor")
                if next_since < current_since_dt:
                    raise ValueError("GitHub pagination since cursor moved backwards.")
            if not current_since or next_since > _parse_iso(current_since, "current since cursor"):
                advanced.append("since")

        if not advanced:
            raise ValueError("GitHub next-page link did not advance any pagination cursor.")

        # GitHub can emit /repositories/{numeric_id}/... and opaque cursors.
        # Ignore the returned path and rebuild it against this adapter's
        # configured owner/repository endpoint.
        request_params = dict(current_scope)
        request_params.update(next_cursors)
        return f"{API_BASE}{expected_path}?{urlencode(request_params)}"

    def _fetch_stream(
        self,
        endpoint: str,
        params: Mapping[str, str],
        continuation: Mapping[str, str] | None = None,
    ) -> tuple[list[dict[str, Any]], bool, dict[str, str] | None]:
        expected_path = f"{self.repository_path}/{endpoint}"
        request_params = dict(params)
        if continuation:
            request_params.update(continuation)
        url = f"{API_BASE}{expected_path}?{urlencode(request_params)}"
        items: list[dict[str, Any]] = []
        next_cursor: dict[str, str] | None = None
        for _ in range(self.max_pages_per_stream):
            response = self.transport.get(url)
            items.extend(response.items)
            next_link = _parse_next_link(response.headers.get("link") or response.headers.get("Link"))
            if not next_link:
                return items, True, None
            url = self._validated_next(urljoin(API_BASE, next_link), expected_path, url)
            next_cursor = _cursor_params(url)
        return items, False, next_cursor

    def _query_since(self, watermark: str | None) -> str | None:
        if watermark is None:
            return None
        return _iso(
            _parse_iso(watermark, "checkpoint watermark")
            - timedelta(seconds=self.checkpoint_overlap_seconds)
        )

    def _stream_params(self, since: str | None, *, issues: bool = False) -> dict[str, str]:
        params = {
            "per_page": "100",
            "sort": "updated",
            "direction": "asc",
        }
        if issues:
            params["state"] = "all"
        if since:
            params["since"] = since
        return params

    def _issue_record(self, item: dict[str, Any]) -> KnowledgeRecord:
        number = item.get("number")
        if isinstance(number, bool) or not isinstance(number, int) or number < 1:
            raise ValueError("GitHub issue has an invalid number.")
        updated = _parse_iso(item.get("updated_at"), "updated_at")
        created = _parse_iso(item.get("created_at"), "created_at")
        is_pull = isinstance(item.get("pull_request"), dict)
        if is_pull:
            self._pull_numbers.add(number)
        labels = _label_tags(item.get("labels"))
        body = _body_fields(
            item.get("body"),
            stored_limit=self.stored_body_limit,
            excerpt_limit=self.excerpt_limit,
        )
        title = item.get("title")
        if not isinstance(title, str):
            raise ValueError("GitHub issue has an invalid title.")
        user = item.get("user")
        source_uri = f"https://github.com/{self.repository_full_name}/{'pull' if is_pull else 'issues'}/{number}"
        stable_payload = {
            "title": title[:300],
            "state": item.get("state") if isinstance(item.get("state"), str) else "unknown",
            "is_pull_request": is_pull,
            "draft": bool(item.get("draft", False)),
            "labels": list(labels),
            **body,
        }
        revision = f"{_iso(updated)}#{_json_digest({**stable_payload, 'author': _actor_ref(user)})[:16]}"
        record_id = f"github:{self.repository_full_name}:issue:{number}:rev:{revision}"
        payload = {
            "source_type": "pull_request" if is_pull else "issue",
            "number": number,
            "title": title[:300],
            "state": stable_payload["state"],
            "is_pull_request": is_pull,
            "draft": stable_payload["draft"],
            "labels": list(labels),
            "author_login": _actor_login(user),
            "created_at": _iso(created),
            "updated_at": _iso(updated),
            **body,
        }
        record = KnowledgeRecord(
            record_id=record_id,
            kind="issue",
            status="proposal" if is_pull else "attributed_claim",
            source_platform=self.source_platform,
            source_id=f"issue:{number}",
            source_uri=source_uri,
            source_revision=revision,
            observed_at=_iso(updated),
            ingested_at=self._scan_ingested_at or _iso(self.now_factory()),
            actor_ref=_actor_ref(user),
            domains=(self.domain,),
            projects=(self.repository_full_name,),
            concepts=labels,
            required_scopes=self.required_scopes,
            payload=payload,
            evidence_refs=(source_uri,),
        )
        self._pending_revisions.append(
            (record.record_id, record.source_id, record.source_uri, _iso(updated))
        )
        return record

    def _issue_number(self, issue_url: Any) -> int:
        if not isinstance(issue_url, str):
            raise ValueError("GitHub comment has no issue URL.")
        parsed = urlparse(issue_url)
        match = _ISSUE_API_PATH_RE.fullmatch(parsed.path)
        if (
            parsed.scheme != "https"
            or parsed.hostname != "api.github.com"
            or not match
            or match.group(1).casefold() != self.owner.casefold()
            or match.group(2).casefold() != self.repo.casefold()
        ):
            raise ValueError("GitHub comment references an issue outside the configured repository.")
        return int(match.group(3))

    def _pull_number(self, pull_url: Any) -> int:
        if not isinstance(pull_url, str):
            raise ValueError("GitHub review comment has no pull request URL.")
        parsed = urlparse(pull_url)
        match = _PULL_API_PATH_RE.fullmatch(parsed.path)
        if (
            parsed.scheme != "https"
            or parsed.hostname != "api.github.com"
            or not match
            or match.group(1).casefold() != self.owner.casefold()
            or match.group(2).casefold() != self.repo.casefold()
        ):
            raise ValueError("GitHub review comment references a pull request outside the configured repository.")
        return int(match.group(3))

    def _validated_comment_uri(
        self, value: Any, parent_number: int, comment_id: int, *, review: bool
    ) -> str | None:
        if not isinstance(value, str):
            return None
        parsed = urlparse(value)
        if parsed.scheme != "https" or parsed.hostname != "github.com":
            return None
        expected_section = "pull" if review else "(?:issues|pull)"
        expected_fragment = f"discussion_r{comment_id}" if review else f"issuecomment-{comment_id}"
        expected_path = re.fullmatch(
            rf"/{re.escape(self.owner)}/{re.escape(self.repo)}/{expected_section}/{parent_number}",
            parsed.path,
            flags=re.IGNORECASE,
        )
        if not expected_path or parsed.fragment != expected_fragment or parsed.query:
            return None
        return value

    def _comment_record(self, item: dict[str, Any], *, review: bool) -> KnowledgeRecord:
        comment_id = item.get("id")
        if isinstance(comment_id, bool) or not isinstance(comment_id, int) or comment_id < 1:
            raise ValueError("GitHub comment has an invalid identifier.")
        updated = _parse_iso(item.get("updated_at"), "updated_at")
        created = _parse_iso(item.get("created_at"), "created_at")
        user = item.get("user")
        body = _body_fields(
            item.get("body"),
            stored_limit=self.stored_body_limit,
            excerpt_limit=self.excerpt_limit,
        )
        if review:
            pull_number = self._pull_number(item.get("pull_request_url"))
            parent_number = pull_number
            source_uri = self._validated_comment_uri(
                item.get("html_url"), pull_number, comment_id, review=True
            ) or f"https://github.com/{self.repository_full_name}/pull/{pull_number}#discussion_r{comment_id}"
            comment_kind = "pull_request_review_comment"
            source_id = f"review-comment:{comment_id}"
            extra = {
                "pull_request_number": pull_number,
                "file_path": item.get("path") if isinstance(item.get("path"), str) else None,
                "line": item.get("line") if isinstance(item.get("line"), int) else None,
                "in_reply_to_id": item.get("in_reply_to_id") if isinstance(item.get("in_reply_to_id"), int) else None,
            }
        else:
            issue_number = self._issue_number(item.get("issue_url"))
            parent_number = issue_number
            source_uri = self._validated_comment_uri(
                item.get("html_url"), issue_number, comment_id, review=False
            ) or f"https://github.com/{self.repository_full_name}/{'pull' if issue_number in self._pull_numbers else 'issues'}/{issue_number}#issuecomment-{comment_id}"
            is_pull = issue_number in self._pull_numbers or "/pull/" in source_uri
            comment_kind = "issue_comment"
            source_id = f"issue-comment:{comment_id}"
            extra = {"issue_number": issue_number, "on_pull_request": is_pull}

        stable_payload = {"comment_kind": comment_kind, **body, **extra}
        revision = f"{_iso(updated)}#{_json_digest({**stable_payload, 'author': _actor_ref(user)})[:16]}"
        record_id = f"github:{self.repository_full_name}:{source_id}:rev:{revision}"
        payload = {
            **stable_payload,
            "author_login": _actor_login(user),
            "created_at": _iso(created),
            "updated_at": _iso(updated),
            "author_association": item.get("author_association") if isinstance(item.get("author_association"), str) else None,
        }
        record = KnowledgeRecord(
            record_id=record_id,
            kind="contribution",
            status="attributed_claim",
            source_platform=self.source_platform,
            source_id=source_id,
            source_uri=source_uri,
            source_revision=revision,
            observed_at=_iso(updated),
            ingested_at=self._scan_ingested_at or _iso(self.now_factory()),
            actor_ref=_actor_ref(user),
            domains=(self.domain,),
            projects=(self.repository_full_name,),
            concepts=("pull-request-review" if review else "repository-discussion",),
            required_scopes=self.required_scopes,
            payload=payload,
            evidence_refs=(source_uri,),
        )
        self._pending_relations.append(
            (record.record_id, f"issue:{parent_number}", source_uri, _iso(created))
        )
        self._pending_revisions.append(
            (record.record_id, record.source_id, record.source_uri, _iso(updated))
        )
        return record

    def iter_relations(self, store) -> Iterable[KnowledgeRelation]:
        """Link comments to parents and source revisions to prior versions."""
        access = AccessContext(frozenset(self.required_scopes))
        for source_record_id, stable_source_id, source_uri, observed_at in self._pending_revisions:
            previous = store.find_latest_source_record(
                self.source_platform,
                stable_source_id,
                access,
                exclude_record_id=source_record_id,
            )
            if previous is not None:
                yield KnowledgeRelation(
                    source_id=source_record_id,
                    predicate="supersedes",
                    target_id=previous.record_id,
                    source_uri=source_uri,
                    created_at=observed_at,
                )

        for source_record_id, parent_source_id, source_uri, created_at in self._pending_relations:
            parent = store.find_latest_source_record(
                self.source_platform, parent_source_id, access
            )
            if parent is not None:
                yield KnowledgeRelation(
                    source_id=source_record_id,
                    predicate="discussed_in",
                    target_id=parent.record_id,
                    source_uri=source_uri,
                    created_at=created_at,
                )

    def iter_records(self, checkpoint: str | None = None) -> Iterable[KnowledgeRecord]:
        prior_streams, prior_continuations = _parse_checkpoint(
            checkpoint, self.repository_full_name
        )
        scan_started_at = self.now_factory()
        if not isinstance(scan_started_at, datetime) or scan_started_at.tzinfo is None or scan_started_at.utcoffset() is None:
            raise ValueError("now_factory must return a timezone-aware datetime.")
        scan_started_at = scan_started_at.astimezone(timezone.utc)
        self._scan_ingested_at = _iso(scan_started_at)
        next_streams = dict(prior_streams)
        next_continuations: dict[str, dict[str, str]] = {}
        self.complete_scan = False
        self.checkpoint_after = checkpoint
        self._pull_numbers: set[int] = set()
        self._pending_relations = []
        self._pending_revisions = []
        streams = (
            ("issues", "issues", self._stream_params(self._query_since(prior_streams.get("issues")), issues=True)),
            ("issue_comments", "issues/comments", self._stream_params(self._query_since(prior_streams.get("issue_comments")))),
            ("review_comments", "pulls/comments", self._stream_params(self._query_since(prior_streams.get("review_comments")))),
        )
        all_complete = True
        for stream_name, endpoint, params in streams:
            items, complete, next_cursor = self._fetch_stream(
                endpoint,
                params,
                prior_continuations.get(stream_name),
            )
            if not complete:
                all_complete = False
                if not next_cursor:
                    raise RuntimeError("GitHub stream was incomplete without a safe continuation cursor.")
                next_continuations[stream_name] = next_cursor
            max_updated: datetime | None = None
            for item in items:
                updated = _parse_iso(item.get("updated_at"), "updated_at")
                if max_updated is None or updated > max_updated:
                    max_updated = updated
                if stream_name == "issues":
                    yield self._issue_record(item)
                elif stream_name == "issue_comments":
                    yield self._comment_record(item, review=False)
                else:
                    yield self._comment_record(item, review=True)

            if complete:
                # If the stream was empty, advance to the scan start so it does
                # not require a full-history scan on every subsequent run.
                candidate = max_updated or scan_started_at
                previous = _parse_iso(prior_streams[stream_name], f"checkpoint {stream_name}") if stream_name in prior_streams else None
                if previous is None or candidate > previous:
                    # Store the high-water mark. The overlap is subtracted only
                    # when building the next request, so the cursor still advances.
                    next_streams[stream_name] = _iso(candidate)

        self.complete_scan = all_complete
        # A bounded scan returns a safe continuation checkpoint. Its watermark
        # is held constant for incomplete streams until their final page arrives.
        self.checkpoint_after = json.dumps(
            {
                "schema_version": CHECKPOINT_SCHEMA,
                "repository": self.repository_full_name,
                "streams": next_streams,
                "continuations": next_continuations,
            },
            sort_keys=True,
            separators=(",", ":"),
        )


__all__ = [
    "GitHubAPIError",
    "GitHubPage",
    "GitHubSourceAdapter",
    "GitHubTransport",
    "UrllibGitHubTransport",
]
