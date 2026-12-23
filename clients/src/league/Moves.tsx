/** The Trades and pickups, Season recap and Managers tabs: all read the graded moves of
 * the league chosen on the Waivers tab (Sleeper) or the ESPN league the extension sent. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { GetExtension } from "../ui/GetExtension";
import { DraftVsReality } from "./DraftVsReality";
import {
  EXPIRED_VISIT,
  espnLeagueWasKnown,
  loadChoice,
  loadEspnLeagues,
  rememberEspnLeagues,
  type Platform,
} from "./load";
import { PROFILES_CSS } from "./profiles.styles";
import { RECAP_CSS } from "./recap.styles";
import { Transactions } from "./Transactions";
import { TRADES_CSS } from "./trades.styles";
import type { LeagueTab, TabProps } from "./types";
import { ESPN_CHOICE_KEY, type PanelProps } from "./Waivers";
import { Loading } from "./Loading";

/** The league the tabs read: the one chosen on the Waivers tab (Sleeper) or the ESPN
 * league the extension last sent. `undefined` while ESPN leagues load; `null`: none. */
export function useChosenLeague(props: TabProps): string | null | undefined {
  const { serverUrl, storage, fetch, token, platform } = props;
  const [espnId, setEspnId] = useState<string | null | undefined>(undefined);
  useEffect(() => {
    if (platform !== "espn") return undefined;
    let live = true;
    void loadEspnLeagues(fetch, serverUrl, token).then((result) => {
      if (!live) return;
      rememberEspnLeagues(storage, result, token);
      const known = result.kind === "ok" ? result.leagues : [];
      const kept = storage.getItem(ESPN_CHOICE_KEY);
      setEspnId((known.find((k) => k.leagueId === kept) ?? known[0])?.leagueId ?? null);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, storage]);
  return platform === "sleeper" ? (loadChoice(storage)?.leagueId ?? null) : espnId;
}

/** What a tab shows while there is no league to read yet. */
export function NoLeague(props: {
  readonly leagueId: null | undefined;
  readonly platform: Platform;
  readonly storage?: { getItem(key: string): string | null };
  readonly token?: string;
}): JSX.Element {
  if (props.leagueId === undefined) {
    return <Loading>Looking for your ESPN leagues…</Loading>;
  }
  return (
    <p class="ots-status">
      {props.platform === "sleeper" ? (
        "Choose your league above."
      ) : props.storage !== undefined &&
        props.token !== undefined &&
        espnLeagueWasKnown(props.storage, props.token) ? (
        EXPIRED_VISIT
      ) : (
        <>
          No ESPN league yet: open your league on ESPN with the extension.
          <GetExtension />
        </>
      )}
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
  if (leagueId === undefined || leagueId === null) {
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
