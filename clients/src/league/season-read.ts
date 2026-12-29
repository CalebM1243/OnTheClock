/** The two answers a finished season is read from, read once a visit and shared by the
 * off-season page and the rows on Lineup, Waivers and Trades. */
import { loadChoice, loadTransactions, type LoadedCard } from "./load";
import { loadPlayoffOdds, type LoadedOdds } from "./oddsLoad";
import type { TabProps } from "./types";

export interface SeasonRead {
  readonly odds: LoadedOdds;
  readonly card: LoadedCard;
}

/** A finished season seldom changes: long enough to move between the tabs. */
const KEPT_MS = 5 * 60_000;

type Kept = Map<string, { readonly at: number; readonly read: Promise<SeasonRead> }>;
const kept = new WeakMap<TabProps["fetch"], Kept>();

/** An answer worth keeping: one that was lost on the way is asked for again. */
const settled = ({ odds, card }: SeasonRead): boolean =>
  [odds.kind, card.kind].every((kind) => kind === "ok" || kind === "stale");

export function readSeason(
  props: Pick<TabProps, "serverUrl" | "fetch" | "token" | "platform" | "storage" | "now">,
  leagueId: string,
): Promise<SeasonRead> {
  const { serverUrl, fetch, token, platform, storage, now } = props;
  const username = loadChoice(storage)?.username ?? "";
  const key = JSON.stringify([serverUrl, token, platform, leagueId, username]);
  const mine: Kept = kept.get(fetch) ?? (new Map() as Kept);
  kept.set(fetch, mine);
  const known = mine.get(key);
  if (known !== undefined && now() - known.at < KEPT_MS) return known.read;
  const read = Promise.all([
    loadPlayoffOdds(fetch, serverUrl, token, { platform, leagueId, username }),
    loadTransactions(fetch, serverUrl, token, platform, leagueId, username),
  ]).then(([odds, card]) => ({ odds, card }));
  mine.set(key, { at: now(), read });
  void read.then((got) => {
    if (!settled(got) && mine.get(key)?.read === read) mine.delete(key);
  });
  return read;
}
