/** The Playoff odds tab: weekly playoff and title chances of the Sleeper league chosen
 * on the Waivers tab, or of the ESPN league the extension last sent. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import {
  EXPIRED_VISIT,
  espnLeagueWasKnown,
  loadChoice,
  loadEspnLeagues,
  rememberEspnLeagues,
  type Platform,
} from "./load";
import { GetExtension } from "../ui/GetExtension";
import { ODDS_CSS } from "./odds.styles";
import { PlayoffOdds } from "./PlayoffOdds";
import type { LeagueTab, TabProps } from "./types";
import { ESPN_CHOICE_KEY } from "./Waivers";
import { Loading } from "./Loading";

function OddsPanel(props: TabProps): JSX.Element {
  const { serverUrl, storage, fetch, token, platform } = props;
  const espnId = useEspnLeagueId(props, platform);
  const choice = loadChoice(storage);
  const leagueId = platform === "sleeper" ? (choice?.leagueId ?? null) : espnId;
  if (leagueId === undefined) return <Loading>Looking for your ESPN leagues…</Loading>;
  if (leagueId === null) {
    return (
      <p class="ots-status">
        {platform === "sleeper" ? (
          "Choose your league above."
        ) : espnLeagueWasKnown(storage, token) ? (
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
  return (
    <PlayoffOdds
      serverUrl={serverUrl}
      fetch={fetch}
      token={token}
      platform={platform}
      leagueId={leagueId}
      username={platform === "sleeper" ? (choice?.username ?? "") : ""}
      storage={storage}
    />
  );
}

/** The ESPN league to show: the one picked last, else the first the extension sent;
 * `null` when there is none, `undefined` while looking (always `null` for Sleeper). */
function useEspnLeagueId(props: TabProps, platform: Platform): string | null | undefined {
  const { serverUrl, storage, fetch, token } = props;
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
  return platform === "espn" ? espnId : null;
}

export const oddsTab: LeagueTab = {
  needsOpponents: true,
  id: "odds",
  label: "Playoff odds",
  panel: (props) => <OddsPanel {...props} />,
  css: ODDS_CSS,
};
