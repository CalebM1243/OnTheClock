/**
 * The trade analyzer: pick players from two teams and see, for each side, one number:
 * the change in its best starting lineup over the rest of the regular season (the playoffs,
 * once it is over) plus a
 * quarter of the players' projected points in minus out (the blend measured best on
 * real trades, docs/TRADES.md), with both parts. Playoff odds stay off (not measured).
 * An estimate from projections, not advice; read-only, so nothing is ever proposed or
 * sent on the platform.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type {
  TradeAnalysisOut,
  TradeIdeaOut,
  TradeLeagueOut,
  TradePlayerOut,
  TradeSideOut,
  TradeTeamOut,
} from "../core/api.gen";
import { ANALYZER_CSS } from "./analyzer.styles";
import { loadChoice, weeklySourceText, type LeagueFetch, type Platform } from "./load";
import { NoLeague, useChosenLeague } from "./Moves";
import { TradeIdeas } from "./TradeIdeas";
import {
  analyzeTrade,
  loadTradeLeague,
  signed,
  type LoadedTrade,
  type LoadedTradeLeague,
} from "./trade-load";
import type { LeagueTab, TabProps } from "./types";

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
    /** Both sides of a suggested trade, ready to analyze. */
    fill: (idea: TradeIdeaOut): void => {
      setTeamA(mine?.teamId ?? "");
      setTeamB(idea.teamId);
      setGivesA(new Set(idea.gives.map((p) => p.playerId)));
      setGivesB(new Set(idea.gets.map((p) => p.playerId)));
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
  const deadline = deadlineNotice(league, Date.now());
  const sourceLine = weeklySourceText(league.weeklySource);
  return (
    <>
      {sourceLine !== "" && <p class="otl-note">{sourceLine}</p>}
      {deadline !== null && (
        <p class="otl-note" role="status">
          {deadline}
        </p>
      )}
      <Suggestions {...props} onFill={picks.fill} />
      <section class="ots-card" aria-labelledby="otl-trade-title">
        <h2 id="otl-trade-title">Trade analyzer</h2>
        <p>
          Pick the players each team would give. You'll see, for each team, how many projected
          points the trade is worth to it over the rest of the regular season (the playoffs, once it
          is over). It's an estimate from this week's projections, and nothing is sent to your
          league.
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
          data-analyze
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

/** The trades worth offering, for a Sleeper league where the person's team is known.
 * Opening one fills the analyzer and brings its button into view. */
function Suggestions(
  props: TradeAnalyzerProps & {
    readonly league: TradeLeagueOut;
    readonly onFill: (idea: TradeIdeaOut) => void;
  },
): JSX.Element | null {
  const mine = props.league.teams.find((t) => t.mine);
  if (props.platform !== "sleeper" || mine === undefined) return null;
  const { serverUrl, fetch, token, leagueId, onFill } = props;
  const open = (idea: TradeIdeaOut): void => {
    onFill(idea);
    document.querySelector("[data-analyze]")?.scrollIntoView?.({ block: "center" });
  };
  return (
    <TradeIdeas
      serverUrl={serverUrl}
      fetch={fetch}
      token={token}
      leagueId={leagueId}
      teamId={mine.teamId}
      onOpen={open}
    />
  );
}

const WEEK_MS = 7 * 86_400_000;

/** What to say about the league's trade deadline at `now` (epoch ms), or null: there is
 * none, or it is more than seven days away. A day is shown in the reader's time zone. */
export function deadlineNotice(league: TradeLeagueOut, now: number): string | null {
  const passed = "Your league's trade deadline has passed.";
  const at = typeof league.deadlineAt === "string" ? Date.parse(league.deadlineAt) : NaN;
  if (Number.isFinite(at)) {
    if (now > at) return passed;
    if (at - now > WEEK_MS) return null;
    const day = new Date(at).toLocaleDateString(undefined, {
      weekday: "long",
      month: "long",
      day: "numeric",
    });
    return `Trades close ${day}.`;
  }
  // Sleeper gives only a week: trades stay open through that week's last game.
  const week = league.deadlineWeek;
  if (typeof week !== "number") return null;
  if (league.week > week) return passed;
  return league.week === week ? `Trades close after the last game of week ${week}.` : null;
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
  // The answer is below two long lists of players: bring it into view.
  const shown = useRef<HTMLElement>(null);
  useEffect(() => {
    shown.current?.scrollIntoView?.({ block: "nearest" });
  }, [result]);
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
    <section ref={shown} class="ots-card" aria-labelledby="otl-trade-result" aria-live="polite">
      <h2 id="otl-trade-result">What this trade changes</h2>
      <p class="otl-trade-confidence">{confidenceLine(analysis)}</p>
      <div class="otl-trade-cols">
        {analysis.sides.map((side) => (
          <SideView key={side.teamId} side={side} />
        ))}
      </div>
      <p class="otl-note">
        Estimate, not a promise, and not advice on whether to accept. Each team's number is the
        change in its best starting lineup's projected points over weeks {analysis.week} to{" "}
        {analysis.week + analysis.weeksCounted - 1}, plus {fraction(analysis.sumWeight)} of the
        projected points of the players it gets minus those it gives. The lineup counts players
        missing games as often as their projections say and fills open spots from the waiver wire.
        Byes after next week are not in the numbers, and playoff odds are not shown. The points
        shown are 71% of that sum: on past trades that matches what the lineup gap really brought.
        The total still runs high: about three quarters of it came true.
      </p>
      <p class="otl-note">
        How far to trust it: on 13,403 real 2025 Sleeper trades it was not tuned on, judged by what
        they really did over the rest of the season, this number named the side that gained more 63%
        of the time (adding up the players' points alone: 62%). It's far from a sure call: injuries
        and the managers' later moves change a lot.
      </p>
    </section>
  );
}

function names(players: readonly TradePlayerOut[]): string {
  return players.length === 0 ? "nothing" : players.map((p) => p.name).join(", ");
}

/** Below this, real trades went the number's way little more often than a coin. */
const COIN_FLIP = 0.55;

/** How sure to be: how often real trades like this one went the way the number says. */
export function confidenceLine(analysis: TradeAnalysisOut): string {
  const { confidence } = analysis;
  const percent = `${Math.round(confidence.rate * 100)}%`;
  if (confidence.rate < COIN_FLIP) {
    return `Close to even. Real trades this close went the way the number said only ${percent} of the time: about a coin flip.`;
  }
  const ahead = analysis.sides.find((side) => side.teamId === confidence.favoured);
  const weeks = analysis.weeksCounted === 1 ? "1 week" : `${analysis.weeksCounted} weeks`;
  return `${ahead?.label ?? "One side"} is ahead by ${confidence.gap.toFixed(0)} points on this number, over ${weeks}. In real trades this lopsided, with about as many weeks left and players moving, the side ahead came out ahead ${percent} of the time.`;
}

/** "a quarter" for 0.25, else "0.4 x". */
export function fraction(weight: number): string {
  return weight === 0.25 ? "a quarter" : `${weight} times`;
}

function SideView(props: { readonly side: TradeSideOut }): JSX.Element {
  const { side } = props;
  const tone = side.value > 0.5 ? "otl-up" : side.value < -0.5 ? "otl-down" : "";
  return (
    <div class="otl-trade-side">
      <h3>{side.label}</h3>
      <p>
        Gets <strong>{names(side.gets)}</strong> for <strong>{names(side.gives)}</strong>
      </p>
      <p class={`otl-trade-delta ${tone}`}>{signed(side.value)} pts</p>
      <p class="otl-trade-meta">
        Best lineup {signed(side.lineupDelta)}, players' points{" "}
        {signed(side.value - side.lineupDelta)}
      </p>
      {side.dropped.length > 0 && (
        <p class="otl-why">Has to drop {names(side.dropped)} to fit the roster.</p>
      )}
    </div>
  );
}

/** The tab: the analyzer for the league chosen on the Waivers tab (Sleeper) or the ESPN
 * league the extension last sent. */
function TradePanel(props: TabProps): JSX.Element {
  const leagueId = useChosenLeague(props);
  if (leagueId === undefined || leagueId === null) {
    return <NoLeague leagueId={leagueId} platform={props.platform} />;
  }
  const { serverUrl, fetch, token, platform, storage } = props;
  const username = platform === "sleeper" ? (loadChoice(storage)?.username ?? null) : null;
  return (
    <TradeAnalyzer
      serverUrl={serverUrl}
      fetch={fetch}
      token={token}
      platform={platform}
      leagueId={leagueId}
      username={username}
    />
  );
}

export const tradeTab: LeagueTab = {
  needsOpponents: true,
  id: "trade",
  label: "Trade analyzer",
  panel: (props) => <TradePanel {...props} />,
  css: ANALYZER_CSS,
};
