/**
 * The Waivers tab: pick a Sleeper league and your username (or the ESPN league the
 * extension sent), then see this week's best adds (with the drop and a FAAB bid), your
 * expected lineup, and how old the projections behind it are. Read-only.
 */
import { Pic, PicturesFrom } from "./pics";
import { Half, PlayerRow } from "./PlayerRow";
import { GoLink, type Go } from "./GoLink";
import type { ComponentChildren, JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type {
  WaiverAdvice,
  WaiverMove,
  WaiverPlayer,
  WaiverStream,
  WaiverTrend,
} from "../core/api.gen";
import { GetExtension } from "../ui/GetExtension";
import { Counted, shownPoints } from "./counted";
import { GuillotineSection } from "./Guillotine";
import {
  ageText,
  weeklySourceText,
  loadAdvice,
  loadChoice,
  loadEspnAdvice,
  espnLeagueWasKnown,
  dropEspnListRead,
  loadEspnLeagues,
  rememberEspnLeagues,
  newsWindowText,
  type Loaded,
  type LoadedLeagues,
} from "./load";

import { ALERTS_CSS, AlertsSection, type SeenStore } from "./NewsAlerts";
import { limitText } from "./news-alerts";
import { KeyForm } from "../site/KeyForm";
import type { LeagueAppProps, LeagueTab } from "./types";
import { Loading } from "./Loading";
import { chosenEspnLeague } from "./espn-choice";
import { WhatChanged, useNews, waiverItemHolds, whatChangedWaivers } from "./what-changed";
import { Freshness, useLiveRead, type Fresh } from "./keep-current";
import { orderText } from "./order";
import { Stale } from "./Stale";
import { Sure } from "./Sure";
import { More } from "./More";

export interface PanelProps extends LeagueAppProps {
  readonly token: string;
  readonly onKey: (key: string) => void;
}

export function SleeperPanel(props: PanelProps): JSX.Element {
  const { serverUrl, storage, fetch, now, token } = props;
  // The league is chosen in the bar above the tabs (LeagueChooser): changing it shows
  // this panel again from the start.
  const choice = loadChoice(storage);
  const read = useLiveRead<Loaded>({
    key:
      choice === null ? null : [serverUrl, token, choice.leagueId, choice.username].join("\u0000"),
    read: (refresh) =>
      choice === null
        ? Promise.resolve<Loaded>({ kind: "problem", message: "" })
        : loadAdvice(fetch, serverUrl, token, choice.leagueId, choice.username, undefined, refresh),
    now,
    // In a news window the server says how soon its news may have moved on.
    pace: (shown) => (shown.kind === "ok" ? autoRefreshMs(shown.advice) : null),
  });
  const retry = read.refresh;
  const news = useNews(
    read.loaded?.kind === "ok" ? read.loaded.advice : null,
    read.arrivedAt,
    whatChangedWaivers,
    waiverItemHolds,
  );
  if (choice === null) return <></>;
  return (
    <Body
      loaded={read.loaded}
      fresh={read}
      news={<WhatChanged news={news.news} now={now()} onDismiss={news.dismiss} />}
      now={now()}
      onKey={props.onKey}
      onRetry={retry}
      go={{ platform: "sleeper", leagueId: choice.leagueId }}
      onAgain={read.restart}
      seen={{ storage, key: `sleeper:${choice.leagueId}:${choice.username.toLowerCase()}` }}
    />
  );
}

/** How long the page waits before asking again on its own: only in a news window,
 * once the server would read the news again; never more often than once a minute. */
export function autoRefreshMs(advice: WaiverAdvice): number | null {
  if (advice.newsWindow === null || advice.refreshSeconds === null) return null;
  return Math.max(60, advice.refreshSeconds) * 1000;
}

export { ESPN_CHOICE_KEY } from "./load";

const EXPIRED_VISIT_TITLE = "The last ESPN read has expired";

function NoEspnLeague(props: {
  readonly onRetry: () => void;
  readonly storage: { getItem(key: string): string | null };
  readonly token: string;
}): JSX.Element {
  return (
    <section class="ots-card" aria-labelledby="otl-espn-title">
      <h2 id="otl-espn-title" data-page-heading>
        {espnLeagueWasKnown(props.storage, props.token)
          ? EXPIRED_VISIT_TITLE
          : "No ESPN league yet"}
      </h2>
      <p>
        ESPN leagues come from the OnTheClock extension: open your league on ESPN (your team, the
        league home or the free agents page) in a browser where the extension is signed in. It reads
        the league with your ESPN login and sends it here. Opening the league on ESPN always
        refreshes it; the extension also tries to keep it current in the background while Chrome
        runs (not yet seen working with real ESPN). If it ever needs something from you, the
        extension's toolbar button shows a "!" and its settings page says what to do.
        <GetExtension />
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
  // Chosen in the bar above the tabs (LeagueChooser), which shows this panel anew.
  const chosen = chosenEspnLeague(storage);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let live = true;
    setLeagues(null);
    void loadEspnLeagues(fetch, serverUrl, token).then((result) => {
      if (!live) return;
      rememberEspnLeagues(storage, result, token);
      setLeagues(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, attempt]);

  const known = leagues?.kind === "ok" ? leagues.leagues : [];
  const league = known.find((k) => k.leagueId === chosen) ?? known[0] ?? null;
  const leagueId = league?.leagueId ?? null;
  const read = useLiveRead<Loaded>({
    key: leagueId === null ? null : [serverUrl, token, leagueId].join("\u0000"),
    read: () =>
      leagueId === null
        ? Promise.resolve<Loaded>({ kind: "problem", message: "" })
        : loadEspnAdvice(fetch, serverUrl, token, leagueId),
    now,
  });
  const { loaded } = read;
  const news = useNews(
    loaded?.kind === "ok" ? loaded.advice : null,
    read.arrivedAt,
    whatChangedWaivers,
    waiverItemHolds,
  );

  const retryList = (): void => {
    dropEspnListRead(fetch);
    setAttempt((n) => n + 1);
  };
  if (leagues === null)
    return <Loading onAgain={retryList}>Looking for your ESPN leagues…</Loading>;
  if (leagues.kind !== "ok") {
    return <Body loaded={leagues} now={now()} onKey={props.onKey} onRetry={retryList} />;
  }
  if (league === null) return <NoEspnLeague onRetry={retryList} storage={storage} token={token} />;
  return (
    <>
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
        fresh={read}
        news={<WhatChanged news={news.news} now={now()} onDismiss={news.dismiss} />}
        now={now()}
        onKey={props.onKey}
        onRetry={read.refresh}
        go={{ platform: "espn", leagueId: league.leagueId }}
        onAgain={read.restart}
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

function Body(props: {
  readonly loaded: Loaded | null;
  /** The live read behind `loaded`, when the page keeps it current. */
  readonly fresh?: Fresh | undefined;
  /** The line saying what is new since the last read (`WhatChanged`). */
  readonly news?: JSX.Element | undefined;
  readonly seen?: SeenStore | undefined;
  readonly go?: Go;
  readonly now: number;
  readonly onKey: (key: string) => void;
  readonly onRetry: () => void;
  /** Gives up on the read under way and sends a new one (the waiting line's button). */
  readonly onAgain?: (() => void) | undefined;
}): JSX.Element {
  const { loaded } = props;
  if (loaded === null) return <Loading onAgain={props.onAgain}>Reading your league…</Loading>;
  if (loaded.kind === "ok")
    return (
      <AdviceView
        advice={loaded.advice}
        now={props.now}
        onRefresh={props.onRetry}
        seen={props.seen}
        fresh={props.fresh}
        news={props.news}
        {...(props.go ? { go: props.go } : {})}
      />
    );
  if (loaded.kind === "needs-key")
    return <KeyForm wrongKey={loaded.wrongKey} onKey={props.onKey} />;
  if (loaded.kind === "stale")
    return (
      <Stale
        message={loaded.message}
        onAgain={loaded.over === true || loaded.waiting === true ? undefined : props.onRetry}
      />
    );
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
  /** The last read failed: "checked every N min" would not be true. */
  readonly readFailed?: boolean;
  readonly go?: Go;
}): JSX.Element {
  const { advice } = props;
  const age = ageText(advice.projectionsAt, props.now);
  const newsLine =
    props.readFailed === true ? "" : newsWindowText(advice.newsWindow, advice.refreshSeconds);
  const sourceLine = weeklySourceText(advice.weeklySource);
  return (
    <section class="ots-card" aria-labelledby="otl-moves-title">
      <h2 id="otl-moves-title" data-page-heading tabIndex={-1}>
        Week {advice.week} waiver moves
      </h2>
      <p class="otl-age">
        <span>
          {age === "" ? "Projection age unknown." : `Projections ${age}.`}
          {advice.budgetLeft !== null && ` Waiver money (FAAB) left: $${advice.budgetLeft}.`}
        </span>{" "}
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
        <ol class="otl-jobs">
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
      {advice.moves.length > 0 && <GoLink go={props.go} what="move" />}
      {advice.lookAgain && <p class="otl-window">{lookAgainText(advice.lookAgain)}</p>}
      <MovesNote
        moves={advice.moves}
        small={advice.smallMoves}
        lastWeek={advice.lastWeek === true}
      />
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
  readonly lastWeek: boolean;
}): JSX.Element {
  // Missing from an answer saved or served before the field existed.
  const late = props.moves.some((move) => typeof move.weeksLeft === "number");
  const span = props.lastWeek ? "for this week" : "over the next few weeks";
  return (
    <>
      <Sure lineup={null} lateBid={late} platform={undefined} />
      <More label="How these are worked out">
        <p class="otl-note">
          {late
            ? "Moves come from projected points over the weeks left (only the next four while more than six teams are in), and each one assumes you win those above it. A bid is a quarter of the money you'd have left for a player who adds 2 or more points a week, else $1."
            : props.small
              ? `Moves come from projected points ${span}. Small gains are listed too. These moves have not been shown to beat the most active managers' own.`
              : `Moves come from projected points ${span}. They are still being tested against real managers' waiver moves.`}
        </p>
      </More>
      <p class="otl-note">
        This page never makes a claim for you. Check the news before you claim: a role can change
        overnight.
      </p>
    </>
  );
}

export function AdviceView(props: {
  readonly advice: WaiverAdvice;
  readonly now: number;
  readonly onRefresh: () => void;
  readonly seen?: SeenStore | undefined;
  /** The live read behind `advice`: says when it may be older than it looks. */
  readonly fresh?: Fresh | undefined;
  readonly news?: JSX.Element | undefined;
  /** Where the moves are made, for the link under them. */
  readonly go?: Go;
}): JSX.Element {
  const { advice } = props;
  // A knocked-out team has nothing to claim: no moves card, no news about its players.
  const out = advice.guillotine?.youAreOut === true;
  const guillotine = advice.guillotine ?? null;
  // The table of teams leads only when there's no advice of your own to put above it.
  const table = guillotine === null ? null : <GuillotineSection league={guillotine} />;
  const tableFirst = out || guillotine?.over === true;
  // News worth acting on leads; "no news" waits below the moves.
  const loud = advice.alerts.length > 0;
  const news = <News advice={advice} seen={props.seen} now={props.now} out={out} />;
  return (
    <div class="otl-wv">
      <div class="otl-wv-head">
        {props.fresh !== undefined && <Freshness read={props.fresh} what="newer moves" />}
        {tableFirst && table}
        {loud && news}
      </div>
      <div class="otl-wv-left">
        {!out && (
          <MovesSection
            advice={advice}
            now={props.now}
            onRefresh={props.onRefresh}
            readFailed={props.fresh?.failed === true}
            {...(props.go ? { go: props.go } : {})}
          />
        )}
      </div>
      <div class="otl-wv-right">
        <WaiverAside
          advice={advice}
          now={props.now}
          out={out}
          guillotine={tableFirst ? null : table}
        >
          {!loud && news}
        </WaiverAside>
      </div>
      <div class="otl-wv-roster">
        <RosterSection advice={advice} />
      </div>
      {props.news}
    </div>
  );
}

function News(props: {
  readonly advice: WaiverAdvice;
  readonly seen: SeenStore | undefined;
  readonly now: number;
  /** A knocked-out team gets no news about its players. */
  readonly out: boolean;
}): JSX.Element | null {
  const { advice, seen, now } = props;
  if (props.out) return null;
  return (
    <AlertsSection key={seen?.key} advice={advice} seen={seen} now={now} label={playerLabel} />
  );
}

function WaiverAside(props: {
  readonly advice: WaiverAdvice;
  readonly now: number;
  readonly out: boolean;
  readonly guillotine: JSX.Element | null;
  readonly children: ComponentChildren;
}): JSX.Element {
  const { advice } = props;
  return (
    <>
      {!props.out && <StreamSection advice={advice} now={props.now} />}
      {props.guillotine}
      <TrendingSection advice={advice} now={props.now} />
      {props.children}
    </>
  );
}

function RosterSection(props: { readonly advice: WaiverAdvice }): JSX.Element {
  const { advice } = props;
  return (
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
                <span class="otl-seat">
                  <Pic player={player} size="s" />
                  <span class="otl-seat-who">
                    <NameNotes player={player} inTable />{" "}
                    {player.team !== null && <span class="otl-seat-team">{player.team}</span>}
                  </span>
                </span>
              </td>
              <td>{player.position ?? "?"}</td>
              <td class="num">
                {shownPoints(player).toFixed(1)}
                {advice.played?.includes(player.playerId) && (
                  <span class="otl-note"> played or playing</span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p class="otl-note">Who to start: see the Lineup tab.</p>
    </section>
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
      <h2 id="otl-stream-title">A defense for week {advice.week}</h2>
      {streams.length === 0 ? (
        <p>No defense swap to make this week beyond any move above.</p>
      ) : (
        <ul class="otl-jobs">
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
  const { current, drop } = stream;
  // The defense he replaces is usually the one to drop: its points then sit beside its name.
  const same = drop !== null && current?.playerId === drop.playerId;
  const now = `${stream.currentPoints.toFixed(1)} pts`;
  return (
    <li class="otl-advice otl-row">
      <PlayerRow
        first={<AddHalf player={stream.add} />}
        second={
          drop === null ? null : (
            <Half player={drop} text={`Drop ${drop.name}`} points={same ? now : null} out />
          )
        }
        by={[
          joined(
            current === null
              ? "Your DEF spot is empty"
              : same
                ? ""
                : `${playerLabel(current)} projects ${now}`,
            stream.needsDrop ? "your roster is full, so drop someone to make room" : "",
            stream.bid === null ? "" : `bid $${stream.bid}`,
            howToAdd(stream.addable, stream.add.name),
          ),
        ]}
        points={`${stream.addPoints.toFixed(1)} pts`}
        span="this week"
      />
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
        <ol class="otl-jobs">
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
    <li class="otl-advice otl-row">
      <PlayerRow
        first={<Half player={trend.player} text={<NameNotes player={trend.player} />} />}
        by={[
          props.suggested
            ? "Suggested above"
            : trendWorth(trend) +
              (trend.worthClaim ? howToAdd(trend.addable, trend.player.name) : ""),
          limitText(trend.overLimit, trend.player),
          newsAge(trend.player, props.now),
        ]}
        points={trend.adds.toLocaleString("en-US")}
        span="adds"
      />
    </li>
  );
}

/** ESPN locks a roster spot once that player's game starts: say so when it is why
 * there is no move. */
export function LockNote(props: { hold: WaiverAdvice["lockHold"] }) {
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
  const order = orderText(move);
  const weeks = overWeeks(move.weeksLeft).trim();
  return (
    <li class="otl-advice otl-row">
      <PlayerRow
        first={<AddHalf player={move.add} />}
        second={
          move.drop !== null ? (
            <Half player={move.drop} text={`Drop ${move.drop.name}`} out />
          ) : move.toIr ? (
            <Half player={move.toIr} text={`Move ${move.toIr.name} to IR`} out />
          ) : (
            <Half player={null} text="Into an open spot" out />
          )
        }
        by={[
          joined(
            move.bid === null ? "" : `bid $${move.bid}`,
            howToAdd(move.addable, move.add.name),
            move.fromNextWeek ? fromNextWeek(move.addable, move.add.name) : "",
          ),
          order === "" ? "" : <span class="otl-hurt">{order}</span>,
          limitText(move.overLimit, move.add),
          newsAge(move.add, props.now),
        ]}
        points={`+${move.gain.toFixed(1)} pts`}
        span={dotted(weeks, props.small ? "small gain" : "") || null}
      />
    </li>
  );
}

/** The parts of a line that say something, with dots between. */
function dotted(...parts: readonly string[]): string {
  return parts
    .map((part) => part.replace(/^ · /, ""))
    .filter((part) => part !== "")
    .join(" · ");
}

/** The same as a line of its own: "Bid $7 · claim Al Back". */
function joined(...parts: readonly string[]): string {
  const text = dotted(...parts);
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** How old Sleeper's numbers on a suggested player are: news may have moved since. */
function newsAge(player: WaiverPlayer, now: number): string {
  const age = ageText(player.updatedAt, now);
  return age === "" ? "" : `Sleeper's projection for him: ${age}`;
}

function AddHalf(props: { readonly player: WaiverPlayer }): JSX.Element {
  return (
    <Half
      player={props.player}
      text={
        <>
          Add <NameNotes player={props.player} />
        </>
      }
    />
  );
}

/** His name with what to know about his health. `inTable`: the roster table prints the
 * counted number in its own column. */
function NameNotes(props: {
  readonly player: WaiverPlayer;
  readonly inTable?: boolean;
}): JSX.Element {
  const { player } = props;
  return (
    <>
      {player.name}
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

export const waiversTab: LeagueTab = {
  id: "waivers",
  label: "Waivers",
  css: ALERTS_CSS,
  panel: (props) => (
    <PicturesFrom platform={props.platform}>
      {props.platform === "sleeper" ? <SleeperPanel {...props} /> : <EspnPanel {...props} />}
    </PicturesFrom>
  ),
};
