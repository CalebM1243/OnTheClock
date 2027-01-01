/** The draft as this browser keeps it: written at once after every change, read back after
 * a reload, and saved to or opened from a file. */
import type { TextStore } from "../dashboard/remembered";
import {
  type Auction,
  type AuctionSetup,
  type Block,
  DEFAULT_MIN_BID,
  DEFAULT_MONEY,
  MAX_MONEY,
  type Sale,
} from "./auction-model";
import {
  DEFAULT_LINEUP,
  type Draft,
  type Entry,
  MAX_ROUNDS,
  MAX_TEAMS,
  MIN_TEAMS,
  type Recess,
  type Setup,
  SPOTS,
} from "./model";

export const HOST_KEY = "ontheclock.host.v1";
export const CHANNEL = "handcuff-host";

type Bag = Readonly<Record<string, unknown>>;

const bag = (value: unknown): Bag =>
  typeof value === "object" && value !== null ? (value as Bag) : {};

const text = (value: unknown, most: number): string =>
  typeof value === "string" ? value.slice(0, most) : "";

const whole = (value: unknown, low: number, high: number, or: number): number =>
  typeof value === "number" && Number.isFinite(value)
    ? Math.min(high, Math.max(low, Math.floor(value)))
    : or;

function setupFrom(value: unknown): Setup | null {
  const found = bag(value);
  const teams = Array.isArray(found.teams) ? found.teams.slice(0, MAX_TEAMS) : [];
  if (teams.length < MIN_TEAMS) return null;
  const lineup = bag(found.lineup);
  return {
    teams: teams.map((name, at) => text(name, 60) || `Team ${at + 1}`),
    rounds: whole(found.rounds, 1, MAX_ROUNDS, 15),
    snake: found.snake !== false,
    lineup: Object.fromEntries(
      SPOTS.map((spot) => [spot, whole(lineup[spot], 0, MAX_ROUNDS, DEFAULT_LINEUP[spot])]),
    ) as Setup["lineup"],
    seconds: whole(found.seconds, 0, 3600, 0),
  };
}

function entryFrom(value: unknown): Entry | null {
  const player = bag(bag(value).player);
  const [id, name] = [text(player.id, 80), text(player.name, 60)];
  if (id === "" || name === "") return null;
  return {
    player: { id, name, position: text(player.position, 8), team: text(player.team, 4) || null },
    kept: bag(value).kept === true,
  };
}

const numbers = (value: unknown): number[] =>
  Array.isArray(value) ? value.filter((n): n is number => Number.isInteger(n) && n > 0) : [];

/** A snake draft or an auction: this browser keeps one at a time. */
export type Held = Draft | Auction;

export const isAuction = (held: Held): held is Auction => "kind" in held;

function saleFrom(value: unknown, teams: number): Sale | null {
  const entry = entryFrom(value);
  const { team, price, by, wrapped } = bag(value);
  if (entry === null || typeof price !== "number" || !Number.isFinite(price)) return null;
  if (!Number.isInteger(team) || (team as number) < 0 || (team as number) >= teams) return null;
  return {
    ...entry,
    team: team as number,
    price: whole(price, 0, MAX_MONEY, 0),
    by: whole(by, 0, teams - 1, 0),
    wrapped: wrapped === true,
  };
}

function blockFrom(value: unknown, teams: number): Block | null {
  const entry = entryFrom(value);
  if (entry === null) return null;
  const { team } = bag(value);
  const known = Number.isInteger(team) && (team as number) >= 0 && (team as number) < teams;
  return { player: entry.player, team: known ? (team as number) : null };
}

function auctionSetupFrom(value: unknown): AuctionSetup | null {
  const shared = setupFrom(value);
  if (shared === null) return null;
  const found = bag(value);
  const money = Array.isArray(found.money) ? (found.money as unknown[]) : [];
  return {
    teams: shared.teams,
    money: shared.teams.map((_, at) => whole(money[at], 0, MAX_MONEY, DEFAULT_MONEY)),
    minBid: whole(found.minBid, 0, MAX_MONEY, DEFAULT_MIN_BID),
    spots: whole(found.spots, 1, MAX_ROUNDS, 15),
    lineup: shared.lineup,
    seconds: shared.seconds,
  };
}

function clockFrom(value: unknown): Draft["clock"] {
  const clock = bag(value);
  return {
    endsAt: typeof clock.endsAt === "number" ? clock.endsAt : null,
    left: typeof clock.left === "number" ? clock.left : null,
  };
}

function recessFrom(value: unknown): { recess?: Recess } {
  const recess = bag(value);
  return typeof recess.until === "number"
    ? { recess: { until: recess.until, ran: recess.ran === true } }
    : {};
}

function auctionFrom(found: Bag): Auction | null {
  const setup = auctionSetupFrom(found.setup);
  if (setup === null) return null;
  const teams = setup.teams.length;
  const sales: Sale[] = [];
  const sold = new Set<string>();
  for (const raw of Array.isArray(found.sales) ? (found.sales as unknown[]) : []) {
    const sale = saleFrom(raw, teams);
    if (sale === null || sold.has(sale.player.id)) continue;
    sold.add(sale.player.id);
    sales.push(sale);
  }
  return {
    ...recessFrom(found.recess),
    kind: "auction",
    setup,
    sales,
    turn: whole(found.turn, 0, teams - 1, 0),
    block: blockFrom(found.block, teams),
    clock: clockFrom(found.clock),
  };
}

/** What was stored or opened, of either kind; null where it is neither. */
export function heldFrom(value: unknown): Held | null {
  const found = bag(value);
  return found.kind === "auction" ? auctionFrom(found) : draftFrom(found);
}

/** A snake draft from what was stored; anything damaged in it is left out rather than
 * losing the rest. */
export function draftFrom(value: unknown): Draft | null {
  const found = bag(value);
  if (found.kind === "auction") return null;
  const setup = setupFrom(found.setup);
  if (setup === null) return null;
  const picks = Object.entries(bag(found.picks)).flatMap(([n, raw]) => {
    const entry = entryFrom(raw);
    return entry === null ? [] : [[n, entry] as const];
  });
  const owners = Object.entries(bag(found.owners)).filter(
    ([, team]) => Number.isInteger(team) && (team as number) < setup.teams.length,
  ) as [string, number][];
  return {
    ...recessFrom(found.recess),
    setup,
    picks: Object.fromEntries(picks),
    owners: Object.fromEntries(owners),
    skipped: numbers(found.skipped),
    log: numbers(found.log),
    clock: clockFrom(found.clock),
  };
}

function parsed<T>(saved: string | null, from: (value: unknown) => T | null): T | null {
  try {
    return from(JSON.parse(saved ?? "null"));
  } catch {
    return null;
  }
}

export const parseDraft = (saved: string | null): Draft | null => parsed(saved, draftFrom);
export const parseHeld = (saved: string | null): Held | null => parsed(saved, heldFrom);

export const readDraft = (store: TextStore): Draft | null => parseDraft(store.getItem(HOST_KEY));
export const readHeld = (store: TextStore): Held | null => parseHeld(store.getItem(HOST_KEY));

export function writeDraft(store: TextStore, draft: Held | null): boolean {
  try {
    store.setItem(HOST_KEY, JSON.stringify(draft));
    return true;
  } catch {
    return false;
  }
}
