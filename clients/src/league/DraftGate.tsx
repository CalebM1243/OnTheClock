/**
 * Lineup, Waivers and Trades for a league that is not in its season: before its draft a
 * card leads to the draft; after the season it says so. A league in season, or one whose
 * state can't be read, gets the tab as before.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { espnState, loadSleeperState, STATE_TIMEOUT_MS, type LeagueState } from "./draft-state";
import {
  ESPN_CHOICE_KEY,
  loadChoice,
  loadEspnLeagues,
  oldReadText,
  type LeagueFetch,
} from "./load";
import { chosenEspnLeague } from "./espn-choice";
import { goToLeague, NewSeason } from "./NewSeason";
import { checkRenewal, type Renewal } from "./renewal";
import type { TabProps } from "./types";

/** The tabs this stands in front of. */
export const DRAFT_GATED = new Set(["week", "lineup", "waivers", "trade"]);

export const SEASON_OVER = "This season is over";

interface Known {
  readonly league: string;
  readonly state: LeagueState | null;
  readonly name: string | null;
  /** The ESPN league the card is about (digits), when it is one. */
  readonly espnId?: string | null;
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
        void loadSleeperState(fetch, serverUrl, token, sleeperId).then((read) =>
          done({ league, state: read?.state ?? null, name: read?.name ?? null }),
        );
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

/** This year's league, when the Sleeper one shown is over. */
function useRenewal(props: TabProps, name: string | null): Renewal | null {
  const { fetch, serverUrl, token, storage, platform } = props;
  const choice = platform === "sleeper" ? loadChoice(storage) : null;
  const [found, setFound] = useState<Renewal | null>(null);
  useEffect(() => {
    if (choice === null) return undefined;
    let live = true;
    void checkRenewal({
      fetch,
      serverUrl,
      token,
      username: choice.username,
      old: { leagueId: choice.leagueId, name: name ?? choice.name ?? null, teams: null },
      over: true,
    }).then((got) => {
      if (live) setFound(got);
    });
    return () => {
      live = false;
    };
  }, [choice?.leagueId, choice?.username, name, token, fetch, serverUrl]);
  return found;
}

function SeasonOver(props: TabProps & { readonly name: string | null }): JSX.Element {
  const found = useRenewal(props, props.name);
  return (
    <section class="ots-card" aria-labelledby="otl-draft-title">
      <h2 id="otl-draft-title">{SEASON_OVER}</h2>
      <p>This league's games are all played.</p>
      {found === null ? null : (
        <NewSeason
          found={found}
          name={props.name}
          onGo={(league) =>
            goToLeague(props.storage, loadChoice(props.storage)?.username ?? "", league, () =>
              props.onLeagueChanged?.(),
            )
          }
        />
      )}
      {props.onOpenTab === undefined ? null : (
        <button type="button" class="ot-btn" onClick={() => props.onOpenTab?.("recap")}>
          See the season recap
        </button>
      )}
    </section>
  );
}

/** Where "Practice in this league" goes: Practice opens on the league (a Sleeper one as
 * `?league=`, an ESPN one as `?espn=`). */
function practiceHref(props: {
  readonly platform: TabProps["platform"];
  readonly leagueId: string | null;
  readonly espnId?: string | null;
}): string {
  const id = props.platform === "espn" ? props.espnId : props.leagueId;
  if (id === undefined || id === null) return "/app/practice/";
  return `/app/practice/?${new URLSearchParams({ [props.platform === "espn" ? "espn" : "league"]: id })}`;
}

/** What a league that hasn't played week 1 gets in place of the tab. */
function BeforeDraft(props: {
  readonly state: Extract<LeagueState, { kind: "pre-draft" | "drafting" }>;
  readonly platform: TabProps["platform"];
  readonly leagueId: string | null;
  readonly espnId?: string | null;
}): JSX.Element {
  const { state } = props;
  const drafting = state.kind === "drafting";
  // A read kept for weeks before the draft: the draft may have happened since.
  const old = state.kind === "pre-draft" && oldReadText(state.readAt ?? null, Date.now()) !== "";
  const follow =
    state.draftId === null ? null : `/app/?${new URLSearchParams({ draft: state.draftId })}`;
  const practice = practiceHref(props);
  return (
    <section class="ots-card" aria-labelledby="otl-draft-title">
      <h2 id="otl-draft-title">
        {drafting
          ? "Your draft is on now"
          : old
            ? "Your draft hadn't happened when ESPN was last read"
            : "Your draft hasn't happened yet"}
      </h2>
      <p>
        {drafting
          ? "This page starts with week 1. OnTheClock can help with the draft while it runs."
          : "This page starts with week 1. Until then OnTheClock helps you draft."}
      </p>
      {props.platform === "espn" ? (
        <p>Open the draft room on your computer with the extension on.</p>
      ) : null}
      <div class="otl-draft-links">
        {props.platform === "espn" || follow === null ? null : (
          <a class="ot-btn" href={follow}>
            Follow this league's draft
          </a>
        )}
        {drafting ? null : (
          <a class="ot-btn" href={practice}>
            Practice in this league
          </a>
        )}
      </div>
    </section>
  );
}

export function DraftGate(props: TabProps & { readonly children: () => JSX.Element }): JSX.Element {
  const { children, ...shared } = props;
  const known = useLeagueState(shared);
  // A league this browser chose is read beside its state (#1008), not after it.
  const beside = shared.platform === "espn" && chosenEspnLeague(shared.storage) !== null;
  if (known === null) return beside ? children() : <p class="ots-status">Reading the league…</p>;
  const { state } = known;
  if (state === null || state.kind === "drafted") return children();
  if (state.kind === "over") return <SeasonOver {...shared} name={known.name} />;
  const leagueId =
    shared.platform === "sleeper" ? (loadChoice(shared.storage)?.leagueId ?? null) : null;
  return (
    <BeforeDraft
      state={state}
      platform={shared.platform}
      leagueId={leagueId}
      espnId={known.espnId ?? null}
    />
  );
}
