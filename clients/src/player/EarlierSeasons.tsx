/**
 * What he did in earlier seasons (issue #2076), in the league's scoring, newest first, with
 * this season so far on top. Asked for when the section is opened, so the view's first
 * screen waits for nothing. It describes; it gives no advice.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { EarlierSeason, EarlierSeasons, PlayerSeason } from "../core/api.gen";
import { BAD_ANSWER } from "../core/words";
import { failure, LOAD_TIMEOUT_MS, request, type LeagueFetch, type Platform } from "../league/load";
import { loadSetup } from "../site/league-setup";

// Here, not with the sheet's styles: most views never open this.
const CSS = `
.otv .otv-past { display: table; width: 100%; border-collapse: collapse; font-size: var(--ot-text-sm); font-variant-numeric: tabular-nums; }
.otv-past :is(th, td) { padding: var(--ot-space-2) 0 0 var(--ot-space-1); text-align: right; font-weight: 400; }
.otv .otv-past thead th { letter-spacing: normal; text-transform: none; color: var(--ot-muted); font-size: var(--ot-text-xs); vertical-align: bottom; }
.otv-past tr > :first-child { padding-left: 0; text-align: left; }
.otv-past tbody th small { display: block; color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otv-past tbody tr:first-child > * { border-top: 1px solid var(--ot-line); }
.otv-past td.otv-past-line { padding: 0 0 var(--ot-space-2); text-align: left; color: var(--ot-text-2); font-size: var(--ot-text-xs); }
.otv .otv-past-note { margin-top: var(--ot-space-2); color: var(--ot-muted); font-size: var(--ot-text-xs); }
`;

export interface PastPlace {
  readonly fetch: LeagueFetch;
  readonly serverUrl: string;
  readonly token: string;
  readonly platform: Platform;
  readonly storage: { getItem(key: string): string | null };
  /** `""`: no league; the prep pages' scoring is used. */
  readonly leagueId: string;
}

/** Where his seasons are asked for. */
export function seasonsPath(place: PastPlace, playerId: string): string {
  const id = encodeURIComponent(playerId);
  if (place.leagueId !== "") {
    const league = encodeURIComponent(place.leagueId);
    return `/api/v1/${place.platform}/leagues/${league}/players/${id}/seasons`;
  }
  // Only read: nothing is saved from here.
  const store = { getItem: (key: string) => place.storage.getItem(key), setItem: () => undefined };
  const { scoring, passTd, tePremium } = loadSetup(store);
  return `/api/v1/players/${id}/seasons?scoring=${scoring}&passTd=${passTd}&tePremium=${tePremium}`;
}

type Loaded = EarlierSeasons | { readonly problem: string };

const COULDNT = "Earlier seasons couldn't be read.";

function looksRight(body: unknown): body is EarlierSeasons {
  return (
    typeof body === "object" && body !== null && Array.isArray((body as EarlierSeasons).seasons)
  );
}

export async function loadSeasons(place: PastPlace, playerId: string): Promise<Loaded> {
  const got = await request<Loaded>(
    place.fetch,
    place.serverUrl,
    place.token,
    seasonsPath(place, playerId),
    async (answer, sent) => {
      if (answer.status !== 200) return failure(answer.status, sent, COULDNT);
      const body = await answer.json();
      return looksRight(body) ? body : { problem: BAD_ANSWER };
    },
    LOAD_TIMEOUT_MS,
  );
  if ("kind" in got) return { problem: COULDNT };
  return got;
}

const place = (position: string | null, rank: number): string => `${position ?? "#"}${rank}`;

function Year(props: {
  readonly label: string;
  readonly team: string | null;
  readonly season: PlayerSeason;
  readonly position: string | null;
  readonly line: string | null;
}): JSX.Element {
  const { season } = props;
  return (
    <tbody>
      <tr>
        <th scope="row">
          {props.label}
          {props.team !== null && <small>{props.team}</small>}
        </th>
        <td>{season.games}</td>
        <td>{season.points}</td>
        <td>{season.perGame}</td>
        <td>{place(props.position, season.rank)}</td>
      </tr>
      {props.line !== null && (
        <tr>
          <td class="otv-past-line" colSpan={5}>
            {props.line}
          </td>
        </tr>
      )}
    </tbody>
  );
}

/** What is said under the table, or in place of it. */
export function pastNotes(past: EarlierSeasons): readonly string[] {
  if (past.closed !== null) return [past.closed];
  if (past.firstSeason) return ["His first season."];
  const notes = past.missed.map((year) => `Didn't play in ${year}.`);
  if (past.seasons.some((s: EarlierSeason) => s.withoutBonuses)) notes.push("Without bonuses.");
  if (past.seasons.length === 0 && notes.length === 0) return ["No earlier seasons to show."];
  return notes;
}

function Table(props: {
  readonly past: EarlierSeasons;
  readonly now: PlayerSeason | null;
  readonly team: string | null;
  readonly position: string | null;
}): JSX.Element | null {
  const { past, now, position } = props;
  if (past.seasons.length === 0) return null;
  return (
    <table class="otv-past">
      <thead>
        <tr>
          <th scope="col">Season</th>
          <th scope="col">Games</th>
          <th scope="col">Points</th>
          <th scope="col">Per game</th>
          <th scope="col">Place</th>
        </tr>
      </thead>
      {now !== null && (
        <Year label="So far" team={props.team} season={now} position={position} line={null} />
      )}
      {past.seasons.map((season) => (
        <Year
          key={season.year}
          label={String(season.year)}
          team={season.team}
          season={season}
          position={position}
          line={season.line}
        />
      ))}
    </table>
  );
}

export function Past(props: {
  readonly at: PastPlace;
  readonly playerId: string;
  readonly now: PlayerSeason | null;
  readonly team: string | null;
  readonly position: string | null;
}): JSX.Element {
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadSeasons(props.at, props.playerId).then((got) => {
      if (live) setLoaded(got);
    });
    return () => {
      live = false;
    };
  }, [props.playerId, props.at.leagueId, props.at.platform, attempt]);
  if (loaded === null) return <p role="status">Reading earlier seasons…</p>;
  if ("problem" in loaded) {
    return (
      <p class="otv-note" role="status">
        {loaded.problem}{" "}
        <button type="button" class="ot-btn" onClick={() => setAttempt((n) => n + 1)}>
          Try again
        </button>
      </p>
    );
  }
  return (
    <>
      <style>{CSS}</style>
      <Table past={loaded} now={props.now} team={props.team} position={props.position} />
      {pastNotes(loaded).map((note) => (
        <p key={note} class="otv-past-note">
          {note}
        </p>
      ))}
    </>
  );
}
