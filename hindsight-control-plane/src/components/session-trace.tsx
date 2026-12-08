"use client";

import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, ArrowDownUp, Bot, User, Wrench } from "lucide-react";
import type { SessionTurn } from "@/lib/api";
import { buildTrace, type TraceGroup, type TraceStep } from "@/lib/sessions";
import { JsonViewer } from "@/components/ui/json-viewer";
import { ToneChip, type ChipTone } from "@/components/ui/facet-chip";
import { Spinner } from "@/components/ui/spinner";
import { cn } from "@/lib/utils";

type Translate = (key: string, values?: Record<string, string | number>) => string;

/** Output past this is shown on request: a long one would make the detail pane scroll forever. */
const OUTPUT_CAP = 4000;
/** How close to an edge (px) counts as being at it. */
const EDGE_PX = 80;

// The chip tones the model-call trace uses for its kinds, one per kind of step here.
const KIND_TONE: Record<TraceStep["kind"], ChipTone> = {
  user: "amber",
  assistant: "blue",
  tool: "violet",
};

function duration(ms: number) {
  // No time between a call and its output is a call stamped on arrival with its output (turns sent
  // before clients sent the time they were said), not a tool that took no time.
  if (ms <= 0) return "—";
  if (ms < 1000) return `${ms} ms`;
  const s = ms / 1000;
  if (s < 60) return `${s.toFixed(1)} s`;
  const m = Math.floor(s / 60);
  return `${m}m ${Math.round(s % 60)}s`;
}

function timeOf(ms: number, locale: string) {
  return new Date(ms).toLocaleTimeString(locale, {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

/** The step a search hit points at: the turn it was said in, or the turn carrying a tool's output. */
function stepAt(groups: TraceGroup[], seq: number | null) {
  if (seq === null) return null;
  for (const g of groups) {
    if (g.prompt?.seq === seq) return g.prompt;
    const step = g.steps.find((s) => s.seq === seq || s.outputSeq === seq);
    if (step) return step;
  }
  return null;
}

function kindLabel(step: TraceStep, t: Translate) {
  if (step.kind === "user") return t("roleUser");
  if (step.kind === "assistant") return t("roleAgent");
  return t("traceToolLabel");
}

function StepChip({ step, t }: { step: TraceStep; t: Translate }) {
  const Icon =
    step.kind === "user"
      ? User
      : step.kind === "assistant"
        ? Bot
        : step.error
          ? AlertTriangle
          : Wrench;
  return (
    <ToneChip
      tone={step.error ? "red" : KIND_TONE[step.kind]}
      label={kindLabel(step, t)}
      detail={step.tool}
      monoDetail
      icon={<Icon className="h-3 w-3" aria-hidden />}
      className="shrink-0"
    />
  );
}

/**
 * The session's trace, in the style of the model-call trace: on the left each conversational turn
 * (what the user asked) with its steps, each a chip, a one-line summary, its duration and a bar for
 * where it falls in its turn; on the right the picked step in full.
 *
 * Newest first by default, the order of the rest of the page, with a button to read it oldest
 * first; turns and steps follow the same order, so the direction never changes inside the list.
 * More turns load when either end scrolls into view: older at the far end, newer (when opened at
 * a search hit) at the near end. The newest turn, while the agent is still in it, is marked
 * running; it is "what the agent is working on now".
 */
export function SessionTrace({
  turns,
  focusSeq,
  canLoadOlder,
  canLoadNewer,
  loading,
  onLoad,
  request,
  running,
  t,
  locale,
}: {
  turns: SessionTurn[];
  focusSeq: number | null;
  canLoadOlder: boolean;
  canLoadNewer: boolean;
  loading: "older" | "newer" | null;
  onLoad: (dir: "older" | "newer") => void;
  /** The user's latest request as the watcher read it: the newest turn's title when its own
   *  message is older than what is loaded. */
  request: string;
  running: boolean;
  t: Translate;
  locale: string;
}) {
  const [newestFirst, setNewestFirst] = useState(true);
  const chronological = useMemo(() => buildTrace(turns), [turns]);
  const groups = useMemo(
    () =>
      newestFirst
        ? chronological.map((g) => ({ ...g, steps: [...g.steps].reverse() })).reverse()
        : chronological,
    [chronological, newestFirst]
  );
  const newestKey = chronological.at(-1)?.key ?? null;
  const [picked, setPicked] = useState<string | null>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const nearRef = useRef<HTMLDivElement>(null);
  const farRef = useRef<HTMLDivElement>(null);

  // A search hit picks its step; with nothing picked, the newest step is shown.
  useEffect(() => {
    const hit = stepAt(chronological, focusSeq);
    if (hit) setPicked(hit.key);
    // Only when the hit changes or its turns arrive, not on every poll.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focusSeq, chronological.length]);
  const all = useMemo(
    () => chronological.flatMap((g) => (g.prompt ? [g.prompt, ...g.steps] : g.steps)),
    [chronological]
  );
  const current = all.find((s) => s.key === picked) ?? all.at(-1) ?? null;

  // Keep the reader's place when turns arrive above what is on screen (newer ones, newest first;
  // older ones, oldest first): the list grows upwards by their height, so it is scrolled down by
  // as much. At the top edge it stays there, so newest first keeps showing the newest. Oldest
  // first opens at the bottom, where the newest is.
  const shape = useRef({ height: 0, top: 0, lo: null as number | null, hi: null as number | null });
  useLayoutEffect(() => {
    const el = listRef.current;
    if (!el) return;
    const was = shape.current;
    const seqs = turns.map((x) => x.seq);
    const lo = seqs.length ? Math.min(...seqs) : null;
    const hi = seqs.length ? Math.max(...seqs) : null;
    if (was.lo === null) {
      if (!newestFirst && focusSeq === null) el.scrollTop = el.scrollHeight;
    } else {
      const above = newestFirst
        ? hi !== null && was.hi !== null && hi > was.hi
        : lo !== null && lo < was.lo;
      if (above && was.top > EDGE_PX) el.scrollTop = was.top + (el.scrollHeight - was.height);
    }
    shape.current = { height: el.scrollHeight, top: el.scrollTop, lo, hi };
  }, [turns, focusSeq, newestFirst]);
  const flip = () => {
    setNewestFirst((v) => !v);
    shape.current.lo = null; // a flipped list starts over at its newest end
  };

  // More turns load when either end of the list scrolls into view: no buttons.
  const loadRef = useRef(onLoad);
  loadRef.current = onLoad;
  useEffect(() => {
    const root = listRef.current;
    if (!root || typeof IntersectionObserver === "undefined") return;
    const watch = (el: HTMLElement | null, dir: "older" | "newer", on: boolean) => {
      if (!el || !on) return null;
      const o = new IntersectionObserver(
        (entries) => entries.some((e) => e.isIntersecting) && loadRef.current(dir),
        { root, rootMargin: "200px 0px" }
      );
      o.observe(el);
      return o;
    };
    const top = newestFirst ? "newer" : "older";
    const bottom = newestFirst ? "older" : "newer";
    const can = { older: canLoadOlder, newer: canLoadNewer };
    const observers = [
      watch(nearRef.current, top, can[top] && !loading),
      watch(farRef.current, bottom, can[bottom] && !loading),
    ];
    return () => observers.forEach((o) => o?.disconnect());
  }, [canLoadOlder, canLoadNewer, loading, newestFirst]);

  const edge = (dir: "older" | "newer") =>
    loading === dir ? (
      <Spinner size="sm" />
    ) : dir === "older" && !canLoadOlder && turns.length > 0 ? (
      t("traceStart")
    ) : null;

  return (
    <div className="grid min-w-0 gap-4 md:grid-cols-[minmax(260px,5fr)_7fr]">
      <div className="flex min-w-0 flex-col overflow-hidden rounded-xl border border-border/60 bg-card">
        <div className="flex items-center justify-between gap-2 border-b border-border/60 px-3 py-2 text-xs text-muted-foreground">
          <span>{t("traceTurns", { count: chronological.length })}</span>
          <button
            type="button"
            onClick={flip}
            className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 hover:bg-muted hover:text-foreground"
          >
            <ArrowDownUp className="h-3 w-3" aria-hidden />
            {newestFirst ? t("traceNewestFirst") : t("traceOldestFirst")}
          </button>
        </div>
        <div
          ref={listRef}
          onScroll={() => listRef.current && (shape.current.top = listRef.current.scrollTop)}
          className="max-h-[70vh] min-w-0 overflow-y-auto p-2"
        >
          <div
            ref={nearRef}
            className="flex min-h-5 items-center justify-center text-xs text-muted-foreground"
          >
            {edge(newestFirst ? "newer" : "older")}
          </div>
          {groups.length === 0 ? (
            <p className="px-2 py-6 text-center text-xs text-muted-foreground">
              {t("timelineEmpty")}
            </p>
          ) : (
            <ol className="space-y-3">
              {groups.map((g) => (
                <GroupRows
                  key={g.key}
                  group={g}
                  title={g.prompt?.text ?? (g.key === newestKey && request ? request : null)}
                  running={running && g.key === newestKey}
                  picked={current?.key ?? null}
                  onPick={setPicked}
                  t={t}
                  locale={locale}
                />
              ))}
            </ol>
          )}
          <div
            ref={farRef}
            className="flex min-h-5 items-center justify-center text-xs text-muted-foreground"
          >
            {edge(newestFirst ? "older" : "newer")}
          </div>
        </div>
      </div>

      <div className="min-w-0 self-start rounded-xl border border-border/60 bg-card p-4 md:sticky md:top-4 md:max-h-[calc(70vh+2.5rem)] md:overflow-y-auto">
        {current ? (
          <StepDetail step={current} t={t} locale={locale} />
        ) : (
          <p className="py-6 text-center text-xs text-muted-foreground">{t("tracePick")}</p>
        )}
      </div>
    </div>
  );
}

function GroupRows({
  group,
  title,
  running,
  picked,
  onPick,
  t,
  locale,
}: {
  group: TraceGroup;
  title: string | null;
  running: boolean;
  picked: string | null;
  onPick: (key: string) => void;
  t: Translate;
  locale: string;
}) {
  const span = Math.max(group.end - group.start, 1);
  const tools = group.steps.filter((s) => s.kind === "tool").length;
  const failed = group.steps.some((s) => s.error);
  return (
    <li className="min-w-0">
      {/* The turn: what the user asked, and what it took (still going, when the agent is in it). */}
      <button
        type="button"
        data-seq={group.prompt?.seq}
        onClick={() => group.prompt && onPick(group.prompt.key)}
        className={cn(
          "w-full rounded-md px-2 py-1.5 text-left transition-colors",
          group.prompt && picked === group.prompt.key ? "bg-muted" : "hover:bg-muted/50"
        )}
      >
        <div className="flex min-w-0 items-start gap-2">
          {running ? (
            <Spinner size="sm" className="mt-0.5 shrink-0" />
          ) : (
            <span
              className={cn(
                "mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full",
                failed ? "bg-red-500" : "bg-green-500"
              )}
            />
          )}
          <span className="line-clamp-2 min-w-0 flex-1 text-sm font-medium">
            {title ?? t("traceNoPrompt")}
          </span>
          {running && <ToneChip tone="emerald" label={t("traceRunning")} className="shrink-0" />}
        </div>
        <div className="mt-0.5 pl-3.5 font-mono text-[10px] text-muted-foreground">
          {timeOf(group.start, locale)}
          {tools > 0 && ` · ${t("traceToolCount", { count: tools })}`}
          {` · ${duration(group.end - group.start)}`}
        </div>
      </button>
      {group.steps.length > 0 && (
        <ol className="ml-2.5 space-y-0.5 border-l border-border pl-1.5">
          {group.steps.map((step) => (
            <li key={step.key}>
              <StepRow
                step={step}
                start={group.start}
                span={span}
                selected={picked === step.key}
                onClick={() => onPick(step.key)}
                t={t}
                locale={locale}
              />
            </li>
          ))}
        </ol>
      )}
    </li>
  );
}

/** One step, like a span of the model-call trace: chip, summary, duration, and its bar. */
function StepRow({
  step,
  start,
  span,
  selected,
  onClick,
  t,
  locale,
}: {
  step: TraceStep;
  start: number;
  span: number;
  selected: boolean;
  onClick: () => void;
  t: Translate;
  locale: string;
}) {
  const left = Math.min(98, Math.max(0, ((step.start - start) / span) * 100));
  const width = Math.max(2, Math.min(100 - left, ((step.end - step.start) / span) * 100));
  return (
    <button
      type="button"
      data-seq={step.outputSeq ?? step.seq}
      onClick={onClick}
      className={cn(
        "w-full scroll-my-24 rounded-md px-2 py-1.5 text-left transition-colors",
        selected ? "bg-muted" : "hover:bg-muted/50"
      )}
    >
      <div className="flex min-w-0 items-center gap-2">
        <StepChip step={step} t={t} />
        <span className="min-w-0 flex-1 truncate font-mono text-xs text-muted-foreground">
          {step.text.split("\n")[0]}
        </span>
        <span className="shrink-0 font-mono text-[10px] text-muted-foreground">
          {step.kind === "tool" ? duration(step.end - step.start) : timeOf(step.start, locale)}
        </span>
      </div>
      <div className="relative mt-1 h-1.5 rounded bg-muted/40">
        <div
          className={cn(
            "absolute top-0 h-full rounded",
            step.error ? "bg-red-500/70" : "bg-primary/70"
          )}
          style={{ left: `${left}%`, width: `${width}%` }}
        />
      </div>
    </button>
  );
}

/** The picked step in full, laid out like a model call's details. */
function StepDetail({ step, t, locale }: { step: TraceStep; t: Translate; locale: string }) {
  const [all, setAll] = useState(false);
  useEffect(() => setAll(false), [step.key]);
  const output = step.output ?? "";
  const long = output.length > OUTPUT_CAP;
  const answered = step.outputSeq !== undefined;
  return (
    <div className="space-y-4">
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        <StepChip step={step} t={t} />
        {step.error && (
          <ToneChip
            tone="red"
            label={t("traceError")}
            icon={<AlertTriangle className="h-3 w-3" aria-hidden />}
          />
        )}
      </div>
      <div className="grid grid-cols-1 gap-x-4 gap-y-2 text-sm sm:grid-cols-2">
        <div>
          <span className="text-muted-foreground">{t("traceStarted")}</span>{" "}
          <span className="font-mono">{new Date(step.start).toLocaleString(locale)}</span>
        </div>
        {step.kind === "tool" && (
          <div>
            <span className="text-muted-foreground">{t("traceDuration")}</span>{" "}
            <span className="font-mono">
              {answered ? duration(step.end - step.start) : t("traceRunning")}
            </span>
          </div>
        )}
        <div>
          <span className="text-muted-foreground">{t("traceTurnSeq")}</span>{" "}
          <span className="font-mono">
            #{step.seq}
            {answered && step.outputSeq !== step.seq && ` → #${step.outputSeq}`}
          </span>
        </div>
      </div>

      {step.kind === "tool" ? (
        <>
          {step.args !== undefined && (
            <div>
              <h4 className="mb-2 text-sm font-semibold">{t("traceInput")}</h4>
              <JsonViewer value={step.args} className="bg-muted max-h-[320px] overflow-y-auto" />
            </div>
          )}
          <div>
            <h4 className="mb-2 text-sm font-semibold">{t("traceOutput")}</h4>
            {!answered ? (
              <p className="text-xs text-muted-foreground">{t("traceNoOutput")}</p>
            ) : (
              <>
                <JsonViewer
                  value={
                    output
                      ? long && !all
                        ? `${output.slice(0, OUTPUT_CAP)}…`
                        : output
                      : t("noOutput")
                  }
                  className={cn(
                    "max-h-[420px] overflow-y-auto",
                    step.error
                      ? "bg-red-50 dark:bg-red-900/20 text-red-800 dark:text-red-300"
                      : "bg-muted"
                  )}
                />
                {long && !all && (
                  <button
                    type="button"
                    onClick={() => setAll(true)}
                    className="mt-1 text-xs text-primary hover:underline"
                  >
                    {t("showAll", { count: output.length })}
                  </button>
                )}
              </>
            )}
          </div>
        </>
      ) : (
        <div>
          <h4 className="mb-2 text-sm font-semibold">{t("traceMessage")}</h4>
          <JsonViewer
            value={step.text}
            className={cn(
              "max-h-[420px] overflow-y-auto",
              step.kind === "user" ? "bg-amber-500/10" : "bg-muted"
            )}
          />
        </div>
      )}
    </div>
  );
}
