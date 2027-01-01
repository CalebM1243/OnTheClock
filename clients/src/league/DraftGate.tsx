/**
 * The first four tabs for a league that is not in its season: before its draft the first is
 * "Your draft" and the others say when they open; after the season
 * the first is "Off-season" and the others lead to it. A league in season, or one whose
 * state can't be read, gets the tab as before.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import { passes } from "../site/ask-again";
import { Empty } from "../site/Empty";
import { Instead } from "../site/instead";
import { espnKindKey, rememberKind } from "../site/league-kind";
import { DraftSoon } from "./DraftSoon";
import {
  espnState,
  loadSleeperState,
  STATE_TIMEOUT_MS,
  type ComingDraft,
  type LeagueState,
} from "./draft-state";
import { ESPN_CHOICE_KEY, chosenLeague, type LeagueFetch, type ServerRead } from "./load";
import { loadListedEspn } from "./espn-listed";
import { isRememberedDrafted, rememberDrafted } from "./drafted-leagues";
import { chosenEspnLeague } from "./espn-choice";
import { rememberPlay } from "./kind";
import { platformLink } from "./platform-link";
import { Loading } from "./Loading";
import { BeforeDraftLater } from "./BeforeDraftLater";
import { ClosedTab } from "./ClosedTab";
import { OffSeasonContext, SEASON_OVER, type OffSeasonPage } from "./off-season";
import { OffSeasonLater } from "./OffSeasonLater";
import type { TabProps } from "./types";

/** The tabs this stands in front of. */
export const DRAFT_GATED = new Set(["week", "lineup", "waivers", "trade"]);

interface Known {
  readonly league: string;
  readonly state: LeagueState | null;
  readonly name: string | null;
  /** A draft still to come, while the tabs stay open. */
  readonly coming?: ComingDraft | undefined;
  /** The ESPN league the card is about (digits), when it is one. */
  readonly espnId?: string | null;
  /** ESPN: drafted, with no week open there yet (#2435). */
  readonly noWeek?: true;
  /** Whether the season is over; unset when the read said nothing. */
  readonly over?: boolean | undefined;
}

const ESPN_ID = /^\d{1,20}$/;

/** Answers kept for a short while per page, so moving between tabs doesn't ask again. */
const KEPT_MS = 20_000;
/** How old the answer for a league that plays must be before a page that wakes asks again:
 * only the end of its season can change it. */
const SEASON_KEPT_MS = 60 * 60_000;
const kept = new WeakMap<LeagueFetch, Map<string, { at: number; known: Known }>>();

function recall(
  fetchFn: LeagueFetch,
  key: string,
  now: number,
  keptMs: number = KEPT_MS,
): Known | null {
  const found = kept.get(fetchFn)?.get(key);
  return found !== undefined && now - found.at < keptMs ? found.known : null;
}

function remember(fetchFn: LeagueFetch, key: string, now: number, known: Known): void {
  const map = kept.get(fetchFn) ?? new Map<string, { at: number; known: Known }>();
  map.set(key, { at: now, known });
  kept.set(fetchFn, map);
}

/** Whether Sleeper's answer says the season is over; unset when there was none. */
const isOverAnswer = (read: Awaited<ReturnType<typeof loadSleeperState>>): boolean | undefined =>
  read === null ? undefined : read.state?.kind === "over";

async function readSleeper(
  props: Omit<TabProps, "now"> & { readonly platform: ServerRead },
  league: string,
  sleeperId: string | null,
  open: () => boolean,
): Promise<Known> {
  const { serverUrl, storage, fetch, token, platform } = props;
  if (sleeperId === null) return { league, state: null, name: null };
  const read = await loadSleeperState(
    fetch,
    serverUrl,
    token,
    sleeperId,
    undefined,
    null,
    platform,
  );
  if (read?.play !== undefined) rememberPlay(storage, league, read.play);
  if (read?.inSeason === true) rememberDrafted(storage, sleeperId);
  if (open() && read?.leagueKind !== undefined) rememberKind(storage, sleeperId, read.leagueKind);
  return {
    league,
    state: read?.state ?? null,
    name: read?.name ?? null,
    coming: read?.coming,
    over: isOverAnswer(read),
  };
}

/** Asks once where the league is in its year. A kind is kept only while the page is `open`. */
async function readKnown(
  props: Omit<TabProps, "now">,
  league: string,
  sleeperId: string | null,
  open: () => boolean,
): Promise<Known> {
  const { serverUrl, storage, fetch, token, platform } = props;
  if (platform !== "espn") return readSleeper({ ...props, platform }, league, sleeperId, open);
  // The read the bar shares; the gate itself waits no longer than its own limit.
  const late = new Promise<{ kind: "late" }>((r) =>
    setTimeout(() => r({ kind: "late" }), STATE_TIMEOUT_MS),
  );
  const listed = loadListedEspn(fetch, serverUrl, token, {
    shown: storage.getItem(ESPN_CHOICE_KEY),
    quick: true,
  });
  const result = await Promise.race([listed, late]);
  const chosen = storage.getItem(ESPN_CHOICE_KEY);
  const shown =
    result.kind === "ok"
      ? (result.leagues.find((k) => k.leagueId === chosen) ?? result.leagues[0])
      : undefined;
  const espnId = shown !== undefined && ESPN_ID.test(shown.leagueId) ? shown.leagueId : null;
  const kind = shown?.leagueKind;
  if (open() && espnId !== null && (kind === "keeper" || kind === "redraft")) {
    rememberKind(storage, espnKindKey(espnId), kind);
  }
  const noWeek = shown?.noWeek ? { noWeek: shown.noWeek } : {};
  const over = shown?.seasonOver;
  return { league, state: espnState(shown), name: null, espnId, over, ...noWeek };
}

/** The gate's own read, for a page it doesn't stand in front of. */
export async function readYear(
  props: Omit<TabProps, "now">,
): Promise<{ readonly over: boolean | undefined; readonly waiting: boolean }> {
  const sleeperId = chosenLeague(props.storage, props.platform)?.leagueId ?? null;
  const { over, state } = await readKnown(props, props.platform, sleeperId, () => true);
  return { over, waiting: isWaiting(state) };
}

/** The league has no team yet: its draft is ahead, or on now. */
const isWaiting = (state: LeagueState | null): boolean =>
  state?.kind === "pre-draft" || state?.kind === "drafting";

function useLeagueState(props: TabProps): Known | null {
  const { serverUrl, storage, fetch, token, platform, now } = props;
  const sleeperId = chosenLeague(storage, platform)?.leagueId ?? null;
  const league = platform === "espn" ? "espn" : `${platform}:${sleeperId}`;
  const key = `${serverUrl}|${league}|${platform === "espn" ? storage.getItem(ESPN_CHOICE_KEY) : ""}`;
  const [known, setKnown] = useState<Known | null>(() => recall(fetch, key, now()));
  useEffect(() => {
    let live = true;
    const cached = recall(fetch, key, now());
    if (cached !== null) {
      setKnown(cached);
      return undefined;
    }
    setKnown(null);
    void readKnown(props, league, sleeperId, () => live).then((next) => {
      remember(fetch, key, now(), next);
      if (live) setKnown(next);
    });
    return () => {
      live = false;
    };
  }, [key, token, fetch, serverUrl]);
  const waiting = known !== null && (isWaiting(known.state) || known.noWeek === true);
  // No state is no reason to stop looking: Sleeper calls the playoffs something else.
  const playing = known !== null && !waiting && known.state?.kind !== "over" && platform !== "espn";
  // Back from the draft room, or after the last week: ask again, so the tabs open, or the
  // off-season page comes, without a reload.
  useEffect(() => {
    if (!waiting && !playing) return undefined;
    const keptMs = waiting ? KEPT_MS : SEASON_KEPT_MS;
    let live = true;
    const look = (): void => {
      if (document.visibilityState !== "visible") return;
      if (recall(fetch, key, now(), keptMs) !== null) return;
      void readKnown(props, league, sleeperId, () => live).then((next) => {
        // A read that failed says nothing new: what is shown stays.
        if (!live || (next.state === null && (next.espnId ?? null) === null)) return;
        remember(fetch, key, now(), next);
        setKnown(next);
      });
    };
    document.addEventListener("visibilitychange", look);
    return () => {
      live = false;
      document.removeEventListener("visibilitychange", look);
    };
  }, [waiting, playing, key, token, fetch, serverUrl]);
  return known !== null && known.league === league ? known : null;
}

/** What stands in a tab's place once the season is over: the off-season page on the first
 * tab, a short word on the others. */
function offPage(shared: TabProps, tab: string, known: Known | null): OffSeasonPage {
  const { storage, platform } = shared;
  const leagueId =
    platform === "espn"
      ? (known?.espnId ?? chosenEspnLeague(storage))
      : (chosenLeague(storage, platform)?.leagueId ?? null);
  if (tab !== "week") {
    return (message) => <ClosedTab {...shared} message={message} tab={tab} leagueId={leagueId} />;
  }
  return (message) => <OffSeasonLater {...shared} message={message} leagueId={leagueId} />;
}

/** This week of a league whose draft is still to come says when it is, over the tab. */
function underDraftDate(
  tab: JSX.Element,
  coming: ComingDraft | undefined,
  now: () => number,
): JSX.Element {
  if (coming === undefined) return tab;
  return (
    <>
      <DraftSoon draft={coming} now={now()} />
      {tab}
    </>
  );
}

/** A drafted ESPN league before ESPN opens its first week: the tabs have nothing to read. */
function NoWeek(props: {
  readonly leagueId: string | null;
  /** What starts then. */
  readonly what?: string;
}): JSX.Element {
  const href =
    (props.leagueId === null ? null : platformLink("espn", props.leagueId)) ??
    "https://fantasy.espn.com/football/";
  return (
    <Empty
      heading="Waiting for week 1"
      action={{ label: "Open my league on ESPN", href, newTab: true }}
    >
      {props.what ?? "Your lineup, waivers and trades start"} with week 1. Open the league on ESPN
      once week 1 is open there, and it shows up here.
    </Empty>
  );
}

/** A page under More of an ESPN league. Drafted, with no week open there yet, a page that
 * finds nothing says so, where it would report a fault that isn't one. */
export function EspnPageGate(
  props: TabProps & { readonly children: () => JSX.Element },
): JSX.Element {
  const { children, ...shared } = props;
  const known = useLeagueState(shared);
  const waits = known?.noWeek === true;
  const waited = useRef(false);
  if (waits) waited.current = true;
  const instead = (message: string): JSX.Element | null => {
    // A lost request or a fault of ours is still said as one.
    if (passes(message) || /^Too many tries|\(\d{3}\)$/.test(message)) return null;
    if (known === null) return <Loading>Reading the league…</Loading>;
    return waits ? <NoWeek leagueId={known.espnId ?? null} what="This page starts" /> : null;
  };
  // Once week 1 is here the page starts again, and reads it.
  return (
    <Instead.Provider key={waited.current && !waits ? "open" : "first"} value={instead}>
      {children()}
    </Instead.Provider>
  );
}

/** The tab of a league that isn't waiting on its draft, unless it has no week to read yet. */
function inSeason(
  known: Known,
  id: string,
  tab: () => JSX.Element,
  now: () => number,
): JSX.Element {
  if (known.noWeek) return <NoWeek leagueId={known.espnId ?? null} />;
  return underDraftDate(tab(), id === "week" ? known.coming : undefined, now);
}

export function DraftGate(
  props: TabProps & { readonly tab: string; readonly children: () => JSX.Element },
): JSX.Element {
  const { children, tab: id, ...shared } = props;
  const known = useLeagueState(shared);
  // A league this browser chose is read beside its state (#1008), not after it.
  // So is a Sleeper league this browser has seen in season: it never goes back (#1073).
  const beside =
    shared.platform === "espn"
      ? chosenEspnLeague(shared.storage) !== null
      : isRememberedDrafted(
          shared.storage,
          chosenLeague(shared.storage, shared.platform)?.leagueId ?? null,
        );
  const page = offPage(shared, id, known);
  const tab = (): JSX.Element => (
    <OffSeasonContext.Provider value={page}>{children()}</OffSeasonContext.Provider>
  );
  const { onBeforeDraft, onSeasonRead } = shared;
  const waiting = known === null ? null : isWaiting(known.state);
  useEffect(() => {
    if (waiting !== null) onBeforeDraft?.(waiting);
  }, [waiting]);
  useEffect(() => {
    if (known?.over !== undefined) onSeasonRead?.(known.over);
  }, [known?.league, known?.over]);
  if (known === null) return beside ? tab() : <Loading>Reading the league…</Loading>;
  const { state } = known;
  if (state === null || state.kind === "drafted") return inSeason(known, id, tab, shared.now);
  if (state.kind === "over") return page(SEASON_OVER);
  const leagueId = chosenLeague(shared.storage, shared.platform)?.leagueId ?? null;
  return (
    <BeforeDraftLater
      {...shared}
      tab={id}
      state={state}
      leagueId={leagueId}
      espnId={known.espnId ?? null}
    />
  );
}
