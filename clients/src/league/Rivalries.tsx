/**
 * Rivalries: one team's record against every leaguemate over the seasons the server
 * could read, plus the league's closest games and biggest blowouts.
 */
import { Problem } from "../site/Problem";
import { BeforeWeekOne } from "./BeforeWeekOne";
import { Stale } from "./Stale";
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { GameOut, RivalriesOut } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import { teamLabel, teamLabelFor, type TeamNames } from "./names";
import {
  loadRivalries,
  usernameFor,
  type LeagueFetch,
  type LoadedRivalries,
  type Platform,
} from "./load";
import { extremes, overall, recordText, streakText, versus, type VersusRow } from "./rivalry";
import { TeamTap } from "./TeamTap";
import { Loading } from "./Loading";
import { GameRows } from "./GameRows";
import { Figure, toneOf } from "./TeamRow";
import { ShareRivalry } from "../share/ShareButton";
import { NeedsKey } from "./NeedsKey";
import { useMoreLines } from "./more-facts";
import { useOpenRival, type RivalSource } from "./OneRival";
import { rivalLine, seasonsLine } from "./more-lines";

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
    const username = usernameFor(storage, leagueId);
    void loadRivalries(fetch, serverUrl, token, platform, leagueId, undefined, username).then(
      (result) => {
        if (live) setLoaded(result);
      },
    );
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, attempt]);
  useMoreLines(
    leagueId,
    loaded?.kind === "ok"
      ? {
          rivalries: rivalLine(loaded.rivalries),
          history: seasonsLine(loaded.rivalries.seasons),
        }
      : undefined,
  );
  if (loaded === null) return <Loading>Reading your league's games…</Loading>;
  if (loaded.kind === "needs-key") {
    return <NeedsKey wrongKey={loaded.wrongKey} />;
  }
  if (loaded.kind === "stale") {
    return loaded.waiting === true ? (
      <BeforeWeekOne page="rivalries" message={loaded.message} />
    ) : (
      <Stale message={loaded.message} />
    );
  }
  if (loaded.kind !== "ok") {
    return (
      <Problem
        page
        what="the rivalries"
        message={loaded.message}
        onRetry={() => setAttempt((n) => n + 1)}
      />
    );
  }
  return (
    <RivalryView
      data={loaded.rivalries}
      storage={storage}
      source={{ serverUrl, fetch, token, platform, leagueId }}
    />
  );
}

/** The teams picked here, by league: one league's number is no one in another. */
function picks(storage: TextStore): Record<string, unknown> {
  try {
    const saved: unknown = JSON.parse(storage.getItem(TEAM_KEY) ?? "{}");
    return typeof saved === "object" && saved !== null ? (saved as Record<string, unknown>) : {};
  } catch {
    return {};
  }
}

/** The server says which team is the person's when it can; otherwise the one picked here
 * for this league. With neither, nobody is called "you" until a team is picked. */
function useMyTeam(
  data: RivalriesOut,
  storage: TextStore,
  leagueId: string,
): readonly [number | null, (team: number) => void] {
  const [mine, setMine] = useState<number | null>(() => {
    const kept = picks(storage)[leagueId];
    return data.myTeam ?? data.teams.find((id) => id === kept) ?? null;
  });
  const choose = (team: number): void => {
    storage.setItem(TEAM_KEY, JSON.stringify({ ...picks(storage), [leagueId]: team }));
    setMine(team);
  };
  return [mine, choose];
}

function RivalryView(props: {
  readonly data: RivalriesOut;
  readonly storage: TextStore;
  readonly source: RivalSource;
}): JSX.Element {
  const { data, storage, source } = props;
  const [mine, choose] = useMyTeam(data, storage, source.leagueId);
  const rows = mine === null ? [] : versus(data.pairs, mine);
  const rival = useOpenRival({ source, data, storage, team: mine, rows });
  const { nemesis, victim } = extremes(rows);
  const other = otherTeam(data, mine);
  const said = headings(other);
  return (
    <div class="otl-page" data-cols="" data-unpicked={mine === null ? "" : undefined}>
      <section class="ots-card otl-leadcard otl-wide" aria-labelledby="otv-title">
        <div class="otv-top">
          <h2 id="otv-title" data-page-heading>
            {said.record}
          </h2>
          <TeamPick data={data} mine={mine} onChoose={choose} />
        </div>
        {rows.length > 0 && <Overall rows={rows} seasons={data.seasons} />}
        <Highlights nemesis={nemesis} victim={victim} names={data.teamNames} own={other === null} />
        {mine !== null && <ShareRivalry data={data} team={mine} rows={rows} storage={storage} />}
      </section>
      <section
        class={mine === null ? "ots-card otl-wide" : "ots-card"}
        aria-labelledby="otv-all-title"
      >
        <h2 id="otv-all-title">{said.all}</h2>
        {rows.length === 0 ? (
          <p class="otl-team-sub">
            {mine === null
              ? "Pick your team above to see your record against each leaguemate."
              : "No games played yet."}
          </p>
        ) : (
          <VersusList
            rows={rows}
            names={data.teamNames}
            open={rival.open}
            onOpen={rival.choose}
            below={rival.below}
          />
        )}
        <p class="otl-note">
          Regular-season games over {data.seasons} {data.seasons === 1 ? "season" : "seasons"} (
          {data.games} games in the league). A rivalry follows the manager, not the team number.
          {data.leftOut > 0
            ? ` ${data.leftOut} games with managers who have left the league are not counted.`
            : ""}
        </p>
      </section>
      <div class="otl-col">
        {rival.beside !== null && <section class="ots-card">{rival.beside}</section>}
        <GameList
          id="otv-close"
          title="Closest games"
          games={data.closest}
          names={data.teamNames}
          mine={data.myTeam ?? mine}
        />
        <GameList
          id="otv-blow"
          title="Biggest blowouts"
          games={data.blowouts}
          names={data.teamNames}
          mine={data.myTeam ?? mine}
        />
      </div>
    </div>
  );
}

/** The name of the team picked, where the answer says that another one is the person's own:
 * its figures are then never called "yours". Null for their own, or when nobody knows. */
function otherTeam(data: RivalriesOut, picked: number | null): string | null {
  const own = data.myTeam ?? null;
  if (own === null || picked === null || picked === own) return null;
  return teamLabel(data.teamNames, picked);
}

/** The two headings, for the person's own team or by the name of another. */
const headings = (other: string | null): { readonly record: string; readonly all: string } =>
  other === null
    ? { record: "Your record", all: "Everyone you have played" }
    : { record: `${other}'s record`, all: "Everyone they have played" };

function TeamPick(props: {
  readonly data: RivalriesOut;
  readonly mine: number | null;
  readonly onChoose: (team: number) => void;
}): JSX.Element {
  const { data, mine } = props;
  return (
    <label class="otl-pick otv-pickteam">
      <span class="otl-sr">Team</span>
      <select
        value={String(mine ?? "")}
        onChange={(e) => props.onChoose(Number(e.currentTarget.value))}
      >
        {mine === null && (
          <option value="" disabled>
            Pick your team
          </option>
        )}
        {data.teams.map((id) => (
          <option key={id} value={String(id)}>
            {teamLabel(data.teamNames, id)}
          </option>
        ))}
      </select>
    </label>
  );
}

/** Every game together, as the one large figure, with the wins' share of them as a bar. */
function Overall(props: {
  readonly rows: readonly VersusRow[];
  readonly seasons: number;
}): JSX.Element {
  const { rows, seasons } = props;
  const all = overall(rows);
  const games = all.wins + all.losses + all.ties;
  const words = [
    `${games} ${games === 1 ? "game" : "games"}`,
    `${rows.length} ${rows.length === 1 ? "opponent" : "opponents"}`,
    `${seasons} ${seasons === 1 ? "season" : "seasons"}`,
  ];
  return (
    <p class="otv-all">
      <strong>{recordText(all)}</strong>{" "}
      <span class="otv-all-words">
        <span class="otl-meter" data-mine="" aria-hidden="true">
          <span style={{ width: `${((all.wins + all.ties / 2) / games) * 100}%` }} />
        </span>
        {words.join(", ")}
      </span>
    </p>
  );
}

function Highlights(props: {
  readonly nemesis: VersusRow | null;
  readonly victim: VersusRow | null;
  readonly names: TeamNames;
  /** Whether the picked team is the person's own. */
  readonly own: boolean;
}): JSX.Element | null {
  const { nemesis, victim, names, own } = props;
  if (nemesis === null && victim === null) return null;
  return (
    <ul class="otl-halves">
      {nemesis !== null && <Rival kicker="Nemesis" row={nemesis} names={names} own={own} />}
      {victim !== null && <Rival kicker="Favorite victim" row={victim} names={names} own={own} />}
    </ul>
  );
}

function Rival(props: {
  readonly kicker: string;
  readonly row: VersusRow;
  readonly names: TeamNames;
  readonly own: boolean;
}): JSX.Element {
  const { row } = props;
  const name = teamLabel(props.names, row.opponent);
  return (
    <li class="otl-half-team ot-taps">
      <TeamTap team={row.opponent} name={name} size="l" />
      <span class="otl-team-words">
        <span class="otl-kicker">{props.kicker}</span>
        <strong class="otl-team-name">{name}</strong>
      </span>
      <Figure
        tone={toneOf(row.wins - row.losses)}
        under={props.own ? "your record" : "their record"}
      >
        {recordText(row)}
      </Figure>
    </li>
  );
}

function VersusList(props: {
  readonly rows: readonly VersusRow[];
  readonly names: TeamNames;
  /** The rival whose games are open. */
  readonly open: number | null;
  readonly onOpen: (rival: number | null) => void;
  /** The open rival's games, where they stand under the row (a phone). */
  readonly below: JSX.Element | null;
}): JSX.Element {
  return (
    <ul class="otl-teams">
      {props.rows.map((row) => {
        const open = props.open === row.opponent;
        const name = teamLabel(props.names, row.opponent);
        return (
          <li key={row.opponent} class="otv-item">
            <TeamTap team={row.opponent} name={name} alone />
            <button
              type="button"
              class="otv-open"
              aria-expanded={open}
              {...(open ? { "aria-controls": "otv-one" } : {})}
              onClick={() => props.onOpen(open ? null : row.opponent)}
            >
              <span class="otl-team-words">
                <strong class="otl-team-name">{name}</strong>{" "}
                <span class="otl-team-sub">
                  {row.pointsFor.toFixed(1)} points for, {row.pointsAgainst.toFixed(1)} against
                </span>
              </span>{" "}
              <span class="otl-team-right">
                <Figure
                  tone={toneOf(row.wins - row.losses)}
                  under={row.streak === 0 ? "no streak" : `streak ${streakText(row.streak)}`}
                >
                  {recordText(row)}
                </Figure>
              </span>
            </button>
            {open && props.below}
          </li>
        );
      })}
    </ul>
  );
}

/** A game's two teams, the winner first, each with its points. */
export function gameSides(
  game: GameOut,
  names?: TeamNames,
  mine: number | null = null,
): readonly { readonly team: number; readonly name: string; readonly points: string }[] {
  const side = (team: number, points: number) => ({
    team,
    name: teamLabelFor(names, team, mine),
    points: points.toFixed(1),
  });
  const a = side(game.teamA, game.pointsA);
  const b = side(game.teamB, game.pointsB);
  return game.pointsA >= game.pointsB ? [a, b] : [b, a];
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
        <ol class="otl-teams otl-scoreboxes">
          {props.games.map((game, index) => (
            <li
              key={index}
              class="otl-scorebox"
              data-mine={game.teamA === props.mine || game.teamB === props.mine ? "" : undefined}
            >
              <span class="otl-game">
                <GameRows
                  opens
                  sides={gameSides(game, props.names, props.mine)}
                  winner={
                    game.margin === 0 ? null : game.pointsA > game.pointsB ? game.teamA : game.teamB
                  }
                  mine={props.mine}
                />
                <span class="otl-team-sub">
                  {game.season}, week {game.week}: by {game.margin.toFixed(1)} pts
                </span>
              </span>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
