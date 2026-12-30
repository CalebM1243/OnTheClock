/**
 * A half-made trade, kept for this browser tab (issue #2975): the two teams, the players on
 * both sides and the view, ids only, one a league. No browser globals: the page passes its
 * own store.
 */
import type { TradeLeagueOut } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import { TRADE_KEY } from "./trade-key";

const LEAGUES = 10;

export type KeptView = "check" | "find" | "teams";

export interface KeptTrade {
  readonly teamA: string;
  readonly teamB: string;
  readonly givesA: readonly string[];
  readonly givesB: readonly string[];
  readonly view: KeptView;
  /** The last check had its answer: it is asked for again on the way back. */
  readonly checked: boolean;
  /** The third team, while a three-team trade is open. */
  readonly three?: KeptThree | undefined;
}

/** What a third team adds to the two sides. */
export interface KeptThree {
  readonly teamC: string;
  readonly givesC: readonly string[];
  /** Player id -> the team he goes to, where that isn't the next one round. */
  readonly to: Readonly<Record<string, string>>;
  readonly checked: boolean;
}

function all(store: TextStore | undefined): Record<string, unknown> {
  try {
    const kept: unknown = JSON.parse(store?.getItem(TRADE_KEY) ?? "{}");
    return typeof kept === "object" && kept !== null ? (kept as Record<string, unknown>) : {};
  } catch {
    return {};
  }
}

const ids = (value: unknown): string[] =>
  Array.isArray(value) ? value.filter((v): v is string => typeof v === "string") : [];

const text = (value: unknown): string => (typeof value === "string" ? value : "");

function three(value: unknown): KeptThree | undefined {
  if (typeof value !== "object" || value === null) return undefined;
  const k = value as Record<string, unknown>;
  const to = typeof k["to"] === "object" && k["to"] !== null ? Object.entries(k["to"]) : [];
  return {
    teamC: text(k["teamC"]),
    givesC: ids(k["givesC"]),
    to: Object.fromEntries(to.filter((e): e is [string, string] => typeof e[1] === "string")),
    checked: k["checked"] === true,
  };
}

/** The trade kept for a league ("sleeper:123"), or null. */
export function readKept(store: TextStore | undefined, league: string): KeptTrade | null {
  const found = all(store)[league];
  if (typeof found !== "object" || found === null) return null;
  const k = found as Record<string, unknown>;
  const view = k["view"];
  return {
    teamA: text(k["teamA"]),
    teamB: text(k["teamB"]),
    givesA: ids(k["givesA"]),
    givesB: ids(k["givesB"]),
    view: view === "find" || view === "teams" ? view : "check",
    checked: k["checked"] === true,
    three: three(k["three"]),
  };
}

export function writeKept(store: TextStore | undefined, league: string, trade: KeptTrade): void {
  const rest = Object.entries(all(store)).filter(([id]) => id !== league);
  const next = [...rest, [league, trade] as const].slice(-LEAGUES);
  try {
    store?.setItem(TRADE_KEY, JSON.stringify(Object.fromEntries(next)));
  } catch {
    // Nowhere to keep it: the trade holds while the page is open.
  }
}

export interface Tidied {
  readonly trade: KeptTrade;
  /** What was taken out, to say so; null when nothing was, or nothing is left. */
  readonly removed: string | null;
}

/** The kept trade as far as it is still true of the league: a team that isn't in it, or a
 * player no longer on that team, is dropped. */
export function tidy(kept: KeptTrade, league: TradeLeagueOut): Tidied {
  const team = (id: string) => league.teams.find((t) => t.teamId === id);
  const a = team(kept.teamA);
  const b = kept.teamB === kept.teamA ? undefined : team(kept.teamB);
  const gone: string[] = [];
  const still = (of: typeof a, picked: readonly string[]): string[] =>
    picked.filter((id) => {
      const has = of?.players.some((p) => p.playerId === id) === true;
      if (!has) gone.push(id);
      return has;
    });
  const givesA = still(a, kept.givesA);
  const givesB = still(b, kept.givesB);
  const c = thirdOf(league, kept.three, [a?.teamId, b?.teamId]);
  const givesC = kept.three === undefined ? [] : still(c, kept.three.givesC);
  const trade = {
    ...kept,
    teamA: a?.teamId ?? "",
    teamB: b?.teamId ?? "",
    givesA,
    givesB,
    checked: kept.checked && gone.length === 0,
    three:
      c === undefined || kept.three === undefined
        ? undefined
        : { ...kept.three, teamC: c.teamId, givesC, checked: kept.three.checked && !gone.length },
  };
  const left = givesA.length + givesB.length + givesC.length > 0;
  return { trade, removed: left && gone.length > 0 ? removedLine(league, gone) : null };
}

/** The third team kept, or another when it is one of the two by now; undefined when no
 * three-team trade was open or the league has no third team. */
function thirdOf(
  league: TradeLeagueOut,
  kept: KeptThree | undefined,
  two: readonly (string | undefined)[],
) {
  if (kept === undefined) return undefined;
  const free = league.teams.filter((t) => !two.includes(t.teamId));
  return free.find((t) => t.teamId === kept.teamC) ?? free[0];
}

function removedLine(league: TradeLeagueOut, gone: readonly string[]): string {
  const everyone = league.teams.flatMap((t) => t.players);
  const names = gone.flatMap((id) => everyone.find((p) => p.playerId === id)?.name ?? []);
  if (names.length !== gone.length) {
    return gone.length === 1
      ? "A player you picked isn't on that team any more, so he was taken out."
      : "Some players you picked aren't on those teams any more, so they were taken out.";
  }
  return names.length === 1
    ? `${names[0] ?? ""} isn't on that team any more, so he was taken out.`
    : `${names.slice(0, -1).join(", ")} and ${names.at(-1) ?? ""} aren't on those teams any more, so they were taken out.`;
}
