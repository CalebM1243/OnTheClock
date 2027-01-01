/**
 * The players the Keepers page advised keeping, per league, for the practice setup to fill in
 * as the person's own (#2111). They stay in this browser.
 */
import { browserStore } from "./browser-store";

export const MINE_KEY = "ontheclock.keepers.mine.v1";
/** A practice draft takes this many kept players a team. */
const MOST = 6;

export interface KeeperPick {
  readonly player: string;
  readonly name: string;
  readonly position: string | null;
  readonly round: number;
}

interface Entry {
  readonly players: readonly KeeperPick[];
  /** Filled into a practice setup already: what the person did there since stands. */
  readonly used: boolean;
}

function isPick(value: unknown): value is KeeperPick {
  const one = value as Partial<KeeperPick> | null;
  return (
    typeof one?.player === "string" && typeof one.name === "string" && typeof one.round === "number"
  );
}

function all(): Record<string, Partial<Entry> | undefined> {
  try {
    const read = JSON.parse(browserStore()?.getItem(MINE_KEY) ?? "{}") as unknown;
    return typeof read === "object" && read !== null ? (read as Record<string, Entry>) : {};
  } catch {
    return {};
  }
}

function write(league: string, entry: Entry): void {
  try {
    browserStore()?.setItem(MINE_KEY, JSON.stringify({ ...all(), [league]: entry }));
  } catch {
    // A full or closed store: the practice setup is filled in by hand.
  }
}

/** Keeps the advice for `league` ("sleeper:123", "espn:45"); none of them, keeps none. The
 * same advice again changes nothing. */
export function saveMine(league: string, players: readonly KeeperPick[]): void {
  const next = players.slice(0, MOST);
  if (JSON.stringify(all()[league]?.players) === JSON.stringify(next)) return;
  write(league, { players: next, used: false });
}

/** The advice kept for `league`, filled in or not. */
export function mineFor(league: string): readonly KeeperPick[] {
  const players = all()[league]?.players;
  return Array.isArray(players) ? players.filter(isPick) : [];
}

/** The advice not yet filled in, which now counts as filled in; else null. */
export function takeMine(league: string): readonly KeeperPick[] | null {
  const entry = all()[league];
  if (entry === undefined || entry.used === true || !Array.isArray(entry.players)) return null;
  const players = entry.players.filter(isPick);
  write(league, { players, used: true });
  return players;
}
