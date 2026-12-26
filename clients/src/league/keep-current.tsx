/**
 * Keeps an open league page current (issue #1001). A phone that sleeps for an hour comes
 * back on the same page; without this it keeps showing, and counting, a player who has been
 * ruled out since. One hook for the Lineup tab and both Waivers panels:
 *
 * - on waking (`visibilitychange` to visible, `pageshow`, `online`) the answer is read again
 *   when it arrived 2 minutes ago or more; one request at a time, whichever events fire;
 * - while the page is visible it is read again every 5 minutes (the server's own pace on
 *   Waivers), never while hidden;
 * - what is on screen stays while asking: only a good answer replaces a good answer, and a
 *   failed read says so, with the time of what is shown, and tries again after 5 s and 15 s,
 *   then at the 5-minute pace.
 */
import type { JSX } from "preact";
import { useCallback, useEffect, useRef, useState } from "preact/hooks";

import { clockText } from "../core/clock";
import { SERVER_OFF } from "../core/host-answer";
import { AgainButton } from "../site/AgainButton";
import { siteWhy } from "../site/problem-words";
import { RISE, useMove } from "../ui/motion";
import { announceReady } from "./announce";
import { ageText } from "./load";

export { clockText };

/** An answer this old (or older) is read again when the page wakes. */
export const STALE_AFTER_MS = 2 * 60_000;
/** The pace of reading again while the page is open and visible. */
export const POLL_MS = 5 * 60_000;
/** How soon a failed read is tried again: after the first failure, then the second. */
export const RETRY_AFTER_MS: readonly [number, number] = [5_000, 15_000];
/** How often the age on screen is worked out again while the page is visible. */
export const TICK_MS = 60_000;
/** Wake events within this of a read starting are one wake (they come in threes). */
const SAME_WAKE_MS = 2_000;

export type Asked = "done" | "failed" | "skipped";

/** What `Freshness` needs of a live read. */
export interface Fresh {
  readonly arrivedAt: number | null;
  readonly checking: boolean;
  /** The answer on screen took the place of an earlier one. */
  readonly again?: boolean;
  readonly failed: boolean;
  /** The last failed read met the host's own answer: the server is switched off. */
  readonly off?: boolean;
  /** The site the last failed read couldn't reach, in words. */
  readonly why?: string | undefined;
  readonly refresh: () => void;
}

export interface LiveRead<R> extends Fresh {
  /** The answer on screen: the last good one, or whatever else the server said. */
  readonly loaded: R | null;
  /** One more read, quietly (like the timer's). */
  readonly ask: () => Promise<Asked>;
  /** Gives up on the read under way (its late answer is ignored) and sends a new one. */
  readonly restart: () => void;
}

export interface LiveReadOptions<R> {
  /** What the answer is for; a new key starts from empty. `null`: nothing to read. */
  readonly key: string | null;
  /** Never throws. `refresh`: asked for by a tap. */
  readonly read: (refresh: boolean) => Promise<R>;
  readonly now: () => number;
  /** Milliseconds between reads of this answer while open; the default is 5 minutes. */
  readonly pace?: (shown: R) => number | null;
  /** Whether a bad answer replaces a good one (a signed-out page does; a lost answer doesn't). */
  readonly replaces?: (answer: R) => boolean;
}

type Mode = "first" | "quiet" | "loud" | "manual";

/** Only a tap on Refresh speaks; the page's own re-reads are quiet. */
function sayRefreshed(before: unknown, answer: { readonly kind: string }): void {
  if (before === null || answer.kind !== "ok") return;
  announceReady(JSON.stringify(before) === JSON.stringify(answer) ? "Up to date" : "Updated", true);
}

function hidden(): boolean {
  return typeof document !== "undefined" && document.visibilityState === "hidden";
}

/** Whether a wake should read again: something is shown, it is old, and no read began
 * a moment ago (the wake events come together). */
function wakeReads(
  shown: boolean,
  arrived: number | null,
  startedAt: number,
  now: number,
): boolean {
  if (!shown || arrived === null) return false;
  return now - arrived >= STALE_AFTER_MS && now - startedAt >= SAME_WAKE_MS;
}

function notFailure(answer: { readonly kind: string }): boolean {
  return answer.kind !== "problem";
}

/** Calls `onWake` when a page that was hidden may be back, or the network may be: the three
 * events come together, so the caller treats them as one. */
function useWakeEvents(onWake: () => void): void {
  const latest = useRef(onWake);
  latest.current = onWake;
  useEffect(() => {
    const wake = (): void => {
      if (!hidden()) latest.current();
    };
    document.addEventListener("visibilitychange", wake);
    window.addEventListener("pageshow", wake);
    window.addEventListener("online", wake);
    return () => {
      document.removeEventListener("visibilitychange", wake);
      window.removeEventListener("pageshow", wake);
      window.removeEventListener("online", wake);
    };
  }, []);
}

/** Runs `repaint` every minute while the page is visible, so the ages on screen count up. */
function useMinuteTick(repaint: () => void): void {
  useEffect(() => {
    const timer = setInterval(() => {
      if (!hidden()) repaint();
    }, TICK_MS);
    return () => clearInterval(timer);
  }, [repaint]);
}

/** Reading again: at the page's pace, sooner after a failure, never while hidden. */
function useRereads<R extends { readonly kind: string }>(plan: {
  readonly loaded: R | null;
  readonly failures: number;
  readonly arrivedAt: number | null;
  readonly pace: ((shown: R) => number | null) | undefined;
  readonly ask: () => void;
}): void {
  const { loaded, failures, arrivedAt } = plan;
  const latest = useRef(plan);
  latest.current = plan;
  const [rounds, bump] = useState(0);
  useEffect(() => {
    if (loaded === null || loaded.kind === "problem") return undefined;
    const pace = latest.current.pace?.(loaded) ?? POLL_MS;
    const retry = failures === 1 ? RETRY_AFTER_MS[0] : failures === 2 ? RETRY_AFTER_MS[1] : pace;
    const sleeping = hidden();
    const timer = setTimeout(
      () => {
        // A hidden page waits; coming back reads at once if the answer is old.
        if (hidden()) bump((n) => n + 1);
        else latest.current.ask();
      },
      sleeping ? pace : retry,
    );
    return () => clearTimeout(timer);
  }, [loaded, failures, arrivedAt, rounds]);
}

interface View<R> {
  readonly loaded: R | null;
  readonly arrivedAt: number | null;
  readonly again: boolean;
}

const EMPTY = { loaded: null, arrivedAt: null, again: false };
const CLEAR: { failures: number; off: boolean; why?: string | undefined } = {
  failures: 0,
  off: false,
};

/** What a tap does: ask again, or (`restart`) give up on the read under way and ask anew. */
function useTaps(it: {
  readonly ask: (mode: Mode) => Promise<Asked>;
  readonly busy: { current: boolean };
  readonly shown: { current: { readonly kind: string } | null };
  readonly generation: { current: number };
  readonly clear: () => void;
}): { readonly refresh: () => void; readonly restart: () => void } {
  const { ask, busy, shown, generation, clear } = it;
  const refresh = useCallback((): void => {
    if (busy.current) return;
    if (shown.current !== null && shown.current.kind !== "ok") {
      shown.current = null;
      clear();
    }
    void ask("manual");
  }, [ask, busy, shown, clear]);
  // The read under way is dropped: its late answer is ignored (the generation moved on).
  const restart = useCallback((): void => {
    generation.current += 1;
    busy.current = false;
    void ask("loud");
  }, [ask, busy, generation]);
  return { refresh, restart };
}

export function useLiveRead<R extends { readonly kind: string }>(
  options: LiveReadOptions<R>,
): LiveRead<R> {
  const [view, setView] = useState<View<R>>(EMPTY);
  const { loaded, arrivedAt } = view;
  const [checking, setChecking] = useState(false);
  // Failed reads in a row, and whether the last one met the host's "server is off".
  const [trouble, setTrouble] = useState(CLEAR);
  const { failures } = trouble;
  const [, setBeat] = useState(0);
  const repaint = useCallback((): void => setBeat((n) => n + 1), []);
  const opts = useRef(options);
  opts.current = options;
  const shown = useRef<R | null>(null);
  const arrived = useRef<number | null>(null);
  const busy = useRef(false);
  const generation = useRef(0);
  const startedAt = useRef(Number.NEGATIVE_INFINITY);

  const ask = useCallback(async (mode: Mode): Promise<Asked> => {
    if (busy.current) return "skipped";
    const mine = generation.current;
    const o = opts.current;
    busy.current = true;
    startedAt.current = o.now();
    if (mode === "loud" || mode === "manual") setChecking(true);
    const answer = await o.read(mode === "manual");
    if (mine !== generation.current) return "skipped";
    busy.current = false;
    setChecking(false);
    // A good answer on screen is replaced only by a real answer, never by a lost read.
    if (shown.current?.kind === "ok" && !(o.replaces ?? notFailure)(answer)) {
      const { message } = answer as { message?: unknown };
      const [off, why] = [message === SERVER_OFF, siteWhy(message)];
      setTrouble((t) => ({ failures: t.failures + 1, off, why }));
      return "failed";
    }
    const before = shown.current;
    shown.current = answer;
    arrived.current = o.now();
    setView({ loaded: answer, arrivedAt: arrived.current, again: before !== null });
    setTrouble(CLEAR);
    if (mode === "manual") sayRefreshed(before, answer);
    return "done";
  }, []);

  const key = options.key;
  useEffect(() => {
    generation.current += 1;
    busy.current = false;
    shown.current = null;
    arrived.current = null;
    setView(EMPTY);
    setChecking(false);
    setTrouble(CLEAR);
    if (key !== null) void ask("first");
    return () => {
      generation.current += 1;
    };
  }, [key, ask]);

  // Waking: the page comes back after a sleep; read again when what is shown is old.
  // Two guards stop double requests: `busy` (one read at a time) and the same-wake check
  // (the three events come together). Each covers the other in tests; keep both.
  useWakeEvents(() => {
    repaint();
    const now = opts.current.now();
    if (wakeReads(shown.current !== null, arrived.current, startedAt.current, now))
      void ask("loud");
  });
  useMinuteTick(repaint);

  useRereads({ loaded, failures, arrivedAt, pace: options.pace, ask: () => void ask("quiet") });

  const clear = useCallback((): void => setView(EMPTY), []);
  const { refresh, restart } = useTaps({ ask, busy, shown, generation, clear });
  const quiet = useCallback(() => ask("quiet"), [ask]);
  return {
    ...view,
    checking,
    failed: failures > 0 && loaded?.kind === "ok",
    off: failures > 0 && trouble.off,
    why: trouble.why,
    refresh,
    ask: quiet,
    restart,
  };
}

/** The age of an ESPN league's numbers: "from ESPN 4 h ago"; "" for any other league. */
function visitAge(visit: string | null | undefined, now: number): string {
  const age = ageText(visit ?? null, now);
  return age === "" ? "" : `from ESPN ${age.replace(" old", " ago")}`;
}

/** Beside "About these numbers": that the page is reading again, for a minute that it has,
 * else how old the numbers are. It takes no room of its own, so nothing on the page moves. */
export function Since(
  props: Parameters<typeof SinceChecked>[0] & {
    /** An ESPN league: when it was last read there. Asking us again doesn't make it newer, so
     * that time is said and never "checked just now". */
    readonly visit?: string | null | undefined;
  },
): JSX.Element | null {
  const { visit, ...rest } = props;
  const from = visitAge(visit, props.now);
  if (from === "" || props.read?.checking === true) return <SinceChecked {...rest} />;
  return <span class="otl-since"> · {from}</span>;
}

function SinceChecked(props: {
  readonly read: Fresh | undefined;
  /** When the projections were read. */
  readonly at: string | null;
  readonly now: number;
}): JSX.Element | null {
  const { read, now } = props;
  const age = ageText(props.at, now);
  const just = read?.again === true && now - (read.arrivedAt ?? 0) < TICK_MS;
  const news = read?.checking === true ? "checking for news" : just ? "checked just now" : null;
  const words = useMove<HTMLSpanElement>(news, news === null ? null : RISE);
  if (news === null && age === "") return null;
  return (
    <span ref={words} class="otl-since">
      {" · "}
      {news ??
        (age === "0 min old" ? "updated just now" : `updated ${age.replace(" old", " ago")}`)}
    </span>
  );
}

/** What to say about an answer that may be older than it looks: a failed read to everyone,
 * and that it is being read again to a screen reader (`Since` shows that). */
export function Freshness(props: {
  readonly read: Fresh;
  /** What could not be had: "a newer lineup" or "newer moves". */
  readonly what: string;
}): JSX.Element | null {
  const { arrivedAt, checking, failed, refresh, off, why } = props.read;
  if (arrivedAt === null || (!checking && !failed)) return null;
  const from = clockText(arrivedAt);
  if (checking) {
    return (
      <p class="otl-sr otl-freshness" role="status" data-checking>
        Checking for newer news. This is from {from}.
      </p>
    );
  }
  return (
    <div class="otl-note otl-freshness" role="alert">
      <p>
        {off === true ? SERVER_OFF : (why ?? `Couldn't get ${props.what}.`)} This one is from {from}
        .
      </p>
      <AgainButton what={props.what} onClick={refresh} />
    </div>
  );
}
