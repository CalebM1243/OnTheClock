/**
 * The top of the Draft page: the draft that is next for the person's Sleeper leagues, or the
 * ESPN league they are on, as a card with a countdown (Lobby.tsx); the drafts after it; and
 * what is left to do. Without a saved username, or when the list can't be read, it is the
 * league chosen on the League page. After the draft it leads to the week.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { SleeperUserLeague } from "../core/api.gen";
import { rememberOver } from "../league/over-leagues";
import { wasRead, type SleeperLeagueRead } from "../league/draft-state";
import {
  canTryAgain,
  ESPN_CHOICE_KEY,
  chosenLeague,
  loadChoice,
  loadPlatform,
  SLEEPER_DOWN,
  type Failure,
  type ListedEspnLeague,
  type LoadedLeagues,
  type LoadedUserLeagues,
} from "../league/load";
import type { Readings } from "../site/draft-reading";
import { isRememberedDrafted, rememberDrafted } from "../league/drafted-leagues";
import { openingThursday, isBetweenSeasons } from "../league/kickoff";
import { SavedListLater, savedListSoon } from "../site/SavedListLater";
import { useLeftToDo, type ListOf } from "../site/LeftToDoLater";
import type { Fix } from "../site/ready";
import { boardFix } from "../site/links-to";
import { Skeleton } from "../site/Skeleton";
import { Problem } from "../site/Problem";
import { NO_CONNECTION, OUR_SIDE } from "../site/problem-words";
import { DraftGoal } from "./DraftGoal";
import { moveGoals } from "../league/goals";
import { draftedSinceRead, loadDraftRecord, type DraftRecord } from "./draft-record-store";
import { DraftRecordCard } from "./DraftRecordCard";
import { LEAGUE_UNREAD, type ReadLeague } from "./league-draft";
import type { LoadYahoo, YahooNight } from "./yahoo-night";
import { LeadCard } from "./Lobby";
import { DraftPrepLater } from "./DraftPrepLater";
import { OtherCardsLater } from "./OtherCardsLater";
import { goToLeague, NewSeason } from "../league/NewSeason";
import { findRenewal, type Renewal } from "../league/renewal";
import { useDetails, withKind, type LoadDay, type NextLeague } from "./lobby-read";
import { espnKindKey, rememberFormat, rememberRead } from "../site/league-kind";
import { useLookAgain } from "./look-again";
import { espnDrafts, nextDrafts, overlapLines, soonest, type NextDraft } from "./next-drafts";
import { LOBBY_CSS } from "./lobby.styles";
import { LEFT_CSS } from "../ui/left-over.styles";
import type { TextStore } from "./remembered";
import { keepEspnLeagues, keptEspnLeague, keptEspnLeagues } from "../site/espn-names";
import { chosenEspnLeague } from "../league/espn-choice";

export type LoadLeagues = (username: string, token: string) => Promise<LoadedUserLeagues>;

export interface DraftNightProps {
  /** Told the person's leagues once read, for the live draft that comes after. */
  readonly onList?: ((leagues: readonly SleeperUserLeague[]) => void) | undefined;
  readonly storage: TextStore;
  readonly token: string;
  /** Signed in, or a key that can be sent. */
  readonly ready: boolean;
  /** Who is signed in couldn't be asked, and somebody was, last time. */
  readonly unreached?: boolean;
  /** Asks who is signed in again, with the reads ("Try again"). */
  readonly onRetry?: (() => void) | undefined;
  /** The server hasn't said yet who is signed in, and someone was here last time. */
  readonly expecting?: boolean;
  /** The Sleeper league chosen on the League page, if any. */
  readonly leagueId: string | null;
  /** The Sleeper username saved with it. */
  readonly leagueUser: string | null;
  /** Who is signed in, as the draft record names them (draft-record-store.ts); null: not known. */
  readonly who?: string | null;
  readonly readLeague: ReadLeague | undefined;
  readonly loadLeagues: LoadLeagues | undefined;
  readonly onFollow: (draftId: string, leagueId: string) => void;
  /** Reads what the server kept of the person's ESPN leagues. */
  readonly loadEspn?: ((token: string) => Promise<LoadedLeagues>) | undefined;
  /** Asks when draft rooms were last read on this account (the "Get ready" line). */
  readonly loadReadings?:
    ((token: string, league?: string) => Promise<Readings | undefined>) | undefined;
  /** Reads a league's draft date, spot and settings, and keeps them. */
  readonly loadDay?: LoadDay | undefined;
  /** Makes the card about the chosen Yahoo league. */
  readonly loadYahoo?: LoadYahoo | undefined;
  /** The person's ESPN draft that is live now, to follow. */
  readonly live?: JSX.Element | null;
  /** Whether one is live isn't known yet: the card waits, so nothing on it moves for it. */
  readonly asking?: boolean;
  /** This year's league became the choice; the page reloads by default. */
  readonly onRenewed?: () => void;
  /** The chosen league's draft is over: its number doesn't belong in the box. */
  readonly onFinished?: (draftId: string) => void;
}

/** A read that could not be done: refused on the way, timed out, busy or broken. Not the same
 * as a good answer with no league (`null`). */
export interface Failed {
  readonly failed: string;
}

export interface Answer<T> {
  /** `undefined` while it is on its way, `null` when there is none (or it failed). */
  readonly value: T | null | undefined;
  /** What to say about it, when the only answer there is failed. */
  readonly failed: string | null;
}

const isFailed = (got: unknown): got is Failed =>
  typeof got === "object" && got !== null && "failed" in got;

/** A read's answer. Each new `look` reads the same thing once more: what was read stays until
 * the new answer is here, and for good if that one has nothing. */
export function useAnswer<T>(
  read: (() => Promise<T | Failed | null>) | null,
  about: readonly unknown[],
  look: number,
): Answer<T> {
  type Found = { readonly value: T | null; readonly failed: string | null };
  const [found, setFound] = useState<Found | null>(null);
  useEffect(() => setFound(null), about);
  useEffect(() => {
    if (read === null) return undefined;
    let live = true;
    const answered = (got: T | Failed | null): void => {
      const next: Found = isFailed(got)
        ? { value: null, failed: got.failed }
        : { value: got, failed: null };
      if (!live) return;
      setFound((was) => (next.value === null && was !== null && was.failed === null ? was : next));
    };
    read().then(answered, () => answered({ failed: OUR_SIDE }));
    return () => {
      live = false;
    };
  }, [...about, look]);
  if (read === null) return { value: null, failed: null };
  return found ?? { value: undefined, failed: null };
}

/** A list that didn't load for a reason asking again can fix. */
function failedList(got: Failure): Failed | null {
  const down = got.kind === "problem" && got.message === SLEEPER_DOWN;
  return got.kind === "problem" && (down || canTryAgain(got)) ? { failed: got.message } : null;
}

/** The saved username's leagues this season; null when there is no list. */
function useLeagueList(props: DraftNightProps, look: number): Answer<readonly SleeperUserLeague[]> {
  const { storage, leagueUser, loadLeagues, token, ready, onList } = props;
  const read =
    leagueUser !== null && loadLeagues !== undefined && ready
      ? () =>
          loadLeagues(leagueUser, token).then((got) => {
            if (got.kind !== "ok") return failedList(got);
            for (const l of got.leagues) rememberFormat(storage, l.leagueId, l.formatName);
            return got.leagues;
          })
      : null;
  const list = useAnswer(read, [leagueUser, loadLeagues, token, ready], look);
  useEffect(() => {
    if (list.value) onList?.(list.value);
  }, [list.value]);
  return list;
}

/** What a league's own read came to. Signed out is not a failure: the sign-in says that. */
function chosenAnswer(got: Awaited<ReturnType<ReadLeague>>): SleeperLeagueRead | Failed | null {
  if (wasRead(got)) return got;
  return got === null || got.problem === "signin" ? null : { failed: got.message };
}

/** The chosen league's state. */
function useChosen(props: DraftNightProps, look: number): Answer<SleeperLeagueRead> {
  const { storage, leagueId, leagueUser, readLeague, token, ready } = props;
  const read =
    leagueId !== null && readLeague !== undefined && ready
      ? () => {
          let lost = false;
          const onLost = (): void => {
            lost = true;
          };
          // With the username, the answer holds the person's own spot too.
          return readLeague(leagueId, token, leagueUser ?? undefined, onLost).then((got) => {
            if (wasRead(got)) rememberRead(storage, leagueId, got);
            return lost && !wasRead(got) ? { failed: LEAGUE_UNREAD } : chosenAnswer(got);
          });
        }
      : null;
  return useAnswer(read, [leagueId, leagueUser, readLeague, token, ready], look);
}

/** How far the league the person is on has got, once its draft is behind it. */
export type Done = "drafted" | "over";

interface Finished {
  /** `sleeper:123` or `espn:456`, the key "Get ready" keeps its facts under. */
  readonly key: string;
  readonly done: Done;
  readonly draftId?: string;
  /** The page of its report. `undefined`: the league's read isn't in yet. */
  readonly report?: string | null;
  /** ESPN keeps a league's number from year to year. */
  readonly season?: string;
}

/** What the list says of each ESPN league's keeping. */
function rememberEspnRead(storage: TextStore, leagues: readonly ListedEspnLeague[]): void {
  for (const l of leagues) {
    // "mock" is no kind a chosen league is kept under.
    const leagueKind = l.leagueKind === "mock" ? null : l.leagueKind;
    rememberRead(storage, espnKindKey(l.leagueId), { leagueKind, kept: l.kept?.length });
  }
}

/** The account's ESPN leagues. Read on every platform: an ESPN draft to come stands with
 * Sleeper's (#2377). */
function useEspnLeagues(props: DraftNightProps, look: number): Answer<readonly ListedEspnLeague[]> {
  const { storage, loadEspn, token, ready } = props;
  const read =
    loadEspn !== undefined && ready
      ? () =>
          loadEspn(token).then((got) => {
            if (got.kind !== "ok") return failedList(got);
            keepEspnLeagues(
              storage,
              got.leagues.map((l) => ({
                id: l.leagueId,
                season: l.season,
                ...(l.name ? { name: l.name } : {}),
              })),
            );
            rememberEspnRead(storage, got.leagues);
            return got.leagues;
          })
      : null;
  return useAnswer(read, [loadEspn, token, ready], look);
}

/** The ESPN league shown when ESPN is the platform on the League page. */
function shownEspn(
  storage: TextStore,
  leagues: readonly ListedEspnLeague[] | null | undefined,
): ListedEspnLeague | null | undefined {
  if (!leagues) return leagues;
  const chosen = storage.getItem(ESPN_CHOICE_KEY);
  return leagues.find((l) => l.leagueId === chosen) ?? leagues[0] ?? null;
}

/** Whether the card waits for the ESPN list: where this browser goes by ESPN or has seen an
 * ESPN league. Otherwise the list may only add to the page. */
function awaitsEspn(props: DraftNightProps): boolean {
  if (props.loadEspn === undefined) return false;
  if (loadPlatform(props.storage) === "espn") return true;
  return keptEspnLeagues(props.storage).length > 0;
}

/** Drafted as ESPN last said, or on this device since that was read. */
function espnDrafted(props: DraftNightProps, shown: ListedEspnLeague): boolean {
  if (shown.drafted !== false) return shown.drafted === true;
  const league = { ...shown, season: String(shown.season) };
  return draftedSinceRead(props.storage, league, props.who ?? null) !== null;
}

function espnFinished(props: DraftNightProps, shown: ListedEspnLeague): Finished | null {
  const done = shown.seasonOver ? "over" : espnDrafted(props, shown) ? "drafted" : null;
  if (done === null) return null;
  // ESPN names no draft this page could open again.
  return { key: `espn:${shown.leagueId}`, done, season: String(shown.season), report: null };
}

/** The finished draft's own page, which works out its report when it is opened. None for a
 * dynasty league: its draft is most years one of rookies, which gets no grade (#1577). */
function reportOf(chosen: SleeperLeagueRead | null): string | null {
  if (chosen?.draftedId === undefined || chosen.leagueKind === "dynasty") return null;
  return `/app/?${new URLSearchParams({ draft: chosen.draftedId })}`;
}

/** The league the person is on, when its draft is behind it; `undefined` while being read. */
function finishedOf(
  props: DraftNightProps,
  chosen: SleeperLeagueRead | null | undefined,
  espn: ListedEspnLeague | null | undefined,
): Finished | null | undefined {
  const platform = loadPlatform(props.storage);
  if (platform === "espn") return espn ? espnFinished(props, espn) : espn;
  // A Yahoo league's own card says how far it has got (yahoo-night.tsx).
  if (platform === "yahoo") return null;
  if (chosen === undefined) return undefined;
  const kind = chosen?.state.kind;
  if (props.leagueId === null || (kind !== "drafted" && kind !== "over")) return null;
  // A keeper or dynasty league before its draft: the tabs work, the draft isn't done.
  if (chosen?.draftToCome === true) return null;
  return {
    key: `sleeper:${props.leagueId}`,
    done: kind,
    report: reportOf(chosen),
    ...(chosen?.draftedId === undefined ? {} : { draftId: chosen.draftedId }),
  };
}

/** Keep that the league has drafted, so no page counts down to it again. */
function useRememberDrafted(props: DraftNightProps, finished: Finished | null | undefined) {
  const { storage, onFinished } = props;
  useEffect(() => {
    if (finished === null || finished === undefined) return;
    if (finished.draftId !== undefined) onFinished?.(finished.draftId);
    const { key } = finished;
    if (key.startsWith("sleeper:")) rememberDrafted(storage, key.slice("sleeper:".length));
    // The draft prep pages then point to the recap, without the League page (issue #3006).
    if (finished.done === "over") {
      const [platform, id = ""] = key.split(":");
      rememberOver({ storage, platform: platform === "espn" ? "espn" : "sleeper" }, id);
    }
    void import("../site/ready").then((ready) => {
      const was = ready.loadReady(storage).facts[key];
      ready.rememberFacts(storage, key, {
        dateMs: was?.dateMs ?? null,
        readAt: Date.now(),
        drafted: true,
      });
    });
  }, [finished?.key, finished?.done, finished?.draftId]);
}

export function DoneCard(props: {
  readonly done: Done;
  /** This year's league is offered: it is the next thing to do. */
  readonly renewed: boolean;
  readonly name: string | null;
  /** Draft vs reality, once a week has been played. */
  readonly turnedOut?: string | null;
  /** Until then, the draft's own page with its grade (issue #1626). `undefined`: not known
   * yet, so its line keeps its room and what is under the card doesn't move. */
  readonly grade?: string | null | undefined;
  /** An ESPN draft that just ended: where its team is. */
  readonly espnTeam?: string | undefined;
}): JSX.Element {
  const over = props.done === "over";
  const { espnTeam } = props;
  return (
    <section class="ots-card otl-topcard otd-done otd-wide">
      {props.renewed ? null : (
        <>
          <h2>{props.name ?? "Your league"}</h2>
          <p class="otd-done-says">
            {over
              ? "This season is over"
              : espnTeam
                ? "Your ESPN draft is done"
                : "Your draft is done"}
          </p>
        </>
      )}
      <a
        class="ot-btn"
        data-kind={props.renewed ? undefined : "primary"}
        href={over ? "/app/league/#recap" : (espnTeam ?? "/app/league/")}
      >
        {over ? "See the season recap" : espnTeam ? "See your team" : "See your week"}
      </a>
      {props.turnedOut ? (
        <a class="otd-turnout" href={props.turnedOut}>
          How your draft turned out
        </a>
      ) : props.grade ? (
        <a class="otd-turnout" href={props.grade}>
          See your draft's grade
        </a>
      ) : props.grade === undefined ? (
        <span class="otd-turnout" aria-hidden="true" />
      ) : null}
    </section>
  );
}

const DAY = 86_400_000;

/** Whether week 1 of the season the calendar is in has been played (from its Tuesday, until
 * February); from March to then, nothing of this year has. */
export function weekPlayed(now: number): boolean {
  const date = new Date(now);
  const year = date.getFullYear() - (date.getMonth() < 2 ? 1 : 0);
  return now >= openingThursday(year) + 5 * DAY;
}

/** Whether the finished league's season is behind it: Sleeper or ESPN says so, or (an ESPN
 * league not read since) it is an earlier year's. */
export function seasonEnded(finished: Pick<Finished, "done" | "season">, now: number): boolean {
  if (finished.done === "over") return true;
  if (finished.season === undefined) return false;
  const date = new Date(now);
  // In January and February the season that just ran is last year's.
  const running = date.getFullYear() - (date.getMonth() < 2 && !isBetweenSeasons(now) ? 1 : 0);
  return Number(finished.season) < running;
}

/** The record this device kept of that draft, if any. */
function recordOf(props: DraftNightProps, finished: Finished): DraftRecord | null {
  return loadDraftRecord(props.storage, {
    league: finished.key,
    who: props.who ?? null,
    draftId: finished.draftId,
    season: finished.season,
  });
}

/** The draft report on the League page, for the league the card is about. */
function turnedOutHref(props: DraftNightProps, key: string): string {
  const [platform = "", id = ""] = key.split(":");
  if (platform === "espn") return `/app/league/#draft/espn/${id}`;
  const user = props.leagueUser;
  return user === null ? "/app/league/#draft" : `/app/league/#draft/sleeper/${id}/${user}`;
}

/** Where an ESPN league's new team is, until week 1 has been played. */
function newEspnTeam(finished: Finished, played: boolean): string | undefined {
  const id = finished.key.startsWith("espn:") ? finished.key.slice("espn:".length) : null;
  return id === null || played ? undefined : `/app/league/#lineup/espn/${id}`;
}

/** After the draft: the kept grade and picks, or the short card. */
function AfterDraft(props: {
  readonly page: DraftNightProps;
  readonly finished: Finished;
  readonly renewed: boolean;
  readonly name: string | null;
}): JSX.Element {
  const { page, finished, renewed, name } = props;
  // Next to this year's league the old grade would only be in the way.
  const record = renewed ? null : recordOf(page, finished);
  const played = finished.done === "over" || weekPlayed(Date.now());
  const espnTeam = newEspnTeam(finished, played);
  if (record !== null) {
    const over = finished.done === "over";
    return <DraftRecordCard record={record} name={name} over={over} espnTeam={espnTeam} />;
  }
  return (
    <DoneCard
      done={finished.done}
      renewed={renewed}
      name={name}
      espnTeam={renewed ? undefined : espnTeam}
      turnedOut={played && !renewed ? turnedOutHref(page, finished.key) : null}
      grade={played || renewed ? null : finished.report}
    />
  );
}

/** This year's league, when the chosen Sleeper one is over. */
function renewalOf(
  props: DraftNightProps,
  chosen: SleeperLeagueRead | null | undefined,
  list: readonly SleeperUserLeague[] | null | undefined,
): Renewal | null {
  if (chosen?.state.kind !== "over" || props.leagueId === null || !list) return null;
  if (loadPlatform(props.storage) !== "sleeper") return null;
  return findRenewal(list, {
    leagueId: props.leagueId,
    name: chosen.name,
    teams: chosen.teams ?? null,
  });
}

/** Whether the draft to come is surely that of the chosen league's new season. */
function isThisYears(found: Renewal | null, first: NextDraft): found is Renewal {
  return found?.kind === "found" && found.sure && found.league.leagueId === first.leagueId;
}

function NewSeasonCard(props: {
  readonly page: DraftNightProps;
  readonly found: Renewal;
  readonly name: string | null;
  readonly plain: boolean;
  readonly line?: boolean;
}): JSX.Element {
  const { storage, leagueUser, leagueId, token, onRenewed } = props.page;
  return (
    <NewSeason
      found={props.found}
      name={props.name}
      plain={props.plain}
      line={props.line === true}
      listHref="/app/league/"
      onGo={(league) => {
        // Goals kept for the old league go with it; a reload must not cut that short.
        void moveGoals(
          { fetch: (url, init) => fetch(url, init), serverUrl: location.origin, token },
          `sleeper:${leagueId ?? ""}`,
          `sleeper:${league.leagueId}`,
        ).finally(() =>
          goToLeague(storage, leagueUser ?? "", league, onRenewed ?? (() => location.reload())),
        );
      }}
    />
  );
}

/** Make `league` the one the Board shows, then open the Board (at a field of its form). */
function openBoard(props: DraftNightProps, league: NextLeague, at?: Fix): void {
  const { storage, leagueUser } = props;
  const href = at === undefined ? "/app/board/" : boardFix(at);
  if (league.platform === "espn") {
    // The chosen league is the Board's already.
    if (league.chosen) {
      location.assign(href);
      return;
    }
    void import("../site/league-link").then((link) => {
      link.rememberEspn(storage, league.leagueId);
      link.rememberPlatform(storage, "espn");
      location.assign(href);
    });
    return;
  }
  if (leagueUser === null) {
    location.assign(href);
    return;
  }
  void import("../site/league-link").then((link) => {
    link.rememberSleeper(storage, {
      leagueId: league.leagueId,
      username: leagueUser,
      name: league.name,
    });
    link.rememberPlatform(storage, "sleeper");
    location.assign(href);
  });
}

/** The person's spot in the chosen league's draft, and how that draft is run. */
function seatIn(chosen: SleeperLeagueRead | null | undefined): Pick<NextLeague, "slot" | "order"> {
  if (!chosen) return {};
  if (chosen.order !== undefined) return { slot: chosen.order.slot, order: chosen.order };
  return chosen.draftToCome === true ? {} : { slot: chosen.draftSlot };
}

/** The first of the username's drafts to come, with what the chosen league's own read adds. */
function listed(
  props: DraftNightProps,
  first: NextDraft,
  chosen: SleeperLeagueRead | null | undefined,
): NextLeague {
  const own = first.leagueId === props.leagueId;
  return {
    platform: "sleeper",
    leagueId: first.leagueId,
    name: first.name,
    draftId: first.draftId,
    onNow: first.onNow,
    ...(first.due === undefined ? {} : { start: first.due }),
    ...(first.teams === undefined ? {} : { teams: first.teams }),
    ...(own ? seatIn(chosen) : {}),
    ...(own && chosen?.shape ? { shape: chosen.shape } : {}),
    chosen: own,
  };
}

/** The chosen league, not yet drafted, when there is no list to go by. */
function chosenNext(
  props: DraftNightProps,
  chosen: SleeperLeagueRead | null | undefined,
): NextLeague | null {
  const { leagueId, leagueUser } = props;
  if (leagueId === null || !chosen) return null;
  const { state, coming } = chosen;
  const waiting = state.kind === "pre-draft" || state.kind === "drafting";
  const draftId = waiting ? state.draftId : coming?.id;
  if (draftId === null || draftId === undefined) return null;
  return {
    platform: "sleeper",
    leagueId,
    name: chosen.name ?? "Your league",
    draftId,
    onNow: state.kind === "drafting" || coming?.onNow === true,
    ...(coming?.start ? { start: coming.start } : {}),
    // Asked without a username, "no spot" only means nobody was asked for.
    ...(leagueUser === null ? {} : seatIn(chosen)),
    ...(chosen.shape === undefined ? {} : { shape: chosen.shape }),
    chosen: true,
  };
}

/** The league's name as the server says it, else as this browser last knew it. */
function espnName(storage: TextStore, shown: ListedEspnLeague | null | undefined) {
  return shown ? (shown.name ?? keptEspnLeague(storage, shown.leagueId)?.name) : undefined;
}

/** A league's card from what the list says of it. */
function espnLeague(storage: TextStore, league: ListedEspnLeague, chosen: boolean): NextLeague {
  const auction = league.draftType === "auction";
  const offline = league.draftType === "offline";
  const slot = auction || offline ? undefined : league.draftSlot;
  return {
    platform: "espn",
    leagueId: league.leagueId,
    name: espnName(storage, league) ?? "Your ESPN league",
    draftId: null,
    onNow: false,
    ...(league.draftAt === undefined ? {} : { start: league.draftAt }),
    ...(slot === undefined ? {} : { slot }),
    ...(auction ? { order: { type: "auction", slot: null } as const } : {}),
    ...(offline ? { offline } : {}),
    ...(league.teams === null ? {} : { teams: league.teams }),
    chosen,
  };
}

function espnNext(
  storage: TextStore,
  shown: ListedEspnLeague | null | undefined,
): NextLeague | null {
  if (!shown || shown.drafted !== false || shown.seasonOver) return null;
  return espnLeague(storage, shown, true);
}

/** What the page is, as far as is known:
 * - "form": no league to go by, so the link box is the page, as it always was;
 * - "reading": a league is chosen and not read yet;
 * - "lobby": the card about the next draft, or about what comes after it. */
export interface DraftNight {
  readonly kind: "form" | "reading" | "lobby";
  /** Whether the card is about a draft to come or a finished one. */
  /** "over": the league's season has ended, so the next draft is what there is to do. */
  readonly stage?: "before" | "after" | "over" | undefined;
  /** Whose league the page is about, for the ESPN sentence. */
  readonly platform: "sleeper" | "espn" | "yahoo";
  /** The card is about an ESPN draft to come: it says how that draft shows up here. */
  readonly espnCard?: boolean;
  /** A live ESPN draft is shown inside the card, not above it. */
  readonly holdsLive?: boolean;
  /** A draft to come has a date: its countdown leads, and nothing else is put beside it. */
  readonly dated?: boolean;
  readonly top: JSX.Element | null;
}

/** Goes over to `league` (its own preparation, the whole site) and opens its cheat sheet. */
function openSheet(props: DraftNightProps, league: NextLeague): void {
  const { storage } = props;
  const { platform: kind, leagueId: id, name } = league;
  void import("../site/league-link").then((link) => {
    link.chooseLeague(storage, { kind, id, name });
    location.assign("/app/cheatsheet/");
  });
}

/** The chosen league's first rounds, pick neighbours and plan, until its draft is on. */
function Prep(props: {
  readonly page: DraftNightProps;
  readonly league: NextLeague;
}): JSX.Element | null {
  const { league } = props;
  const { loadDay, leagueUser, storage, token } = props.page;
  if (league.onNow || !league.chosen || loadDay === undefined) return null;
  return (
    <DraftPrepLater
      key={league.leagueId}
      league={league}
      leagueUser={leagueUser}
      loadDay={loadDay}
      storage={storage}
      token={token}
    />
  );
}

/** The list under the card. Not read for while a draft is on: no list then. */
function listOf({ storage, ready, token }: DraftNightProps, league: NextLeague): ListOf {
  const key = `${league.platform}:${league.leagueId}`;
  return { storage, league: key, token: ready && !league.onNow ? token : undefined };
}

function Next(props: {
  readonly page: DraftNightProps;
  readonly league: NextLeague;
  readonly others: readonly NextDraft[];
  /** What a card for one of `others` is about. */
  readonly leagueFor?: (draft: NextDraft) => NextLeague;
  /** Under the card: this year's league, where the chosen one is over. */
  readonly after?: JSX.Element | null;
  /** Counts the page's reads: the league's details are read again with them. */
  readonly look: number;
}): JSX.Element {
  const { page, league, look } = props;
  const { storage, token, leagueUser, readLeague, loadDay, loadReadings, ready } = page;
  const details = useDetails({ storage, token, leagueUser, readLeague, loadDay, look }, league);
  const LeftToDo = useLeftToDo(listOf(page, league));
  const clashes = overlapLines([
    { leagueId: league.leagueId, start: details?.start ?? null },
    ...props.others,
  ]);
  // All of it at once: a part that came later would push down what is under it.
  if (details === undefined || LeftToDo === undefined || page.asking === true) {
    return <Skeleton shape="card" />;
  }
  return (
    <>
      <LeadCard
        league={withKind(storage, league)}
        details={details}
        live={league.platform === "espn" ? page.live : null}
        onFollow={page.onFollow}
        clash={clashes.get(league.leagueId)}
        onSheet={props.others.length === 0 ? undefined : () => openSheet(page, league)}
        {...(props.after === undefined ? {} : { after: props.after })}
      />
      <DraftGoal
        key={`goal-${league.leagueId}`}
        league={`${league.platform}:${league.leagueId}`}
        token={token}
        now={Date.now()}
      />
      {league.onNow || LeftToDo === null ? null : (
        <LeftToDo
          key={league.leagueId}
          storage={storage}
          league={`${league.platform}:${league.leagueId}`}
          spot={details.slot}
          read={
            loadReadings !== undefined && ready
              ? () => loadReadings(token, `${league.platform}:${league.leagueId}`)
              : undefined
          }
          token={ready ? token : undefined}
          onBoard={(at) => openBoard(page, league, at)}
        />
      )}
      <Prep page={page} league={league} />
      {props.others.length === 0 ? null : (
        <OtherCardsLater
          page={page}
          drafts={props.others}
          clashes={clashes}
          leagueFor={props.leagueFor}
          onBoard={(other, at) => openBoard(page, other, at)}
          onSheet={(other) => openSheet(page, other)}
        />
      )}
    </>
  );
}

/** Whether there is a league to wait for, or who is signed in: then the page keeps its place
 * with grey shapes. */
function waitsFor(props: DraftNightProps): boolean {
  if (!props.ready) return props.expecting === true;
  return props.leagueId !== null || awaitsEspn(props);
}

/** A Sleeper league seen in season, before (or without) this visit's answer: its card. A
 * league never goes back to undrafted. */
function draftedBefore(
  props: DraftNightProps,
  platform: DraftNight["platform"],
): DraftNight | null {
  if (platform !== "sleeper" || !isRememberedDrafted(props.storage, props.leagueId)) return null;
  const name = loadChoice(props.storage)?.name ?? null;
  const finished = { key: `sleeper:${props.leagueId}`, done: "drafted" } as const;
  const top = <AfterDraft page={props} finished={finished} renewed={false} name={name} />;
  return { kind: "lobby", platform, stage: "after", top };
}

/** Grey shapes in the card's place, which may turn out to be the form's. */
function Reading(): JSX.Element {
  useEffect(savedListSoon, []);
  return <Skeleton shape="card" />;
}

/** The page while an answer is on its way. `elsewhere`: another league may yet take the
 * card (#1642). */
function whileReading(
  props: DraftNightProps,
  platform: DraftNight["platform"],
  elsewhere = false,
): DraftNight {
  // Seen in season once, that holds, and the page needn't open without its button and push
  // everything down a second later.
  const drafted = elsewhere ? null : draftedBefore(props, platform);
  if (drafted !== null) return drafted;
  const holdsLive = platform === "espn";
  return { kind: "reading", platform, holdsLive, top: <Reading /> };
}

/** The page while something it goes by is still to come; `null` when nothing is. */
function stillReading(
  props: DraftNightProps,
  platform: DraftNight["platform"],
  pending: boolean,
  elsewhere: boolean,
): DraftNight | null {
  const waiting = (pending || !props.ready) && waitsFor(props);
  return waiting ? whileReading(props, platform, elsewhere) : null;
}

/** Whether the username's leagues may yet name a draft to come: the list is still on its way,
 * or names one. A finished league's card drawn before then would be swapped for another's. */
function mayNameAnother(
  props: DraftNightProps,
  list: readonly SleeperUserLeague[] | null | undefined,
  first: NextDraft | undefined,
): boolean {
  const asked = props.leagueUser !== null && props.loadLeagues !== undefined;
  return first !== undefined || (asked && (!props.ready || list === undefined));
}

/** Why there is no card, when that is a fault and not "no league". */
function readFailure(
  props: DraftNightProps,
  platform: DraftNight["platform"],
  answers: {
    readonly list: Answer<unknown>;
    readonly chosen: Answer<unknown>;
    readonly espn: Answer<unknown>;
    readonly yahoo: Answer<unknown>;
  },
): string | null {
  if (props.unreached === true && !props.ready) {
    return navigator.onLine ? OUR_SIDE : NO_CONNECTION;
  }
  if (platform === "espn") return answers.espn.failed;
  if (platform === "yahoo") return answers.yahoo.failed;
  return props.leagueId === null ? answers.list.failed : answers.chosen.failed;
}

/** The saved league's name, as far as this device knows it. */
function savedName(storage: TextStore, platform: DraftNight["platform"]): string | null {
  if (platform !== "espn") return chosenLeague(storage, platform)?.name ?? null;
  const id = chosenEspnLeague(storage);
  return id === null ? null : (keptEspnLeague(storage, id)?.name ?? null);
}

/** The card's place, when the league couldn't be read: what failed, and "Try again". */
function couldNotRead(
  props: DraftNightProps,
  platform: DraftNight["platform"],
  message: string,
  onRetry: () => void,
): DraftNight {
  const drafted = draftedBefore(props, platform);
  if (drafted !== null) return drafted;
  const name = savedName(props.storage, platform);
  const top = (
    <section class="ots-card otd-unread otd-wide">
      {name === null ? null : <p class="otd-unread-name">{name}</p>}
      <Problem what="your draft" message={message} onRetry={onRetry} page />
    </section>
  );
  return { kind: "lobby", platform, top };
}

/** No card to show: the form, or what failed. */
function noCard(
  props: DraftNightProps,
  platform: DraftNight["platform"],
  failed: string | null,
  onRetry: () => void,
): DraftNight {
  return failed === null
    ? plainForm(props, platform)
    : couldNotRead(props, platform, failed, onRetry);
}

/** Counts the page's reads: on its own, and each "Try again". */
function useReads(due: number | null, onRetry: (() => void) | undefined): [number, () => void] {
  const [tries, setTries] = useState(0);
  const look = useLookAgain(due) + tries;
  const again = (): void => {
    setTries((n) => n + 1);
    onRetry?.();
  };
  return [look, again];
}

/** No draft to show: the form, with the list of what is left for the league saved here. */
function plainForm(props: DraftNightProps, platform: DraftNight["platform"]): DraftNight {
  const { loadReadings, token, ready } = props;
  return {
    kind: "form",
    platform,
    top: (
      <SavedListLater
        storage={props.storage}
        read={loadReadings !== undefined && ready ? () => loadReadings(token) : undefined}
        token={ready ? token : undefined}
      />
    ),
  };
}

/** What was read of the person's leagues; `undefined` for a read still on its way. */
interface Reads {
  readonly chosen: SleeperLeagueRead | null | undefined;
  readonly espn: ListedEspnLeague | null | undefined;
  readonly finished: Finished | null | undefined;
  /** This year's league was found: the card about it says the rest. */
  readonly newSeason: boolean;
  readonly look: number;
}

/** The page about the chosen league, with no other draft to come. */
function aboutChosen(
  props: DraftNightProps,
  reads: Reads,
  renewed: JSX.Element | null,
): JSX.Element | null {
  const { chosen, espn, finished } = reads;
  const platform = siteOf(props.storage);
  if (finished) {
    const name = (platform === "espn" ? espnName(props.storage, espn) : chosen?.name) ?? null;
    return (
      <>
        {renewed}
        <AfterDraft page={props} finished={finished} renewed={reads.newSeason} name={name} />
      </>
    );
  }
  const next = platform === "espn" ? espnNext(props.storage, espn) : chosenNext(props, chosen);
  return next === null ? null : <Next page={props} league={next} others={[]} look={reads.look} />;
}

/** Whose league the page is about. */
function siteOf(storage: DraftNightProps["storage"]): DraftNight["platform"] {
  return loadPlatform(storage);
}

/** The chosen Yahoo league's card: `undefined` while it is being read, `null` when there is
 * none (no Yahoo league chosen, or Yahoo leagues are not offered). */
function useYahoo(props: DraftNightProps, look: number): Answer<YahooNight> {
  const { storage, loadYahoo, token, ready } = props;
  const league = chosenLeague(storage, "yahoo");
  const chosen = loadPlatform(storage) === "yahoo" && league !== null;
  const read =
    chosen && loadYahoo !== undefined && ready
      ? () => loadYahoo(league.leagueId, league.name, token)
      : null;
  return useAnswer(read, [league?.leagueId, loadYahoo, token, ready], look);
}

/** The page about the chosen Yahoo league; `null` when the page isn't about one. */
function yahooPage(
  props: DraftNightProps,
  found: YahooNight | null | undefined,
): DraftNight | null {
  if (loadPlatform(props.storage) !== "yahoo") return null;
  if (found === undefined || (!props.ready && props.expecting === true)) {
    return whileReading(props, "yahoo");
  }
  if (found === null) return null;
  const { stage, top } = found;
  // Its card says the date itself; one not yet drafted counts as dated.
  return { kind: "lobby", platform: "yahoo", stage, dated: stage === "before", top };
}

/** The chosen league's own card: before its draft, or after it (or after its season). */
function lobbyOf(
  finished: Parameters<typeof seasonEnded>[0] | null | undefined,
  platform: ReturnType<typeof siteOf>,
  top: JSX.Element,
): DraftNight {
  if (!finished) {
    return { kind: "lobby", platform, stage: "before", holdsLive: platform === "espn", top };
  }
  return {
    kind: "lobby",
    platform,
    stage: seasonEnded(finished, Date.now()) ? "over" : "after",
    top,
  };
}

/** Every draft still to come, Sleeper's and ESPN's, soonest first. */
function draftsToCome(
  props: DraftNightProps,
  list: readonly SleeperUserLeague[] | null | undefined,
  leagues: readonly ListedEspnLeague[] | null | undefined,
): readonly NextDraft[] {
  const now = Date.now();
  const coming = (leagues ?? []).filter((l) => {
    const league = { ...l, season: String(l.season) };
    return draftedSinceRead(props.storage, league, props.who ?? null) === null;
  });
  return soonest([...(list ? nextDrafts(list, now) : []), ...espnDrafts(coming, now)]);
}

/** The card's league for the draft that is first. */
function leagueFor(
  props: DraftNightProps,
  first: NextDraft,
  known: {
    readonly chosen: SleeperLeagueRead | null | undefined;
    readonly leagues: readonly ListedEspnLeague[] | null | undefined;
    readonly espn: ListedEspnLeague | null | undefined;
  },
): NextLeague {
  const league =
    first.platform === "espn"
      ? known.leagues?.find((l) => l.leagueId === first.leagueId)
      : undefined;
  if (league === undefined) return listed(props, first, known.chosen);
  const own = league.leagueId === known.espn?.leagueId && siteOf(props.storage) === "espn";
  return espnLeague(props.storage, league, own);
}

/** Whether the chosen Sleeper league's own read is still out: it holds the person's spot, and
 * its card waits for it, so nothing on it moves afterwards. */
const spotToCome = (
  props: DraftNightProps,
  first: NextDraft | undefined,
  chosen: SleeperLeagueRead | null | undefined,
): boolean =>
  first?.platform !== "espn" && first?.leagueId === props.leagueId && chosen === undefined;

/** Whether the chosen league, with no draft in the list, holds its draft's date itself. */
function ownDate(
  finished: Finished | null | undefined,
  chosen: SleeperLeagueRead | null | undefined,
  espn: ListedEspnLeague | null | undefined,
): boolean {
  if (finished) return false;
  return chosen?.coming?.start !== undefined || espn?.draftAt !== undefined;
}

/** The top of the page: the next draft, or what comes after it. */
export function useDraftNight(props: DraftNightProps): DraftNight {
  const [due, setDue] = useState<number | null>(null);
  const [look, again] = useReads(due, props.onRetry);
  const answers = {
    list: useLeagueList(props, look),
    chosen: useChosen(props, look),
    espn: useEspnLeagues(props, look),
    yahoo: useYahoo(props, look),
  };
  const list = answers.list.value;
  const chosen = answers.chosen.value;
  const leagues = answers.espn.value;
  const espn = shownEspn(props.storage, leagues);
  const finished = finishedOf(props, chosen, espn);
  useRememberDrafted(props, finished);
  const platform = siteOf(props.storage);
  const found = renewalOf(props, chosen, list);
  const renewed = (plain: boolean): JSX.Element | null =>
    found === null ? null : (
      <NewSeasonCard page={props} found={found} name={chosen?.name ?? null} plain={plain} />
    );
  const [first, ...others] = draftsToCome(props, list, leagues);
  const start = first?.start ?? null;
  useEffect(() => setDue(start), [start]);
  const unsure = leagues === undefined && awaitsEspn(props);
  const waits = spotToCome(props, first, chosen);
  // A draft still to come goes first, whatever has happened in another league.
  if (first !== undefined && !waits && !unsure) {
    const league = leagueFor(props, first, { chosen, leagues, espn });
    // The card is about this year's league already: a second one would say it twice.
    const after = isThisYears(found, first) ? (
      <NewSeasonCard page={props} found={found} name={null} plain line />
    ) : (
      renewed(true)
    );
    const top = (
      <Next
        page={props}
        league={league}
        others={others}
        leagueFor={(draft) => leagueFor(props, draft, { chosen, leagues, espn })}
        after={after}
        look={look}
      />
    );
    const espnCard = league.platform === "espn";
    return { kind: "lobby", platform, stage: "before", espnCard, dated: start !== null, top };
  }
  const pending = [waits || unsure ? undefined : null, list, finished].includes(undefined);
  const elsewhere = mayNameAnother(props, list, first);
  const about =
    yahooPage(props, answers.yahoo.value) ?? stillReading(props, platform, pending, elsewhere);
  if (about !== null) return about;
  const top = aboutChosen(
    props,
    { chosen, espn, finished, newSeason: found?.kind === "found", look },
    renewed(false),
  );
  if (top === null) return noCard(props, platform, readFailure(props, platform, answers), again);
  return { ...lobbyOf(finished, platform, top), dated: ownDate(finished, chosen, espn) };
}

export const DRAFT_NIGHT_CSS =
  LOBBY_CSS +
  LEFT_CSS +
  `
.otd-other button[type="submit"] { display: block; width: 100%; margin-top: var(--ot-space-3); }
/* The plain one is the lead card's last line: the next-step link with its arrow (#1593). */
.otd-setup .ots-new-season button:not([data-kind]) { display: inline-flex; align-items: center; align-self: flex-start; min-height: var(--ot-control); padding: 0; border: 0; background: none; box-shadow: none; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.ots-new-season button:not([data-kind])::before { content: ""; box-sizing: border-box; width: 7px; height: 7px; margin: 0 10px 2px 3px; border-right: 2px solid currentColor; border-bottom: 2px solid currentColor; transform: rotate(-45deg); }
.otd-lead .ots-new-season p { font-size: var(--ot-text-base); }
/* At large text the words need two lines: on one they stuck out of the card. */
.ots-new-season-line .ot-btn { white-space: normal; text-align: left; }
.ots-new-season p { margin: 0; color: var(--ot-text); font-size: var(--ot-text-lg); line-height: 1.3; }
.ots-new-season { display: flex; flex-direction: column; gap: 8px; }
.otd-unread { padding: 0; }
.otd-unread-name { margin: 0; padding: var(--ot-space-4) var(--ot-space-4) 0; text-align: center; color: var(--ot-muted); font-size: var(--ot-text-sm); overflow-wrap: anywhere; }
.otd-unread .ots-problem { padding-top: var(--ot-space-3); background: none; }
.otd-done { display: flex; flex-direction: column; gap: var(--ot-space-2); }
.otd-done h2 { margin: 0; font-size: var(--ot-text-lg); line-height: 1.2; overflow-wrap: anywhere; }
.otd-lobby .otd-done-says { margin: 0 0 var(--ot-space-2); color: var(--ot-text); font: 700 var(--ot-text-display)/1.1 var(--ot-font-head); }
.otd-done .ot-btn { min-height: 50px; font-size: var(--ot-text-base); font-weight: 700; text-decoration: none; }
@media (min-width: 900px) { .otd-done .ot-btn { align-self: flex-start; min-width: 280px; } }
`;
