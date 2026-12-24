/**
 * The trade analyzer: pick players from two teams and see, for each side, one number:
 * the change in its best starting lineup over the rest of the regular season (the playoffs,
 * once it is over), and nothing else (docs/TRADES.md). Playoff odds stay off (not measured).
 * An estimate from projections, not advice; read-only, so nothing is ever proposed or
 * sent on the platform.
 */
import { Stale } from "./Stale";
import { PicturesFrom } from "./pics";
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type {
  StartOut,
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
import { plural } from "./plural";
import { TradeIdeas } from "./TradeIdeas";
import { MarkButtons, useOffers, type OffersState } from "./TradeOffers";
import {
  analyzeTrade,
  loadTradeLeague,
  signed,
  type LoadedTrade,
  type NamedPlayer,
  type LoadedTradeLeague,
} from "./trade-load";
import { Loading } from "./Loading";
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
  if (loaded === null) {
    return (
      <Loading onAgain={() => setAttempt((n) => n + 1)}>Reading the league's rosters…</Loading>
    );
  }
  if (loaded.kind !== "ok") {
    return <Problem problem={loaded} onRetry={() => setAttempt((n) => n + 1)} />;
  }
  return <TradeBuilder {...props} league={loaded.league} />;
}

function Problem(props: {
  readonly problem: Exclude<LoadedTradeLeague, { kind: "ok" }>;
  readonly onRetry: () => void;
}): JSX.Element {
  if (props.problem.kind === "over") {
    return (
      <div class="ots-status otl-stale">
        <p>{props.problem.message}</p>
      </div>
    );
  }
  const message =
    props.problem.kind === "needs-key"
      ? "Enter your access key on the Waivers tab first."
      : props.problem.message;
  if (props.problem.kind === "problem" && props.problem.waiting === true) {
    return <Stale message={message} />;
  }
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
  const offers = useOffers(props);
  const [named, setNamed] = useState<NamedPlayer | null>(null);
  const [canFind, setCanFind] = useState(false);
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
  const picked = ready ? pickedLine(league, picks) : null;
  const toAnalyzer = (): void => {
    const card = document.querySelector("[data-analyzer]");
    card?.scrollIntoView?.({ block: "start" });
    card?.querySelector<HTMLElement>("h2")?.focus({ preventScroll: true });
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
      {canFind && (
        <p class="otl-check">
          <button type="button" class="otl-small" onClick={toAnalyzer}>
            Got an offer? Check it
          </button>
        </p>
      )}
      <Suggestions
        {...props}
        onFill={picks.fill}
        offers={offers}
        named={named}
        onUnname={() => setNamed(null)}
        onAvailable={setCanFind}
      />
      <AnalyzerCard
        league={league}
        picks={picks}
        a={a}
        b={b}
        onFind={canFind ? setNamed : null}
        named={named}
        picked={picked}
        busy={result === "busy"}
        ready={ready}
        onAnalyze={analyze}
      />
      {result !== null && result !== "busy" && (
        <Result
          result={result}
          offers={offers}
          mine={a?.mine === true ? a.teamId : null}
          you={league.teams.find((t) => t.mine)?.teamId ?? null}
        />
      )}
    </>
  );
}

/** The picking card: the two teams' players and "Analyze trade". */
function AnalyzerCard(props: {
  readonly league: TradeLeagueOut;
  readonly picks: ReturnType<typeof useTradePicks>;
  readonly a: TradeTeamOut | undefined;
  readonly b: TradeTeamOut | undefined;
  readonly onFind: ((player: NamedPlayer) => void) | null;
  readonly named: NamedPlayer | null;
  readonly picked: string | null;
  readonly busy: boolean;
  readonly ready: boolean;
  readonly onAnalyze: () => void;
}): JSX.Element {
  return (
    <section class="ots-card" aria-labelledby="otl-trade-title" data-analyzer>
      <h2 id="otl-trade-title" data-page-heading tabIndex={-1}>
        Trade analyzer
      </h2>
      <p>
        Pick the players each team would give. You'll see, for each team, how many projected points
        the trade is worth to it over the rest of the regular season (the playoffs, once it is
        over). It's an estimate from this week's projections, and nothing is sent to your league.
      </p>
      <Pickers
        league={props.league}
        picks={props.picks}
        a={props.a}
        b={props.b}
        onFind={props.onFind}
        named={props.named}
      />
      <div class={props.picked === null ? "otl-analyze-bar" : "otl-analyze-bar otl-picking"}>
        {props.picked !== null && <p class="otl-picked">{props.picked}</p>}
        <button
          type="button"
          class="otl-analyze"
          data-analyze
          disabled={!props.ready || props.busy}
          onClick={props.onAnalyze}
        >
          {props.busy ? "Analyzing…" : "Analyze trade"}
        </button>
      </div>
    </section>
  );
}

/** The trades worth offering, for a league where the person's team is known.
 * Opening one fills the analyzer and brings its button into view. */
function Suggestions(
  props: TradeAnalyzerProps & {
    readonly league: TradeLeagueOut;
    readonly onFill: (idea: TradeIdeaOut) => void;
    readonly offers: OffersState;
    readonly named: NamedPlayer | null;
    readonly onUnname: () => void;
    readonly onAvailable: (available: boolean) => void;
  },
): JSX.Element | null {
  const mine = props.league.teams.find((t) => t.mine);
  if (mine === undefined) return null;
  const { serverUrl, fetch, token, platform, leagueId, onFill } = props;
  const open = (idea: TradeIdeaOut): void => {
    onFill(idea);
    document.querySelector("[data-analyze]")?.scrollIntoView?.({ block: "center" });
  };
  return (
    <TradeIdeas
      serverUrl={serverUrl}
      fetch={fetch}
      token={token}
      platform={platform}
      leagueId={leagueId}
      teamId={mine.teamId}
      onOpen={open}
      offers={props.offers}
      named={props.named}
      onUnname={props.onUnname}
      onAvailable={props.onAvailable}
    />
  );
}

/** What is picked, for the bar beside "Analyze trade": "You give Hubbard, get Walker III".
 * Null until each side has a player. */
function pickedLine(
  league: TradeLeagueOut,
  picks: ReturnType<typeof useTradePicks>,
): string | null {
  const a = league.teams.find((t) => t.teamId === picks.teamA);
  const b = league.teams.find((t) => t.teamId === picks.teamB);
  if (a === undefined || b === undefined || picks.givesA.size === 0 || picks.givesB.size === 0) {
    return null;
  }
  const given = (team: TradeTeamOut, ids: ReadonlySet<string>): string =>
    team.players
      .filter((p) => ids.has(p.playerId))
      .map((p) => p.name)
      .join(", ");
  const gives = given(a, picks.givesA);
  const gets = given(b, picks.givesB);
  return a.mine ? `You give ${gives}, get ${gets}` : `${a.label} gives ${gives}, gets ${gets}`;
}

const WEEK_MS = 7 * 86_400_000;

/** Said in the deadline week only: trades that week ran 1.83x those of the week before
 * (up in each of the 4 seasons checked; docs/TRADES.md, "Who trades, and when"). */
const DEADLINE_RUSH = "Managers make almost twice as many trades this week as the week before.";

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
    return `Trades close ${day}. ${DEADLINE_RUSH}`;
  }
  // Sleeper gives only a week: trades stay open through that week's last game.
  const week = league.deadlineWeek;
  if (typeof week !== "number") return null;
  if (league.week > week) return passed;
  return league.week === week
    ? `Trades close after the last game of week ${week}. ${DEADLINE_RUSH}`
    : null;
}

function TeamPicker(props: {
  readonly title: string;
  readonly league: TradeLeagueOut;
  readonly team: TradeTeamOut | undefined;
  readonly exclude: string | null;
  readonly gives: ReadonlySet<string>;
  readonly onTeam: (id: string) => void;
  readonly onGives: (next: ReadonlySet<string>) => void;
  /** Ask for offers for one player; null while ideas aren't shown. */
  readonly onFind: ((player: NamedPlayer) => void) | null;
  readonly named: NamedPlayer | null;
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
      {team?.tendency !== undefined && team.tendency !== null && (
        <p class="otl-note otl-tend">{team.tendency}</p>
      )}
      <ul class="otl-trade-players">
        {(team?.players ?? []).map((p) => (
          <li key={p.playerId} class={gives.has(p.playerId) ? "otl-ticked" : undefined}>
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
            {props.onFind !== null && FINDABLE.has(p.position ?? "") && team !== undefined && (
              <FindButton
                player={p}
                kind={team.mine ? "give" : "get"}
                active={props.named?.playerId === p.playerId}
                onFind={props.onFind}
              />
            )}
          </li>
        ))}
      </ul>
      <p class="otl-note">
        Numbers: expected points over the {plural(league.weeksCounted, "week")} counted.
      </p>
    </fieldset>
  );
}

/** The two teams' player lists side by side. */
function Pickers(props: {
  readonly league: TradeLeagueOut;
  readonly picks: ReturnType<typeof useTradePicks>;
  readonly a: TradeTeamOut | undefined;
  readonly b: TradeTeamOut | undefined;
  readonly onFind: ((player: NamedPlayer) => void) | null;
  readonly named: NamedPlayer | null;
}): JSX.Element {
  const { league, picks, onFind, named } = props;
  return (
    <div class="otl-trade-cols">
      <TeamPicker
        title="Team giving"
        league={league}
        team={props.a}
        exclude={null}
        gives={picks.givesA}
        onTeam={picks.pickA}
        onGives={picks.giveA}
        onFind={onFind}
        named={named}
      />
      <TeamPicker
        title="Trading with"
        league={league}
        team={props.b}
        exclude={picks.teamA}
        gives={picks.givesB}
        onTeam={picks.pickB}
        onGives={picks.giveB}
        onFind={onFind}
        named={named}
      />
    </div>
  );
}

const FINDABLE = new Set(["QB", "RB", "WR", "TE"]);

function FindButton(props: {
  readonly player: TradePlayerOut;
  readonly kind: "get" | "give";
  readonly active: boolean;
  readonly onFind: (player: NamedPlayer) => void;
}): JSX.Element {
  const { player, kind } = props;
  const text = kind === "get" ? "Find offers for him" : "Find a trade for him";
  return (
    <button
      type="button"
      class="otl-find-offers"
      aria-pressed={props.active}
      aria-label={`${text}: ${player.name}`}
      onClick={() => props.onFind({ kind, playerId: player.playerId, name: player.name })}
    >
      {text}
    </button>
  );
}

export function teamName(team: TradeTeamOut): string {
  return `${team.label}${team.mine ? " (you)" : ""} · ${team.record}`;
}

function Result(props: {
  readonly result: LoadedTrade;
  readonly offers: OffersState;
  /** The person's own team when it is the first side of this trade. */
  readonly mine: string | null;
  /** The person's own team, whichever side it is on (null: not known). */
  readonly you: string | null;
}): JSX.Element {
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
  const you = analysis.sides.some((s) => s.teamId === props.you) ? props.you : null;
  return (
    <section ref={shown} class="ots-card" aria-labelledby="otl-trade-result" aria-live="polite">
      <h2 id="otl-trade-result">What this trade changes</h2>
      <p class="otl-trade-confidence">{confidenceLine(analysis, you)}</p>
      <div class="otl-trade-cols">
        {analysis.sides.map((side) => (
          <SideView
            key={side.teamId}
            side={side}
            weeksCounted={analysis.weeksCounted}
            you={side.teamId === you}
          />
        ))}
      </div>
      <p class="otl-note">
        Estimate, not a promise, and not advice on whether to accept. Each team's number is the
        change in its best starting lineup's projected points over weeks {analysis.week} to{" "}
        {analysis.week + analysis.weeksCounted - 1}. The lineup counts players missing games as
        often as their projections say and fills open spots from the waiver wire, so a player who
        would not start for a team adds nothing to it. Playoff odds are not shown. The points shown
        are scaled to what the lineup gap really brought on past trades.{" "}
        {analysis.byesKnown
          ? "Byes are in the numbers (from the season's schedule)."
          : "Byes are missing from the numbers: the season's schedule couldn't be read, so at most next week's bye is known."}
      </p>
      <AnalyzedMarks analysis={analysis} offers={props.offers} mine={props.mine} />
      <p class="otl-note">
        How far to trust it: on 8,116 real Sleeper trades from 2022 to 2025 with a clear winner,
        that weren't used to choose it, this number named the side that gained more 60% of the time.
        It's far from a sure call: injuries and the managers' later moves change a lot.
      </p>
    </section>
  );
}

/** "I offered this" for a trade analyzed here, when it is the person's team giving. */
function AnalyzedMarks(props: {
  readonly analysis: TradeAnalysisOut;
  readonly offers: OffersState;
  readonly mine: string | null;
}): JSX.Element | null {
  const { analysis, mine } = props;
  const [you, them] = analysis.sides;
  if (you === undefined || them === undefined || you.teamId !== mine) return null;
  const weeks = Math.max(analysis.weeksCounted, 1);
  return (
    <MarkButtons
      state={props.offers}
      what={`${names(you.gives)} for ${names(you.gets)}`}
      entry={{
        teamId: them.teamId,
        label: them.label,
        gives: you.gives.map((p) => p.playerId),
        gets: you.gets.map((p) => p.playerId),
        week: analysis.week,
        yourWeekly: Math.round((you.value / weeks) * 10) / 10,
        theirWeekly: Math.round((them.value / weeks) * 10) / 10,
      }}
    />
  );
}

function names(players: readonly TradePlayerOut[]): string {
  return players.length === 0 ? "nothing" : players.map((p) => p.name).join(", ");
}

/** Below this, real trades went the number's way little more often than a coin. */
const COIN_FLIP = 0.55;

/** Below this many points the trade is about even for the person. */
const EVEN_POINTS = 0.5;

/** What the trade does for the person, first: "Good for you: about +12.5 points over 6
 * weeks (+2.1 a week)." */
export function youLine(value: number, weeksCounted: number): string {
  if (Math.abs(value) < EVEN_POINTS) return "About even for you.";
  const weeks = weeksCounted === 1 ? "1 week" : `${weeksCounted} weeks`;
  const each = Math.abs(value / Math.max(weeksCounted, 1)).toFixed(1);
  // Nothing to add when a week rounds to 0.0 (a small total over many weeks).
  const perWeek = Number(each) === 0 ? "" : ` (${value > 0 ? "+" : ""}${each} a week)`;
  return value > 0
    ? `Good for you: about ${signed(value)} points over ${weeks}${perWeek}.`
    : `Costs you about ${Math.abs(value).toFixed(1)} points over ${weeks}${perWeek}.`;
}

/** How sure to be: how often real trades like this one went the way the number says. With
 * `you` (the person's team, when it is in the trade) it starts with what it does for them,
 * and the odds say "the better side", so the gap between the teams is not read as their
 * gain. */
export function confidenceLine(analysis: TradeAnalysisOut, you: string | null = null): string {
  const { confidence } = analysis;
  const percent = `${Math.round(confidence.rate * 100)}%`;
  const mine = analysis.sides.find((side) => side.teamId === you);
  const first = mine === undefined ? "" : `${youLine(mine.value, analysis.weeksCounted)} `;
  if (confidence.rate < COIN_FLIP) {
    return `${first}Close to even. Real trades this close went the way the number said only ${percent} of the time: about a coin flip.`;
  }
  if (mine !== undefined) {
    // Name the side: with both teams gaining, "the better side" could be taken for you.
    const ahead = analysis.sides.find((side) => side.teamId === confidence.favoured);
    const who = mine.teamId === confidence.favoured ? "you" : (ahead?.label ?? "the other team");
    return `${first}In past trades this lopsided, the side ahead (here ${who}) came out ahead ${percent} of the time.`;
  }
  const ahead = analysis.sides.find((side) => side.teamId === confidence.favoured);
  const weeks = analysis.weeksCounted === 1 ? "1 week" : `${analysis.weeksCounted} weeks`;
  return `${ahead?.label ?? "One side"} is ahead by ${confidence.gap.toFixed(0)} points on this number, over ${weeks}. In real trades this lopsided, with about as many weeks left and players moving, the side ahead came out ahead ${percent} of the time.`;
}

function SideView(props: {
  readonly side: TradeSideOut;
  readonly weeksCounted: number;
  /** This side is the person's own team. */
  readonly you: boolean;
}): JSX.Element {
  const { side } = props;
  const tone = side.value > 0.5 ? "otl-up" : side.value < -0.5 ? "otl-down" : "";
  return (
    <div class="otl-trade-side">
      <h3>{props.you ? "You" : side.label}</h3>
      <p>
        {props.you ? "You get " : "Gets "}
        <strong>{names(side.gets)}</strong> for <strong>{names(side.gives)}</strong>
      </p>
      <p class={`otl-trade-delta ${tone}`}>{signed(side.value)} pts</p>
      {side.dropped.length > 0 && (
        <p class="otl-why">Has to drop {names(side.dropped)} to fit the roster.</p>
      )}
      <Starts side={side} weeks={props.weeksCounted} />
      <Weekly side={side} />
    </div>
  );
}

/** Who starts more and who starts less in the team's best lineup, out of the weeks counted. */
function Starts(props: {
  readonly side: TradeSideOut;
  readonly weeks: number;
}): JSX.Element | null {
  const { side, weeks } = props;
  const more = side.starts.filter((s) => s.after > s.before);
  const less = side.starts.filter((s) => s.after < s.before);
  if (more.length === 0 && less.length === 0) return null;
  const of = (share: number): number => Math.round(share * weeks);
  const list = (title: string, rows: readonly StartOut[]): JSX.Element | null =>
    rows.length === 0 ? null : (
      <>
        <h4>{title}</h4>
        <ul class="otl-starts">
          {rows.map((s) => (
            <li key={s.player.playerId}>
              <strong>{s.player.name}</strong>: {of(s.after)} of {weeks} weeks, was {of(s.before)}
            </li>
          ))}
        </ul>
      </>
    );
  return (
    <div class="otl-starts-box">
      {list("Starts more", more)}
      {list("Starts less", less)}
    </div>
  );
}

/** The lineup change in each week counted, as a small bar per week with its number, so
 * the bars need no other text alternative. A week in which a traded player is on bye says so. */
function Weekly(props: { readonly side: TradeSideOut }): JSX.Element | null {
  const { weekly } = props.side;
  if (weekly.length === 0) return null;
  const biggest = Math.max(0.1, ...weekly.map((w) => Math.abs(w.change)));
  return (
    <>
      <h4>Change each week</h4>
      <ol class="otl-weeks">
        {weekly.map((w) => (
          <li key={w.week}>
            <span class="otl-wk">Week {w.week}</span>
            <span class="otl-week-bar" aria-hidden="true">
              <span
                class={w.change >= 0 ? "otl-week-up" : "otl-week-down"}
                style={{ width: `${Math.round((Math.abs(w.change) / biggest) * 100)}%` }}
              />
            </span>
            <span class="otl-wk-n">{signed(w.change)}</span>
            {w.bye.length > 0 && <span class="otl-wk-bye"> bye: {w.bye.join(" and ")}</span>}
          </li>
        ))}
      </ol>
    </>
  );
}

/** The tab: the analyzer for the league chosen on the Waivers tab (Sleeper) or the ESPN
 * league the extension last sent. */
function TradePanel(props: TabProps): JSX.Element {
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
  short: "Trades",
  panel: (props) => (
    <PicturesFrom platform={props.platform}>
      <TradePanel {...props} />
    </PicturesFrom>
  ),
  css: ANALYZER_CSS,
};
