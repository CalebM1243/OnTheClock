/** The plan during an auction (#3002): each open spot with its dollars and who is still there,
 * and where the money stands. Counted from the draft's own board; no advice reads it. */
import { fitPlan, seatBought, spotsOf, type Bought, type Spot } from "../../cheatsheet/money-plan";
import type { DraftSnapshot, PlanPlayer, RosterEntry } from "../../core/api.gen";
import { bareId } from "../../core/player-id";
import { dollarsIn, meantBy, paidFor, playersOn } from "./money";
import type { MoneyPlan } from "./use-plan";

export interface BidPlayer {
  readonly player: PlanPlayer;
  /** What he went for; `null` while he is still there. */
  readonly sold: number | null;
  readonly up: boolean;
}

export interface BidSpot {
  readonly spot: Spot;
  /** `null` when no dollars were planned. */
  readonly dollars: number | null;
  readonly players: readonly BidPlayer[];
  readonly yours: Bought | null;
}

export interface Bids {
  readonly spots: readonly BidSpot[];
  /** "$11 over plan. $74 left for 6 spots." */
  readonly stand: string;
}

const boughtOf = (entry: RosterEntry): Bought => ({
  id: entry.player.playerKey,
  name: entry.player.name,
  team: entry.player.nflTeam,
  position: entry.player.position,
  paid: entry.auctionAmount ?? 0,
});

/** Kept players first, then in the order they were bought, so a seat once taken stays. */
const inOrder = (entries: readonly RosterEntry[]): readonly Bought[] =>
  [...entries]
    .sort((a, b) => Number(b.isKeeper) - Number(a.isKeeper) || (a.pickNo ?? 0) - (b.pickNo ?? 0))
    .map(boughtOf);

function standWords(over: number | null, left: number, open: number): string {
  const plan =
    over === null
      ? ""
      : over > 0
        ? `$${over} over plan. `
        : over < 0
          ? `$${-over} under plan. `
          : "On plan. ";
  return open === 0
    ? `${plan}Your team is full, with $${left} left.`
    : `${plan}$${left} left for ${open} ${open === 1 ? "spot" : "spots"}.`;
}

/** `null` without a plan, a team or its money. `up`: the player up for bids. */
export function bidsNow(
  saved: MoneyPlan | null,
  snapshot: DraftSnapshot,
  slot: number | null,
  up: string | null,
): Bids | null {
  if (saved === null || saved.spots.length === 0 || slot === null) return null;
  const { context, teams } = snapshot;
  const team = teams.find((t) => t.managerId === context.slotToManagerId[String(slot)]);
  if (team === undefined || team.budgetLeft === null) return null;
  const spots = spotsOf(context);
  const bought = inOrder(team.entries);
  const { held } = seatBought(spots, bought, meantBy(saved));
  // Spots the plan has no place for (defenders) are kept a dollar each.
  const extra = Math.max(0, team.entries.length + team.rosterSpotsLeft - spots.length);
  const total = team.budgetLeft + (team.budgetSpent ?? paidFor(bought)) - extra;
  const dollars =
    saved.money === undefined
      ? null
      : fitPlan(spots, { dollars: dollarsIn(saved), money: saved.money }, total);
  const sold = new Map(
    teams.flatMap((t) => t.entries.map((e) => [bareId(e.player.playerKey), e.auctionAmount ?? 0])),
  );
  const over =
    dollars === null || held.size === 0
      ? null
      : [...held].reduce((n, [id, p]) => n + p.paid - (dollars[id] ?? 1), 0);
  return {
    spots: spots.map((spot) => ({
      spot,
      dollars: dollars?.[spot.id] ?? null,
      yours: held.get(spot.id) ?? null,
      players: playersOn(saved, spot.id).map((player) => ({
        player,
        sold: sold.get(bareId(player.playerId)) ?? null,
        up: up !== null && bareId(up) === bareId(player.playerId),
      })),
    })),
    stand: standWords(over, team.budgetLeft, team.rosterSpotsLeft),
  };
}
