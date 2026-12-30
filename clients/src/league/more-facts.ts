/**
 * Your own headline for a page under More ("You're 2nd, up 1"), shown in the More list in
 * place of what the page is about (issue #1442). A page leaves its headline here when it has
 * its answer (more-lines.ts words it); the list reads what is here. Where nothing is kept of
 * standings, luck or lineup regret, the list reads the one answer that words all three, once
 * (issue #1963). One small record a league (last-answer.ts): it belongs to one account and one league, goes when the person signs
 * out, and is not shown once its week of games is over.
 */
import { useContext, useEffect, useState } from "preact/hooks";

import { answerId, keepId, ownerKnown, type Whose } from "./kept";
import { keepAnswer, lastAnswer } from "./last-answer";
import type { MyLeague } from "./all-leagues";
import { unwatched } from "./gone-watch";
import { isSeasonOn } from "./kickoff";
import { espnLeagueNow, loadChoice, loadTransactions, type Platform } from "./load";
import { MoreHome } from "./more-home";
import type { MoreId } from "./more-meta";
import { sameGameWeek } from "./stale-lineup";
import type { TabProps } from "./types";

const WHAT = "more";
const MAX_AGE_MS = 7 * 24 * 60 * 60 * 1000;
/** The line kept for a page with nothing to show yet; the More list leaves it out. */
export const ONE_SEASON = "one season";

/** Longer than any headline: what is longer was not written by a page. */
const LONGEST = 120;

interface Fact {
  readonly line: string;
  readonly at: number;
}
type Facts = Readonly<Record<MoreId, Fact>>;

/** Headlines by page: `null` says that the page has none now, a page left out says nothing. */
export type Lines = Readonly<Record<MoreId, string | null>>;

const looksLikeFacts = (body: unknown): body is Facts =>
  typeof body === "object" && body !== null && !Array.isArray(body);

function isFact(value: unknown): value is Fact {
  if (typeof value !== "object" || value === null) return false;
  const { line, at } = value as Record<string, unknown>;
  return (
    typeof line === "string" && line !== "" && line.length <= LONGEST && typeof at === "number"
  );
}

function kept(whose: Whose, now: number): Facts {
  const id = answerId(whose, WHAT);
  return (id && lastAnswer(whose.storage, id, MAX_AGE_MS, now, looksLikeFacts)?.body) ?? {};
}

/** Adds a page's headlines to the league's record. */
export function keepLines(whose: Whose, lines: Lines, now: number): void {
  const id = keepId(whose, WHAT);
  if (id === null) return;
  const all: Record<string, Fact | null> = { ...kept(whose, now) };
  for (const [page, line] of Object.entries(lines))
    all[page] = line === null ? null : { line, at: now };
  keepAnswer(
    whose.storage,
    id,
    Object.fromEntries(Object.entries(all).filter(([, fact]) => fact)),
    now,
  );
}

/** The headlines that still hold: from this week of games. */
export function linesNow(whose: Whose, now: number): Lines {
  const good = Object.entries(kept(whose, now)).filter(
    ([, fact]) => isFact(fact) && sameGameWeek(fact.at, now),
  );
  return Object.fromEntries(good.map(([page, fact]) => [page, fact.line]));
}

type Reader = Pick<TabProps, "storage" | "token" | "platform">;

function whoseIs(reader: Reader, leagueId: string): Whose {
  const { storage, token, platform } = reader;
  const username = platform === "sleeper" ? (loadChoice(storage)?.username ?? null) : null;
  return { storage, token, platform, leagueId, username };
}

function leagueNow(storage: TabProps["storage"], platform: Platform): string | null {
  return platform === "espn" ? espnLeagueNow(storage) : (loadChoice(storage)?.leagueId ?? null);
}

/** For a page under More: leaves its headlines for the list. `undefined` while the page has
 * no answer. */
export function useMoreLines(leagueId: string, lines: Lines | undefined): void {
  const home = useContext(MoreHome);
  const text = lines === undefined ? null : JSON.stringify(lines);
  useEffect(() => {
    if (home === null || text === null) return;
    const whose = whoseIs(home, leagueId);
    const keep = (): void => keepLines(whose, JSON.parse(text) as Lines, home.now());
    const wait = ownerKnown(whose);
    if (wait === null) keep();
    else void wait.then(keep);
  }, [leagueId, text]);
}

/** The person's own list of leagues came back: a Sleeper league that hasn't drafted and was
 * renewed from none has no earlier season to look at (issue #3217). */
export function keepFirstYear(
  reader: Reader & Pick<TabProps, "now">,
  leagues: readonly Pick<MyLeague, "platform" | "leagueId" | "undrafted" | "renewedFrom">[],
): void {
  const leagueId = reader.platform === "sleeper" ? leagueNow(reader.storage, "sleeper") : null;
  const mine = leagues.find((one) => one.platform === "sleeper" && one.leagueId === leagueId);
  if (leagueId === null || mine?.undrafted !== true || mine.renewedFrom !== null) return;
  keepLines(whoseIs(reader, leagueId), { history: ONE_SEASON }, reader.now());
}

/** For the list: the chosen league's headlines, empty where nothing is kept. */
export function useLinesNow(reader: Reader & Pick<TabProps, "now">): Lines {
  const [, setKnown] = useState(false);
  const leagueId = leagueNow(reader.storage, reader.platform);
  const whose = leagueId === null ? null : whoseIs(reader, leagueId);
  useEffect(() => {
    // The one question about the sign-in, which this page has asked already.
    const wait = whose && ownerKnown(whose);
    let live = true;
    void wait?.then(() => {
      if (live) setKnown(true);
    });
    return () => {
      live = false;
    };
  }, []);
  return whose === null ? {} : linesNow(whose, reader.now());
}

/** The pages whose headlines the season card words. */
const FROM_CARD = ["standings", "luck", "regret"] as const;

/** The leagues this visit has read the season card for, so a failure or an answer without
 * headlines is not asked for again. Kept by storage, which is one per page. */
const asked = new WeakMap<object, Set<string>>();

const saving = (): boolean =>
  (globalThis.navigator as { connection?: { saveData?: boolean } } | undefined)?.connection
    ?.saveData === true;

/** For the list: reads the season card when none of its headlines is kept for this week of
 * games, and keeps them. Says nothing while it reads and nothing when it fails. `wanted`:
 * the list shows such a row and the league's season is on. True once headlines it read are
 * there, so the list can fade them in. */
export function useFirstLines(
  reader: Reader & Pick<TabProps, "now" | "serverUrl" | "fetch">,
  wanted: boolean,
): boolean {
  const { storage, token, platform, serverUrl, fetch, now } = reader;
  const [read, setRead] = useState<string | null>(null);
  const leagueId = platform === "yahoo" ? null : leagueNow(storage, platform);
  const league = `${platform}:${leagueId ?? ""}:${token}`;
  useEffect(() => {
    if (!wanted || leagueId === null || !isSeasonOn(now()) || saving()) return;
    const whose = whoseIs(reader, leagueId);
    const ask = async (): Promise<void> => {
      await ownerKnown(whose);
      const done = asked.get(storage) ?? new Set<string>();
      asked.set(storage, done);
      const kept = linesNow(whose, now());
      if (keepId(whose, WHAT) === null || done.has(league)) return;
      if (FROM_CARD.some((page) => kept[page] !== undefined)) return;
      done.add(league);
      const [card, words] = await Promise.all([
        loadTransactions(
          unwatched(fetch),
          serverUrl,
          token,
          platform,
          leagueId,
          whose.username ?? undefined,
        ),
        import("./more-lines"),
      ]);
      // An answer for a league that is no longer the chosen one goes nowhere.
      if (card.kind !== "ok" || leagueNow(storage, platform) !== leagueId) return;
      keepLines(whose, words.cardLines(card.card), now());
      setRead(league);
    };
    ask().catch(() => undefined);
  }, [wanted, league]);
  return read === league;
}

/** A page's headline (more-lines.ts) in two: its figure, and the words that go with it. */
export interface Headline {
  readonly figure: string;
  readonly words: string;
}

/** How each kind of headline starts or ends; what matches none is all words. */
const FIGURES: readonly RegExp[] = [
  /^You're (?<figure>\d+\w\w)(?:, (?<words>.+))?$/,
  /^(?<figure>(?:Under |Over )?\d+%) (?<words>.+)$/,
  /^(?<figure>[\d.]+ (?:pts|wins?)) (?<words>.+)$/,
  /^(?<figure>\d+(?:-\d+)+) (?<words>.+)$/,
  /^(?<words>Your draft): (?<figure>.+)$/,
];

/** "You're 6th, up 2" as "6th" and "up 2", so the list can set the figure large. */
export function splitLine(line: string): Headline | null {
  for (const kind of FIGURES) {
    const { figure, words } = kind.exec(line)?.groups ?? {};
    if (figure !== undefined) return { figure, words: words ?? "" };
  }
  return null;
}
