/** What a draft TV holds up between picks: the round just finished, and every team's first
 * picks once the last one is in. Only what the whole room may see. */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import { PlayerPic } from "../ui/PlayerPic";

export const SUMMARY_MS = 12_000;

export interface TvPick {
  readonly no: number;
  readonly team: string;
  readonly id: string;
  readonly name: string;
  readonly position: string | null;
  readonly club: string | null;
}

export interface Recap {
  readonly round: number;
  /** In pick order. */
  readonly picks: readonly TvPick[];
  /** The teams picking next, soonest first. */
  readonly next: readonly string[];
  /** "First tight end: Al End, Aces". */
  readonly firsts?: readonly string[];
}

export interface TeamStart {
  readonly name: string;
  readonly picks: readonly TvPick[];
}

const PLURAL: Readonly<Record<string, string>> = {
  QB: "quarterbacks",
  RB: "running backs",
  WR: "receivers",
  TE: "tight ends",
  K: "kickers",
  DEF: "defenses",
};

/** How many of each position, most first. */
export function positionCounts(picks: readonly TvPick[]): readonly (readonly [string, number])[] {
  const counts = new Map<string, number>();
  for (const { position } of picks) {
    if (position !== null) counts.set(position, (counts.get(position) ?? 0) + 1);
  }
  return [...counts].sort((a, b) => b[1] - a[1]);
}

/** The longest run of one position, "5 receivers in a row"; null under three. */
export function longestRun(picks: readonly TvPick[]): string | null {
  let best: readonly [string, number] = ["", 0];
  let run: readonly [string, number] = ["", 0];
  for (const { position } of picks) {
    run = [position ?? "", position !== null && position === run[0] ? run[1] + 1 : 1];
    if (run[0] !== "" && run[1] > best[1]) best = run;
  }
  return best[1] < 3 ? null : `${best[1]} ${PLURAL[best[0]] ?? best[0]} in a row`;
}

/**
 * True while what `key` names should be on screen: after it first appears, once the pick
 * card has gone, for a few seconds. A key already there when the screen opens is not shown,
 * and one replaced by another pick is dropped. `undefined`: nothing has been read yet.
 */
export function useAfterCard(key: string | null | undefined, cardUp: boolean): boolean {
  const seen = useRef<{ key: string | null } | null>(null);
  const [pending, setPending] = useState<string | null>(null);
  useEffect(() => {
    if (key === undefined) return;
    if (seen.current !== null && seen.current.key !== key) setPending(key);
    seen.current = { key };
  }, [key]);
  useEffect(() => {
    if (pending === null || cardUp) return undefined;
    const timer = setTimeout(() => setPending(null), SUMMARY_MS);
    return () => clearTimeout(timer);
  }, [pending, cardUp]);
  return pending !== null && pending === key && !cardUp;
}

function Face({ pick }: { readonly pick: TvPick }): JSX.Element {
  const { id, name, position, club } = pick;
  return (
    <li>
      <PlayerPic player={{ playerId: id, name, position, team: club }} source="sleeper" size="l" />
      <b>{name}</b>
      <span>{pick.team}</span>
    </li>
  );
}

export function RoundSummary({ recap }: { readonly recap: Recap }): JSX.Element {
  const run = longestRun(recap.picks);
  return (
    <section class="tvr" aria-label={`Round ${recap.round} is done`}>
      <h2>Round {recap.round} is done</h2>
      <p class="tvr-counts">
        {positionCounts(recap.picks)
          .map(([position, count]) => `${count} ${position}`)
          .join(" · ")}
      </p>
      {run === null ? null : <p>{run}</p>}
      {(recap.firsts ?? []).map((line) => (
        <p key={line}>{line}</p>
      ))}
      <ul class="tvr-strip">
        {recap.picks.map((pick) => (
          <Face key={pick.no} pick={pick} />
        ))}
      </ul>
      {recap.next.length === 0 ? null : <p>Next: {recap.next.join(", ")}</p>}
    </section>
  );
}

export function Closing({ teams }: { readonly teams: readonly TeamStart[] }): JSX.Element {
  return (
    <section class="tvr" aria-label="The draft is over">
      <h2>That's the draft</h2>
      <ul class="tvr-teams">
        {teams.map((team, at) => (
          <li key={at}>
            <b>{team.name}</b>
            {team.picks.map((pick) => (
              <span key={pick.no}>{pick.name}</span>
            ))}
          </li>
        ))}
      </ul>
    </section>
  );
}

export const TV_ROUND_CSS = `
.tvr { position: absolute; inset: var(--ot-space-4); z-index: 2; display: flex; flex-direction: column; align-items: center; justify-content: safe center; gap: var(--ot-space-3); overflow: hidden; padding: var(--ot-space-4); border: 2px solid var(--ot-accent-mark); border-radius: var(--ot-radius-lg); background: var(--ot-surface); text-align: center; font-size: var(--ot-text-xl); }
.tvr h2 { margin: 0; font-family: var(--ot-font-head); font-size: var(--ot-text-giant); line-height: 1.05; }
.tvr p { margin: 0; }
.tvr-counts { font-weight: 700; }
.tvr ul { list-style: none; margin: 0; padding: 0; }
.tvr-strip { display: flex; flex-wrap: wrap; justify-content: center; gap: var(--ot-space-3) var(--ot-space-4); }
.tvr-strip li { display: flex; flex-direction: column; align-items: center; width: 11rem; min-width: 0; overflow-wrap: anywhere; line-height: 1.15; }
.tvr-strip .op-pic { --d: 72px; margin-bottom: var(--ot-space-1); }
.tvr-strip span:last-child { color: var(--ot-muted); }
.tvr-teams { display: grid; grid-template-columns: repeat(auto-fit, minmax(14rem, 1fr)); gap: var(--ot-space-3); width: 100%; }
.tvr-teams li { display: flex; flex-direction: column; min-width: 0; overflow-wrap: anywhere; line-height: 1.2; }
.tvr-teams b { font-family: var(--ot-font-head); color: var(--ot-accent-mark); }
@media (max-height: 800px) { .tvr { gap: var(--ot-space-2); } .tvr-strip .op-pic { --d: 48px; } .tvr-strip { gap: var(--ot-space-2) var(--ot-space-3); } .tvr-strip li { width: 10rem; } }
`;
