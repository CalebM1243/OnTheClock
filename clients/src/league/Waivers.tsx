/**
 * The Waivers tab: pick a Sleeper league and your username (or the ESPN league the
 * extension sent), then see this week's best adds (with the drop and a FAAB bid), your
 * expected lineup, and how old the projections behind it are. Read-only.
 */
import { Problem } from "../site/Problem";
import { Figure } from "./TeamRow";
import { Pic, PicturesFrom } from "./pics";
import { Half, PlayerRow, Tag, type RowTag } from "./PlayerRow";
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

import { About } from "../site/About";
import { ALERTS_CSS, ALERTS_HOW, AlertsSection, type SeenStore } from "./NewsAlerts";
import { limitText } from "./news-alerts";
import { KeyForm } from "../site/KeyForm";
import type { LeagueTab, TabProps } from "./types";
import { Loading } from "./Loading";
import { chosenEspnLeague } from "./espn-choice";
import { WhatChanged, useNews, waiverItemHolds, whatChangedWaivers } from "./what-changed";
import { Freshness, useLiveRead, type Fresh } from "./keep-current";
import { orderText } from "./order";
import { isOld } from "./age";
import { Stale } from "./Stale";
import { Sure } from "./Sure";

export interface PanelProps extends Omit<TabProps, "platform" | "token"> {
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
      onOpenTab={props.onOpenTab}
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
      <h2 id="otl-espn-title">
        {espnLeagueWasKnown(props.storage, props.token)
          ? EXPIRED_VISIT_TITLE
          : "No ESPN league yet"}
      </h2>
      <p>
        ESPN leagues come from the Handcuff extension: open your league on ESPN (your team, the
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
    <Body
      loaded={loaded}
      fresh={read}
      news={<WhatChanged news={news.news} now={now()} onDismiss={news.dismiss} />}
      now={now()}
      onKey={props.onKey}
      onRetry={read.refresh}
      onOpenTab={props.onOpenTab}
      go={{ platform: "espn", leagueId: league.leagueId }}
      onAgain={read.restart}
      seen={{ storage, key: `espn:${league.leagueId}` }}
      sources={espnSources(loaded, league.readAt, now())}
    />
  );
}

/** Where an ESPN league's numbers come from, for the tab's fold. */
function espnSources(loaded: Loaded | null, readAt: string, now: number): readonly string[] {
  const ok = loaded?.kind === "ok" ? loaded.advice : null;
  return [
    espnSourceLine(ok?.injuriesAt ?? null, readAt, now),
    ...(ok !== null && isAveraged(ok)
      ? ["This week: average of ESPN's and Sleeper's projections."]
      : []),
  ];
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
  readonly onOpenTab?: ((id: string) => void) | undefined;
  /** Where the numbers come from, for the fold (ESPN). */
  readonly sources?: readonly string[];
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
        onOpenTab={props.onOpenTab}
        {...(props.sources ? { sources: props.sources } : {})}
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
  return <Problem page what="your waiver moves" message={loaded.message} onRetry={props.onRetry} />;
}

/** The defense swaps on the page: none from a server from before the stream. */
function streamed(advice: WaiverAdvice): readonly WaiverStream[] {
  return advice.linesAt ? advice.streams : [];
}

/** The lines were read and no defense swap came of them. */
function noStream(advice: WaiverAdvice): boolean {
  return Boolean(advice.linesAt) && advice.streams.length === 0;
}

/** This week's claims, with the injured reserve notices that block them. */
function MovesSection(props: {
  readonly advice: WaiverAdvice;
  readonly now: number;
  readonly go: Go | undefined;
  /** The tab's fold of explanations, last in this card. */
  readonly children: ComponentChildren;
}): JSX.Element {
  const { advice } = props;
  return (
    <section class="ots-card" aria-labelledby="otl-moves-title">
      <p class="otl-heading-tags">
        {advice.budgetLeft !== null && (
          <Tag
            short={`$${advice.budgetLeft} left to bid`}
            full={`Waiver money (FAAB) left: $${advice.budgetLeft}.`}
          />
        )}
        {isOld(advice.projectionsAt, props.now) && (
          <Tag short={ageText(advice.projectionsAt, props.now)} />
        )}
      </p>
      <h2 id="otl-moves-title" tabIndex={-1}>
        {movesTitle(advice)}
      </h2>
      {advice.resting?.map((line) => (
        <p key={line} class="otl-window">
          {line}
        </p>
      ))}
      <IrNotices returns={advice.irReturns} addsOff={advice.addsOff === true} />
      <LockNote hold={advice.lockHold} platform={props.go?.platform} />
      {advice.moves.length === 0 ? (
        !advice.lockHold && <p>{noMovesText(advice)}</p>
      ) : (
        <ol class="otl-jobs">
          {advice.moves.map((move) => (
            <MoveItem
              key={move.add.playerId}
              move={move}
              now={props.now}
              pageOld={isOld(advice.projectionsAt, props.now)}
              small={advice.smallMoves && move.gain < SMALL_GAIN}
            />
          ))}
        </ol>
      )}
      {advice.moves.length > 0 && <GoLink go={props.go} what="move" />}
      {advice.lookAgain && <p class="otl-window">{lookAgainText(advice.lookAgain)}</p>}
      {props.children}
    </section>
  );
}

/** The moves card's title; a league with pickups switched off is told so (issue #1565). */
function movesTitle(advice: WaiverAdvice): string {
  return advice.addsOff === true
    ? "Your league has pickups switched off"
    : `Week ${advice.week} waiver moves`;
}

/** What the card says without a move. */
function noMovesText(advice: WaiverAdvice): string {
  if (advice.addsOff === true) return "Your commissioner can turn them back on in Sleeper.";
  return streamed(advice).length > 0
    ? "No other pickup is worth a claim. The defense below is worth a look."
    : "No add beats your roster by enough to be worth a claim this week.";
}

/** Everything that explains the tab's numbers, each thing once, with Refresh. */
function AboutWaivers(props: {
  readonly advice: WaiverAdvice;
  readonly now: number;
  readonly out: boolean;
  readonly onRefresh: () => void;
  /** The last read failed: "checked every N min" would not be true. */
  readonly readFailed: boolean;
  readonly sources: readonly string[];
}): JSX.Element {
  const { advice, now, out } = props;
  const age = ageText(advice.projectionsAt, now);
  const newsLine = props.readFailed ? "" : newsWindowText(advice.newsWindow, advice.refreshSeconds);
  const lines = [
    age === "" ? "Projection age unknown." : "",
    ...props.sources,
    newsLine,
    weeklySourceText(advice.weeklySource),
    advice.wednesdayForecast
      ? "For quarterbacks, running backs, receivers and tight ends, these points come from our Wednesday forecast."
      : "",
    advice.lookAgain && !out ? "Late news often changes this: look again then." : "",
  ].filter((line) => line !== "");
  return (
    <About age={age}>
      <p>
        <button type="button" class="otl-refresh" onClick={props.onRefresh}>
          Refresh
        </button>
      </p>
      {lines.map((line) => (
        <p key={line}>{line}</p>
      ))}
      {!out && <MovesNote advice={advice} />}
      {!out && (
        <>
          {suggestedAges(advice, now).map((line) => (
            <p key={line}>{line}</p>
          ))}
          <p>{ALERTS_HOW}</p>
          <StreamSource advice={advice} now={now} />
        </>
      )}
      <TrendingSource advice={advice} now={now} />
    </About>
  );
}

/** How old Sleeper's numbers on each suggested player are: news may have moved since. */
function suggestedAges(advice: WaiverAdvice, now: number): readonly string[] {
  return advice.moves.flatMap(({ add }) => {
    const age = ageText(add.updatedAt, now);
    return age === "" ? [] : [`Sleeper's projection for ${add.name}: ${age}.`];
  });
}

/** How the added player can be had: the tag, and the whole sentence behind it. */
const HOW_TO_ADD = {
  now: (name: string) => ({ short: "Free now", full: `Add ${name} now` }),
  claim: (name: string) => ({ short: "On waivers", full: `Claim ${name}` }),
  no: (name: string) => ({ short: "Can't add today", full: `${name} can't be added today` }),
  unknown: (name: string) => ({
    short: "Check waivers",
    full: `Check that ${name} isn't on waivers`,
  }),
} as const;

/** Whether a free player can be added at once (none from an older answer, or when it
 * wasn't worked out). */
export function howToAdd(addable: WaiverMove["addable"] | undefined, name: string): RowTag[] {
  return addable ? [HOW_TO_ADD[addable](name)] : [];
}

/** Why a move's points all come later: a claim runs later, or the game has started. */
function fromNextWeek(move: WaiverMove): RowTag {
  const short = "From next week";
  if (move.addable === "claim" || move.addable === "no") return { short, full: short };
  // A bye or no projection at all: nothing has started, there is just nothing this week.
  const why =
    move.add.projected === 0
      ? `nothing expected from ${move.add.name} this week`
      : `${move.add.name}'s game has started`;
  return { short, full: `${short} (${why})` };
}

/** A warning about the league's position limit, "" where there is none to give. */
function limitTags(limit: number | null | undefined, player: WaiverPlayer): RowTag[] {
  const full = limitText(limit, player);
  return full === "" ? [] : [{ short: "Position limit", full }];
}

/** Sleeper's numbers this old are from before the last week of news. */
const OLD_PROJECTION_HOURS = 7 * 24;

function oldTags(player: WaiverPlayer, now: number): RowTag[] {
  if (!isOld(player.updatedAt, now, OLD_PROJECTION_HOURS)) return [];
  const full = `Sleeper's projection for him: ${ageText(player.updatedAt, now)}`;
  return [{ short: "Old projection", full }];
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
  return `Look again ${day} from ${time}.`;
}

/** Where the moves come from: the usual helper, or the late guillotine bid rule. */
function MovesNote(props: { readonly advice: WaiverAdvice }): JSX.Element {
  const { moves, smallMoves, hasDefenders } = props.advice;
  // Missing from an answer saved or served before the field existed.
  const late = moves.some((move) => typeof move.weeksLeft === "number");
  return (
    <>
      <Sure lineup={null} lateBid={late} platform={undefined} />
      <p>
        {late
          ? "Moves come from projected points over the weeks left (only the next four while more than six teams are in), and each one assumes you win those above it. A bid is a quarter of the money you'd have left for a player who adds 2 or more points a week, else $1."
          : smallMoves
            ? "Moves come from projected points over the next few weeks. Small gains are listed too. These moves have not been shown to beat the most active managers' own."
            : "Moves come from projected points over the next few weeks. They are still being tested against real managers' waiver moves."}
      </p>
      <p>
        This page never makes a claim for you. Check the news before you claim: a role can change
        overnight.
      </p>
      {hasDefenders && (
        <p>We don't have projections for defensive players, so we never suggest dropping them.</p>
      )}
    </>
  );
}

/** The fold for the answer on screen. */
function AboutFor(props: {
  readonly advice: WaiverAdvice;
  readonly now: number;
  readonly out: boolean;
  readonly onRefresh: () => void;
  readonly fresh?: Fresh | undefined;
  readonly sources?: readonly string[];
}): JSX.Element {
  return (
    <AboutWaivers
      advice={props.advice}
      now={props.now}
      // Without pickups there are no moves to explain either.
      out={props.out || props.advice.addsOff === true}
      onRefresh={props.onRefresh}
      readFailed={props.fresh?.failed === true}
      sources={props.sources ?? []}
    />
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
  readonly onOpenTab?: ((id: string) => void) | undefined;
  /** Where the numbers come from, for the fold (ESPN). */
  readonly sources?: readonly string[];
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
  const quiet = !loud && noStream(advice);
  const news = (
    <News
      advice={advice}
      seen={props.seen}
      now={props.now}
      out={out}
      also={quiet ? NO_STREAM : null}
      onOpenTab={props.onOpenTab}
    />
  );
  const about = <AboutFor {...props} out={out} />;
  return (
    <div class="otl-wv">
      <div class="otl-wv-head">
        {props.fresh !== undefined && <Freshness read={props.fresh} what="newer moves" />}
        {tableFirst && table}
        {loud && news}
      </div>
      <div class="otl-wv-left">
        {!out && (
          <MovesSection advice={advice} now={props.now} go={props.go}>
            {about}
          </MovesSection>
        )}
      </div>
      <div class="otl-wv-right">
        <WaiverAside
          advice={advice}
          now={props.now}
          out={out}
          quiet={quiet}
          guillotine={tableFirst ? null : table}
        >
          {!loud && news}
          {/* A knocked-out team has no moves card to hold it. */}
          {out && <div class="ots-card">{about}</div>}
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
  /** What else was checked and needs nothing. */
  readonly also: string | null;
  readonly onOpenTab?: ((id: string) => void) | undefined;
}): JSX.Element | null {
  const { advice, seen, now } = props;
  if (props.out) return null;
  return (
    <AlertsSection
      key={seen?.key}
      advice={advice}
      seen={seen}
      now={now}
      label={playerLabel}
      also={props.also}
      onOpenTab={props.onOpenTab}
    />
  );
}

function WaiverAside(props: {
  readonly advice: WaiverAdvice;
  readonly now: number;
  readonly out: boolean;
  /** No defense to stream: the news card says so among what was checked. */
  readonly quiet: boolean;
  readonly guillotine: JSX.Element | null;
  readonly children: ComponentChildren;
}): JSX.Element {
  const { advice } = props;
  return (
    <>
      {!props.out && !props.quiet && <StreamSection advice={advice} />}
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
      <h2 id="otl-roster-title">Your roster, projected points this week</h2>
      <ul class="otl-rows">
        {advice.roster.map((player) => (
          <li key={player.playerId}>
            <Pic player={player} />
            <span class="otl-row-words">
              <strong>
                <NameNotes player={player} inTable />
              </strong>{" "}
              <span class="op-meta">
                <span class="op-pos" data-pos={player.position ?? undefined}>
                  {player.position ?? "?"}
                </span>{" "}
                {player.team !== null && <span>{player.team}</span>}{" "}
                {advice.played?.includes(player.playerId) && (
                  <Tag short="Played" full="played or playing" />
                )}
              </span>
            </span>{" "}
            <Figure>{shownPoints(player).toFixed(1)}</Figure>
          </li>
        ))}
      </ul>
    </section>
  );
}

const NO_STREAM = "No defense swap to make this week beyond any move above.";

/** This week's defense swaps from the betting line, apart from the moves above. Shown
 * whenever the lines were read, so "no swap" reads differently from "no lines". */
function StreamSection({ advice }: { readonly advice: WaiverAdvice }) {
  // A server from before the stream sends neither field.
  if (!advice.linesAt) return null;
  const streams = advice.streams;
  return (
    <section class="ots-card" aria-labelledby="otl-stream-title">
      <h2 id="otl-stream-title">Defense to stream in week {advice.week}</h2>
      {streams.length === 0 ? (
        <p>{NO_STREAM}</p>
      ) : (
        <ul class="otl-jobs">
          {streams.map((stream) => (
            <StreamItem key={stream.add.playerId} stream={stream} />
          ))}
        </ul>
      )}
    </section>
  );
}

/** The defense card's source and credit, which the license asks us to keep. */
function StreamSource(props: { readonly advice: WaiverAdvice; readonly now: number }) {
  const { linesAt } = props.advice;
  if (!linesAt) return null;
  const age = ageText(linesAt, props.now);
  return (
    <p>
      The defense is for this week only, from the betting line, in default scoring (not your
      league's). Betting lines from <a href="https://github.com/nflverse/nflverse-data">nflverse</a>{" "}
      (CC BY 4.0){age === "" ? "" : `, read ${age.replace(" old", " ago")}`}.
    </p>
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
        tags={[
          ...(stream.bid === null ? [] : [{ short: `Bid $${stream.bid}` }]),
          ...howToAdd(stream.addable, stream.add.name),
          ...(current === null
            ? [{ short: "DEF spot empty", full: "Your DEF spot is empty" }]
            : []),
          ...(stream.needsDrop
            ? [{ short: "Roster full", full: "Your roster is full, so drop someone to make room" }]
            : []),
        ]}
        by={[current === null || same ? "" : `${playerLabel(current)} projects ${now}`]}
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
  const noneHelp = advice.trending.every(
    (trend) => trend.gain <= 0 && !suggested.has(trend.player.playerId),
  );
  return (
    <section class="ots-card" aria-labelledby="otl-trend-title">
      <h2 id="otl-trend-title">Trending on Sleeper, free in your league</h2>
      {advice.trending.length === 0 ? (
        <p>None of the players most added across Sleeper today is free here.</p>
      ) : (
        <>
          {noneHelp && <p>None of these would improve your lineup.</p>}
          <ol class="otl-jobs">
            {advice.trending.map((trend) => (
              <TrendItem
                key={trend.player.playerId}
                trend={trend}
                now={props.now}
                pageOld={isOld(advice.projectionsAt, props.now)}
                suggested={suggested.has(trend.player.playerId)}
              />
            ))}
          </ol>
        </>
      )}
    </section>
  );
}

function TrendingSource(props: { readonly advice: WaiverAdvice; readonly now: number }) {
  const { trendingAt } = props.advice;
  if (trendingAt === null) return null;
  const age = ageText(trendingAt, props.now);
  return (
    <p>
      A fast-rising add count is often the first sign of news (an injury ahead of him, a new role).
      Trending data from Sleeper{age === "" ? "" : `, ${age}`}.
    </p>
  );
}

export function trendWorth(trend: WaiverTrend): string {
  const drop =
    trend.drop !== null
      ? `, dropping ${playerLabel(trend.drop)}`
      : trend.toIr
        ? `, moving ${playerLabel(trend.toIr)} to IR`
        : "";
  if (trend.gain <= 0) return "";
  const points = `+${trend.gain.toFixed(1)} pts for you${drop}`;
  return trend.worthClaim ? points : `${points}: not worth a claim yet`;
}

function TrendItem(props: {
  readonly trend: WaiverTrend;
  readonly now: number;
  readonly pageOld: boolean;
  /** Already suggested in a move or a defense card above. */
  readonly suggested: boolean;
}): JSX.Element {
  const { trend } = props;
  return (
    <li class="otl-advice otl-row">
      <PlayerRow
        first={<Half player={trend.player} text={<NameNotes player={trend.player} />} />}
        tags={[
          ...(props.suggested ? [{ short: "Suggested above" }] : []),
          ...(!props.suggested && trend.worthClaim
            ? howToAdd(trend.addable, trend.player.name)
            : []),
          ...limitTags(trend.overLimit, trend.player),
          ...(props.pageOld ? [] : oldTags(trend.player, props.now)),
        ]}
        by={[props.suggested ? "" : trendWorth(trend)]}
        points={trend.adds.toLocaleString("en-US")}
        span="adds"
      />
    </li>
  );
}

/** A league site locks a roster spot once that player's game starts: say so when it is why
 * there is no move. */
export function LockNote(props: {
  hold: WaiverAdvice["lockHold"];
  platform: "sleeper" | "espn" | undefined;
}) {
  const site = props.platform === "sleeper" ? "Sleeper" : "ESPN";
  if (props.hold === "ir") {
    return (
      <p>
        A player in injured reserve has to come out before you can add anyone, and {site} has them
        locked because their game has started. Look again on Tuesday.
      </p>
    );
  }
  if (props.hold === "drops") {
    return (
      <p>
        The players you would drop have games that have started, so {site} keeps them locked. Look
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
  /** Nobody can be added in this league anyway, so that is no reason to do it. */
  readonly addsOff: boolean;
}): JSX.Element {
  return (
    <>
      {(props.returns ?? []).map((back) => (
        <p key={back.player.playerId} class="otl-ir">
          {back.drop?.playerId === back.player.playerId ? (
            <>
              <strong>Drop {playerLabel(back.player)}</strong>.{" "}
              {props.addsOff
                ? "He may not stay in IR, and your roster has no room for him."
                : "He may not stay in IR, your roster has no room for him, and you can't add anyone while he's there."}
            </>
          ) : (
            <>
              <strong>Move {playerLabel(back.player)} out of IR</strong>.{" "}
              {props.addsOff
                ? "He may not stay there."
                : "He may not stay there, and you can't add anyone until he's out."}
              {irRoom(back)}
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
  /** The heading already says the numbers are old: no row need say it again. */
  readonly pageOld: boolean;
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
        tags={[
          ...(move.bid === null ? [] : [{ short: `Bid $${move.bid}` }]),
          ...howToAdd(move.addable, move.add.name),
          ...(move.fromNextWeek ? [fromNextWeek(move)] : []),
          ...limitTags(move.overLimit, move.add),
          ...(props.pageOld ? [] : oldTags(move.add, props.now)),
        ]}
        by={[order === "" ? "" : <span class="otl-hurt">{order}</span>]}
        points={`+${move.gain.toFixed(1)} pts`}
        span={dotted(weeks, props.small ? "small gain" : "") || null}
      />
    </li>
  );
}

/** The parts of a line that say something, with dots between. */
function dotted(...parts: readonly string[]): string {
  return parts.filter((part) => part !== "").join(" · ");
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
