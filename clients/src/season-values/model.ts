/** What the steals and busts page shows of the server's answer (issue #2183): which players
 * stand under which tab, and the sentences on their rows. Plain functions. */
import type { SeasonValueOut } from "../core/api.gen";
import { ordinal } from "../core/ordinal";

export const POSITIONS = ["QB", "RB", "WR", "TE", "K", "DEF"] as const;
export type Position = "all" | (typeof POSITIONS)[number];

export type Tab = "steals" | "busts" | "undrafted";
export const TABS: readonly { readonly id: Tab; readonly label: string }[] = [
  { id: "steals", label: "Steals" },
  { id: "busts", label: "Busts" },
  { id: "undrafted", label: "Nobody drafted them" },
];

const PLURAL: Readonly<Record<string, readonly [string, string]>> = {
  QB: ["quarterback", "quarterbacks"],
  RB: ["running back", "running backs"],
  WR: ["receiver", "receivers"],
  TE: ["tight end", "tight ends"],
  K: ["kicker", "kickers"],
  DEF: ["defense", "defenses"],
};

export interface Shown {
  readonly tab: Tab;
  readonly position: Position;
  /** A round of the draft; 0: every round. */
  readonly round: number;
}

/** The players of one tab, the furthest from their pick first. */
export function listed(
  players: readonly SeasonValueOut[],
  shown: Shown,
): readonly SeasonValueOut[] {
  const { tab, position, round } = shown;
  const here = players.filter((p) => position === "all" || p.position === position);
  if (tab === "undrafted") {
    return here.filter((p) => p.pick === null).sort((a, b) => b.gave - a.gave);
  }
  const way = tab === "steals" ? 1 : -1;
  return here
    .filter((p) => p.pick !== null && p.over * way > 0 && (round === 0 || p.round === round))
    .sort((a, b) => (b.over - a.over) * way);
}

/** The rounds that have a player, for the choice of one. */
export function roundsOf(players: readonly SeasonValueOut[]): readonly number[] {
  return [...new Set(players.flatMap((p) => (p.round === null ? [] : [p.round])))].sort(
    (a, b) => a - b,
  );
}

const points = (n: number): string => `${n} point${n === 1 ? "" : "s"}`;

/** "Usually picked 74th. Finished 3rd among receivers. 118 points more than that pick gives."
 * The missed games close it: they are why most busts are busts. */
export function rowWords(player: SeasonValueOut): string {
  const [one, many] = PLURAL[player.position] ?? ["player", "players"];
  const finished = `Finished ${ordinal(player.finishedRank)} among ${many}.`;
  const by = Math.round(Math.abs(player.over));
  const said =
    player.pick === null
      ? [
          "Not usually drafted.",
          finished,
          `${points(Math.round(player.gave))} above a free ${one}.`,
        ]
      : [
          `Usually picked ${ordinal(Math.round(player.pick))}.`,
          finished,
          `${points(by)} ${player.over < 0 ? "less" : "more"} than that pick gives.`,
        ];
  if (player.missed > 0)
    said.push(`Missed ${player.missed} game${player.missed === 1 ? "" : "s"}.`);
  return said.join(" ");
}

/** The number at the end of a row, and on the picture. */
export function figure(player: SeasonValueOut): string {
  const by = Math.round(player.pick === null ? player.gave : player.over);
  return by > 0 ? `+${by}` : String(by).replace("-", "−");
}
