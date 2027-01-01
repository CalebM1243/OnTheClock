/** An auction held in one room (#2977): the money, the sales in order and the rules a sale
 * must keep. Pure: the page keeps what these return (`keep.ts`). No values and no advice:
 * the screen is for the whole room. */
import type { Clock, Player, Setup, Timed } from "./model";

export interface AuctionSetup {
  readonly teams: readonly string[];
  /** Each team's money, in the teams' order. */
  readonly money: readonly number[];
  readonly minBid: number;
  /** Players each team buys, those kept among them. */
  readonly spots: number;
  readonly lineup: Setup["lineup"];
  /** Seconds after a bid; 0: no clock. */
  readonly seconds: number;
}

export interface Sale {
  readonly player: Player;
  readonly team: number;
  readonly price: number;
  /** Kept from last season: nobody named him and no turn passed. */
  readonly kept: boolean;
  /** The team whose turn named him. */
  readonly by: number;
  /** This sale ended a trip round the table. */
  readonly wrapped: boolean;
}

/** The player being bid on, and what has been typed so far. */
export interface Block {
  readonly player: Player;
  readonly team: number | null;
}

export interface Auction extends Timed {
  readonly kind: "auction";
  readonly setup: AuctionSetup;
  readonly sales: readonly Sale[];
  /** Whose turn it is to name a player. */
  readonly turn: number;
  readonly block: Block | null;
}

export const DEFAULT_MONEY = 200;
export const DEFAULT_MIN_BID = 1;
export const DEFAULT_BID_SECONDS = 10;
export const MAX_MONEY = 100_000;

const NO_CLOCK: Clock = { endsAt: null, left: null };

export function newAuction(setup: AuctionSetup): Auction {
  return { kind: "auction", setup, sales: [], turn: 0, block: null, clock: NO_CLOCK };
}

export const teamName = (auction: Auction, team: number): string =>
  auction.setup.teams[team] ?? `Team ${team + 1}`;

export const salesOf = (auction: Auction, team: number): Sale[] =>
  auction.sales.filter((sale) => sale.team === team);

export const openSpots = (auction: Auction, team: number): number =>
  Math.max(0, auction.setup.spots - salesOf(auction, team).length);

const spent = (auction: Auction, team: number): number =>
  salesOf(auction, team).reduce((sum, sale) => sum + sale.price, 0);

export const moneyLeft = (auction: Auction, team: number): number =>
  (auction.setup.money[team] ?? 0) - spent(auction, team);

/** The most a team can bid: its money less the smallest bid for every other open spot. */
export function mostBid(auction: Auction, team: number): number {
  const open = openSpots(auction, team);
  if (open === 0) return 0;
  return Math.max(0, moneyLeft(auction, team) - auction.setup.minBid * (open - 1));
}

export const soldTo = (auction: Auction, playerId: string): Sale | null =>
  auction.sales.find((sale) => sale.player.id === playerId) ?? null;

export const done = (auction: Auction): boolean =>
  auction.setup.teams.every((_, team) => openSpots(auction, team) === 0);

/** The next team after `from` with a spot to fill; `from` itself when no other has one. */
export function nextAfter(auction: Auction, from: number): number {
  const count = auction.setup.teams.length;
  for (let step = 1; step <= count; step += 1) {
    const team = (from + step) % count;
    if (openSpots(auction, team) > 0) return team;
  }
  return from;
}

/** Whose turn it is to name a player: a full team is passed over. */
export const turnOf = (auction: Auction): number =>
  openSpots(auction, auction.turn) > 0 ? auction.turn : nextAfter(auction, auction.turn);

const spotsWords = (count: number): string => `${count} ${count === 1 ? "spot" : "spots"}`;

/** Why a team can't have a player at a price, in words; null when it can. A kept player may
 * cost less than the smallest bid. */
export function saleProblem(
  auction: Auction,
  team: number,
  price: number,
  kept: boolean,
): string | null {
  const name = teamName(auction, team);
  const open = openSpots(auction, team);
  if (open === 0) return `${name} has no open spot.`;
  if (!Number.isInteger(price) || price < 0) return "Type the price in whole dollars.";
  const least = kept ? 0 : auction.setup.minBid;
  if (price < least) return `The smallest bid is $${least}.`;
  const most = mostBid(auction, team);
  if (price <= most) return null;
  return `${name} can pay at most $${most} and still fill ${spotsWords(open)}.`;
}

/** A player goes up for bids, and the bid clock starts. */
export function name(auction: Auction, player: Player, now: number): Auction {
  const time = auction.setup.seconds * 1000;
  return {
    ...auction,
    recess: null,
    block: { player, team: null },
    clock: time === 0 ? NO_CLOCK : { endsAt: now + time, left: null },
  };
}

/** A new bid: the clock starts again. A paused one stays paused. */
export function bid(auction: Auction, now: number): Auction {
  const time = auction.setup.seconds * 1000;
  if (time === 0 || auction.block === null) return auction;
  const paused = auction.clock.left !== null;
  return {
    ...auction,
    clock: paused ? { endsAt: null, left: time } : { endsAt: now + time, left: null },
  };
}

export const winner = (auction: Auction, team: number | null): Auction =>
  auction.block === null ? auction : { ...auction, block: { ...auction.block, team } };

/** Takes the player off the block unsold. */
export const unname = (auction: Auction): Auction => ({
  ...auction,
  block: null,
  clock: NO_CLOCK,
});

/** Sells a player. The caller has asked `saleProblem` first; a sale that breaks the rules,
 * or of a player already sold, changes nothing. */
export function sell(
  auction: Auction,
  player: Player,
  team: number,
  price: number,
  kept: boolean,
): Auction {
  if (saleProblem(auction, team, price, kept) !== null) return auction;
  if (soldTo(auction, player.id) !== null) return auction;
  const by = turnOf(auction);
  const sold = {
    ...auction,
    sales: [...auction.sales, { player, team, price, kept, by, wrapped: false }],
  };
  if (kept) return sold;
  const turn = nextAfter(sold, by);
  const sales = [...auction.sales, { player, team, price, kept, by, wrapped: turn <= by }];
  return { ...unname(sold), sales, turn, recess: null };
}

const others = (auction: Auction, playerId: string): Auction => ({
  ...auction,
  sales: auction.sales.filter((sale) => sale.player.id !== playerId),
});

/** Why a sale can't be changed so; null when it can. */
export function changeProblem(
  auction: Auction,
  playerId: string,
  team: number,
  price: number,
): string | null {
  const sale = soldTo(auction, playerId);
  if (sale === null) return "That sale is gone.";
  return saleProblem(others(auction, playerId), team, price, sale.kept);
}

/** Another team or price for a sale already made. */
export function change(auction: Auction, playerId: string, team: number, price: number): Auction {
  if (changeProblem(auction, playerId, team, price) !== null) return auction;
  return {
    ...auction,
    sales: auction.sales.map((sale) =>
      sale.player.id === playerId ? { ...sale, team, price } : sale,
    ),
  };
}

export const remove = (auction: Auction, playerId: string): Auction => others(auction, playerId);

/** Takes back the last sale that wasn't a kept player; its team names again. */
export function undo(auction: Auction): Auction {
  const last = auction.sales.filter((sale) => !sale.kept).at(-1);
  if (last === undefined) return auction;
  return { ...unname(others(auction, last.player.id)), turn: last.by };
}

/** A team's money changed by hand, never below what it has spent and needs for its open
 * spots. */
export function setMoney(auction: Auction, team: number, money: number): Auction {
  const least = spent(auction, team) + auction.setup.minBid * openSpots(auction, team);
  const wanted = Math.min(MAX_MONEY, Math.max(least, Math.floor(money) || 0));
  return {
    ...auction,
    setup: {
      ...auction.setup,
      money: auction.setup.money.map((was, at) => (at === team ? wanted : was)),
    },
  };
}

/** Trips round the table finished so far. */
export const trips = (auction: Auction): number =>
  auction.sales.filter((sale) => sale.wrapped).length;

export interface Trip {
  readonly number: number;
  readonly dearest: Sale;
  /** The team with the most money left, among those that can still buy. */
  readonly richest: number;
}

/** What to say once a trip has just ended and nobody is up for bids yet. */
export function tripOver(auction: Auction): Trip | null {
  const drafted = auction.sales.filter((sale) => !sale.kept);
  if (auction.block !== null || drafted.at(-1)?.wrapped !== true || done(auction)) return null;
  const ends = drafted.flatMap((sale, at) => (sale.wrapped ? [at] : []));
  const from = ends.length > 1 ? (ends[ends.length - 2] ?? -1) + 1 : 0;
  const dearest = drafted
    .slice(from)
    .reduce((most, sale) => (sale.price > most.price ? sale : most));
  const richest = auction.setup.teams
    .map((_, team) => team)
    .filter((team) => openSpots(auction, team) > 0)
    .reduce((best, team) => (moneyLeft(auction, team) > moneyLeft(auction, best) ? team : best));
  return { number: ends.length, dearest, richest };
}
