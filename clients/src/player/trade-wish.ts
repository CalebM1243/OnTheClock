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

let team: string | null = null;

/** The team to trade with, handed from All rosters to the Trades tab the same way. */
export function wishTeam(teamId: string): void {
  team = teamId;
}

export function takeTeamWish(): string | null {
  const taken = team;
  team = null;
  return taken;
}
