/**
 * What the prep board shows, decided from the server's rows: tiers, the position and
 * search filters, the sleepers and overvalued lists, the ADP movers. Plain functions,
 * no browser: the page only draws what these return.
 */
import type { BoardPlayer } from "../core/api.gen";

export const POSITIONS = ["QB", "RB", "WR", "TE", "K", "DEF"] as const;
export type PositionFilter = "all" | (typeof POSITIONS)[number];

export interface Tier {
  readonly number: number;
  readonly players: readonly BoardPlayer[];
}

/** The rows that pass the position filter and the search text (a name or team). */
export function visible(
  players: readonly BoardPlayer[],
  position: PositionFilter,
  query: string,
): BoardPlayer[] {
  const needle = query.trim().toLowerCase();
  return players.filter(
    (p) =>
      (position === "all" || p.position === position) &&
      (needle === "" ||
        p.name.toLowerCase().includes(needle) ||
        (p.team ?? "").toLowerCase() === needle),
  );
}

/** The rows in tiers: overall tiers when every position shows, a position's own tiers
 * when one is chosen. Tiers keep the server's order, best first. */
export function tiersOf(players: readonly BoardPlayer[], position: PositionFilter): Tier[] {
  const tiers: Tier[] = [];
  for (const player of players) {
    const number = position === "all" ? player.overallTier : player.positionTier;
    const last = tiers[tiers.length - 1];
    if (last !== undefined && last.number === number) {
      (last.players as BoardPlayer[]).push(player);
    } else {
      tiers.push({ number, players: [player] });
    }
  }
  return tiers;
}

/** Whether the player is listed as not playing (injured reserve, out, or physically unable
 * to perform): the server leaves these out of the tiers (tier 0). */
export function isUnavailable(player: BoardPlayer): boolean {
  return player.overallTier === 0;
}

/** Whether his status says he is not playing, in any letter case. Unlike `isUnavailable`
 * this is also true when the server only badged him (statuses of a season that is over). */
export function listedOut(player: BoardPlayer): boolean {
  return ["IR", "OUT", "PUP"].includes((player.injury ?? "").trim().toUpperCase());
}

export function injuryText(player: BoardPlayer): string {
  const status = player.injury ?? "injured";
  return isUnavailable(player)
    ? `${player.name} is listed ${status}: not in the tiers, whatever his projection says.`
    : `${player.name} was listed ${status} last season: still ranked, check his status.`;
}

export interface Gaps {
  readonly sleepers: BoardPlayer[];
  readonly overvalued: BoardPlayer[];
}

/** Players the room takes much later (sleepers) or earlier (overvalued) than the model
 * would; the biggest gap first. */
export function gaps(players: readonly BoardPlayer[], limit = 25): Gaps {
  const gap = (p: BoardPlayer): number => p.adpGap ?? 0;
  return {
    sleepers: players
      .filter((p) => p.label === "sleeper")
      .sort((a, b) => gap(b) - gap(a))
      .slice(0, limit),
    overvalued: players
      .filter((p) => p.label === "overvalued")
      .sort((a, b) => gap(a) - gap(b))
      .slice(0, limit),
  };
}

export interface Movers {
  readonly rising: BoardPlayer[];
  readonly falling: BoardPlayer[];
}

/** Whose ADP moved most. A change under one place is noise. */
export function movers(players: readonly BoardPlayer[], limit = 15): Movers {
  const change = (p: BoardPlayer): number => p.adpChange ?? 0;
  return {
    rising: players
      .filter((p) => change(p) >= 1)
      .sort((a, b) => change(b) - change(a))
      .slice(0, limit),
    falling: players
      .filter((p) => change(p) <= -1)
      .sort((a, b) => change(a) - change(b))
      .slice(0, limit),
  };
}

/** "Goes 24 picks later than we rank him", or "" when there is no ADP. */
export function gapText(player: BoardPlayer): string {
  const gap = player.adpGap;
  if (gap === null || player.adp === null) return "";
  const n = Math.round(Math.abs(gap));
  if (n === 0) return "Goes where we rank him";
  return `Goes ${n} pick${n === 1 ? "" : "s"} ${gap > 0 ? "later" : "earlier"} than we rank him`;
}

/** "Up 4 places in 7 days", "Down 2 places", or "" for no move. */
export function changeText(player: BoardPlayer, days: number | null): string {
  const change = player.adpChange;
  if (change === null || Math.abs(change) < 1) return "";
  const n = Math.round(Math.abs(change));
  const span = days === null ? "" : ` in ${days} day${days === 1 ? "" : "s"}`;
  return `${change > 0 ? "Up" : "Down"} ${n} place${n === 1 ? "" : "s"}${span}`;
}

/** ADP as the draft rooms say it: round.pick for a league of `teams`, e.g. "3.05". */
export function roundPick(adp: number | null, teams: number): string {
  if (adp === null || adp < 1) return "–";
  const pick = Math.round(adp);
  const round = Math.floor((pick - 1) / teams) + 1;
  const inRound = ((pick - 1) % teams) + 1;
  return `${round}.${String(inRound).padStart(2, "0")}`;
}

export const TAGS = ["target", "avoid", "sleeper", "watch"] as const;
export type Tag = (typeof TAGS)[number];

export const TAG_LABEL: Readonly<Record<Tag, string>> = {
  target: "Target",
  avoid: "Avoid",
  sleeper: "My sleeper",
  watch: "Watch",
};
