/**
 * Lineup, Waivers and Trades for a league that is not in its season: before its draft a
 * card leads to the draft; after the season it says so. A league in season, or one whose
 * state can't be read, gets the tab as before.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { Empty } from "../site/Empty";
import { espnKindKey, rememberKind } from "../site/league-kind";
import { espnState, loadSleeperState, STATE_TIMEOUT_MS, type LeagueState } from "./draft-state";
import { ESPN_CHOICE_KEY, loadChoice, loadEspnLeagues, type LeagueFetch } from "./load";
import { chosenEspnLeague } from "./espn-choice";
import { Loading } from "./Loading";
import { BeforeDraftLater } from "./BeforeDraftLater";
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
        void loadSleeperState(fetch, serverUrl, token, sleeperId).then((read) => {
          if (live && read?.leagueKind !== undefined)
            rememberKind(storage, sleeperId, read.leagueKind);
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
        const espnId = shown !== undefined && ESPN_ID.test(shown.leagueId) ? shown.leagueId : null;
        const kind = shown?.leagueKind;
        if (espnId !== null && (kind === "keeper" || kind === "redraft")) {
          rememberKind(storage, espnKindKey(espnId), kind);
        }
        done({ league, state: espnState(shown), name: null, espnId });
      });
    }
    return () => {
      live = false;
    };
  }, [key, token, fetch, serverUrl]);
  return known !== null && known.league === league ? known : null;
}

function SeasonOver(props: { readonly onOpen?: ((id: string) => void) | undefined }): JSX.Element {
  const { onOpen } = props;
  return (
    <Empty
      heading={SEASON_OVER}
      headingId="otl-draft-title"
      {...(onOpen === undefined
        ? {}
        : { action: { label: "See the season recap", onClick: () => onOpen("recap") } })}
    >
      This league's games are all played.
    </Empty>
  );
}

export function DraftGate(props: TabProps & { readonly children: () => JSX.Element }): JSX.Element {
  const { children, ...shared } = props;
  const known = useLeagueState(shared);
  // A league this browser chose is read beside its state (#1008), not after it.
  const beside = shared.platform === "espn" && chosenEspnLeague(shared.storage) !== null;
  if (known === null) return beside ? children() : <Loading>Reading the league…</Loading>;
  const { state } = known;
  if (state === null || state.kind === "drafted") return children();
  if (state.kind === "over") return <SeasonOver onOpen={shared.onOpenTab} />;
  const leagueId =
    shared.platform === "sleeper" ? (loadChoice(shared.storage)?.leagueId ?? null) : null;
  return (
    <BeforeDraftLater {...shared} state={state} leagueId={leagueId} espnId={known.espnId ?? null} />
  );
}
