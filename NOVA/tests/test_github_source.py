import json
import unittest
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlparse

from NOVA.knowledge_intelligence import (
    AccessContext,
    GitHubAPIError,
    GitHubPage,
    GitHubSourceAdapter,
    KnowledgeRecord,
    SQLiteKnowledgeStore,
    UrllibGitHubTransport,
    ingest_from_adapter,
)


NOW = "2026-12-21T12:00:00Z"
UPDATED = "2026-12-21T11:45:00Z"


class FakeTransport:
    def __init__(self, routes=None):
        self.routes = routes or {}
        self.requests = []

    def get(self, url):
        self.requests.append(url)
        parsed = urlparse(url)
        params = parse_qs(parsed.query)
        if "page" in params:
            page = int(params["page"][0])
        elif "after" in params:
            page = int(params["after"][0].rsplit("-", 1)[-1]) + 1
        elif params.get("since") == ["2026-12-21T11:00:00Z"]:
            page = 2
        elif params.get("since") == ["2026-12-21T11:10:00Z"]:
            page = 3
        else:
            page = 1
        response = self.routes.get((parsed.path, page), GitHubPage([], {}))
        if isinstance(response, Exception):
            raise response
        return response


def user(user_id=7, login="contributor"):
    return {"id": user_id, "login": login}


def issue(number=1, *, is_pull=False, body="An issue body.", updated=UPDATED):
    value = {
        "id": 1000 + number,
        "number": number,
        "title": f"Record {number}",
        "body": body,
        "state": "open",
        "created_at": "2026-12-20T10:00:00Z",
        "updated_at": updated,
        "user": user(10 + number, f"author{number}"),
        "labels": [{"name": "Security Review"}],
    }
    if is_pull:
        value["pull_request"] = {"url": f"https://api.github.com/repos/ACROWN-System/NOVA/pulls/{number}"}
        value["draft"] = True
    return value


def issue_comment(comment_id=101, issue_number=1, *, is_pull=False, body="A discussion comment."):
    section = "pull" if is_pull else "issues"
    return {
        "id": comment_id,
        "issue_url": f"https://api.github.com/repos/ACROWN-System/NOVA/issues/{issue_number}",
        "html_url": f"https://github.com/ACROWN-System/NOVA/{section}/{issue_number}#issuecomment-{comment_id}",
        "body": body,
        "created_at": "2026-12-21T11:00:00Z",
        "updated_at": "2026-12-21T11:10:00Z",
        "user": user(55, "reviewer"),
        "author_association": "MEMBER",
    }


def review_comment(comment_id=201, pull_number=2, body="An inline review comment."):
    return {
        "id": comment_id,
        "pull_request_url": f"https://api.github.com/repos/ACROWN-System/NOVA/pulls/{pull_number}",
        "html_url": f"https://github.com/ACROWN-System/NOVA/pull/{pull_number}#discussion_r{comment_id}",
        "path": "NOVA/example.py",
        "line": 42,
        "body": body,
        "created_at": "2026-12-21T11:20:00Z",
        "updated_at": "2026-12-21T11:30:00Z",
        "user": user(77, "review-author"),
        "author_association": "MEMBER",
    }


class GitHubSourceAdapterTests(unittest.TestCase):
    def make_adapter(self, routes=None, **kwargs):
        return GitHubSourceAdapter(
            "ACROWN-System/NOVA",
            transport=FakeTransport(routes),
            now_factory=lambda: datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc),
            **kwargs,
        )

    def test_reads_issues_issue_comments_and_inline_review_comments(self):
        routes = {
            ("/repos/ACROWN-System/NOVA/issues", 1): GitHubPage(
                [issue(1), issue(2, is_pull=True)], {}
            ),
            ("/repos/ACROWN-System/NOVA/issues/comments", 1): GitHubPage(
                [issue_comment(101, 1), issue_comment(102, 2, is_pull=True)], {}
            ),
            ("/repos/ACROWN-System/NOVA/pulls/comments", 1): GitHubPage(
                [review_comment()], {}
            ),
        }
        transport = FakeTransport(routes)
        adapter = GitHubSourceAdapter(
            "ACROWN-System/NOVA",
            transport=transport,
            now_factory=lambda: datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc),
        )

        records = list(adapter.iter_records())

        self.assertEqual(len(records), 5)
        issue_records = [record for record in records if record.kind == "issue"]
        contribution_records = [record for record in records if record.kind == "contribution"]
        self.assertEqual(len(issue_records), 2)
        self.assertEqual(len(contribution_records), 3)
        self.assertEqual(issue_records[0].status, "attributed_claim")
        pull_record = next(record for record in issue_records if record.payload["is_pull_request"])
        self.assertEqual(pull_record.status, "proposal")
        self.assertTrue(pull_record.payload["draft"])
        self.assertIn("label-security-review", pull_record.concepts)

        issue_discussion = next(record for record in contribution_records if record.source_id == "issue-comment:101")
        self.assertEqual(issue_discussion.actor_ref, "github:user:55")
        self.assertEqual(issue_discussion.payload["author_login"], "reviewer")
        self.assertFalse(issue_discussion.payload["on_pull_request"])

        pull_discussion = next(record for record in contribution_records if record.source_id == "issue-comment:102")
        self.assertTrue(pull_discussion.payload["on_pull_request"])
        self.assertIn("/pull/2#issuecomment-102", pull_discussion.source_uri)

        inline = next(record for record in contribution_records if record.source_id == "review-comment:201")
        self.assertEqual(inline.payload["file_path"], "NOVA/example.py")
        self.assertEqual(inline.payload["line"], 42)
        self.assertIn("#discussion_r201", inline.source_uri)

        self.assertTrue(adapter.complete_scan)
        checkpoint = json.loads(adapter.checkpoint_after)
        self.assertEqual(checkpoint["schema_version"], 2)
        self.assertEqual(checkpoint["continuations"], {})
        self.assertEqual(checkpoint["repository"], "ACROWN-System/NOVA")
        self.assertEqual(set(checkpoint["streams"]), {"issues", "issue_comments", "review_comments"})
        self.assertTrue(all(record.required_scopes == ("owner:private",) for record in records))
        self.assertTrue(all("body_excerpt" in record.payload for record in records))

        issue_request = next(url for url in transport.requests if urlparse(url).path.endswith("/issues"))
        self.assertEqual(parse_qs(urlparse(issue_request).query)["state"], ["all"])
        self.assertEqual(parse_qs(urlparse(issue_request).query)["per_page"], ["100"])

    def test_uses_github_link_header_for_pagination(self):
        first_url = (
            "https://api.github.com/repos/ACROWN-System/NOVA/issues"
            "?state=all&sort=updated&direction=asc&per_page=100&page=2"
        )
        routes = {
            ("/repos/ACROWN-System/NOVA/issues", 1): GitHubPage(
                [issue(1)],
                {"link": f'<{first_url}>; rel="next", <{first_url}>; rel="last"'},
            ),
            ("/repos/ACROWN-System/NOVA/issues", 2): GitHubPage([issue(2)], {}),
        }
        transport = FakeTransport(routes)
        adapter = self.make_adapter(routes)
        adapter.transport = transport

        records = list(adapter.iter_records())

        self.assertEqual([r.payload["number"] for r in records if r.kind == "issue"], [1, 2])
        self.assertEqual(
            sum(1 for url in transport.requests if urlparse(url).path.endswith("/issues")),
            2,
        )
        self.assertTrue(adapter.complete_scan)

    def test_canonical_numeric_repository_pagination_is_rebuilt_to_configured_path(self):
        canonical_next = (
            "https://api.github.com/repositories/1324014526/issues"
            "?state=all&sort=updated&direction=asc&per_page=100&page=2"
        )
        routes = {
            ("/repos/ACROWN-System/NOVA/issues", 1): GitHubPage(
                [issue(1)],
                {"link": f'<{canonical_next}>; rel="next"'},
            ),
            ("/repos/ACROWN-System/NOVA/issues", 2): GitHubPage([issue(2)], {}),
        }
        transport = FakeTransport(routes)
        adapter = self.make_adapter()
        adapter.transport = transport

        records = list(adapter.iter_records())

        issue_records = [record for record in records if record.kind == "issue"]
        self.assertEqual([record.payload["number"] for record in issue_records], [1, 2])
        self.assertTrue(all(
            urlparse(url).path == "/repos/ACROWN-System/NOVA/issues"
            for url in transport.requests
            if urlparse(url).path.endswith("/issues")
        ))
        self.assertTrue(adapter.complete_scan)

    def test_since_filter_is_preserved_when_next_link_uses_page_and_after(self):
        checkpoint = json.dumps(
            {
                "schema_version": 1,
                "repository": "ACROWN-System/NOVA",
                "streams": {"issues": "2026-12-21T11:40:00Z"},
            }
        )
        next_url = (
            "https://api.github.com/repositories/1324014526/issues"
            "?state=all&sort=updated&direction=asc&per_page=100&after=cursor-one&page=2"
        )
        routes = {
            ("/repos/ACROWN-System/NOVA/issues", 1): GitHubPage(
                [issue(1, updated="2026-12-21T11:45:00Z")],
                {"link": f'<{next_url}>; rel="next"'},
            ),
            ("/repos/ACROWN-System/NOVA/issues", 2): GitHubPage(
                [issue(2, updated="2026-12-21T11:50:00Z")], {}
            ),
        }
        transport = FakeTransport(routes)
        adapter = self.make_adapter(routes)
        adapter.transport = transport

        list(adapter.iter_records(checkpoint))

        issue_requests = [
            url for url in transport.requests
            if urlparse(url).path.endswith("/issues")
        ]
        self.assertEqual(
            parse_qs(urlparse(issue_requests[1]).query)["since"],
            ["2026-12-21T11:35:00Z"],
        )
        self.assertEqual(parse_qs(urlparse(issue_requests[1]).query)["after"], ["cursor-one"])
        self.assertEqual(parse_qs(urlparse(issue_requests[1]).query)["page"], ["2"])

    def test_after_and_page_cursors_are_validated_and_preserved_together(self):
        first_next = (
            "https://api.github.com/repositories/1324014526/issues"
            "?state=all&sort=updated&direction=asc&per_page=100&after=cursor-one&page=2"
        )
        second_next = (
            "https://api.github.com/repositories/1324014526/issues"
            "?state=all&sort=updated&direction=asc&per_page=100&after=cursor-two&page=3"
        )
        routes = {
            ("/repos/ACROWN-System/NOVA/issues", 1): GitHubPage(
                [issue(1)], {"link": f'<{first_next}>; rel="next"'}
            ),
            ("/repos/ACROWN-System/NOVA/issues", 2): GitHubPage(
                [issue(2)], {"link": f'<{second_next}>; rel="next"'}
            ),
            ("/repos/ACROWN-System/NOVA/issues", 3): GitHubPage([issue(3)], {}),
        }
        transport = FakeTransport(routes)
        adapter = self.make_adapter(routes, max_pages_per_stream=3)
        adapter.transport = transport

        records = list(adapter.iter_records())

        self.assertEqual([r.payload["number"] for r in records if r.kind == "issue"], [1, 2, 3])
        issue_requests = [url for url in transport.requests if urlparse(url).path.endswith("/issues")]
        self.assertEqual(parse_qs(urlparse(issue_requests[1]).query)["after"], ["cursor-one"])
        self.assertEqual(parse_qs(urlparse(issue_requests[1]).query)["page"], ["2"])
        self.assertEqual(parse_qs(urlparse(issue_requests[2]).query)["after"], ["cursor-two"])
        self.assertEqual(parse_qs(urlparse(issue_requests[2]).query)["page"], ["3"])

    def test_opaque_after_cursor_is_supported_and_kept_within_configured_repository(self):
        first_next = (
            "https://api.github.com/repositories/1324014526/issues"
            "?state=all&sort=updated&direction=asc&per_page=100&after=opaque-cursor-1"
        )
        second_next = (
            "https://api.github.com/repositories/1324014526/issues"
            "?state=all&sort=updated&direction=asc&per_page=100&after=opaque-cursor-2"
        )
        routes = {
            ("/repos/ACROWN-System/NOVA/issues", 1): GitHubPage(
                [issue(1)],
                {"link": f'<{first_next}>; rel="next"'},
            ),
            ("/repos/ACROWN-System/NOVA/issues", 2): GitHubPage(
                [issue(2)],
                {"link": f'<{second_next}>; rel="next"'},
            ),
            ("/repos/ACROWN-System/NOVA/issues", 3): GitHubPage([issue(3)], {}),
        }
        transport = FakeTransport(routes)
        adapter = self.make_adapter(routes, max_pages_per_stream=3)
        adapter.transport = transport

        records = list(adapter.iter_records())

        self.assertEqual([r.payload["number"] for r in records if r.kind == "issue"], [1, 2, 3])
        requested = [url for url in transport.requests if urlparse(url).path.endswith("/issues")]
        self.assertEqual(len(requested), 3)
        self.assertTrue(all(
            urlparse(url).path == "/repos/ACROWN-System/NOVA/issues"
            for url in requested
        ))
        self.assertEqual(parse_qs(urlparse(requested[1]).query)["after"], ["opaque-cursor-1"])
        self.assertEqual(parse_qs(urlparse(requested[2]).query)["after"], ["opaque-cursor-2"])
        self.assertTrue(adapter.complete_scan)

    def test_since_timestamp_cursor_advances_safely_between_pages(self):
        first_next = (
            "https://api.github.com/repositories/1324014526/issues"
            "?state=all&sort=updated&direction=asc&per_page=100&since=2026-12-21T11%3A00%3A00Z"
        )
        second_next = (
            "https://api.github.com/repositories/1324014526/issues"
            "?state=all&sort=updated&direction=asc&per_page=100&since=2026-12-21T11%3A10%3A00Z"
        )
        routes = {
            ("/repos/ACROWN-System/NOVA/issues", 1): GitHubPage(
                [issue(1)],
                {"link": f'<{first_next}>; rel="next"'},
            ),
            ("/repos/ACROWN-System/NOVA/issues", 2): GitHubPage(
                [issue(2)],
                {"link": f'<{second_next}>; rel="next"'},
            ),
            ("/repos/ACROWN-System/NOVA/issues", 3): GitHubPage([issue(3)], {}),
        }
        transport = FakeTransport(routes)
        adapter = self.make_adapter(routes, max_pages_per_stream=3)
        adapter.transport = transport

        records = list(adapter.iter_records())

        self.assertEqual([r.payload["number"] for r in records if r.kind == "issue"], [1, 2, 3])
        requested = [url for url in transport.requests if urlparse(url).path.endswith("/issues")]
        self.assertEqual(
            parse_qs(urlparse(requested[1]).query)["since"],
            ["2026-12-21T11:00:00Z"],
        )
        self.assertEqual(
            parse_qs(urlparse(requested[2]).query)["since"],
            ["2026-12-21T11:10:00Z"],
        )
        self.assertTrue(adapter.complete_scan)

    def test_rejects_foreign_pagination_host_before_following_it(self):
        routes = {
            ("/repos/ACROWN-System/NOVA/issues", 1): GitHubPage(
                [issue(1)],
                {"link": '<https://attacker.example/steal?page=2>; rel="next"'},
            )
        }
        adapter = self.make_adapter(routes)
        with self.assertRaisesRegex(ValueError, "escaped"):
            list(adapter.iter_records())

    def test_page_cap_returns_resume_cursor_without_advancing_watermark(self):
        checkpoint = json.dumps(
            {
                "schema_version": 1,
                "repository": "ACROWN-System/NOVA",
                "streams": {"issues": "2026-12-20T10:00:00Z"},
            }
        )
        next_url = (
            "https://api.github.com/repos/ACROWN-System/NOVA/issues"
            "?state=all&sort=updated&direction=asc&per_page=100&page=2"
        )
        routes = {
            ("/repos/ACROWN-System/NOVA/issues", 1): GitHubPage(
                [issue(1)], {"link": f'<{next_url}>; rel="next"'}
            )
        }
        adapter = self.make_adapter(routes, max_pages_per_stream=1)

        list(adapter.iter_records(checkpoint))

        self.assertFalse(adapter.complete_scan)
        resumed = json.loads(adapter.checkpoint_after)
        self.assertEqual(resumed["schema_version"], 2)
        self.assertEqual(resumed["streams"]["issues"], "2026-12-20T10:00:00Z")
        self.assertEqual(resumed["continuations"]["issues"], {"page": "2"})

    def test_page_capped_import_resumes_and_advances_watermark_only_at_completion(self):
        starting_checkpoint = json.dumps(
            {
                "schema_version": 1,
                "repository": "ACROWN-System/NOVA",
                "streams": {"issues": "2026-12-20T10:00:00Z"},
            }
        )
        first_next = (
            "https://api.github.com/repos/ACROWN-System/NOVA/issues"
            "?state=all&sort=updated&direction=asc&per_page=100&page=2"
        )
        first_routes = {
            ("/repos/ACROWN-System/NOVA/issues", 1): GitHubPage(
                [issue(1, updated="2026-12-21T11:00:00Z")],
                {"link": f'<{first_next}>; rel="next"'},
            ),
        }
        with SQLiteKnowledgeStore() as store:
            first_transport = FakeTransport(first_routes)
            first_adapter = self.make_adapter(first_routes, max_pages_per_stream=1)
            first_adapter.transport = first_transport
            first_result = ingest_from_adapter(first_adapter, store, checkpoint=starting_checkpoint)

            self.assertFalse(first_result.complete_scan)
            self.assertIsNotNone(first_result.checkpoint_after)
            first_checkpoint = json.loads(first_result.checkpoint_after)
            self.assertEqual(first_checkpoint["streams"]["issues"], "2026-12-20T10:00:00Z")
            self.assertEqual(first_checkpoint["continuations"]["issues"], {"page": "2"})

            second_routes = {
                ("/repos/ACROWN-System/NOVA/issues", 2): GitHubPage(
                    [issue(2, updated="2026-12-21T11:50:00Z")], {}
                ),
            }
            second_transport = FakeTransport(second_routes)
            second_adapter = self.make_adapter(second_routes, max_pages_per_stream=1)
            second_adapter.transport = second_transport
            second_result = ingest_from_adapter(
                second_adapter,
                store,
                checkpoint=first_result.checkpoint_after,
            )

            self.assertTrue(second_result.complete_scan)
            self.assertIsNotNone(second_result.checkpoint_after)
            completed_checkpoint = json.loads(second_result.checkpoint_after)
            self.assertEqual(completed_checkpoint["continuations"], {})
            self.assertEqual(
                completed_checkpoint["streams"]["issues"],
                "2026-12-21T11:50:00Z",
            )
            issue_requests = [
                url for url in second_transport.requests
                if urlparse(url).path.endswith("/issues")
            ]
            self.assertEqual(len(issue_requests), 1)
            self.assertEqual(parse_qs(urlparse(issue_requests[0]).query)["page"], ["2"])
            self.assertEqual(
                {hit.record.payload["number"] for hit in store.search("Record", AccessContext(frozenset({"owner:private"}))) if hit.record.kind == "issue"},
                {1, 2},
            )

    def test_incremental_checkpoint_uses_independent_stream_watermarks(self):
        checkpoint = json.dumps(
            {
                "schema_version": 1,
                "repository": "ACROWN-System/NOVA",
                "streams": {
                    "issues": "2026-12-20T10:00:00Z",
                    "issue_comments": "2026-12-20T11:00:00Z",
                    "review_comments": "2026-12-20T12:00:00Z",
                },
            }
        )
        transport = FakeTransport()
        adapter = self.make_adapter()
        adapter.transport = transport

        list(adapter.iter_records(checkpoint))

        self.assertTrue(adapter.complete_scan)
        self.assertEqual(
            json.loads(adapter.checkpoint_after)["streams"],
            {name: "2026-12-21T12:00:00Z" for name in ("issues", "issue_comments", "review_comments")},
        )
        for url in transport.requests:
            path = urlparse(url).path
            query = parse_qs(urlparse(url).query)
            if path.endswith("/issues") and not path.endswith("/comments"):
                self.assertEqual(query["since"], ["2026-12-20T09:55:00Z"])
            elif path.endswith("/issues/comments"):
                self.assertEqual(query["since"], ["2026-12-20T10:55:00Z"])
            elif path.endswith("/pulls/comments"):
                self.assertEqual(query["since"], ["2026-12-20T11:55:00Z"])

    def test_empty_initial_streams_are_checkpointed_at_scan_start(self):
        adapter = self.make_adapter()
        list(adapter.iter_records())
        checkpoint = json.loads(adapter.checkpoint_after)
        self.assertEqual(
            checkpoint["streams"],
            {name: NOW for name in ("issues", "issue_comments", "review_comments")},
        )

    def test_checkpoint_rejects_duplicate_keys_unknown_fields_and_oversized_input(self):
        adapter = self.make_adapter()
        duplicate = (
            '{"schema_version":1,"schema_version":1,'
            '"repository":"ACROWN-System/NOVA","streams":{}}'
        )
        unknown = json.dumps(
            {
                "schema_version": 1,
                "repository": "ACROWN-System/NOVA",
                "streams": {},
                "unexpected": True,
            }
        )
        oversized = json.dumps(
            {
                "schema_version": 1,
                "repository": "ACROWN-System/NOVA",
                "streams": {},
                "padding": "x" * (33 * 1024),
            }
        )
        for candidate, expected in (
            (duplicate, "duplicate JSON keys"),
            (unknown, "schema or repository"),
            (oversized, "exceeds the 32768-byte limit"),
        ):
            with self.subTest(expected=expected):
                with self.assertRaisesRegex(ValueError, expected):
                    list(adapter.iter_records(candidate))

    def test_checkpoint_rejects_invalid_resumption_cursors(self):
        adapter = self.make_adapter()
        base = {
            "schema_version": 2,
            "repository": "ACROWN-System/NOVA",
            "streams": {},
        }
        invalid_cursors = (
            {"issues": {"page": "1"}},
            {"issues": {"page": "9999999999999"}},
            {"issues": {"after": "cursor\ninjected"}},
            {"issues": {"after": "a", "before": "b"}},
            {"issues": {"unknown": "cursor"}},
        )
        for cursor_map in invalid_cursors:
            checkpoint = json.dumps({**base, "continuations": cursor_map})
            with self.subTest(cursor_map=cursor_map):
                with self.assertRaises(ValueError):
                    list(adapter.iter_records(checkpoint))

    def test_checkpoint_stores_high_watermark_and_applies_overlap_to_next_request(self):
        checkpoint = json.dumps(
            {
                "schema_version": 1,
                "repository": "ACROWN-System/NOVA",
                "streams": {
                    "issues": "2026-12-21T11:40:00Z",
                    "issue_comments": "2026-12-21T11:00:00Z",
                    "review_comments": "2026-12-21T10:00:00Z",
                },
            }
        )
        routes = {
            ("/repos/ACROWN-System/NOVA/issues", 1): GitHubPage(
                [issue(1, updated="2026-12-21T11:50:00Z")], {}
            )
        }
        transport = FakeTransport(routes)
        adapter = self.make_adapter()
        adapter.transport = transport

        list(adapter.iter_records(checkpoint))

        next_values = json.loads(adapter.checkpoint_after)["streams"]
        issue_request = next(url for url in transport.requests if urlparse(url).path.endswith("/issues"))
        self.assertEqual(next_values["issues"], "2026-12-21T11:50:00Z")
        self.assertEqual(
            parse_qs(urlparse(issue_request).query)["since"],
            ["2026-12-21T11:35:00Z"],
        )

    def test_rejects_checkpoint_for_another_repository_or_invalid_schema(self):
        wrong_repo = json.dumps(
            {"schema_version": 1, "repository": "other/repo", "streams": {}}
        )
        wrong_type = json.dumps(
            {"schema_version": True, "repository": "ACROWN-System/NOVA", "streams": {}}
        )
        adapter = self.make_adapter()
        with self.assertRaisesRegex(ValueError, "does not match"):
            list(adapter.iter_records(wrong_repo))
        with self.assertRaisesRegex(ValueError, "does not match"):
            list(adapter.iter_records(wrong_type))

    def test_large_utf8_bodies_are_bounded_and_hash_preserved(self):
        long_body = "🙂" * 1500
        adapter = self.make_adapter(
            {
                ("/repos/ACROWN-System/NOVA/issues", 1): GitHubPage([issue(body=long_body)], {}),
            }
        )
        records = list(adapter.iter_records())
        record = next(item for item in records if item.kind == "issue")

        self.assertTrue(record.payload["body_truncated"])
        self.assertEqual(record.payload["body_char_count"], 1500)
        self.assertEqual(record.payload["body_byte_count"], len(long_body.encode("utf-8")))
        self.assertLessEqual(len(record.payload["body_excerpt"].encode("utf-8")), 1200)
        self.assertEqual(len(record.payload["body_sha256"]), 64)
        self.assertLess(len(record.payload["body_excerpt"]), len(long_body))

    def test_malicious_comment_html_url_is_not_retained(self):
        malicious = issue_comment()
        malicious["html_url"] = "https://attacker.example/fake"
        adapter = self.make_adapter(
            {
                ("/repos/ACROWN-System/NOVA/issues/comments", 1): GitHubPage([malicious], {}),
            }
        )
        records = list(adapter.iter_records())
        comment = next(item for item in records if item.kind == "contribution")
        self.assertTrue(comment.source_uri.startswith("https://github.com/ACROWN-System/NOVA/"))

    def test_comment_must_reference_the_configured_repository(self):
        foreign = issue_comment()
        foreign["issue_url"] = "https://api.github.com/repos/other/repo/issues/1"
        adapter = self.make_adapter(
            {
                ("/repos/ACROWN-System/NOVA/issues/comments", 1): GitHubPage([foreign], {}),
            }
        )
        with self.assertRaisesRegex(ValueError, "outside the configured repository"):
            list(adapter.iter_records())

    def test_rate_limit_error_is_not_retried(self):
        transport = FakeTransport(
            {
                ("/repos/ACROWN-System/NOVA/issues", 1): GitHubAPIError(
                    403, retry_after="60"
                )
            }
        )
        adapter = self.make_adapter()
        adapter.transport = transport

        with self.assertRaises(GitHubAPIError):
            list(adapter.iter_records())
        self.assertEqual(len(transport.requests), 1)

    def test_adapter_ingestion_returns_complete_checkpoint_when_scan_finishes(self):
        adapter = self.make_adapter(
            {
                ("/repos/ACROWN-System/NOVA/issues", 1): GitHubPage([issue(1)], {}),
            }
        )
        with SQLiteKnowledgeStore() as store:
            result = ingest_from_adapter(adapter, store)
        self.assertTrue(result.complete_scan)
        self.assertIsInstance(result.checkpoint_after, str)
        self.assertEqual(result.inserted, 1)

    def test_ingestion_links_issue_and_review_comments_into_the_knowledge_graph(self):
        routes = {
            ("/repos/ACROWN-System/NOVA/issues", 1): GitHubPage(
                [issue(1), issue(2, is_pull=True)], {}
            ),
            ("/repos/ACROWN-System/NOVA/issues/comments", 1): GitHubPage(
                [issue_comment(101, 1), issue_comment(102, 2, is_pull=True)], {}
            ),
            ("/repos/ACROWN-System/NOVA/pulls/comments", 1): GitHubPage(
                [review_comment()], {}
            ),
        }
        routes[("/repos/ACROWN-System/NOVA/issues", 1)].items[1]["title"] = "distinctiveparentquery"
        adapter = self.make_adapter(routes)
        with SQLiteKnowledgeStore() as store:
            result = ingest_from_adapter(adapter, store)
            self.assertEqual(result.relations_inserted, 3)
            access = AccessContext(frozenset({"owner:private"}))
            parent = store.find_latest_source_record("github", "issue:2", access)
            self.assertIsNotNone(parent)
            hits = store.search("distinctiveparentquery", access, limit=5, relation_slots=4)
            identifiers = {hit.record.source_id for hit in hits}
            self.assertIn("issue:2", identifiers)
            self.assertIn("issue-comment:102", identifiers)
            self.assertIn("review-comment:201", identifiers)
            related = [hit for hit in hits if hit.methods == ("graph_expansion",)]
            self.assertTrue(related)
            self.assertTrue(all(hit.relation_path == ("has_contribution",) for hit in related))

    def test_new_source_revision_supersedes_prior_revision_without_deleting_evidence(self):
        first_item = issue(1, body="Original source statement.", updated="2026-12-20T10:00:00Z")
        second_item = issue(1, body="Revised source statement.", updated="2026-12-21T11:50:00Z")
        second_item["title"] = "Revised source title"

        with SQLiteKnowledgeStore() as store:
            first_adapter = self.make_adapter(
                {("/repos/ACROWN-System/NOVA/issues", 1): GitHubPage([first_item], {})}
            )
            first_result = ingest_from_adapter(first_adapter, store)
            self.assertEqual(first_result.inserted, 1)

            second_adapter = self.make_adapter(
                {("/repos/ACROWN-System/NOVA/issues", 1): GitHubPage([second_item], {})}
            )
            second_result = ingest_from_adapter(second_adapter, store)
            self.assertEqual(second_result.inserted, 1)
            self.assertEqual(second_result.relations_inserted, 1)

            access = AccessContext(frozenset({"owner:private"}))
            old_record = store.find_latest_source_record(
                "github", "issue:1", access,
                exclude_record_id=second_adapter._pending_revisions[0][0],
            )
            self.assertEqual(old_record.payload["body_excerpt"], "Original source statement.")

            old_hits = store.search("Original source statement", access, limit=3, relation_slots=2)
            latest_hits = [
                hit for hit in old_hits
                if hit.methods == ("graph_expansion",)
                and hit.relation_path == ("superseded_by",)
            ]
            self.assertEqual(len(latest_hits), 1)
            self.assertEqual(latest_hits[0].record.payload["title"], "Revised source title")

    def test_incremental_comment_batch_links_to_previously_ingested_issue_revision(self):
        with SQLiteKnowledgeStore() as store:
            issue_adapter = self.make_adapter(
                {("/repos/ACROWN-System/NOVA/issues", 1): GitHubPage([issue(1)], {})}
            )
            ingest_from_adapter(issue_adapter, store)

            comment_adapter = self.make_adapter(
                {("/repos/ACROWN-System/NOVA/issues/comments", 1): GitHubPage([issue_comment(101, 1)], {})}
            )
            result = ingest_from_adapter(comment_adapter, store)

            self.assertEqual(result.relations_inserted, 1)
            access = AccessContext(frozenset({"owner:private"}))
            hits = store.search("Record 1", access, limit=4, relation_slots=2)
            self.assertIn("issue-comment:101", {hit.record.source_id for hit in hits})

    def test_records_are_private_by_default_and_preserve_source_attribution(self):
        adapter = self.make_adapter(
            {
                ("/repos/ACROWN-System/NOVA/issues", 1): GitHubPage([issue(1)], {}),
            }
        )
        record = next(adapter.iter_records())
        self.assertEqual(record.required_scopes, ("owner:private",))
        self.assertEqual(record.actor_ref, "github:user:11")
        self.assertTrue(record.source_uri.startswith("https://github.com/ACROWN-System/NOVA/issues/1"))
        self.assertEqual(record.observed_at, "2026-12-21T11:45:00+00:00")

    def test_http_transport_uses_explicit_token_and_current_api_version(self):
        class Response:
            headers = {"Content-Type": "application/json"}

            def __init__(self, body):
                self.body = body
                self.read_limit = None

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self, limit):
                self.read_limit = limit
                return self.body[:limit]

        class Opener:
            def __init__(self, response):
                self.response = response
                self.request = None
                self.timeout = None

            def open(self, request, timeout):
                self.request = request
                self.timeout = timeout
                return self.response

        response = Response(b"[]")
        opener = Opener(response)
        client = UrllibGitHubTransport(
            token="test-secret-token",
            timeout_seconds=7,
            max_response_bytes=1024,
        )
        client._opener = opener

        page = client.get("https://api.github.com/repos/ACROWN-System/NOVA/issues")

        self.assertEqual(page.items, [])
        self.assertEqual(opener.timeout, 7)
        self.assertEqual(response.read_limit, 1025)
        headers = {key.lower(): value for key, value in opener.request.header_items()}
        self.assertEqual(headers["authorization"], "Bearer test-secret-token")
        self.assertEqual(headers["x-github-api-version"], "2026-03-10")
        self.assertNotIn("test-secret-token", opener.request.full_url)

    def test_http_transport_rejects_non_api_hosts_and_oversized_responses(self):
        client = UrllibGitHubTransport(max_response_bytes=1024)
        with self.assertRaises(ValueError):
            client.get("https://attacker.example/repos/ACROWN-System/NOVA/issues")

        class Response:
            headers = {}

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self, limit):
                return b"x" * limit

        class Opener:
            def open(self, request, timeout):
                return Response()

        client._opener = Opener()
        with self.assertRaisesRegex(RuntimeError, "exceeded"):
            client.get("https://api.github.com/repos/ACROWN-System/NOVA/issues")

    def test_invalid_repository_and_body_limits_are_rejected(self):
        with self.assertRaises(ValueError):
            GitHubSourceAdapter("../bad/repo")
        with self.assertRaises(ValueError):
            GitHubSourceAdapter("owner/repo", stored_body_limit=20_000)
        with self.assertRaises(ValueError):
            GitHubSourceAdapter("owner/repo", excerpt_limit=6000, stored_body_limit=5000)


if __name__ == "__main__":
    unittest.main()
