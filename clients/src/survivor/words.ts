/** The page's sentences. */
import type { WinCellOut } from "../core/api.gen";
import { GOOD } from "./plan";

export const percent = (chance: number): string => `${Math.round(chance * 100)}%`;

export const against = (cell: WinCellOut): string =>
  `${cell.home || cell.neutral ? "" : "@"}${cell.opponent}`;

export function nextWords(week: number | null): string {
  return week === null
    ? `no later week at ${percent(GOOD)} or better`
    : `its next good week is week ${week}`;
}

/** What a screen reader hears for a cell. */
export function cellLabel(team: string, cell: WinCellOut, state: "picked" | "used" | null): string {
  const where = cell.neutral ? "against" : cell.home ? "at home to" : "at";
  const said = state === null ? "" : state === "picked" ? ", your pick" : ", used";
  const result = cell.won === null ? "" : cell.won ? ", won" : ", did not win";
  return `${team} week ${cell.week}, ${where} ${cell.opponent}, ${percent(cell.chance)}${said}${result}`;
}
