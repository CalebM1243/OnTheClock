/** The Trades and pickups, Season recap and Managers tabs: all read the graded moves of
 * the league chosen on the Waivers tab (Sleeper) or the ESPN league the extension sent. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { DraftVsReality } from "./DraftVsReality";
import {
  EXPIRED_VISIT,
  espnLeagueWasKnown,
  loadChoice,
  loadEspnLeagues,
  rememberEspnLeagues,
  type LoadedLeagues,
  type Platform,
} from "./load";
import { NeedsKey } from "./NeedsKey";
import { PROFILES_CSS } from "./profiles.styles";
import { RECAP_CSS } from "./recap.styles";
import { Transactions } from "./Transactions";
import { TRADES_CSS } from "./trades.styles";
import type { LeagueTab, TabProps } from "./types";
import { ESPN_CHOICE_KEY, type PanelProps } from "./Waivers";
import { Loading } from "./Loading";

/** What reading the ESPN leagues came to when it didn't give a list: the server wants a
 * sign-in (`needs-key`), or it couldn't say (`problem`, `stale`). Never "no league yet". */
export type LeaguesFailed = Exclude<LoadedLeagues, { kind: "ok" }>;

/** A league id; `null`: none; `undefined`: still looking; or why the leagues can't be read. */
export type ChosenLeague = string | null | undefined | LeaguesFailed;

/** The ESPN league to show from what the server answered: the one picked last, else the
 * first sent; `null` only when the server really has none. */
export function chosenEspnLeague(
  storage: { getItem(key: string): string | null },
  result: LoadedLeagues,
): string | null | LeaguesFailed {
  if (result.kind !== "ok") return result;
  const kept = storage.getItem(ESPN_CHOICE_KEY);
  return (result.leagues.find((k) => k.leagueId === kept) ?? result.leagues[0])?.leagueId ?? null;
}

/** The league the tabs read: the one chosen on the Waivers tab (Sleeper) or the ESPN
 * league the extension last sent. `undefined` while ESPN leagues load; `null`: none. */
export function useChosenLeague(props: TabProps): ChosenLeague {
  const { serverUrl, storage, fetch, token, platform } = props;
  const [espnId, setEspnId] = useState<ChosenLeague>(undefined);
  useEffect(() => {
    if (platform !== "espn") return undefined;
    let live = true;
    void loadEspnLeagues(fetch, serverUrl, token).then((result) => {
      if (!live) return;
      rememberEspnLeagues(storage, result, token);
      setEspnId(chosenEspnLeague(storage, result));
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, storage]);
  return platform === "sleeper" ? (loadChoice(storage)?.leagueId ?? null) : espnId;
}

/** The sign-in form when the server wants one, else why the leagues couldn't be read. */
export function LeaguesNotRead(props: { readonly failed: LeaguesFailed }): JSX.Element {
  const { failed } = props;
  if (failed.kind === "needs-key") return <NeedsKey wrongKey={failed.wrongKey} />;
  return (
    <p class="otd-problem" role="alert">
      {failed.message}
    </p>
  );
}

/** What a tab shows while there is no league to read yet. */
export function NoLeague(props: {
  readonly leagueId: null | undefined | LeaguesFailed;
  readonly platform: Platform;
  readonly storage?: { getItem(key: string): string | null };
  readonly token?: string;
}): JSX.Element {
  if (props.leagueId === undefined) {
    return <Loading>Looking for your ESPN leagues…</Loading>;
  }
  if (props.leagueId !== null) return <LeaguesNotRead failed={props.leagueId} />;
  return (
    <p class="ots-status">
      {props.platform === "sleeper"
        ? "Choose your league above."
        : props.storage !== undefined &&
            props.token !== undefined &&
            espnLeagueWasKnown(props.storage, props.token)
          ? EXPIRED_VISIT
          : "No ESPN league yet: open your league on ESPN with the extension."}
    </p>
  );
}

/** The graded trades and pickups of the league chosen on the Waivers tab (Sleeper) or
 * the ESPN league the extension last sent. */
export function MovesPanel(
  props: PanelProps & {
    readonly platform: Platform;
    readonly as: "moves" | "managers" | "recap" | "whatif" | "draft" | "regret" | "luck";
  },
): JSX.Element {
  const { serverUrl, fetch, token, platform } = props;
  const leagueId = useChosenLeague(props);
  if (typeof leagueId !== "string") {
    return (
      <NoLeague
        leagueId={leagueId}
        platform={platform}
        storage={props.storage}
        token={props.token}
      />
    );
  }
  const shared = { serverUrl, fetch, token, platform, leagueId, onKey: props.onKey };
  if (props.as === "draft") return <DraftVsReality {...shared} />;
  return <Transactions {...shared} as={props.as} />;
}

export const movesTab: LeagueTab = {
  id: "moves",
  label: "Trades and pickups",
  panel: (props) => <MovesPanel {...props} as="moves" />,
  css: TRADES_CSS,
};

export const recapTab: LeagueTab = {
  id: "recap",
  label: "Season recap",
  panel: (props) => <MovesPanel {...props} as="recap" />,
  css: RECAP_CSS,
};

export const managersTab: LeagueTab = {
  id: "managers",
  label: "Managers",
  panel: (props) => <MovesPanel {...props} as="managers" />,
  css: PROFILES_CSS,
};
