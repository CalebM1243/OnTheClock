/**
 * The trade analyzer: pick players from two teams and see what the swap does to both
 * teams' starting lineup points over the rest of the regular season and to their
 * playoff and title odds. An estimate from projections; read-only, so nothing is ever
 * proposed or sent on the platform.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type {
  TradeAnalysisOut,
  TradeLeagueOut,
  TradePlayerOut,
  TradeSideOut,
  TradeTeamOut,
} from "../core/api.gen";
import type { LeagueFetch, Platform } from "./load";
import {
  analyzeTrade,
  lineupNote,
  loadTradeLeague,
  oddsChange,
  percent,
  signed,
  type LoadedTrade,
  type LoadedTradeLeague,
} from "./trade-load";

export interface TradeAnalyzerProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly username: string | null;
}

export function TradeAnalyzer(props: TradeAnalyzerProps): JSX.Element {
  const { serverUrl, fetch, token, platform, leagueId, username } = props;
  const [loaded, setLoaded] = useState<LoadedTradeLeague | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadTradeLeague(fetch, serverUrl, token, platform, leagueId, username).then((r) => {
      if (live) setLoaded(r);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, username, attempt]);
  if (loaded === null) return <p class="ots-status">Reading the league's rosters…</p>;
  if (loaded.kind !== "ok") {
    return <Problem problem={loaded} onRetry={() => setAttempt((n) => n + 1)} />;
  }
  return <TradeBuilder {...props} league={loaded.league} />;
}

function Problem(props: {
  readonly problem: Exclude<LoadedTradeLeague, { kind: "ok" }>;
  readonly onRetry: () => void;
}): JSX.Element {
  const message =
    props.problem.kind === "needs-key"
      ? "Enter your access key on the Waivers tab first."
      : props.problem.message;
  return (
    <div class="ots-status">
      <p class="otd-problem" role="alert">
        {message}
      </p>
      <button type="button" onClick={props.onRetry}>
        Try again
      </button>
    </div>
  );
}

/** The other side's team by default: the first team that isn't `teamId`. */
function otherTeam(league: TradeLeagueOut, teamId: string): string {
  return league.teams.find((t) => t.teamId !== teamId)?.teamId ?? teamId;
}

/** The two teams and the players each would give; changing any of it clears the
 * shown result (`onChange`). */
function useTradePicks(league: TradeLeagueOut, onChange: () => void) {
  const mine = league.teams.find((t) => t.mine) ?? league.teams[0];
  const [teamA, setTeamA] = useState(mine?.teamId ?? "");
  const [teamB, setTeamB] = useState(() => otherTeam(league, mine?.teamId ?? ""));
  const [givesA, setGivesA] = useState<ReadonlySet<string>>(new Set());
  const [givesB, setGivesB] = useState<ReadonlySet<string>>(new Set());
  return {
    teamA,
    teamB,
    givesA,
    givesB,
    pickA: (id: string): void => {
      setTeamA(id);
      setGivesA(new Set());
      if (id === teamB) {
        setTeamB(otherTeam(league, id));
        setGivesB(new Set());
      }
      onChange();
    },
    pickB: (id: string): void => {
      setTeamB(id);
      setGivesB(new Set());
      onChange();
    },
    giveA: (next: ReadonlySet<string>): void => {
      setGivesA(next);
      onChange();
    },
    giveB: (next: ReadonlySet<string>): void => {
      setGivesB(next);
      onChange();
    },
  };
}

function TradeBuilder(props: TradeAnalyzerProps & { readonly league: TradeLeagueOut }) {
  const { league } = props;
  const [result, setResult] = useState<LoadedTrade | "busy" | null>(null);
  const picks = useTradePicks(league, () => setResult(null));
  const a = league.teams.find((t) => t.teamId === picks.teamA);
  const b = league.teams.find((t) => t.teamId === picks.teamB);
  const ready = a !== undefined && b !== undefined && picks.givesA.size + picks.givesB.size > 0;
  const analyze = (): void => {
    if (!ready) return;
    setResult("busy");
    const trade = {
      teamA: picks.teamA,
      teamB: picks.teamB,
      aGives: [...picks.givesA],
      bGives: [...picks.givesB],
    };
    const { fetch, serverUrl, token, platform, leagueId } = props;
    void analyzeTrade(fetch, serverUrl, token, platform, leagueId, trade).then(setResult);
  };
  return (
    <>
      <section class="ots-card" aria-labelledby="otl-trade-title">
        <h2 id="otl-trade-title">Trade analyzer</h2>
        <p>
          Pick the players each team would give. You'll see what the trade does to both teams'
          starting lineups over the rest of the regular season and to their playoff and title odds.
          It's an estimate from this week's projections, and nothing is sent to your league.
        </p>
        <div class="otl-trade-cols">
          <TeamPicker
            title="Team giving"
            league={league}
            team={a}
            exclude={null}
            gives={picks.givesA}
            onTeam={picks.pickA}
            onGives={picks.giveA}
          />
          <TeamPicker
            title="Trading with"
            league={league}
            team={b}
            exclude={picks.teamA}
            gives={picks.givesB}
            onTeam={picks.pickB}
            onGives={picks.giveB}
          />
        </div>
        <button
          type="button"
          class="otl-analyze"
          disabled={!ready || result === "busy"}
          onClick={analyze}
        >
          {result === "busy" ? "Analyzing…" : "Analyze trade"}
        </button>
      </section>
      {result !== null && result !== "busy" && <Result result={result} />}
    </>
  );
}

function TeamPicker(props: {
  readonly title: string;
  readonly league: TradeLeagueOut;
  readonly team: TradeTeamOut | undefined;
  readonly exclude: string | null;
  readonly gives: ReadonlySet<string>;
  readonly onTeam: (id: string) => void;
  readonly onGives: (next: ReadonlySet<string>) => void;
}): JSX.Element {
  const { team, gives, league } = props;
  const toggle = (id: string): void => {
    const next = new Set(gives);
    if (next.has(id)) next.delete(id);
    else if (next.size < league.maxPlayers) next.add(id);
    props.onGives(next);
  };
  const reserve = new Set(team?.reserve ?? []);
  return (
    <fieldset class="otl-trade-team">
      <legend>{props.title}</legend>
      <label class="otl-pick">
        Team
        <select value={team?.teamId ?? ""} onChange={(e) => props.onTeam(e.currentTarget.value)}>
          {league.teams
            .filter((t) => t.teamId !== props.exclude)
            .map((t) => (
              <option key={t.teamId} value={t.teamId}>
                {teamName(t)}
              </option>
            ))}
        </select>
      </label>
      <ul class="otl-trade-players">
        {(team?.players ?? []).map((p) => (
          <li key={p.playerId}>
            <label>
              <input
                type="checkbox"
                checked={gives.has(p.playerId)}
                onChange={() => toggle(p.playerId)}
              />
              <span class="otl-trade-name">
                {p.name}
                <span class="otl-trade-meta">
                  {[p.position, p.team].filter(Boolean).join(" · ")}
                  {reserve.has(p.playerId) ? " · IR" : ""}
                </span>
                {p.injury !== null && <span class="otl-hurt"> {p.injury}</span>}
              </span>
              <span class="otl-trade-pts">{p.rosPoints.toFixed(0)}</span>
            </label>
          </li>
        ))}
      </ul>
      <p class="otl-note">Numbers: expected points over the {league.weeksCounted} weeks counted.</p>
    </fieldset>
  );
}

export function teamName(team: TradeTeamOut): string {
  return `${team.label}${team.mine ? " (you)" : ""} · ${team.record}`;
}

function Result(props: { readonly result: LoadedTrade }): JSX.Element {
  const { result } = props;
  if (result.kind !== "ok") {
    return (
      <p class="otd-problem" role="alert">
        {result.kind === "needs-key"
          ? "Enter your access key on the Waivers tab first."
          : result.message}
      </p>
    );
  }
  const { analysis } = result;
  return (
    <section class="ots-card" aria-labelledby="otl-trade-result" aria-live="polite">
      <h2 id="otl-trade-result">{verdict(analysis)}</h2>
      <div class="otl-trade-cols">
        {analysis.sides.map((side) => (
          <SideView key={side.teamId} side={side} />
        ))}
      </div>
      {analysis.oddsNote !== null && <p class="otl-note">{analysis.oddsNote}</p>}
      <p class="otl-note">
        Estimate, not a promise. Points are each team's best starting lineup by projected points
        over weeks {analysis.week} to {analysis.week + analysis.weeksCounted - 1}, with players
        missing games at random as often as their projections say, and open lineup spots filled from
        the waiver wire. Odds come from thousands of simulated rest-of-seasons from the current
        records, on a random schedule. Byes after next week are not in the numbers.
      </p>
      <p class="otl-note">
        How far to trust it: on 76 real 2025 Sleeper trades, judged by what they really did over the
        rest of the season, the lineup number named the side that gained more 54% of the time and
        simply adding up the players' points 66%. Neither is a sure call: injuries and the managers'
        later moves change a lot.
      </p>
    </section>
  );
}

/** One line on who comes out ahead. */
export function verdict(analysis: TradeAnalysisOut): string {
  const [a, b] = analysis.sides as [TradeSideOut, TradeSideOut];
  const gap = a.delta - b.delta;
  if (Math.abs(gap) < 5) return "About even on projected lineup points";
  const winner = gap > 0 ? a : b;
  return `On projected lineup points, ${winner.label} gains ${Math.abs(gap).toFixed(0)} more`;
}

function names(players: readonly TradePlayerOut[]): string {
  return players.length === 0 ? "nothing" : players.map((p) => p.name).join(", ");
}

function SideView(props: { readonly side: TradeSideOut }): JSX.Element {
  const { side } = props;
  const note = lineupNote(side);
  const tone = side.delta > 0.5 ? "otl-up" : side.delta < -0.5 ? "otl-down" : "";
  return (
    <div class="otl-trade-side">
      <h3>{side.label}</h3>
      <p>
        Gets <strong>{names(side.gets)}</strong> for <strong>{names(side.gives)}</strong>
      </p>
      <p class={`otl-trade-delta ${tone}`}>
        {signed(side.delta)} pts
        <span class="otl-trade-meta">
          {" "}
          lineup {side.pointsBefore.toFixed(0)} → {side.pointsAfter.toFixed(0)}
        </span>
      </p>
      <p class="otl-trade-meta">Players' points added up: {signed(side.naiveDelta)}</p>
      {side.oddsBefore !== null && side.oddsAfter !== null && (
        <dl class="otl-trade-odds">
          <dt>Playoffs</dt>
          <dd>
            {percent(side.oddsBefore.playoffs)} → {percent(side.oddsAfter.playoffs)}{" "}
            <span class="otl-trade-meta">
              ({oddsChange(side.oddsBefore.playoffs, side.oddsAfter.playoffs)})
            </span>
          </dd>
          <dt>Title</dt>
          <dd>
            {percent(side.oddsBefore.title)} → {percent(side.oddsAfter.title)}{" "}
            <span class="otl-trade-meta">
              ({oddsChange(side.oddsBefore.title, side.oddsAfter.title)})
            </span>
          </dd>
        </dl>
      )}
      {side.dropped.length > 0 && (
        <p class="otl-why">Has to drop {names(side.dropped)} to fit the roster.</p>
      )}
      {note !== "" && <p class="otl-why">{note}</p>}
    </div>
  );
}
