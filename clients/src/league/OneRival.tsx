/**
 * One rival opened on the Rivalries page (issue #2307): the series, and every game the two
 * teams have played. The games are the ones the record on the row was added up from.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { GameOut, MeetingOut, RivalGamesOut, RivalriesOut } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import { ShareRivalry } from "../share/ShareButton";
import { TWO_FROM } from "../site/wide";
import { GameRows } from "./GameRows";
import { TeamTap } from "./TeamTap";
import {
  failure,
  request,
  UNEXPECTED,
  type Failure,
  type LeagueFetch,
  type Platform,
  LOAD_TIMEOUT_MS,
} from "./load";
import { teamLabel, teamLabelFor, type TeamNames } from "./names";
import { recordText, type VersusRow } from "./rivalry";

/** Where the games are asked for. */
export interface RivalSource {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
}

type Loaded = { readonly kind: "ok"; readonly value: RivalGamesOut } | Failure;

function looksLikeGames(body: unknown): body is RivalGamesOut {
  if (typeof body !== "object" || body === null) return false;
  return Array.isArray((body as { games?: unknown }).games);
}

export function loadRivalGames(source: RivalSource, team: number, rival: number): Promise<Loaded> {
  const { fetch, serverUrl, token, platform, leagueId } = source;
  const id = encodeURIComponent(leagueId);
  const path = `/api/v1/${platform}/leagues/${id}/rivalries/${team}/games?with=${rival}`;
  return request<Loaded>(
    fetch,
    serverUrl,
    token,
    path,
    async (answer, sent) => {
      if (answer.status !== 200) return failure(answer.status, sent, "These games weren't found.");
      const body = await answer.json();
      return looksLikeGames(body)
        ? { kind: "ok", value: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    LOAD_TIMEOUT_MS,
  );
}

/** Whether there is room for the games beside the list (a tablet on its side, a laptop). */
export function useWide(): boolean {
  const [wide, setWide] = useState(() => globalThis.matchMedia?.(TWO_FROM).matches ?? false);
  useEffect(() => {
    const query = globalThis.matchMedia?.(TWO_FROM);
    if (query === undefined) return undefined;
    const changed = (): void => setWide(query.matches);
    query.addEventListener?.("change", changed);
    return () => query.removeEventListener?.("change", changed);
  }, []);
  return wide;
}

/** Which rival is open for `team`, and its games where they belong: under the row, or
 * beside the list where there is room. Picking another team closes it. */
export function useOpenRival(props: {
  readonly source: RivalSource;
  readonly data: RivalriesOut;
  readonly storage: TextStore;
  readonly team: number | null;
  readonly rows: readonly VersusRow[];
}): {
  readonly open: number | null;
  readonly choose: (rival: number | null) => void;
  readonly below: JSX.Element | null;
  readonly beside: JSX.Element | null;
} {
  const { team, rows } = props;
  const wide = useWide();
  const [opened, setOpened] = useState<{ readonly team: number; readonly rival: number }>();
  const row = opened?.team === team ? rows.find((r) => r.opponent === opened.rival) : undefined;
  const one =
    row === undefined || team === null ? null : (
      <OneRival
        key={row.opponent}
        source={props.source}
        data={props.data}
        team={team}
        row={row}
        rows={rows}
        storage={props.storage}
        id="otv-one"
      />
    );
  return {
    open: row?.opponent ?? null,
    choose: (rival) => setOpened(rival === null || team === null ? undefined : { team, rival }),
    below: wide ? null : one,
    beside: wide ? one : null,
  };
}

/** What stands out about each meeting, by its place in `games`. Nothing for a single one. */
export function meetingMarks(
  games: readonly MeetingOut[],
  mine: string,
  theirs: string,
): readonly string[] {
  const margin = (game: MeetingOut): number => game.points - game.rivalPoints;
  const most = (score: (game: MeetingOut) => number): MeetingOut | undefined =>
    games.length < 2
      ? undefined
      : games.filter((g) => score(g) > -Infinity).sort((a, b) => score(b) - score(a))[0];
  const won = most((g) => (margin(g) > 0 ? margin(g) : -Infinity));
  const lost = most((g) => (margin(g) < 0 ? -margin(g) : -Infinity));
  const closest = most((g) => -Math.abs(margin(g)));
  return games.map((game) =>
    [game === won && mine, game === lost && theirs, game === closest && "Closest game"]
      .filter((said) => typeof said === "string")
      .join(" · "),
  );
}

export interface OneRivalProps {
  readonly source: RivalSource;
  readonly data: RivalriesOut;
  readonly team: number;
  readonly row: VersusRow;
  readonly rows: readonly VersusRow[];
  readonly storage: TextStore;
  readonly id: string;
}

export function OneRival(props: OneRivalProps): JSX.Element {
  const { source, data, team, row, id } = props;
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadRivalGames(source, team, row.opponent).then((got) => {
      if (live) setLoaded(got);
    });
    return () => {
      live = false;
    };
  }, [source.leagueId, source.platform, team, row.opponent, attempt]);
  const own = (data.myTeam ?? team) === team;
  const name = teamLabel(data.teamNames, row.opponent);
  const mine = own ? "You" : teamLabel(data.teamNames, team);
  return (
    <div class="otv-one" id={id} role="region" aria-label={`${mine} and ${name}`}>
      <Series team={team} mine={mine} row={row} names={data.teamNames} />
      {loaded === null && <p class="otl-team-sub">Reading the games…</p>}
      {loaded !== null && loaded.kind !== "ok" && (
        <div role="alert">
          <p class="otl-team-sub">
            {loaded.kind === "needs-key"
              ? "Sign in again to see these games."
              : "message" in loaded
                ? loaded.message
                : ""}
          </p>
          <button type="button" class="ot-btn" onClick={() => setAttempt((n) => n + 1)}>
            Try again
          </button>
        </div>
      )}
      {loaded?.kind === "ok" && (
        <Meetings
          found={loaded.value}
          team={team}
          rival={row.opponent}
          names={data.teamNames}
          own={data.myTeam ?? team}
          theirs={`${name}'s biggest win`}
          mine={own ? "Your biggest win" : `${mine}'s biggest win`}
        />
      )}
      {row.games >= 2 && (
        <ShareRivalry
          data={data}
          team={team}
          rows={props.rows}
          storage={props.storage}
          against={row.opponent}
          label="Share this rivalry"
        />
      )}
    </div>
  );
}

function Series(props: {
  readonly team: number;
  readonly mine: string;
  readonly row: VersusRow;
  readonly names: TeamNames;
}): JSX.Element {
  const { team, row, names } = props;
  const rival = teamLabel(names, row.opponent);
  return (
    <>
      <p class="otv-series">
        <TeamTap team={team} name={teamLabel(names, team)} size="l" alone />
        <strong>{recordText(row)}</strong>
        <TeamTap team={row.opponent} name={rival} size="l" alone />
      </p>
      <p class="otl-team-sub otv-series-words">
        {props.mine} and {rival}: {row.pointsFor.toFixed(1)} points for,{" "}
        {row.pointsAgainst.toFixed(1)} against
      </p>
    </>
  );
}

function Meetings(props: {
  readonly found: RivalGamesOut;
  readonly team: number;
  readonly rival: number;
  readonly names: TeamNames;
  readonly own: number;
  readonly mine: string;
  readonly theirs: string;
}): JSX.Element {
  const { found, team, rival, names, own } = props;
  const marks = meetingMarks(found.games, props.mine, props.theirs);
  const side = (of: number, points: number) => ({
    team: of,
    name: teamLabelFor(names, of, own),
    points: points.toFixed(1),
  });
  return (
    <>
      <ol class="otl-teams" aria-label="Every game">
        {found.games.map((game, n) => (
          <li key={`${game.season} ${game.week} ${n}`}>
            <span class="otl-game">
              <GameRows
                sides={[side(team, game.points), side(rival, game.rivalPoints)]}
                winner={winnerOf(game, team, rival)}
                mine={own}
              />
              <span class="otl-team-sub">
                {game.season}, week {game.week}
                {marks[n] === "" ? "" : ` · ${marks[n]}`}
              </span>
            </span>
          </li>
        ))}
      </ol>
      <p class="otl-note">
        Regular-season games, from {found.seasons} {found.seasons === 1 ? "season" : "seasons"}{" "}
        read.
      </p>
    </>
  );
}

function winnerOf(game: MeetingOut, team: number, rival: number): GameOut["teamA"] | null {
  if (game.points === game.rivalPoints) return null;
  return game.points > game.rivalPoints ? team : rival;
}
