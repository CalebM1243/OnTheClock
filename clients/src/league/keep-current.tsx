/**
 * Keeps an open league page current (issue #1001). A phone that sleeps for an hour comes
 * back on the same page; without this it keeps showing, and counting, a player who has been
 * ruled out since. One hook for the Lineup tab and both Waivers panels:
 *
 * - on waking (`visibilitychange` to visible, `pageshow`, `online`) the answer is read again
 *   when it arrived 2 minutes ago or more; one request at a time, whichever events fire;
 * - while the page is visible it is read again every 5 minutes (the server's own pace on
 *   Waivers), never while hidden; a page may set its own pace (`pace`): Lineup and This week
 *   read every half minute while the matchup is live (live-pace.ts);
 * - what is on screen stays while asking: only a good answer replaces a good answer, and a
 *   failed read says so, with the time of what is shown, and tries again after 5 s and 15 s,
 *   then at the 5-minute pace.
 */
import type { JSX } from "preact";
import { useCallback, useEffect, useRef, useState } from "preact/hooks";

import { clockText, sinceText } from "../core/clock";
import { SERVER_OFF } from "../core/host-answer";
import { AgainButton } from "../site/AgainButton";
import { siteWhy } from "../site/problem-words";
import { RISE, useMove } from "../ui/motion";
import { announceReady } from "./announce";
import { ageText } from "./load";
import { onPull } from "./pull-bus";

export { clockText, sinceText };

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
  readonly refresh: () => void;
  /** What is shown is the last visit's, kept on this device; no new answer has come yet. */
  readonly kept?: boolean;
  /** The site the last failed read couldn't reach, in words. */
  readonly site?: string | undefined;
  /** Why the last read failed, where the loader knows. */
  readonly why?: string | undefined;
  /** The page opened on a kept answer, so the line about its age keeps its place after. */
  readonly openedKept?: boolean | undefined;
}

/** The last good answer on this device: shown on opening while the new one is on its way. */
export interface KeptAnswers<R> {
  readonly find: (now: number) => { readonly answer: R; readonly savedAt: number } | null;
  readonly keep: (answer: R, now: number) => void;
  /** While the server hasn't said whose session it is nothing can be found or kept: settles
   * once it has. `null`: known already. */
  readonly known?: () => Promise<unknown> | null;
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
  readonly kept?: KeptAnswers<R> | null;
  /** Whether a kept answer this old (ms) does for now, so that opening asks nothing. */
  readonly keptWillDo?: (answer: R, age: number) => boolean;
  /** `false`: a pull down on the page does not read this answer. */
  readonly pull?: boolean;
}

type Mode = "first" | "quiet" | "loud" | "manual";

/** Only a tap on Refresh speaks; the page's own re-reads are quiet. */
function sayRefreshed(before: unknown, answer: { readonly kind: string }): void {
  if (answer.kind !== "ok") return;
  announceReady(JSON.stringify(before) === JSON.stringify(answer) ? "Up to date" : "Updated", true);
}

function hidden(): boolean {
  return typeof document !== "undefined" && document.visibilityState === "hidden";
}

/** How old the answer on screen may be when the page wakes: never older than the pace it is
 * read at while open (half a minute during games), two minutes at most. */
function staleAfter<R>(shown: R, pace: ((shown: R) => number | null) | undefined): number {
  const own = pace?.(shown) ?? null;
  return own === null ? STALE_AFTER_MS : Math.min(STALE_AFTER_MS, own);
}

/** Whether a wake should read again: something is shown, it is old, and no read began
 * a moment ago (the wake events come together). */
function wakeReads<R>(
  shown: R | null,
  arrived: number | null,
  startedAt: number,
  now: number,
  pace: ((shown: R) => number | null) | undefined,
): boolean {
  if (shown === null || arrived === null) return false;
  return now - arrived >= staleAfter(shown, pace) && now - startedAt >= SAME_WAKE_MS;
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

/** Draws the page again, for the ages on it. */
function useRepaint(): () => void {
  const [, setBeat] = useState(0);
  return useCallback((): void => setBeat((n) => n + 1), []);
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

const EMPTY = { loaded: null, arrivedAt: null, again: false, kept: false, openedKept: false };

interface View<R> {
  readonly loaded: R | null;
  readonly arrivedAt: number | null;
  readonly again: boolean;
  readonly kept: boolean;
  readonly openedKept: boolean;
}

/** What to open on: the kept answer, or nothing. */
function firstView<R>(options: LiveReadOptions<R>): View<R> {
  const last = options.key === null ? null : (options.kept?.find(options.now()) ?? null);
  if (last === null) return EMPTY;
  // Seen a moment ago (a change of tab): as current as an open page's, which says nothing.
  const kept = options.now() - last.savedAt >= STALE_AFTER_MS;
  return { loaded: last.answer, arrivedAt: last.savedAt, again: false, kept, openedKept: kept };
}

/** What opening on `first` asks for: nothing for an answer the page says will do. */
function openingRead<R>(
  key: string | null,
  first: View<R>,
  options: LiveReadOptions<R>,
  ask: (mode: Mode) => Promise<Asked>,
  setChecking: (checking: boolean) => void,
): void {
  if (key === null) return;
  const { loaded, arrivedAt } = first;
  if (loaded === null) void ask("first");
  else if (options.keptWillDo?.(loaded, options.now() - (arrivedAt as number))) setChecking(false);
  else void ask(first.kept ? "loud" : "quiet");
}

interface Trouble {
  readonly failures: number;
  readonly off: boolean;
  readonly site?: string | undefined;
  readonly why?: string | undefined;
}

const CLEAR: Trouble = { failures: 0, off: false };

/** What a tap does: ask again, or (`restart`) give up on the read under way and ask anew. */
function useTaps(it: {
  readonly ask: (mode: Mode) => Promise<Asked>;
  readonly busy: { current: boolean };
  readonly shown: { current: { readonly kind: string } | null };
  readonly generation: { current: number };
  readonly setView: (view: typeof EMPTY) => void;
  readonly pull: boolean | undefined;
}): { readonly refresh: () => void; readonly restart: () => void } {
  const { ask, busy, shown, generation, setView, pull } = it;
  // A pull down on the page reads this answer again, like a tap on its own button.
  useEffect(() => (pull !== false ? onPull(() => ask("manual")) : undefined), [ask, pull]);
  const refresh = useCallback((): void => {
    if (busy.current) return;
    if (shown.current !== null && shown.current.kind !== "ok") {
      shown.current = null;
      setView(EMPTY);
    }
    void ask("manual");
  }, [ask, busy, shown, setView]);
  // The read under way is dropped: its late answer is ignored (the generation moved on).
  const restart = useCallback((): void => {
    generation.current += 1;
    busy.current = false;
    void ask("loud");
  }, [ask, busy, generation]);
  return { refresh, restart };
}

/** Why a read was lost: the host's "server is off", and the words that say whose fault. */
function lossOf(answer: unknown): Pick<Trouble, "off" | "site" | "why"> {
  const { message, why } = answer as { message?: unknown; why?: string };
  const site = siteWhy(message);
  return { off: message === SERVER_OFF, site, why: why ?? site };
}

/** Where the page opened before the server said whose session it is: once it has, the kept
 * answer is shown if the new one isn't here yet or was lost, and a new one that is here is
 * kept. */
function onceKnown<R extends { readonly kind: string }>(it: {
  readonly opts: { readonly current: LiveReadOptions<R> };
  readonly shown: { current: R | null };
  readonly arrived: { current: number | null };
  readonly generation: { readonly current: number };
  readonly setView: (view: View<R>) => void;
  readonly setChecking: (checking: boolean) => void;
  readonly setTrouble: (trouble: Trouble) => void;
}): void {
  const { opts, shown, arrived, generation } = it;
  const mine = generation.current;
  void opts.current.kept?.known?.()?.then(() => {
    const options = opts.current;
    if (options.key === null || mine !== generation.current) return;
    const problem = shown.current;
    const lost = problem?.kind === "problem";
    if (shown.current !== null && !lost) {
      if (arrived.current !== null) options.kept?.keep(shown.current, arrived.current);
      return;
    }
    const first = firstView(options);
    if (first.loaded === null) return;
    shown.current = first.loaded;
    arrived.current = first.arrivedAt;
    it.setView(first);
    it.setChecking(first.kept && !lost);
    if (lost) it.setTrouble({ failures: 1, ...lossOf(problem) }); // no new answer could be had
  });
}

export function useLiveRead<R extends { readonly kind: string }>(
  options: LiveReadOptions<R>,
): LiveRead<R> {
  const [view, setView] = useState<View<R>>(() => firstView(options));
  const { loaded, arrivedAt } = view;
  const [checking, setChecking] = useState(view.kept);
  // Failed reads in a row, and whether the last one met the host's "server is off".
  const [trouble, setTrouble] = useState<Trouble>(CLEAR);
  const { failures } = trouble;
  const repaint = useRepaint();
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
      setTrouble((t) => ({ failures: t.failures + 1, ...lossOf(answer) }));
      return "failed";
    }
    const before = shown.current;
    shown.current = answer;
    arrived.current = o.now();
    const again = before !== null;
    setView((was) => ({ ...was, loaded: answer, arrivedAt: arrived.current, again, kept: false }));
    o.kept?.keep(answer, arrived.current);
    setTrouble(CLEAR);
    if (mode === "manual") sayRefreshed(before, answer);
    return "done";
  }, []);

  const key = options.key;
  useEffect(() => {
    generation.current += 1;
    busy.current = false;
    const first = firstView(opts.current);
    shown.current = first.loaded;
    arrived.current = first.arrivedAt;
    setView(first);
    setChecking(false);
    setTrouble(CLEAR);
    openingRead(key, first, opts.current, ask, setChecking);
    onceKnown({ opts, shown, arrived, generation, setView, setChecking, setTrouble });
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
    if (wakeReads(shown.current, arrived.current, startedAt.current, now, opts.current.pace))
      void ask("loud");
  });
  useMinuteTick(repaint);
  useRereads({ loaded, failures, arrivedAt, pace: options.pace, ask: () => void ask("quiet") });

  const taps = { ask, busy, shown, generation, setView };
  const { refresh, restart } = useTaps({ ...taps, pull: options.pull });
  const quiet = useCallback(() => ask("quiet"), [ask]);
  return {
    ...view,
    checking,
    failed: failures > 0 && loaded?.kind === "ok",
    off: failures > 0 && trouble.off,
    site: trouble.site,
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
  const news =
    read?.checking && read.kept !== true ? "checking for news" : just ? "checked just now" : null;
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

/** A failed read over an answer from this visit: the site at fault where that is known. */
function lostText(read: Fresh, what: string, from: string): string {
  const said = read.off === true ? SERVER_OFF : (read.site ?? `Couldn't get ${what}.`);
  return `${said} This one is from ${from}.`;
}

/** What to say about an answer that may be older than it looks: that it is being read again
 * for a screen reader only (`Since` shows it; for
 * everyone when the page opened on the last visit's answer), and a failed read to everyone. */
export function Freshness(props: {
  readonly read: Fresh;
  /** What could not be had: "a newer lineup" or "newer moves". */
  readonly what: string;
  /** The whole line for a failed read over a kept answer, in place of the usual one. */
  readonly keptText?: (why: string | undefined, savedAt: number) => string;
}): JSX.Element | null {
  const { arrivedAt, checking, failed, refresh, why } = props.read;
  if (arrivedAt === null) return null;
  if (!checking && !failed) {
    // The page opened on the last visit's answer: the line stays, so nothing below it moves.
    if (props.read.openedKept !== true) return null;
    return <p class="otl-note otl-freshness">Up to date. Checked at {clockText(arrivedAt)}.</p>;
  }
  const from = props.read.kept === true ? sinceText(arrivedAt, Date.now()) : clockText(arrivedAt);
  if (checking) {
    return (
      <p
        class={props.read.openedKept === true ? "otl-note otl-freshness" : "otl-sr otl-freshness"}
        role="status"
        data-checking
      >
        Checking for newer news. This is from {from}.
      </p>
    );
  }
  const kept = props.read.kept === true ? props.keptText : undefined;
  return (
    <div class="otl-note otl-freshness" role="alert">
      <p>{kept === undefined ? lostText(props.read, props.what, from) : kept(why, arrivedAt)}</p>
      <AgainButton what={props.what} onClick={refresh} />
    </div>
  );
}
