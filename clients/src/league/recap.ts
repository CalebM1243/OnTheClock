/**
 * The season recap's awards, worked out from whatever sections of the league page have
 * data. Pure: no browser, no server. Every section is optional, and an award whose data
 * is missing is left out, so the page grows as the other sections arrive.
 *
 * Teams are display names only (never league ids or league names), so the shared text
 * carries nothing that identifies the league beyond what the person chooses to post.
 */
import type { TransactionCard } from "../core/api.gen";

/** Points a team's bench scored above what its starters did, summed over the season. */
export interface BenchRegret {
  readonly team: string;
  readonly pointsLeft: number;
  /** Games lost that a better lineup would have won. */
  readonly winsCost: number;
}

/** A team's record against what its scores earn against every team every week. */
export interface Luck {
  readonly team: string;
  readonly wins: number;
  readonly expectedWins: number;
}

/** A draft pick's real points against what its draft slot usually returns. */
export interface DraftPickResult {
  readonly team: string;
  readonly player: string;
  readonly round: number;
  /** Season points above (positive) or below (negative) the slot's expectation. */
  readonly surplus: number;
}

export interface RecapInput {
  readonly transactions?: TransactionCard;
  readonly bench?: readonly BenchRegret[];
  readonly luck?: readonly Luck[];
  readonly draft?: readonly DraftPickResult[];
  /** Display name for a team number in the transactions card. */
  readonly teamName?: (team: number) => string;
}

export type AwardTone = "gold" | "red" | "green" | "blue" | "violet";

export interface Award {
  readonly id: string;
  readonly title: string;
  readonly tone: AwardTone;
  readonly winner: string;
  readonly stat: string;
  readonly detail: string;
}

const signed = (value: number, unit: string): string =>
  `${value > 0 ? "+" : ""}${value.toFixed(1)} ${unit}`;

function maxBy<T>(items: readonly T[], key: (item: T) => number): T | undefined {
  let best: T | undefined;
  for (const item of items) if (best === undefined || key(item) > key(best)) best = item;
  return best;
}

function tradeAwards(card: TransactionCard, name: (team: number) => string): Award[] {
  const out: Award[] = [];
  const trades = card.moves.filter((m) => m.kind === "trade" && m.winner !== null);
  const big = maxBy(trades, (m) => m.swing);
  if (big !== undefined && big.winner !== null) {
    const win = big.sides.find((s) => s.team === big.winner);
    const lose = big.sides.find((s) => s.team !== big.winner);
    out.push({
      id: "best-trade",
      title: "Best trade",
      tone: "gold",
      winner: name(big.winner),
      stat: signed(win?.gain ?? big.swing, "pts"),
      detail: `Week ${big.week}: got ${win?.gets.join(", ") ?? "?"} for ${win?.gives.join(", ") ?? "?"}.`,
    });
    if (lose !== undefined) {
      out.push({
        id: "worst-trade",
        title: "Worst trade",
        tone: "red",
        winner: name(lose.team),
        stat: signed(lose.gain, "pts"),
        detail: `Week ${big.week}: got ${lose.gets.join(", ") || "nothing"} for ${lose.gives.join(", ") || "nothing"}.`,
      });
    }
  }
  const pickups = card.moves.filter((m) => m.kind !== "trade");
  const pick = maxBy(pickups, (m) => m.swing);
  const side = pick?.sides[0];
  if (pick !== undefined && side !== undefined && pick.swing > 0) {
    out.push({
      id: "best-pickup",
      title: "Best waiver pickup",
      tone: "green",
      winner: name(side.team),
      stat: signed(pick.swing, "pts"),
      detail: `Week ${pick.week}: picked up ${side.gets.join(", ") || "a player"}.`,
    });
  }
  const market = maxBy(card.teams, (t) => t.total);
  if (market !== undefined && market.total > 0) {
    out.push({
      id: "market",
      title: "Played the market best",
      tone: "blue",
      winner: name(market.team),
      stat: signed(market.total, "pts"),
      detail: `${market.moves} moves, trades and pickups together.`,
    });
  }
  const busy = maxBy(card.teams, (t) => t.moves);
  if (busy !== undefined && busy.moves >= 3) {
    out.push({
      id: "busiest",
      title: "Most active manager",
      tone: "violet",
      winner: name(busy.team),
      stat: `${busy.moves} moves`,
      detail: "Never met a roster they didn't want to change.",
    });
  }
  return out;
}

/** The recap's awards, in the order they read best. Empty if nothing has data yet. */
export function buildAwards(input: RecapInput): Award[] {
  const out: Award[] = [];
  const name = input.teamName ?? ((team: number): string => `Team ${team}`);
  if (input.transactions !== undefined) out.push(...tradeAwards(input.transactions, name));
  const bench = maxBy(input.bench ?? [], (b) => b.pointsLeft);
  if (bench !== undefined && bench.pointsLeft > 0) {
    out.push({
      id: "bench",
      title: "Most points left on the bench",
      tone: "red",
      winner: bench.team,
      stat: `${bench.pointsLeft.toFixed(1)} pts`,
      detail:
        bench.winsCost > 0 ? `Cost ${bench.winsCost} win${bench.winsCost === 1 ? "" : "s"}.` : "",
    });
  }
  const unlucky = maxBy(input.luck ?? [], (l) => l.expectedWins - l.wins);
  if (unlucky !== undefined && unlucky.expectedWins - unlucky.wins > 0) {
    out.push({
      id: "unluckiest",
      title: "Unluckiest team",
      tone: "blue",
      winner: unlucky.team,
      stat: `${unlucky.wins} wins, earned ${unlucky.expectedWins.toFixed(1)}`,
      detail: "Record against what their scores deserved.",
    });
  }
  const lucky = maxBy(input.luck ?? [], (l) => l.wins - l.expectedWins);
  if (lucky !== undefined && lucky.wins - lucky.expectedWins > 0) {
    out.push({
      id: "luckiest",
      title: "Luckiest team",
      tone: "green",
      winner: lucky.team,
      stat: `${lucky.wins} wins, earned ${lucky.expectedWins.toFixed(1)}`,
      detail: "More wins than their scores earned.",
    });
  }
  const steal = maxBy(input.draft ?? [], (d) => d.surplus);
  if (steal !== undefined && steal.surplus > 0) {
    out.push({
      id: "steal",
      title: "Draft steal",
      tone: "gold",
      winner: steal.team,
      stat: signed(steal.surplus, "pts"),
      detail: `${steal.player}, round ${steal.round}.`,
    });
  }
  const bust = maxBy(input.draft ?? [], (d) => -d.surplus);
  if (bust !== undefined && bust.surplus < 0) {
    out.push({
      id: "bust",
      title: "Draft bust",
      tone: "red",
      winner: bust.team,
      stat: signed(bust.surplus, "pts"),
      detail: `${bust.player}, round ${bust.round}.`,
    });
  }
  return out;
}

/** The awards as plain text for pasting into a group chat. */
export function recapText(awards: readonly Award[]): string {
  const lines = awards.map(
    (a) => `${a.title}: ${a.winner} (${a.stat})${a.detail ? ` ${a.detail}` : ""}`,
  );
  return ["Season recap", "", ...lines].join("\n");
}
