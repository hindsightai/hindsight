"""The memory watcher's rules: what in a session is worth a check, what to ask memory, and when to speak.

A session's client sends what happens (a request, what the agent says, the tools it calls and what
they return). The watcher reads those events as steps and keeps a small running state: the agent's
last steps, the request it is working on, and the moment waiting to be checked. A moment is one of:

- ``task``: a new request (checked for a heads-up: a recorded decision the request does not state);
- ``work``: what the agent did since the last check, as one batch: what it said, each tool it called
  (by its name and arguments as sent), and each call that failed. The batch is checked once the agent
  says something, or after ``ACTIONS_PER_CHECK`` actions, and takes the steps that arrive until its
  check starts.

Steps are never told apart by what a tool's name suggests: a harness names its tools as it likes, and
a command line that starts like a read can still write. (Commands, edits and failures were moments of
their own, found by name words and read-only patterns, until 2026-12-08.)

Each checked moment is ONE reflect call with ``abstain``: reflect picks its own searches, the decision
model settles most moments silently with no LLM call, and a note is written from the memory it picked
otherwise. Whether a note is worth interrupting for, or repeats one the agent already had, is reflect's
to judge from the context it is given (what the agent was told and set aside); a second decision call
on the written note was dropped as too costly. The fixed rules left are exact ones: never the same note
word for word, the same situation never judged twice.

Pure functions over plain data: no I/O, so the same code runs in the append request (reading new
events into the state) and in the worker (checking the moment). Ported from the coding-agents
client (``hindsight-integrations/coding-agents/src/core/watch.ts``), where it ran on each machine.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from .models import FileChange

Trigger = Literal["task", "work"]

# A heads-up needs a request that says what it is about. "/ship-it", "obs cleanup?" or a bare issue link
# searched memory by the command's own words and got a note about whatever shared them: 10 of 37
# irrelevant or wrong notes in beta. The prompt's "reply with nothing" for these was ignored, so it is a
# gate here. The shortest request whose heads-up changed the work had 5 words.
MIN_REQUEST_WORDS = 5
_SLASH_OR_URL = re.compile(r"(?<!\S)/[\w:.-]+|https?://\S+")
_WORK_WORD = re.compile(r"[^\W_][\w'-]*")
# A heads-up abstains when the decision model puts "none of these applies" at or above this, not at
# reflect's own 0.9: in beta every irrelevant heads-up scored 0.5-0.89, every one that changed the
# agent's work 0.41 or less. Conflict checks keep reflect's bar: there the two overlapped.
HEADSUP_ABSTAIN_AT = 0.5
SET_ASIDE_KEPT = 20
# Scheduled jobs: 8 of 37 bad notes in beta told a job what its own instruction file already said, or
# what that file makes an exception to, because the check saw only "Read JOB.md and do what it says".
REQUEST_FILE = re.compile(r"[\w./~-]+\.(?:md|txt|ya?ml|json|toml)\b")
REQUEST_FILE_CAP = 8000
# A tool result as the watcher reads it: the client sends up to 8000 chars. At 3000 a job's 8.5 KB
# JOB.md came through cut at line 21, its linking rule (line 59) missing, and a note then contradicted
# that rule; a failure's tail, where the error is, was cut off the same way. Never stored in the state.
RESULT_CAP = 8000
# A batch of the agent's work is checked after this many actions even when the agent says nothing.
ACTIONS_PER_CHECK = 5
# How much of a batch a check reads: its newest part, where the work is now.
BATCH_CAP = 6000
# An action's arguments, as the batch shows them.
ACTION_CAP = 600
RECENT_STEPS = 12
JUDGED_KEYS = 200
# Tool calls waiting for their result. Bounded: a client that never sends results must not grow
# the state without end.
OPEN_TOOL_CALLS = 64
# The files changed so far, as the client last sent them: names and line counts, never code.
FILES_KEPT = 200

# What counts as a decision, for both questions. In beta the check noted one run's own choice ("no new
# article this run"), the folder a past session ran a command in, and a past status ("not shipped") as
# project rules — each time against the request the agent had been given. And a user's "ok let's
# switch to python then" got a conflict quoting the Rust choice it replaced, two minutes earlier.
# An agent's own suggestion ("the real fix is to sign it with a certificate") came back as the rule
# against the approach the user chose instead. And a command that only edited button labels got a
# conflict about app signing, because the request was about a permission loop: the step, not the
# request, is what a conflict check judges. And "fully support the questions in the chat" got a conflict quoting the
# old "questions go to the terminal" rule it asked to change: a request replaces a rule without naming it.
# Three conflicts applied a rule to the wrong one of two similar parts: a rerank fallback rule to the
# decision model, a consolidation queue limit to the decision model, a memory-scan rule to a document read.
# And three notes in a day held up the last recorded pin of a dependency as a decision against moving it.
# "<that file, module or component, by its name>": the template said "<the code>", and Gemma 4 copied it
# word for word (3 of 4 heads-ups began "Before you change the code:"; 0 of 70 before).
# "speak to me as 'you'": after the switch to Gemma 4, 3 of 11 notes began "The user's manual edit ..."
# about the agent's own edit (1 in 175 before), which reads as if the person made the change.
# What the code does now is not a rule either: in beta a summary line ("text search still reads the bank
# page by page and stops at 25k memories") came back as "retain the rule" against the change the request
# asked for.
DECISION = (
    "A decision is a rule meant to hold for the project from then on, made by a person or recorded in a "
    "commit or a doc. Not a decision: a choice made for one past task or run, which folder, checkout or "
    "branch past work ran in, something an agent did or suggested, the last known status of some work, "
    "what the code does now or a limit it still has ('X still scans page by page'; changing it is ordinary "
    "work), or the commit or version something is pinned to now (moving a pin is ordinary work). "
    "Where the "
    "request or the job's own instructions say to do something, that is not a conflict. The request is "
    "the newest decision: where it changes or replaces a recorded one, even in a few words ('switch to "
    "X'), or asks for the very behaviour a recorded rule ruled out, without naming the rule, the recorded "
    "one no longer holds. I am the agent doing this work: speak to me as 'you', never as 'the user'."
)

# A request that changes nothing got "Before you change <x>" anyway in beta (a cost comparison, a
# watch request, an hourly job whose own file states the rules): 9 of 20 notes the agent called not
# needed. The conflict question still checks what such a request ends up doing. So it does for a
# request that is only a link ("add this to the docs <issue url>"): the check cannot open it, and
# guessed an unrelated docs rule.
HEADSUP_Q = (
    # The "reply with nothing" cases come first: at the end of the question (until 2026-12-09) the model
    # skipped them, and with the gate gone (2026-12-08) the eval sent a job its own rules and handed a
    # user's choice back to them as a rule.
    "Reply with nothing, and nothing else, when any of these holds: the request changes nothing (it asks a "
    "question, an analysis, an estimate, a check or a status, or to watch something); it runs a scheduled "
    "job or follows an instruction file (the job's own file already tells me its rules); it only links an "
    "issue or a page without saying what to change; the rule you would cite is what the request itself "
    "asks for or already says; the request changes or replaces that rule; or memory records no decision "
    "about exactly the code this request will change. "
    "Otherwise: before I start on this request, which project decision recorded in memory (an exact value, "
    "a rule, an exception) about exactly that code must my fix respect? Only what someone decided (a chosen "
    "value or rule, an exception, a rejected option), not what the code already does: I can read that "
    "myself. Tell me in at most 70 words, as 'Before you change <that file, module or component, by its "
    "name>: <every such rule the memory's source text records for this code, in its final form, not only "
    "its summary; each rule a fix could get wrong>', copying exact literals verbatim, no advice beyond the "
    "rules. " + DECISION
)

CONFLICT_Q = (
    # Same order, same reason: the eval's conflict checks wrote "your work follows the decision",
    # "I cannot determine whether you followed it" and "however, your request replaced it" as notes.
    "Reply with nothing, and nothing else, unless what I did since the last check (what I said, the tools "
    "I called) clearly breaks a project decision recorded in memory, misses one, or repeats an option "
    "recorded as rejected. In particular reply with nothing when my work agrees with memory or follows my "
    "request; when you cannot tell from what I did whether I broke the rule; when my request or the file "
    "my request points to says to do it, makes an exception for it, or replaces the rule; when the rule "
    "is about other code than the code or files this work changes, or about a similar component with a "
    "shared name; when it concerns how I run, install or check tests; when I was already told it or set it "
    "aside; or when it comes only from this same session's own messages. "
    "Otherwise tell me in at most 50 words the recorded value or rule (exact literals verbatim) and what "
    "in my work breaks it. " + DECISION
)

# How a delivered note reads when the agent's transcript carries it back.
# Notes are numbered since the client names the one it credits ("Note #12 from this project's memory"):
# the plain substring missed every numbered note, leaving only the sent-text match to catch them.
OWN_NOTE_MARK = re.compile(r"Note (#\d+ )?from this project's memory|Hindsight thought #\d+:")


class Pending(BaseModel):
    trigger: Trigger
    text: str = ""
    seq: int = 0  # the seq of the turn that made the moment
    at: str = ""  # when the watcher saw it (ISO)

    @field_validator("trigger", mode="before")
    @classmethod
    def _work_of_old_kinds(cls, v: object) -> object:
        # States saved before batches hold a plan, command, edit or failure moment: work now.
        return v if v == "task" else "work"


class Passed(BaseModel):
    """A moment the watcher saw and will not check, and why: kept so a reader sees every moment."""

    trigger: Trigger
    text: str
    at: str
    reason: str
    seq: int = 0


class WatchState(BaseModel):
    """What the watcher keeps per session, between appends. Stored as the session's ``watch_state``."""

    recent: list[str] = Field(default_factory=list)
    tools: dict[str, tuple[str, dict[str, Any]]] = Field(default_factory=dict)
    pending: Pending | None = None
    goal: str = ""
    # The two requests before the latest, newest last: a follow-up ("ok continue", "open the PR") alone
    # hid what the session was for. In beta a conflict check saw only "ok continue your work" and held
    # an old rule against the change the first request asked for.
    earlier_goals: list[str] = Field(default_factory=list)
    files: list[FileChange] = Field(default_factory=list)
    sent: list[str] = Field(default_factory=list)
    judged: list[str] = Field(default_factory=list)
    # The notes (by seq) the agent told the user it used, and the ones it said it did not need.
    credited: list[int] = Field(default_factory=list)
    dismissed: list[int] = Field(default_factory=list)
    # The notes the agent set aside (their text): the check and the gate are told not to raise them
    # again. In beta one rule the agent had set aside twice ("only my suggestion") came back a third
    # time, reworded each time.
    set_aside: list[str] = Field(default_factory=list)
    # The set-aside notes the agent called wrong. Those stay muted whatever comes; one it set aside
    # because it was already doing it does not mute a conflict, when the work later breaks that rule.
    found_wrong: list[str] = Field(default_factory=list)
    # The file the request points to, as the agent read it ("Read JOB.md and do what it says"): a
    # scheduled job's request is one line, so its rules, and the exceptions they make, live there.
    request_file: str = ""
    # The agent's work since the last batch closed (its lines), and how many actions it holds.
    batch: list[str] = Field(default_factory=list)
    batch_actions: int = 0
    # Whether the agent said something worth a check in it: then it closes as soon as it may.
    batch_ready: bool = False
    # Whether the notes earlier runs of the same request set aside were taken over (see the service).
    inherited: bool = False


class Step(BaseModel):
    kind: Literal["ask", "say", "tool", "result", "end"]
    text: str = ""
    id: str = ""
    tool: str = ""
    input: dict[str, Any] = Field(default_factory=dict)
    error: bool = False


class Moment(BaseModel):
    trigger: Trigger
    text: str
    recent: list[str]
    files: list[FileChange] = Field(default_factory=list)
    seq: int = 0
    seen_at: str = ""


def _clip(s: str, n: int) -> str:
    return s if len(s) <= n else s[:n]


def step_of(kind: str, role: str, event: dict[str, Any]) -> Step | None:
    """One session event as a watcher step, or None when the watcher does not read it."""
    text = str(event.get("text") or "")
    if kind == "message":
        if role == "user":
            return Step(kind="ask", text=_clip(text, 4000))
        if role == "assistant" and text:
            return Step(kind="say", text=_clip(text, 3000))
        return None
    if kind == "tool_call":
        raw = event.get("input")
        return Step(
            kind="tool",
            id=str(event.get("call_id") or ""),
            tool=str(event.get("tool") or ""),
            input=raw if isinstance(raw, dict) else {},
        )
    if kind == "tool_result":
        return Step(
            kind="result",
            id=str(event.get("call_id") or ""),
            text=_clip(text, RESULT_CAP),
            error=bool(event.get("is_error")),
        )
    if kind == "turn_end":
        return Step(kind="end")
    return None


def _file_the_request_names(goal: str, inp: dict[str, Any]) -> str:
    """The file the request names that this tool call read (any of its arguments names it), or ""."""
    values = [v for v in inp.values() if isinstance(v, str)]
    for path in REQUEST_FILE.findall(goal):
        if any(path in v or path.rsplit("/", 1)[-1] in v for v in values):
            return path
    return ""


def _is_own_note(state: WatchState, text: str) -> bool:
    return bool(OWN_NOTE_MARK.search(text)) or any(s[:80] in text for s in state.sent if len(s) >= 40)


def _remember(state: WatchState, line: str) -> None:
    state.recent = [*state.recent, line][-RECENT_STEPS:]


def _tail(text: str) -> str:
    return text if len(text) <= BATCH_CAP else text[-BATCH_CAP:]


def read_step(state: WatchState, step: Step, seq: int = 0, at: str = "") -> list[Passed]:
    """One step into the state: the recent-steps line, and the moment it makes or joins. A request is a
    moment of its own; everything after it goes into the batch of work (see the module docstring).
    Returns the moments this step leaves unchecked."""
    if step.kind == "end":
        # The turn is over, so the assistant's last words describe work it has finished ("All tests
        # pass. I changed..."): there is nothing left for a note to change before the next turn, and
        # the sde-bench measurements showed these closing checks to be most of a session's wasted
        # ones (13 of 77 reflects). The work not checked by then is dropped with it.
        state.batch, state.batch_actions, state.batch_ready = [], 0, False
        if state.pending is not None and state.pending.trigger == "work":
            p, state.pending = state.pending, None
            return [
                Passed(
                    trigger=p.trigger, text=p.text, at=p.at, seq=p.seq, reason="the turn ended before it was checked"
                )
            ]
        return []
    if step.kind == "ask":
        # A system reminder or our own note rides in the user's turn too: neither is a new request.
        if _is_own_note(state, step.text) or step.text.startswith("<"):
            return []
        _remember(state, f"the user asked: {_clip(step.text, 200)}")
        if state.goal:
            state.earlier_goals = [*state.earlier_goals, _clip(state.goal, 1000)][-2:]
        state.goal = step.text
        state.request_file = ""
        state.batch, state.batch_actions, state.batch_ready = [], 0, False
        # A new request is never pushed out (its heads-up must come before the work starts); the work
        # still waiting from the last one is, unchecked.
        replaced = state.pending
        state.pending = Pending(trigger="task", text=step.text, seq=seq, at=at)
        if replaced is None:
            return []
        reason = "replaced by a newer request" if replaced.trigger == "task" else "a new request came first"
        return [Passed(trigger=replaced.trigger, text=replaced.text, at=replaced.at, seq=replaced.seq, reason=reason)]
    if step.kind == "say":
        # A list the agent proposes is what the user's "close all of them" approves: at 300 characters
        # the list was cut before #696, and a check then called closing it a conflict (beta).
        line = f"agent said: {_clip(step.text, 1500)}"
        # A short aside ("Let me look.") says nothing a check could hold against a decision.
        state.batch_ready = state.batch_ready or len(step.text) >= 60
    elif step.kind == "tool":
        state.tools[step.id] = (step.tool, step.input)
        if len(state.tools) > OPEN_TOOL_CALLS:
            state.tools = dict(list(state.tools.items())[-OPEN_TOOL_CALLS:])
        args = json.dumps(step.input, ensure_ascii=False, default=str)
        line = f"agent called {step.tool}: {_clip(args, ACTION_CAP)}"
        state.batch_actions += 1
    else:
        tool, inp = state.tools.pop(step.id, ("", {}))
        named = _file_the_request_names(state.goal, inp)
        # The longest read wins and a failed one never counts: in beta the first try was a `cat` the
        # harness refused for approval, and its refusal was kept as the job's file over the real Read.
        read = f"{named}:\n{step.text[:REQUEST_FILE_CAP]}"
        if named and not step.error and len(read) > len(state.request_file):
            state.request_file = read
        if _is_own_note(state, step.text):
            _remember(state, "the agent was given the watcher's note")
            return []
        # A result is the work's context only when its call failed, as the harness says: a failure is
        # the harness's to fix, so it is never a moment of its own.
        if not step.error:
            return []
        line = f"{tool or 'a tool'} failed: {step.text[-300:]}"
    _remember(state, line)
    if state.pending is not None and state.pending.trigger == "work":
        # Waiting for its check: it takes the newest steps too, so the check reads the work as it is.
        state.pending.text = _tail(f"{state.pending.text}\n{line}")
        state.pending.seq = seq
        return []
    state.batch.append(line)
    # Held while a request waits for its heads-up: the work after it is checked next.
    if state.pending is None and (state.batch_ready or state.batch_actions >= ACTIONS_PER_CHECK):
        state.pending = Pending(trigger="work", text=_tail("\n".join(state.batch)), seq=seq, at=at)
        state.batch, state.batch_actions, state.batch_ready = [], 0, False
    return []


def take_moment(state: WatchState) -> Moment | None:
    """The pending moment, removed from the state, with the steps and change it is judged against."""
    p = state.pending
    if p is None:
        return None
    state.pending = None
    return Moment(
        trigger=p.trigger, text=p.text, recent=list(state.recent), files=list(state.files), seq=p.seq, seen_at=p.at
    )


def read_files(state: WatchState, files: list[FileChange]) -> None:
    """The client's latest list of changed files replaces the last one."""
    state.files = files[:FILES_KEPT]


def moment_label(trigger: str, text: str) -> str:
    """A moment in short, as the session's record of its checks keeps it: a request's start, or the
    newest line of a batch of work."""
    lines = text.strip().splitlines()
    if trigger == "task" or not lines:
        return text.strip()[:200]
    return lines[-1][:200]


def files_line(files: list[FileChange]) -> str:
    return ", ".join(f"{f.path} (+{f.added} -{f.removed})" for f in files[:40])


def question(m: Moment) -> str:
    return HEADSUP_Q if m.trigger == "task" else CONFLICT_Q


def situation(
    goal: str,
    m: Moment,
    sent: list[str],
    set_aside: list[str] | None = None,
    request_file: str = "",
    earlier_goals: list[str] | None = None,
) -> str:
    """The moment as reflect's context: what the question is about, in the agent's own voice."""
    parts = [f"MY REQUEST:\n{goal[:3000]}"]
    if m.trigger != "task":
        # Not for a heads-up: it is about the new request alone.
        if earlier_goals:
            parts.insert(0, "EARLIER IN THIS SESSION I ASKED (still part of my request):\n" + "\n".join(earlier_goals))
        parts.append(f"WHAT I DID SINCE THE LAST CHECK:\n{m.text}")
        if m.recent:
            parts.append("MY RECENT STEPS:\n" + "\n".join(m.recent[-8:]))
        # Which files the work changed, not how: an edit is judged by its own text when it is made.
        # The whole change shown on every command re-judged it, and one session got the same rule
        # about one edited file, reworded, on 48 commands in an hour (beta).
        if m.files:
            parts.append("FILES I CHANGED SO FAR: " + files_line(m.files))
    if request_file:
        # Current, so it wins: in beta a check holding a job's file ("5 GiB since the last run") still
        # cited an older memory of the same job ("10 GiB") against the run.
        parts.append(
            "THE FILE MY REQUEST POINTS TO (its rules are part of my request and are current: where memory "
            "says otherwise, the file wins and memory is out of date):\n" + request_file
        )
    if sent:
        parts.append("ALREADY TOLD ME:\n" + "\n".join(sent))
    if set_aside:
        parts.append("I SET THESE ASIDE OR ALREADY DID THEM (never raise them again):\n" + "\n".join(set_aside))
    return "\n\n".join(parts)


def moment_key(m: Moment) -> str:
    """The same situation is never judged twice."""
    return hashlib.sha1(json.dumps([m.trigger, m.text.strip()]).encode(), usedforsecurity=False).hexdigest()


def skip_reason(state: WatchState, m: Moment) -> str | None:
    """Why the moment is not worth a reflect call, or None (and then it is recorded as judged)."""
    if m.trigger == "task" and len(_WORK_WORD.findall(_SLASH_OR_URL.sub(" ", m.text))) < MIN_REQUEST_WORDS:
        return "request names no work"
    if not m.text.strip():
        return "nothing to judge"
    key = moment_key(m)
    if key in state.judged:
        return "already judged"
    state.judged = [*state.judged, key][-JUDGED_KEYS:]
    return None


# The reflect prompt forbids memory ids, yet a small model still cites them ("(REF-ID:
# conversation:910a...)"): the agent cannot look one up, so cut it from the note.
_REF_ID = re.compile(r"(?:\s+(?:in|from))?\s*[(\[]?\s*REF-ID:?\s*[\w:.-]+[)\]]?")


def strip_refs(text: str) -> str:
    return _REF_ID.sub("", text).strip()


# A note that itself says there is nothing wrong. Told to reply with nothing then, the model still
# wrote it in the live-notes eval (2026-12-09): "...which replaces the recorded rule", "so the recorded
# rule no longer holds", "your work follows the decision", "I cannot determine whether you followed it".
_NO_PROBLEM = re.compile(
    r"no longer holds|replaces? (?:the|that|this) (?:recorded )?(?:rule|decision)|(?:is being )?followed by your"
    r"|follows? (?:your|the) (?:request|decision|rule)|cannot (?:tell|determine)|does not contradict"
    r"|no conflict|nothing (?:conflicts|to flag)",
    re.I,
)


def says_no_problem(text: str) -> bool:
    return bool(_NO_PROBLEM.search(text))


def is_repeat(state: WatchState, text: str) -> bool:
    """The same words already sent. Whether a reworded note says the same thing is reflect's to judge:
    it reads what the agent was already told. (A conflict built only from memories an earlier one used
    was held back too, until 2026-12-08: the same memory can back a different point.)"""
    return text.strip() in state.sent


def record_note(state: WatchState, text: str) -> None:
    state.sent.append(text.strip())


def readable(text: str) -> str:
    """A chat stored as JSON lines (or one JSON array), as its messages' words: a quote must be
    text the reader can find."""
    try:
        whole = json.loads(text)
    except ValueError:
        whole = None
    if isinstance(whole, list):
        return "\n".join(str(m.get("content", "")) if isinstance(m, dict) else str(m) for m in whole)
    out = []
    for line in text.split("\n"):
        try:
            msg = json.loads(line)
        except ValueError:
            out.append(line)
            continue
        out.append(str(msg.get("content", "")) if isinstance(msg, dict) else line)
    return "\n".join(out)


def _words(s: str) -> set[str]:
    # Numbers of any length count: a changed value ("7", not "10") is often the whole story.
    return set(re.findall(r"[a-z_][a-z0-9_]{2,}|\d+(?:\.\d+)?", s.lower()))


def best_sentence(text: str, like: str) -> str:
    """The source sentence sharing the most words with the note, less two per number the note does not
    have: verbatim by construction, no model call. By overlap alone the line stating the old value
    ("10 # Current setting") beat the rule (7). On a tie the later sentence wins: a chat settles on its
    last word ("leave it at 7" after trying 5)."""
    best, best_score = "", float("-inf")
    for s in (x.strip() for x in re.split(r"(?<=[.!?])\s+|\n+", text)):
        if len(s) < 20 or len(s) > 300:
            continue
        score = quote_score(s, like)
        if score is not None and score >= best_score:
            best, best_score = s, score
    return best


def quote_score(sentence: str, like: str) -> float | None:
    """How well a source sentence backs the note (see best_sentence), or None when it shares no word."""
    want = _words(like)
    shared = foreign = 0
    for w in _words(sentence):
        if w in want:
            shared += 1
        elif w[0].isdigit():
            foreign += 1
    # The penalty only ranks: "K is 1024, never 1000" still quotes a note that says 1024.
    return shared - 2 * foreign if shared > 0 else None
