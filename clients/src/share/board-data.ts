/**
 * A finished draft board as the picture needs it (issue #2072): players, spots and picks,
 * and no manager's, team's or league's name. Small and pure, so a page can keep it.
 */
import type { DraftPick } from "../core/api.gen";

export interface BoardPick {
  /** The column (draft spot) of the team that made the pick, from 1. */
  readonly column: number;
  readonly round: number;
  readonly name: string;
  readonly position: string | null;
  readonly club: string | null;
  /** "2.04", or "$23" in an auction. */
  readonly at: string;
  readonly price: number | null;
  readonly kept: boolean;
  /** For a traded pick: the draft spot it was first given to. */
  readonly from: number | null;
}

export interface BoardData {
  readonly teams: number;
  readonly rounds: number;
  readonly auction: boolean;
  /** The person's column, from 1; null when it isn't known. */
  readonly mine: number | null;
  readonly picks: readonly BoardPick[];
}

export interface BoardShape {
  readonly teams: number;
  readonly rounds: number;
  readonly auction: boolean;
  readonly slot: number | null;
}

function pickOf(pick: DraftPick, auction: boolean): BoardPick {
  const column = pick.manager.draftSlot ?? pick.draftSlot;
  const price = pick.auctionAmount;
  return {
    column,
    round: pick.round,
    name: pick.player.name,
    position: pick.player.position,
    club: pick.player.nflTeam,
    at: price === null ? `${pick.round}.${String(pick.roundPick).padStart(2, "0")}` : `$${price}`,
    price,
    kept: pick.isKeeper,
    from: auction || column === pick.draftSlot ? null : pick.draftSlot,
  };
}

export function boardOf(picks: readonly DraftPick[], shape: BoardShape): BoardData {
  const { teams, rounds, auction, slot } = shape;
  return {
    teams,
    rounds,
    auction,
    mine: slot,
    picks: picks.map((pick) => pickOf(pick, auction)),
  };
}

const whole = (v: unknown, most: number): v is number =>
  typeof v === "number" && Number.isInteger(v) && v >= 1 && v <= most;

const text = (v: unknown): string | null => (typeof v === "string" ? v : null);

/** The most teams and rounds a picture is drawn for. */
const MOST_TEAMS = 32;
const MOST_ROUNDS = 60;

function keptPick(v: unknown, teams: number): BoardPick | null {
  if (typeof v !== "object" || v === null) return null;
  const p = v as Record<string, unknown>;
  if (!whole(p.column, teams) || !whole(p.round, MOST_ROUNDS)) return null;
  if (typeof p.name !== "string" || typeof p.at !== "string") return null;
  return {
    column: p.column,
    round: p.round,
    name: p.name,
    position: text(p.position),
    club: text(p.club),
    at: p.at,
    price: typeof p.price === "number" ? p.price : null,
    kept: p.kept === true,
    from: whole(p.from, teams) ? p.from : null,
  };
}

/** A board read back from the browser's storage; null for anything that isn't one. */
export function readBoard(v: unknown): BoardData | null {
  if (typeof v !== "object" || v === null) return null;
  const b = v as Record<string, unknown>;
  if (!whole(b.teams, MOST_TEAMS) || !whole(b.rounds, MOST_ROUNDS)) return null;
  if (!Array.isArray(b.picks)) return null;
  const teams = b.teams;
  return {
    teams,
    rounds: b.rounds,
    auction: b.auction === true,
    mine: whole(b.mine, teams) ? b.mine : null,
    picks: b.picks.map((p) => keptPick(p, teams)).filter((p) => p !== null),
  };
}
