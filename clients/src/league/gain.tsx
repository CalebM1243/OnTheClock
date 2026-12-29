/**
 * What a player has just scored. While games are on the page reads the scores again every
 * half minute (live-pace.ts); when a player's points differ from the read before, his row
 * says by how much ("+6.0") for a few seconds, so a touchdown is seen and not found by
 * comparing numbers from memory.
 *
 * Only between two answers of the same week that both arrived while the page was open: the
 * last visit's answer, shown while the new one is on its way, is hours old, and what was
 * scored since then is not news of this moment.
 */
import { createContext } from "preact";
import type { ComponentChildren, JSX } from "preact";
import { useContext, useEffect, useRef, useState } from "preact/hooks";

/** How long a row says what was just scored. */
export const GAIN_SHOWN_MS = 8_000;

/** As much of a player as a gain needs. */
export interface Scored {
  readonly playerId: string;
  readonly scored?: number | undefined;
}

type Gains = ReadonlyMap<string, number>;

const NONE: Gains = new Map();

/** The points as the rows show them: one decimal. */
const shown = (points: number): number => Math.round(points * 10) / 10;

/** By how much each player's points on screen changed from `before` to `after`. A player
 * with no points before (his game hadn't begun) has no gain: his first score is not a jump. */
export function gainsBetween(
  before: readonly (Scored | null)[],
  after: readonly (Scored | null)[],
): Gains {
  const was = new Map<string, number>();
  for (const player of before) {
    if (player !== null && typeof player.scored === "number")
      was.set(player.playerId, player.scored);
  }
  const gains = new Map<string, number>();
  for (const player of after) {
    if (player === null || typeof player.scored !== "number") continue;
    const old = was.get(player.playerId);
    if (old === undefined) continue;
    const by = shown(shown(player.scored) - shown(old));
    if (by !== 0) gains.set(player.playerId, by);
  }
  return gains;
}

/** Everyone with a row in a lineup answer: the best lineup's seats and the set one's. */
export function lineupPlayers(lineup: {
  readonly best: readonly { readonly player: Scored | null }[];
  readonly setSeats?: readonly { readonly player: Scored | null }[];
}): readonly (Scored | null)[] {
  return [...lineup.best, ...(lineup.setSeats ?? [])].map(({ player }) => player);
}

const GainContext = createContext<Gains>(NONE);

interface Seen {
  readonly week: number;
  readonly players: readonly (Scored | null)[];
}

/** Around the rows of one answer. `answer` is the answer itself (a new object for each read),
 * `players` everyone in it with a row, `current` false while it is the last visit's. */
export function GainsOf(props: {
  readonly answer: object;
  readonly week: number;
  readonly players: readonly (Scored | null)[];
  readonly current: boolean;
  /** Tests only: how long a gain stays. */
  readonly shownMs?: number;
  readonly children: ComponentChildren;
}): JSX.Element {
  const { answer, week, players, current } = props;
  const [gains, setGains] = useState<Gains>(NONE);
  const seen = useRef<Seen | null>(null);
  const latest = useRef({ week, players, current });
  latest.current = { week, players, current };
  useEffect(() => {
    const now = latest.current;
    const before = seen.current;
    seen.current = now.current ? { week: now.week, players: now.players } : null;
    if (before === null || !now.current || before.week !== now.week) return;
    const found = gainsBetween(before.players, now.players);
    if (found.size > 0) setGains(found);
  }, [answer]);
  useEffect(() => {
    if (gains.size === 0) return undefined;
    const timer = setTimeout(() => setGains(NONE), props.shownMs ?? GAIN_SHOWN_MS);
    return () => clearTimeout(timer);
  }, [gains, props.shownMs]);
  return <GainContext.Provider value={gains}>{props.children}</GainContext.Provider>;
}

/** {@link GainsOf} for a lineup answer, or for none yet. */
export function LineupGains(props: {
  readonly lineup: (Parameters<typeof lineupPlayers>[0] & { readonly week: number }) | null;
  readonly current: boolean;
  readonly children: ComponentChildren;
}): JSX.Element {
  const { lineup } = props;
  return (
    <GainsOf
      answer={lineup ?? NONE}
      week={lineup?.week ?? 0}
      players={lineup === null ? [] : lineupPlayers(lineup)}
      current={props.current}
    >
      {props.children}
    </GainsOf>
  );
}

/** What he has just scored, or `null`: nothing new, or no {@link GainsOf} around the row. */
export function useGain(playerId: string | undefined): number | null {
  const gains = useContext(GainContext);
  return playerId === undefined ? null : (gains.get(playerId) ?? null);
}

/** "+6.0", or "−2.0" for points taken back (an interception, a corrected play). */
export const gainWords = (by: number): string => `${by > 0 ? "+" : "−"}${Math.abs(by).toFixed(1)}`;

/** The words for it, in the place of the small line under his points. Seen, not heard: a
 * screen reader hears the new points themselves. */
export function Gain(props: { readonly by: number; readonly class?: string }): JSX.Element {
  return (
    <span
      class={`otl-gain${props.class === undefined ? "" : ` ${props.class}`}`}
      data-up={props.by > 0}
      aria-hidden="true"
    >
      {gainWords(props.by)}
    </span>
  );
}
