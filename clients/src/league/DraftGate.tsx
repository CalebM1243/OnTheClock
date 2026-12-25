/**
 * The first four tabs for a league that is not in its season: before its draft a card leads
 * to the draft; after the season the first is "Off-season" and the others lead to it. A league in season, or one whose
 * state can't be read, gets the tab as before.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { DraftSoon } from "./DraftSoon";
import {
  espnState,
  loadSleeperState,
  STATE_TIMEOUT_MS,
  type ComingDraft,
  type LeagueState,
} from "./draft-state";
import { ESPN_CHOICE_KEY, loadChoice, loadEspnLeagues, type LeagueFetch } from "./load";
import { chosenEspnLeague } from "./espn-choice";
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
          done({
            league,
            state: read?.state ?? null,
            name: read?.name ?? null,
            coming: read?.coming,
          }),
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

/** What stands in a tab's place once the season is over: the off-season page on the first
 * tab, a short word on the others. */
function offPage(shared: TabProps, tab: string, known: Known | null): OffSeasonPage {
  if (tab !== "week") {
    return (message) => <ClosedTab {...shared} message={message} tab={tab} />;
  }
  const { storage, platform } = shared;
  const leagueId =
    platform === "espn"
      ? (known?.espnId ?? chosenEspnLeague(storage))
      : (loadChoice(storage)?.leagueId ?? null);
  return (message) => <OffSeasonLater {...shared} message={message} leagueId={leagueId} />;
}

export function DraftGate(
  props: TabProps & { readonly tab: string; readonly children: () => JSX.Element },
): JSX.Element {
  const { children, tab: id, ...shared } = props;
  const known = useLeagueState(shared);
  // A league this browser chose is read beside its state (#1008), not after it.
  const beside = shared.platform === "espn" && chosenEspnLeague(shared.storage) !== null;
  const page = offPage(shared, id, known);
  const tab = (): JSX.Element => (
    <OffSeasonContext.Provider value={page}>{children()}</OffSeasonContext.Provider>
  );
  if (known === null) return beside ? tab() : <Loading>Reading the league…</Loading>;
  const { state } = known;
  if (state !== null && state.kind === "drafted" && known.coming !== undefined && id === "week") {
    return (
      <>
        <DraftSoon draft={known.coming} now={shared.now()} />
        {tab()}
      </>
    );
  }
  if (state === null || state.kind === "drafted") return tab();
  if (state.kind === "over") return page(SEASON_OVER);
  const leagueId =
    shared.platform === "sleeper" ? (loadChoice(shared.storage)?.leagueId ?? null) : null;
  return (
    <BeforeDraftLater {...shared} state={state} leagueId={leagueId} espnId={known.espnId ?? null} />
  );
}
