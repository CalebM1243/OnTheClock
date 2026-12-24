/**
 * Lineup, Waivers and Trades for a league that is not in its season: before its draft a
 * card leads to the draft; after the season it says so. A league in season, or one whose
 * state can't be read, gets the tab as before.
 */
import type { JSX } from "preact";
import { finishLine, useFinish, type FinishRead } from "./finish";
import { useEffect, useState } from "preact/hooks";

import { Empty } from "../site/Empty";
import { loadKnownEspn } from "../site/espn-known";
import { espnState, loadSleeperState, STATE_TIMEOUT_MS, type LeagueState } from "./draft-state";
import {
  ESPN_CHOICE_KEY,
  loadChoice,
  loadEspnLeagues,
  oldReadText,
  type LeagueFetch,
} from "./load";
import { isRememberedDrafted, rememberDrafted } from "./drafted-leagues";
import { chosenEspnLeague } from "./espn-choice";
import { Loading } from "./Loading";
import type { TabProps } from "./types";

/** The tabs this stands in front of. */
export const DRAFT_GATED = new Set(["week", "lineup", "waivers", "trade"]);

export const SEASON_OVER = "This season is over";

interface Known {
  readonly league: string;
  readonly state: LeagueState | null;
  readonly name: string | null;
  /** The ESPN league the card is about (digits), when it is one. */
  readonly espnId?: string | null | undefined;
}

const ESPN_ID = /^\d{1,20}$/;

/** Answers kept for a short while per page, so moving between tabs doesn't ask again. */
const KEPT_MS = 20_000;
const kept = new WeakMap<LeagueFetch, Map<string, { at: number; known: Known }>>();

function recall(fetchFn: LeagueFetch, key: string, now: number): Known | null {
  const found = kept.get(fetchFn)?.get(key);
  return found !== undefined && now - found.at < KEPT_MS ? found.known : null;
}

function remember(fetchFn: LeagueFetch, key: string, now: number, known: Known): void {
  const map = kept.get(fetchFn) ?? new Map<string, { at: number; known: Known }>();
  map.set(key, { at: now, known });
  kept.set(fetchFn, map);
}

function useLeagueState(props: TabProps): Known | null {
  const { serverUrl, storage, fetch, token, platform, now } = props;
  const sleeperId = platform === "sleeper" ? (loadChoice(storage)?.leagueId ?? null) : null;
  const league = platform === "sleeper" ? `sleeper:${sleeperId}` : "espn";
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
    const done = (next: Known): void => {
      remember(fetch, key, now(), next);
      if (live) setKnown(next);
    };
    if (platform === "sleeper") {
      if (sleeperId === null) {
        done({ league, state: null, name: null });
      } else {
        void loadSleeperState(fetch, serverUrl, token, sleeperId).then((read) => {
          if (read?.inSeason === true) rememberDrafted(storage, sleeperId);
          done({ league, state: read?.state ?? null, name: read?.name ?? null });
        });
      }
    } else {
      // The read the bar shares; the gate itself waits no longer than its own limit.
      const late = new Promise<{ kind: "late" }>((r) =>
        setTimeout(() => r({ kind: "late" }), STATE_TIMEOUT_MS),
      );
      void Promise.race([loadEspnLeagues(fetch, serverUrl, token), late]).then((result) => {
        const chosen = storage.getItem(ESPN_CHOICE_KEY);
        const shown =
          result.kind === "ok"
            ? (result.leagues.find((k) => k.leagueId === chosen) ?? result.leagues[0])
            : undefined;
        done({
          league,
          state: espnState(shown),
          name: null,
          espnId: shown !== undefined && ESPN_ID.test(shown.leagueId) ? shown.leagueId : null,
        });
      });
    }
    return () => {
      live = false;
    };
  }, [key, token, fetch, serverUrl]);
  return known !== null && known.league === league ? known : null;
}

function SeasonOver(
  props: FinishRead & { readonly onOpen?: ((id: string) => void) | undefined },
): JSX.Element {
  const { onOpen } = props;
  const finish = useFinish(props);
  const line = finish === null ? null : finishLine(finish);
  return (
    <Empty
      heading={SEASON_OVER}
      headingId="otl-draft-title"
      {...(onOpen === undefined
        ? {}
        : { action: { label: "See the season recap", onClick: () => onOpen("recap") } })}
    >
      {line === null ? (
        "This league's games are all played."
      ) : (
        <strong class="otl-finish">{line}.</strong>
      )}
    </Empty>
  );
}

/** The season-over card of the league this browser shows. */
function Ended(props: TabProps & { readonly espnId: string | null }): JSX.Element {
  const choice = loadChoice(props.storage);
  return (
    <SeasonOver
      serverUrl={props.serverUrl}
      fetch={props.fetch}
      token={props.token}
      platform={props.platform}
      leagueId={props.platform === "sleeper" ? (choice?.leagueId ?? null) : props.espnId}
      username={choice?.username ?? ""}
      onOpen={props.onOpenTab}
    />
  );
}

function chosenUsername(storage: TabProps["storage"]): string | null {
  return loadChoice(storage)?.username ?? null;
}

/** Where "Practice in this league" goes: Practice opens on the league (a Sleeper one as
 * `?league=`, an ESPN one as `?espn=`). */
function practiceHref(props: {
  readonly platform: TabProps["platform"];
  readonly leagueId: string | null;
  readonly espnId?: string | null | undefined;
}): string {
  const id = props.platform === "espn" ? props.espnId : props.leagueId;
  if (id === undefined || id === null) return "/app/practice/";
  return `/app/practice/?${new URLSearchParams({ [props.platform === "espn" ? "espn" : "league"]: id })}`;
}

type BeforeDraftProps = {
  readonly state: Extract<LeagueState, { kind: "pre-draft" | "drafting" }>;
  readonly platform: TabProps["platform"];
  readonly leagueId: string | null;
  readonly espnId?: string | null | undefined;
  readonly username: string | null;
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
};

/** When the draft starts. Sleeper answers it only when asked with a username, so it is
 * asked for here, before the draft only; for ESPN the extension's read has it. */
function useDraftDate(props: BeforeDraftProps): number | null {
  const { serverUrl, fetch, token, platform, espnId, leagueId, username, state } = props;
  const [date, setDate] = useState<number | null>(null);
  const known = state.kind === "pre-draft" ? (state.startsAt ?? null) : null;
  const waiting = state.kind === "pre-draft" && known === null;
  useEffect(() => {
    if (!waiting) return undefined;
    let live = true;
    void readDraftDate({ serverUrl, fetch, token, platform, espnId, leagueId, username }).then(
      (found) => {
        if (live) setDate(found);
      },
    );
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, espnId, leagueId, username, waiting]);
  return known ?? date;
}

async function readDraftDate(read: Omit<BeforeDraftProps, "state">): Promise<number | null> {
  const { serverUrl, fetch, token, platform, espnId, leagueId, username } = read;
  if (platform === "espn") {
    if (!espnId) return null;
    const leagues = await loadKnownEspn(fetch, serverUrl, token);
    return leagues.find((l) => l.leagueId === espnId)?.draftDate ?? null;
  }
  if (leagueId === null || username === null) return null;
  const got = await loadSleeperState(fetch, serverUrl, token, leagueId, undefined, username);
  return got?.state.kind === "pre-draft" ? (got.state.startsAt ?? null) : null;
}

/** "Your draft is Sat, Aug 28, 7:00 PM", "was planned for" once that has passed. */
export function draftHeading(startsAt: number | null, oldRead: boolean, now: number): string {
  if (startsAt !== null) {
    const when = new Date(startsAt).toLocaleString("en-US", {
      weekday: "short",
      month: "short",
      day: "numeric",
      hour: "numeric",
      minute: "2-digit",
    });
    return startsAt < now ? `Your draft was planned for ${when}` : `Your draft is ${when}`;
  }
  return oldRead
    ? "Your draft hadn't happened when ESPN was last read"
    : "Your draft hasn't happened yet";
}

/** What a league that hasn't played week 1 gets in place of the tab. */
function BeforeDraft(props: BeforeDraftProps): JSX.Element {
  const { state } = props;
  const drafting = state.kind === "drafting";
  // A read kept for weeks before the draft: the draft may have happened since.
  const old = state.kind === "pre-draft" && oldReadText(state.readAt ?? null, Date.now()) !== "";
  const follow =
    state.draftId === null ? null : `/app/?${new URLSearchParams({ draft: state.draftId })}`;
  const practice = practiceHref(props);
  const startsAt = useDraftDate(props);
  const heading = drafting ? "Your draft is on now" : draftHeading(startsAt, old, Date.now());
  const sentence = `${
    drafting
      ? "This page starts with week 1. OnTheClock can help with the draft while it runs."
      : "This page starts with week 1. Until then OnTheClock helps you draft."
  }${props.platform === "espn" ? " Open the draft room on your computer with the extension on." : ""}`;
  const followLink =
    props.platform === "espn" || follow === null
      ? null
      : { label: "Follow this league's draft", href: follow };
  const practiceAction = { label: "Practice in this league", href: practice };
  // One amber button: practice before the draft; the live draft while it is on.
  const action = drafting ? followLink : practiceAction;
  return (
    <Empty
      heading={heading}
      headingId="otl-draft-title"
      {...(action === null ? {} : { action })}
      {...(!drafting && followLink !== null ? { link: followLink } : {})}
    >
      {sentence}
    </Empty>
  );
}

export function DraftGate(props: TabProps & { readonly children: () => JSX.Element }): JSX.Element {
  const { children, ...shared } = props;
  const known = useLeagueState(shared);
  // A league this browser chose is read beside its state (#1008), not after it.
  // So is a Sleeper league this browser has seen in season: it never goes back (#1073).
  const beside =
    shared.platform === "espn"
      ? chosenEspnLeague(shared.storage) !== null
      : isRememberedDrafted(shared.storage, loadChoice(shared.storage)?.leagueId ?? null);
  if (known === null) return beside ? children() : <Loading>Reading the league…</Loading>;
  const { state } = known;
  if (state === null || state.kind === "drafted") return children();
  if (state.kind === "over") return <Ended {...shared} espnId={known.espnId ?? null} />;
  const leagueId =
    shared.platform === "sleeper" ? (loadChoice(shared.storage)?.leagueId ?? null) : null;
  return (
    <BeforeDraft
      state={state}
      platform={shared.platform}
      leagueId={leagueId}
      espnId={known.espnId ?? null}
      username={chosenUsername(shared.storage)}
      serverUrl={shared.serverUrl}
      fetch={shared.fetch}
      token={shared.token}
    />
  );
}
