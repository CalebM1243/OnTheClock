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
 *
 * The server never moves a player it has placed, so with both a WR/RB and a WR/TE slot it
 * can call a slot open that moving one player would fill. The sheet and the words beside
 * it (`openNow`) move him. The server's own count stays as it is: the advice rests on it.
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
  /** "My team: 5 of 15", or "My team: 17 (2 too many)". */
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

/** The same lineup with a benched player started wherever moving players already placed
 * makes room for him. Only crossing slots (WR/RB beside WR/TE) can gain from it: when one
 * slot takes all that the other does, whoever could move is already as narrow as he fits. */
function rearranged(filled: Filled, slots: Readonly<Record<string, number>>): Filled {
  const bySlot = new Map([...filled.bySlot].map(([slot, taken]) => [slot, [...taken]]));
  const order = Object.keys(slots)
    .filter((slot) => slot !== BENCH && (slots[slot] ?? 0) > 0)
    .sort(bySpecificity);
  const fits = (entry: RosterEntry): string[] => {
    const position = entry.player.position;
    return position === null
      ? []
      : order.filter((slot) => ELIGIBLE[slot]?.includes(position) === true);
  };
  /** Seats him by moving as few players as can be: the nearest free slot, looked for
   * breadth first, then everybody on the way there moves one slot along. */
  const seat = (entry: RosterEntry): boolean => {
    // For each slot reached: the player who would come in, and the slot he leaves.
    const reached = new Map<string, { readonly comes: RosterEntry; readonly from: string | null }>(
      fits(entry).map((slot) => [slot, { comes: entry, from: null }]),
    );
    for (const slot of reached.keys()) {
      const taken = bySlot.get(slot) ?? [];
      if (taken.length < (slots[slot] ?? 0)) {
        for (let at: string | null = slot; at !== null;) {
          const step = reached.get(at);
          if (step === undefined) break;
          bySlot.set(at, [...(bySlot.get(at) ?? []), step.comes]);
          at = step.from;
          if (at !== null) {
            bySlot.set(
              at,
              (bySlot.get(at) ?? []).filter((one) => one !== step.comes),
            );
          }
        }
        return true;
      }
      for (const comes of taken) {
        for (const next of fits(comes)) {
          if (!reached.has(next)) reached.set(next, { comes, from: slot });
        }
      }
    }
    return false;
  };
  const rest = [...filled.bench, ...filled.overflow].filter((entry) => !seat(entry));
  const spots = slots[BENCH] ?? 0;
  return { bySlot, bench: rest.slice(0, spots), overflow: rest.slice(spots) };
}

/** For the sheet only: a quarterback who came late starts at superflex in place of whoever
 * else took that spot first. Pick order is the server's rule for what is open, not where a
 * manager would play him; the same spots stay filled. In an auction the one who cost most. */
function quarterbacksUp(filled: Filled, entries: readonly RosterEntry[]): Filled {
  const flex = [...(filled.bySlot.get("SUPER_FLEX") ?? [])];
  const rest = [...filled.bench, ...filled.overflow];
  const cost = (entry: RosterEntry): number => entry.auctionAmount ?? 0;
  const isQb = (entry: RosterEntry): boolean => entry.player.position === "QB";
  const waiting = rest.filter(isQb);
  const dearest = (): RosterEntry | undefined =>
    waiting.sort((a, b) => cost(b) - cost(a) || entries.indexOf(a) - entries.indexOf(b))[0];
  const swap = (at: number, comes: RosterEntry): void => {
    const held = flex[at] as RosterEntry;
    flex[at] = comes;
    rest[rest.indexOf(comes)] = held;
    waiting.splice(waiting.indexOf(comes), 1, ...(isQb(held) ? [held] : []));
  };
  // Spots someone else holds are filled first.
  for (const [at, held] of flex.entries()) {
    const comes = dearest();
    if (comes !== undefined && !isQb(held)) swap(at, comes);
  }
  // Then a dearer quarterback takes the cheapest one's spot, for as long as there is one.
  // (Each spot's cost only rises, so this ends.)
  for (;;) {
    const comes = dearest();
    const costs = flex.map(cost);
    const at = costs.indexOf(Math.min(...costs));
    if (comes === undefined || at < 0 || cost(comes) <= cost(flex[at] as RosterEntry)) break;
    swap(at, comes);
  }
  const order = rest.sort((a, b) => entries.indexOf(a) - entries.indexOf(b));
  const bench = order.slice(0, filled.bench.length);
  const bySlot = new Map(filled.bySlot).set("SUPER_FLEX", flex);
  return { bySlot, bench, overflow: order.slice(bench.length) };
}

/** The lineup to show, or null when the server counts other slots open than it leaves. */
function lineupOf(
  entries: readonly RosterEntry[],
  slots: Readonly<Record<string, number>>,
  server: TeamState["openSlots"] | null,
): Filled | null {
  const asServer = fill(entries, slots);
  const best = rearranged(asServer, slots);
  if (server === null || sameOpen(openAfter(slots, asServer), server)) return best;
  return sameOpen(openAfter(slots, best), server) ? best : null;
}

/** The slots of a team still open, bench included, as its sheet shows them: what every
 * sentence about an open spot goes by, so that the page says one thing. */
export function openNow(snapshot: DraftSnapshot, team: TeamState): TeamState["openSlots"] {
  const slots = snapshot.context.roster.slots as Readonly<Record<string, number>>;
  const lineup = lineupOf(team.entries, slots, team.openSlots);
  return lineup === null ? team.openSlots : Object.fromEntries(openAfter(slots, lineup));
}

/** How many players a team drafts: its roster, or fewer when an auction has fewer rounds
 * (the rest come from waivers). */
export function teamSize(context: DraftContext): number {
  const slots = Object.values(context.roster.slots as Readonly<Record<string, number>>);
  const spots = slots.reduce((sum, n) => sum + n, 0);
  const { draftType, rounds } = context.settings;
  return draftType === "auction" ? Math.min(spots, rounds) : spots;
}

/** The positions an ESPN limit can name, one and many. */
const LIMITED: Readonly<Record<string, readonly [string, string]>> = {
  QB: ["quarterback", "quarterbacks"],
  RB: ["running back", "running backs"],
  WR: ["wide receiver", "wide receivers"],
  TE: ["tight end", "tight ends"],
  K: ["kicker", "kickers"],
  DEF: ["team defense", "team defenses"],
  LB: ["linebacker", "linebackers"],
};

/** What to say beside a player of each position where the team already has as many as the
 * league allows, kept players included. It says "may": whether ESPN refuses the pick is
 * unverified, and the advice pays the limits no attention. */
export function limitNotes(
  context: DraftContext,
  team: TeamState | undefined,
): Readonly<Record<string, string>> {
  const notes: Record<string, string> = {};
  for (const [position, limit] of Object.entries(context.positionLimits ?? {})) {
    const has = team?.entries.filter((entry) => entry.player.position === position).length ?? 0;
    const words = LIMITED[position];
    if (words === undefined || limit === undefined || has < limit) continue;
    notes[position] =
      `Your league allows ${limit} ${words[limit === 1 ? 0 : 1]}, and you have ${has}. ` +
      "ESPN may refuse this pick.";
  }
  return notes;
}

/** "My team: 5 of 15"; traded picks can leave a team with more players than spots. */
function summaryOf(players: number, size: number): string {
  return players > size
    ? `My team: ${players} (${players - size} too many)`
    : `My team: ${players} of ${size}`;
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
  const summary = summaryOf(entries.length, teamSize(snapshot.context));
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
  const lineup = lineupOf(entries, slots, team?.openSlots ?? null);
  if (lineup === null) return byPosition(summary, entries, row);
  const filled = quarterbacksUp(lineup, entries);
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
