/**
 * "Two teams" (issue #2278): two teams of the league side by side for the whole season, from
 * the answers Standings, Luck, Power rankings, Playoff odds and Rivalries read. Each answer
 * loads by itself; one that fails leaves out its own rows and nothing else.
 */
import type { JSX } from "preact";
import { useRef, useState } from "preact/hooks";

import { BAD_ANSWER } from "../core/words";
import { takeCompareTeam, wishTradeTeam } from "../player/trade-wish";
import { Problem } from "../site/Problem";
import { BeforeWeekOne } from "./BeforeWeekOne";
import { usePlay } from "./kind";
import { loadRivalries, loadTransactions, usernameFor, type Failure } from "./load";
import { isOver } from "./over-leagues";
import { Loading } from "./Loading";
import { meta } from "./more-meta";
import { NoLeague, useChosenLeague } from "./Moves";
import { teamLabel, type TeamNames } from "./names";
import { NeedsKey } from "./NeedsKey";
import { loadPlayoffOdds } from "./oddsLoad";
import { loadPower } from "./power-load";
import { Stale } from "./Stale";
import { loadStrengths } from "./strengths-load";
import { useAnswer } from "./team-answers";
import { TeamTap } from "./TeamTap";
import {
  compareRows,
  lastMet,
  pairOf,
  seriesOf,
  teamsOf,
  type Answers,
  type CompareRow,
  type Series,
  type SideValue,
} from "./two-teams";
import type { LeagueTab, TabProps } from "./types";

type Props = TabProps & { readonly leagueId: string };

/** The five answers, asked side by side. */
function useAnswers(props: Props) {
  const { serverUrl, fetch, token, platform, leagueId, storage } = props;
  const kept = useRef(new Map<string, Promise<unknown>>()).current;
  const username = platform === "sleeper" ? usernameFor(storage, leagueId) : undefined;
  const at = [serverUrl, token, platform, leagueId, username].join(" ");
  const card = useAnswer(kept, `card ${at}`, () =>
    loadTransactions(fetch, serverUrl, token, platform, leagueId, username),
  );
  const power = useAnswer(kept, `power ${at}`, () =>
    loadPower(fetch, serverUrl, token, platform, leagueId, undefined, username),
  );
  const strengths = useAnswer(kept, `strengths ${at}`, () =>
    loadStrengths(fetch, serverUrl, token, platform, leagueId),
  );
  const odds = useAnswer(kept, `odds ${at}`, () =>
    loadPlayoffOdds(fetch, serverUrl, token, { platform, leagueId, username: username ?? "" }),
  );
  const rivalries = useAnswer(kept, `rivalries ${at}`, () =>
    loadRivalries(fetch, serverUrl, token, platform, leagueId, undefined, username),
  );
  const answers: Answers = {
    card: card.got?.kind === "ok" ? card.got.card : null,
    power: power.got?.kind === "ok" ? power.got.power : null,
    strengths: strengths.got?.kind === "ok" ? strengths.got.strengths : null,
    odds: odds.got?.kind === "ok" ? odds.got.odds : null,
    rivalries: rivalries.got?.kind === "ok" ? rivalries.got.rivalries : null,
  };
  const all = [card, power, strengths, odds, rivalries];
  return {
    answers,
    waiting: all.some((one) => one.got === null),
    /** The season card's own refusal speaks for the page when nothing else came. */
    refused: card.got === null || card.got.kind === "ok" ? null : card.got,
    again: () => all.forEach((one) => one.again()),
  };
}

function Refused(props: { readonly why: Failure | null; readonly onRetry: () => void }) {
  const { why } = props;
  if (why?.kind === "needs-key") return <NeedsKey wrongKey={why.wrongKey} />;
  if (why?.kind === "stale") {
    return why.waiting === true ? (
      <BeforeWeekOne page="compare" message={why.message} />
    ) : (
      <Stale message={why.message} />
    );
  }
  return (
    <Problem
      page
      what="the two teams"
      message={why && "message" in why ? why.message : BAD_ANSWER}
      onRetry={props.onRetry}
    />
  );
}

/** Whose team it is, from whichever answer says. */
const mineOf = ({ card, odds, rivalries }: Answers): number | null =>
  card?.mine ?? odds?.mine ?? rivalries?.myTeam ?? null;

const namesOf = ({ card, odds, rivalries }: Answers): TeamNames =>
  card?.teamNames ?? odds?.teamNames ?? rivalries?.teamNames;

function Head(props: {
  readonly team: number;
  readonly other: number;
  readonly teams: readonly number[];
  readonly name: (team: number) => string;
  readonly mine: number | null;
  readonly side: "Left" | "Right";
  readonly onPick: (team: number) => void;
}): JSX.Element {
  const { team, name, mine } = props;
  return (
    <div class="ot2-head ot-taps">
      <TeamTap team={team} name={name(team)} mine={team === mine} size="l" />
      <label>
        <span class="otl-sr">{props.side} team</span>
        <select value={String(team)} onChange={(e) => props.onPick(Number(e.currentTarget.value))}>
          {props.teams.map((id) => (
            <option key={id} value={String(id)} disabled={id === props.other}>
              {name(id)}
              {id === mine ? " (you)" : ""}
            </option>
          ))}
        </select>
      </label>
    </div>
  );
}

function Cell(props: {
  readonly side: "a" | "b";
  readonly value: SideValue;
  readonly better: boolean;
}): JSX.Element {
  const { side, value, better } = props;
  const mark = better ? <span aria-hidden="true">✓</span> : null;
  return (
    <td data-side={side} data-better={better ? "" : undefined}>
      <span class="ot2-value">
        {side === "b" && mark}
        {value.text}
        {side === "a" && mark}
        {better && <span class="otl-sr">, better</span>}
      </span>
      <span class="ot2-bar" aria-hidden="true">
        <i style={{ width: `${(value.bar * 100).toFixed(1)}%` }} />
      </span>
    </td>
  );
}

function Rows(props: {
  readonly rows: readonly CompareRow[];
  readonly names: readonly [string, string];
}): JSX.Element {
  return (
    <div class="ot2-rows">
      <table class="ot2-table">
        <caption class="otl-sr">
          {props.names[0]} and {props.names[1]}, side by side
        </caption>
        <thead class="otl-sr">
          <tr>
            <th scope="col">{props.names[0]}</th>
            <th scope="col">Figure</th>
            <th scope="col">{props.names[1]}</th>
          </tr>
        </thead>
        <tbody>
          {props.rows.map((row) => (
            <tr key={row.label}>
              <Cell side="a" value={row.a} better={row.ahead === "a"} />
              <th scope="row" class="ot2-label">
                {row.label}
                {row.ahead === "even" && <span>even</span>}
              </th>
              <Cell side="b" value={row.b} better={row.ahead === "b"} />
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** "3-1 to Sunday Scaries.", or "Level at 2-2." */
function seriesWords(series: Series, names: readonly [string, string]): string {
  const { winsA, winsB, ties } = series;
  const score = (w: number, l: number): string => (ties > 0 ? `${w}-${l}-${ties}` : `${w}-${l}`);
  if (winsA === winsB) return `Level at ${score(winsA, winsB)}.`;
  return winsA > winsB
    ? `${score(winsA, winsB)} to ${names[0]}.`
    : `${score(winsB, winsA)} to ${names[1]}.`;
}

function Between(props: {
  readonly answers: Answers;
  readonly pair: readonly [number, number];
  readonly names: readonly [string, string];
}): JSX.Element | null {
  const { answers, pair, names } = props;
  const series = seriesOf(answers.rivalries, ...pair);
  const last = lastMet(answers.card, ...pair);
  if (series === null && last === null) return null;
  return (
    <section class="ot2-series" aria-labelledby="ot2-series-title">
      <h3 id="ot2-series-title">Against each other</h3>
      {series !== null && <p>{seriesWords(series, names)}</p>}
      {last !== null && (
        <p class="otl-note">
          Last met in week {last.week}: {names[0]} {last.points.toFixed(1)}, {names[1]}{" "}
          {last.against.toFixed(1)}.
        </p>
      )}
    </section>
  );
}

/** Opens Trades with the team that isn't the person's own, or the right-hand one. */
function TradesWith(props: {
  readonly pair: readonly [number, number];
  readonly mine: number | null;
  readonly onOpenTab: (id: string) => void;
}): JSX.Element {
  const [a, b] = props.pair;
  const them = b === props.mine ? a : b;
  return (
    <div class="ot2-actions">
      <button
        type="button"
        class="ot-btn"
        onClick={() => {
          wishTradeTeam(String(them));
          props.onOpenTab("trade");
        }}
      >
        See trades with them
      </button>
    </div>
  );
}

function Compare(props: Props): JSX.Element {
  const { answers, waiting, refused, again } = useAnswers(props);
  const play = usePlay(props);
  const [wished] = useState(takeCompareTeam);
  const [chosen, setChosen] = useState<readonly [number | null, number | null]>([null, wished]);
  const teams = teamsOf(answers);
  const mine = mineOf(answers);
  const pair = pairOf(teams, mine, chosen);
  // Which side is the person's own decides who stands where, so the season card is waited for.
  if (pair === null || (answers.card === null && waiting)) {
    return waiting ? (
      <Loading shape="rows">Reading both teams…</Loading>
    ) : (
      <Refused why={refused} onRetry={again} />
    );
  }
  const headToHead = play !== "guillotine" && play !== "best";
  const trades = headToHead && props.platform !== "yahoo" && !isOver(props);
  const name = (team: number): string => teamLabel(namesOf(answers), team);
  const names = [name(pair[0]), name(pair[1])] as const;
  const rows = compareRows(answers, pair, headToHead);
  const shared = { teams, name, mine };
  return (
    <div class="otl-page">
      <section class="ots-card" aria-labelledby="ot2-title">
        <h2 id="ot2-title" data-page-heading>
          {names[0]} and {names[1]}
        </h2>
        <div class="ot2-heads">
          <Head
            {...shared}
            side="Left"
            team={pair[0]}
            other={pair[1]}
            onPick={(team) => setChosen([team, pair[1]])}
          />
          <Head
            {...shared}
            side="Right"
            team={pair[1]}
            other={pair[0]}
            onPick={(team) => setChosen([pair[0], team])}
          />
        </div>
        <Rows rows={rows} names={names} />
        {waiting && <Loading>Reading the rest…</Loading>}
        {headToHead && <Between answers={answers} pair={pair} names={names} />}
        {trades && props.onOpenTab && (
          <TradesWith pair={pair} mine={mine} onOpenTab={props.onOpenTab} />
        )}
      </section>
    </div>
  );
}

function ComparePanel(props: TabProps): JSX.Element {
  const leagueId = useChosenLeague(props);
  if (typeof leagueId !== "string") {
    return (
      <NoLeague
        leagueId={leagueId}
        platform={props.platform}
        storage={props.storage}
        token={props.token}
      />
    );
  }
  return <Compare {...props} leagueId={leagueId} key={leagueId} />;
}

export const compareTab: LeagueTab = {
  ...meta("compare"),
  panel: (props) => <ComparePanel {...props} />,
};
