/**
 * Rivalries: one team's record against every leaguemate over the seasons the server
 * could read, plus the league's closest games and biggest blowouts.
 */
import { Stale } from "./Stale";
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { GameOut, RivalriesOut } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import { teamLabel, teamLabelFor, type TeamNames } from "./names";
import { loadRivalries, type LeagueFetch, type LoadedRivalries, type Platform } from "./load";
import { extremes, recordText, streakText, versus, type VersusRow } from "./rivalry";
import { Loading } from "./Loading";
import { NeedsKey } from "./NeedsKey";

export interface RivalriesProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly storage: TextStore;
}

const TEAM_KEY = "ontheclock.league.rivalry-team.v1";

export function Rivalries(props: RivalriesProps): JSX.Element {
  const { serverUrl, fetch, token, platform, leagueId, storage } = props;
  const [loaded, setLoaded] = useState<LoadedRivalries | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadRivalries(fetch, serverUrl, token, platform, leagueId).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, attempt]);
  if (loaded === null) return <Loading>Reading your league's games…</Loading>;
  if (loaded.kind === "needs-key") {
    return <NeedsKey wrongKey={loaded.wrongKey} />;
  }
  if (loaded.kind === "stale") return <Stale message={loaded.message} />;
  if (loaded.kind !== "ok") {
    return (
      <div class="ots-status">
        <p class="otd-problem" role="alert">
          {loaded.message}
        </p>
        <button type="button" onClick={() => setAttempt((n) => n + 1)}>
          Try again
        </button>
      </div>
    );
  }
  return <RivalryView data={loaded.rivalries} storage={storage} />;
}

function savedTeam(storage: TextStore, teams: readonly number[]): number | null {
  const kept = Number(storage.getItem(TEAM_KEY));
  return teams.includes(kept) ? kept : null;
}

function RivalryView(props: {
  readonly data: RivalriesOut;
  readonly storage: TextStore;
}): JSX.Element {
  const { data, storage } = props;
  // ESPN's page says which team is the person's; otherwise the one picked here last.
  const [team, setTeam] = useState<number | null>(
    () => data.myTeam ?? savedTeam(storage, data.teams),
  );
  const mine = team ?? data.teams[0] ?? null;
  const rows = mine === null ? [] : versus(data.pairs, mine);
  const { nemesis, victim } = extremes(rows);
  const choose = (value: number): void => {
    storage.setItem(TEAM_KEY, String(value));
    setTeam(value);
  };
  return (
    <>
      <section class="ots-card" aria-labelledby="otv-title">
        <h2 id="otv-title" data-page-heading>
          Your record against each leaguemate
        </h2>
        <label class="otl-pick">
          Your team
          <select
            value={String(mine ?? "")}
            onChange={(e) => choose(Number(e.currentTarget.value))}
          >
            {data.teams.map((id) => (
              <option key={id} value={String(id)}>
                {teamLabel(data.teamNames, id)}
              </option>
            ))}
          </select>
        </label>
        <Highlights nemesis={nemesis} victim={victim} names={data.teamNames} />
        {rows.length === 0 ? (
          <p>No games played yet.</p>
        ) : (
          <VersusTable rows={rows} names={data.teamNames} />
        )}
        <p class="otl-note">
          Regular-season games over {data.seasons} {data.seasons === 1 ? "season" : "seasons"} (
          {data.games} games in the league). A rivalry follows the manager, not the team number.
          {data.leftOut > 0
            ? ` ${data.leftOut} games with managers who have left the league are not counted.`
            : ""}
        </p>
      </section>
      <GameList
        id="otv-close"
        title="Closest games"
        games={data.closest}
        names={data.teamNames}
        mine={mine}
      />
      <GameList
        id="otv-blow"
        title="Biggest blowouts"
        games={data.blowouts}
        names={data.teamNames}
        mine={mine}
      />
    </>
  );
}

function Highlights(props: {
  readonly nemesis: VersusRow | null;
  readonly victim: VersusRow | null;
  readonly names: TeamNames;
}): JSX.Element | null {
  const { nemesis, victim, names } = props;
  if (nemesis === null && victim === null) return null;
  return (
    <ul class="otv-highlights">
      {nemesis !== null && (
        <li>
          <strong>Nemesis:</strong> {teamLabel(names, nemesis.opponent)} ({recordText(nemesis)})
        </li>
      )}
      {victim !== null && (
        <li>
          <strong>Favorite victim:</strong> {teamLabel(names, victim.opponent)} (
          {recordText(victim)})
        </li>
      )}
    </ul>
  );
}

function VersusTable(props: {
  readonly rows: readonly VersusRow[];
  readonly names: TeamNames;
}): JSX.Element {
  return (
    <table class="otl-table otv-table">
      <thead>
        <tr>
          <th scope="col">Opponent</th>
          <th scope="col">Record</th>
          <th scope="col">Streak</th>
          <th scope="col">Points for</th>
          <th scope="col">Points against</th>
        </tr>
      </thead>
      <tbody>
        {props.rows.map((row) => (
          <tr key={row.opponent}>
            <td>{teamLabel(props.names, row.opponent)}</td>
            <td class="num">{recordText(row)}</td>
            <td class="num">{streakText(row.streak)}</td>
            <td class="num">{row.pointsFor.toFixed(1)}</td>
            <td class="num">{row.pointsAgainst.toFixed(1)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** "Team 3 120.5, Little Lambs 98.0": the winner first. */
export function gameText(game: GameOut, names?: TeamNames, mine: number | null = null): string {
  const first = `${teamLabelFor(names, game.teamA, mine)} ${game.pointsA.toFixed(1)}`;
  const second = `${teamLabelFor(names, game.teamB, mine)} ${game.pointsB.toFixed(1)}`;
  return game.pointsA >= game.pointsB ? `${first}, ${second}` : `${second}, ${first}`;
}

function GameList(props: {
  readonly id: string;
  readonly title: string;
  readonly games: readonly GameOut[];
  readonly names: TeamNames;
  readonly mine: number | null;
}): JSX.Element {
  return (
    <section class="ots-card" aria-labelledby={props.id}>
      <h2 id={props.id}>{props.title}</h2>
      {props.games.length === 0 ? (
        <p>None yet.</p>
      ) : (
        <ol class="otl-moves">
          {props.games.map((game, index) => (
            <li key={index} class="otl-move">
              <strong>{gameText(game, props.names, props.mine)}</strong>
              <span class="otl-gain">{game.margin.toFixed(1)} pts</span>
              <span class="otl-why">
                {game.season}, week {game.week}
              </span>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
