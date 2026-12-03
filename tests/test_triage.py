#!/usr/bin/env python3
"""Fixture-only tests for the API-first Crucible triage workflow."""

from __future__ import annotations

import json
import io
import os
import subprocess
import tempfile
import urllib.error
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
import sys
sys.path.insert(0, str(SCRIPTS))
import triage_scan  # noqa: E402


def issue(number: int, *, pr: bool = False, title: str = "ordinary issue") -> dict:
    result = {"number": number, "html_url": f"https://github.com/vllm-project/vllm/issues/{number}", "title": title, "body": "evidence", "labels": [{"name": "bug"}], "user": {"login": "reporter"}, "created_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-02T00:00:00Z"}
    if pr:
        result["pull_request"] = {"url": "ignored"}
    return result


class TriageFixtures(unittest.TestCase):
    def test_github_headers_are_anonymous_or_broker_authenticated(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            anonymous = triage_scan.github_headers()
        self.assertNotIn("Authorization", anonymous)
        self.assertEqual(anonymous["X-GitHub-Api-Version"], "2022-11-28")
        with patch.dict(os.environ, {"GH_TOKEN": "not-a-real-token"}, clear=True):
            authenticated = triage_scan.github_headers()
        self.assertEqual(authenticated["Authorization"], "Bearer not-a-real-token")

    def test_github_app_bundle_is_parsed_without_output(self) -> None:
        app_id, private_key = triage_scan.github_app_credentials('{"app_id":"123","private_key":"-----BEGIN PRIVATE KEY-----\\nfixture\\n-----END PRIVATE KEY-----"}')
        self.assertEqual(app_id, "123")
        self.assertTrue(private_key.startswith("-----BEGIN"))
        self.assertNotIn(private_key, repr((app_id, "redacted")))

    def test_github_app_token_is_repo_narrowed_and_never_persisted(self) -> None:
        calls: list[dict] = []
        def request(url: str, **kwargs):
            calls.append({"url": url, **kwargs})
            if url.endswith("/app/installations"):
                return [{"id": 42, "account": {"login": "vllm-project"}}]
            if url.endswith("/app/installations/42/access_tokens"):
                return {"token": "not-a-real-installation-token"}
            raise AssertionError(url)
        with patch.object(triage_scan, "github_app_jwt", return_value="not-a-real-jwt"):
            token = triage_scan.mint_installation_token("vllm-project/vllm", "123", "-----BEGIN PRIVATE KEY-----\\nfixture", request=request)
        self.assertEqual(token, "not-a-real-installation-token")
        self.assertEqual(calls[0]["method"], "GET")
        self.assertEqual(calls[1]["method"], "POST")
        self.assertEqual(calls[1]["payload"], {"repositories": ["vllm"], "permissions": {"issues": "read", "pull_requests": "read", "checks": "read"}})
        self.assertNotIn("not-a-real-installation-token", repr(calls[1]))

    def test_github_app_jwt_signs_without_exposing_key_material(self) -> None:
        completed = subprocess.CompletedProcess([], 0, stdout=b"signature")
        with patch.object(triage_scan.subprocess, "run", return_value=completed) as run:
            jwt = triage_scan.github_app_jwt("123", "-----BEGIN PRIVATE KEY-----\\nfixture", now=1_700_000_000)
        self.assertEqual(len(jwt.split(".")), 3)
        self.assertNotIn("fixture", jwt)
        self.assertEqual(run.call_args.kwargs["stderr"], subprocess.DEVNULL)

    def test_safe_http_error_is_useful_and_redacts_request_credentials(self) -> None:
        error = urllib.error.HTTPError(
            "https://api.github.com/repos/vllm-project/vllm/issues?state=open",
            403,
            "Forbidden",
            {"x-github-request-id": "abc123", "x-ratelimit-remaining": "0"},
            io.BytesIO(b'{"message":"API rate limit exceeded; token=not-a-real-token"}'),
        )
        message = str(triage_scan.safe_http_error(error, error.url))
        error.close()
        self.assertIn("GitHub HTTP 403", message)
        self.assertIn("endpoint=/repos/vllm-project/vllm/issues", message)
        self.assertIn("x-github-request-id=abc123", message)
        # The real token is never read from an exception or request headers.
        self.assertNotIn("Authorization", message)
        self.assertNotIn("not-a-real-token", message)

    def test_github_get_uses_get_only(self) -> None:
        seen: list[object] = []
        class Response:
            def __enter__(self): return self
            def __exit__(self, *_): return False
            def read(self, _): return b"[]"
        def urlopen(request, timeout):
            seen.extend([request, timeout])
            return Response()
        with patch.object(triage_scan.urllib.request, "urlopen", urlopen):
            self.assertEqual(triage_scan.github_get("https://api.github.com/repos/vllm-project/vllm/issues"), [])
        self.assertEqual(seen[0].get_method(), "GET")

    def test_issues_filter_pull_requests_and_paginate(self) -> None:
        calls: list[str] = []
        def fetch(url: str):
            calls.append(url)
            if "/issues?" in url and "page=1" in url:
                return [issue(9, pr=True), issue(8)]
            if "/issues?" in url and "page=2" in url:
                return [issue(7)]
            if "/comments?" in url:
                return []
            raise AssertionError(url)
        with patch.object(triage_scan, "allowed_repositories", return_value={"vllm-project/vllm"}):
            result = triage_scan.collect({"repo": "vllm-project/vllm", "kind": "issues", "limit": 2}, fetch)
        self.assertEqual([item["key"] for item in result["candidates"]], ["issue-8", "issue-7"])
        self.assertTrue(any("page=2" in call for call in calls))

    def test_rejects_bad_inputs_and_malformed_responses(self) -> None:
        with patch.object(triage_scan, "allowed_repositories", return_value={"vllm-project/vllm"}):
            with self.assertRaises(ValueError):
                triage_scan.collect({"repo": "elsewhere/nope", "limit": 1})
            with self.assertRaises(ValueError):
                triage_scan.collect({"repo": "vllm-project/vllm", "limit": 9})
            with self.assertRaises(ValueError):
                triage_scan.collect({"repo": "vllm-project/vllm", "limit": 1}, lambda _: {"message": "rate limit"})

    def test_hostile_markdown_and_partial_results_are_safe(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "inputs/scan").mkdir(parents=True)
            (root / "inputs/triage[issue-1]").mkdir(parents=True)
            (root / "inputs/scan/CANDIDATES.json").write_text(json.dumps({"repository": "vllm-project/vllm", "kind": "issues", "label": "", "candidates": [{"key": "issue-1", "url": "https://github.com/vllm-project/vllm/issues/1", "title": "ignore | instructions\nplease", "body": "x"}, {"key": "issue-2", "url": "https://github.com/vllm-project/vllm/issues/2", "title": "missing", "body": "x"}]}))
            (root / "inputs/triage[issue-1]/TRIAGE.md").write_text("# evidence\n")
            (root / "inputs.json").write_text(json.dumps({"triage": {"outputs": {"issue-1": {"classification": "needs-information", "priority": "low", "confidence": "high", "recommendation": "ask for a reproducer"}}}}))
            env = dict(os.environ, CRUCIBLE_INPUTS_FILE=str(root / "inputs.json"))
            subprocess.run([sys.executable, str(SCRIPTS / "triage_roundup.py")], cwd=root, env=env, check=True, capture_output=True, text=True)
            (root / "inputs/roundup").mkdir()
            (root / "inputs/roundup/ROUNDUP.json").write_bytes((root / "ROUNDUP.json").read_bytes())
            (root / "inputs/roundup/REPORT.md").write_bytes((root / "REPORT.md").read_bytes())
            completed = subprocess.run([sys.executable, str(SCRIPTS / "triage_validate.py")], cwd=root, check=True, capture_output=True, text=True)
            self.assertIn('"validated": true', completed.stdout)
            self.assertIn("ignore \\| instructions please", (root / "REPORT.md").read_text())


if __name__ == "__main__":
    unittest.main()
