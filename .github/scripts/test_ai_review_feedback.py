#!/usr/bin/env python3
"""Unit tests for the review-feedback learner (ai_review_feedback.py).

Stdlib unittest only (the learner is stdlib-only). The core guarantees under test:
decide_lesson() fires only on a real fix-reapprove or override-merge (both directions),
stays silent otherwise, and the job is always fail-open (returns 0, never raises). Run:

    python3 -m unittest test_ai_review_feedback -v
"""

from __future__ import annotations

import contextlib
import io
import unittest
from unittest import mock

import ai_review_feedback as fb

_CONFIG = {
    "HINDSIGHT_API_BASE": "https://api.example",
    "HINDSIGHT_BANK_ID": "code-review-oss",
    "HINDSIGHT_API_KEY": "k",
}


@contextlib.contextmanager
def _env(**kv: str):
    """Set os.environ for the duration, swallowing stdout/stderr."""
    with mock.patch.dict("os.environ", kv, clear=True), contextlib.redirect_stdout(
        io.StringIO()
    ), contextlib.redirect_stderr(io.StringIO()):
        yield


class DecideLesson(unittest.TestCase):
    def test_reapprove_transition_is_confirmed_finding(self) -> None:
        with _env(
            SIGNAL="reapprove",
            PRIOR_VERDICT="CHANGES_REQUESTED",
            CURRENT_VERDICT="APPROVE",
            REPO="vectorize-io/hindsight",
            PR_NUMBER="7",
            PR_TITLE="fix types",
            CHANGED_FILES="a.py,b.py",
            PRIOR_FINDINGS="### Must fix\n- a.py:1 raw dict",
        ):
            lesson = fb.decide_lesson()
        self.assertIsNotNone(lesson)
        assert lesson is not None  # for type-checkers
        self.assertEqual(lesson.metadata["event"], "fixed_after_block")
        self.assertIn("PR #7", lesson.content)
        self.assertIn("real and actionable", lesson.content)
        self.assertIn("a.py", lesson.content)
        self.assertIn("raw dict", lesson.content)  # flagged findings carried in

    def test_reapprove_without_prior_block_is_silent(self) -> None:
        # First-ever APPROVE (no prior block) must not be mistaken for a fix.
        with _env(SIGNAL="reapprove", PRIOR_VERDICT="NONE", CURRENT_VERDICT="APPROVE"):
            self.assertIsNone(fb.decide_lesson())

    def test_reapprove_still_blocked_is_silent(self) -> None:
        with _env(SIGNAL="reapprove", PRIOR_VERDICT="CHANGES_REQUESTED", CURRENT_VERDICT="REQUEST_CHANGES"):
            self.assertIsNone(fb.decide_lesson())

    def test_override_merge_over_block_is_false_positive_evidence(self) -> None:
        with _env(
            SIGNAL="override",
            MERGED="true",
            PRIOR_VERDICT="CHANGES_REQUESTED",
            REPO="vectorize-io/hindsight",
            PR_NUMBER="9",
            PR_TITLE="ship it",
            CHANGED_FILES="x.py",
        ):
            lesson = fb.decide_lesson()
        self.assertIsNotNone(lesson)
        assert lesson is not None
        self.assertEqual(lesson.metadata["event"], "merged_over_block")
        self.assertIn("overridden", lesson.content)
        self.assertIn("evidence", lesson.content)
        self.assertIn("not", lesson.content.lower())  # "do NOT treat it as suppression"

    def test_override_but_gate_approved_is_silent(self) -> None:
        # Merged after the gate approved = normal; nothing to learn.
        with _env(SIGNAL="override", MERGED="true", PRIOR_VERDICT="APPROVED"):
            self.assertIsNone(fb.decide_lesson())

    def test_override_dismissed_prior_is_silent(self) -> None:
        # A DISMISSED prior review is not a standing block, so a merge isn't an override.
        with _env(SIGNAL="override", MERGED="true", PRIOR_VERDICT="DISMISSED"):
            self.assertIsNone(fb.decide_lesson())

    def test_override_not_merged_is_silent(self) -> None:
        with _env(SIGNAL="override", MERGED="false", PRIOR_VERDICT="CHANGES_REQUESTED"):
            self.assertIsNone(fb.decide_lesson())

    def test_unknown_signal_is_silent(self) -> None:
        with _env(SIGNAL="", PRIOR_VERDICT="CHANGES_REQUESTED"):
            self.assertIsNone(fb.decide_lesson())

    def test_findings_excerpt_capped(self) -> None:
        with _env(
            SIGNAL="reapprove",
            PRIOR_VERDICT="CHANGES_REQUESTED",
            CURRENT_VERDICT="APPROVE",
            PRIOR_FINDINGS="z" * 5000,
        ):
            lesson = fb.decide_lesson()
        assert lesson is not None
        self.assertIn("[truncated]", lesson.content)


class NormalizeVerdict(unittest.TestCase):
    def test_maps_github_states_and_own_verdicts(self) -> None:
        self.assertEqual(fb._normalize_verdict("APPROVED"), fb.APPROVE)
        self.assertEqual(fb._normalize_verdict("approve"), fb.APPROVE)
        self.assertEqual(fb._normalize_verdict("CHANGES_REQUESTED"), fb.REQUEST_CHANGES)
        self.assertEqual(fb._normalize_verdict("REQUEST_CHANGES"), fb.REQUEST_CHANGES)
        for neutral in ("DISMISSED", "COMMENTED", "NONE", ""):
            self.assertEqual(fb._normalize_verdict(neutral), "")


class MainFailOpen(unittest.TestCase):
    def test_noop_when_unconfigured(self) -> None:
        with _env(SIGNAL="override", MERGED="true", PRIOR_VERDICT="CHANGES_REQUESTED"):
            with mock.patch.object(fb, "HINDSIGHT_API_BASE", ""), mock.patch.object(
                fb, "_retain", side_effect=AssertionError("must not call")
            ):
                self.assertEqual(fb.main(), 0)

    def test_retains_on_signal(self) -> None:
        calls: list[fb.Lesson] = []
        with _env(
            SIGNAL="override",
            MERGED="true",
            PRIOR_VERDICT="CHANGES_REQUESTED",
            PR_NUMBER="3",
            **_CONFIG,
        ):
            with mock.patch.object(fb, "HINDSIGHT_API_BASE", _CONFIG["HINDSIGHT_API_BASE"]), (
                mock.patch.object(fb, "HINDSIGHT_BANK_ID", _CONFIG["HINDSIGHT_BANK_ID"])
            ), mock.patch.object(fb, "HINDSIGHT_API_KEY", _CONFIG["HINDSIGHT_API_KEY"]), (
                mock.patch.object(fb, "_retain", side_effect=lambda lesson: calls.append(lesson))
            ):
                rc = fb.main()
        self.assertEqual(rc, 0)
        self.assertEqual(len(calls), 1)

    def test_fails_open_when_retain_raises(self) -> None:
        with _env(SIGNAL="override", MERGED="true", PRIOR_VERDICT="CHANGES_REQUESTED", **_CONFIG):
            with mock.patch.object(fb, "HINDSIGHT_API_BASE", _CONFIG["HINDSIGHT_API_BASE"]), (
                mock.patch.object(fb, "HINDSIGHT_BANK_ID", _CONFIG["HINDSIGHT_BANK_ID"])
            ), mock.patch.object(fb, "HINDSIGHT_API_KEY", _CONFIG["HINDSIGHT_API_KEY"]), (
                mock.patch.object(fb, "_retain", side_effect=TimeoutError("slow"))
            ):
                self.assertEqual(fb.main(), 0)

    def test_noop_when_no_signal(self) -> None:
        with _env(SIGNAL="override", MERGED="false", PRIOR_VERDICT="CHANGES_REQUESTED", **_CONFIG):
            with mock.patch.object(fb, "HINDSIGHT_API_BASE", _CONFIG["HINDSIGHT_API_BASE"]), (
                mock.patch.object(fb, "HINDSIGHT_BANK_ID", _CONFIG["HINDSIGHT_BANK_ID"])
            ), mock.patch.object(fb, "HINDSIGHT_API_KEY", _CONFIG["HINDSIGHT_API_KEY"]), (
                mock.patch.object(fb, "_retain", side_effect=AssertionError("must not call"))
            ):
                self.assertEqual(fb.main(), 0)


if __name__ == "__main__":
    unittest.main()
