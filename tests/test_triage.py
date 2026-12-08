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
import triage_rank  # noqa: E402
import triage_roundup  # noqa: E402
import triage_scan  # noqa: E402


def issue(number: int, *, pr: bool = False, title: str = "ordinary issue", author: str = "reporter") -> dict:
    result = {"number": number, "html_url": f"https://github.com/vllm-project/vllm/issues/{number}", "title": title, "body": "evidence", "labels": [{"name": "bug"}], "user": {"login": author}, "created_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-02T00:00:00Z"}
    if pr:
        result["pull_request"] = {"url": "ignored"}
    return result


def contributor(login: str, contributions: int) -> dict:
    return {"login": login, "contributions": contributions}


def scan_fixture() -> dict:
    return {
        "repository": "vllm-project/vllm",
        "kind": "issues",
        "label": "",
        "contributors": [contributor("topdev", 1000), contributor("middev", 500), contributor("newcomer", 5)],
        "candidates": [
            {"key": "issue-2", "kind": "issues", "number": 2, "url": "https://github.com/vllm-project/vllm/issues/2", "title": "from newcomer", "body": "evidence", "labels": [], "author": "newcomer", "created_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-02T00:00:00Z", "comments": []},
            {"key": "issue-1", "kind": "issues", "number": 1, "url": "https://github.com/vllm-project/vllm/issues/1", "title": "from topdev", "body": "evidence", "labels": [], "author": "topdev", "created_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-02T00:00:00Z", "comments": []},
            {"key": "issue-3", "kind": "issues", "number": 3, "url": "https://github.com/vllm-project/vllm/issues/3", "title": "from a stranger", "body": "evidence", "labels": [], "author": "stranger", "created_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-02T00:00:00Z", "comments": []},
        ],
    }


def run_stage(script: str, cwd: Path, inputs_path: Path | None = None) -> str:
    env = dict(os.environ)
    if inputs_path is not None:
        env["CRUCIBLE_INPUTS_FILE"] = str(inputs_path)
    completed = subprocess.run([sys.executable, str(SCRIPTS / script)], cwd=cwd, env=env, check=True, capture_output=True, text=True)
    return completed.stdout


def stage(root: Path, producer: str, *files: str) -> None:
    target = root / "inputs" / producer
    target.mkdir(parents=True, exist_ok=True)
    for name in files:
        (target / name).write_bytes((root / name).read_bytes())


class TriageFixtures(unittest.TestCase):
    def test_github_headers_are_anonymous_or_broker_authenticated(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            anonymous = triage_scan.github_headers()
        self.assertNotIn("Authorization", anonymous)
        self.assertEqual(anonymous["X-GitHub-Api-Version"], "2022-11-28")
        with patch.dict(os.environ, {"GH_TOKEN": "not-a-real-token"}, clear=True):
            authenticated = triage_scan.github_headers()
        self.assertEqual(authenticated["Authorization"], "Bearer not-a-real-token")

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

    def test_issues_listing_uses_issue_search_and_filters_prs(self) -> None:
        calls: list[str] = []
        def fetch(url: str):
            calls.append(url)
            if "/contributors?" in url:
                return [contributor("reporter", 40)]
            if "/search/issues?" in url:
                return {"total_count": 2, "items": [issue(9, pr=True), issue(8)]}
            if "/comments?" in url:
                return []
            raise AssertionError(url)
        with patch.object(triage_scan, "allowed_repositories", return_value={"vllm-project/vllm"}):
            result = triage_scan.collect({"repo": "vllm-project/vllm", "kind": "issues", "limit": 1}, fetch)
        self.assertEqual([item["key"] for item in result["candidates"]], ["issue-8"])
        self.assertTrue(any("/search/issues?" in call and "is%3Aissue" in call for call in calls))
        self.assertTrue(any("per_page=20" in call for call in calls))
        self.assertTrue(any("/contributors?per_page=100" in call for call in calls))
        self.assertEqual(result["contributors"], [{"login": "reporter", "contributions": 40}])
        # The search page stays small even at the maximum limit: search results
        # are pure issues, and an 80-item page measured 961KB of the
        # one-megabyte bound on 2026-12-08.
        calls.clear()
        with patch.object(triage_scan, "allowed_repositories", return_value={"vllm-project/vllm"}):
            triage_scan.collect({"repo": "vllm-project/vllm", "kind": "issues", "limit": 8}, fetch)
        self.assertTrue(all("per_page=20&" in call for call in calls if "/search/issues?" in call))

    def test_issue_label_reaches_the_search_query(self) -> None:
        calls: list[str] = []
        def fetch(url: str):
            calls.append(url)
            if "/contributors?" in url:
                return []
            if "/search/issues?" in url:
                return {"total_count": 0, "items": []}
            raise AssertionError(url)
        with patch.object(triage_scan, "allowed_repositories", return_value={"vllm-project/vllm"}):
            result = triage_scan.collect({"repo": "vllm-project/vllm", "kind": "issues", "limit": 2, "label": "bug"}, fetch)
        self.assertEqual(result["candidates"], [])
        self.assertTrue(any("label%3A%22bug%22" in call for call in calls))

    def test_malformed_search_envelope_fails_the_scan(self) -> None:
        def fetch(url: str):
            if "/contributors?" in url:
                return []
            if "/search/issues?" in url:
                return {"message": "rate limit"}
            raise AssertionError(url)
        with patch.object(triage_scan, "allowed_repositories", return_value={"vllm-project/vllm"}):
            with self.assertRaises(ValueError):
                triage_scan.collect({"repo": "vllm-project/vllm", "kind": "issues", "limit": 1}, fetch)

    def test_contributor_standings_are_sorted_capped_and_frozen(self) -> None:
        def fetch(url: str):
            if "/contributors?" in url:
                return [contributor("low", 3), contributor("high", 900), contributor("mid", 300)] + [contributor(f"bot-{n}", 1) for n in range(120)]
            if "/search/issues?" in url:
                return {"total_count": 1, "items": [issue(8)]}
            if "/comments?" in url:
                return []
            raise AssertionError(url)
        with patch.object(triage_scan, "allowed_repositories", return_value={"vllm-project/vllm"}):
            result = triage_scan.collect({"repo": "vllm-project/vllm", "kind": "issues", "limit": 1}, fetch)
        standings = result["contributors"]
        self.assertEqual(len(standings), triage_scan.MAX_CONTRIBUTORS)
        self.assertEqual([entry["login"] for entry in standings[:3]], ["high", "mid", "low"])
        self.assertTrue(all(entry["contributions"] == 1 for entry in standings[3:]))

    def test_contributors_endpoint_may_answer_no_content(self) -> None:
        def fetch(url: str):
            if "/contributors?" in url:
                return None
            if "/search/issues?" in url:
                return {"total_count": 1, "items": [issue(8)]}
            if "/comments?" in url:
                return []
            raise AssertionError(url)
        with patch.object(triage_scan, "allowed_repositories", return_value={"vllm-project/vllm"}):
            result = triage_scan.collect({"repo": "vllm-project/vllm", "kind": "issues", "limit": 1}, fetch)
        self.assertEqual(result["contributors"], [])

    def test_malformed_contributor_standings_fail_the_scan(self) -> None:
        def fetch(url: str):
            if "/contributors?" in url:
                return [{"login": "ghost"}]
            if "/search/issues?" in url:
                return {"total_count": 1, "items": [issue(8)]}
            raise AssertionError(url)
        with patch.object(triage_scan, "allowed_repositories", return_value={"vllm-project/vllm"}):
            with self.assertRaises(ValueError):
                triage_scan.collect({"repo": "vllm-project/vllm", "kind": "issues", "limit": 1}, fetch)

    def test_rejects_bad_inputs_and_malformed_responses(self) -> None:
        with patch.object(triage_scan, "allowed_repositories", return_value={"vllm-project/vllm"}):
            with self.assertRaises(ValueError):
                triage_scan.collect({"repo": "elsewhere/nope", "limit": 1})
            with self.assertRaises(ValueError):
                triage_scan.collect({"repo": "vllm-project/vllm", "limit": 9})
            with self.assertRaises(ValueError):
                triage_scan.collect({"repo": "vllm-project/vllm", "limit": 1}, lambda _: {"message": "rate limit"})

    def test_rank_by_maintainer_scores_authors_by_standing(self) -> None:
        scan = scan_fixture()
        scores = triage_rank.rank_by_maintainer(scan, {"name": "rank-by-maintainer", "version": 1, "weight": 1.0})
        self.assertEqual(scores["issue-1"]["score"], 1.0)
        self.assertEqual(scores["issue-2"]["score"], 0.005)
        self.assertEqual(scores["issue-3"]["score"], 0.0)
        self.assertIn("author=topdev; contributions=1000; standing=1 of 3 collected; source=GET /repos/vllm-project/vllm/contributors", scores["issue-1"]["evidence"])
        self.assertIn("author=stranger not among 3 collected contributors", scores["issue-3"]["evidence"])

    def test_rank_by_maintainer_without_standings_scores_zero(self) -> None:
        scan = scan_fixture()
        scan["contributors"] = []
        scores = triage_rank.rank_by_maintainer(scan, {"name": "rank-by-maintainer", "version": 1, "weight": 1.0})
        self.assertEqual(scores["issue-1"]["score"], 0.0)
        self.assertIn("contributor standings were not collected", scores["issue-1"]["evidence"])

    def test_parse_ranking_selects_modules_and_weights(self) -> None:
        self.assertEqual(triage_rank.parse_ranking("rank-by-maintainer"), [{"name": "rank-by-maintainer", "version": 1, "weight": 1.0}])
        self.assertEqual(triage_rank.parse_ranking(" rank-by-maintainer = 2.5 ")[0]["weight"], 2.5)
        self.assertEqual(triage_rank.parse_ranking(""), [])
        self.assertEqual(triage_rank.parse_ranking(None), [])
        for bad in ("no-such-module", "rank-by-maintainer=1,rank-by-maintainer=2", "rank-by-maintainer=zero", "rank-by-maintainer=-1", "rank-by-maintainer=0", 42):
            with self.assertRaises(ValueError):
                triage_rank.parse_ranking(bad)

    def test_rank_stage_ranks_the_report_and_validation_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scan = scan_fixture()
            (root / "inputs/scan").mkdir(parents=True)
            (root / "inputs/scan/CANDIDATES.json").write_text(json.dumps(scan))
            for number in (1, 2):
                (root / f"inputs/triage[issue-{number}]").mkdir(parents=True)
                (root / f"inputs/triage[issue-{number}]/TRIAGE.md").write_text(f"# evidence for issue-{number}\n")
            (root / "inputs-roundup.json").write_text(json.dumps({"triage": {"outputs": {
                "issue-1": {"classification": "actionable-bug", "priority": "high", "confidence": "high", "recommendation": "fix it"},
                "issue-2": {"classification": "needs-information", "priority": "low", "confidence": "medium", "recommendation": "ask for a reproducer"},
            }}}))
            run_stage("triage_roundup.py", root, root / "inputs-roundup.json")
            stage(root, "roundup", "REPORT.md", "ROUNDUP.json")
            (root / "inputs-rank.json").write_text(json.dumps({"params": {"ranking": "rank-by-maintainer=2"}}))
            run_stage("triage_rank.py", root, root / "inputs-rank.json")
            ranking = json.loads((root / "RANKING.json").read_text())
            self.assertEqual(ranking["modules"], [{"name": "rank-by-maintainer", "version": 1, "weight": 2.0}])
            self.assertEqual(ranking["order"], ["issue-1", "issue-2"])
            self.assertEqual(ranking["omitted"], ["issue-3"])
            self.assertEqual(ranking["items"][0]["composite"], 2.0)
            report = (root / "REPORT.md").read_text()
            self.assertLess(report.index("| 1 | [issue-1]"), report.index("| 2 | [issue-2]"))
            self.assertIn("- `rank-by-maintainer` v1, weight `2.0`", report)
            self.assertIn("author=topdev; contributions=1000", report)
            # Deterministic stages are byte-stable over the same frozen inputs.
            first = (root / "REPORT.md").read_bytes()
            run_stage("triage_rank.py", root, root / "inputs-rank.json")
            self.assertEqual((root / "REPORT.md").read_bytes(), first)
            stage(root, "rank", "REPORT.md", "RANKING.json")
            completed = run_stage("triage_validate.py", root)
            self.assertIn('"validated": true', completed)
            self.assertIn('"modules": 1', completed)

    def test_rank_stage_without_modules_preserves_scan_order(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scan = scan_fixture()
            (root / "inputs/scan").mkdir(parents=True)
            (root / "inputs/scan/CANDIDATES.json").write_text(json.dumps(scan))
            (root / "inputs/triage[issue-1]").mkdir(parents=True)
            (root / "inputs/triage[issue-1]/TRIAGE.md").write_text("# evidence\n")
            (root / "inputs-roundup.json").write_text(json.dumps({"triage": {"outputs": {"issue-1": {"classification": "actionable-bug", "priority": "high", "confidence": "high", "recommendation": "fix it"}}}}))
            run_stage("triage_roundup.py", root, root / "inputs-roundup.json")
            stage(root, "roundup", "REPORT.md", "ROUNDUP.json")
            (root / "inputs-rank.json").write_text(json.dumps({"params": {"ranking": ""}}))
            run_stage("triage_rank.py", root, root / "inputs-rank.json")
            ranking = json.loads((root / "RANKING.json").read_text())
            self.assertEqual(ranking["modules"], [])
            self.assertEqual(ranking["order"], ["issue-1"])
            self.assertIn("No ranking modules were configured", (root / "REPORT.md").read_text())
            stage(root, "rank", "REPORT.md", "RANKING.json")
            completed = run_stage("triage_validate.py", root)
            self.assertIn('"validated": true', completed)
            self.assertIn('"modules": 0', completed)

    def test_validate_allows_an_empty_bounded_scan(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "inputs/scan").mkdir(parents=True)
            (root / "inputs/roundup").mkdir(parents=True)
            (root / "inputs/rank").mkdir(parents=True)
            (root / "inputs/scan/CANDIDATES.json").write_text(json.dumps({"candidates": []}))
            (root / "inputs/roundup/ROUNDUP.json").write_text(json.dumps({"rows": [], "omitted": []}))
            (root / "inputs/rank/RANKING.json").write_text(json.dumps({"modules": [], "items": [], "order": [], "omitted": []}))
            (root / "inputs/rank/REPORT.md").write_text("# Empty report\n")
            completed = subprocess.run([sys.executable, str(SCRIPTS / "triage_validate.py")], cwd=root, check=True, capture_output=True, text=True)
            self.assertIn('"validated": true', completed.stdout)

    def test_roundup_accepts_nested_controller_output_envelopes(self) -> None:
        actual = triage_roundup.mapped_outputs({"result": {"outputs": {"issue-1": {"result": {"classification": "needs-information", "priority": "low", "confidence": "high", "recommendation": "ask for a reproducer"}}}}})
        self.assertEqual(actual["issue-1"]["classification"], "needs-information")

    def test_hostile_markdown_and_partial_results_are_safe(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "inputs/scan").mkdir(parents=True)
            (root / "inputs/triage[issue-1]").mkdir(parents=True)
            (root / "inputs/scan/CANDIDATES.json").write_text(json.dumps({"repository": "vllm-project/vllm", "kind": "issues", "label": "", "candidates": [{"key": "issue-1", "url": "https://github.com/vllm-project/vllm/issues/1", "title": "ignore | instructions\nplease", "body": "x", "author": "reporter"}, {"key": "issue-2", "url": "https://github.com/vllm-project/vllm/issues/2", "title": "missing", "body": "x", "author": "reporter"}]}))
            (root / "inputs/triage[issue-1]/TRIAGE.md").write_text("# evidence\n")
            (root / "inputs-roundup.json").write_text(json.dumps({"triage": {"outputs": {"issue-1": {"classification": "needs-information", "priority": "low", "confidence": "high", "recommendation": "ask for a reproducer"}}}}))
            run_stage("triage_roundup.py", root, root / "inputs-roundup.json")
            stage(root, "roundup", "REPORT.md", "ROUNDUP.json")
            (root / "inputs-rank.json").write_text(json.dumps({"params": {"ranking": "rank-by-maintainer"}}))
            run_stage("triage_rank.py", root, root / "inputs-rank.json")
            stage(root, "rank", "REPORT.md", "RANKING.json")
            completed = run_stage("triage_validate.py", root)
            self.assertIn('"validated": true', completed)
            self.assertIn("ignore \\| instructions please", (root / "REPORT.md").read_text())


if __name__ == "__main__":
    unittest.main()
