"use client";

import { useEffect, useMemo, useState } from "react";
import { AlertTriangle, Bot, ChevronRight, MessageSquare, User, Wrench } from "lucide-react";
import type { SessionTurn } from "@/lib/api";
import { buildTrace, type TraceGroup, type TraceStep } from "@/lib/sessions";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { cn } from "@/lib/utils";

type Translate = (key: string, values?: Record<string, string | number>) => string;

/** Output past this is shown on request: a long one would make the detail pane scroll forever. */
const OUTPUT_CAP = 4000;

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

/**
 * The session's trace, laid out like an observability tool's session view: on the left each
 * conversational turn (what the user asked) with its steps (what the agent said, each tool call
 * with its duration), as a tree or as a timeline of bars; on the right the picked step in full,
 * the tool's arguments as a table and its output.
 */
export function SessionTrace({
  turns,
  focusSeq,
  t,
  locale,
  header,
  footer,
}: {
  turns: SessionTurn[];
  focusSeq: number | null;
  t: Translate;
  locale: string;
  /** Above the list: the search, and "load newer". */
  header?: React.ReactNode;
  /** Under the list: how many turns are loaded, and "load older" (it loads when scrolled into view). */
  footer?: React.ReactNode;
}) {
  const groups = useMemo(() => buildTrace(turns), [turns]);
  const [view, setView] = useState<"tree" | "timeline">("tree");
  const [picked, setPicked] = useState<string | null>(null);
  const [closed, setClosed] = useState<Set<string>>(new Set());

  // A search hit picks its step; with nothing picked, the newest step is shown.
  useEffect(() => {
    const hit = stepAt(groups, focusSeq);
    if (hit) setPicked(hit.key);
    // Only when the hit changes or its turns arrive, not on every poll.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focusSeq, groups.length]);
  const all = useMemo(
    () => groups.flatMap((g) => (g.prompt ? [g.prompt, ...g.steps] : g.steps)),
    [groups]
  );
  const newest = groups[0] ? (groups[0].steps.at(-1) ?? groups[0].prompt) : null;
  const current = all.find((s) => s.key === picked) ?? newest;

  const toggle = (key: string) =>
    setClosed((c) => {
      const next = new Set(c);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });

  return (
    <div className="grid min-w-0 gap-4 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
      <section className="min-w-0 rounded-xl border border-border/60 bg-card">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border/60 px-3 py-2">
          <div className="inline-flex rounded-md border border-border/60 p-0.5 text-xs">
            {(["tree", "timeline"] as const).map((v) => (
              <button
                key={v}
                type="button"
                onClick={() => setView(v)}
                className={cn(
                  "rounded px-2.5 py-1",
                  view === v
                    ? "bg-muted font-medium text-foreground"
                    : "text-muted-foreground hover:text-foreground"
                )}
              >
                {v === "tree" ? t("traceTree") : t("traceTimeline")}
              </button>
            ))}
          </div>
          <span className="text-xs text-muted-foreground">
            {t("traceTurns", { count: groups.length })}
          </span>
        </div>
        {header && <div className="border-b border-border/60 px-3 py-2">{header}</div>}
        <div className="max-h-[70vh] overflow-y-auto p-2">
          {groups.length === 0 ? (
            <p className="px-2 py-6 text-center text-xs text-muted-foreground">
              {t("timelineEmpty")}
            </p>
          ) : (
            <ol className="space-y-1">
              {groups.map((g) => (
                <GroupRows
                  key={g.key}
                  group={g}
                  open={!closed.has(g.key)}
                  onToggle={() => toggle(g.key)}
                  view={view}
                  picked={current?.key ?? null}
                  onPick={setPicked}
                  t={t}
                  locale={locale}
                />
              ))}
            </ol>
          )}
          {footer}
        </div>
      </section>

      <section className="min-w-0 self-start rounded-xl border border-border/60 bg-card lg:sticky lg:top-4">
        {current ? (
          <StepDetail step={current} t={t} locale={locale} />
        ) : (
          <p className="p-6 text-center text-xs text-muted-foreground">{t("tracePick")}</p>
        )}
      </section>
    </div>
  );
}

function stepIcon(step: TraceStep) {
  if (step.kind === "user") return <User className="h-3.5 w-3.5 shrink-0 text-orange-500" />;
  if (step.kind === "assistant") return <Bot className="h-3.5 w-3.5 shrink-0 text-primary" />;
  return step.error ? (
    <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-red-500" />
  ) : (
    <Wrench className="h-3.5 w-3.5 shrink-0 text-amber-600 dark:text-amber-400" />
  );
}

function stepTitle(step: TraceStep, t: Translate) {
  if (step.kind === "user") return t("roleUser");
  if (step.kind === "assistant") return t("roleAgent");
  return step.tool ?? t("toolOutput");
}

function GroupRows({
  group,
  open,
  onToggle,
  view,
  picked,
  onPick,
  t,
  locale,
}: {
  group: TraceGroup;
  open: boolean;
  onToggle: () => void;
  view: "tree" | "timeline";
  picked: string | null;
  onPick: (key: string) => void;
  t: Translate;
  locale: string;
}) {
  const span = Math.max(group.end - group.start, 1);
  const tools = group.steps.filter((s) => s.kind === "tool").length;
  return (
    <li className="min-w-0">
      <div
        data-seq={group.prompt?.seq}
        className={cn(
          "flex min-w-0 items-center gap-1.5 rounded-md px-1.5 py-1 text-sm hover:bg-muted/50",
          group.prompt && picked === group.prompt.key && "bg-primary/10"
        )}
      >
        <button
          type="button"
          onClick={onToggle}
          aria-expanded={open}
          aria-label={t("traceToggle")}
          className="shrink-0 rounded p-0.5 text-muted-foreground hover:text-foreground"
        >
          <ChevronRight className={cn("h-3.5 w-3.5 transition-transform", open && "rotate-90")} />
        </button>
        <button
          type="button"
          onClick={() => (group.prompt ? onPick(group.prompt.key) : onToggle())}
          className="flex min-w-0 flex-1 items-center gap-1.5 text-left"
        >
          <MessageSquare className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
          <span className="min-w-0 flex-1 truncate">
            {group.prompt ? group.prompt.text : t("traceNoPrompt")}
          </span>
          <span className="shrink-0 text-xs tabular-nums text-muted-foreground">
            {tools > 0 && `${t("traceToolCount", { count: tools })} · `}
            {duration(group.end - group.start)}
          </span>
        </button>
      </div>
      {open && group.steps.length > 0 && (
        <ol className="ml-3.5 border-l border-border/60 pl-2">
          {group.steps.map((step) => (
            <li key={step.key} className="min-w-0">
              <button
                type="button"
                data-seq={step.outputSeq ?? step.seq}
                onClick={() => onPick(step.key)}
                className={cn(
                  "flex w-full min-w-0 scroll-my-24 items-center gap-1.5 rounded-md px-1.5 py-1 text-left text-xs hover:bg-muted/50",
                  picked === step.key && "bg-primary/10"
                )}
              >
                {stepIcon(step)}
                <span
                  className={cn(
                    "max-w-[35%] shrink-0 truncate font-medium",
                    step.error && "text-red-600 dark:text-red-400"
                  )}
                >
                  {stepTitle(step, t)}
                </span>
                {view === "tree" ? (
                  <span className="min-w-0 flex-1 truncate font-mono text-muted-foreground">
                    {step.text.split("\n")[0]}
                  </span>
                ) : (
                  // The step's place and length within its turn, like a trace waterfall.
                  <span className="relative h-3 min-w-0 flex-1 rounded-sm bg-muted/40">
                    <span
                      className={cn(
                        "absolute inset-y-0 rounded-sm",
                        step.kind === "tool"
                          ? step.error
                            ? "bg-red-500/70"
                            : "bg-amber-500/70"
                          : "bg-primary/60"
                      )}
                      style={{
                        left: `${((step.start - group.start) / span) * 100}%`,
                        width: `max(3px, ${((step.end - step.start) / span) * 100}%)`,
                      }}
                    />
                  </span>
                )}
                <span className="shrink-0 tabular-nums text-muted-foreground">
                  {step.kind === "tool"
                    ? duration(step.end - step.start)
                    : timeOf(step.start, locale)}
                </span>
              </button>
            </li>
          ))}
        </ol>
      )}
    </li>
  );
}

function StepDetail({ step, t, locale }: { step: TraceStep; t: Translate; locale: string }) {
  const [all, setAll] = useState(false);
  useEffect(() => setAll(false), [step.key]);
  const output = step.output ?? "";
  const long = output.length > OUTPUT_CAP;
  return (
    <div className="min-w-0">
      <div className="border-b border-border/60 px-4 py-3">
        <div className="flex min-w-0 items-center gap-2">
          {stepIcon(step)}
          <h3 className="min-w-0 truncate font-semibold">
            {step.kind === "tool"
              ? `${t("traceToolLabel")}: ${stepTitle(step, t)}`
              : stepTitle(step, t)}
          </h3>
          {step.error && (
            <span className="shrink-0 rounded-full bg-red-500/10 px-2 py-0.5 text-xs font-medium text-red-600 dark:text-red-400">
              {t("traceError")}
            </span>
          )}
        </div>
        <div className="mt-1 flex flex-wrap gap-x-3 font-mono text-xs text-muted-foreground">
          <span>{new Date(step.start).toLocaleString(locale)}</span>
          {step.kind === "tool" && step.outputSeq !== undefined && (
            <span>{duration(step.end - step.start)}</span>
          )}
          <span>
            #{step.seq}
            {step.outputSeq !== undefined && step.outputSeq !== step.seq && ` → #${step.outputSeq}`}
          </span>
        </div>
      </div>
      <div className="space-y-4 p-4">
        {step.kind === "tool" ? (
          <>
            {step.args !== undefined && (
              <Block title={t("traceInput")}>
                <ArgsTable args={step.args} />
              </Block>
            )}
            <Block title={t("traceOutput")}>
              {step.outputSeq === undefined ? (
                <p className="text-xs text-muted-foreground">{t("traceNoOutput")}</p>
              ) : (
                <>
                  <pre
                    className={cn(
                      "max-h-[50vh] overflow-auto whitespace-pre-wrap break-words rounded-md p-3 font-mono text-xs",
                      step.error ? "bg-red-500/10 text-red-700 dark:text-red-400" : "bg-muted/50"
                    )}
                  >
                    {output
                      ? long && !all
                        ? `${output.slice(0, OUTPUT_CAP)}…`
                        : output
                      : t("noOutput")}
                  </pre>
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
            </Block>
          </>
        ) : (
          <Block title={step.kind === "user" ? t("roleUser") : t("roleAgent")}>
            <div
              className={cn(
                "whitespace-pre-wrap break-words rounded-md p-3 text-sm",
                step.kind === "user" ? "bg-orange-500/10" : "bg-muted/50"
              )}
            >
              {step.text}
            </div>
          </Block>
        )}
      </div>
    </div>
  );
}

function Block({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="min-w-0">
      <h4 className="mb-1.5 text-xs font-medium uppercase tracking-wider text-muted-foreground">
        {title}
      </h4>
      {children}
    </div>
  );
}

/** A tool's arguments as name → value rows; a value that is not text is shown as JSON. */
function ArgsTable({ args }: { args: Record<string, unknown> | string }) {
  if (typeof args === "string")
    return (
      <pre className="whitespace-pre-wrap break-words rounded-md bg-muted/50 p-3 font-mono text-xs">
        {args}
      </pre>
    );
  const entries = Object.entries(args);
  if (!entries.length) return <p className="font-mono text-xs text-muted-foreground">{"{}"}</p>;
  return (
    <dl className="grid grid-cols-[minmax(0,auto)_minmax(0,1fr)] gap-x-4 gap-y-1.5 rounded-md bg-muted/50 p-3 text-xs">
      {entries.map(([k, v]) => (
        <div key={k} className="contents">
          <dt className="truncate text-muted-foreground">{k}</dt>
          <dd className="max-h-60 overflow-auto whitespace-pre-wrap break-words font-mono text-emerald-700 dark:text-emerald-400">
            {typeof v === "string" ? v : JSON.stringify(v, null, 2)}
          </dd>
        </div>
      ))}
    </dl>
  );
}

/** "Load older" and the loaded count, under the list. */
export function TraceFooter({
  shown,
  total,
  canLoadOlder,
  loading,
  dropped,
  onLoadOlder,
  sentinelRef,
  t,
}: {
  shown: number;
  total: number;
  canLoadOlder: boolean;
  loading: boolean;
  dropped: boolean;
  onLoadOlder: () => void;
  sentinelRef: React.Ref<HTMLDivElement>;
  t: Translate;
}) {
  return (
    <div
      ref={sentinelRef}
      className="mt-2 flex flex-wrap items-center gap-3 px-1.5 text-xs text-muted-foreground"
    >
      {total > 0 && <span>{t("turnsShown", { shown, total })}</span>}
      {canLoadOlder && (
        <Button variant="outline" size="sm" onClick={onLoadOlder} disabled={loading}>
          {loading && <Spinner size="sm" />}
          {t("loadOlder")}
        </Button>
      )}
      {dropped && <span>{t("turnsDropped")}</span>}
    </div>
  );
}
