/**
 * What the Draft page's lead card knows of the league that drafts next: whose spot, how many
 * teams, the date. What this browser already kept (the League page and the prep pages read it)
 * is used first; the league is read again only when nothing was kept, and then the same way
 * those pages do it (league/draft-day.ts), so all of them say the same.
 */
import type { Shape } from "../site/can-practice";
import { useEffect, useState } from "preact/hooks";

import { wasRead, type DraftOrder } from "../league/draft-state";
import type { DraftDay } from "../league/draft-day";
import type { LeagueSetup } from "../site/league-setup";
import type { ReadLeague } from "./league-draft";
import type { TextStore } from "./remembered";
import { kindOfSource, rememberRead } from "../site/league-kind";

/** The league whose draft is next. */
export interface NextLeague {
  readonly platform: "sleeper" | "espn" | "yahoo";
  readonly leagueId: string;
  readonly name: string;
  /** The draft to open; null for ESPN's (it opens itself) or when Sleeper names none. */
  readonly draftId: string | null;
  readonly onNow: boolean;
  /** An ESPN keeper league: its keepers fill rounds we can't place, so no map is drawn. */
  readonly keeps?: boolean;
  /** The league drafts away from ESPN, so there is no spot and no room to open. */
  readonly offline?: boolean;
  /** When it is set to start, if this read said; `undefined`: it didn't say. */
  readonly start?: number | null;
  /** The person's spot, if this read said; null: the order isn't set. */
  readonly slot?: number | null;
  /** How its draft is run, if this read said. */
  readonly order?: DraftOrder;
  readonly teams?: number;
  /** The league's size and kind from its own read, when this is the chosen Sleeper one. */
  readonly shape?: Shape;
  /** The league chosen on the League page: "Your league" and "Get ready" are about it. */
  readonly chosen: boolean;
}

export interface LeagueDetails {
  readonly start: number | null;
  /** The person's spot; null: no order is set; `undefined`: not known. */
  readonly slot: number | null | undefined;
  readonly teams: number | null;
  readonly auction: boolean;
  readonly linear: boolean;
}

export interface DetailsAsk {
  readonly storage: TextStore;
  readonly token: string;
  readonly leagueUser: string | null;
  readonly readLeague: ReadLeague | undefined;
  /** Reads a league's draft date, spot and settings, and keeps them. */
  readonly loadDay?: LoadDay | undefined;
  /** A new number reads the league once more. */
  readonly look?: number;
}

export type LoadDay = (
  league:
    | { readonly kind: "sleeper"; readonly id: string; readonly user: string }
    | { readonly kind: "espn"; readonly id: string },
  token: string,
) => Promise<DraftDay | null>;

/** The card waits this long for what isn't kept here; then it shows what it has. */
export const DETAILS_MS = 3_000;

const kindOf = (order: DraftOrder | undefined): Pick<LeagueDetails, "auction" | "linear"> => ({
  auction: order?.type === "auction",
  linear: order?.type === "linear",
});

const nothingMore = (league: NextLeague): LeagueDetails => ({
  start: league.start ?? null,
  slot: league.slot,
  teams: league.teams ?? null,
  ...kindOf(league.order),
});

/** The league with what kind it is, where this browser was told: its button goes by it. */
export function withKind(storage: TextStore, league: NextLeague): NextLeague {
  const kind = kindOfSource(storage, { kind: league.platform, id: league.leagueId });
  return kind === undefined ? league : { ...league, shape: { ...league.shape, kind } };
}

function withSetup(league: NextLeague, setup: LeagueSetup, date: number | null): LeagueDetails {
  return {
    start: league.start === undefined ? date : league.start,
    // A spot typed on the prep pages stands until the platform names one.
    slot: league.slot ?? (setup.slot || null),
    teams: league.teams ?? setup.teams,
    ...(league.order === undefined
      ? { auction: setup.auction, linear: setup.linear === true }
      : kindOf(league.order)),
  };
}

/** The spot, and the kind of draft, in a league that isn't the chosen one: nothing of it is kept here. */
async function readSeat(ask: DetailsAsk, league: NextLeague): Promise<LeagueDetails> {
  const known = nothingMore(league);
  if (league.platform !== "sleeper" || league.slot !== undefined) return known;
  if (ask.leagueUser === null || ask.readLeague === undefined) {
    return known;
  }
  const got = await ask.readLeague(league.leagueId, ask.token, ask.leagueUser);
  if (!wasRead(got)) return known;
  rememberRead(ask.storage, league.leagueId, got);
  const { order } = got;
  // Without the draft itself, no seat doesn't mean that no order is set.
  if (order === undefined) return { ...known, slot: got.draftSlot ?? undefined };
  return { ...known, slot: order.slot, ...kindOf(order) };
}

/** The league's draft day, read the way the League page reads it. */
async function readDay(ask: DetailsAsk, league: NextLeague): Promise<DraftDay | null> {
  const { loadDay, leagueUser, token } = ask;
  const { leagueId: id } = league;
  if (loadDay === undefined) return null;
  if (league.platform === "espn") return loadDay({ kind: "espn", id }, token);
  return leagueUser === null ? null : loadDay({ kind: "sleeper", id, user: leagueUser }, token);
}

async function readDetails(ask: DetailsAsk, league: NextLeague): Promise<LeagueDetails> {
  if (!league.chosen) return readSeat(ask, league);
  const [{ loadSetup }, { leagueKey, loadReady }] = await Promise.all([
    import("../site/league-setup"),
    import("../site/ready"),
  ]);
  const setup = loadSetup(ask.storage);
  const key = `${league.platform}:${league.leagueId}`;
  const kept = loadReady(ask.storage).facts[key];
  const about = leagueKey(setup.source);
  // ESPN's order and date come only this way, from what our server holds.
  if (kept !== undefined && about === key && league.platform === "sleeper") {
    const known = league.slot ? { ...setup, slot: league.slot } : setup;
    return withSetup(league, known, kept.dateMs);
  }
  // "Your league" on the prep pages may be another league, chosen there: that one stays.
  const day = about === null || about === key ? await readDay(ask, league) : null;
  if (day !== null) return withSetup(league, day.setup, day.facts.dateMs);
  const date = kept?.dateMs ?? null;
  if (about === key) return withSetup(league, setup, date);
  return { ...nothingMore(league), start: league.start ?? date };
}

/** `undefined` while it is being found out, for at most {@link DETAILS_MS}. */
export function useDetails(
  ask: DetailsAsk,
  league: NextLeague | null | undefined,
): LeagueDetails | undefined {
  const key = league ? `${league.platform}:${league.leagueId}` : null;
  const [found, setFound] = useState<{ key: string | null; details: LeagueDetails } | null>(null);
  useEffect(() => {
    if (!league) return undefined;
    let live = true;
    const show = (details: LeagueDetails): void => {
      if (live) setFound({ key, details });
    };
    // Only in the place of nothing: what an earlier look found is better.
    const plain = (): void => {
      if (live) setFound((was) => (was?.key === key ? was : { key, details: nothingMore(league) }));
    };
    const late = setTimeout(plain, DETAILS_MS);
    readDetails(ask, league).then(
      (details) => {
        clearTimeout(late);
        show(details);
      },
      () => {
        clearTimeout(late);
        plain();
      },
    );
    return () => {
      live = false;
      clearTimeout(late);
    };
  }, [key, ask.token, ask.look, league?.slot, league?.start, league?.order?.type]);
  return found !== null && found.key === key ? found.details : undefined;
}
