"""Read human approvals from the terminal, a file, or a GitHub issue."""

import os
import re
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol
from urllib.parse import urlsplit

import requests
import typer

from . import ledger
from .ledger import Data, Plan

COMMAND = re.compile(r"^approve ([0-9a-f]{8,64})\b")


@dataclass(frozen=True)
class Approval:
    sha256: str
    comment: Data | None = None
    prefix: str | None = None


class Approver(Protocol):
    def wait(self, plan: Plan) -> Approval: ...


class StdinApprover:
    def wait(self, plan: Plan | None = None) -> Approval:
        return Approval(typer.prompt("Type the plan SHA-256"))


@dataclass(frozen=True)
class FileApprover:
    path: Path

    def wait(self, plan: Plan | None = None) -> Approval:
        return Approval(self.path.read_text(encoding="utf-8").strip())


class GitHubIssueApprover:
    def __init__(self, repo: str, issue_number: int,
                 allowed_logins: tuple[str, ...] | list[str] = ("Xuefeng-Zhu",),
                 poll_seconds: float = 10, timeout_seconds: float = 1800):
        if (not re.fullmatch(r"[\w-]+/[\w.-]+", repo, re.ASCII)
                or repo.split("/")[1] in (".", "..") or type(issue_number) is not int
                or issue_number < 1):
            raise ValueError("Use a GitHub repository as OWNER/REPO and a positive issue number.")
        if not 0 < poll_seconds < float("inf") or not 0 <= timeout_seconds < float("inf"):
            raise ValueError("Use a positive polling interval and a finite, nonnegative timeout.")
        self.api_url = f"https://api.github.com/repos/{repo}/issues/{issue_number}/comments"
        self.issue_url = f"https://github.com/{repo}/issues/{issue_number}"
        self.allowed_logins = {login.casefold() for login in allowed_logins}
        self.poll_seconds = poll_seconds
        self.timeout_seconds = timeout_seconds

    def comments(self, deadline: float):
        url = self.api_url
        expected = urlsplit(url)
        visited = set()
        headers = {"Accept": "application/vnd.github+json"}
        if token := os.getenv("GITHUB_TOKEN"):
            headers["Authorization"] = f"Bearer {token}"
        while url:
            if url in visited or urlsplit(url)._replace(query="") != expected:
                raise ValueError("GitHub returned an unexpected comments pagination link.")
            visited.add(url)
            try:
                # Explicit auth prevents requests from loading an Authorization header from netrc.
                response = requests.get(url, headers=headers, auth=lambda request: request,
                                        allow_redirects=False,
                                        timeout=min(30, max(0.001, deadline - time.monotonic())))
            except requests.RequestException:
                raise ValueError("Could not read GitHub issue comments.") from None
            if not 200 <= response.status_code < 300:
                raise ValueError(f"GitHub comments request failed (HTTP {response.status_code}).")
            page = response.json()
            if not isinstance(page, list):
                raise ValueError("Expected a list of GitHub issue comments.")
            yield from page
            url = response.links.get("next", {}).get("url")
            if url and time.monotonic() >= deadline:
                raise TimeoutError("Timed out reading GitHub issue comments.")

    def check(self, plan: Plan, *, deadline: float | None = None) -> Approval | None:
        """Read the issue once, following comment pagination."""
        if deadline is None:
            deadline = time.monotonic() + 30
        created = datetime.fromisoformat(plan.created_at)
        matches = []
        for row in self.comments(deadline):
            try:
                author = row["user"]["login"]
                if author.casefold() not in self.allowed_logins:
                    continue
                if row["updated_at"] != row["created_at"]:
                    continue
                timestamp = datetime.fromisoformat(row["created_at"])
                if timestamp <= created:
                    continue
                match = COMMAND.match(row["body"])
                if not match or not plan.sha256.startswith(match[1]):
                    continue
                metadata = {"id": row["id"], "html_url": row["html_url"],
                            "author": author, "created_at": row["created_at"]}
                if type(metadata["id"]) is int and isinstance(metadata["html_url"], str):
                    matches.append((timestamp, row["id"], match[1], metadata))
            except (AttributeError, KeyError, TypeError, ValueError):
                continue
        for _, _, prefix, metadata in sorted(matches, key=lambda row: row[:2]):
            if ledger.unique_prefix(plan, prefix):
                with ledger.journal("audit.jsonl") as stream:
                    ledger.append(stream, {"ts": ledger.now().isoformat(), "actor": metadata["author"],
                                           "tool": "github_issue_approval", "plan_id": plan.id,
                                           "comment": metadata})
                return Approval(plan.sha256, metadata, prefix)
        return None

    def wait(self, plan: Plan) -> Approval:
        deadline = time.monotonic() + self.timeout_seconds
        while True:
            if approval := self.check(plan, deadline=deadline):
                return approval
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"Timed out waiting for approval on {self.issue_url}.")
            time.sleep(min(self.poll_seconds, remaining))
