/**
 * The "Pick the winners" card on Playoff odds (issue #2071): tap a winner for the games
 * left and see the table change. Choosing asks the server nothing: the records so far are
 * the ones the Standings page reads, fetched once when the card appears.
 */
import type { JSX } from "preact";
import { useEffect, useMemo, useState } from "preact/hooks";

import type { LuckTeamOut, PlayoffOdds, TransactionCard } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import { Icon } from "../site/Icon";
import { TeamDisc } from "../site/TeamDisc";
import { record } from "./whatif-standings";
import { loadTransactions, type LeagueFetch, type Platform } from "./load";
import { teamLabel, teamLabelFor } from "./names";
import {
  allWeeksKnown,
  CHECKED_GAMES,
  finalTable,
  keyOf,
  likelier,
  loadPicks,
  movedPlaces,
  pairings,
  type Certain,
  type Pairing,
  type Picks,
  savePicks,
  verdict,
  whateverHappens,
} from "./pick-winners";
import { TeamTap } from "./TeamTap";

export interface PickSource {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly username: string;
}

export const OWN_ORDER = "Your league orders its table in its own way.";
export const MEDIAN_WHY =
  "Your league also plays the weekly median. Those results can't be chosen here, so nothing is certain.";

/** Whether the card belongs on this page: a regular season under way, some games listed. */
export function canPick(odds: PlayoffOdds): boolean {
  return (
    odds.inSeason &&
    !odds.bracket &&
    odds.bestBall !== true &&
    odds.weeks.length > 0 &&
    pairings(odds).length > 0
  );
}

/** The season's card, once; `null` while it loads and where it can't be read. */
function useCard(source: PickSource, wanted: boolean): TransactionCard | null {
  const { serverUrl, fetch, token, platform, leagueId, username } = source;
  const [card, setCard] = useState<TransactionCard | null>(null);
  useEffect(() => {
    let live = true;
    setCard(null);
    if (!wanted) return;
    const user = platform === "sleeper" && username !== "" ? username : undefined;
    void loadTransactions(fetch, serverUrl, token, platform, leagueId, user).then((result) => {
      if (live && result.kind === "ok") setCard(result.card);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, username, wanted]);
  return card;
}

export function PickWinners(props: {
  readonly odds: PlayoffOdds;
  readonly team: number | null;
  readonly source: PickSource;
  readonly storage: TextStore;
}): JSX.Element | null {
  const { odds, team, source, storage } = props;
  const wanted = canPick(odds);
  const card = useCard(source, wanted);
  const luck = card?.luck;
  // Records of any other weeks than the odds' would count a game twice or leave one out.
  if (!wanted || !luck || Math.max(...luck.weeks) !== odds.weeks.at(-1)) return null;
  return (
    <Card
      odds={odds}
      team={team}
      now={luck.teams}
      season={card?.season ?? 0}
      league={`${source.platform}:${source.leagueId}`}
      storage={storage}
    />
  );
}

function usePicks(
  storage: TextStore,
  league: string,
  season: number,
  games: readonly Pairing[],
): [Picks, (next: Picks) => void] {
  const [picks, setPicks] = useState<Picks>(() => loadPicks(storage, league, season, games));
  return [
    picks,
    (next) => {
      savePicks(storage, league, season, next);
      setPicks(next);
    },
  ];
}

function Card(props: {
  readonly odds: PlayoffOdds;
  readonly team: number | null;
  readonly now: readonly LuckTeamOut[];
  readonly season: number;
  readonly league: string;
  readonly storage: TextStore;
}): JSX.Element {
  const { odds, team, now } = props;
  const games = useMemo(() => pairings(odds), [odds]);
  const [picks, setPicks] = usePicks(props.storage, props.league, props.season, games);
  const places = odds.playoffTeams;
  const median = odds.medianGame;
  const own = odds.ownOrder === true;
  const table = finalTable(now, games, picks);
  const open = games.filter((game) => picks[keyOf(game)] === undefined).length;
  // With nothing left open, the table itself says it: these results, not "whatever happens".
  const sure = !median && !own && open > 0 && allWeeksKnown(odds);
  const certain = useMemo(
    () => (sure ? whateverHappens(now, games, picks, places) : null),
    [sure, now, games, picks, places],
  );
  const toggle = (game: Pairing, winner: number): void => {
    const key = keyOf(game);
    const rest = Object.fromEntries(Object.entries(picks).filter(([k]) => k !== key));
    setPicks(picks[key] === winner ? rest : { ...rest, [key]: winner });
  };
  const fill = (): void =>
    setPicks(Object.fromEntries(games.map((game) => [keyOf(game), likelier(game)])));
  return (
    <section class="ots-card otl-picks" aria-labelledby="otl-picks-title">
      <h2 id="otl-picks-title">Pick the winners</h2>
      <p class="otl-picks-say" role="status">
        {sentence(odds, table, team)}
      </p>
      <Games odds={odds} games={games} picks={picks} onPick={toggle} />
      <p class="otl-picks-acts">
        <button type="button" onClick={fill}>
          Fill in the likelier winners
        </button>
        <button type="button" onClick={() => setPicks({})} disabled={open === games.length}>
          Clear
        </button>
      </p>
      <Table
        odds={odds}
        table={table}
        moved={movedPlaces(now, table)}
        team={team}
        certain={certain}
      />
      <Notes odds={odds} median={median} open={open} />
    </section>
  );
}

/** One sentence for the team the page is about. */
export function sentence(
  odds: PlayoffOdds,
  table: readonly LuckTeamOut[],
  team: number | null,
): string {
  if (odds.ownOrder === true) return OWN_ORDER;
  if (team === null) return "Pick your team below to see where it ends up.";
  const found = verdict(table, team, odds.playoffTeams);
  if (found === null) return "";
  const who = team === odds.mine ? "" : `${teamLabel(odds.teamNames, team)}: `;
  if (found.kind === "in") return `${who}In with these results.`;
  if (found.kind === "out") return `${who}Out with these results.`;
  const teams = found.others === 1 ? "team" : "teams";
  return `${who}Level on wins with ${found.others} ${teams}. Points scored decide it.`;
}

function Games(props: {
  readonly odds: PlayoffOdds;
  readonly games: readonly Pairing[];
  readonly picks: Picks;
  readonly onPick: (game: Pairing, winner: number) => void;
}): JSX.Element {
  const { odds, games, picks, onPick } = props;
  const weeks = [...new Set(games.map((game) => game.week))];
  const [chosen, setWeek] = useState<number | null>(null);
  const week = chosen !== null && weeks.includes(chosen) ? chosen : (weeks[0] as number);
  const name = (team: number): string => teamLabelFor(odds.teamNames, team, odds.mine);
  return (
    <>
      <div class="otl-platforms otl-picks-weeks" role="group" aria-label="Week to pick">
        {weeks.map((w) => (
          <button key={w} type="button" aria-pressed={w === week} onClick={() => setWeek(w)}>
            Week {w}
          </button>
        ))}
      </div>
      <ul class="otl-picks-games">
        {games
          .filter((game) => game.week === week)
          .map((game) => (
            <li key={keyOf(game)}>
              <div role="group" aria-label={`Who wins: ${name(game.a)} or ${name(game.b)}`}>
                {[game.a, game.b].map((team) => (
                  <button
                    key={team}
                    type="button"
                    aria-pressed={picks[keyOf(game)] === team}
                    onClick={() => onPick(game, team)}
                  >
                    <span class="otl-picks-side">
                      {picks[keyOf(game)] === team && <Icon name="check" />}
                      <TeamDisc team={team} name={name(team)} mine={team === odds.mine} size="s" />
                      <span>{name(team)}</span>
                    </span>
                  </button>
                ))}
              </div>
            </li>
          ))}
      </ul>
    </>
  );
}

function Table(props: {
  readonly odds: PlayoffOdds;
  readonly table: readonly LuckTeamOut[];
  readonly moved: ReadonlyMap<number, number>;
  readonly team: number | null;
  readonly certain: Certain | null;
}): JSX.Element {
  const { odds, table, moved, team, certain } = props;
  const own = odds.ownOrder === true;
  return (
    <ol class="otl-picks-table" aria-label="The table with these results">
      {table.map((row, at) => (
        <li
          key={row.team}
          data-cut={!own && at === odds.playoffTeams - 1 && at < table.length - 1 ? "" : undefined}
          data-mine={row.team === team ? "" : undefined}
        >
          <span class="otl-place">{at + 1}</span>
          <TeamTap
            team={row.team}
            name={teamLabelFor(odds.teamNames, row.team, odds.mine)}
            mine={row.team === odds.mine}
            size="s"
            alone
          />
          <span class="otl-team-words">
            <strong class="otl-team-name">
              {teamLabelFor(odds.teamNames, row.team, odds.mine)}
            </strong>
            {certain?.in.has(row.team) && <span class="otl-team-sub">In whatever happens</span>}
            {certain?.out.has(row.team) && <span class="otl-team-sub">Out whatever happens</span>}
          </span>
          <Move places={moved.get(row.team) ?? 0} />
          <span class="otl-fig-num">{record(row)}</span>
        </li>
      ))}
    </ol>
  );
}

function Move(props: { readonly places: number }): JSX.Element {
  const { places } = props;
  if (places === 0) return <span class="otl-picks-move" />;
  const way = places > 0 ? "up" : "down";
  return (
    <span class="otl-picks-move" data-way={way}>
      <span aria-hidden="true">{places > 0 ? "\u25b2" : "\u25bc"}</span> {way} {Math.abs(places)}
    </span>
  );
}

function Notes(props: {
  readonly odds: PlayoffOdds;
  readonly median: boolean;
  readonly open: number;
}): JSX.Element {
  const { odds, median, open } = props;
  const cut = odds.playoffTeams < odds.teams.length;
  return (
    <>
      {median && <p class="otl-note">{MEDIAN_WHY}</p>}
      {!median && odds.ownOrder !== true && open > CHECKED_GAMES && (
        <p class="otl-note">
          With {CHECKED_GAMES} games or fewer left to choose, the list also says who is in or out
          whatever happens.
        </p>
      )}
      <p class="otl-note">
        {cut && odds.ownOrder !== true
          ? `The line is under the last of the ${odds.playoffTeams} playoff places. `
          : ""}
        Level teams are listed by points scored so far.
      </p>
    </>
  );
}
