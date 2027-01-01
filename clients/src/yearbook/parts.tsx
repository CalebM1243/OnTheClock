/** The book's parts. Each says nothing (`null`) when there is nothing to put in it. */
import type { JSX } from "preact";

import type {
  AwardsOut,
  BuiltOut,
  PlayoffOdds,
  PrizesOut,
  SeasonDraftPick,
  SeasonDraftReport,
  TransactionCard,
} from "../core/api.gen";
import { ordinal } from "../core/ordinal";
import { AWARD_KINDS, weeksSaid } from "../league/award-words";
import { Bracket } from "../league/Bracket";
import { standingsOrder } from "../league/live-standings";
import { teamLabel, teamLabelFor } from "../league/names";
import { labelOf, money } from "../league/prizes-words";
import { resultBoard } from "../league/result-board";
import { Grid } from "../league/ResultBoard";
import { seasonGames, type SeasonGame } from "../league/season-games";
import { places, type Season } from "../league/week-by-week";
import { Tap, withNames } from "../player/Tap";
import type { Ended } from "../season/end";
import { TeamDisc } from "../site/TeamDisc";
import { againstEach, bestPickups, bestTrades, namesOf, tally, type Trade } from "./facts";

export function Team(props: { card: TransactionCard; team: number }): JSX.Element {
  const { card, team } = props;
  return (
    <span class="oty-team">
      <TeamDisc team={team} name={teamLabel(card.teamNames, team)} size="s" />
      <span>{teamLabelFor(card.teamNames, team, card.mine ?? null)}</span>
    </span>
  );
}

/** How the last game ended: "151.20 to 140.00 over Night Owls". */
export function finalWords(odds: PlayoffOdds | null | undefined): string | null {
  const final = odds?.bracket?.rounds.at(-1);
  const game = final?.games.length === 1 ? final.games[0] : undefined;
  if (game === undefined || game.winner === null || game.b === null) return null;
  const [won, lost] = game.a.team === game.winner ? [game.a, game.b] : [game.b, game.a];
  if (won.points === null || lost.points === null || lost.team === null) return null;
  const loser = teamLabel(odds?.teamNames, lost.team);
  return `Won the final ${won.points.toFixed(2)} to ${lost.points.toFixed(2)} over ${loser}.`;
}

export function Cover(props: {
  readonly league: string;
  readonly card: TransactionCard;
  readonly ended: Ended | null;
  readonly odds: PlayoffOdds | null | undefined;
}): JSX.Element {
  const { league, card, ended, odds } = props;
  const champion = ended?.kind === "over" ? ended.finish?.champion : undefined;
  const year = card.season === undefined ? "" : `${card.season} `;
  const final = finalWords(odds);
  return (
    <div class="oty-cover">
      <h2>{league}</h2>
      <p>
        {ended === null ? `The book so far, after week ${card.weeksGraded}` : `The ${year}season`}
      </p>
      {champion !== undefined && (
        <>
          <TeamDisc team={champion.team} name={champion.name} size="l" />
          <p>
            <strong>Champion: {champion.name}</strong>
          </p>
          {final !== null && <p>{final}</p>}
        </>
      )}
    </div>
  );
}

export function Standings(props: {
  card: TransactionCard;
  odds: PlayoffOdds | null | undefined;
}): JSX.Element | null {
  const { card, odds } = props;
  if (card.luck === null) return null;
  return (
    <>
      <table class="oty-table oty-stack">
        <thead>
          <tr>
            <th scope="col">Team</th>
            <th scope="col">Record</th>
            <th scope="col">Points</th>
          </tr>
        </thead>
        <tbody>
          {standingsOrder(card.luck.teams).map((t) => (
            <tr key={t.team}>
              <th scope="row">
                <Team card={card} team={t.team} />
              </th>
              <td>{tally(t)}</td>
              <td>{t.pointsFor.toFixed(1)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {odds?.bracket && <Bracket odds={odds} whole />}
    </>
  );
}

function spark(line: readonly number[], teams: number): string {
  const step = line.length > 1 ? 116 / (line.length - 1) : 0;
  const drop = teams > 1 ? 24 / (teams - 1) : 0;
  return line.map((place, i) => `${2 + i * step},${2 + (place - 1) * drop}`).join(" ");
}

export function SeasonLine({ card, made }: { card: TransactionCard; made: Season }) {
  const teams = made.tables.at(-1);
  if (teams === undefined) return null;
  return (
    <table class="oty-table oty-stack oty-line">
      <thead>
        <tr>
          <th scope="col">Team</th>
          <th scope="col">Place by week (up is better)</th>
          <th scope="col">Place</th>
        </tr>
      </thead>
      <tbody>
        {teams.map((t) => {
          const line = places(made.tables, t.team);
          return (
            <tr key={t.team}>
              <th scope="row">
                <Team card={card} team={t.team} />
              </th>
              <td>
                <svg
                  class="oty-spark"
                  viewBox="0 0 120 28"
                  role="img"
                  aria-label={`Places: ${line.join(", ")}`}
                >
                  <polyline points={spark(line, teams.length)} />
                </svg>
              </td>
              <td>{ordinal(line.at(-1) ?? 0)}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function PickList(props: {
  readonly title: string;
  readonly picks: readonly SeasonDraftPick[];
  readonly card: TransactionCard;
}): JSX.Element | null {
  if (props.picks.length === 0) return null;
  return (
    <>
      <h3>{props.title}</h3>
      <ul class="otl-teams">
        {props.picks.slice(0, 3).map((pick) => (
          <li key={pick.pickNo} class="ot-taps">
            <Tap
              player={{
                playerId: pick.playerId ?? "",
                name: pick.name,
                position: pick.position,
                team: pick.club ?? null,
              }}
            />
            <span class="otl-team-words">
              <strong class="otl-team-name">{pick.name}</strong>{" "}
              <span class="otl-team-sub">
                Pick {pick.pickNo}, {teamLabel(props.card.teamNames, pick.team)},{" "}
                {pick.over > 0 ? "+" : ""}
                {Math.round(pick.over)}
              </span>
            </span>
          </li>
        ))}
      </ul>
    </>
  );
}

export function Draft(props: {
  readonly report: SeasonDraftReport;
  readonly card: TransactionCard;
}): JSX.Element | null {
  const { report, card } = props;
  if (report.picks.length === 0) return null;
  return (
    <>
      <p class="otl-note">Points against what that draft spot returned: a plus did better.</p>
      <div class="otrb">
        <Grid
          board={resultBoard(report)}
          names={card.teamNames}
          auction={report.kind === "auction"}
          shown={report.picks.length}
        />
      </div>
      <PickList title="Best picks" picks={report.steals} card={card} />
      <PickList title="Worst picks" picks={report.busts} card={card} />
    </>
  );
}

export function Awards(props: {
  readonly card: TransactionCard;
  readonly awards: AwardsOut | null | undefined;
  readonly prizes: PrizesOut | null | undefined;
}): JSX.Element | null {
  const { card, awards, prizes } = props;
  const shelves = awards?.teams.filter((t) => t.badges.length > 0) ?? [];
  const won = prizes?.rows.filter((r) => r.winners.length > 0 && !r.provisional) ?? [];
  if (shelves.length === 0 && won.length === 0) return null;
  return (
    <>
      {won.length > 0 && prizes && (
        <ul>
          {won.map((row) => (
            <li key={labelOf(row)}>
              {labelOf(row)}: {row.winners.map((w) => teamLabel(card.teamNames, w)).join(", ")},{" "}
              {money(prizes, row.amount)}
            </li>
          ))}
        </ul>
      )}
      <ul>
        {shelves.map((shelf) => (
          <li key={shelf.team}>
            <Team card={card} team={shelf.team} />:{" "}
            {shelf.badges
              .map((b) => `${AWARD_KINDS[b.kind]?.title ?? b.kind} (${weeksSaid(b.weeks)})`)
              .join("; ")}
          </li>
        ))}
      </ul>
    </>
  );
}

/** The names of a move, each a way into his player view. */
const namesOpen = (players: Trade["gets"]) => withNames(namesOf(players), players);

function TradeList(props: {
  readonly title: string;
  readonly list: readonly Trade[];
  readonly card: TransactionCard;
}): JSX.Element | null {
  if (props.list.length === 0) return null;
  return (
    <>
      <h3>{props.title}</h3>
      <ol>
        {props.list.map((t) => (
          <li key={`${t.week}-${t.team}-${t.gain}`}>
            <Team card={props.card} team={t.team} /> got {namesOpen(t.gets)} in week {t.week}, +
            {t.gain.toFixed(1)} points
          </li>
        ))}
      </ol>
    </>
  );
}

export function Moves({ card }: { card: TransactionCard }): JSX.Element | null {
  const trades = bestTrades(card);
  const pickups = bestPickups(card);
  if (trades.length === 0 && pickups.length === 0) return null;
  return (
    <>
      <TradeList title="Best trades" list={trades} card={card} />
      <TradeList title="Best pickups" list={pickups} card={card} />
    </>
  );
}

export interface Mark {
  readonly label: string;
  readonly words: string;
}

interface Game extends SeasonGame {
  readonly team: number;
}

/** The season's highest and lowest score and its biggest and closest win. */
export function marks(card: TransactionCard, made: Season): Mark[] {
  const scores = [...made.scores].flatMap(([team, weeks]) =>
    [...weeks].map(([week, cell]) => ({ team, week, score: cell.score })),
  );
  const wins: Game[] = [...seasonGames(card.regret)].flatMap(([team, games]) =>
    games.filter((g) => g.result === "W").map((g) => ({ ...g, team })),
  );
  const name = (team: number): string => teamLabel(card.teamNames, team);
  const score = (label: string, sign: number): Mark[] => {
    const found = [...scores].sort((a, b) => sign * (b.score - a.score))[0];
    if (found === undefined) return [];
    const words = `${found.score.toFixed(2)}, ${name(found.team)}, week ${found.week}`;
    return [{ label, words }];
  };
  const win = (label: string, sign: number): Mark[] => {
    const by = (g: Game): number => g.points - g.against;
    const found = [...wins].sort((a, b) => sign * (by(b) - by(a)))[0];
    if (found === undefined) return [];
    const words = `${name(found.team)} over ${name(found.opponent)} by ${by(found).toFixed(2)}, week ${found.week}`;
    return [{ label, words }];
  };
  return [
    ...score("Highest score", 1),
    ...score("Lowest score", -1),
    ...win("Biggest win", 1),
    ...win("Closest win", -1),
  ];
}

export function Records({ list }: { list: readonly Mark[] }): JSX.Element | null {
  if (list.length === 0) return null;
  return (
    <dl class="oty-facts">
      {list.map((m) => (
        <>
          <dt key={m.label}>{m.label}</dt>
          <dd>{m.words}</dd>
        </>
      ))}
    </dl>
  );
}

function TeamPage(props: {
  readonly card: TransactionCard;
  readonly made: Season;
  readonly built: BuiltOut | null | undefined;
  readonly games: readonly SeasonGame[];
  readonly team: number;
  readonly place: number;
}): JSX.Element {
  const { card, made, built, games, team, place } = props;
  const record = card.luck?.teams.find((t) => t.team === team);
  const best = [...(made.scores.get(team) ?? [])].sort((a, b) => b[1].score - a[1].score)[0];
  const top = Object.values(built?.teams.find((t) => t.team === team)?.all.best ?? {})
    .flatMap((list) => list ?? [])
    .sort((a, b) => b.points - a.points)
    .slice(0, 3);
  const pickup = bestPickups(card, team)[0];
  return (
    <section class="oty-team-card">
      <h3>
        <Team card={card} team={team} />
      </h3>
      <dl class="oty-facts">
        <dt>Place</dt>
        <dd>
          {ordinal(place)}
          {record && `, ${tally(record)}`}
        </dd>
        {best && (
          <>
            <dt>Best week</dt>
            <dd>
              {best[1].score.toFixed(2)} in week {best[0]}
            </dd>
          </>
        )}
        {pickup && (
          <>
            <dt>Best pickup</dt>
            <dd>
              {namesOpen(pickup.gets)}, week {pickup.week}
            </dd>
          </>
        )}
      </dl>
      <ul class="otl-teams">
        {top.map((p) => (
          <li key={p.playerId} class="ot-taps">
            <Tap player={{ ...p, team: p.team }} />
            <span class="otl-team-words">
              <strong class="otl-team-name">{p.name}</strong>{" "}
              <span class="otl-team-sub">{p.points.toFixed(1)} points</span>
            </span>
          </li>
        ))}
      </ul>
      {games.length > 0 && (
        <p class="otl-note">
          {againstEach(games)
            .map((a) => `${tally(a)} against ${teamLabel(card.teamNames, a.team)}`)
            .join(", ")}
        </p>
      )}
    </section>
  );
}

export function Teams(props: {
  readonly card: TransactionCard;
  readonly made: Season;
  readonly built: BuiltOut | null | undefined;
}): JSX.Element | null {
  const { card, made, built } = props;
  const order = card.luck === null ? [] : standingsOrder(card.luck.teams);
  if (order.length === 0) return null;
  const games = seasonGames(card.regret);
  return (
    <div class="oty-teams">
      {order.map((t, i) => (
        <TeamPage
          key={t.team}
          card={card}
          made={made}
          built={built}
          games={games.get(t.team) ?? []}
          team={t.team}
          place={i + 1}
        />
      ))}
    </div>
  );
}

export function Scores({ card, made }: { card: TransactionCard; made: Season }): JSX.Element {
  return (
    <div class="oty-scroll" role="region" aria-label="Every score" tabIndex={0}>
      <table class="oty-table oty-scores">
        <thead>
          <tr>
            <th scope="col">Team</th>
            {made.weeks.map((w) => (
              <th key={w} scope="col">
                Wk {w}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {[...made.scores].map(([team, weeks]) => (
            <tr key={team}>
              <th scope="row">
                <Team card={card} team={team} />
              </th>
              {made.weeks.map((w) => {
                const cell = weeks.get(w);
                return <td key={w}>{cell && `${cell.score.toFixed(1)} ${cell.result ?? ""}`}</td>;
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
