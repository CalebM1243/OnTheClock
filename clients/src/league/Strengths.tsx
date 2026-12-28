/** Strength by position, under the power rankings (issue #1984): a team's points a week at
 * each position over the weeks left, its place in the league, and where that lies between
 * the league's lowest and highest. It describes; it advises nothing. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { PowerTeamOut, StrengthsOut, TeamStrengthOut } from "../core/api.gen";
import { ordinal } from "../core/ordinal";
import { Icon } from "../site/Icon";
import { ProblemRow } from "../site/Problem";
import type { LeagueFetch, Platform } from "./load";
import { Loading } from "./Loading";
import { YOU } from "./names";
import { loadStrengths, type LoadedStrengths } from "./strengths-load";

export interface StrengthsFrom {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
}

/** Read with the table, not after it. `loaded` is null while on the way; Yahoo leagues have
 * no such answer. */
export function useStrengths(from: StrengthsFrom): {
  readonly loaded: LoadedStrengths | null;
  readonly again: () => void;
} {
  const { serverUrl, fetch, token, platform, leagueId } = from;
  const [loaded, setLoaded] = useState<LoadedStrengths | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    if (platform === "yahoo") {
      setLoaded({ kind: "none" });
      return undefined;
    }
    void loadStrengths(fetch, serverUrl, token, platform, leagueId).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, attempt]);
  return { loaded, again: () => setAttempt((n) => n + 1) };
}

/** Places apart from which one position is called the strongest and another the weakest. */
const APART = 3;

/** "Strongest at WR (2nd). Weakest at TE (11th).", or that they are about level. */
export function summaryOf(team: TeamStrengthOut): string {
  const byPlace = [...team.positions].sort((a, b) => a.place - b.place);
  const best = byPlace[0];
  const worst = byPlace.at(-1);
  if (best === undefined || worst === undefined || worst.place - best.place < APART) {
    return "About even everywhere.";
  }
  const at = (p: typeof best): string => `${p.position} (${ordinal(p.place)})`;
  return `Strongest at ${at(best)}. Weakest at ${at(worst)}.`;
}

/** The league's lowest, middle and highest points at a position, as shares of the bar. */
export function barOf(
  teams: readonly TeamStrengthOut[],
  position: string,
  points: number,
): { readonly fill: number; readonly middle: number } {
  const all = teams
    .flatMap((t) => t.positions.filter((p) => p.position === position).map((p) => p.points))
    .sort((a, b) => a - b);
  const low = all[0] ?? 0;
  const high = all.at(-1) ?? 0;
  const half = Math.floor(all.length / 2);
  const middle =
    all.length % 2 === 1 ? (all[half] ?? 0) : ((all[half - 1] ?? 0) + (all[half] ?? 0)) / 2;
  const share = (value: number): number => (high > low ? (value - low) / (high - low) : 1);
  return { fill: share(points), middle: share(middle) };
}

const percentOf = (share: number): string => `${(share * 100).toFixed(1)}%`;

function Rows(props: {
  readonly team: TeamStrengthOut;
  readonly teams: readonly TeamStrengthOut[];
}): JSX.Element {
  return (
    <ul class="otl-str-rows">
      {props.team.positions.map((p) => {
        const bar = barOf(props.teams, p.position, p.points);
        return (
          <li key={p.position}>
            <strong>{p.position}</strong> <span class="otl-str-pts">{p.points.toFixed(1)} pts</span>{" "}
            <span class="otl-str-place">
              {ordinal(p.place)} of {props.teams.length}
            </span>
            <span class="otl-str-bar" aria-hidden="true">
              <i style={{ width: percentOf(bar.fill) }} />
              <b style={{ left: percentOf(bar.middle) }} />
            </span>
          </li>
        );
      })}
    </ul>
  );
}

function Found(props: {
  readonly found: StrengthsOut;
  readonly names: readonly PowerTeamOut[];
  readonly mine: number | undefined;
}): JSX.Element | null {
  const { found, mine } = props;
  const [picked, setPicked] = useState<number | null>(null);
  const wanted = picked ?? mine;
  // The table's order, so the picker reads like the page over it.
  const listed = props.names.flatMap((named) => {
    const team = found.teams.find((t) => t.team === named.team);
    return team === undefined ? [] : [{ team, name: named.name }];
  });
  const shown = listed.find((one) => one.team.team === wanted) ?? listed[0];
  if (shown === undefined || shown.team.positions.length === 0) return null;
  return (
    <>
      <label class="otl-str-pick">
        <span>Team</span>
        <select
          value={String(shown.team.team)}
          onChange={(event) => setPicked(Number(event.currentTarget.value))}
        >
          {listed.map(({ team, name }) => (
            <option key={team.team} value={String(team.team)}>
              {team.team === mine ? `${name}${YOU}` : name}
            </option>
          ))}
        </select>
      </label>
      <p class="otl-str-said">{summaryOf(shown.team)}</p>
      <Rows team={shown.team} teams={found.teams} />
      <p class="otl-note">
        Expected points a week, over the weeks left. Each bar runs from the league's lowest to its
        highest, with a mark at the middle.
      </p>
      <a class="otl-str-go" href="#trade">
        Find a trade <Icon name="chevron-right" size={14} />
      </a>
    </>
  );
}

export function StrengthsCard(props: {
  readonly loaded: LoadedStrengths | null;
  readonly names: readonly PowerTeamOut[];
  readonly mine: number | undefined;
  readonly onAgain: () => void;
}): JSX.Element | null {
  const { loaded } = props;
  if (loaded?.kind === "none") return null;
  if (loaded?.kind === "ok" && loaded.strengths.teams.length === 0) return null;
  return (
    <section class="ots-card otl-str" aria-labelledby="otl-str-title">
      <h2 id="otl-str-title">Strength by position</h2>
      {loaded === null && (
        <div class="otl-str-wait">
          <Loading shape="none">Reading each team's strength…</Loading>
        </div>
      )}
      {loaded?.kind === "problem" && (
        <ProblemRow part="Strength by position" message={loaded.message} onRetry={props.onAgain} />
      )}
      {loaded?.kind === "ok" && (
        <Found found={loaded.strengths} names={props.names} mine={props.mine} />
      )}
    </section>
  );
}

export const STRENGTHS_CSS = `
.otl-str-wait { min-height: 340px; }
.otl-str-pick { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2); font-size: var(--ot-text-sm); font-weight: 600; }
.otl-str-pick select { flex: 1 1 12em; min-width: 0; max-width: 24em; }
.ots-card .otl-str-said { margin: var(--ot-space-2) 0 0; font-weight: 650; }
.otl-str-rows { list-style: none; margin: 0; padding: 0; max-width: 640px; }
/* A laptop's card is wide: two positions side by side, not six short lines down its left half. */
@media (min-width: 900px) { .otl-str-rows { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); column-gap: var(--ot-space-6); max-width: none; } .otl-str-rows > li:nth-child(2) { border-top: 0; } }
.otl-str-rows > li { display: flex; flex-wrap: wrap; gap: var(--ot-space-1) var(--ot-space-3); align-items: baseline; padding: var(--ot-space-2) 0; }
.otl-str-rows > li + li { border-top: 1px solid var(--ot-line); }
.otl-str-rows strong { min-width: 3em; }
.otl-str-pts { font-variant-numeric: tabular-nums; }
.otl-str-place { margin-left: auto; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otl-str-bar { position: relative; flex: 0 0 100%; height: 8px; border-radius: var(--ot-radius-sm); background: var(--ot-inset); box-shadow: inset 0 0 0 1px var(--ot-line); }
.otl-str-bar > i { position: absolute; inset: 0 auto 0 0; min-width: 4px; border-radius: var(--ot-radius-sm); background: var(--ot-meter); }
.otl-str-bar > b { position: absolute; top: -3px; bottom: -3px; width: 2px; margin-left: -1px; background: var(--ot-text); }
.otl-str-go { display: inline-flex; align-items: center; align-self: flex-start; gap: var(--ot-space-1); min-height: var(--ot-control); font-size: var(--ot-text-sm); font-weight: 600; text-decoration: none; }
@media (forced-colors: active) { .otl-str-bar { border: 1px solid CanvasText; } .otl-str-bar > :is(i, b) { forced-color-adjust: none; } }
`;
