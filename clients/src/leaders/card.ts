/** The week's best team as a picture. No league, no owners: only names and points. */
import type { WeekLeadersOut } from "../core/api.gen";
import { shortSlot } from "../league/slot-name";
import { cleanName } from "../share/canvas";
import type { LineupData, LineupRow } from "../share/lineup-card";
import { points } from "./words";

const SCORING = { ppr: "PPR", half: "Half PPR", std: "Standard" } as const;

export function cardData(
  leaders: WeekLeadersOut,
  scoring: keyof typeof SCORING | null,
): LineupData {
  const rows: LineupRow[] = leaders.best.map(({ slot, player }) => ({
    slot: shortSlot(slot),
    name: player === null ? null : cleanName(player.name),
    position: player?.position ?? null,
    team: player?.team ?? null,
    points: player === null ? null : points(player.points),
    word: "",
  }));
  return {
    week: leaders.week === 0 ? `${leaders.season} season` : `Week ${leaders.week}`,
    team: "The best team",
    heading: scoring === null ? "In my league's scoring" : SCORING[scoring],
    rows,
    total: { label: "Total", points: points(leaders.total) },
  };
}
