/** What the Prizes page says (issue #2207). No money is held or moved, and nothing here
 * calls a prize a wager. */
import type { PrizeRowOut, PrizesOut } from "../core/api.gen";
import { teamLabel } from "./names";

export type Kind = PrizeRowOut["kind"];

export const KINDS: readonly Kind[] = [
  "champion",
  "second",
  "third",
  "most_points",
  "best_record",
  "weekly",
  "last_place",
];

export const PRIZE: Readonly<Record<Kind, string>> = {
  champion: "Champion",
  second: "Second place",
  third: "Third place",
  most_points: "Most points",
  best_record: "Best record",
  weekly: "Best score each week",
  last_place: "Last place pays",
};

export function money(prizes: PrizesOut, amount: number): string {
  const sign = prizes.setup?.currency ?? "$";
  return `${sign}${amount.toLocaleString("en-US", { maximumFractionDigits: 2 })}`;
}

export const nameOf = (prizes: PrizesOut, team: number): string =>
  teamLabel(prizes.teamNames ?? {}, team);

const COUNT: readonly string[] = ["", "", "two", "three", "four", "five", "six"];

function who(prizes: PrizesOut, winners: readonly number[]): string {
  const names = winners.map((team) => nameOf(prizes, team));
  if (names.length < 2) return names.join("");
  const last = names.pop() ?? "";
  return `${names.join(", ")} and ${last}`;
}

const shared = (row: PrizeRowOut): string =>
  row.winners.length < 2 ? "" : `, shared by ${COUNT[row.winners.length] ?? row.winners.length}`;

export const labelOf = (row: PrizeRowOut): string =>
  typeof row.week === "number" ? `Week ${row.week}` : PRIZE[row.kind];

function measure(row: PrizeRowOut): string {
  if (typeof row.record === "string") return `, ${row.record}`;
  return typeof row.value === "number" ? `, ${row.value.toLocaleString("en-US")} points` : "";
}

function leading(prizes: PrizesOut, row: PrizeRowOut): string {
  if (row.winners.length === 0) return "Not decided yet";
  const names = who(prizes, row.winners);
  const many = row.winners.length > 1;
  if (row.kind === "last_place") return `${names} ${many ? "are" : "is"} last now`;
  const lead = `${names} ${many ? "lead" : "leads"}`;
  if (typeof row.margin === "number") return `${lead} by ${row.margin.toLocaleString("en-US")}`;
  return `${lead}${measure(row)}`;
}

/** Who won it, or who leads now. */
export function resultOf(prizes: PrizesOut, row: PrizeRowOut): string {
  if (row.open) return leading(prizes, row);
  const names = who(prizes, row.winners);
  if (row.kind === "last_place") return `${names} ${row.winners.length > 1 ? "pay" : "pays"}`;
  const said = `${names}${measure(row)}${shared(row)}`;
  return row.provisional ? `${said}. Scores may still change until Thursday` : said;
}

/** What has come in, and whether the prizes match it. */
export function moneyLines(prizes: PrizesOut): readonly string[] {
  const offered = prizes.offered ?? 0;
  const expected = prizes.expectedIn ?? 0;
  const lines = [
    `Paid in: ${money(prizes, prizes.paidIn ?? 0)} of ${money(prizes, (prizes.setup?.fee ?? 0) * prizes.teams.length)}.`,
    `Prizes add up to ${money(prizes, offered)}.`,
  ];
  if (offered > expected)
    lines.push(`That is ${money(prizes, offered - expected)} more than the league pays in.`);
  if (offered < expected)
    lines.push(`That is ${money(prizes, expected - offered)} less than the league pays in.`);
  return lines;
}

/** For the group chat: who has won what. Who has paid is left out. */
export function chatText(prizes: PrizesOut): string {
  const lines = prizes.rows.map(
    (row) => `${labelOf(row)} (${money(prizes, row.amount)}): ${resultOf(prizes, row)}`,
  );
  const totals = (prizes.totals ?? []).map(
    (t) => `${nameOf(prizes, t.team)} ${money(prizes, t.won)}`,
  );
  if (totals.length > 0) lines.push(`Won so far: ${totals.join(", ")}`);
  return ["League prizes", ...lines].join("\n");
}
