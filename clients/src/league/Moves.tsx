/** The Trades and pickups, Season recap and Managers tabs: all read the graded moves of
 * the league chosen on the Waivers tab (Sleeper) or the ESPN league the extension sent. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { loadChoice, loadEspnLeagues, type Platform } from "./load";
import { PROFILES_CSS } from "./profiles.styles";
import { RECAP_CSS } from "./recap.styles";
import { Transactions } from "./Transactions";
import { TRADES_CSS } from "./trades.styles";
import type { LeagueTab } from "./types";
import { ESPN_CHOICE_KEY, type PanelProps } from "./Waivers";

/** The league the League page's season tabs show: the one chosen on the Waivers tab
 * (Sleeper) or the ESPN league the extension last sent. `undefined` while looking,
 * `null` when there is none. */
export function useLeagueId(
  props: PanelProps & { readonly platform: Platform },
): string | null | undefined {
  const { serverUrl, storage, fetch, token, platform } = props;
  const [espnId, setEspnId] = useState<string | null | undefined>(undefined);
  useEffect(() => {
    if (platform !== "espn") return undefined;
    let live = true;
    void loadEspnLeagues(fetch, serverUrl, token).then((result) => {
      if (!live) return;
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

/** What a season tab shows while its league is looked for or missing; `null` once found. */
export function noLeague(
  leagueId: string | null | undefined,
  platform: Platform,
): JSX.Element | null {
  if (leagueId === undefined) return <p class="ots-status">Looking for your ESPN leagues…</p>;
  if (leagueId === null) {
    return (
      <p class="ots-status">
        {platform === "sleeper"
          ? "Pick your Sleeper league on the Waivers tab first."
          : "No ESPN league yet: open your league on ESPN with the extension."}
      </p>
    );
  }
  return null;
}

/** The graded trades and pickups of the league chosen on the Waivers tab (Sleeper) or
 * the ESPN league the extension last sent. */
export function MovesPanel(
  props: PanelProps & {
    readonly platform: Platform;
    readonly as: "moves" | "managers" | "recap" | "whatif";
  },
): JSX.Element {
  const { serverUrl, fetch, token, platform } = props;
  const leagueId = useLeagueId(props);
  if (leagueId === undefined || leagueId === null) {
    return noLeague(leagueId, platform) as JSX.Element;
  }
  return (
    <Transactions
      serverUrl={serverUrl}
      fetch={fetch}
      token={token}
      platform={platform}
      leagueId={leagueId}
      onKey={props.onKey}
      as={props.as}
    />
  );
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
