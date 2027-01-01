/**
 * The Waivers tab: pick a Sleeper league and your username (or the ESPN league the
 * extension sent), then see this week's best adds (with the drop and a FAAB bid), your
 * expected lineup, and how old the projections behind it are. Read-only.
 */
import { AfterDrop } from "./OverRosterCard";
import { afterDrops } from "./after-drops";
import { Problem } from "../site/Problem";
import { outOf } from "./guillotine-week";
import { Figure } from "./TeamRow";
import { PicturesFrom } from "./pics";
import { Half, PlayerRow, Tag } from "./PlayerRow";
import { MoneySheet, MoneyTag } from "./MoneyTag";
import { PlayerMeta } from "../ui/PlayerMeta";
import { GoLink, type Go } from "./GoLink";
import { HandPart, useHandOff, type Hand } from "./hand-off";
import { ClaimsFrom, ClaimsWhose, MyClaims } from "./my-claims";
import type { Pickup } from "./hand-steps";
import {
  AllMarked,
  DoneButton,
  DoneLines,
  isMarked,
  MarkNote,
  MarkedLeague,
  whoseMarks,
  OneDefense,
  MarksContext,
  type MarkedJob,
} from "./marked";
import { marking, pickupMark, startsOneDefense, streamMark } from "./this-week";
import type { TextStore } from "../dashboard/remembered";
import { cloneElement, createContext, type ComponentChildren, type JSX } from "preact";
import { Tap, TapName, withNames } from "../player/Tap";
import { FindPlayer } from "./FindPlayer";
import { DropChoices, DropKnown, DropsLeague, type Known } from "./DropChoices";
import { onHisBye } from "./seat-game";
import type { Asking } from "./find-player";
import { FreePlayers, type FreeShown } from "./FreePlayers";
import { YourBench } from "./YourBench";
import { Followed } from "./Followed";
import { CalmMark } from "./calm";
import { useContext, useEffect, useMemo, useState } from "preact/hooks";

import type {
  Guillotine,
  WaiverAdvice,
  WaiverMove,
  WaiverStream,
  WaiverTrend,
} from "../core/api.gen";
import { ratesDefenders } from "../core/idp";
import { about, asShown, ifHePlays, shownPoints, sinceRead } from "./counted";
import {
  howToAdd,
  limitTags,
  lineTotals,
  MoveRow,
  oldNumbers,
  oldTags,
  pickupMove,
  SMALL_GAIN,
  streamMove,
} from "./move-row";
import { GuillotineSection } from "./Guillotine";
import {
  ageText,
  weeklySourceText,
  loadLeagueAdvice,
  chosenLeague,
  loadEspnAdvice,
  rememberEspnLeagues,
  newsWindowText,
  type Loaded,
  type LoadedLeagues,
  type ServerRead,
} from "./load";
import { loadListedEspn, dropListedRead } from "./espn-listed";

import { About } from "../site/About";
import { useSlide } from "../ui/motion";
import {
  alertsHow,
  AlertsFold,
  AlertsSection,
  moveId,
  useSortedAlerts,
  type SeenStore,
} from "./NewsAlerts";
import { NeedsKey } from "./NeedsKey";
import type { LeagueTab, TabProps } from "./types";
import { keptAdvice, keptLineup } from "./kept";
import { Loading } from "./Loading";
import { chosenEspnLeague, keepOpenedEspnLeague } from "./espn-choice";
import { WhatChanged, useNews, waiverItemHolds, whatChangedWaivers } from "./what-changed";
import { Freshness, Since, useLiveRead, type Fresh } from "./keep-current";
import { isOld } from "./age";
import { Stale } from "./Stale";
import { Sure } from "./Sure";
import { useTwoColumns } from "./two-columns";
import { nextWeeks } from "./weeks";
import { autoRefreshMs, LockNote, lookAgainText } from "./waiver-words";
import { WHY_WAIVERS } from "../site/why-differ";
import { NoEspnLeague } from "./NoEspnLeague";
import { SpotLineup, SpotRows } from "./spot-rows";

export interface PanelProps extends Omit<TabProps, "platform" | "token"> {
  readonly token: string;
  readonly onKey: (key: string) => void;
}

/** The sheet of moves, for the button under the pickups; absent where it can't be opened. */
interface HandOverValue {
  readonly hand: Hand;
  readonly check: () => Promise<unknown>;
  readonly now: () => number;
}
const HandContext = createContext<HandOverValue | null>(null);

function HandOver(props: {
  readonly hand: Hand;
  readonly read: { readonly ask: () => Promise<unknown>; readonly kept?: boolean | undefined };
  readonly now: () => number;
  readonly platform: ServerRead | "espn";
  readonly children: ComponentChildren;
}): JSX.Element {
  const { hand, read, now, platform } = props;
  // Nothing to tick off against on Yahoo, and the last visit's pickups may be gone.
  const value = platform === "yahoo" || read.kept === true ? null : { hand, check: read.ask, now };
  return <HandContext.Provider value={value}>{props.children}</HandContext.Provider>;
}

/** A league the server reads itself (Sleeper or Yahoo). */
function ServerPanel(props: PanelProps & { readonly platform: ServerRead }): JSX.Element {
  const { serverUrl, storage, fetch, now, token } = props;
  // The league is chosen in the bar above the tabs (LeagueChooser): changing it shows
  // this panel again from the start.
  const platform = props.platform;
  const choice = chosenLeague(storage, platform);
  const hand = useHandOff(choice?.leagueId ?? "", now);
  const read = useLiveRead<Loaded>({
    key:
      choice === null ? null : [serverUrl, token, choice.leagueId, choice.username].join("\u0000"),
    read: (refresh) =>
      choice === null
        ? Promise.resolve<Loaded>({ kind: "problem", message: "" })
        : loadLeagueAdvice(
            ...([fetch, serverUrl, token, { platform, ...choice }] as const),
            refresh || hand.fresh(),
          ),
    now,
    // In a news window the server says how soon its news may have moved on.
    pace: (shown) => (shown.kind === "ok" ? autoRefreshMs(shown.advice) : null),
    // Nothing Yahoo said is kept in the browser.
    kept:
      choice === null || platform === "yahoo"
        ? null
        : keptAdvice({ storage, token, platform, ...choice }),
  });
  const retry = read.refresh;
  const news = useNews(
    read.loaded?.kind === "ok" ? read.loaded.advice : null,
    read.arrivedAt,
    whatChangedWaivers,
    waiverItemHolds,
  );
  if (choice === null) return <></>;
  // Yahoo's money is not read: its tag stays words.
  const money =
    platform === "sleeper"
      ? { ...props, platform, leagueId: choice.leagueId, username: choice.username }
      : null;
  return (
    <HandOver hand={hand} read={read} now={now} platform={platform}>
      <MoneySheet place={money}>
        <Body
          loaded={read.loaded}
          fresh={read}
          news={<WhatChanged news={news.news} now={now()} onDismiss={news.dismiss} />}
          now={now()}
          onKey={props.onKey}
          onRetry={retry}
          onOpenTab={props.onOpenTab}
          go={{ platform, leagueId: choice.leagueId }}
          find={<FindPlayer key={choice.leagueId} {...props} {...choice} />}
          free={freeCard(props, platform, choice.leagueId, choice.username)}
          marks={{ storage, token, platform, leagueId: choice.leagueId, username: choice.username }}
          onAgain={read.restart}
          // So there "new" can't be told either.
          seen={
            platform === "yahoo"
              ? undefined
              : { storage, key: `${platform}:${choice.leagueId}:${choice.username.toLowerCase()}` }
          }
        />
      </MoneySheet>
    </HandOver>
  );
}

/** The card that lists a league's free players; none for Yahoo, which has no list to read. */
function freeCard(
  props: PanelProps,
  platform: ServerRead | "espn",
  leagueId: string,
  username: string | null,
): JSX.Element | undefined {
  if (platform === "yahoo") return undefined;
  return (
    <FreePlayers
      key={leagueId}
      {...props}
      platform={platform}
      leagueId={leagueId}
      username={username}
    />
  );
}

export { ESPN_CHOICE_KEY } from "./load";

/** The ESPN league's pickups, and the sheet of moves for them. */
function useEspnRead(props: PanelProps, leagueId: string | null) {
  const { serverUrl, storage, fetch, now, token } = props;
  const hand = useHandOff(leagueId ?? "", now);
  const read = useLiveRead<Loaded>({
    key: leagueId === null ? null : [serverUrl, token, leagueId].join("\u0000"),
    read: () =>
      leagueId === null
        ? Promise.resolve<Loaded>({ kind: "problem", message: "" })
        : loadEspnAdvice(fetch, serverUrl, token, leagueId),
    now,
    kept:
      leagueId === null
        ? null
        : keptAdvice({ storage, token, platform: "espn", leagueId, username: null }),
  });
  return { read, hand };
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
    void loadListedEspn(fetch, serverUrl, token, {
      shown: chosenEspnLeague(storage),
      quick: true,
    }).then((result) => {
      if (!live) return;
      rememberEspnLeagues(storage, result, token);
      const first = result.kind === "ok" ? result.leagues[0] : undefined;
      if (first !== undefined) keepOpenedEspnLeague(storage, first.leagueId);
      setLeagues(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, attempt]);

  const known = leagues?.kind === "ok" ? leagues.leagues : [];
  const league = known.find((k) => k.leagueId === chosen) ?? known[0] ?? null;
  const leagueId = league?.leagueId ?? null;
  const { read, hand } = useEspnRead(props, leagueId);
  const { loaded } = read;
  const news = useNews(
    loaded?.kind === "ok" ? loaded.advice : null,
    read.arrivedAt,
    whatChangedWaivers,
    waiverItemHolds,
  );

  const retryList = (): void => {
    dropListedRead(fetch);
    setAttempt((n) => n + 1);
  };
  if (leagues === null)
    return (
      <Loading shape="tab" onAgain={retryList}>
        Looking for your ESPN leagues…
      </Loading>
    );
  if (leagues.kind !== "ok") {
    return <Body loaded={leagues} now={now()} onKey={props.onKey} onRetry={retryList} />;
  }
  if (league === null) return <NoEspnLeague onRetry={retryList} storage={storage} token={token} />;
  return (
    <HandOver hand={hand} read={read} now={now} platform="espn">
      <MoneySheet place={{ ...props, platform: "espn", leagueId: league.leagueId, username: null }}>
        <Body
          loaded={loaded}
          fresh={read}
          news={<WhatChanged news={news.news} now={now()} onDismiss={news.dismiss} />}
          now={now()}
          onKey={props.onKey}
          onRetry={read.refresh}
          onOpenTab={props.onOpenTab}
          go={{ platform: "espn", leagueId: league.leagueId }}
          find={
            <FindPlayer
              key={league.leagueId}
              {...props}
              platform="espn"
              leagueId={league.leagueId}
              username={null}
            />
          }
          free={freeCard(props, "espn", league.leagueId, null)}
          onAgain={read.restart}
          seen={{ storage, key: `espn:${league.leagueId}` }}
          marks={{ storage, token, platform: "espn", leagueId: league.leagueId, username: null }}
          sources={espnSources(loaded, league.readAt, now())}
          visit={league.readAt}
        />
      </MoneySheet>
    </HandOver>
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

/** The league whose jobs can be marked done. */
interface Marked {
  readonly storage: TextStore;
  readonly token: string;
  readonly platform: "sleeper" | "espn" | "yahoo";
  readonly leagueId: string;
  readonly username: string | null;
}

/** One league's advice, with its marks. */
function marked(
  marks: Marked | undefined,
  advice: WaiverAdvice,
  now: number,
  page: JSX.Element,
): JSX.Element {
  if (marks === undefined) return page;
  const kept = keptLineup(marks).find(now)?.answer;
  const lineup = kept?.kind === "ok" ? kept.lineup : null;
  const one = lineup !== null && startsOneDefense(lineup);
  return (
    <OneDefense.Provider value={one}>
      <MarkedLeague {...marks} advice={advice} now={now}>
        <ClaimsWhose.Provider value={whoseMarks(marks)}>
          <SpotLineup.Provider value={lineup}>{page}</SpotLineup.Provider>
        </ClaimsWhose.Provider>
      </MarkedLeague>
    </OneDefense.Provider>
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
  /** The card that looks a player up by name (FindPlayer). */
  readonly find?: JSX.Element;
  /** The card that lists the free players (FreePlayers). */
  readonly free?: JSX.Element | undefined;
  readonly now: number;
  readonly onKey: (key: string) => void;
  readonly onRetry: () => void;
  /** Gives up on the read under way and sends a new one (the waiting line's button). */
  readonly onAgain?: (() => void) | undefined;
  readonly onOpenTab?: ((id: string) => void) | undefined;
  /** Where the numbers come from, for the fold (ESPN). */
  readonly sources?: readonly string[];
  /** Whose jobs can be marked done. */
  readonly marks?: Marked;
  /** When an ESPN league was last read there. */
  readonly visit?: string | undefined;
}): JSX.Element {
  const { loaded } = props;
  if (loaded === null)
    return (
      <Loading shape="tab" onAgain={props.onAgain}>
        Reading your league…
      </Loading>
    );
  if (loaded.kind === "ok")
    return marked(
      props.marks,
      loaded.advice,
      props.now,
      <AdviceView
        advice={loaded.advice}
        now={props.now}
        onRefresh={props.onRetry}
        seen={props.seen}
        fresh={props.fresh}
        news={props.news}
        onOpenTab={props.onOpenTab}
        {...(props.sources ? { sources: props.sources } : {})}
        visit={props.visit}
        {...(props.go ? { go: props.go } : {})}
        find={props.find}
        free={props.free}
      />,
    );
  if (loaded.kind === "needs-key")
    return <NeedsKey wrongKey={loaded.wrongKey} onKey={props.onKey} />;
  if (loaded.kind === "stale")
    return (
      <Stale
        message={loaded.message}
        leagueId={props.go?.leagueId}
        over={loaded.over}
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

/** Over the moves of a league that keeps its players: what they leave out (issue #1567). */
const KEEPS_PLAYERS =
  "This league keeps its players. These moves count this season only, and players worth " +
  "keeping are never the drop.";

/** Whether the first claim is worth enough to stand large: a small gain never is. */
const leads = (move: WaiverMove | undefined): boolean =>
  move !== undefined && move.gain >= SMALL_GAIN;

/** The money left to bid, and how old the numbers are once that matters. */
function MoveTags(props: {
  readonly advice: WaiverAdvice;
  readonly now: number;
  /** After a sentence, on its last line where there is room. */
  readonly inline?: boolean;
}): JSX.Element {
  const { advice } = props;
  const Box = props.inline === true ? "span" : "p";
  return (
    <Box class="otl-heading-tags">
      <MoneyTag advice={advice} />
      {isOld(advice.projectionsAt, props.now) && (
        <Tag short={ageText(advice.projectionsAt, props.now)} />
      )}
    </Box>
  );
}

/** Whether the moves card would only say that there is nothing: no move, nobody to move out
 * of IR, no lock or note to read, no defense to add, not over the limit, and pickups on. */
function nothingToClaim(advice: WaiverAdvice): boolean {
  const lists = [
    advice.moves,
    streamed(advice),
    advice.irReturns ?? [],
    advice.notes ?? [],
    advice.resting ?? [],
  ];
  if (lists.some((list) => list.length > 0)) return false;
  return !advice.lockHold && !advice.lookAgain && !advice.overRoster && advice.addsOff !== true;
}

/** The moves card with nothing to claim: one calm row. */
function QuietMoves(props: {
  readonly advice: WaiverAdvice;
  readonly now: number;
  /** The tab's fold, where no free players card takes it. */
  readonly children: ComponentChildren;
}): JSX.Element {
  const { advice } = props;
  return (
    <section class="ots-card otl-week otl-flat" aria-labelledby="otl-moves-title">
      <h2 id="otl-moves-title" class="ot-sr" tabIndex={-1} data-page-heading>
        {movesTitle(advice)}
      </h2>
      <SpotRows advice={advice} />
      <div class="otl-calm">
        <CalmMark />
        <p class="otl-calm-words">
          {noMovesText(advice)} <MoveTags advice={advice} now={props.now} inline />
        </p>
        <MyClaims advice={advice} now={props.now} />
      </div>
      {props.children}
    </section>
  );
}

/** This week's claims, with the injured reserve notices that block them. */
function MovesSection(props: {
  readonly advice: WaiverAdvice;
  readonly now: number;
  /** Given when nothing to do follows this card. */
  readonly go: Go | undefined;
  readonly onSet: (() => void) | undefined;
  /** Named where a lock is the site's, with or without the button. */
  readonly platform: Go["platform"] | undefined;
  /** The tab's fold of explanations, last in this card. */
  readonly children: ComponentChildren;
}): JSX.Element {
  const { advice } = props;
  const marks = useContext(MarksContext);
  const { moves, marked, all } = useWaiverMarks(advice);
  const list = useSlide<HTMLOListElement>(moves.map((move) => move.add.playerId).join(), true);
  if (nothingToClaim(advice)) {
    return (
      <QuietMoves advice={advice} now={props.now}>
        {props.children}
      </QuietMoves>
    );
  }
  return (
    <section
      class={leads(moves[0]) ? "ots-card otl-leadcard" : "ots-card"}
      aria-labelledby="otl-moves-title"
    >
      <MoveTags advice={advice} now={props.now} />
      <h2 id="otl-moves-title" tabIndex={-1} data-page-heading>
        {movesTitle(advice)}
      </h2>
      <SpotRows advice={advice} />
      {[...(advice.notes ?? []), ...(advice.resting ?? [])].map((line) => (
        <p key={line} class="otl-window">
          {line}
        </p>
      ))}
      <IrNotices
        returns={advice.irReturns}
        over={advice.overRoster}
        addsOff={advice.addsOff === true}
      />
      <LockNote hold={advice.lockHold} platform={props.platform} />
      {advice.moves.length === 0 ? (
        !advice.lockHold && <p>{noMovesText(advice)}</p>
      ) : (
        <>
          {advice.keepsPlayers && <p class="otl-note">{KEEPS_PLAYERS}</p>}
          <ol ref={list} class="otl-jobs">
            {moves.map((move, i) => (
              <li
                key={move.add.playerId}
                data-lead={i === 0 && leads(move) ? "" : undefined}
                id={moveId(move.add.playerId)}
                tabIndex={-1}
                class="otl-advice otl-row"
                data-row
              >
                <MoveRow move={pickupMove(move, advice, props.now)} />
                <DoneButton
                  {...moveJob(move)}
                  mark={moveJob(move).mark}
                  what={pickupMove(move, advice, props.now).first.text}
                />
                {i === 0 && <OtherDrops move={move} advice={advice} />}
              </li>
            ))}
          </ol>
        </>
      )}
      {marks !== null && all && <AllMarked count={marked.length} />}
      <DoneLines jobs={marked} />
      <GoLink go={props.go} onSet={props.onSet} plain={all} />
      <MyClaims advice={advice} now={props.now} />
      {advice.lookAgain && <p class="otl-window">{lookAgainText(advice.lookAgain)}</p>}
      {props.children}
    </section>
  );
}

/** The league the free players card was given, or null where it isn't that card. */
function leagueOf(card: JSX.Element | undefined): Asking | null {
  const given = card?.props as Partial<Asking> | undefined;
  return typeof given?.fetch === "function" && typeof given.leagueId === "string"
    ? (given as Asking)
    : null;
}

/** "Players you follow", under the free players and in their league. */
function FollowedHere(): JSX.Element | null {
  const league = useContext(DropsLeague);
  return league === null ? null : <Followed key={league.leagueId} asking={league} />;
}

/** "Your bench against the free players", under them and in their league. */
function BenchHere(props: {
  readonly advice: WaiverAdvice;
  readonly shown: FreeShown;
}): JSX.Element | null {
  const league = useContext(DropsLeague);
  if (league === null || league.platform === "yahoo") return null;
  const { advice, shown } = props;
  return (
    <YourBench
      answer={shown.answer}
      order={shown.order}
      starters={advice.starters}
      played={advice.played}
      platform={league.platform}
    />
  );
}

/** The bench's card, once the free players have said what yours are worth. */
function useYourBench(advice: WaiverAdvice) {
  const [shown, setShown] = useState<FreeShown | null>(null);
  const mine = shown?.answer.mine?.length ?? 0;
  const yours = shown === null || mine === 0 ? null : <BenchHere advice={advice} shown={shown} />;
  return { onShown: setShown, yours };
}

/** "Drop someone else" under the first move, whose number is the one the list starts from
 * (a later move is priced after the moves before it, which the list doesn't know). Not
 * while the team is over its roster limit, where the page's drops come first. */
function OtherDrops(props: {
  readonly move: WaiverMove;
  readonly advice: WaiverAdvice;
}): JSX.Element | null {
  const league = useContext(DropsLeague);
  const { move, advice } = props;
  if (league === null || move.drop === null || advice.overRoster) return null;
  return <DropChoices {...league} add={move.add} brief />;
}

/** The moves card's title; a league with pickups switched off is told so (issue #1565). */
function movesTitle(advice: WaiverAdvice): string {
  return advice.addsOff === true
    ? "Your league has pickups switched off"
    : `Week ${advice.week} waiver moves`;
}

/** What the card says without a move. */
function noMovesText(advice: WaiverAdvice): string {
  if (advice.addsOff === true) return "Your commissioner can turn pickups back on in Sleeper.";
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
  readonly fresh?: Fresh | undefined;
  readonly sources: readonly string[];
  readonly visit: string | undefined;
  readonly platform: Go["platform"] | undefined;
}): JSX.Element {
  const { advice, now, out } = props;
  const age = ageText(advice.projectionsAt, now);
  const newsLine = props.readFailed ? "" : newsWindowText(advice.newsWindow, advice.refreshSeconds);
  const lines = [
    age === "" ? "Projection age unknown." : "",
    ...props.sources,
    hasShownNumbers(advice)
      ? "This week's points: average of Sleeper's and ESPN's projections. Moves are still worked out from Sleeper's."
      : "",
    newsLine,
    weeklySourceText(advice.weeklySource),
    advice.wednesdayForecast
      ? "For quarterbacks, running backs, receivers and tight ends, this week's points are Sleeper's and the weeks after come from our Wednesday forecast."
      : "",
    advice.lookAgain && !out ? "Late news often changes this: look again then." : "",
    hasShownNumbers(advice) || isAveraged(advice) ? WHY_WAIVERS : "",
  ].filter((line) => line !== "");
  return (
    <About
      state={<Since read={props.fresh} at={advice.projectionsAt} now={now} visit={props.visit} />}
    >
      <p>
        <button
          type="button"
          class="otl-refresh"
          data-busy={props.fresh?.checking === true}
          onClick={props.onRefresh}
        >
          Refresh
        </button>
      </p>
      {lines.map((line) => (
        <p key={line}>{line}</p>
      ))}
      <MarkNote
        jobs={[
          ...advice.moves.map(moveJob),
          ...(advice.linesAt ? advice.streams : []).map(streamJob),
          ...(advice.irReturns ?? []).map((b) => ({ mark: `ir-${b.player.playerId}` })),
        ]}
      />
      {!out && <MovesNote advice={advice} platform={props.platform} />}
      {!out && (
        <>
          {suggestedAges(advice, now).map(({ add, line }) => (
            <p key={add.playerId}>{withNames(line, [add])}</p>
          ))}
          <p>{alertsHow(props.platform)}</p>
          <StreamSource advice={advice} now={now} />
        </>
      )}
      <TrendingSource advice={advice} now={now} />
    </About>
  );
}

/** Whether any number printed for this week is the average of the two sites'. */
function hasShownNumbers(advice: WaiverAdvice): boolean {
  return [...advice.roster, ...advice.moves.map((m) => m.add)].some((p) => p.shown !== undefined);
}

/** How old Sleeper's numbers on each suggested player are: news may have moved since. */
function suggestedAges(advice: WaiverAdvice, now: number) {
  return advice.moves.flatMap(({ add }) => {
    const age = ageText(add.updatedAt, now);
    return age === "" ? [] : [{ add, line: `Sleeper's projection for ${add.name}: ${age}.` }];
  });
}

/** Where the moves come from: the usual helper, or the late guillotine bid rule. */
function MovesNote(props: {
  readonly advice: WaiverAdvice;
  readonly platform: Go["platform"] | undefined;
}): JSX.Element {
  const { moves, smallMoves, hasDefenders } = props.advice;
  // Missing from an answer saved or served before the field existed.
  const late = moves.some((move) => typeof move.weeksLeft === "number");
  const weeks = props.advice.lastWeek === true ? 1 : moves[0]?.weeks;
  const span =
    weeks === 1
      ? "for this week"
      : `over the ${weeks === undefined ? "next few weeks" : nextWeeks(weeks)}, this week counting most`;
  return (
    <>
      <Sure lineup={null} lateBid={late} platform={undefined} />
      <p>
        {late
          ? "Moves come from projected points over the weeks left (only the next four while more than six teams are in), and each one assumes you win those above it. A bid is a quarter of the money you'd have left for a player who adds 2 or more points a week, else $1."
          : smallMoves
            ? `Moves come from projected points ${span}. Small gains are listed too. These moves have not been shown to beat the most active managers' own.`
            : `Moves come from projected points ${span}. They are still being tested against real managers' waiver moves.`}
      </p>
      <p>
        This page never makes a claim for you. Check the news before you claim: a role can change
        overnight.
      </p>
      {hasDefenders && (
        <p>
          {ratesDefenders(props.platform)
            ? "We never suggest dropping a defensive player."
            : "We don't have projections for defensive players, so we never suggest dropping them."}
        </p>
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
  /** When an ESPN league was last read there. */
  readonly visit?: string | undefined;
  readonly go?: Go | undefined;
}): JSX.Element {
  return (
    <AboutWaivers
      advice={props.advice}
      now={props.now}
      // Without pickups there are no moves to explain either.
      out={props.out || props.advice.addsOff === true}
      onRefresh={props.onRefresh}
      readFailed={props.fresh?.failed === true}
      fresh={props.fresh}
      sources={props.sources ?? []}
      visit={props.visit}
      platform={props.go?.platform}
    />
  );
}

/** A knocked-out team: the teams still in and nothing else (issue #1463). */
function OnlyTable(props: {
  readonly league: Guillotine;
  readonly fresh?: Fresh | undefined;
}): JSX.Element {
  return (
    <div class="otl-wv">
      <div class="otl-wv-head">
        {props.fresh !== undefined && <Freshness read={props.fresh} what="newer moves" />}
        <GuillotineSection league={props.league} />
      </div>
    </div>
  );
}

/** What "Other drops" says of a player: whether the page starts him, and whether the kept
 * lineup for this week has him on a bye. */
function useKnown(advice: WaiverAdvice): Known {
  const lineup = useContext(SpotLineup);
  return useMemo(() => {
    const week = lineup?.week === advice.week ? lineup : null;
    const players = [
      ...(week?.best ?? []).map((seat) => seat.player),
      ...(week?.bench ?? []),
      ...(week?.reserve ?? []),
    ];
    const byes = [
      ...players.flatMap((p) => (p !== null && onHisBye(p) ? [p.playerId] : [])),
      ...(week?.holes ?? []).flatMap((h) => (h.onBye && h.player ? [h.player.playerId] : [])),
    ];
    return { starters: new Set(advice.starters), byes: new Set(byes) };
  }, [advice, lineup]);
}

export function AdviceView(props: Parameters<typeof PlayingView>[0]): JSX.Element {
  const over = props.advice.overRoster;
  const advice = useMemo(() => afterDrops(props.advice, over), [props.advice, over]);
  const known = useKnown(advice);
  const league = outOf(props.advice.guillotine);
  if (league !== null) return <OnlyTable league={league} fresh={props.fresh} />;
  return (
    // The free players card knows the league: the first move asks about its drops with it.
    <DropsLeague.Provider value={leagueOf(props.free)}>
      <DropKnown.Provider value={known}>
        <AfterDrop over={over} go={props.go} more={props.advice.moves.length > 0}>
          {/* The card over the limit has the button to the site already. */}
          <PlayingView {...props} advice={advice} {...(over ? { go: undefined } : {})} />
        </AfterDrop>
      </DropKnown.Provider>
    </DropsLeague.Provider>
  );
}

function PlayingView(props: {
  readonly advice: WaiverAdvice;
  readonly now: number;
  readonly onRefresh: () => void;
  readonly seen?: SeenStore | undefined;
  /** The live read behind `advice`: says when it may be older than it looks. */
  readonly fresh?: Fresh | undefined;
  readonly news?: JSX.Element | undefined;
  /** Where the moves are made, for the link under them. */
  readonly go?: Go | undefined;
  readonly find?: JSX.Element | undefined;
  readonly free?: JSX.Element | undefined;
  readonly onOpenTab?: ((id: string) => void) | undefined;
  /** Where the numbers come from, for the fold (ESPN). */
  readonly sources?: readonly string[];
  /** When an ESPN league was last read there. */
  readonly visit?: string | undefined;
}): JSX.Element {
  const { advice } = props;
  // A knocked-out team has nothing to claim: no moves card, no news about its players.
  const out = advice.guillotine?.youAreOut === true;
  const { table, tableFirst } = teamsTable(advice, out);
  const { alerts, first, later, quiet } = useNewsCard(props, out);
  const about = <AboutFor {...props} out={out} />;
  // On a phone the defense follows the moves; with a second column it stands beside them.
  const beside = useTwoColumns();
  const defense = !out && !quiet && <StreamSection advice={advice} />;
  const { onShown, yours } = useYourBench(advice);
  const { free, foot, find } = freeCards(props, advice, out, about, onShown, yours);
  // With your bench beside the free players, the roster's own card would say it twice.
  const [rosterBelow, rosterAside] = rosterPlace(advice, beside, yours !== null);
  return (
    <ClaimsFrom.Provider value={advice}>
      <div class="otl-wv">
        <div class="otl-wv-head">
          {props.fresh !== undefined && <Freshness read={props.fresh} what="newer moves" />}
          {tableFirst && table}
          {first}
        </div>
        <div class="otl-wv-left">
          {!out && (
            <MovesColumn
              advice={advice}
              now={props.now}
              go={props.go}
              about={foot ? null : about}
              beside={beside}
            >
              {!beside && defense}
            </MovesColumn>
          )}
          {!out && <AlertsFold advice={advice} alerts={alerts} onOpenTab={props.onOpenTab} />}
          {beside && free}
        </div>
        <div class="otl-wv-right">
          <WaiverAside
            advice={advice}
            now={props.now}
            defense={beside && defense}
            guillotine={tableFirst ? null : table}
            find={find}
            free={!beside && free}
          >
            {later}
            {/* A knocked-out team has no moves card to hold it. */}
            {out && <div class="ots-card">{about}</div>}
            {/* The moves and free players run long beside it: the roster fills this side. */}
            {rosterAside}
          </WaiverAside>
        </div>
        {rosterBelow}
        {props.news}
      </div>
    </ClaimsFrom.Provider>
  );
}

/** The roster's card, under the moves in one column; with a second column it fills the side
 * one, as the moves and free players run long beside it. [below, aside]. */
function rosterPlace(advice: WaiverAdvice, beside: boolean, gone: boolean) {
  const card = gone ? null : (
    <div class="otl-wv-roster">
      <RosterSection advice={advice} />
    </div>
  );
  return beside ? [null, card] : [card, null];
}

/** The free players card (null where there is none), which takes the tab's fold where the
 * moves card is only its calm row (`foot`); and the look-up's own card where it has no list to
 * stand in. */
function freeCards(
  cards: Parameters<typeof freeFor>[0],
  advice: WaiverAdvice,
  out: boolean,
  about: JSX.Element,
  onShown: (shown: FreeShown) => void,
  yours: JSX.Element | null,
): {
  readonly free: JSX.Element | null;
  readonly foot: boolean;
  readonly find: JSX.Element | null;
} {
  const card = freeFor(cards, advice, out);
  if (card === null) return { free: null, foot: false, find: findFor(cards.find, advice, out) };
  const foot = nothingToClaim(advice);
  const list = cloneElement(card, { onShown, ...(foot ? { foot: about } : {}) });
  return {
    free: (
      <>
        {list}
        {yours}
        <FollowedHere />
      </>
    ),
    foot,
    find: null,
  };
}

/** The news card and where it goes: news that asks for something leads the tab (`first`),
 * "no news" stands last (`later`), and what the moves cover folds under them (`alerts`). */
function useNewsCard(
  props: {
    readonly advice: WaiverAdvice;
    readonly now: number;
    readonly seen?: SeenStore | undefined;
    readonly onOpenTab?: ((id: string) => void) | undefined;
  },
  out: boolean,
) {
  const { advice } = props;
  const alerts = useSortedAlerts(advice, out ? undefined : props.seen, props.now);
  const loud = !out && alerts.above.length + alerts.back.length > 0;
  const silent = !out && !loud && alerts.below.length === 0;
  const quiet = silent && noStream(advice);
  const card = (
    <AlertsSection
      advice={advice}
      alerts={alerts}
      also={quiet ? noStreamText(advice) : null}
      onOpenTab={props.onOpenTab}
    />
  );
  return { alerts, first: loud && card, later: silent && card, quiet };
}

/** A guillotine league's table of teams. It leads only when there's no advice of your own to
 * put above it. */
function teamsTable(advice: WaiverAdvice, out: boolean) {
  const guillotine = advice.guillotine ?? null;
  return {
    table:
      guillotine === null ? null : (
        <GuillotineSection league={guillotine} addsOff={advice.addsOff === true} />
      ),
    tableFirst: out || guillotine?.over === true,
  };
}

/** Whether anything on the tab can be done today, for the button to where it is done. */
function doable(advice: WaiverAdvice): boolean {
  const back: readonly unknown[] | undefined = advice.irReturns; // an older answer has none
  if (back !== undefined && back.length > 0) return true;
  return [...advice.moves, ...streamed(advice)].some((move) => move.addable !== "no");
}

/** The pickups still to make, one of each: a defense stream stands aside where a move above
 * already adds a defense. */
function toMake(moves: readonly WaiverMove[], streams: readonly WaiverStream[]): readonly Pickup[] {
  const open = (p: Pickup): boolean => p.addable !== "no";
  const defense = moves.some((m) => m.add.position === "DEF" && open(m));
  return [...moves.filter(open), ...(defense ? [] : streams.filter(open))];
}

/** The hand-off for the pickups: what opens it, and the sheet while it is open. */
function usePickupSheet(
  advice: WaiverAdvice,
  go: Go | undefined,
): { readonly onSet: (() => void) | undefined; readonly sheet: JSX.Element | null } {
  const over = useContext(HandContext);
  const left = useWaiverMarks(advice);
  const moves = toMake(left.moves, left.streams);
  if (over === null || go === undefined) return { onSet: undefined, sheet: null };
  const { hand, check, now } = over;
  const sheet = hand.open ? (
    <HandPart
      show={({ PickupHandOff }) => (
        <PickupHandOff {...{ go, advice, moves, check, now }} onClose={hand.close} />
      )}
    />
  ) : null;
  return { onSet: moves.length > 0 ? hand.show : undefined, sheet };
}

/** The moves, the defense under them where there is one column, and the one button under
 * whichever comes last. */
function MovesColumn(props: {
  readonly advice: WaiverAdvice;
  readonly now: number;
  readonly go: Go | undefined;
  /** The tab's fold of explanations, last in the moves card; null where it stands elsewhere. */
  readonly about: JSX.Element | null;
  /** The defense stands in the second column. */
  readonly beside: boolean;
  /** The defense card, where it stands here. */
  readonly children: ComponentChildren;
}): JSX.Element {
  const { advice } = props;
  const go = doable(advice) ? props.go : undefined;
  const last = props.beside || streamed(advice).length === 0;
  const { onSet, sheet } = usePickupSheet(advice, props.go);
  // With every move marked done the way to the league is no longer the next step.
  const { all } = useWaiverMarks(advice);
  return (
    <>
      <MovesSection
        advice={advice}
        now={props.now}
        go={last ? go : undefined}
        onSet={onSet}
        platform={props.go?.platform}
      >
        {props.about}
      </MovesSection>
      {props.children}
      {!last && <GoLink go={go} onSet={onSet} plain={all} />}
      {sheet}
    </>
  );
}

/** Whether there is anything to look a player up for: not for a team that is out, a league
 * that is decided or has pickups switched off, or best ball, where nobody is picked up by hand. */
function lookUp(advice: WaiverAdvice, out: boolean): boolean {
  const { bestBall } = advice as { readonly bestBall?: boolean };
  if (out || advice.addsOff === true) return false;
  return bestBall !== true && advice.guillotine?.over !== true;
}

function WaiverAside(props: {
  readonly advice: WaiverAdvice;
  readonly now: number;
  /** This week's defense, where it stands beside the moves. */
  readonly defense: ComponentChildren;
  readonly guillotine: JSX.Element | null;
  /** The card that looks a player up. */
  readonly find: ComponentChildren;
  /** The card that lists the free players. */
  readonly free: ComponentChildren;
  readonly children: ComponentChildren;
}): JSX.Element {
  const { advice } = props;
  return (
    <>
      {props.defense}
      {props.guillotine}
      {props.find}
      {props.free}
      <TrendingSection advice={advice} now={props.now} />
      {props.children}
    </>
  );
}

/** Lineup and This week show a player's points once his game is on; this list doesn't. */
const LOCKED_NUMBER = "Locked players show their projection from before kickoff, not their score.";

function RosterSection(props: { readonly advice: WaiverAdvice }): JSX.Element {
  const { advice } = props;
  return (
    <section class="ots-card" aria-labelledby="otl-roster-title">
      <h2 id="otl-roster-title">Your roster, projected points this week</h2>
      {advice.roster.some((player) => advice.played?.includes(player.playerId)) && (
        <p class="otl-note">{LOCKED_NUMBER}</p>
      )}
      <ul class="otl-rows">
        {advice.roster.map(asShown).map((player) => (
          <li key={player.playerId} class="ot-taps">
            <Tap player={player} />
            <span class="otl-row-words">
              <strong>{player.name}</strong>{" "}
              <PlayerMeta
                player={player}
                notes={[
                  ifHePlays(player),
                  sinceRead(player),
                  advice.played?.includes(player.playerId) && (
                    <Tag short="Locked" full="his game has started" />
                  ),
                ]}
              />
            </span>{" "}
            {player.unrated === true ? (
              <span class="otl-team-sub">not rated</span>
            ) : (
              <Figure>{shownPoints(player).toFixed(1)}</Figure>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

const noStreamText = (advice: WaiverAdvice): string =>
  `No defense swap to make this week${advice.moves.length > 0 ? " beyond the moves above" : ""}.`;

const streamJob = (stream: WaiverStream) => marking(stream, streamMark(stream));

const moveJob = (move: WaiverMove) => marking(move, pickupMark(move));

/** The moves not marked done, and every one marked: moves, the defense and IR, listed at
 * the end of the moves card. `all`: there is nothing left that isn't marked. */
function useWaiverMarks(advice: WaiverAdvice) {
  const marks = useContext(MarksContext);
  const isDone = (job: { readonly mark?: string; readonly claim?: boolean }): boolean =>
    marks !== null && isMarked(marks, job);
  const back = advice.irReturns ?? [];
  const streams = streamed(advice);
  const added = (mark: string, p: WaiverMove | WaiverStream): MarkedJob => ({
    mark,
    what: `${p.addable === "claim" ? "Claim" : "Add"} ${p.add.name}`,
    player: p.add,
  });
  const marked: MarkedJob[] = [
    ...back.flatMap((b) => {
      const mark = `ir-${b.player.playerId}`;
      const what = `Move ${b.player.name} out of IR`;
      return isDone({ mark }) ? [{ mark, what, player: b.player }] : [];
    }),
    ...advice.moves
      .filter((move) => isDone(moveJob(move)))
      .map((move) => added(pickupMark(move), move)),
    ...streams
      .filter((stream) => isDone(streamJob(stream)))
      .map((stream) => added(streamMark(stream), stream)),
  ];
  const moves = advice.moves.filter((move) => !isDone(moveJob(move)));
  const listed = back.length + advice.moves.length + streams.length;
  const left = streams.filter((stream) => !isDone(streamJob(stream)));
  return { moves, streams: left, marked, all: marked.length > 0 && marked.length === listed };
}

/** "Instead of the Steelers claim above, ..." where a move above already adds another
 * defense and the league starts one; "" otherwise. */
function insteadOf(moves: readonly WaiverMove[], stream: WaiverStream | undefined): string {
  const move = moves.find((m) => m.add.position === "DEF" && m.addable !== "no");
  if (move === undefined || stream === undefined || stream.addable === "no") return "";
  if (move.add.playerId === stream.add.playerId) return "";
  const nickname = move.add.name.split(" ").at(-1) ?? move.add.name;
  const kind = move.addable === "claim" ? "claim" : "pickup";
  const when = stream.addable === "now" ? "now" : "this week";
  return `Instead of the ${nickname} ${kind} above, if you'd rather have one ${when}. You need only one.`;
}

/** This week's defense swaps from the betting line, apart from the moves above. Shown
 * whenever the lines were read, so "no swap" reads differently from "no lines". */
function StreamSection({ advice }: { readonly advice: WaiverAdvice }) {
  const marks = useContext(MarksContext);
  const one = useContext(OneDefense);
  // A server from before the stream sends neither field.
  if (!advice.linesAt) return null;
  const streams = advice.streams.filter(
    (stream) => marks === null || !isMarked(marks, streamJob(stream)),
  );
  const moves = advice.moves.filter((m) => marks === null || !isMarked(marks, moveJob(m)));
  const instead = one ? insteadOf(moves, streams[0]) : "";
  // Every defense listed is marked done: it stands with the done moves, and no card here.
  if (streams.length === 0 && advice.streams.length > 0) return null;
  return (
    <section class="ots-card" aria-labelledby="otl-stream-title">
      <h2 id="otl-stream-title">A defense for week {advice.week}</h2>
      {instead !== "" && <p>{instead}</p>}
      {streams.length === 0 ? (
        <p>{noStreamText(advice)}</p>
      ) : (
        <ul class="otl-jobs">
          {streams.map((stream) => (
            <li key={stream.add.playerId} class="otl-advice otl-row">
              <MoveRow move={streamMove(stream)} />
              <DoneButton
                {...streamJob(stream)}
                mark={streamJob(stream).mark}
                what={streamMove(stream).first.text}
              />
            </li>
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
      {streamed(props.advice).map((stream) =>
        withNames(` By the line: ${lineTotals(stream)}.`, [stream.add, stream.current]),
      )}
    </p>
  );
}

/** The look-up card, where there is anyone to look up; told whether defenders start. */
function findFor(
  card: JSX.Element | undefined,
  advice: WaiverAdvice,
  out: boolean,
  inside = false,
): JSX.Element | null {
  if (card === undefined || !lookUp(advice, out)) return null;
  return cloneElement(card, { defenders: advice.hasDefenders, inside });
}

/** The free players' card, told who is suggested above and given the look-up field; nothing
 * where nobody is picked up. */
function freeFor(
  cards: { readonly free?: JSX.Element | undefined; readonly find?: JSX.Element | undefined },
  advice: WaiverAdvice,
  out: boolean,
): JSX.Element | null {
  if (cards.free === undefined || !lookUp(advice, out)) return null;
  const find = findFor(cards.find, advice, out, true);
  return cloneElement(cards.free, { suggested: suggestedIds(advice), find });
}

/** The players a move or the defense card already suggests. */
function suggestedIds(advice: WaiverAdvice): ReadonlySet<string> {
  return new Set([
    ...advice.moves.map((move) => move.add.playerId),
    ...streamed(advice).map((stream) => stream.add.playerId),
  ]);
}

function TrendingSection(props: { readonly advice: WaiverAdvice; readonly now: number }) {
  const { advice } = props;
  if (advice.trendingAt === null) return null;
  const suggested = suggestedIds(advice);
  const noneHelp = advice.trending.every(
    (trend) => trend.gain <= 0 && !suggested.has(trend.player.playerId),
  );
  const pageOld = isOld(advice.projectionsAt, props.now);
  const allOld = advice.trending.every((trend) => oldNumbers(trend.player, props.now));
  return (
    <section class="ots-card" aria-labelledby="otl-trend-title">
      <h2 id="otl-trend-title">Trending on Sleeper, free in your league</h2>
      {advice.trending.length === 0 ? (
        <p>None of the players most added across Sleeper today is free here.</p>
      ) : (
        <>
          {(noneHelp || (allOld && !pageOld)) && (
            <p>
              {noneHelp && "None of these would improve your lineup."}{" "}
              {allOld && !pageOld && "These use last week's projections."}
            </p>
          )}
          <ol class="otl-jobs">
            {advice.trending.map((trend) => (
              <TrendItem
                key={trend.player.playerId}
                trend={trend}
                now={props.now}
                allOld={pageOld || allOld}
                suggested={suggested.has(trend.player.playerId)}
                over={advice.overRoster !== undefined}
                // A trending player's points count the weeks the moves count.
                weeks={advice.lastWeek === true ? 1 : advice.moves[0]?.weeks}
              />
            ))}
          </ol>
        </>
      )}
      <p>
        <a class="ot-btn" data-wrap="true" href="/app/trending/">
          Everybody's adds and drops
        </a>
      </p>
    </section>
  );
}

function TrendingSource(props: { readonly advice: WaiverAdvice; readonly now: number }) {
  const { trendingAt } = props.advice;
  if (trendingAt === null) return null;
  const age = ageText(trendingAt, props.now);
  return (
    <p>
      When many people add a player at once, it is often the first sign of news: an injury to the
      man ahead of him, or a new role. The counts are Sleeper's, for the last 24 hours
      {age === "" ? "" : `, ${age}`}.
    </p>
  );
}

/** `over`: the team holds more players than the league allows. `weeks`: how many weeks its
 * points count. */
export function trendWorth(trend: WaiverTrend, over = false, weeks?: number): string {
  const drop =
    trend.drop !== null
      ? `, dropping ${trend.drop.name}`
      : trend.toIr
        ? `, moving ${trend.toIr.name} to IR`
        : over
          ? ", needs one more open spot"
          : "";
  if (trend.gain <= 0) return "";
  const points = `+${trend.gain.toFixed(1)} pts for you${drop}`;
  if (trend.worthClaim) return points;
  const span =
    weeks === undefined
      ? "the next weeks"
      : weeks <= 1
        ? null
        : `the next ${weeks.toString()} weeks`;
  const when = span === null ? "this week" : `over ${span}`;
  return `+${trend.gain.toFixed(1)} pts for you ${when}${drop}. Not worth a claim yet`;
}

function TrendItem(props: {
  readonly trend: WaiverTrend;
  readonly now: number;
  /** The numbers behind every row are old, which is said once above them. */
  readonly allOld: boolean;
  /** Already suggested in a move or a defense card above. */
  readonly suggested: boolean;
  readonly over: boolean;
  /** How many weeks its points count; unknown without a move. */
  readonly weeks?: number | undefined;
}): JSX.Element {
  const { trend } = props;
  return (
    <li class="otl-advice otl-row">
      <PlayerRow
        first={
          <Half
            player={trend.player}
            text={trend.player.name}
            note={about(asShown(trend.player))}
          />
        }
        tags={[
          ...(props.suggested ? [{ short: "Suggested above" }] : []),
          ...(!props.suggested && trend.worthClaim
            ? howToAdd(trend.addable, trend.player.name)
            : []),
          ...limitTags(trend.overLimit, trend.player),
          ...(props.allOld ? [] : oldTags(trend.player, props.now)),
        ]}
        by={[props.suggested ? "" : trendWorth(trend, props.over, props.weeks)]}
        points={trend.adds.toLocaleString("en-US")}
        span="adds today"
      />
    </li>
  );
}

/** The players to take out of IR, before any move. */
function IrNotices(props: {
  /** Missing from an answer saved or served before the field existed. */
  readonly returns: WaiverAdvice["irReturns"] | undefined;
  /** Nobody can be added in this league anyway, so that is no reason to do it. */
  readonly addsOff: boolean;
  /** The team holds more players than the league allows. */
  readonly over: WaiverAdvice["overRoster"];
}): JSX.Element {
  const marks = useContext(MarksContext);
  const returns = (props.returns ?? []).filter(
    (back) => marks === null || !isMarked(marks, { mark: `ir-${back.player.playerId}` }),
  );
  return (
    <>
      {returns.map((back) => (
        <div key={back.player.playerId} class="otl-irnote">
          <p class="otl-ir">
            {back.drop?.playerId === back.player.playerId ? (
              <>
                <strong>
                  Drop <TapName player={back.player} />
                </strong>
                .{" "}
                {props.addsOff
                  ? "He may not stay in IR, and your roster has no room for him."
                  : "He may not stay in IR, your roster has no room for him, and you can't add anyone while he's there."}
              </>
            ) : (
              <>
                <strong>
                  Move <TapName player={back.player} /> out of IR
                </strong>
                .{" "}
                {props.addsOff
                  ? "He may not stay there."
                  : "He may not stay there, and you can't add anyone until he's out."}
                {withNames(irRoom(back, props.over), [back.toIr, back.drop])}
              </>
            )}
          </p>
          <DoneButton
            mark={`ir-${back.player.playerId}`}
            what={`Move ${back.player.name} out of IR`}
          />
        </div>
      ))}
    </>
  );
}

/** How room is made for a player coming out of IR ("" when there is an open spot). */
function irRoom(
  back: NonNullable<WaiverAdvice["irReturns"]>[number],
  over: WaiverAdvice["overRoster"],
): string {
  if (back.noRoom) {
    return " Your roster is full, and we can't suggest who to drop without projections for defensive players, so choose who goes yourself.";
  }
  if (back.toIr !== null) return ` Move ${back.toIr.name} to IR to make room.`;
  if (back.drop !== null) return ` Drop ${back.drop.name} to make room.`;
  return over ? " That needs one more open spot." : "";
}

/** The tab, called by its button's part of the page (later-tabs.tsx). */
export const waiversPage: LeagueTab["panel"] = (props) => (
  <PicturesFrom platform={props.platform}>
    {props.platform === "espn" ? (
      <EspnPanel {...props} />
    ) : (
      <ServerPanel {...props} platform={props.platform} />
    )}
  </PicturesFrom>
);
