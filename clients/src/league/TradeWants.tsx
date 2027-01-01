/** What the person narrows the trade ideas to (issue #2316): a position they want back, and
 * players no idea may give away. Both only narrow the search; the checks are the same. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { StrengthsOut, TradeLeagueOut, TradePlayerOut } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import type { LeagueFetch, Platform } from "./load";
import { More } from "./More";
import { loadStrengths } from "./strengths-load";

export const WANTED = ["QB", "RB", "WR", "TE"] as const;
export type Wanted = (typeof WANTED)[number];

const A_PLAYER: Record<Wanted, string> = {
  QB: "a quarterback",
  RB: "a running back",
  WR: "a wide receiver",
  TE: "a tight end",
};

/** What is asked of the ideas: a position (or any), and the players to keep. */
export interface Narrowed {
  readonly wants: Wanted | null;
  readonly keep: readonly string[];
}

/** How many players may be kept. */
export const KEPT_MOST = 5;

export const KEEP_KEY = "ontheclock.league.keep.v1";
const LEAGUES = 20;

function all(storage: TextStore | undefined): Record<string, unknown> {
  try {
    const kept: unknown = JSON.parse(storage?.getItem(KEEP_KEY) ?? "{}");
    return typeof kept === "object" && kept !== null ? (kept as Record<string, unknown>) : {};
  } catch {
    return {};
  }
}

/** The players this device keeps out of a league's ideas. `league`: "sleeper:123". */
export function keptIn(storage: TextStore | undefined, league: string): readonly string[] {
  const ids = all(storage)[league];
  if (!Array.isArray(ids)) return [];
  return ids.filter((id): id is string => typeof id === "string").slice(0, KEPT_MOST);
}

export function rememberKept(
  storage: TextStore | undefined,
  league: string,
  ids: readonly string[],
): void {
  const rest = Object.entries(all(storage)).filter(([id]) => id !== league);
  const next = ids.length === 0 ? rest : [...rest, [league, ids] as const].slice(-LEAGUES);
  try {
    storage?.setItem(KEEP_KEY, JSON.stringify(Object.fromEntries(next)));
  } catch {
    // Nowhere to keep it: the choice holds while the page is open.
  }
}

/** A position asked for from elsewhere on the page ("Teams"); a new object asks again. */
export type Asked = { readonly wants: Wanted | null } | null;

/** The position and kept players for the ideas of one team. A kept player who has left the
 * team is dropped; a named player wins over a position, so naming one clears it. */
export function useNarrowed(from: {
  readonly storage?: TextStore | undefined;
  readonly league: string;
  readonly players: readonly TradePlayerOut[];
  readonly named: boolean;
  readonly asks?: Asked | undefined;
}) {
  const { storage, league, players, named, asks } = from;
  const [wants, setWants] = useState<Wanted | null>(asks?.wants ?? null);
  useEffect(() => {
    if (asks) setWants(asks.wants);
  }, [asks]);
  const [kept, setKept] = useState(() => keptIn(storage, league));
  useEffect(() => {
    if (named) setWants(null);
  }, [named]);
  const mine = kept.filter((id) => players.some((p) => p.playerId === id));
  const setKeep = (ids: readonly string[]): void => {
    setKept(ids);
    rememberKept(storage, league, ids);
  };
  return {
    wants: named ? null : wants,
    keep: mine,
    setWants,
    setKeep,
    /** The way back from nothing found: the position first, then the kept players. */
    clear: (): void => {
      if (wants === null) setKeep([]);
      else setWants(null);
    },
  };
}

/** The positions this league starts and the person's weakest of them (marked "thin", never
 * chosen for them). Until the strengths are read, or where there are none: the positions of
 * the league's players, with no mark. */
export function positionsOf(
  league: TradeLeagueOut,
  strengths: StrengthsOut | null,
  teamId: string,
): { readonly offered: readonly Wanted[]; readonly thin: Wanted | null } {
  const team = strengths?.teams.find((t) => String(t.team) === teamId);
  if (strengths === null || team === undefined) {
    const have = new Set(league.teams.flatMap((t) => t.players.map((p) => p.position)));
    return { offered: WANTED.filter((w) => have.has(w)), thin: null };
  }
  const offered = WANTED.filter((w) => team.positions.some((p) => p.position === w));
  const worst = team.positions
    .filter((p) => (offered as readonly string[]).includes(p.position))
    .sort((a, b) => b.place - a.place)[0];
  // Thin only in the lower half of the league.
  const thin =
    worst !== undefined && worst.place * 2 > strengths.teams.length + 1
      ? (worst.position as Wanted)
      : null;
  return { offered, thin };
}

export function useThin(from: {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
}): StrengthsOut | null {
  const { serverUrl, fetch, token, platform, leagueId } = from;
  const [found, setFound] = useState<StrengthsOut | null>(null);
  useEffect(() => {
    let live = true;
    setFound(null);
    if (platform === "yahoo") return undefined;
    void loadStrengths(fetch, serverUrl, token, platform, leagueId).then((read) => {
      if (live && read.kind === "ok") setFound(read.strengths);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId]);
  return found;
}

export function PositionRow(props: {
  readonly offered: readonly Wanted[];
  readonly thin: Wanted | null;
  readonly wants: Wanted | null;
  readonly onPick: (wants: Wanted | null) => void;
}): JSX.Element {
  return (
    <div class="ot-seg otl-wants" role="group" aria-label="Position you want back">
      {[null, ...props.offered].map((position) => (
        <button
          key={position ?? "all"}
          type="button"
          aria-pressed={props.wants === position}
          onClick={() => props.onPick(position)}
        >
          {position ?? "Best overall"}
          {position !== null && position === props.thin && (
            <small class="otl-team-sub"> thin</small>
          )}
        </button>
      ))}
    </div>
  );
}

/** "Keep these": up to five players no idea may give away. The ideas are looked up again
 * only once the person says so, not at every tick. */
export function KeepThese(props: {
  readonly players: readonly TradePlayerOut[];
  readonly kept: readonly string[];
  readonly onKeep: (ids: readonly string[]) => void;
}): JSX.Element {
  const { kept, players } = props;
  const [ticked, setTicked] = useState<readonly string[]>(kept);
  const applied = kept.join(",");
  useEffect(() => {
    setTicked(applied === "" ? [] : applied.split(","));
  }, [applied]);
  const changed = ticked.length !== kept.length || ticked.some((id) => !kept.includes(id));
  const count = kept.length === 0 ? "" : ` (${kept.length})`;
  return (
    <More label={`Keep these${count}`}>
      <p class="otl-team-sub">No idea will give away a player you tick. Up to {KEPT_MOST}.</p>
      <ul class="otl-spare">
        {/* Kickers and defenses are never traded, so there is nothing to keep them from. */}
        {players
          .filter((p) => (WANTED as readonly (string | null)[]).includes(p.position))
          .map((p) => {
            const on = ticked.includes(p.playerId);
            return (
              <li key={p.playerId}>
                <label>
                  <input
                    type="checkbox"
                    checked={on}
                    disabled={!on && ticked.length >= KEPT_MOST}
                    onChange={() =>
                      setTicked(
                        on ? ticked.filter((id) => id !== p.playerId) : [...ticked, p.playerId],
                      )
                    }
                  />{" "}
                  {p.name} <span class="otl-team-sub">{p.position}</span>
                </label>
              </li>
            );
          })}
      </ul>
      <button type="button" class="ot-btn" disabled={!changed} onClick={() => props.onKeep(ticked)}>
        Look again with these
      </button>
    </More>
  );
}

/** Said when the narrowed search finds nothing, with the way back. */
export function NoneNarrowed(props: {
  readonly asked: Narrowed;
  readonly onClear: () => void;
}): JSX.Element {
  const { wants } = props.asked;
  return (
    <>
      <p>
        {wants === null
          ? "No trade that leaves you the players you keep passes our checks."
          : `No trade for ${A_PLAYER[wants]} passes our checks.`}
      </p>
      <button type="button" class="ot-btn" onClick={props.onClear}>
        {wants === null ? "Look without keeping anyone" : "Back to best overall"}
      </button>
    </>
  );
}
