/** The page's sentences. Facts only: who to add is not said (docs/CLAIMS.md). */
import type { RoleOut } from "../core/api.gen";
import type { Owner } from "./owners";

export const HEADING = "Playing time";
export const LINE = "Who played more, or less, in his last two games than before.";
export const NOT_ADVICE = "Shows who is playing more. It doesn't say who to add.";
export const RESTING =
  "Week 18 is read: some starters rest then, so numbers can move for that alone.";
export const TOO_EARLY = "This opens once players have four games behind them.";
export const NO_SEASON = "No games to read now. This opens during the season.";
export const NOBODY = "Nobody has changed by that much.";

const count = (value: number): string => String(Math.round(value * 10) / 10);

function change(
  label: string,
  before: number | null,
  now: number | null,
  unit = "",
): string | null {
  if (before === null || now === null) return null;
  if (before === 0 && now === 0) return null;
  return `${label} ${count(before)}${unit} to ${count(now)}${unit}`;
}

/** "Snaps 38% to 71%, targets 3 to 8 a game". What a game's row didn't say is left out. */
export function figures(row: RoleOut): string {
  const snaps = change("snaps", row.snapsBefore, row.snapsNow, "%");
  const touches = [
    change("targets", row.targetsBefore, row.targetsNow),
    change("carries", row.carriesBefore, row.carriesNow),
  ].filter((words) => words !== null);
  const parts = [snaps, touches.length === 0 ? null : `${touches.join(", ")} a game`];
  const said = parts.filter((words) => words !== null).join(", ");
  return said.charAt(0).toUpperCase() + said.slice(1);
}

const weekList = (weeks: readonly number[]): string =>
  weeks.length === 1 ? `week ${weeks[0]}` : `weeks ${weeks.join(" and ")}`;

/** Which games were compared, and any left out. */
export function when(row: RoleOut): string {
  const left = row.leftEarly.length === 0 ? "" : ` He left early in ${weekList(row.leftEarly)}.`;
  return `Last two games: ${weekList(row.weeks)}.${left}`;
}

export function ownerWords(owner: Owner): string {
  if (owner.kind === "free") return "Free";
  return owner.kind === "mine" ? "Yours" : owner.team;
}
