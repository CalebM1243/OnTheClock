/**
 * The trade analyzer: pick players from two teams and see, for each side, one number:
 * the change in its best starting lineup over the rest of the regular season (the playoffs,
 * once it is over), and nothing else (docs/TRADES.md). Playoff odds stay off (not measured).
 * An estimate from projections, not advice; read-only, so nothing is ever proposed or
 * sent on the platform.
 */
import { TRADE_CHART } from "../site/links-to";
import { Icon } from "../site/Icon";
import { takeTradeTeam, takeTradeWish } from "../player/trade-wish";
import { Problem } from "../site/Problem";
import { NeedsKey } from "./NeedsKey";
import { Stale } from "./Stale";
import { PicturesFrom } from "./pics";
import { dayAndTime } from "./move-row";
import { isOld } from "./age";
import type { JSX } from "preact";
import { useEffect, useState, useRef } from "preact/hooks";

import type {
  TradeAnalysisOut,
  TradeIdeaOut,
  TradeLeagueOut,
  TradePlayerOut,
  TradeTeamOut,
} from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import {
  chosenLeague,
  weeklySourceText,
  type LeagueFetch,
  type Platform,
  LOAD_TIMEOUT_MS,
} from "./load";
import type { Go } from "./GoLink";
import { espnOldOf } from "./EspnAgain";
import { NoLeague, useChosenLeague } from "./Moves";
import { More } from "./More";
import { AnswerBar, AnswerBox, useAuto, type Auto } from "./auto-answer";
import { confidenceLine, verdictWords } from "./trade-words";
import { Result } from "./TradeAnswer";
import { TradeEven, type Added } from "./TradeEven";
import { TradeIdeas } from "./TradeIdeas";
import { readKept, tidy, writeKept, type KeptThree, type KeptTrade } from "./trade-kept";
import { ThreeLater } from "./trade-three-later";
import { TradeTeams } from "./TradeTeams";
import { useTeamPicks } from "./use-team-picks";
import { keptIn, type Asked, type Wanted } from "./TradeWants";
import { hasOffers, OffersPanel, useOffers, type OffersState } from "./TradeOffers";
import { TeamCard, teamName } from "./TradePicker";
import {
  analyzeTrade,
  loadTradeLeague,
  signed,
  type LoadedTrade,
  type NamedPlayer,
  type LoadedTradeLeague,
} from "./trade-load";
import { Loading } from "./Loading";
import { dynastyLeague, knownPlay } from "./kind";
import { carryHref, keepNames } from "../core/trade-carry";
import type { LeagueTab, TabProps } from "./types";

export interface TradeAnalyzerProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly username: string | null;
  /** Where the players to keep out of trade ideas are remembered. */
  readonly storage?: TextStore | undefined;
  /** Where the half-made trade is kept; the browser tab's own store when left out. */
  readonly tab?: TextStore | undefined;
  /** A dynasty league: the way to the values that look past this season is offered. */
  readonly dynasty?: boolean;
}

/** One league's analyzer: another league starts afresh, never with this one's trade. */
export function TradeAnalyzer(props: TradeAnalyzerProps): JSX.Element {
  return <LeagueAnalyzer key={`${props.platform}:${props.leagueId}`} {...props} />;
}

function LeagueAnalyzer(props: TradeAnalyzerProps): JSX.Element {
  const { serverUrl, fetch, token, platform, leagueId, username } = props;
  const [loaded, setLoaded] = useState<LoadedTradeLeague | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    const read = loadTradeLeague(
      fetch,
      serverUrl,
      token,
      platform,
      leagueId,
      username,
      LOAD_TIMEOUT_MS,
      false,
      true,
    );
    void read.then((r) => {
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
    return (
      <TradeProblem
        problem={loaded}
        leagueId={props.leagueId}
        onRetry={() => setAttempt((n) => n + 1)}
      />
    );
  }
  return <TradeBuilder {...props} league={loaded.league} />;
}

function TradeProblem(props: {
  readonly problem: Exclude<LoadedTradeLeague, { kind: "ok" }>;
  readonly leagueId: string;
  readonly onRetry: () => void;
}): JSX.Element {
  if (props.problem.kind === "over") {
    return <Stale message={props.problem.message} over />;
  }
  if (props.problem.kind === "needs-key") return <NeedsKey wrongKey={props.problem.wrongKey} />;
  const message = props.problem.message;
  if (props.problem.kind === "problem" && props.problem.waiting === true) {
    return <Stale message={message} />;
  }
  if (espnOldOf(message) !== null) {
    return <Stale message={message} leagueId={props.leagueId} onAgain={props.onRetry} />;
  }
  return <Problem page what="your league's teams" message={message} onRetry={props.onRetry} />;
}

/** The other side's team by default: the first team that isn't `teamId`. */
function otherTeam(league: TradeLeagueOut, teamId: string): string {
  return league.teams.find((t) => t.teamId !== teamId)?.teamId ?? teamId;
}

/** A trade as it is sent to be checked. */
interface TradeAsked {
  readonly teamA: string;
  readonly teamB: string;
  readonly aGives: string[];
  readonly bGives: string[];
}

/** A player or team asked for from elsewhere on the site, taken once. */
function takeAsked(league: TradeLeagueOut, mine: string) {
  const named = takeTradeWish();
  const asked = takeTradeTeam();
  const found = league.teams.some((t) => t.teamId === asked && asked !== mine);
  return { named, team: found ? asked : null };
}

/** What the builder opens with: what was asked for from elsewhere always wins over the
 * trade kept in this tab. */
function opening(props: TradeAnalyzerProps & { readonly league: TradeLeagueOut }) {
  const { league } = props;
  const mine = (league.teams.find((t) => t.mine) ?? league.teams[0])?.teamId ?? "";
  const { named, team } = takeAsked(league, mine);
  const kept = named === null && team === null ? keptFor(props) : null;
  return {
    named,
    removed: kept?.removed ?? null,
    ...sidesOf(league, mine, kept?.trade, team),
    ...shownFirst(named, kept?.trade),
  };
}

/** The view to open on, what to ask again, and the third team. */
function shownFirst(named: NamedPlayer | null, kept: KeptTrade | undefined) {
  return {
    view: kept?.view ?? (named === null ? ("check" as const) : ("find" as const)),
    // With a third team open, the two-team check isn't what was asked.
    checked: kept?.checked === true && kept.three === undefined,
    three: kept?.three ?? null,
  };
}

/** This tab's trade for the league, as far as it is still true. */
function keptFor(props: TradeAnalyzerProps & { readonly league: TradeLeagueOut }) {
  const found = readKept(tabStore(props), `${props.platform}:${props.leagueId}`);
  return found === null ? null : tidy(found, props.league);
}

/** The two teams and their picks to begin with. */
function sidesOf(
  league: TradeLeagueOut,
  mine: string,
  kept: KeptTrade | undefined,
  asked: string | null,
) {
  const teamA = kept === undefined || kept.teamA === "" ? mine : kept.teamA;
  const other = asked ?? kept?.teamB ?? "";
  return {
    teamA,
    teamB: other !== "" && other !== teamA ? other : otherTeam(league, teamA),
    givesA: kept?.givesA ?? [],
    givesB: kept?.givesB ?? [],
  };
}

function useStart(props: TradeAnalyzerProps & { readonly league: TradeLeagueOut }) {
  return useState(() => opening(props))[0];
}

type Start = ReturnType<typeof useStart>;

/** Where the half-made trade is kept: this browser tab. */
function tabStore(props: TradeAnalyzerProps): TextStore | undefined {
  if (props.tab !== undefined) return props.tab;
  try {
    return typeof sessionStorage === "undefined" ? undefined : sessionStorage;
  } catch {
    return undefined;
  }
}

/** The two teams and the players each would give; changing any of it clears the
 * shown result (`onChange`). */
function useTradePicks(league: TradeLeagueOut, start: Start, onChange: () => void) {
  const mine = league.teams.find((t) => t.mine) ?? league.teams[0];
  const [teamA, setTeamA] = useState(start.teamA);
  const [teamB, setTeamB] = useState(start.teamB);
  const [givesA, setGivesA] = useState<ReadonlySet<string>>(new Set(start.givesA));
  const [givesB, setGivesB] = useState<ReadonlySet<string>>(new Set(start.givesB));
  const [filled, setFilled] = useState(0);
  return {
    teamA,
    teamB,
    givesA,
    givesB,
    /** How many times a suggested trade has filled the two sides. */
    filled,
    pickA: (id: string): void => {
      setTeamA(id);
      setGivesA(new Set());
      if (id === teamB) {
        setTeamB(otherTeam(league, id));
        setGivesB(new Set());
      }
      onChange();
    },
    /** Both sides of a trade picked elsewhere: yours first. Returns them, to be checked. */
    fill: (teamId: string, aGives: string[], bGives: string[]): TradeAsked => {
      const trade = { teamA: mine?.teamId ?? "", teamB: teamId, aGives, bGives };
      setTeamA(trade.teamA);
      setTeamB(trade.teamB);
      setGivesA(new Set(trade.aGives));
      setGivesB(new Set(trade.bGives));
      setFilled((n) => n + 1);
      onChange();
      return trade;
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
    /** A player of any other team for "You get": his team and him, "You give" kept. */
    take: (id: string, playerId: string): void => {
      setTeamB(id);
      setGivesB(new Set([playerId]));
      onChange();
    },
    giveB: (next: ReadonlySet<string>): void => {
      setGivesB(next);
      onChange();
    },
    /** Both sides at once: "Start over" and its Undo. */
    giveBoth: (a: ReadonlySet<string>, b: ReadonlySet<string>): void => {
      setGivesA(a);
      setGivesB(b);
      // Put back: the rosters close again, as after a suggested trade.
      if (a.size + b.size > 0) setFilled((n) => n + 1);
      onChange();
    },
  };
}

/** The answer under the two sides, once there is one. */
function Answer(props: {
  readonly closer: (analysis: TradeAnalysisOut, you: string | null) => JSX.Element;
  readonly answer: Auto<LoadedTrade>;
  readonly offers: OffersState;
  readonly a: TradeTeamOut | undefined;
  readonly league: TradeLeagueOut;
  readonly go: Go;
  readonly onFind: ((player: NamedPlayer) => void) | null;
  readonly idea: TradeIdeaOut | null;
}): JSX.Element {
  const { a, answer } = props;
  const { result, fresh } = answer;
  const you = props.league.teams.find((t) => t.mine)?.teamId ?? null;
  return (
    <AnswerBox stale={!fresh} said={fresh ? saidOf(result, you) : ""}>
      {result === null ? null : (
        <Result
          result={result}
          bring={answer.bring}
          offers={props.offers}
          // With trades switched off there is nowhere to send one.
          mine={a?.mine === true && props.league.tradesOff !== true ? a.teamId : null}
          you={you}
          go={props.go}
          onFind={props.onFind}
          closer={props.closer}
          closed={closedWhy(props.league) !== null}
          idea={props.idea}
        />
      )}
    </AnswerBox>
  );
}

/** The answer in a sentence, for a screen reader; "" for a failure, which alerts itself. */
function saidOf(result: LoadedTrade | null, you: string | null): string {
  if (result === null || result.kind !== "ok") return "";
  const { analysis } = result;
  const side = analysis.sides.find((s) => s.teamId === you);
  if (side === undefined) return confidenceLine(analysis);
  return `${verdictWords(side.value)}: ${perWeek(side.value, analysis.weeksCounted)}.`;
}

const perWeek = (total: number, weeks: number): string =>
  `${signed(total / Math.max(weeks, 1))} a week`;

/** What the bar says beside the players: the person's number, or why there is none yet. */
function barFigure(league: TradeLeagueOut, answer: Auto<LoadedTrade>): string {
  if (!answer.fresh) return "Checking…";
  if (answer.result?.kind !== "ok") return "Not checked";
  const { analysis } = answer.result;
  if (analysis.sides.some((s) => s.gets.some((p) => p.unrated === true))) return "Not judged";
  const mine = league.teams.find((t) => t.mine)?.teamId;
  const side = analysis.sides.find((s) => s.teamId === mine) ?? analysis.sides[0];
  if (side === undefined) return "";
  const who = side.teamId === mine ? "" : `${side.label} `;
  return `${who}${perWeek(side.value, analysis.weeksCounted)}`;
}

type View = "check" | "find" | "teams";

/** The view shown: one that isn't offered here gives way to the check. */
function useView(canFind: boolean, canTeams: boolean, start: View) {
  const [chosen, setView] = useState<View>(start);
  const offered = chosen === "check" || (chosen === "find" ? canFind : canTeams);
  return [offered ? chosen : "check", setView] as const;
}

/** Whether "Teams" is offered: where the ideas are, and in a league that keeps its players
 * until the deadline. Never in best ball or guillotine, nor on Yahoo (no strengths). */
function teamsOffered(
  props: TradeAnalyzerProps & { readonly league: TradeLeagueOut },
  canFind: boolean,
) {
  const { league, platform } = props;
  if (platform === "yahoo" || !league.teams.some((t) => t.mine)) return false;
  const play = props.storage && knownPlay({ storage: props.storage, platform });
  if (play === "best" || play === "guillotine") return false;
  if (canFind) return true;
  const open = league.tradesOff !== true && deadlineNotice(league, Date.now()) !== DEADLINE_PASSED;
  return league.keepsPlayers && open;
}

/** Whether this league can have trade ideas, as far as its own answer tells: not where
 * players are kept, nor after the deadline or with trades switched off. The last weeks of a season say so only once
 * the ideas are opened. */
function ideasOffered(league: TradeLeagueOut, now: number): boolean {
  if (league.keepsPlayers || league.tradesOff === true) return false;
  return deadlineNotice(league, now) !== DEADLINE_PASSED;
}

/** Which of the two views is shown, the person's offers, and whether the ideas have been
 * asked for: they are worked out only once the person opens them (the heaviest read of the
 * League pages). A league that gets none says so then, and only the check is left. */
function useFind(props: TradeAnalyzerProps & { readonly league: TradeLeagueOut }, start: Start) {
  const mine = props.league.teams.find((t) => t.mine);
  const [named, setNamed] = useState<NamedPlayer | null>(start.named);
  const [canFind, setCanFind] = useState(
    mine !== undefined && ideasOffered(props.league, Date.now()),
  );
  const canTeams = teamsOffered(props, canFind);
  const [view, setView] = useView(canFind, canTeams, start.view);
  const [asks, setAsks] = useState<Asked>(null);
  const [opened, setOpened] = useState(view === "find");
  if (view === "find" && !opened) setOpened(true);
  // The ideas bring the person's marked offers with them; until then they are read alone.
  const offers = useOffers(props, opened ? null : (mine?.teamId ?? null));
  // The row under the two sides leaves with the view: focus goes on to the ideas.
  const toIdeas = useRef(false);
  useEffect(() => {
    if (view !== "find" || !toIdeas.current) return;
    toIdeas.current = false;
    document.getElementById("otl-ideas-title")?.focus();
  }, [view]);
  const openIdeas = (): void => {
    toIdeas.current = true;
    setView("find");
  };
  /** The ideas, narrowed to a position asked for on "Teams". */
  const ideasFor = (wants: Wanted | null): void => {
    setNamed(null);
    setAsks({ wants });
    openIdeas();
  };
  /** Offers for one player: the ideas view, asked for him. */
  const offersFor = (player: NamedPlayer): void => {
    setNamed(player);
    setView("find");
  };
  return {
    mine,
    named,
    setNamed,
    offersFor,
    canFind,
    setCanFind,
    canTeams,
    asks,
    ideasFor,
    view,
    setView,
    openIdeas,
    opened,
    offers,
  };
}

/** The two sides, and the server's answer about them, which comes by itself once both
 * have a player. */
function useCheck(props: TradeAnalyzerProps & { readonly league: TradeLeagueOut }, start: Start) {
  const { league } = props;
  const [added, setAdded] = useState<Added | null>(null);
  const [cleared, setCleared] = useState<Sides | null>(null);
  const picks = useTradePicks(league, start, () => {
    setAdded(null);
    setCleared(null);
  });
  // With a third team open the two-team question isn't the one being asked.
  const [paused, setPaused] = useState(start.three !== null);
  const ready = !paused && picks.givesA.size > 0 && picks.givesB.size > 0;
  const trade: TradeAsked = {
    teamA: picks.teamA,
    teamB: picks.teamB,
    aGives: [...picks.givesA].sort(),
    bGives: [...picks.givesB].sort(),
  };
  const answer = useAuto<LoadedTrade & { readonly trade?: TradeAsked }>(
    ready ? JSON.stringify(trade) : null,
    async () => {
      const { fetch, serverUrl, token, platform, leagueId } = props;
      const got = await analyzeTrade(fetch, serverUrl, token, platform, leagueId, trade);
      return { ...got, trade };
    },
  );
  /** The players of the answer on the page. */
  const asked = answer.result?.trade ?? null;
  /** One tap on an idea: its two sides are filled in and checked. */
  /** The idea last tapped, to say why its check differs. */
  const [from, setFrom] = useState<TradeIdeaOut | null>(null);
  const openSides = (teamId: string, gives: string[], gets: string[]): void => {
    setFrom(null);
    answer.hurry();
    picks.fill(teamId, gives, gets);
  };
  const open = (idea: TradeIdeaOut): void => {
    const ids = (players: readonly TradePlayerOut[]) => players.map((p) => p.playerId);
    openSides(idea.teamId, ids(idea.gives), ids(idea.gets));
    setFrom(idea);
  };
  /** Empties both sides; Undo puts them back. */
  const startOver = (): void => {
    const was = { a: picks.givesA, b: picks.givesB };
    picks.giveBoth(new Set(), new Set());
    setCleared(was);
  };
  const undo = (): void => {
    if (cleared !== null) picks.giveBoth(cleared.a, cleared.b);
  };
  const answered = answer.fresh && answer.result?.kind === "ok";
  const picked = ready ? pickedLine(league, picks) : null;
  /** Puts a player into the checked trade, or takes him out again, and checks it. */
  const change = (player: Added, add: boolean): void => {
    if (asked === null) return;
    const first = player.teamId === asked.teamA;
    const ids = new Set(first ? asked.aGives : asked.bGives);
    if (add) ids.add(player.playerId);
    else ids.delete(player.playerId);
    answer.hurry();
    (first ? picks.giveA : picks.giveB)(ids);
    setAdded(add ? player : null);
  };
  const over = { cleared: cleared !== null, startOver, undo };
  return {
    idea: from !== null && isIdea(from, asked) ? from : null,
    picks,
    answer,
    setPaused,
    open,
    openSides,
    picked,
    asked,
    added,
    change,
    over,
    answered,
  };
}

/** Whether the checked trade is still the idea's own. */
function isIdea(idea: TradeIdeaOut, asked: TradeAsked | null): boolean {
  const same = (players: readonly TradePlayerOut[], given: readonly string[]): boolean =>
    players.length === given.length && players.every((p) => given.includes(p.playerId));
  return (
    asked !== null &&
    asked.teamB === idea.teamId &&
    same(idea.gives, asked.aGives) &&
    same(idea.gets, asked.bGives)
  );
}

interface Sides {
  readonly a: ReadonlySet<string>;
  readonly b: ReadonlySet<string>;
}

/** Writes the trade down as it changes. */
function useKept(
  props: TradeAnalyzerProps & { readonly league: TradeLeagueOut },
  view: View,
  checking: ReturnType<typeof useCheck>,
  start: Start,
  three: KeptThree | null,
): void {
  const { picks, answered } = checking;
  // While a check that was answered before is asked for again, it still counts as answered.
  const checked = answered || (start.checked && !checking.answer.fresh);
  useEffect(() => {
    writeKept(tabStore(props), `${props.platform}:${props.leagueId}`, {
      teamA: picks.teamA,
      teamB: picks.teamB,
      givesA: [...picks.givesA],
      givesB: [...picks.givesB],
      view,
      checked,
      three: three ?? undefined,
    });
  }, [picks.teamA, picks.teamB, picks.givesA, picks.givesB, view, checked, three]);
}

/** Each of the two buttons goes as it is pressed: the keyboard's place moves to the other. */
function toOther(press: () => void): void {
  press();
  requestAnimationFrame(() =>
    document.querySelector<HTMLElement>(".otl-start-over button")?.focus(),
  );
}

/** A quiet way to empty both sides, and its Undo. */
function StartOver(props: {
  readonly over: ReturnType<typeof useCheck>["over"];
  readonly nothing: boolean;
  readonly removed: string | null;
}): JSX.Element {
  const { over, nothing } = props;
  return (
    <div class="otl-start-over" aria-live="polite">
      {props.removed !== null && !over.cleared && !nothing && <p>{props.removed}</p>}
      {over.cleared && (
        <p>
          Trade cleared.{" "}
          <button type="button" class="otl-loss-find" onClick={() => toOther(over.undo)}>
            Undo
          </button>
        </p>
      )}
      {!nothing && (
        <button type="button" class="otl-loss-find" onClick={() => toOther(over.startOver)}>
          Start over
        </button>
      )}
    </div>
  );
}

/** The third team of a three-team trade (Sleeper only), and "Start over" for all three. */
function useThird(
  props: TradeAnalyzerProps & { readonly league: TradeLeagueOut },
  start: Start,
  checking: ReturnType<typeof useCheck>,
) {
  const { league, platform } = props;
  const [three, setThree] = useState<KeptThree | null>(start.three);
  const tapped = useRef(false);
  const [cleared, setCleared] = useState<readonly string[]>([]);
  const { picks, over } = checking;
  useEffect(() => {
    checking.setPaused(three !== null);
  }, [three !== null]);
  const open = (): void => {
    const free = league.teams.find((t) => ![picks.teamA, picks.teamB].includes(t.teamId));
    tapped.current = true;
    setThree({ teamC: free?.teamId ?? "", givesC: [], to: {}, checked: false });
  };
  const close = (): void => {
    setThree(null);
    // The keyboard goes back to where the third team was added.
    requestAnimationFrame(() => document.querySelector<HTMLElement>("[data-third]")?.focus());
  };
  const offered = platform === "sleeper" && league.teams.length >= 3;
  return {
    three: offered ? three : null,
    setThree,
    takeFocus: tapped.current,
    open: offered ? open : null,
    close: (): void => {
      if (three !== null) close();
    },
    over: {
      cleared: over.cleared,
      startOver: (): void => {
        setCleared(three?.givesC ?? []);
        if (three !== null) setThree({ ...three, givesC: [], checked: false });
        over.startOver();
      },
      undo: (): void => {
        if (three !== null) setThree({ ...three, givesC: cleared });
        over.undo();
      },
    },
  };
}

/** The bar over the answer, once each side has a player. */
function barFor(league: TradeLeagueOut, checking: ReturnType<typeof useCheck>): JSX.Element | null {
  const { picked, answer } = checking;
  if (picked === null) return null;
  const failed = answer.fresh && answer.result?.kind === "problem";
  return (
    <AnswerBar
      line={picked}
      figure={barFigure(league, answer)}
      again={failed ? answer.again : null}
    />
  );
}

/** "Check a trade": the sides, two or three, and under two of them the answer. */
function CheckView(
  props: TradeAnalyzerProps & {
    readonly league: TradeLeagueOut;
    readonly find: ReturnType<typeof useFind>;
    readonly checking: ReturnType<typeof useCheck>;
    readonly third: ReturnType<typeof useThird>;
    readonly start: Start;
    readonly teams: Teams;
  },
): JSX.Element {
  const { league, find, checking, third, start, teams } = props;
  const { view, canFind, canTeams, mine } = find;
  const { picks, answer } = checking;
  const wide = useWide();
  const a = league.teams.find((t) => t.teamId === picks.teamA);
  const b = league.teams.find((t) => t.teamId === picks.teamB);
  const nothing = picks.givesA.size + picks.givesB.size + (third.three?.givesC.length ?? 0) === 0;
  const findFor = canFind ? find.offersFor : null;
  return (
    <>
      <div hidden={view !== "check"}>
        <BackToTeams teams={teams} league={league} onBack={() => find.setView("teams")} />
        <StartOver over={third.over} nothing={nothing} removed={start.removed} />
        {third.three !== null ? (
          <ThreeLater
            league={league}
            from={props}
            picks={picks}
            three={third.three}
            onThree={third.setThree}
            onRemove={third.close}
            takeFocus={third.takeFocus}
          />
        ) : (
          <AnalyzerCards
            league={league}
            picks={picks}
            a={a}
            b={b}
            walls={{
              first: mine !== undefined,
              second: mine !== undefined && (wide || teams.came === "asked"),
              nothing,
            }}
            theirsFirst={teams.came === "asked" && !wide}
            onFind={findFor}
            onIdeas={canFind && nothing ? find.openIdeas : null}
            onTeams={canTeams && picks.givesB.size === 0 ? () => showTeams(find.setView) : null}
            named={find.named}
            bar={barFor(league, checking)}
            onThird={third.open}
          />
        )}
      </div>
      {view === "check" && third.three === null && (
        <>
          <Answer
            answer={answer}
            offers={find.offers}
            a={a}
            league={league}
            go={{ platform: props.platform, leagueId: props.leagueId }}
            onFind={findFor}
            closer={closerFor(props, checking)}
            idea={checking.idea}
          />
          {answer.result === null && <HowValued three={third.open !== null} />}
        </>
      )}
    </>
  );
}

/** A check begun from "Teams": that team chosen beside yours, and no players. */
function beginWith(picks: ReturnType<typeof useTradePicks>, mine: string, teamId: string): void {
  picks.pickA(mine);
  picks.pickB(teamId);
  requestAnimationFrame(() => document.getElementById("otl-side-you-get")?.focus());
}

/** To "Teams" from under an empty side. That button goes with its view, so the keyboard's
 * place moves to the chosen view's button. */
function showTeams(setView: (view: View) => void): void {
  setView("teams");
  requestAnimationFrame(() =>
    document.querySelector<HTMLElement>('[aria-label="Trades"] [aria-pressed="true"]')?.focus(),
  );
}

function TradeBuilder(props: TradeAnalyzerProps & { readonly league: TradeLeagueOut }) {
  const { league } = props;
  const start = useStart(props);
  const find = useFind(props, start);
  const { view, canFind, canTeams, offers } = find;
  const checking = useCheck(props, start);
  const third = useThird(props, start, checking);
  useKept(props, view, checking, start, third.three);
  const { open } = checking;
  const teams = useTeams();
  return (
    <>
      <Switch view={view} find={canFind} teams={canTeams} onPick={find.setView} />
      <Notes
        league={league}
        platform={props.platform}
        dynasty={props.dynasty === true}
        picks={checking.picks}
      />
      {find.opened && (
        <div hidden={view !== "find" && canFind}>
          <Suggestions
            {...props}
            onFill={(idea) => {
              third.close();
              open(idea);
              find.setView("check");
            }}
            offers={offers}
            named={find.named}
            asks={find.asks}
            onUnname={() => find.setNamed(null)}
            onAvailable={find.setCanFind}
          />
        </div>
      )}
      <LoneOffers shown={!find.opened && !canFind} offers={offers} />
      <CheckView
        {...props}
        find={find}
        checking={checking}
        third={third}
        start={start}
        teams={teams}
      />
      <TeamsView {...props} find={find} checking={checking} teams={teams} onLeave={third.close} />
      {/* Rows 16 px apart: each link reaches 8 px past its words for a finger. */}
      <p class="otl-note" style="display: flex; flex-wrap: wrap; gap: 16px 24px">
        <a class="ots-asked" href={TRADE_CHART}>
          Trade values
        </a>
      </p>
    </>
  );
}

/** On a phone, opening one side's roster folds the other's once it is done. */
function usePhoneFold() {
  const wide = useWide();
  const [first, setFirst] = useState(0);
  const [second, setSecond] = useState(0);
  return {
    first,
    second,
    openedFirst: wide ? undefined : (): void => setSecond((n) => n + 1),
    openedSecond: wide ? undefined : (): void => setFirst((n) => n + 1),
  };
}

/** Whether there is room for both rosters side by side (the two columns' own width). */
function useWide(): boolean {
  const [wide] = useState(
    () => typeof matchMedia === "function" && matchMedia("(min-width: 700px)").matches,
  );
  return wide;
}

/** An ESPN league's teams are as they were at the last visit, a week old or not: said once
 * that is a day back; "" otherwise. */
export function espnTradeVisit(league: TradeLeagueOut, platform: Platform, now: number): string {
  const at = league.projectionsAt;
  if (platform !== "espn" || at === null || !isOld(at, now, 24)) return "";
  return `Teams and records are from your last visit to ESPN (${dayAndTime(at)}).`;
}

/** Above the sides: where the numbers come from, and the trade deadline when it is near. */
function Notes(props: {
  readonly league: TradeLeagueOut;
  readonly platform: Platform;
  readonly dynasty: boolean;
  readonly picks: ReturnType<typeof useTradePicks>;
}): JSX.Element {
  const deadline = deadlineNotice(props.league, Date.now());
  const sourceLine = weeklySourceText(props.league.weeklySource);
  const visit = espnTradeVisit(props.league, props.platform, Date.now());
  return (
    <div class="otl-trade-notes">
      {visit !== "" && <p>{visit}</p>}
      {(props.league.notes ?? []).map((note) => (
        <p key={note}>{note}</p>
      ))}
      {sourceLine !== "" && <p>{sourceLine}</p>}
      {deadline !== null && <p role="status">{deadline}</p>}
      {props.league.keepsPlayers && (
        <p>
          This league keeps its players. This counts this season only.
          {props.dynasty && (
            <>
              {" "}
              <DynastyLink league={props.league} picks={props.picks} />
            </>
          )}
        </p>
      )}
    </div>
  );
}

/** To Dynasty values, with the picked trade where it is your own (#3200). */
function DynastyLink(props: {
  readonly league: TradeLeagueOut;
  readonly picks: ReturnType<typeof useTradePicks>;
}): JSX.Element {
  const { league, picks } = props;
  const of = (teamId: string, ids: ReadonlySet<string>): TradePlayerOut[] =>
    league.teams.find((t) => t.teamId === teamId)?.players.filter((p) => ids.has(p.playerId)) ?? [];
  const mine = league.teams.some((t) => t.mine && t.teamId === picks.teamA);
  const give = mine ? of(picks.teamA, picks.givesA) : [];
  const get = mine ? of(picks.teamB, picks.givesB) : [];
  useEffect(() => keepNames(() => sessionStorage, [...give, ...get]));
  return <a href={carryHref(give, get)}>Check it with dynasty values</a>;
}

/** The views: checking a trade, the ideas, and every team's spots. */
function Switch(props: {
  readonly view: View;
  readonly find: boolean;
  readonly teams: boolean;
  readonly onPick: (view: View) => void;
}): JSX.Element | null {
  // Only the check is offered: nothing to switch.
  if (!props.find && !props.teams) return null;
  const views = [
    ["check", "Check a trade", true],
    ["find", "Find a trade", props.find],
    ["teams", "Teams", props.teams],
  ] as const;
  return (
    <div class="ot-seg" role="group" aria-label="Trades">
      {views
        .filter(([, , offered]) => offered)
        .map(([id, label]) => (
          <button
            key={id}
            type="button"
            aria-pressed={props.view === id}
            onClick={() => props.onPick(id)}
          >
            {label}
          </button>
        ))}
    </div>
  );
}

/** "Closer to even" under a lopsided answer; nothing once trades have closed. */
function closerFor(
  props: TradeAnalyzerProps & { readonly league: TradeLeagueOut },
  checking: ReturnType<typeof useCheck>,
) {
  return (analysis: TradeAnalysisOut, you: string | null): JSX.Element => {
    const { asked, added, change } = checking;
    const closed =
      props.league.tradesOff === true ||
      deadlineNotice(props.league, Date.now()) === DEADLINE_PASSED;
    if (asked === null || closed || props.platform === "yahoo") return <></>;
    return (
      <TradeEven
        from={props}
        asked={asked}
        analysis={analysis}
        you={you}
        keep={keptIn(props.storage, `${props.platform}:${props.leagueId}`)}
        added={added}
        onAdd={(player) => change(player, true)}
        onUndo={() => added !== null && change(added, false)}
      />
    );
  };
}

/** No ideas here: the person's open offers still need their answers. */
function LoneOffers(props: {
  readonly shown: boolean;
  readonly offers: OffersState;
}): JSX.Element | null {
  if (!props.shown || !hasOffers(props.offers)) return null;
  return (
    <div aria-live="polite">
      <OffersPanel state={props.offers} />
    </div>
  );
}

/** How the check was come to from "Teams": with players picked there (the way back is
 * offered), or with only the team (both rosters show, theirs first). */
function useTeams() {
  const picks = useTeamPicks();
  const [came, setCame] = useState<"picked" | "asked" | null>(null);
  return { picks, came, setCame };
}

type Teams = ReturnType<typeof useTeams>;

/** Why no trade can be made in this league now, or null. */
function closedWhy(league: TradeLeagueOut): string | null {
  if (league.tradesOff === true) return "Your league has trades switched off.";
  return deadlineNotice(league, Date.now()) === DEADLINE_PASSED ? DEADLINE_PASSED : null;
}

/** Back to the players picked on "Teams", which are still ticked there. */
function BackToTeams(props: {
  readonly teams: Teams;
  readonly league: TradeLeagueOut;
  readonly onBack: () => void;
}): JSX.Element | null {
  const { came, picks } = props.teams;
  const team = props.league.teams.find((t) => t.teamId === picks.opened);
  if (came !== "picked" || team === undefined) return null;
  return (
    <button type="button" class="otl-loss-find" onClick={props.onBack}>
      Back to {team.label}'s players
    </button>
  );
}

/** "Teams", while it is the view shown. */
function TeamsView(
  props: TradeAnalyzerProps & {
    readonly league: TradeLeagueOut;
    readonly find: ReturnType<typeof useFind>;
    readonly checking: ReturnType<typeof useCheck>;
    readonly teams: Teams;
    readonly onLeave: () => void;
  },
): JSX.Element | null {
  const { find, checking, teams, onLeave } = props;
  if (find.view !== "teams") return null;
  const toCheck = (came: "picked" | "asked"): void => {
    onLeave();
    teams.setCame(came);
    find.setView("check");
  };
  return (
    <TradeTeams
      {...props}
      picks={teams.picks}
      closed={closedWhy(props.league)}
      onCheck={(teamId) => {
        toCheck("asked");
        beginWith(checking.picks, find.mine?.teamId ?? "", teamId);
      }}
      onPicked={(teamId, mine, theirs) => {
        toCheck("picked");
        checking.openSides(teamId, mine, theirs);
      }}
      onFind={find.canFind ? find.ideasFor : null}
    />
  );
}

/** What a side with nobody chosen says: how to begin, then what is still missing. */
function hintFor(side: "give" | "get", mine: boolean, nothing: boolean): string | undefined {
  if (!nothing) return mine ? `Now pick who you'd ${side}` : "Now pick who this team gives";
  return mine && side === "get" ? "Pick who you'd give, then who you'd get" : undefined;
}

/** The two sides of the trade and the bar over its answer. */
function AnalyzerCards(props: {
  readonly league: TradeLeagueOut;
  readonly picks: ReturnType<typeof useTradePicks>;
  readonly a: TradeTeamOut | undefined;
  readonly b: TradeTeamOut | undefined;
  /** Which sides show their roster from the start, while nothing is chosen. */
  readonly walls: {
    readonly first: boolean;
    readonly second: boolean;
    readonly nothing: boolean;
  };
  readonly onFind: ((player: NamedPlayer) => void) | null;
  /** On a phone, after "Check a trade with them": their roster comes first. */
  readonly theirsFirst: boolean;
  /** The way to the ideas, while nothing is chosen; null where there is none to show. */
  readonly onIdeas: (() => void) | null;
  /** The way to "Teams", beside the ideas or in the second side while that is empty; null where there is none. */
  readonly onTeams: (() => void) | null;
  readonly named: NamedPlayer | null;
  /** What is picked and its number, once each side has a player. */
  readonly bar: JSX.Element | null;
  /** Opens a third side; null where there is none to open. */
  readonly onThird: (() => void) | null;
}): JSX.Element {
  const { league, picks, walls, onFind, onIdeas, onTeams, named, a, b } = props;
  const mine = a?.mine === true;
  const fold = usePhoneFold();
  const sides = [
    <TeamCard
      key="give"
      first
      fold={fold.first}
      onOpen={fold.openedFirst}
      fromStart={walls.first}
      nothing={walls.nothing}
      filled={picks.filled}
      hint={hintFor("give", mine, walls.nothing)}
      title={mine ? "You give" : "Team giving"}
      league={league}
      team={a}
      exclude={null}
      gives={picks.givesA}
      onTeam={picks.pickA}
      onGives={picks.giveA}
      onFind={onFind}
      named={named}
    />,
    <TeamCard
      key="get"
      title={mine ? "You get" : "Trading with"}
      fold={fold.second}
      onOpen={fold.openedSecond}
      fromStart={walls.second}
      nothing={walls.nothing}
      filled={picks.filled}
      hint={hintFor("get", mine, walls.nothing)}
      league={league}
      team={b}
      exclude={picks.teamA}
      gives={picks.givesB}
      onTeam={picks.pickB}
      onGives={picks.giveB}
      onTake={picks.take}
      onAsk={onIdeas === null ? onTeams : null}
      onFind={onFind}
      named={named}
    />,
  ];
  if (props.theirsFirst) sides.reverse();
  return (
    <div class="otl-analyzer" data-analyzer>
      <div class="otl-trade-cols">{sides}</div>
      {props.onThird !== null && (
        <button type="button" class="otl-loss-find otl-third" data-third onClick={props.onThird}>
          Add a third team
        </button>
      )}
      {onIdeas !== null && <NotSure onIdeas={onIdeas} onTeams={onTeams} />}
      {props.bar}
    </div>
  );
}

/** While nothing is chosen: the ways to an idea, in one place. */
function NotSure(props: {
  readonly onIdeas: () => void;
  readonly onTeams: (() => void) | null;
}): JSX.Element {
  return (
    <div class="otl-not-sure">
      <button type="button" class="otl-find-row" onClick={props.onIdeas}>
        <span>Not sure? See trades worth offering</span>
        <Icon name="chevron-right" />
      </button>
      {props.onTeams !== null && (
        <button type="button" class="otl-find-row" onClick={props.onTeams}>
          <span>See what each team needs</span>
          <Icon name="chevron-right" />
        </button>
      )}
    </div>
  );
}

/** The explanation, folded at the end. */
function HowValued(props: { readonly three: boolean }): JSX.Element {
  return (
    <More label="How trades are valued">
      <p class="otl-team-sub">
        Pick the players each team would give. You'll see, for each team, how many projected points
        the trade adds or costs it in the weeks left of the regular season, or in the playoffs once
        they start. It's an estimate from this week's projections, and nothing is sent to your
        league.{props.three ? " A Sleeper trade between three teams can be checked too." : ""}
      </p>
    </More>
  );
}

/** The trades worth offering, for a league where the person's team is known.
 * Opening one fills the analyzer and checks it. */
function Suggestions(
  props: TradeAnalyzerProps & {
    readonly league: TradeLeagueOut;
    readonly onFill: (idea: TradeIdeaOut) => void;
    readonly offers: OffersState;
    readonly named: NamedPlayer | null;
    readonly asks: Asked;
    readonly onUnname: () => void;
    readonly onAvailable: (available: boolean) => void;
  },
): JSX.Element | null {
  const mine = props.league.teams.find((t) => t.mine);
  if (mine === undefined) return null;
  const { serverUrl, fetch, token, platform, leagueId, onFill } = props;
  return (
    <TradeIdeas
      serverUrl={serverUrl}
      fetch={fetch}
      token={token}
      platform={platform}
      leagueId={leagueId}
      teamId={mine.teamId}
      league={props.league}
      storage={props.storage}
      onOpen={onFill}
      offers={props.offers}
      named={props.named}
      asks={props.asks}
      onUnname={props.onUnname}
      onAvailable={props.onAvailable}
    />
  );
}

/** What is picked, for the bar over the answer: "Hubbard for Walker III".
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
  const words = `${given(a, picks.givesA)} for ${given(b, picks.givesB)}`;
  return a.mine ? words : `${a.label}: ${words}`;
}

export const DEADLINE_PASSED = "Your league's trade deadline has passed.";

const WEEK_MS = 7 * 86_400_000;

/** Said in the deadline week only: trades that week ran 1.83x those of the week before
 * (up in each of the 4 seasons checked; docs/TRADES.md, "Who trades, and when"). */
const DEADLINE_RUSH = "Managers make almost twice as many trades this week as the week before.";

/** What to say about the league's trade deadline at `now` (epoch ms), or null: there is
 * none, or it is more than seven days away. A day is shown in the reader's time zone. A
 * league with trades switched off has no deadline to speak of: that is said instead. */
export function deadlineNotice(league: TradeLeagueOut, now: number): string | null {
  if (league.tradesOff === true) return "Your league has trades switched off.";
  const at = typeof league.deadlineAt === "string" ? Date.parse(league.deadlineAt) : NaN;
  if (Number.isFinite(at)) {
    if (now > at) return DEADLINE_PASSED;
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
  if (league.week > week) return DEADLINE_PASSED;
  return league.week === week
    ? `Trades close after the last game of week ${week}. ${DEADLINE_RUSH}`
    : null;
}

export { teamName };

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
  const username = chosenLeague(storage, platform)?.username ?? null;
  return (
    <TradeAnalyzer
      serverUrl={serverUrl}
      fetch={fetch}
      token={token}
      platform={platform}
      leagueId={leagueId}
      username={username}
      storage={storage}
      dynasty={dynastyLeague(props)}
    />
  );
}

/** The tab, called by its button's part of the page (later-tabs.tsx). */
export const tradePage: LeagueTab["panel"] = (props) => (
  <PicturesFrom platform={props.platform}>
    <TradePanel {...props} />
  </PicturesFrom>
);
