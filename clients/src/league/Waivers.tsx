/**
 * The Waivers tab: pick a Sleeper league and your username (or the ESPN league the
 * extension sent), then see this week's best adds (with the drop and a FAAB bid), your
 * expected lineup, and how old the projections behind it are. Read-only.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type {
  WaiverAdvice,
  WaiverMove,
  WaiverPlayer,
  WaiverStream,
  WaiverTrend,
} from "../core/api.gen";
import { Counted, shownPoints } from "./counted";
import { GuillotineSection } from "./Guillotine";
import {
  ageText,
  weeklySourceText,
  ESPN_CHOICE_KEY,
  leagueIdFromInput,
  loadAdvice,
  loadChoice,
  loadEspnAdvice,
  espnLeagueWasKnown,
  loadEspnLeagues,
  rememberEspnLeagues,
  newsWindowText,
  saveChoice,
  validUsername,
  type LeagueChoice,
  type Loaded,
  type LoadedLeagues,
} from "./load";

import { ALERTS_CSS, AlertsSection, type SeenStore } from "./NewsAlerts";
import { limitText } from "./news-alerts";
import type { LeagueAppProps, LeagueTab } from "./types";

export interface PanelProps extends LeagueAppProps {
  readonly token: string;
  readonly onKey: (key: string) => void;
}

export function SleeperPanel(props: PanelProps): JSX.Element {
  const { serverUrl, storage, fetch, now, token } = props;
  const [choice, setChoice] = useState<LeagueChoice | null>(() => loadChoice(storage));
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [attempt, setAttempt] = useState({ n: 0, refresh: false });
  const [waited, setWaited] = useState(0);
  const [editing, setEditing] = useState(false);

  useEffect(() => {
    if (choice === null) return undefined;
    let live = true;
    setLoaded(null);
    const { leagueId, username } = choice;
    void loadAdvice(fetch, serverUrl, token, leagueId, username, undefined, attempt.refresh).then(
      (result) => {
        if (live) setLoaded(result);
      },
    );
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, choice, attempt]);

  // In a news window, ask again once the server's news may have moved on: quietly
  // (what is shown stays if the new answer fails) and not while the page is hidden.
  const every = loaded?.kind === "ok" ? autoRefreshMs(loaded.advice) : null;
  useEffect(() => {
    if (choice === null || every === null) return undefined;
    let live = true;
    const timer = setTimeout(() => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") {
        setWaited((n) => n + 1); // look again after another wait
        return;
      }
      void loadAdvice(fetch, serverUrl, token, choice.leagueId, choice.username).then((result) => {
        if (!live) return;
        if (result.kind === "ok") setLoaded(result);
        else setWaited((n) => n + 1);
      });
    }, every);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [fetch, serverUrl, token, choice, every, loaded, waited]);

  const choose = (next: LeagueChoice): void => {
    saveChoice(storage, next);
    setChoice(next);
    setEditing(false);
    setAttempt((a) => ({ n: a.n + 1, refresh: false }));
  };
  const retry = (): void => setAttempt((a) => ({ n: a.n + 1, refresh: true }));
  return (
    <>
      {choice === null || editing || loaded?.kind === "problem" ? (
        <LeagueForm choice={choice} onChoose={choose} focus={editing} />
      ) : (
        // Once chosen, the form is one line: the advice comes first.
        <p class="otl-league">
          <span>
            Sleeper user <strong>{choice.username}</strong>
          </span>
          <button type="button" class="ot-btn" onClick={() => setEditing(true)}>
            Change league
          </button>
        </p>
      )}
      {choice !== null && (
        <Body
          loaded={loaded}
          now={now()}
          onKey={props.onKey}
          onRetry={retry}
          seen={{ storage, key: `sleeper:${choice.leagueId}:${choice.username.toLowerCase()}` }}
        />
      )}
    </>
  );
}

/** How long the page waits before asking again on its own: only in a news window,
 * once the server would read the news again; never more often than once a minute. */
export function autoRefreshMs(advice: WaiverAdvice): number | null {
  if (advice.newsWindow === null || advice.refreshSeconds === null) return null;
  return Math.max(60, advice.refreshSeconds) * 1000;
}

export { ESPN_CHOICE_KEY } from "./load";

const EXPIRED_VISIT_TITLE = "Your last ESPN visit is more than a week old";

function NoEspnLeague(props: {
  readonly onRetry: () => void;
  readonly storage: { getItem(key: string): string | null };
}): JSX.Element {
  return (
    <section class="ots-card" aria-labelledby="otl-espn-title">
      <h2 id="otl-espn-title">
        {espnLeagueWasKnown(props.storage) ? EXPIRED_VISIT_TITLE : "No ESPN league yet"}
      </h2>
      <p>
        ESPN leagues come from the OnTheClock extension: open your league on ESPN (your team, the
        league home or the free agents page) in a browser where the extension is signed in. It reads
        the league with your ESPN login and sends it here, then again every half hour while the page
        stays open.
      </p>
      <p>
        Sign in with your own account on both the extension and this page: with a shared access key,
        a phone only sees leagues sent from the same network.
      </p>
      <button type="button" class="otl-refresh" onClick={props.onRetry}>
        Look again
      </button>
    </section>
  );
}

export function EspnPanel(props: PanelProps): JSX.Element {
  const { serverUrl, storage, fetch, now, token } = props;
  const [leagues, setLeagues] = useState<LoadedLeagues | null>(null);
  const [chosen, setChosen] = useState<string | null>(() => {
    const kept = storage.getItem(ESPN_CHOICE_KEY);
    return kept !== null && /^\d{1,12}$/.test(kept) ? kept : null;
  });
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let live = true;
    setLeagues(null);
    void loadEspnLeagues(fetch, serverUrl, token).then((result) => {
      if (!live) return;
      rememberEspnLeagues(storage, result);
      setLeagues(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, attempt]);

  const known = leagues?.kind === "ok" ? leagues.leagues : [];
  const league = known.find((k) => k.leagueId === chosen) ?? known[0] ?? null;
  const leagueId = league?.leagueId ?? null;
  useEffect(() => {
    if (leagueId === null) return undefined;
    let live = true;
    setLoaded(null);
    void loadEspnAdvice(fetch, serverUrl, token, leagueId).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, leagueId, attempt]);

  const retry = (): void => setAttempt((n) => n + 1);
  if (leagues === null) return <p class="ots-status">Looking for your ESPN leagues…</p>;
  if (leagues.kind !== "ok") {
    return <Body loaded={leagues} now={now()} onKey={props.onKey} onRetry={retry} />;
  }
  if (league === null) return <NoEspnLeague onRetry={retry} storage={storage} />;
  return (
    <>
      {known.length > 1 && (
        <label class="otl-pick">
          ESPN league
          <select
            value={league.leagueId}
            onChange={(event) => {
              const next = (event.target as HTMLSelectElement).value;
              storage.setItem(ESPN_CHOICE_KEY, next);
              setChosen(next);
            }}
          >
            {known.map((k) => (
              <option key={k.leagueId} value={k.leagueId}>
                League {k.leagueId} ({k.season})
              </option>
            ))}
          </select>
        </label>
      )}
      <p class="otl-note">
        {espnSourceLine(
          loaded?.kind === "ok" ? loaded.advice.injuriesAt : null,
          league.readAt,
          now(),
        )}
      </p>
      <AveragedNote loaded={loaded} />
      <Body
        loaded={loaded}
        now={now()}
        onKey={props.onKey}
        onRetry={retry}
        seen={{ storage, key: `espn:${league.leagueId}` }}
      />
    </>
  );
}

function AveragedNote({ loaded }: { readonly loaded: Loaded | null }): JSX.Element | null {
  if (loaded?.kind !== "ok" || !isAveraged(loaded.advice)) return null;
  return <p class="otl-note">This week: average of ESPN's and Sleeper's projections.</p>;
}

/** Whether any number shown for this week has Sleeper's in it. */
export function isAveraged(advice: WaiverAdvice): boolean {
  return [...advice.roster, ...advice.moves.map((m) => m.add)].some((p) => p.averaged);
}

/** Where an ESPN league's answer comes from, and how old each part is. */
export function espnSourceLine(
  injuriesAt: string | null | undefined,
  readAt: string,
  now: number,
): string {
  const news = ageText(injuriesAt ?? null, now);
  const read = new Date(readAt);
  if (news === "" || Number.isNaN(read.getTime())) {
    const age = ageText(readAt, now);
    return (
      "ESPN data is as fresh as the last time this league was open on ESPN with the extension" +
      `${age === "" ? "" : ` (${age})`}.`
    );
  }
  const when = read.toLocaleString("en-US", {
    weekday: "long",
    hour: "numeric",
    minute: "2-digit",
  });
  return (
    `Injury news from Sleeper, ${news.replace(" old", " ago")}. ` +
    `Rosters and projections from ESPN, ${when}.`
  );
}

function LeagueForm(props: {
  readonly choice: LeagueChoice | null;
  readonly onChoose: (choice: LeagueChoice) => void;
  /** Opened by "Change league": the button is gone, so move the focus here. */
  readonly focus: boolean;
}): JSX.Element {
  const first = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (props.focus) first.current?.focus();
  }, []);
  const [league, setLeague] = useState(props.choice?.leagueId ?? "");
  const [user, setUser] = useState(props.choice?.username ?? "");
  const [problem, setProblem] = useState("");
  return (
    <form
      class="otl-form"
      onSubmit={(event) => {
        event.preventDefault();
        const leagueId = leagueIdFromInput(league);
        if (leagueId === null) {
          setProblem("Paste a Sleeper league link or its number.");
        } else if (!validUsername(user)) {
          setProblem("Enter your Sleeper username.");
        } else {
          setProblem("");
          props.onChoose({ leagueId, username: user.trim() });
        }
      }}
    >
      <label>
        Sleeper league link or ID
        <input
          ref={first}
          inputMode="url"
          autocomplete="off"
          maxLength={200}
          value={league}
          onInput={(event) => setLeague((event.target as HTMLInputElement).value)}
        />
      </label>
      <label>
        Your Sleeper username
        <input
          autocomplete="username"
          maxLength={40}
          value={user}
          onInput={(event) => setUser((event.target as HTMLInputElement).value)}
        />
      </label>
      <button type="submit">Show waiver moves</button>
      {problem !== "" && (
        <p class="otd-problem" role="alert">
          {problem}
        </p>
      )}
    </form>
  );
}

function Body(props: {
  readonly loaded: Loaded | null;
  readonly seen?: SeenStore | undefined;
  readonly now: number;
  readonly onKey: (key: string) => void;
  readonly onRetry: () => void;
}): JSX.Element {
  const { loaded } = props;
  if (loaded === null) return <p class="ots-status">Reading your league…</p>;
  if (loaded.kind === "ok")
    return (
      <AdviceView
        advice={loaded.advice}
        now={props.now}
        onRefresh={props.onRetry}
        seen={props.seen}
      />
    );
  if (loaded.kind === "needs-key")
    return <KeyForm wrongKey={loaded.wrongKey} onKey={props.onKey} />;
  return (
    <div class="ots-status">
      <p class="otd-problem" role="alert">
        {loaded.message}
      </p>
      <button type="button" onClick={props.onRetry}>
        Try again
      </button>
    </div>
  );
}

/** The defense swaps on the page: none from a server from before the stream. */
function streamed(advice: WaiverAdvice): readonly WaiverStream[] {
  return advice.linesAt ? advice.streams : [];
}

/** This week's claims, with the injured reserve notices that block them. */
function MovesSection(props: {
  readonly advice: WaiverAdvice;
  readonly now: number;
  readonly onRefresh: () => void;
}): JSX.Element {
  const { advice } = props;
  const age = ageText(advice.projectionsAt, props.now);
  const newsLine = newsWindowText(advice.newsWindow, advice.refreshSeconds);
  const sourceLine = weeklySourceText(advice.weeklySource);
  return (
    <section class="ots-card" aria-labelledby="otl-moves-title">
      <h2 id="otl-moves-title">Week {advice.week} waiver moves</h2>
      <p class="otl-age">
        {age === "" ? "Projection age unknown." : `Projections ${age}.`}
        {advice.budgetLeft !== null && ` FAAB left: $${advice.budgetLeft}.`}{" "}
        <button type="button" class="otl-refresh" onClick={props.onRefresh}>
          Refresh
        </button>
      </p>
      {newsLine !== "" && <p class="otl-window">{newsLine}</p>}
      {sourceLine !== "" && <p class="otl-window">{sourceLine}</p>}
      {advice.resting?.map((line) => (
        <p key={line} class="otl-window">
          {line}
        </p>
      ))}
      {advice.wednesdayForecast && (
        <p class="otl-window">
          For quarterbacks, running backs, receivers and tight ends, these points come from our
          Wednesday forecast.
        </p>
      )}
      <IrNotices returns={advice.irReturns} />
      <LockNote hold={advice.lockHold} />
      {advice.moves.length === 0 ? (
        !advice.lockHold && (
          <p>
            {streamed(advice).length > 0
              ? "No other pickup is worth a claim. The defense below is worth a look."
              : "No add beats your roster by enough to be worth a claim this week."}
          </p>
        )
      ) : (
        <ol class="otl-moves">
          {advice.moves.map((move) => (
            <MoveItem
              key={move.add.playerId}
              move={move}
              now={props.now}
              small={advice.smallMoves && move.gain < SMALL_GAIN}
            />
          ))}
        </ol>
      )}
      {advice.lookAgain && <p class="otl-window">{lookAgainText(advice.lookAgain)}</p>}
      <MovesNote moves={advice.moves} small={advice.smallMoves} />
      {advice.hasDefenders && (
        <p class="otl-note">
          We don't have projections for defensive players, so we never suggest dropping them.
        </p>
      )}
    </section>
  );
}

/** How the added player can be had, by name (the row also names who is dropped). */
const HOW_TO_ADD = {
  now: (name: string) => `add ${name} now`,
  claim: (name: string) => `claim ${name}`,
  no: (name: string) => `${name} can't be added today`,
  unknown: (name: string) => `check that ${name} isn't on waivers`,
} as const;

/** Whether a free player can be added at once ("" from an older answer, or when it
 * wasn't worked out). */
export function howToAdd(addable: WaiverMove["addable"] | undefined, name: string): string {
  return addable ? ` · ${HOW_TO_ADD[addable](name)}` : "";
}

/** Why a move's points all come later: a claim runs later, or the game has started. */
function fromNextWeek(addable: WaiverMove["addable"] | undefined, name: string): string {
  return addable === "claim" || addable === "no"
    ? " · from next week"
    : ` · from next week (${name}'s game has started)`;
}

/** "Look again Sunday from 11 AM", in the reader's time zone. */
export function lookAgainText(at: string): string {
  const when = new Date(at);
  if (Number.isNaN(when.getTime())) return "";
  const day = when.toLocaleDateString("en-US", { weekday: "long" });
  const time = when.toLocaleTimeString("en-US", {
    hour: "numeric",
    ...(when.getMinutes() === 0 ? {} : { minute: "2-digit" }),
  });
  return `Look again ${day} from ${time}: late news often changes this.`;
}

/** Where the moves come from: the usual helper, or the late guillotine bid rule. */
function MovesNote(props: {
  readonly moves: readonly WaiverMove[];
  readonly small: boolean;
}): JSX.Element {
  // Missing from an answer saved or served before the field existed.
  const late = props.moves.some((move) => typeof move.weeksLeft === "number");
  return (
    <p class="otl-note">
      {late
        ? "Moves come from projected points over all the weeks left, and each one assumes you win those above it. A bid is a quarter of the money you'd have left for a player who adds 2 or more points a week, else $1. The rule was tested on made-up leagues."
        : props.small
          ? "Moves come from projected points over the next few weeks. Small gains are listed too. These moves have not been shown to beat the most active managers' own."
          : "Moves come from projected points over the next few weeks. They are still being tested against real managers' waiver moves, and are not proven to beat competitive managers'."}{" "}
      This page never makes a claim for you. Check the news before you claim: a role can change
      overnight.
    </p>
  );
}

export function AdviceView(props: {
  readonly advice: WaiverAdvice;
  readonly now: number;
  readonly onRefresh: () => void;
  readonly seen?: SeenStore | undefined;
}): JSX.Element {
  const { advice } = props;
  // A knocked-out team has nothing to claim: no moves card, no news about its players.
  const out = advice.guillotine?.youAreOut === true;
  const guillotine = advice.guillotine ?? null;
  // The table of teams leads only when there's no advice of your own to put above it.
  const guillotineFirst = out || guillotine?.over === true;
  return (
    <>
      {guillotine !== null && guillotineFirst && <GuillotineSection league={guillotine} />}
      {!out && (
        <>
          <AlertsSection
            key={props.seen?.key}
            advice={advice}
            seen={props.seen}
            now={props.now}
            label={playerLabel}
          />
          <MovesSection advice={advice} now={props.now} onRefresh={props.onRefresh} />
          <StreamSection advice={advice} now={props.now} />
        </>
      )}
      {guillotine !== null && !guillotineFirst && <GuillotineSection league={guillotine} />}
      <TrendingSection advice={advice} now={props.now} />
      <section class="ots-card" aria-labelledby="otl-roster-title">
        <h2 id="otl-roster-title">Your roster this week</h2>
        <table class="otl-table">
          <thead>
            <tr>
              <th scope="col">Player</th>
              <th scope="col">Pos</th>
              <th scope="col">Projected</th>
            </tr>
          </thead>
          <tbody>
            {advice.roster.map((player) => (
              <tr key={player.playerId}>
                <td>
                  <PlayerName player={player} inTable />
                </td>
                <td>{player.position ?? "?"}</td>
                <td class="num">{shownPoints(player).toFixed(1)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p class="otl-note">Who to start: see the Lineup tab.</p>
      </section>
    </>
  );
}

/** This week's defense swaps from the betting line, apart from the moves above. Shown
 * whenever the lines were read, so "no swap" reads differently from "no lines". */
function StreamSection(props: { readonly advice: WaiverAdvice; readonly now: number }) {
  const { advice } = props;
  // A server from before the stream sends neither field.
  if (!advice.linesAt) return null;
  const streams = advice.streams;
  const age = ageText(advice.linesAt, props.now);
  return (
    <section class="ots-card" aria-labelledby="otl-stream-title">
      <h2 id="otl-stream-title">Defense to stream in week {advice.week}</h2>
      {streams.length === 0 ? (
        <p>No defense swap to make this week beyond any move above.</p>
      ) : (
        <ul class="otl-moves">
          {streams.map((stream) => (
            <StreamItem key={stream.add.playerId} stream={stream} />
          ))}
        </ul>
      )}
      <p class="otl-note">
        For this week only, from the betting line, in default scoring (not your league's). Betting
        lines from <a href="https://github.com/nflverse/nflverse-data">nflverse</a> (CC BY 4.0)
        {age === "" ? "" : `, read ${age.replace(" old", " ago")}`}.
      </p>
    </section>
  );
}

function StreamItem(props: { readonly stream: WaiverStream }): JSX.Element {
  const { stream } = props;
  const against =
    stream.current === null
      ? "your DEF spot is empty"
      : `${playerLabel(stream.current)}: ${stream.currentPoints.toFixed(1)}`;
  return (
    <li class="otl-move">
      <strong>
        Add <PlayerName player={stream.add} />
      </strong>
      <span class="otl-gain">{stream.addPoints.toFixed(1)} pts</span>
      <span class="otl-why">
        Against {against}
        {stream.drop !== null && ` · drop ${playerLabel(stream.drop)}`}
        {stream.needsDrop && " · your roster is full, so drop someone to make room"}
        {stream.bid !== null && ` · bid $${stream.bid}`}
        {howToAdd(stream.addable, stream.add.name)}
      </span>
    </li>
  );
}

function TrendingSection(props: { readonly advice: WaiverAdvice; readonly now: number }) {
  const { advice } = props;
  if (advice.trendingAt === null) return null;
  const suggested = new Set([
    ...advice.moves.map((move) => move.add.playerId),
    ...streamed(advice).map((stream) => stream.add.playerId),
  ]);
  const age = ageText(advice.trendingAt, props.now);
  return (
    <section class="ots-card" aria-labelledby="otl-trend-title">
      <h2 id="otl-trend-title">Trending on Sleeper, free in your league</h2>
      {advice.trending.length === 0 ? (
        <p>None of the players most added across Sleeper today is free here.</p>
      ) : (
        <ol class="otl-moves">
          {advice.trending.map((trend) => (
            <TrendItem
              key={trend.player.playerId}
              trend={trend}
              now={props.now}
              suggested={suggested.has(trend.player.playerId)}
            />
          ))}
        </ol>
      )}
      <p class="otl-note">
        A fast-rising add count is often the first sign of news (an injury ahead of him, a new
        role). Trending data from Sleeper{age === "" ? "" : `, ${age}`}.
      </p>
    </section>
  );
}

export function trendWorth(trend: WaiverTrend): string {
  const drop =
    trend.drop !== null
      ? `, dropping ${playerLabel(trend.drop)}`
      : trend.toIr
        ? `, moving ${playerLabel(trend.toIr)} to IR`
        : "";
  if (trend.gain <= 0) return "Wouldn't improve your lineup";
  const points = `+${trend.gain.toFixed(1)} pts for you${drop}`;
  return trend.worthClaim ? points : `${points}: not worth a claim yet`;
}

function TrendItem(props: {
  readonly trend: WaiverTrend;
  readonly now: number;
  /** Already suggested in a move or a defense card above. */
  readonly suggested: boolean;
}): JSX.Element {
  const { trend } = props;
  return (
    <li class="otl-move">
      <strong>
        <PlayerName player={trend.player} />
      </strong>
      <span class="otl-gain">{trend.adds.toLocaleString("en-US")} adds</span>
      <span class="otl-why">
        {props.suggested ? "Suggested above" : trendWorth(trend)}
        {!props.suggested && trend.worthClaim ? howToAdd(trend.addable, trend.player.name) : ""}
      </span>
      <LimitNote limit={trend.overLimit} player={trend.player} />
      <NewsAge player={trend.player} now={props.now} />
    </li>
  );
}

/** ESPN locks a roster spot once that player's game starts: say so when it is why
 * there is no move. */
function LockNote(props: { hold: WaiverAdvice["lockHold"] }) {
  if (props.hold === "ir") {
    return (
      <p>
        A player in injured reserve has to come out before you can add anyone, and ESPN has them
        locked because their game has started. Look again on Tuesday.
      </p>
    );
  }
  if (props.hold === "drops") {
    return (
      <p>
        The players you would drop have games that have started, so ESPN keeps them locked. Look
        again on Tuesday.
      </p>
    );
  }
  return null;
}

/** The players to take out of IR, before any move. */
function IrNotices(props: {
  /** Missing from an answer saved or served before the field existed. */
  readonly returns: WaiverAdvice["irReturns"] | undefined;
}): JSX.Element {
  return (
    <>
      {(props.returns ?? []).map((back) => (
        <p key={back.player.playerId} class="otl-window">
          {back.drop?.playerId === back.player.playerId ? (
            <>
              <strong>Drop {playerLabel(back.player)}</strong>. He may not stay in IR, your roster
              has no room for him, and you can't add anyone while he's there.
            </>
          ) : (
            <>
              <strong>Move {playerLabel(back.player)} out of IR</strong>. He may not stay there, and
              you can't add anyone until he's out.{irRoom(back)}
            </>
          )}
        </p>
      ))}
    </>
  );
}

/** How room is made for a player coming out of IR ("" when there is an open spot). */
function irRoom(back: NonNullable<WaiverAdvice["irReturns"]>[number]): string {
  if (back.noRoom) {
    return " Your roster is full, and we can't suggest who to drop without projections for defensive players, so choose who goes yourself.";
  }
  if (back.toIr !== null) return ` Move ${playerLabel(back.toIr)} to IR to make room.`;
  return back.drop === null ? "" : ` Drop ${playerLabel(back.drop)} to make room.`;
}

/** A late guillotine bid's points cover every week left; other moves say no span. */
function overWeeks(weeks: number | null | undefined): string {
  if (typeof weeks !== "number") return "";
  return weeks === 1 ? " this week" : ` over ${weeks} weeks`;
}

/** A move worth less than this is called a small gain (the usual floor for a move). */
const SMALL_GAIN = 6;

function MoveItem(props: {
  readonly move: WaiverMove;
  readonly now: number;
  readonly small: boolean;
}): JSX.Element {
  const { move } = props;
  return (
    <li class="otl-move">
      <strong>
        Add <PlayerName player={move.add} />
      </strong>
      <span class="otl-gain">
        +{move.gain.toFixed(1)} pts{overWeeks(move.weeksLeft)}
        {props.small && " · small gain"}
      </span>
      <span class="otl-why">
        {move.drop !== null
          ? `Drop ${playerLabel(move.drop)}`
          : move.toIr
            ? `Move ${playerLabel(move.toIr)} to IR`
            : "Into an open spot"}
        {move.bid !== null && ` · bid $${move.bid}`}
        {howToAdd(move.addable, move.add.name)}
        {move.fromNextWeek && fromNextWeek(move.addable, move.add.name)}
      </span>
      <LimitNote limit={move.overLimit} player={move.add} />
      <NewsAge player={move.add} now={props.now} />
    </li>
  );
}

function LimitNote(props: {
  readonly limit: number | null | undefined;
  readonly player: WaiverPlayer;
}) {
  const text = limitText(props.limit, props.player);
  return text === "" ? null : <span class="otl-news">{text}</span>;
}

/** How old Sleeper's numbers on a suggested player are: news may have moved since. */
function NewsAge(props: { readonly player: WaiverPlayer; readonly now: number }) {
  const age = ageText(props.player.updatedAt, props.now);
  if (age === "") return null;
  return <span class="otl-news">Sleeper's projection for him: {age}</span>;
}

/** `inTable`: the roster table prints the counted number in its own column. */
function PlayerName(props: {
  readonly player: WaiverPlayer;
  readonly inTable?: boolean;
}): JSX.Element {
  const { player } = props;
  return (
    <>
      {playerLabel(player)}
      {player.injury !== null && <span class="otl-hurt"> ({player.injury})</span>}
      <Counted player={player} tag={player.injury === null} main={props.inTable !== true} />
      {player.statusChanged && (
        <span class="otl-hurt">
          {player.injury === null ? " (cleared since your ESPN read)" : " new since your ESPN read"}
        </span>
      )}
    </>
  );
}

export function playerLabel(player: WaiverPlayer): string {
  const where = [player.position, player.team].filter((part) => part !== null).join(", ");
  return where === "" ? player.name : `${player.name} (${where})`;
}

function KeyForm(props: {
  readonly wrongKey: boolean;
  readonly onKey: (key: string) => void;
}): JSX.Element {
  const [value, setValue] = useState("");
  return (
    <form
      class="otd-setup"
      onSubmit={(event) => {
        event.preventDefault();
        const key = value.trim();
        if (key !== "") props.onKey(key);
      }}
    >
      <p>Waiver advice is open to invited users. Enter your access key.</p>
      <label>
        Access key
        <input
          type="password"
          autocomplete="off"
          maxLength={512}
          value={value}
          onInput={(event) => setValue((event.target as HTMLInputElement).value)}
        />
      </label>
      {props.wrongKey && (
        <p class="otd-problem" role="alert">
          That key didn't work. Check you copied all of it (it starts with otc_), or ask the person
          who invited you for a new one.
        </p>
      )}
      <button type="submit">Use this key</button>
    </form>
  );
}

export const waiversTab: LeagueTab = {
  id: "waivers",
  label: "Waivers",
  css: ALERTS_CSS,
  panel: (props) =>
    props.platform === "sleeper" ? <SleeperPanel {...props} /> : <EspnPanel {...props} />,
};
