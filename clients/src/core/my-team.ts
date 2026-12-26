/**
 * The team the person has drafted, laid out in the league's slots for the "My team"
 * sheet: each starting slot with the player in it (or "open"), then the bench.
 *
 * The slots are filled the way the server fills them to say what is still open
 * (`backend/src/ontheclock/engine/lineup.py`): players in pick order, each into the
 * narrowest open starting slot that takes his position, else the bench. Doing it again
 * here gives each slot a player, which the server's counts do not. If the open slots
 * that come out differ from the server's `openSlots`, the sheet lists the players by
 * position instead, so it never shows a lineup the server disagrees with.
 */
import type { DraftContext, DraftSnapshot, Position, RosterEntry, TeamState } from "./api.gen";
import { pickLabel, slotName } from "./format";
import { rookieDraft } from "./rookie";

export interface SheetRow {
  /** The slot ("QB", "FLEX", "WR/RB", "bench") or, listed by position, the position. */
  readonly slot: string;
  /** The player in it; null for an open slot. */
  readonly name: string | null;
  readonly position: Position | null;
  /** "1.03", "keeper", "$25"; null for an open slot or when the draft gave none. */
  readonly pick: string | null;
  /** For his picture: the platform's key ("sleeper:4046") and his NFL team. */
  readonly playerId: string | null;
  readonly nflTeam: string | null;
}

export interface TeamSheet {
  /** "My team: 5 of 15". */
  readonly summary: string;
  /** The starting slots in the league's order (laid out by slot), or every player by
   * position (the fallback). */
  readonly rows: readonly SheetRow[];
  /** Bench players (none in the fallback, where the rows hold everyone). */
  readonly bench: readonly SheetRow[];
  /** Bench spots still open. */
  readonly benchOpen: number;
  /** True when the rows are the players by position because the slots did not match. */
  readonly byPosition: boolean;
}

const OF = (...positions: Position[]): readonly Position[] => positions;

/** Which positions a slot takes (domain/enums.py, `RosterSlot.eligible`). */
const ELIGIBLE: Readonly<Record<string, readonly Position[]>> = {
  QB: OF("QB"),
  RB: OF("RB"),
  WR: OF("WR"),
  TE: OF("TE"),
  K: OF("K"),
  DEF: OF("DEF"),
  FLEX: OF("RB", "WR", "TE"),
  WRRB_FLEX: OF("RB", "WR"),
  REC_FLEX: OF("WR", "TE"),
  SUPER_FLEX: OF("QB", "RB", "WR", "TE"),
  DL: OF("DL"),
  LB: OF("LB"),
  DB: OF("DB"),
  IDP_FLEX: OF("DL", "LB", "DB"),
};

const BENCH = "BN";

/** The picks a manager holds in this draft, made or not, traded ones counted. */
function picksHeld(context: DraftContext, managerId: string): number {
  const { rounds, teams } = context.settings;
  const columns = Object.values(context.slotToManagerId);
  if (columns.length < teams) return rounds;
  let held = 0;
  for (let round = 1; round <= rounds; round += 1) {
    for (const original of columns) {
      const traded = context.tradedPicks.find(
        (pick) => pick.round === round && pick.originalManagerId === original,
      );
      if ((traded?.ownerManagerId ?? original) === managerId) held += 1;
    }
  }
  return held;
}

const POSITION_ORDER: readonly string[] = ["QB", "RB", "WR", "TE", "K", "DEF", "DL", "LB", "DB"];

/** The narrowest slot first; the name breaks ties, as the server's order does. */
function bySpecificity(a: string, b: string): number {
  const [x, y] = [ELIGIBLE[a]?.length ?? 99, ELIGIBLE[b]?.length ?? 99];
  if (x !== y) return x - y;
  return a < b ? -1 : a > b ? 1 : 0;
}

function pickText(entry: RosterEntry, teams: number, auction: boolean): string | null {
  if (entry.isKeeper) return "keeper";
  if (auction && entry.auctionAmount !== null) return `$${entry.auctionAmount}`;
  return entry.pickNo === null ? null : pickLabel(entry.pickNo, teams);
}

interface Filled {
  /** The players each slot took, in pick order. */
  readonly bySlot: Map<string, RosterEntry[]>;
  /** Players the bench took, and those that fit nowhere. */
  readonly bench: RosterEntry[];
  readonly overflow: RosterEntry[];
}

/** The server's fill: each player, in order, into the narrowest open starting slot
 * that takes his position, else the bench, else nowhere. */
function fill(entries: readonly RosterEntry[], slots: Readonly<Record<string, number>>): Filled {
  const room = new Map<string, number>();
  for (const [slot, n] of Object.entries(slots)) if (n > 0) room.set(slot, n);
  const order = [...room.keys()].filter((slot) => slot !== BENCH).sort(bySpecificity);
  const out: Filled = { bySlot: new Map(), bench: [], overflow: [] };
  for (const entry of entries) {
    const position = entry.player.position;
    const slot =
      position === null
        ? undefined
        : order.find((s) => (room.get(s) ?? 0) > 0 && ELIGIBLE[s]?.includes(position) === true);
    if (slot !== undefined) {
      room.set(slot, (room.get(slot) ?? 0) - 1);
      out.bySlot.set(slot, [...(out.bySlot.get(slot) ?? []), entry]);
    } else if ((room.get(BENCH) ?? 0) > 0) {
      room.set(BENCH, (room.get(BENCH) ?? 0) - 1);
      out.bench.push(entry);
    } else {
      out.overflow.push(entry);
    }
  }
  return out;
}

/** The open slots as the server counts them, from the places left in `slots`. */
function openAfter(slots: Readonly<Record<string, number>>, filled: Filled): Map<string, number> {
  const open = new Map<string, number>();
  for (const [slot, n] of Object.entries(slots)) {
    const used = slot === BENCH ? filled.bench.length : (filled.bySlot.get(slot)?.length ?? 0);
    if (n - used > 0) open.set(slot, n - used);
  }
  return open;
}

function sameOpen(mine: ReadonlyMap<string, number>, server: TeamState["openSlots"]): boolean {
  const theirs = Object.entries(server).filter(([, n]) => n !== undefined && n > 0);
  if (theirs.length !== mine.size) return false;
  return theirs.every(([slot, n]) => mine.get(slot) === n);
}

/** The sheet for one team. */
export function teamSheet(snapshot: DraftSnapshot, team: TeamState | undefined): TeamSheet {
  const entries = team?.entries ?? [];
  // The league's roster, in its order, with the bench as "BN".
  const slots = snapshot.context.roster.slots as Readonly<Record<string, number>>;
  const teams = snapshot.context.settings.teams;
  const auction = snapshot.context.settings.draftType === "auction";
  const size = Object.values(slots).reduce((sum, n) => sum + n, 0);
  const summary = `My team: ${entries.length} of ${size}`;
  const row = (slot: string, entry: RosterEntry | null): SheetRow => ({
    slot,
    name: entry?.player.name ?? null,
    position: entry?.player.position ?? null,
    pick: entry === null ? null : pickText(entry, teams, auction),
    playerId: entry?.player.playerKey ?? null,
    nflTeam: entry?.player.nflTeam ?? null,
  });
  if (team !== undefined && rookieDraft(snapshot.context)) {
    const rows = entries.map((entry) => row(entry.player.position ?? "?", entry));
    return rookieSheet(rows, picksHeld(snapshot.context, team.managerId));
  }
  const filled = fill(entries, slots);
  const matches = team === undefined || sameOpen(openAfter(slots, filled), team.openSlots);
  if (!matches) return byPosition(summary, entries, row);
  const rows: SheetRow[] = [];
  for (const [slot, n] of Object.entries(slots)) {
    if (slot === BENCH || n <= 0) continue;
    const taken = filled.bySlot.get(slot) ?? [];
    for (let i = 0; i < n; i += 1) rows.push(row(slotName(slot), taken[i] ?? null));
  }
  const bench = [...filled.bench, ...filled.overflow].map((entry) => row(slotName(BENCH), entry));
  const benchOpen = Math.max((slots[BENCH] ?? 0) - filled.bench.length, 0);
  return { summary, rows, bench, benchOpen, byPosition: false };
}

/** A rookie draft's sheet: the picks made, out of the picks held. */
function rookieSheet(rows: readonly SheetRow[], held: number): TeamSheet {
  const all = Math.max(held, rows.length);
  const summary =
    all === 0 ? "You have no picks in this draft" : `Your picks: ${rows.length} of ${all}`;
  return { summary, rows, bench: [], benchOpen: 0, byPosition: true };
}

/** Everyone on the team, by position, in pick order within each. */
function byPosition(
  summary: string,
  entries: readonly RosterEntry[],
  row: (slot: string, entry: RosterEntry | null) => SheetRow,
): TeamSheet {
  const rank = (entry: RosterEntry): number => {
    const at = POSITION_ORDER.indexOf(entry.player.position ?? "");
    return at < 0 ? POSITION_ORDER.length : at;
  };
  const sorted = [...entries].sort((a, b) => rank(a) - rank(b));
  const rows = sorted.map((entry) => row(entry.player.position ?? "?", entry));
  return { summary, rows, bench: [], benchOpen: 0, byPosition: true };
}

/** The narrowest open starting slot that would take this position, or null: the same
 * open slots the "My team" bar's "Need …" counts. */
export function openStarterFor(
  openSlots: Readonly<Record<string, number | undefined>>,
  position: Position,
): string | null {
  const open = Object.keys(openSlots).filter(
    (slot) => (openSlots[slot] ?? 0) > 0 && (ELIGIBLE[slot]?.includes(position) ?? false),
  );
  return open.sort(bySpecificity)[0] ?? null;
}
