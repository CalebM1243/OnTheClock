/**
 * "Compare two of your players" (issue #1605): your whole roster as faces, and the Lineup
 * tab's own table for the two you tap. The roster is the one both lineups are read with
 * (`loadBoth`), asked for when the fold is first opened.
 */
import type { JSX } from "preact";
import { useRef, useState } from "preact/hooks";

import { Tap } from "../player/Tap";

import type { LineupOut, LineupPlayerOut, MatchupOut } from "../core/api.gen";
import { shortName } from "../core/short-name";
import { Problem } from "../site/Problem";
import { hasBoth } from "./both";
import { loadBoth, type LoadedBoth } from "./both-load";
import { compareTwo } from "./compare";
import { CompareTable } from "./ComparePanel";
import { shownPoints } from "./counted";
import type { LeagueFetch, Platform } from "./load";
import { Loading } from "./Loading";
import { dayAndTime } from "./move-row";
import { NeedsKey } from "./NeedsKey";
import { Pic } from "./pics";

export interface CompareAnyProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly username: string | null;
  readonly lineup: LineupOut;
  readonly now: number;
}

interface Roster {
  readonly starters: readonly LineupPlayerOut[];
  readonly bench: readonly LineupPlayerOut[];
}

/** Your team as it is set. A player the tab's own answer also holds is taken from there,
 * which may be the newer read; one whose kickoff has passed is locked. */
function rosterOf(both: MatchupOut, lineup: LineupOut, now: number): Roster {
  const newer = new Map(
    lineup.best.flatMap((s) => (s.player ? [[s.player.playerId, s.player]] : [])),
  );
  const fresh = (player: LineupPlayerOut): LineupPlayerOut => {
    const read = newer.get(player.playerId) ?? player;
    const started = typeof read.kickoff === "string" && Date.parse(read.kickoff) <= now;
    return started ? { ...read, locked: true } : read;
  };
  return {
    starters: both.seats.flatMap((seat) => (seat.mine === null ? [] : [fresh(seat.mine)])),
    bench: both.mine.bench.map(fresh),
  };
}

function Faces(props: {
  readonly title: string;
  readonly players: readonly LineupPlayerOut[];
  readonly chosen: readonly string[];
  readonly onTap: (id: string) => void;
}): JSX.Element | null {
  if (props.players.length === 0) return null;
  return (
    <>
      <h3>{props.title}</h3>
      <ul class="otl-any-faces">
        {props.players.map((player) => (
          <li key={player.playerId}>
            {/* The tile picks him for the comparison, so only his picture opens him: a
                button laid over it, since one can't stand inside another. */}
            <Tap player={player} alone pic={<span class="ot-tap-over" aria-hidden="true" />} />
            <button
              type="button"
              aria-pressed={props.chosen.includes(player.playerId)}
              onClick={() => props.onTap(player.playerId)}
            >
              <Pic player={player} />
              <span class="otl-any-name">{shortName(player.name, player.position)}</span>{" "}
              <span class="otl-any-pts">
                {player.position !== null && (
                  <span class="op-pos" data-pos={player.position}>
                    {player.position}
                  </span>
                )}{" "}
                {(player.scored ?? shownPoints(player)).toFixed(1)}
                <span class="ot-sr"> points</span>
              </span>
            </button>
          </li>
        ))}
      </ul>
    </>
  );
}

/** The two tapped, newest last: a third takes the place of the first. */
export function tapped(chosen: readonly string[], id: string): readonly string[] {
  return chosen.includes(id) ? chosen.filter((c) => c !== id) : [...chosen, id].slice(-2);
}

const HINTS = ["Tap two players.", "Tap one more."];

function Picker(props: { readonly roster: Roster; readonly lineup: LineupOut }): JSX.Element {
  const [chosen, setChosen] = useState<readonly string[]>([]);
  const table = useRef<HTMLDivElement>(null);
  const all = [...props.roster.starters, ...props.roster.bench];
  const two = chosen.flatMap((id) => all.find((p) => p.playerId === id) ?? []);
  const best = new Set(props.lineup.best.flatMap((s) => (s.player ? [s.player.playerId] : [])));
  const onTap = (id: string): void => {
    const next = tapped(chosen, id);
    setChosen(next);
    // The table stands above the faces: brought back into view from a long bench.
    if (next.length === 2)
      requestAnimationFrame(() => table.current?.scrollIntoView?.({ block: "nearest" }));
  };
  const faces = { chosen, onTap };
  return (
    <>
      <div ref={table} class="otl-any-table" aria-live="polite">
        {two.length === 2 ? (
          <CompareTable of={compareTwo(two, best, { time: dayAndTime })} />
        ) : (
          <p class="otl-note">{HINTS[two.length]}</p>
        )}
      </div>
      <Faces title="Starting" players={props.roster.starters} {...faces} />
      <Faces title="Bench" players={props.roster.bench} {...faces} />
    </>
  );
}

function Fold(props: CompareAnyProps): JSX.Element {
  /** undefined before the fold is first opened, null while the team is read. */
  const [loaded, setLoaded] = useState<LoadedBoth | null | undefined>(undefined);
  const asked = useRef(false);
  const ask = (): void => {
    asked.current = true;
    setLoaded(null);
    const { fetch, serverUrl, token, platform, leagueId, username } = props;
    void loadBoth(fetch, serverUrl, token, platform, leagueId, username).then(setLoaded);
  };
  return (
    <details
      class="otl-any otl-compare-fold"
      onToggle={(e) => {
        if (e.currentTarget.open && !asked.current) ask();
      }}
    >
      <summary>Compare two of your players</summary>
      {loaded !== undefined && <Answer loaded={loaded} of={props} onAgain={ask} />}
    </details>
  );
}

function Answer(props: {
  readonly loaded: LoadedBoth | null;
  readonly of: CompareAnyProps;
  readonly onAgain: () => void;
}): JSX.Element {
  const { loaded } = props;
  if (loaded === null) return <Loading>Reading your players…</Loading>;
  if (loaded.kind === "needs-key") return <NeedsKey wrongKey={loaded.wrongKey} />;
  if (loaded.kind !== "ok")
    return <Problem what="your players" message={loaded.message} onRetry={props.onAgain} />;
  const roster = rosterOf(loaded.both, props.of.lineup, props.of.now);
  return <Picker roster={roster} lineup={props.of.lineup} />;
}

/** Nothing where there are no two lineups to read: a bye, a guillotine league. */
export function CompareAny(props: CompareAnyProps): JSX.Element | null {
  const { lineup } = props;
  return hasBoth(lineup) ? <Fold {...props} /> : null;
}
