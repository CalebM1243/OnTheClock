/** An auction beside the player up for bids: what each other team can still do, and the
 * sale that just ended. Facts of the board only; no advice is worked out here. */
import type { DraftPick, DraftSnapshot, Position, TeamState } from "./api.gen";
import type { AuctionBlock } from "./auction-block";

/** What a team can do about the player up for bids: it has the high bid, it can go over
 * it, or it can't. "none" with nobody up. */
export type Standing = "high" | "in" | "out" | "none";

export interface TeamMoney {
  readonly left: number;
  /** The most it can bid on one player; null once its roster is full. */
  readonly most: number | null;
  /** Its money beside the richest team's, 0 to 1: how long its bar is. */
  readonly share: number;
  readonly standing: Standing;
}

/** The sale that ended last. */
export interface SoldView {
  readonly playerId: string;
  readonly name: string;
  readonly position: Position | null;
  readonly nflTeam: string | null;
  readonly price: number | null;
  /** The buyer's name, or "you". */
  readonly buyer: string;
  readonly mine: boolean;
}

function standing(most: number | null, slot: number | null, block: AuctionBlock | null): Standing {
  if (block === null) return "none";
  if (slot !== null && block.bidderSlot === slot) return "high";
  return most !== null && most > block.bid ? "in" : "out";
}

/** A team's money in an auction; null in any other draft, or where the board can't tell. */
export function teamMoney(
  snapshot: DraftSnapshot,
  team: TeamState | undefined,
  slot: number | null,
  block: AuctionBlock | null,
): TeamMoney | null {
  if (snapshot.context.settings.draftType !== "auction") return null;
  const left = team?.budgetLeft ?? null;
  const maxBid = team?.maxBid ?? null;
  if (left === null || maxBid === null) return null;
  const richest = Math.max(1, ...snapshot.teams.map((each) => each.budgetLeft ?? 0));
  const most = team?.rosterSpotsLeft === 0 ? null : maxBid;
  return { left, most, share: Math.max(0, left) / richest, standing: standing(most, slot, block) };
}

export interface BidLimits {
  /** The most the team can bid on one player and still fill every spot at $1. */
  readonly mine: number;
  /** The most any other team can bid; null when not known. */
  readonly others: number | null;
}

/** The most the team and anyone else can bid now. A sheet from before the last sale (not
 * `fresh`) still has the money from before it, so the board's own is used until the next one. */
export function bidLimits(
  sheet: { readonly maxBid: number; readonly othersMaxBid: number },
  snapshot: DraftSnapshot,
  managerId: string,
  fresh: boolean,
): BidLimits {
  const others = Number.isFinite(sheet.othersMaxBid) ? sheet.othersMaxBid : null;
  const mine = snapshot.teams.find((team) => team.managerId === managerId)?.maxBid ?? null;
  if (fresh || mine === null) return { mine: sheet.maxBid, others };
  const rivals = snapshot.teams.filter((t) => t.managerId !== managerId && t.rosterSpotsLeft > 0);
  return { mine, others: Math.max(0, ...rivals.map((team) => team.maxBid ?? 0)) };
}

/** The money in words, as one line. */
export function moneyWords(money: TeamMoney): string {
  const can = money.most === null ? "roster full" : `bids up to $${money.most}`;
  return `$${money.left} left · ${can}`;
}

/** The latest player bid on and sold. Keepers were not bid on. */
export function latestSale(snapshot: DraftSnapshot): DraftPick | undefined {
  let last: DraftPick | undefined;
  for (const pick of snapshot.picks) {
    if (!pick.isKeeper && (last === undefined || pick.pickNo > last.pickNo)) last = pick;
  }
  return last;
}

/** The last sale as a card says it, in a draft under way. `nameOf`: what the buying team is
 * called. */
export function soldView(
  snapshot: DraftSnapshot,
  managerId: string,
  nameOf: (pick: DraftPick) => string,
): SoldView | null {
  const sale = snapshot.status === "drafting" ? latestSale(snapshot) : undefined;
  if (sale === undefined) return null;
  const mine = snapshot.context.slotToManagerId[String(sale.draftSlot)] === managerId;
  const { playerKey, name, position, nflTeam } = sale.player;
  return {
    playerId: playerKey,
    name,
    position,
    nflTeam,
    price: sale.auctionAmount,
    buyer: mine ? "you" : nameOf(sale),
    mine,
  };
}

/** Where a team's money went in a finished auction. */
export interface SpentView {
  readonly spent: number;
  /** What the team had: what it paid and what it has left. */
  readonly budget: number;
  readonly left: number;
  /** Dollars by position, most first. */
  readonly parts: readonly { readonly position: string; readonly dollars: number }[];
}

/** The team in `slot`'s money, once an auction is over; null in any other draft, and when a
 * price is missing: the sum would be wrong. */
export function spentView(snapshot: DraftSnapshot | null, slot: number | null): SpentView | null {
  if (snapshot?.context.settings.draftType !== "auction" || slot === null) return null;
  const managerId = snapshot.context.slotToManagerId[String(slot)];
  const left = snapshot.teams.find((team) => team.managerId === managerId)?.budgetLeft ?? null;
  const mine = snapshot.picks.filter((pick) => pick.draftSlot === slot);
  if (left === null || mine.length === 0) return null;
  const by = new Map<string, number>();
  for (const { auctionAmount, player } of mine) {
    if (auctionAmount === null) return null;
    const position = player.position ?? "?";
    by.set(position, (by.get(position) ?? 0) + auctionAmount);
  }
  const parts = [...by]
    .map(([position, dollars]) => ({ position, dollars }))
    .sort((a, b) => b.dollars - a.dollars);
  const spent = parts.reduce((sum, part) => sum + part.dollars, 0);
  return { spent, budget: spent + left, left, parts };
}
