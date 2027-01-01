/** The player to ask trade offers for, handed from his player view to the Trades tab, which
 * takes it once when it opens. Kept in memory only: a reload starts without it. */
import type { NamedPlayer } from "../league/trade-load";

let wish: NamedPlayer | null = null;

export function wishTrade(player: NamedPlayer): void {
  wish = player;
}

export function takeTradeWish(): NamedPlayer | null {
  const taken = wish;
  wish = null;
  return taken;
}

/** The team to trade with, handed from its team view the same way. */
let team: string | null = null;

export function wishTradeTeam(teamId: string): void {
  team = teamId;
}

/** The team to set beside your own, handed from its team view to "Two teams". */
let beside: number | null = null;

export function wishCompareTeam(teamId: number): void {
  beside = teamId;
}

export function takeCompareTeam(): number | null {
  const taken = beside;
  beside = null;
  return taken;
}

export function takeTradeTeam(): string | null {
  const taken = team;
  team = null;
  return taken;
}
