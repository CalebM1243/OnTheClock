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
