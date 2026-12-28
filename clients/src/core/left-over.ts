/**
 * "Nobody took" (issue #2380): the rows of the players left when a draft ended, and where
 * each would stand on the person's own team. A list, not advice.
 */
import type { DraftReport, LeftPlayer, Position, TeamReport } from "./api.gen";

export interface LeftRow {
  readonly id: string;
  readonly name: string;
  readonly position: Position;
  readonly team: string | null;
  readonly points: string;
  readonly injury: string | null;
  /** "would be your 3rd receiver"; null where he wouldn't be near the top. */
  readonly line: string | null;
}

export const LEFT_NOTE =
  "As of the end of your draft. Your league's waiver rules decide when you can add them.";

const NAMES: Readonly<Record<Position, string>> = {
  QB: "quarterback",
  RB: "running back",
  WR: "receiver",
  TE: "tight end",
  K: "kicker",
  DEF: "defense",
  DL: "defensive lineman",
  LB: "linebacker",
  DB: "defensive back",
};

/** How high he must stand on your team for the line: more start at these two. */
const WITHIN: Partial<Record<Position, number>> = { RB: 4, WR: 4 };

const nth = ["", "1st", "2nd", "3rd", "4th"];

function lineFor(player: LeftPlayer, mine: TeamReport | undefined): string | null {
  if (mine === undefined) return null;
  const have = mine.depth?.find((one) => one.position === player.position)?.points ?? [];
  const place = 1 + have.filter((points) => points >= player.points).length;
  if (place > (WITHIN[player.position] ?? 2)) return null;
  return `would be your ${nth[place] ?? ""} ${NAMES[player.position]}`;
}

export function leftRows(report: DraftReport, mine: TeamReport | undefined): readonly LeftRow[] {
  return (report.left ?? []).map((player) => ({
    // Ours is "sleeper:123"; pictures and the player view take Sleeper's own number.
    id: player.playerId.replace(/^sleeper:/, ""),
    name: player.name,
    position: player.position,
    team: player.nflTeam,
    points: `${Math.round(player.points)} pts`,
    injury: player.injury ?? null,
    line: lineFor(player, mine),
  }));
}
