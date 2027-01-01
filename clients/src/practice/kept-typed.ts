/** Kept players typed in for a league's practice (#2111): what is typed stays in this
 * browser, for that league. */
import { useEffect, useState } from "preact/hooks";

import type { FoundPlayer } from "../core/api.gen";
import { ask } from "../core/ask";
import { browserStore } from "../site/browser-store";
import { takeMine } from "../site/keepers-mine";
import { checkServerUrl } from "../core/server-url";
import type { Client, PracticeSettings } from "./load";

/** One thing typed over the league's own list. `team` null: the league lists him, and this
 * practice leaves him in the draft. */
export interface TypedKept {
  readonly player: string;
  readonly name: string;
  readonly position: string | null;
  readonly team: string | null;
  /** null: he costs no pick. */
  readonly round: number | null;
  /** Filled in from the Keepers page, not typed. */
  readonly fromKeepers?: boolean;
}

export const KEPT_KEY = "ontheclock.practice.kept.v1";
/** A search wants this many letters. */
export const MIN_LETTERS = 2;
const SHOWN = 6;
const WAIT_MS = 15_000;

function isTyped(value: unknown): value is TypedKept {
  const one = value as Partial<TypedKept> | null;
  return (
    typeof one?.player === "string" &&
    typeof one.name === "string" &&
    (one.team === null || typeof one.team === "string") &&
    (one.round === null || typeof one.round === "number")
  );
}

/** Every league's typed list, as far as it reads. */
function saved(): Record<string, unknown> {
  try {
    const all = JSON.parse(browserStore()?.getItem(KEPT_KEY) ?? "{}") as unknown;
    return typeof all === "object" && all !== null ? (all as Record<string, unknown>) : {};
  } catch {
    return {};
  }
}

function typedFor(league: string): readonly TypedKept[] {
  const list = saved()[league];
  return Array.isArray(list) ? list.filter(isTyped) : [];
}

function keep(league: string, list: readonly TypedKept[]): void {
  const others = Object.entries(saved()).filter(([key]) => key !== league);
  const all = Object.fromEntries(list.length === 0 ? others : [...others, [league, list]]);
  try {
    browserStore()?.setItem(KEPT_KEY, JSON.stringify(all));
  } catch {
    // A full or closed store: the list lasts as long as the page.
  }
}

/** The typed list of `league` (null: no league), and a way to change it. */
export function useTypedKept(
  league: string | null,
): readonly [readonly TypedKept[], (list: readonly TypedKept[]) => void] {
  const [held, setHeld] = useState(() => ({
    league,
    list: league === null ? [] : typedFor(league),
  }));
  useEffect(() => {
    setHeld({ league, list: league === null ? [] : typedFor(league) });
  }, [league]);
  const change = (list: readonly TypedKept[]): void => {
    if (league === null) return;
    keep(league, list);
    setHeld({ league, list });
  };
  // Never another league's list, even for the one draw before this one is read.
  return [held.league === league ? held.list : [], change];
}

/** What a setup knows of the league, as far as filling in your own keepers goes. */
export interface FillLeague {
  readonly keeperLeague: boolean;
  readonly mine: string | null;
  readonly kept: readonly { readonly teamId: string }[];
}

/** Fills your own kept players in from the Keepers page, once for each new advice there.
 * Not where the league itself already lists yours: its word goes. */
export function useFromKeepers(
  league: string | null,
  info: FillLeague,
  change: (list: readonly TypedKept[]) => void,
): void {
  const { keeperLeague, mine, kept } = info;
  const listed = kept.some((k) => k.teamId === mine);
  useEffect(() => {
    if (league === null || !keeperLeague || mine === null || listed) return;
    const advised = takeMine(league);
    if (advised === null) return;
    const names = new Set(advised.map((p) => p.player));
    // Read from the store: the list in hand may still be another league's.
    const rest = typedFor(league).filter((t) => t.fromKeepers !== true && !names.has(t.player));
    change([...rest, ...advised.map((p) => ({ ...p, team: mine, fromKeepers: true }))]);
  }, [league, keeperLeague, mine, listed]);
}

/** The start's body with what the setup says of kept players. */
export function withKept(
  body: PracticeSettings,
  without: boolean,
  listed: number,
  typed: readonly TypedKept[],
): PracticeSettings {
  if (!(body.sleeperLeague || body.espnLeague)) return body;
  // Entering a real draft by hand, there is no practising without them.
  if (without && listed > 0 && body.mode !== "byHand") return { ...body, withoutKept: true };
  if (typed.length === 0) return body;
  return { ...body, kept: typed.map(({ player, team, round }) => ({ player, team, round })) };
}

/** Players with `query` in their name; null when they can't be asked for. */
export async function searchPlayers(
  api: Client,
  query: string,
): Promise<readonly FoundPlayer[] | null> {
  if (!checkServerUrl(api.baseUrl).ok) return null;
  // No answer at all (the site down, or nothing there) is not a list either.
  const value: unknown = await ask(
    api.fetch,
    api.baseUrl,
    api.token,
    `/api/v1/keepers/players?q=${encodeURIComponent(query)}`,
    { method: "GET" },
    api.timeoutMs ?? WAIT_MS,
    async (answer): Promise<unknown> => (answer.status === 200 ? answer.json() : null),
  );
  return Array.isArray(value) ? (value as FoundPlayer[]).slice(0, SHOWN) : null;
}
