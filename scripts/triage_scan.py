#!/usr/bin/env python3
"""Bounded bearer-authenticated collection for one allowed public repository."""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.parse
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from triage_common import json_dump, markdown_cell, params

MAX_LIMIT = 8
MAX_PAGE_BYTES = 1_000_000
MAX_COMMENTS = 5
MAX_REVIEWS = 5
MAX_CHECKS = 8
MAX_CONTRIBUTORS = 100
GITHUB_API = "https://api.github.com"


def github_headers(token: str | None = None) -> dict[str, str]:
    """Return request headers without exposing a broker-supplied credential."""
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "sig-ci-crucible-triage",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    token = token or os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def safe_http_error(error: urllib.error.HTTPError, url: str) -> ValueError:
    """Preserve useful GitHub refusal metadata, never headers or token text."""
    message = ""
    try:
        body = error.read(MAX_PAGE_BYTES + 1)
        if len(body) <= MAX_PAGE_BYTES:
            decoded = json.loads(body)
            if isinstance(decoded, dict) and isinstance(decoded.get("message"), str):
                message = re.sub(r"(?i)(token|authorization|bearer)\s*[:=]\s*\S+", r"\1=<redacted>", decoded["message"][:500])
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        pass
    endpoint = urllib.parse.urlsplit(url).path
    metadata = []
    for name in ("x-github-request-id", "x-ratelimit-resource", "x-ratelimit-remaining", "x-ratelimit-reset"):
        value = error.headers.get(name) if error.headers else None
        if value:
            metadata.append(f"{name}={value[:200]}")
    details = "; ".join([f"GitHub HTTP {error.code}", f"endpoint={endpoint}"] + ([f"message={message}"] if message else []) + metadata)
    return ValueError(details)


def allowed_repositories() -> set[str]:
    result: set[str] = set()
    for line in Path("repositories.tsv").read_text().splitlines():
        if not line or line.startswith("#"):
            continue
        fields = line.split("\t")
        if len(fields) != 2 or not fields[1].startswith("https://github.com/"):
            raise ValueError("repositories.tsv must contain name<TAB>https://github.com/owner/name")
        result.add(fields[1].removeprefix("https://github.com/"))
    return result


def github_get(url: str, token: str | None = None) -> Any:
    request = urllib.request.Request(url, headers=github_headers(token), method="GET")
    try:
        with urllib.request.urlopen(request, timeout=20) as response:  # nosec B310: fixed GitHub API base
            if getattr(response, "status", 200) == 204:
                # GitHub answers 204 with no body where a list would be empty.
                return None
            data = response.read(MAX_PAGE_BYTES + 1)
    except urllib.error.HTTPError as error:
        raise safe_http_error(error, url) from None
    if len(data) > MAX_PAGE_BYTES:
        raise ValueError("GitHub response exceeded the one-megabyte bound")
    return json.loads(data)


def require_list(value: Any, endpoint: str) -> list[dict[str, Any]]:
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise ValueError(f"malformed GitHub response from {endpoint}")
    return value


def search_items(value: Any) -> list[dict[str, Any]]:
    """Unwrap a search response envelope, refusing anything malformed."""
    if not isinstance(value, dict) or not isinstance(value.get("items"), list):
        raise ValueError("malformed GitHub response from search/issues")
    return require_list(value["items"], "search/issues")


def text(value: Any, maximum: int = 12_000) -> str:
    return value[:maximum] if isinstance(value, str) else ""


def labels(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [entry.get("name", "") for entry in value if isinstance(entry, dict) and isinstance(entry.get("name"), str)][:20]


def item_key(kind: str, number: int) -> str:
    return ("issue-" if kind == "issues" else "pr-") + str(number)


def collect_contributors(base: str, fetch: Callable[[str], Any]) -> list[dict[str, Any]]:
    """Collect bounded contributor standings for the ranking layer.

    One GET of the public contributors endpoint, capped at the top hundred
    authors by commit count. The standings are frozen into the scan dossier so
    ranking modules never fetch evidence themselves.
    """
    raw = fetch(f"{base}/contributors?per_page={MAX_CONTRIBUTORS}")
    entries = [] if raw is None else require_list(raw, "contributors")
    standings: list[dict[str, Any]] = []
    for entry in entries:
        login = entry.get("login") if isinstance(entry, dict) else None
        contributions = entry.get("contributions") if isinstance(entry, dict) else None
        if not isinstance(login, str) or not login or isinstance(contributions, bool) or not isinstance(contributions, int) or contributions < 0:
            raise ValueError("malformed GitHub response from contributors")
        standings.append({"login": login, "contributions": contributions})
    standings.sort(key=lambda standing: (-standing["contributions"], standing["login"]))
    return standings[:MAX_CONTRIBUTORS]


def collect(p: dict[str, Any], fetch: Callable[[str], Any] = github_get) -> dict[str, Any]:
    repo, kind, label, limit = p.get("repo"), p.get("kind", "issues"), p.get("label", ""), p.get("limit", 4)
    if not isinstance(repo, str) or repo not in allowed_repositories():
        raise ValueError("repo must be an entry from repositories.tsv")
    if kind not in {"issues", "pull_requests"}:
        raise ValueError("kind must be issues or pull_requests")
    if not isinstance(label, str):
        raise ValueError("label must be a string")
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= MAX_LIMIT:
        raise ValueError("limit must be an integer from 1 through 8")

    base = f"https://api.github.com/repos/{repo}"
    contributors = collect_contributors(base, fetch)
    page_size = min(100, max(20, limit * 10))
    # Issues come from the search endpoint restricted to real issues: the
    # issues endpoint interleaves pull requests, and bot-updated PRs crowd the
    # whole recently-updated window (vLLM's wall ran dozens deep on 2026-12-07,
    # starving small limits; full pages that punch through it exceed the
    # one-megabyte bound). The search index lags minutes at most, and the
    # pull-request filter below stays as defense.
    endpoint = "issues" if kind == "issues" else "pulls"
    if kind == "issues":
        text_query = f"repo:{repo} is:issue state:open" + (f' label:"{label}"' if label else "")
        # Search results are already pure issues, so a small page suffices; a
        # full 80-item page for limit=8 measured 961KB of 1MB allowed on
        # 2026-12-08, too close to the response bound to launch on.
        listing_url, listing_query = GITHUB_API + "/search/issues", {"q": text_query, "per_page": str(min(page_size, 20)), "sort": "updated", "order": "desc"}
    else:
        listing_url, listing_query = base + "/pulls", {"state": "open", "per_page": str(page_size), "sort": "updated", "direction": "desc"}
    raw: list[dict[str, Any]] = []
    # At most two bounded listing requests.
    for page in (1, 2):
        response = fetch(listing_url + "?" + urllib.parse.urlencode(dict(listing_query, page=str(page))))
        page_items = search_items(response) if kind == "issues" else require_list(response, endpoint)
        raw.extend(page_items)
        selected = [item for item in raw if kind != "issues" or "pull_request" not in item]
        if len(selected) >= limit or len(page_items) < page_size:
            break
    selected = [item for item in raw if kind != "issues" or "pull_request" not in item][:limit]
    candidates: list[dict[str, Any]] = []
    for item in selected:
        number = item.get("number")
        if not isinstance(number, int) or number < 1:
            raise ValueError("GitHub item lacks a valid number")
        comments = require_list(fetch(f"{base}/{endpoint}/{number}/comments?per_page={MAX_COMMENTS}"), "comments")[:MAX_COMMENTS]
        dossier: dict[str, Any] = {
            "key": item_key(kind, number), "kind": kind, "number": number,
            "url": item.get("html_url", f"https://github.com/{repo}/{endpoint}/{number}"),
            "title": text(item.get("title"), 500), "body": text(item.get("body")), "labels": labels(item.get("labels")),
            "author": item.get("user", {}).get("login", "") if isinstance(item.get("user"), dict) else "",
            "created_at": text(item.get("created_at"), 80), "updated_at": text(item.get("updated_at"), 80),
            "comments": [{"author": entry.get("user", {}).get("login", "") if isinstance(entry.get("user"), dict) else "", "body": text(entry.get("body")), "created_at": text(entry.get("created_at"), 80)} for entry in comments],
        }
        if kind == "pull_requests":
            head = item.get("head", {}) if isinstance(item.get("head"), dict) else {}
            base_ref = item.get("base", {}) if isinstance(item.get("base"), dict) else {}
            reviews = require_list(fetch(f"{base}/pulls/{number}/reviews?per_page={MAX_REVIEWS}"), "reviews")[:MAX_REVIEWS]
            checks_response = fetch(f"{base}/commits/{head.get('sha', '')}/check-runs?per_page={MAX_CHECKS}") if isinstance(head.get("sha"), str) and head.get("sha") else {"check_runs": []}
            if not isinstance(checks_response, dict) or not isinstance(checks_response.get("check_runs"), list):
                raise ValueError("malformed GitHub response from check-runs")
            dossier.update({
                "draft": bool(item.get("draft")), "merged": bool(item.get("merged_at")),
                "head": {"ref": text(head.get("ref"), 300), "sha": text(head.get("sha"), 80)},
                "base": {"ref": text(base_ref.get("ref"), 300), "sha": text(base_ref.get("sha"), 80)},
                "reviews": [{"author": entry.get("user", {}).get("login", "") if isinstance(entry.get("user"), dict) else "", "state": text(entry.get("state"), 80), "body": text(entry.get("body"))} for entry in reviews],
                "checks": [{"name": text(entry.get("name"), 300), "status": text(entry.get("status"), 80), "conclusion": text(entry.get("conclusion"), 80)} for entry in checks_response["check_runs"] if isinstance(entry, dict)][:MAX_CHECKS],
            })
        candidates.append(dossier)
    keys = [entry["key"] for entry in candidates]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate candidate keys")
    return {"repository": repo, "kind": kind, "label": label if kind == "issues" else "", "limit": limit, "collected_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(), "contributors": contributors, "candidates": candidates}


def main() -> None:
    launch_params = params()
    repo = launch_params.get("repo")
    token = os.environ.get("GITHUB_PUBLIC_READER_TOKEN")
    if not isinstance(repo, str) or not token:
        raise ValueError("repo and broker-projected GITHUB_PUBLIC_READER_TOKEN are required")
    result = collect(launch_params, fetch=lambda url: github_get(url, token))
    json_dump("CANDIDATES.json", result)
    lines = ["# SIG CI upstream triage scan", "", f"Repository: `{result['repository']}`  ", f"Kind: `{result['kind']}`; label: `{result['label'] or '(none)'}`; limit: `{result['limit']}`", "", "| key | title | labels | updated |", "| --- | --- | --- | --- |"]
    for candidate in result["candidates"]:
        lines.append("| [{key}]({url}) | {title} | {labels} | {updated} |".format(key=candidate["key"], url=candidate["url"], title=markdown_cell(candidate["title"]), labels=markdown_cell(", ".join(candidate["labels"])), updated=markdown_cell(candidate["updated_at"])))
    Path("SCAN.md").write_text("\n".join(lines) + "\n")
    print(json.dumps({"items": [candidate["key"] for candidate in result["candidates"]], "repository": result["repository"], "kind": result["kind"], "count": len(result["candidates"])}))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"triage scan: {exc}", file=sys.stderr)
        raise SystemExit(1)
