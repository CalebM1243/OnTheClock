/** The draft as this browser keeps it: written at once after every change, read back after
 * a reload, and saved to or opened from a file. */
import type { TextStore } from "../dashboard/remembered";
import {
  DEFAULT_LINEUP,
  type Draft,
  type Entry,
  MAX_ROUNDS,
  MAX_TEAMS,
  MIN_TEAMS,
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

/** A draft from what was stored or opened; null where it isn't one. Anything damaged in it
 * is left out rather than losing the rest. */
export function draftFrom(value: unknown): Draft | null {
  const found = bag(value);
  const setup = setupFrom(found.setup);
  if (setup === null) return null;
  const picks = Object.entries(bag(found.picks)).flatMap(([n, raw]) => {
    const entry = entryFrom(raw);
    return entry === null ? [] : [[n, entry] as const];
  });
  const owners = Object.entries(bag(found.owners)).filter(
    ([, team]) => Number.isInteger(team) && (team as number) < setup.teams.length,
  ) as [string, number][];
  const clock = bag(found.clock);
  const recess = bag(found.recess);
  return {
    ...(typeof recess.until === "number"
      ? { recess: { until: recess.until, ran: recess.ran === true } }
      : {}),
    setup,
    picks: Object.fromEntries(picks),
    owners: Object.fromEntries(owners),
    skipped: numbers(found.skipped),
    log: numbers(found.log),
    clock: {
      endsAt: typeof clock.endsAt === "number" ? clock.endsAt : null,
      left: typeof clock.left === "number" ? clock.left : null,
    },
  };
}

export function parseDraft(saved: string | null): Draft | null {
  try {
    return draftFrom(JSON.parse(saved ?? "null"));
  } catch {
    return null;
  }
}

export const readDraft = (store: TextStore): Draft | null => parseDraft(store.getItem(HOST_KEY));

export function writeDraft(store: TextStore, draft: Draft | null): boolean {
  try {
    store.setItem(HOST_KEY, JSON.stringify(draft));
    return true;
  } catch {
    return false;
  }
}
