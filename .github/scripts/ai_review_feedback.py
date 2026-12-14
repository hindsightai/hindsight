#!/usr/bin/env python3
"""Teach the code-review gate from how PRs actually resolve.

The gate (ai_review.py) recalls this repo's prior review context from a Hindsight bank.
This closes the loop by retaining what happened to the gate's own verdicts, using the two
signals that fire automatically on real PR activity (no human labeling, both directions):

  * fix-reapprove  — the gate said REQUEST_CHANGES, the author pushed fixes, and the gate
                     now APPROVEs. The findings were real and got resolved → a CONFIRMED
                     true positive worth reinforcing. (Detected in the gate job.)
  * override-merge — the PR was MERGED while the gate's last verdict was still
                     REQUEST_CHANGES. The block was overridden, not fixed → the findings
                     were LIKELY a false positive / already accepted. (Detected on close.)

Design rules:
  - OPT-IN / FAIL-OPEN: no bank configured, or any error, and we do nothing and exit 0.
    Learning is best-effort; it must never fail CI or block a PR.
  - EVIDENCE, NOT SUPPRESSION: an override note says "weigh this as evidence", never
    "always ignore". The gate's recall framing keeps the rubric authoritative for new
    issues, so one override can't train the gate to rubber-stamp.
  - DECISION LOGIC LIVES HERE (testable); the GitHub lookups (the bot's prior verdict,
    the merge state) are done by the workflow and passed in as env. This script makes at
    most one network call: the retain POST.
  - STDLIB ONLY, and the API key is read from the environment and never printed.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass

RETAIN_TIMEOUT_S = 15
# Bound the flagged-findings excerpt we store — a huge note would dominate every recall.
MAX_FINDINGS_EXCERPT = 1200

APPROVE = "APPROVE"
REQUEST_CHANGES = "REQUEST_CHANGES"

HINDSIGHT_API_BASE = os.environ.get("HINDSIGHT_API_BASE", "").rstrip("/")
HINDSIGHT_BANK_ID = os.environ.get("HINDSIGHT_BANK_ID", "").strip()
HINDSIGHT_API_KEY = os.environ.get("HINDSIGHT_API_KEY", "").strip()


@dataclass(frozen=True)
class MemoryItem:
    content: str
    context: str
    metadata: dict[str, str]


@dataclass(frozen=True)
class Lesson:
    """A decided learning: the memory to store, or None when there's nothing to learn."""

    content: str
    metadata: dict[str, str]


def _normalize_verdict(value: str) -> str:
    """Map a verdict or a raw GitHub review state to APPROVE / REQUEST_CHANGES / ''.

    Accepts both our own verdict strings ('APPROVE') and the GitHub review `state`
    ('APPROVED', 'CHANGES_REQUESTED', 'DISMISSED', ...). A dismissed/commented/empty
    state is '' — deliberately NOT treated as a standing block, so a dismissed review is
    not mistaken for an overridden REQUEST_CHANGES.
    """
    v = value.strip().upper()
    if v in (APPROVE, "APPROVED"):
        return APPROVE
    if v in (REQUEST_CHANGES, "CHANGES_REQUESTED"):
        return REQUEST_CHANGES
    return ""


def _is_true(value: str) -> bool:
    return value.strip().lower() == "true"


def _findings_excerpt() -> str:
    """The gate's prior flagged findings (from PRIOR_FINDINGS), trimmed; '' if absent."""
    body = os.environ.get("PRIOR_FINDINGS", "").strip()
    if not body:
        return ""
    if len(body) > MAX_FINDINGS_EXCERPT:
        body = body[:MAX_FINDINGS_EXCERPT] + " …[truncated]"
    return body


def decide_lesson() -> Lesson | None:
    """Decide what, if anything, to learn from the current event. Pure (reads env only)."""
    signal = os.environ.get("SIGNAL", "").strip().lower()
    repo = os.environ.get("REPO", "(unknown)")
    pr = os.environ.get("PR_NUMBER", "?")
    title = os.environ.get("PR_TITLE", "(unknown)")
    files = os.environ.get("CHANGED_FILES", "").strip() or "(unknown)"
    prior = _normalize_verdict(os.environ.get("PRIOR_VERDICT", ""))
    findings = _findings_excerpt()
    findings_tail = f"\n\nWhat the gate flagged:\n{findings}" if findings else ""

    if signal == "reapprove":
        current = _normalize_verdict(os.environ.get("CURRENT_VERDICT", ""))
        # Only a genuine REQUEST_CHANGES -> APPROVE transition is a confirmed fix.
        if not (prior == REQUEST_CHANGES and current == APPROVE):
            return None
        content = (
            f"Confirmed finding for {repo}: on PR #{pr} (title: {title!r}), the automated "
            "code-review gate raised REQUEST_CHANGES and, after the author pushed fixes, "
            "the gate now APPROVEs. The flagged issues were real and actionable in these "
            f"files/areas: {files}. Reinforce: findings of this kind here are worth raising."
            f"{findings_tail}"
        )
        return Lesson(content=content, metadata={
            "source": "feedback", "repo": repo, "pr": str(pr), "event": "fixed_after_block",
        })

    if signal == "override":
        # Only when the PR merged AND the gate's last verdict was a standing block.
        if not (_is_true(os.environ.get("MERGED", "")) and prior == REQUEST_CHANGES):
            return None
        content = (
            f"Code-review feedback for {repo}: PR #{pr} (title: {title!r}) was MERGED while "
            "the gate's last verdict was REQUEST_CHANGES — the block was overridden rather "
            "than fixed. Weigh this as evidence that findings of this kind on these "
            f"files/areas ({files}) may be acceptable to the team; do NOT treat it as "
            f"automatic suppression of all future findings.{findings_tail}"
        )
        return Lesson(content=content, metadata={
            "source": "feedback", "repo": repo, "pr": str(pr), "event": "merged_over_block",
        })

    return None


def _retain(lesson: Lesson) -> None:
    """Store one review-feedback memory (async, fire-and-forget). Caller handles errors."""
    url = f"{HINDSIGHT_API_BASE}/v1/default/banks/{HINDSIGHT_BANK_ID}/memories"
    item = MemoryItem(content=lesson.content, context="review-feedback", metadata=lesson.metadata)
    payload: dict[str, object] = {"items": [asdict(item)], "async": True}
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={
            "content-type": "application/json",
            "authorization": f"Bearer {HINDSIGHT_API_KEY}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=RETAIN_TIMEOUT_S) as resp:
        resp.read()  # drain; async retain returns immediately


def main() -> int:
    if not (HINDSIGHT_API_BASE and HINDSIGHT_BANK_ID and HINDSIGHT_API_KEY):
        print("NOTE: memory not configured; skipping review-feedback retain.")
        return 0

    lesson = decide_lesson()
    if lesson is None:
        print("NOTE: no learnable signal in this event; nothing to retain.")
        return 0

    try:
        _retain(lesson)
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError, ValueError) as exc:
        # Fail-open: a learning write that doesn't land is not a CI failure.
        print(f"NOTE: review-feedback retain skipped ({type(exc).__name__}).", file=sys.stderr)
        return 0

    print(f"Learned ({lesson.metadata['event']}) from PR #{lesson.metadata['pr']} "
          f"-> bank {HINDSIGHT_BANK_ID}.")
    return 0


if __name__ == "__main__":
    # Guard the whole run so an unexpected error still exits 0 — this must never fail CI.
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001 — best-effort learner; never fail the workflow
        print(f"NOTE: review-feedback learner errored ({type(exc).__name__}); ignoring.", file=sys.stderr)
        sys.exit(0)
