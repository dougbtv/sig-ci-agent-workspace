#!/usr/bin/env python3
"""Bounded GitHub App-authenticated collection for one allowed repository."""

from __future__ import annotations

import json
import os
import re
import base64
import subprocess
import sys
import time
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
            data = response.read(MAX_PAGE_BYTES + 1)
    except urllib.error.HTTPError as error:
        raise safe_http_error(error, url) from None
    if len(data) > MAX_PAGE_BYTES:
        raise ValueError("GitHub response exceeded the one-megabyte bound")
    return json.loads(data)


def _b64url(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def github_app_credentials(bundle: str, fallback_app_id: str = "") -> tuple[str, str]:
    """Return App ID and PEM from a managed bundle without logging its contents."""
    app_id, private_key = fallback_app_id, ""
    try:
        decoded = json.loads(bundle)
    except json.JSONDecodeError:
        decoded = None
    if isinstance(decoded, dict):
        for key in ("app_id", "github_app_id", "id"):
            value = decoded.get(key)
            if isinstance(value, (str, int)):
                app_id = str(value)
                break
        for key in ("private_key", "privateKey", "pem"):
            value = decoded.get(key)
            if isinstance(value, str):
                private_key = value
                break
    elif "-----BEGIN" in bundle:
        private_key = bundle
    if not re.fullmatch(r"[0-9]+", app_id) or "-----BEGIN" not in private_key:
        raise ValueError("GitHub App bundle must provide a numeric app_id and PEM private_key")
    return app_id, private_key


def github_app_jwt(app_id: str, private_key: str, now: int | None = None) -> str:
    """Sign a short-lived GitHub App JWT without logging or persisting PEM bytes."""
    if not re.fullmatch(r"[0-9]+", app_id):
        raise ValueError("github_app_id must contain only digits")
    issued = int(time.time()) if now is None else now
    signing_input = ".".join((
        _b64url(json.dumps({"alg": "RS256", "typ": "JWT"}, separators=(",", ":")).encode()),
        _b64url(json.dumps({"iat": issued - 60, "exp": issued + 540, "iss": app_id}, separators=(",", ":")).encode()),
    ))
    key_fd = os.memfd_create("github-app-key", flags=0)
    try:
        os.write(key_fd, private_key.encode("utf-8"))
        os.lseek(key_fd, 0, os.SEEK_SET)
        signed = subprocess.run(
            ["openssl", "dgst", "-sha256", "-sign", f"/proc/self/fd/{key_fd}"],
            input=signing_input.encode("ascii"), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            check=True, pass_fds=(key_fd,),
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        raise ValueError("unable to sign GitHub App JWT") from None
    finally:
        os.close(key_fd)
    return signing_input + "." + _b64url(signed)


def github_api(url: str, *, token: str, method: str = "GET", payload: dict[str, Any] | None = None) -> Any:
    """Perform one bounded GitHub auth or read request; never emit credential material."""
    if method not in {"GET", "POST"}:
        raise ValueError("GitHub operation must be GET or POST")
    data = json.dumps(payload, separators=(",", ":")).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(url, data=data, headers=github_headers(token), method=method)
    try:
        with urllib.request.urlopen(request, timeout=20) as response:  # nosec B310: fixed GitHub API base
            body = response.read(MAX_PAGE_BYTES + 1)
    except urllib.error.HTTPError as error:
        raise safe_http_error(error, url) from None
    if len(body) > MAX_PAGE_BYTES:
        raise ValueError("GitHub response exceeded the one-megabyte bound")
    return json.loads(body)


def mint_installation_token(repo: str, app_id: str, private_key: str, *, request: Callable[..., Any] = github_api) -> str:
    """Mint one in-memory reader token narrowed to ``repo``; no repository write occurs."""
    if "/" not in repo:
        raise ValueError("repo must be owner/name")
    owner, name = repo.split("/", 1)
    jwt = github_app_jwt(app_id, private_key)
    installations = request(f"{GITHUB_API}/app/installations", token=jwt, method="GET")
    if not isinstance(installations, list):
        raise ValueError("malformed GitHub App installations response")
    installation_id = next((entry.get("id") for entry in installations if isinstance(entry, dict) and isinstance(entry.get("account"), dict) and entry["account"].get("login") == owner and isinstance(entry.get("id"), int)), None)
    if installation_id is None:
        raise ValueError(f"GitHub App is not installed for {owner}")
    minted = request(
        f"{GITHUB_API}/app/installations/{installation_id}/access_tokens",
        token=jwt,
        method="POST",
        payload={"repositories": [name], "permissions": {"issues": "read", "pull_requests": "read", "checks": "read"}},
    )
    if not isinstance(minted, dict) or not isinstance(minted.get("token"), str) or not minted["token"]:
        raise ValueError("malformed GitHub App installation token response")
    return minted["token"]


def require_list(value: Any, endpoint: str) -> list[dict[str, Any]]:
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise ValueError(f"malformed GitHub response from {endpoint}")
    return value


def text(value: Any, maximum: int = 12_000) -> str:
    return value[:maximum] if isinstance(value, str) else ""


def labels(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [entry.get("name", "") for entry in value if isinstance(entry, dict) and isinstance(entry.get("name"), str)][:20]


def item_key(kind: str, number: int) -> str:
    return ("issue-" if kind == "issues" else "pr-") + str(number)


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
    query = {"state": "open", "per_page": str(limit), "sort": "updated", "direction": "desc"}
    if kind == "issues" and label:
        query["labels"] = label
    endpoint, raw = ("issues" if kind == "issues" else "pulls"), []
    # At most two listing requests: the issues endpoint also yields pull requests.
    for page in (1, 2):
        query_page = dict(query, page=str(page))
        page_items = require_list(fetch(base + "/" + endpoint + "?" + urllib.parse.urlencode(query_page)), endpoint)
        raw.extend(page_items)
        selected = [item for item in raw if kind != "issues" or "pull_request" not in item]
        if len(selected) >= limit or len(page_items) < limit:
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
    return {"repository": repo, "kind": kind, "label": label if kind == "issues" else "", "limit": limit, "collected_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(), "candidates": candidates}


def main() -> None:
    launch_params = params()
    repo = launch_params.get("repo")
    fallback_app_id = launch_params.get("github_app_id", "")
    bundle = os.environ.get("AGENTOPS_GITHUB_APP")
    if not isinstance(repo, str) or not isinstance(fallback_app_id, str) or not bundle:
        raise ValueError("repo and broker-projected AGENTOPS_GITHUB_APP are required")
    app_id, private_key = github_app_credentials(bundle, fallback_app_id)
    token = mint_installation_token(repo, app_id, private_key)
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
