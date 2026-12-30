/**
 * The dashboard: the same panel as the overlay, as a web page, for a phone or any
 * browser without the extension. The person signs in with Google (the server keeps
 * the session in a cookie this page's scripts can't read) or, on a server without
 * that, gives an access key; then a draft (its link or number). It then holds the
 * live channel itself.
 *
 * It is meant to be served by the backend, so the server is the page's own origin.
 * The one thing asked elsewhere is a followed Sleeper draft, read from Sleeper's public
 * API (page-feed.ts). What it remembers (the token, the last
 * draft, the team per draft) is kept in this browser's local storage, on this
 * device only.
 */
import { useSiteTheme } from "../ui/useSiteTheme";
import { isSeasonOn } from "../league/kickoff";
import { type PlayerTag } from "../core/tags";
import { useTags } from "./useTags";
import type { ComponentChildren, JSX } from "preact";
import { useEffect, useMemo, useRef, useState } from "preact/hooks";

import type { DraftContext, Presence, SleeperUserLeague } from "../core/api.gen";
import { ChannelClient, ESPN_FEED_ID, type ChannelOptions } from "../core/channel";
import type { Hello } from "../core/messages";
import { sayPresence, type FetchLike } from "../core/presence";
import { accountWords } from "./front/account-words";
import { checkServerUrl } from "../core/server-url";
import { closeAllOver } from "../league/tab-history";
import { checkSeat } from "../core/seat-follow";
import { followInAddress, landedInAddress, leaveInAddress, moveInAddress } from "./draft-address";
import { draftIdFromInput } from "../core/sleeper";
import { DraftStore } from "../core/state";
import type { ByHandOffer, Refind } from "../core/view";
import { SiteFooter } from "../ui/SiteNav";
import { useHeadingOnNew } from "../site/AgainButton";
import { GoogleOrKey, SignInRanOut } from "../site/KeyForm";
import type { BoardFetch } from "../board/load";
import { SinceLookedLater } from "../board/since-later";
import { PageHeader } from "../site/PageHeader";
import { practiceHref } from "../site/practice-link";
import type { Readings } from "../site/draft-reading";
import { startHref } from "../site/account-probe";
import { EspnDrafts, type EspnDraft, type ReadFeeds } from "./espn-drafts";
import { wasRead } from "../league/draft-state";
import { chosenEspnLeague } from "../league/espn-choice";
import { keptEspnLeagues } from "../site/espn-names";
import type { LoadedLeagues } from "../league/load";
import { leagueIdFromInput, loadPlatform, loadYahooChoice } from "../league/load";
import {
  SIGN_IN_FIRST_TO_FOLLOW,
  YAHOO_PASTED,
  YAHOO_PASTED_CHOOSE,
  type Problem,
} from "../league/pasted";
import { useBoardLeague } from "./followed";
import { useLeagueKind, type LeagueKind } from "./league-kind";
import { DraftBox, submitDraft, type ReadLeague, Unread } from "./league-draft";
import { useKeptDraft, useOtherDrafts, type ReadOwn } from "./draft-memory";
import { useDraftNight, type DraftNight, type LoadLeagues } from "./draft-night";
import { whoKey } from "./draft-record-store";
import { EspnStart } from "./EspnStart";
import { OtherDraftFold, PreseasonNow, RoadLater } from "./Lobby";
import type { LoadDay } from "./lobby-read";
import type { LoadYahoo } from "./yahoo-night";
import { browserReadFeeds, useRefind, type DraftShape } from "./espn-refind";
import { pageFeed, type PageFeed, type PageFeedDeps } from "./page-feed";
import {
  followed,
  loadRemembered,
  saveRemembered,
  type Remembered,
  type TextStore,
} from "./remembered";
import { signOutHere, STILL_SIGNED_IN } from "../site/sign-out";
import { wasSignedIn } from "../site/signed-in-note";
import { LiveDraftLater } from "./live-later";
import { keepScreenOn } from "./wakelock";

export { loadRemembered, saveRemembered, type Remembered, type TextStore };

export const PLAYERS_PER_REPORT = 150;
export const OPTIONS_PER_ADVICE = 40;

export interface ClientLike {
  start(): void;
  retry(): void;
  stop(): void;
  online(): void;
  offline(): void;
}

/** Who is signed in, as the server says (`GET /auth/me`). */
export interface Account {
  /** Whether the server offers Sign in with Google. */
  readonly google: boolean;
  readonly signedIn: boolean;
  readonly email: string | null;
  /** A sign-out the server never heard: the session is still open. */
  readonly stillIn?: boolean;
}

export interface AppProps {
  /** The server: the page's own origin when the backend serves it. */
  readonly serverUrl: string;
  readonly storage: TextStore;
  /** A draft named in the page's address (`?draft=`), if any. */
  readonly draftFromAddress?: string | null;
  /** A Sleeper league's number put back in the draft box after signing in (`?paste=`). */
  readonly pasteFromAddress?: string | null;
  readonly createClient?: (options: ChannelOptions) => ClientLike;
  /** For the person's word on who makes a team's picks; the browser's by default. */
  readonly fetch?: FetchLike;
  /** Asks the server who is signed in. Without it, the page asks for a key. */
  readonly loadAccount?: () => Promise<Account>;
  /** Ends the signed-in session at the server. */
  readonly signOut?: () => Promise<void>;
  /** Asks the server for the account's ESPN drafts; the browser's fetch by default. */
  readonly readFeeds?: ReadFeeds;
  /** Reads a Sleeper league's state, so a league's link or number can be followed. */
  readonly readLeague?: ReadLeague;
  /** The league chosen on the League page, if any: its draft is offered by name. */
  readonly leagueId?: string | null;
  /** The Sleeper username saved with that league: with it, a followed draft of that
   * league opens on the person's own team. Sent only to our own server. */
  readonly leagueUser?: string | null;
  /** For reading a followed Sleeper draft here and handing it to the server
   * (page-feed.ts). Without it the server reads Sleeper itself. */
  readonly sleeperFeed?: PageFeedDeps;
  /** Asks when draft rooms were last read on this account, for the "Get ready" line. */
  readonly loadReadings?: (token: string, league?: string) => Promise<Readings | undefined>;
  /** Lists the saved username's leagues, so the next drafts can be offered. */
  readonly loadLeagues?: LoadLeagues;
  /** Reads the ESPN leagues the server keeps, to know which have drafted. */
  readonly loadEspn?: (token: string) => Promise<LoadedLeagues>;
  /** Reads a league's draft date and spot for the countdown card. */
  readonly loadDay?: LoadDay;
  /** Makes the card about the chosen Yahoo league. */
  readonly loadYahoo?: LoadYahoo;
  /** Reads the person's prep-board tags (badges in the panel); without it, none. */
  readonly loadTags?: (token: string) => Promise<readonly PlayerTag[] | null>;
  /** For "Since you last looked"; none: the card isn't shown. */
  readonly sinceFetch?: BoardFetch;
}

/** The league number carried back from sign-in, if it is one (nothing else is kept). */
function pastedNumber(text: string | null | undefined): string | null {
  return text === null || text === undefined ? null : leagueIdFromInput(text);
}

/** The server's sign-in page, coming back to this page (and draft) after. */
export function signInHref(draftId: string | null, leagueId: string | null = null): string {
  // A draft is followed on the way back; a league that was pasted is only put in the box.
  const back =
    draftId !== null
      ? `/app/?${new URLSearchParams({ draft: draftId })}`
      : leagueId !== null
        ? `/app/?${new URLSearchParams({ paste: leagueId })}`
        : "/app/";
  return startHref(back);
}

/** Whether the channel open now is still the one open when this was called. */
function sameChannel(opened: { readonly current: number }): () => boolean {
  const ticket = opened.current;
  return () => opened.current === ticket;
}

/** Send the person's word on the team in `slot` and put the answer in `store`,
 * unless the page has moved on to another draft or team (`current()` is false). */
function sendPresence(
  props: AppProps,
  store: DraftStore,
  where: { readonly draftId: string; readonly token: string; readonly current: () => boolean },
  slot: number,
  presence: Presence,
): void {
  // One word at a time, so the answers cannot come back out of order.
  if (store.state.saying !== null) return;
  const checked = checkServerUrl(props.serverUrl);
  if (!checked.ok) {
    store.dispatch({ kind: "sayFailed", detail: checked.problem });
    return;
  }
  store.dispatch({ kind: "saying", slot });
  const deps = {
    // Same origin only: a signed-in page's cookie goes with it, nowhere else.
    fetch: props.fetch ?? ((url, init) => fetch(url, { ...init, credentials: "same-origin" })),
    baseUrl: checked.url,
    token: where.token,
    setTimeout: (callback: () => void, ms: number): unknown => setTimeout(callback, ms),
    clearTimeout: (handle: unknown) => clearTimeout(handle as ReturnType<typeof setTimeout>),
    askForKey: accountWords(null).askForKey,
  } satisfies Parameters<typeof sayPresence>[0];
  void sayPresence(deps, where.draftId, slot, presence).then((result) => {
    if (!where.current()) return;
    store.dispatch(
      result.ok
        ? { kind: "said", teams: result.teams }
        : { kind: "sayFailed", detail: result.detail },
    );
  });
}

function TokenField(props: {
  readonly token: string;
  readonly onInput: (token: string) => void;
}): JSX.Element {
  return (
    <label>
      Access key
      <input
        name="token"
        type="password"
        value={props.token}
        onInput={(event) => props.onInput(event.currentTarget.value)}
        autocomplete="off"
        spellcheck={false}
      />
      <small>An access key you were given. It stays on this device.</small>
    </label>
  );
}

/** The height of the sign-in button and "Use an access key instead", kept while the page asks
 * who is here, so what is under it does not move when they arrive. Here and not in the style
 * sheet, which every page pays for. */
const WAIT_STYLE = { minHeight: "136px" };

/** Who this page follows drafts as: signed in, a way to sign in, or a key field. Until the
 * server has said, neither is offered unless a key is kept here (#1498). */
function Who(props: {
  readonly account: Account | null | undefined;
  readonly storage: TextStore;
  /** The access key this device had already. */
  readonly kept: string;
  readonly draftId: string | null;
  readonly leagueId: string | null;
  readonly token: string;
  readonly onToken: (token: string) => void;
  readonly onSignOut: () => void;
}): JSX.Element {
  const { account } = props;
  const before = wasSignedIn(props.storage);
  // Who is here couldn't be asked, and somebody was, last time (#1548).
  if (account === null && props.kept === "" && before) return <Unread />;
  if (account === undefined && props.token === "") {
    // A place to keep for the sign-in button while the answer is out.
    return before ? <></> : <div class="otd-who-wait" style={WAIT_STYLE} aria-hidden="true" />;
  }
  if (account?.signedIn === true) {
    return (
      <p class="otd-who">
        Signed in as <strong>{account.email}</strong>.{" "}
        <button type="button" class="otd-link" onClick={props.onSignOut}>
          Sign out
        </button>
        {account.stillIn && (
          <span class="otd-problem" role="alert">
            {" "}
            {STILL_SIGNED_IN}
          </span>
        )}
      </p>
    );
  }
  if (account?.google === true) {
    return (
      <>
        <SignInRanOut />
        <GoogleOrKey href={signInHref(props.draftId, props.leagueId)}>
          <TokenField token={props.token} onInput={props.onToken} />
        </GoogleOrKey>
      </>
    );
  }
  return <TokenField token={props.token} onInput={props.onToken} />;
}

/** Whether the page has something to say about who is here. Someone signed in with Google is
 * named on Account, which has the way out too (#1832): here only when a sign-out didn't reach
 * the server. A key in use, a session without Google, and the ways to sign in always show. */
export function saysWho(account: Account | null | undefined): boolean {
  return !(account?.signedIn === true && account.google) || account.stillIn === true;
}

/** Where a practice draft opens from this page, or null when the page doesn't offer one. Someone
 * with no league, and someone whose league's season is over, has the next draft to think about
 * (issue #1494); before a draft the card above offers it, and in season the week comes first. */
export function practiceFrom(
  night: Pick<DraftNight, "kind" | "stage">,
  setup: { readonly leagueId: string | null; readonly storage: TextStore },
): string | null {
  if (night.stage === "over") {
    // The finished league's size and scoring: a new made-up draft, never the old one.
    const platform = loadPlatform(setup.storage);
    return practiceHref(
      platform,
      platform === "espn" ? chosenEspnLeague(setup.storage) : setup.leagueId,
    );
  }
  return night.kind === "form" && !espnChosen(setup.storage) ? practiceHref("sleeper", null) : null;
}

/** Where to go from here, under the form (the rest of the site is in the menu and footer),
 * and last the off-season's road: its code comes late, so nothing may sit under it. */
function PageLinks(props: {
  readonly night: DraftNight;
  readonly practice: string | null;
}): JSX.Element {
  // Before a draft and after a season there is no week to speak of (issues #1618, #3006).
  const week = isSeasonOn(Date.now()) && props.night.stage !== "over";
  const league = week ? "Your league this week" : "Your league";
  return (
    <>
      <p class="otd-privacy">
        {/* Not once the card above has a button to the League page: "See your week" and a
            row to the same page under it said one thing twice (issue #1534). */}
        {/* Nor before a draft, where the page itself is about that league's (issue #3152). */}
        {props.night.stage === "after" || props.night.stage === "before" ? null : (
          <a href="/app/league/">{league}</a>
        )}
        {props.night.stage === "before" ? null : <a href="/app/board/">Get ready for a draft</a>}
        {props.practice === null ? null : <a href={props.practice}>Practice a draft</a>}
      </p>
      <RoadLater night={props.night} />
    </>
  );
}

/** What went wrong with the box, and a page to go to for it when there is one. */
function ProblemLine(props: { readonly problem: Problem }): JSX.Element {
  const { message, link } = props.problem;
  return (
    <div class="otd-problem" role="alert">
      {message}
      {link === undefined ? null : (
        <>
          {" "}
          <a href={link.href}>{link.label}</a>
        </>
      )}
    </div>
  );
}

/** A part of the form shown at `at` ("top", before the link box, or "foot", after the button):
 * where it is shown depends on `away` (false: top; true: foot). `foot` wraps it in the quiet
 * style of the form's foot. */
function Place(props: {
  readonly at: "top" | "foot";
  readonly away: boolean;
  readonly quiet?: boolean;
  readonly children: JSX.Element | null;
}): JSX.Element | null {
  if ((props.at === "foot") !== props.away || props.children === null) return null;
  return props.quiet === true ? <div class="otd-who-foot">{props.children}</div> : props.children;
}

/** The account's ESPN drafts, asked for with the signed-in session or the typed key. */
function EspnDraftsFor(props: {
  readonly setup: {
    readonly serverUrl: string;
    readonly readFeeds: ReadFeeds | undefined;
    readonly onFollowEspn: (found: EspnDraft, token: string) => void;
    readonly storage: TextStore;
  };
  readonly token: string;
  readonly signedIn: boolean;
  readonly league: LeagueKind;
  /** A Sleeper league is the chosen one. */
  readonly quiet: boolean;
  /** An access key was on this device when the page opened. */
  readonly hold: boolean;
}): JSX.Element {
  const { setup, signedIn } = props;
  const typed = props.token.trim();
  return (
    <EspnDrafts
      serverUrl={setup.serverUrl}
      token={signedIn ? "" : typed}
      ready={signedIn || (typed !== "" && typed.length <= 512)}
      read={setup.readFeeds}
      onFollow={(found) => setup.onFollowEspn(found, signedIn ? "" : typed)}
      // A league the server listed is read already: no word about getting the extension.
      league={
        keptEspnLeagues(setup.storage).length > 0 ? { platform: "espn", read: true } : props.league
      }
      quiet={props.quiet}
      hold={props.hold}
      onEspn={loadPlatform(setup.storage) === "espn"}
    />
  );
}

/** The "Follow the draft" press: a key too long to be right stops it, else the box is read. */
function follow(
  typed: { readonly draft: string; readonly token: string; readonly sent: string },
  props: {
    readonly readLeague: ReadLeague | undefined;
    readonly onGo: (draftId: string, token: string) => void;
  },
  to: {
    readonly setProblem: (problem: Problem | null) => void;
    readonly setReading: (reading: boolean) => void;
  },
): void {
  if (typed.token.trim().length > 512) {
    to.setProblem({ message: "That key is too long to be right." });
    return;
  }
  // Signed in: the session cookie goes with every request, no key needed.
  submitDraft(typed.draft, typed.sent, props.readLeague, {
    onGo: (draftId) => props.onGo(draftId, typed.sent),
    onProblem: to.setProblem,
    onReading: to.setReading,
  });
}

/** What the link box starts with: a league pasted before signing in, else the last draft. */
function useDraftBox(pasted: string | null | undefined, last: string | null) {
  return useState(pasted ?? (last === null || ESPN_FEED_ID.test(last) ? "" : last));
}

/**
 * A Sleeper league's own draft comes first: the ESPN note goes under the link box.
 * The league page's choice says so at once; the saved setup, read later, has the last word.
 */
/** A Yahoo league is the one chosen: the page is about it, as for a Sleeper league (#1507). */
const yahooChosen = (storage: TextStore): boolean =>
  loadPlatform(storage) === "yahoo" && loadYahooChoice(storage) !== null;

function isSleeper(
  league: ReturnType<typeof useLeagueKind>,
  setup: { readonly leagueId: string | null; readonly storage: TextStore },
): boolean {
  // A chosen Yahoo league counts: how to get an ESPN draft to show is no line for it.
  if (yahooChosen(setup.storage)) return true;
  if (league !== null) return league.platform === "sleeper";
  return setup.leagueId !== null && loadPlatform(setup.storage) === "sleeper";
}

interface SetupProps {
  readonly serverUrl: string;
  readonly readFeeds: ReadFeeds | undefined;
  readonly onFollowEspn: (found: EspnDraft, token: string) => void;
  readonly remembered: Remembered;
  readonly account: Account | null | undefined;
  readonly onGo: (draftId: string, token: string) => void;
  readonly onSignOut: () => void;
  readonly readLeague: ReadLeague | undefined;
  readonly leagueId: string | null;
  readonly leagueUser: string | null;
  readonly loadLeagues: LoadLeagues | undefined;
  readonly loadEspn: AppProps["loadEspn"];
  readonly loadDay: AppProps["loadDay"];
  readonly sinceFetch: AppProps["sinceFetch"];
  readonly loadYahoo: AppProps["loadYahoo"];
  readonly onList: (leagues: readonly SleeperUserLeague[]) => void;
  /** A draft followed by name, and the league it is of. */
  readonly onFollowLeague: (draftId: string, token: string, leagueId: string) => void;
  readonly storage: TextStore;
  readonly loadReadings: AppProps["loadReadings"];
  /** A league's number the person pasted before signing in. */
  readonly pasted?: string | null;
}

/** Until the server says who is signed in, somebody who was, last time, sees their league's
 * place kept: not the link box first, taken away once we know. */
function expecting(props: SetupProps): boolean {
  return props.account === undefined && wasSignedIn(props.storage);
}

/** The top of the page: the drafts that are next, or what comes after the draft. */
function useNight(
  props: SetupProps,
  now: {
    readonly sent: string;
    readonly signedIn: boolean;
    readonly setDraft: (change: (typed: string) => string) => void;
  },
): ReturnType<typeof useDraftNight> {
  const { sent } = now;
  return useDraftNight({
    storage: props.storage,
    token: sent,
    ready: now.signedIn || (sent !== "" && sent.length <= 512),
    expecting: expecting(props),
    leagueId: props.leagueId,
    leagueUser: props.leagueUser,
    readLeague: props.readLeague,
    loadLeagues: props.loadLeagues,
    loadEspn: props.loadEspn,
    loadReadings: props.loadReadings,
    loadDay: props.loadDay,
    loadYahoo: props.loadYahoo,
    onList: props.onList,
    who: props.account ? whoKey(props.account.signedIn ? props.account.email : null) : null,
    // The finished draft's number is not put back in the box (what was typed stays).
    onFinished: (done) => now.setDraft((typed) => (typed === done ? "" : typed)),
    onFollow: (draftId, leagueId) => props.onFollowLeague(draftId, sent, leagueId),
  });
}

/** A Yahoo link pasted by someone whose league is a Yahoo one is sent to choose it. */
function whereYahooIsOn(problem: Problem, storage: TextStore): Problem {
  const offered = problem.message === YAHOO_PASTED.message && loadPlatform(storage) === "yahoo";
  return offered ? YAHOO_PASTED_CHOOSE : problem;
}

/** "Since you last looked", for somebody with a way in. Under the draft's card: on draft day
 * that card's button comes first. */
function Since(props: {
  readonly of: SetupProps;
  readonly known: boolean;
  readonly signedIn: boolean;
  readonly onlyNews?: boolean;
}): JSX.Element | null {
  const { sinceFetch, serverUrl, remembered } = props.of;
  if (!props.known || sinceFetch === undefined) return null;
  const token = props.signedIn ? "" : remembered.token.trim();
  return (
    <SinceLookedLater
      serverUrl={serverUrl}
      token={token}
      fetch={sinceFetch}
      onlyNews={props.onlyNews}
    />
  );
}

function Setup(props: SetupProps): JSX.Element {
  const [draft, setDraft] = useDraftBox(props.pasted, props.remembered.draftId);
  const [token, setToken] = useState(props.remembered.token);
  const [problem, setProblem] = useState<Problem | null>(null);
  const [reading, setReading] = useState(false);
  const signedIn = props.account?.signedIn === true;
  const sent = signedIn ? "" : token.trim();
  const league = useLeagueKind(props.storage);
  const night = useNight(props, { sent, signedIn, setDraft });
  const sleeper = isSleeper(league, props);
  const [auction] = useState(() => auctionKept(props.storage, props.leagueId));
  const espn = (
    <EspnDraftsFor
      setup={props}
      token={token}
      signedIn={signedIn}
      league={league}
      quiet={sleeper || night.espnCard === true}
      hold={props.remembered.token.trim() !== ""}
    />
  );
  // A device with a way in has the sign-in at the foot; a key turned away brings it back up.
  const known = signedIn || props.remembered.token.trim() !== "";
  const placed = known && problem?.message !== SIGN_IN_FIRST_TO_FOLLOW.message;
  const who = !saysWho(props.account) ? null : (
    <Who
      account={props.account}
      storage={props.storage}
      kept={props.remembered.token}
      draftId={draftIdFromInput(draft)}
      leagueId={leagueIdFromInput(draft)}
      token={token}
      onToken={setToken}
      onSignOut={props.onSignOut}
    />
  );
  return (
    <div class="ots-frame">
      <PageHeader page="panel" heading="Draft" />
      <form
        class={night.kind === "form" ? "otd-setup" : "otd-setup otd-lobby"}
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          if (!reading) follow({ draft, token, sent }, props, { setProblem, setReading });
        }}
      >
        <SetupIntro lost={signedIn && noLeague(props, night)} auction={auction} />
        <Lead
          since={<Since of={props} known={known} signedIn={signedIn} onlyNews />}
          night={night}
          setup={props}
          espn={espn}
          who={who}
          placed={placed}
          show={problem !== null || Boolean(props.pasted)}
        >
          <DraftBox value={draft} onInput={setDraft} />
          {problem === null ? null : (
            <ProblemLine problem={whereYahooIsOn(problem, props.storage)} />
          )}
          <button type="submit" disabled={reading}>
            Follow the draft
          </button>
        </Lead>
        {night.stage === "before" ? null : <Since of={props} known={known} signedIn={signedIn} />}
        <PreseasonNow />
        <Place at="foot" away={sleeper}>
          {espn}
        </Place>
        <Place at="foot" away={placed} quiet>
          {who}
        </Place>
        <PageLinks night={night} practice={practiceFrom(night, props)} />
      </form>
      <SiteFooter />
    </div>
  );
}

/** Whether the chosen league drafts by auction, as far as the last visit saved: the prep pages
 * keep the draft type of the league they were filled in from. Read at the first draw, so the
 * line under the title never changes under the reader's eyes (issue #1631). Settings typed by
 * hand, or kept for another league than the chosen Sleeper one, say nothing. */
export function auctionKept(storage: TextStore, leagueId: string | null): boolean {
  try {
    const kept = JSON.parse(storage.getItem("ontheclock.setup.v1") ?? "null") as {
      readonly auction?: unknown;
      readonly source?: { readonly kind?: unknown; readonly id?: unknown } | null;
    } | null;
    if (kept?.auction !== true) return false;
    const kind = kept.source?.kind;
    if (kind === "espn") return loadPlatform(storage) === "espn";
    return kind === "sleeper" && leagueId !== null && kept.source?.id === leagueId;
  } catch {
    return false;
  }
}

/** The line under the title; for someone signed in with no league, the way to choose one. */
function SetupIntro(props: { readonly lost: boolean; readonly auction: boolean }): JSX.Element {
  if (!props.lost) {
    // In an auction nobody "will still be there": the page is about the bid.
    return props.auction ? (
      <p>Follow an auction from this device: what to bid, and when to let go.</p>
    ) : (
      <p>Follow a draft from this device: who to take, and who will still be there.</p>
    );
  }
  return (
    <>
      <p>On draft night this page tells you who to take, and who will still be there next time.</p>
      <a class="otd-choose-league" href="/app/league/">
        Choose your league
      </a>
    </>
  );
}

/** An ESPN league is the one chosen: its draft needs no link (#1455). */
const espnChosen = (storage: TextStore): boolean =>
  loadPlatform(storage) === "espn" && chosenEspnLeague(storage) !== null;

/** An ESPN or a Yahoo league is the one chosen: there is no league left to choose. */
const otherChosen = (storage: TextStore): boolean => espnChosen(storage) || yahooChosen(storage);

/** No league chosen here, and no card about one's draft: a device that never chose a league
 * can still show the account's own. */
const noLeague = (props: SetupProps, night: DraftNight): boolean =>
  night.kind === "form" && props.leagueId === null && !otherChosen(props.storage);

/** The top of the page. With a card about the next or the last draft, the link box folds
 * away under it; without one the link box is the page. */
function Lead(props: {
  readonly night: DraftNight;
  readonly setup: SetupProps;
  readonly espn: JSX.Element;
  readonly who: JSX.Element | null;
  readonly placed: boolean;
  /** Something in the link box has to be seen. */
  readonly show: boolean;
  /** "Since you last looked": before a draft it stands above the link box. */
  readonly since: JSX.Element;
  /** The link box and its button. */
  readonly children: ComponentChildren;
}): JSX.Element {
  const { night, setup, espn, who, placed, children } = props;
  const league = useLeagueKind(setup.storage);
  const sleeper = isSleeper(league, setup);
  const start = night.kind === "form" && espnChosen(setup.storage);
  const top = (
    <Place at="top" away={placed}>
      {who}
    </Place>
  );
  if (night.kind === "form" && !start) {
    return (
      <>
        {night.top}
        <Place at="top" away={sleeper}>
          {espn}
        </Place>
        {top}
        {children}
      </>
    );
  }
  return (
    <>
      {top}
      <Place at="top" away={sleeper}>
        {espn}
      </Place>
      {night.top}
      {start ? <EspnStart storage={setup.storage} /> : null}
      {night.stage === "before" ? props.since : null}
      <OtherDraftFold show={props.show} espn={start || night.platform === "espn"}>
        {children}
      </OtherDraftFold>
    </>
  );
}

/** The saved username's leagues, for a draft opened straight by a link (#1573). */
function readOwn(props: AppProps, account: Account | null | undefined, token: string): ReadOwn {
  const { loadLeagues, leagueUser } = props;
  const signedIn = account?.signedIn === true;
  const sent = signedIn ? "" : token.trim();
  if (loadLeagues === undefined || !leagueUser || !(signedIn || sent !== "")) return undefined;
  return () =>
    loadLeagues(leagueUser, sent).then((got) => (got.kind === "ok" ? got.leagues : null));
}

/** The setup form, with what the app gives it. */
function SetupScreen(props: {
  readonly app: AppProps;
  readonly remembered: Remembered;
  readonly account: Account | null | undefined;
  readonly onSignOut: () => void;
  readonly onList: SetupProps["onList"];
  readonly onStart: (draftId: string, token: string, leagueId?: string) => void;
  readonly onFollowEspn: SetupProps["onFollowEspn"];
}): JSX.Element {
  const { app } = props;
  return (
    <Setup
      serverUrl={app.serverUrl}
      storage={app.storage}
      readFeeds={app.readFeeds}
      onFollowEspn={props.onFollowEspn}
      remembered={props.remembered}
      account={props.account}
      onSignOut={props.onSignOut}
      readLeague={app.readLeague}
      loadReadings={app.loadReadings}
      leagueId={app.leagueId ?? null}
      leagueUser={app.leagueUser ?? null}
      loadLeagues={app.loadLeagues}
      loadEspn={app.loadEspn}
      loadDay={app.loadDay}
      sinceFetch={app.sinceFetch}
      loadYahoo={app.loadYahoo}
      onList={props.onList}
      onFollowLeague={props.onStart}
      pasted={pastedNumber(app.pasteFromAddress)}
      onGo={props.onStart}
    />
  );
}

/** What the dashboard asks of the server: with a team, its report and advice too; the
 * draft report once the draft is over either way. */
function helloFor(token: string, slot: number | null): Hello {
  return slot === null
    ? { token, report: true }
    : {
        token,
        slot,
        top: PLAYERS_PER_REPORT,
        advice: true,
        adviceTop: OPTIONS_PER_ADVICE,
        report: true,
      };
}

/** A channel client for `options`, not started; or null, with the reason given to
 * `store` as a stopped status, when this page may not or cannot make one. */
function openChannel(
  store: DraftStore,
  options: ChannelOptions,
  createClient: AppProps["createClient"],
): ClientLike | null {
  const stopped = (detail: string): null => {
    store.dispatch({
      kind: "status",
      status: { phase: "stopped", reason: "unconfigured", detail },
    });
    return null;
  };
  // As in the extension: the token goes in the hello, so it is only ever sent over
  // https (or to this computer). A page opened over plain http on a network says
  // so and connects nowhere.
  if (!checkServerUrl(options.baseUrl).ok) {
    return stopped("This page must be opened over https:// to keep your key private.");
  }
  try {
    return (createClient ?? ((o: ChannelOptions) => new ChannelClient(o)))(options);
  } catch (error) {
    return stopped(error instanceof Error ? error.message : "");
  }
}

/** Tells of a change from Wi-Fi to mobile data, where the browser has it (Android's do). */
type Network = Pick<EventTarget, "addEventListener" | "removeEventListener"> & {
  readonly type?: string;
};

/** Start `client`, and have it try at once (not after its back-off, up to 30 s) when
 * the phone says its network is back or another one, or when the page is looked at
 * again: a phone that slept in a pocket drops the connection, and a browser slows a
 * hidden page's timers, so the board could still be the old one when the person looks
 * to pick. The screen is kept on meanwhile (a locked phone drops the connection too), until
 * `store` hears that the draft is over. Returns what stops all of it. */
function run(client: ClientLike, store: DraftStore): () => void {
  client.start();
  const online = (): void => client.online();
  const offline = (): void => client.offline();
  const shown = (): void => {
    if (document.visibilityState === "visible") client.online();
  };
  window.addEventListener("online", online);
  window.addEventListener("offline", offline);
  const network = (navigator as Navigator & { connection?: Network }).connection;
  let through = network?.type;
  const moved = (): void => {
    if (network?.type === through) return; // only a new guess at its speed
    through = network?.type;
    client.online();
  };
  network?.addEventListener("change", moved);
  document.addEventListener("visibilitychange", shown);
  let releaseScreen: (() => void) | null = keepScreenOn();
  const letScreenSleep = (): void => {
    releaseScreen?.();
    releaseScreen = null;
  };
  const unsubscribe = store.subscribe((state) => {
    if (state.live?.snapshot.status === "complete") letScreenSleep();
  });
  return () => {
    unsubscribe();
    letScreenSleep();
    window.removeEventListener("online", online);
    window.removeEventListener("offline", offline);
    network?.removeEventListener("change", moved);
    document.removeEventListener("visibilitychange", shown);
    client.stop();
  };
}

/** The page waits this long for the server to say who is signed in. */
const WHO_MS = 4_000;

/** Who is signed in: `undefined` while the server is being asked, null when it can't or
 * won't say (the key field is the way in then). */
function useAccount(
  loadAccount: AppProps["loadAccount"],
): [Account | null | undefined, (change: AccountChange) => void] {
  const [account, setAccount] = useState<Account | null | undefined>(
    loadAccount === undefined ? null : undefined,
  );
  useEffect(() => {
    if (loadAccount === undefined) return undefined;
    let live = true;
    const unsaid = (): void => {
      if (live) setAccount((was) => was ?? null);
    };
    const late = setTimeout(unsaid, WHO_MS);
    loadAccount().then((found) => {
      if (live) setAccount(found);
    }, unsaid);
    return () => {
      live = false;
      clearTimeout(late);
    };
  }, [loadAccount]);
  return [account, setAccount];
}

type AccountChange = (was: Account | null | undefined) => Account | null | undefined;

/** End the session at the server, then show the page signed out. A session the server
 * never ended stays shown, with why, so it can be tried again. */
async function signOutThen(
  signOut: AppProps["signOut"],
  store: TextStore,
  setAccount: (change: AccountChange) => void,
): Promise<void> {
  const ended = await signOutHere(store, async () => signOut?.());
  setAccount((was) => {
    if (!was) return was;
    return ended ? { ...was, signedIn: false, email: null } : { ...was, stillIn: true };
  });
}

/** Signing out of this page. `left` counts it: the form starts empty again, with nothing
 * of the person who left (their key and drafts are in this page's memory too). */
function useSignOut(
  props: AppProps,
  setAccount: Parameters<typeof signOutThen>[2],
  setRemembered: (next: Remembered) => void,
): { readonly left: number; readonly signOut: () => void } {
  const [left, setLeft] = useState(0);
  useHeadingOnNew(left);
  const signOut = (): void => {
    void signOutThen(props.signOut, props.storage, setAccount).then(() => {
      // Read back without saving: what was cleared stays cleared.
      setRemembered(loadRemembered(props.storage));
      setLeft((n) => n + 1);
    });
  };
  return { left, signOut };
}

/** What is remembered once the draft is followed under the id `to`, as the team in
 * column `slot` there (null: not known, so the panel asks). */
function movedTo(was: Remembered, to: string, slot: number | null): Remembered {
  const { [to]: _old, ...others } = was.slots;
  return withoutLooked(
    withoutManager(
      { ...was, draftId: to, slots: slot === null ? others : { ...others, [to]: slot } },
      to,
    ),
    to,
  );
}

/** `draftId`'s team is no manager in particular until a live board says who holds it. */
function withoutManager(was: Remembered, draftId: string): Remembered {
  const { managers, ...rest } = was;
  if (managers === undefined || !Object.hasOwn(managers, draftId)) return was;
  const { [draftId]: _old, ...left } = managers;
  return Object.keys(left).length === 0 ? rest : { ...rest, managers: left };
}

/** The board says who holds the team's column. */
function withManager(was: Remembered, draftId: string, managerId: string): Remembered {
  return { ...was, managers: { ...was.managers, [draftId]: managerId } };
}

/** The team's manager moved to `slot` in the draft order: the team stays, its column moves. */
function withMovedSeat(was: Remembered, draftId: string, slot: number): Remembered {
  const { [draftId]: _old, ...others } = was.slots;
  return { ...was, slots: { ...others, [draftId]: slot } };
}

/** The team's manager left the draft: no team is held for it (the panel asks). */
function withoutSeat(was: Remembered, draftId: string): Remembered {
  const { [draftId]: _old, ...others } = was.slots;
  return withoutLooked(withoutManager({ ...was, slots: others }, draftId), draftId);
}

/** What is remembered once `slot` is chosen for `draftId`: the newest choice goes
 * last, so the oldest drafts are the ones forgotten. */
function withSlot(was: Remembered, draftId: string, slot: number): Remembered {
  const { [draftId]: _old, ...others } = was.slots;
  return withoutLooked(
    withoutManager({ ...was, slots: { ...others, [draftId]: slot } }, draftId),
    draftId,
  );
}

/** `slot` was found by the page (not chosen by hand): it is looked up again next time. */
function withLookedSlot(was: Remembered, draftId: string, slot: number): Remembered {
  const { [draftId]: _old, ...others } = was.slots;
  const looked = [...(was.looked ?? []).filter((id) => id !== draftId), draftId];
  return withoutManager({ ...was, slots: { ...others, [draftId]: slot }, looked }, draftId);
}

/** `draftId`'s team is a hand-made choice from now on. */
function withoutLooked(was: Remembered, draftId: string): Remembered {
  const { looked, ...rest } = was;
  const left = (looked ?? []).filter((id) => id !== draftId);
  return left.length === 0 ? rest : { ...rest, looked: left };
}

/** What is remembered once a listed ESPN draft is tapped: the team chosen for it
 * before, else the person's own. */
function followingEspn(was: Remembered, found: EspnDraft, token: string): Remembered {
  const team = was.slots[found.feedId] ?? found.slot;
  const slots = team === null ? was.slots : { ...was.slots, [found.feedId]: team };
  return { ...was, draftId: found.feedId, token, slots };
}

/** The feeding of a followed Sleeper draft from this page; only where the channel may go. */
function feedFor(props: AppProps, draftId: string, token: string): PageFeed | null {
  const checked = checkServerUrl(props.serverUrl);
  if (!checked.ok) return null;
  return pageFeed(props.sleeperFeed, { draftId, baseUrl: checked.url, token });
}

/** Run `open` (which returns what undoes it) once `feed` has made its first hand-over,
 * or at once with no feed. Returns what stops both. */
function afterPrime(feed: PageFeed | null, open: () => (() => void) | undefined): () => void {
  if (feed === null) {
    const close = open();
    return () => close?.();
  }
  let close: (() => void) | undefined;
  let left = false;
  void feed.ready.then(() => {
    if (!left) close = open();
  });
  return () => {
    left = true;
    feed.stop();
    close?.();
  };
}

/** Hold the live channel of the draft being followed (none while `draftId` is null),
 * passing what it says to `store`. */
function useChannel(
  props: AppProps,
  store: DraftStore,
  opened: { current: number },
  setClient: (client: ClientLike | null) => void,
  following: {
    readonly draftId: string | null;
    readonly slot: number | null;
    readonly token: string;
    /** The ESPN draft room was reloaded: this id took over the one followed. */
    readonly onMoved: (to: string, slot: number | null) => void;
    /** A live board arrived: the draft order may have changed under the team. */
    readonly onLive: (context: DraftContext) => void;
  },
): void {
  const { draftId, slot, token } = following;
  // The latest one, without opening the channel again when only it has changed.
  const moved = useRef(following.onMoved);
  moved.current = following.onMoved;
  const live = useRef(following.onLive);
  live.current = following.onLive;
  useEffect(() => {
    if (draftId === null) return undefined;
    opened.current += 1;
    store.dispatch({ kind: "reset" });
    const options: ChannelOptions = {
      baseUrl: props.serverUrl,
      draftId,
      hello: helloFor(token, slot),
      onStatus: (status) => {
        feed?.follow(status);
        store.dispatch({ kind: "status", status, at: Date.now() });
      },
      onMessage: (message) => {
        if (message.type === "moved") moved.current(message.draftId, message.slot);
        else {
          store.dispatch({ kind: "message", message, heardAt: Date.now() });
          if (message.type === "live") live.current(message.snapshot.context);
        }
      },
    };
    const feed = feedFor(props, draftId, token);
    return afterPrime(feed, () => {
      const made = openChannel(store, options, props.createClient);
      if (made === null) return undefined;
      setClient(made);
      const stop = run(made, store);
      return () => {
        stop();
        setClient(null);
      };
    });
  }, [draftId, slot, token, props.serverUrl, props.createClient, store]);
}

/** The league name and team count of the board on the page, if there is one. */
function shapeOf(store: DraftStore): DraftShape | null {
  const context = store.state.live?.snapshot.context;
  if (context === undefined) return null;
  return { leagueName: context.leagueName ?? null, teams: context.settings.teams };
}

/** True while the channel has been told "not found" for good. */
function useNotFound(store: DraftStore): boolean {
  const lost = (): boolean => {
    const { connection } = store.state;
    return connection.phase === "stopped" && connection.reason === "notFound";
  };
  const [notFound, setNotFound] = useState(lost);
  useEffect(() => {
    setNotFound(lost());
    return store.subscribe(() => setNotFound(lost()));
  }, [store]);
  return notFound;
}

type EspnShape = { readonly feedId: string; readonly shape: DraftShape };

/** Look for the followed ESPN draft again when the server no longer knows its feed. */
function useEspnRefind(
  props: AppProps,
  store: DraftStore,
  now: {
    readonly following: boolean;
    readonly draftId: string | null;
    readonly slot: number | null;
    readonly remembered: Remembered;
    readonly update: (next: Remembered) => void;
  },
): { readonly refind: Refind | null; readonly noteDraft: (found: EspnDraft) => void } {
  const { following, draftId, slot, remembered, update } = now;
  const espnShape = useRef<EspnShape | null>(null);
  const notFound = useNotFound(store);
  const checkedUrl = checkServerUrl(props.serverUrl);
  const known = espnShape.current?.feedId === draftId ? espnShape.current?.shape : null;
  const refind = useRefind({
    active: following && notFound && draftId !== null && ESPN_FEED_ID.test(draftId),
    url: checkedUrl.ok ? `${checkedUrl.url}/api/v1/espn/feeds/mine` : null,
    token: remembered.token,
    read: props.readFeeds ?? browserReadFeeds,
    shape: known ?? shapeOf(store),
    followed: draftId,
    onFound: (found) => {
      espnShape.current = {
        feedId: found.feedId,
        shape: { leagueName: found.leagueName, teams: found.teams },
      };
      moveInAddress(window.location, window.history, found.feedId);
      update(movedTo(remembered, found.feedId, slot ?? found.slot));
    },
  });
  const noteDraft = (found: EspnDraft): void => {
    espnShape.current = {
      feedId: found.feedId,
      shape: { leagueName: found.leagueName, teams: found.teams },
    };
  };
  return { refind, noteDraft };
}

/** Goes on by hand from the followed draft on the Practice page, in a new tab: this draft
 * keeps running behind it. */
export function openPractice(offer: ByHandOffer): void {
  const ask = new URLSearchParams({ from: offer.draftId, slot: String(offer.slot) });
  window.open(`practice/?${ask.toString()}`, "_blank", "noopener");
}

/** What the page remembers, with the draft `named` in the address put first; every
 * change is saved, beside what another tab saved for its own drafts. */
function useRemembered(
  store: TextStore,
  named: string | null,
): [Remembered, (next: Remembered) => void, (next: Remembered) => void] {
  const [remembered, setRemembered] = useState(() => {
    const loaded = loadRemembered(store);
    return named === null ? loaded : { ...loaded, draftId: named };
  });
  const update = (next: Remembered): void => {
    setRemembered(next);
    saveRemembered(store, next, remembered);
  };
  return [remembered, update, setRemembered];
}

/** The draft named in the address, if it is one: nonsense there is as good as nothing. */
const useNamed = (address: AppProps["draftFromAddress"]) =>
  useMemo(() => (address ? followed(address.trim()) : null), [address]);

export function App(props: AppProps): JSX.Element {
  const store = useMemo(() => new DraftStore(), []);
  const named = useNamed(props.draftFromAddress);
  const [remembered, update, setRemembered] = useRemembered(props.storage, named);
  // Only a draft named in the address is followed by itself: a sent link should just work.
  const [following, setFollowing] = useState(named !== null);
  const [client, setClient] = useState<ClientLike | null>(null);
  const [account, setAccount] = useAccount(props.loadAccount);
  const opened = useRef(0); // channels opened: a late answer about an earlier one is dropped
  const { left, signOut } = useSignOut(props, setAccount, setRemembered);
  const draftId = remembered.draftId;
  const slot = draftId === null ? null : (remembered.slots[draftId] ?? null);
  const tags = useTags(props.loadTags, following ? remembered.token : null);
  const siteTheme = useSiteTheme();

  const now = { following, draftId, slot, remembered, update };
  const { refind, noteDraft } = useEspnRefind(props, store, now);
  const [team, start] = useFollowedSeat(props, now, setFollowing, store);
  const leave = useDraftAddress({ ...now, setFollowing });
  const drafts = useOtherDrafts(following, readOwn(props, account, remembered.token));

  useChannel(props, store, opened, setClient, {
    draftId: following ? draftId : null,
    slot,
    token: remembered.token,
    onMoved: (to, column) => {
      moveInAddress(window.location, window.history, to);
      update(movedTo(remembered, to, column));
    },
    onLive: team.onLive,
  });

  useKeptDraft(props.storage, store, { following, draftId, slot, account });

  useHeadingOnNew(following && draftId !== null);
  if (!following || draftId === null) {
    return (
      <SetupScreen
        key={left}
        app={props}
        remembered={remembered}
        account={account}
        onSignOut={() => drafts.forget(signOut)}
        onList={drafts.keep}
        onStart={start}
        onFollowEspn={(found, token) => {
          noteDraft(found);
          update(followingEspn(remembered, found, token));
          setFollowing(true);
        }}
      />
    );
  }
  return (
    <LiveDraftLater
      app={props}
      token={remembered.token}
      draftId={draftId}
      {...drafts.line(draftId, (to, leagueId) => start(to, remembered.token, leagueId))}
      turnSignal={{ storage: props.storage }}
      theme={siteTheme}
      store={store}
      refind={refind}
      slot={slot}
      findingTeam={team.finding}
      notice={team.notice}
      tags={tags}
      onGoByHand={openPractice}
      onChooseSlot={(chosen) => chooseSlot(store, now, chosen, team.forget)}
      onSayPresence={(team, presence) => {
        const to = { draftId, token: remembered.token };
        sendPresence(props, store, { ...to, current: sameChannel(opened) }, team, presence);
      }}
      onRetry={() => client?.retry()}
      onOpenSettings={leave}
    />
  );
}

/** The team held belongs to a manager, not to a column: when a live board puts that
 * manager in another column (the commissioner reshuffled), the page follows them there
 * and says so once. A manager who left the draft clears the team, so the panel asks. */
function useOrderChange(now: SeatNow): {
  readonly onLive: (context: DraftContext) => void;
  readonly notice: string | null;
  readonly clear: () => void;
} {
  const [said, setSaid] = useState<{ draftId: string; text: string } | null>(null);
  const latest = useRef(now);
  latest.current = now;
  useEffect(() => {
    if (!now.following) setSaid(null);
  }, [now.following]);
  const onLive = (context: DraftContext): void => {
    const { following, draftId, slot, remembered, update } = latest.current;
    if (!following || draftId === null || slot === null) return;
    const check = checkSeat(context, remembered.managers?.[draftId] ?? null, slot);
    if (check.kind === "same") return;
    if (check.kind === "learn") {
      update(withManager(remembered, draftId, check.managerId));
      return;
    }
    setSaid({ draftId, text: check.notice });
    update(
      check.kind === "gone"
        ? withoutSeat(remembered, draftId)
        : withMovedSeat(remembered, draftId, check.slot),
    );
  };
  const notice = said !== null && said.draftId === now.draftId ? said.text : null;
  return { onLive, notice, clear: () => setSaid(null) };
}

/** What keeps the person's team right: their seat in a league's draft, and their
 * manager when the order changes. */
function useTeam(props: AppProps, now: SeatNow, store: DraftStore) {
  // The draft's own league, as its board names it: not always the one chosen (#1573).
  const leagueId = useBoardLeague(store, now.draftId) ?? props.leagueId ?? null;
  const seat = useSeat({ ...props, leagueId }, now);
  const order = useOrderChange(now);
  return {
    finding: seat.finding,
    notice: seat.notice ?? order.notice,
    onLive: order.onLive,
    forget: order.clear,
  };
}

/** The followed draft and the page's address go together (`draft-address.ts` has the rule):
 * following puts the draft in the address, so a reload or the Back button of a phone that
 * threw the page away finds it again; Back leaves the draft for the setup form, Forward
 * follows it again. Returns what leaves the draft for the form, taking it out of the
 * address too. */
function useDraftAddress(
  now: SeatNow & { readonly setFollowing: (following: boolean) => void },
): () => void {
  const latest = useRef(now);
  latest.current = now;
  const { following, draftId } = now;
  useEffect(() => {
    if (following && draftId !== null) followInAddress(window.location, window.history, draftId);
  }, [following, draftId]);
  useEffect(() => {
    const onPop = (): void => {
      const { remembered, update, setFollowing } = latest.current;
      const named = followed((landedInAddress(window.location, window.history) ?? "").trim());
      if (named === null) {
        setFollowing(false);
        return;
      }
      if (named !== remembered.draftId) update({ ...remembered, draftId: named });
      setFollowing(true);
    };
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);
  return () => {
    // Back one step when following added one (the page hears that Back too and shows the
    // form again); else the address is cleaned where it is. An open Find goes first.
    closeAllOver(window, () => {
      leaveInAddress(window.location, window.history);
      now.setFollowing(false);
    });
  };
}

/** The seat lookup, and starting to follow a draft picked on this page. With `leagueId`
 * (a draft picked by its league's name) the seat is looked up in that league, else in
 * the one chosen on the League page. */
function useFollowedSeat(
  props: AppProps,
  now: SeatNow,
  setFollowing: (following: boolean) => void,
  store: DraftStore,
): [ReturnType<typeof useTeam>, (draftId: string, token: string, leagueId?: string) => void] {
  const [followed, setFollowed] = useState<string | null>(null);
  const team = useTeam({ ...props, leagueId: followed ?? props.leagueId ?? null }, now, store);
  const start = (draftId: string, token: string, leagueId?: string): void => {
    setFollowed(leagueId ?? null);
    now.update({ ...now.remembered, draftId, token });
    setFollowing(true);
  };
  return [team, start];
}

/** How long the panel says "Finding your team…" before it asks, as it always has. */
export const SEAT_WAIT_MS = 2_000;

/** A followed Sleeper draft of the league `leagueId`: ask the server for
 * the saved username's seat in its draft order and take it. The follow itself has
 * started already; this only fills the team in. With no team remembered, `finding` says
 * the panel is still looking (for at most :data:`SEAT_WAIT_MS`, or until the answer
 * comes). A team found this way is looked for again whenever the draft is opened, and
 * `notice` says so once if the order has changed since. A late answer is used only
 * while the same draft is followed and the team is as it was when asking; a team chosen
 * by hand always wins and is never looked for again. */
function useSeat(
  props: AppProps,
  now: SeatNow,
): { readonly finding: boolean; readonly notice: string | null } {
  const { following, draftId, slot, remembered } = now;
  const { leagueId, leagueUser, readLeague } = props;
  const token = remembered.token;
  const [done, setDone] = useState<string | null>(null);
  const [said, setSaid] = useState<{ draftId: string; seat: number; text: string } | null>(null);
  const latest = useRef(now);
  latest.current = now;
  const asking =
    following &&
    draftId !== null &&
    (slot === null || (remembered.looked ?? []).includes(draftId)) &&
    !ESPN_FEED_ID.test(draftId) &&
    typeof leagueId === "string" &&
    typeof leagueUser === "string" &&
    readLeague !== undefined;
  useEffect(() => {
    if (!asking || draftId === null || !leagueId || !leagueUser || readLeague === undefined) {
      return undefined;
    }
    let live = true;
    const asked = latest.current.slot;
    const timer = setTimeout(() => setDone(`${draftId} ${leagueId}`), SEAT_WAIT_MS);
    const finish = (): void => {
      if (live) setDone(`${draftId} ${leagueId}`);
    };
    void readLeague(leagueId, token, leagueUser).then((got) => {
      finish();
      if (!live || !wasRead(got) || got.draftSlot === null) return;
      const { state } = got;
      if (state.kind === "drafted" || state.kind === "over" || state.draftId !== draftId) return;
      const text = takeSeat(latest.current, draftId, asked, got.draftSlot);
      if (text !== null) setSaid({ draftId, seat: got.draftSlot, text });
    }, finish);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [asking, draftId, leagueId, leagueUser, readLeague, token]);
  // Said while that draft is followed with that seat, and once: leaving ends it.
  useEffect(() => {
    if (!following) setSaid(null);
  }, [following]);
  const notice = said !== null && said.draftId === draftId && said.seat === slot ? said.text : null;
  return { finding: asking && slot === null && done !== `${draftId} ${leagueId}`, notice };
}

/** The person picked a team by hand: it is kept, and never looked for again. The same
 * team as is held changes nothing but that; another one drops what the old team's
 * channel held, now and not a frame later. */
function chooseSlot(store: DraftStore, now: SeatNow, chosen: number, forget: () => void): void {
  const { draftId, slot, remembered } = now;
  if (draftId === null) return;
  if (chosen === slot) {
    if ((remembered.looked ?? []).includes(draftId)) now.update(withoutLooked(remembered, draftId));
    return;
  }
  // What is held is another team's (or no team's): drop it now, not a frame later.
  forget();
  store.dispatch({ kind: "reset" });
  now.update(withSlot(remembered, draftId, chosen));
}

type SeatNow = {
  readonly following: boolean;
  readonly draftId: string | null;
  readonly slot: number | null;
  readonly remembered: Remembered;
  readonly update: (next: Remembered) => void;
};

/** Save the seat Sleeper named, if nothing changed while asking: still this draft, still
 * the team that was held when asking, and (when one was held) still not a hand-made
 * choice. Returns what to tell the person, or `null` for nothing. */
function takeSeat(
  cur: SeatNow,
  draftId: string,
  asked: number | null,
  seat: number,
): string | null {
  const byPage = (cur.remembered.looked ?? []).includes(draftId);
  if (!cur.following || cur.draftId !== draftId || cur.slot !== asked) return null;
  if (asked !== null && !byPage) return null;
  if (seat === asked) return null;
  cur.update(withLookedSlot(cur.remembered, draftId, seat));
  return asked === null ? null : `Your draft spot changed from ${asked} to ${seat} in Sleeper.`;
}
