/** The page's two asks: the chart, and the trade check's answer for uneven sides. */
import { useEffect, useState } from "preact/hooks";

import type { ChartPlayer, TradeCheckOut } from "../core/api.gen";
import type { KeepersFetch } from "../keepers/load";
import type { LeagueChoice } from "../league/choice";
import type { LeagueSetup } from "../site/league-setup";
import { loadOwners } from "../site/owners";
import { checkTrade, requestBody } from "../tradecheck/load";
import { chartPath, loadChart, type ChartLoaded } from "./load";

interface From {
  readonly serverUrl: string;
  readonly fetch: KeepersFetch;
}

/** The chart for the league as set; `null` while it is on its way. */
export function useChart(
  from: From,
  token: string,
  setup: LeagueSetup,
  choice: LeagueChoice | null,
  attempt: number,
): ChartLoaded | null {
  const { fetch, serverUrl } = from;
  const path = chartPath(setup, choice);
  const asked = `${attempt}|${token}|${path}`;
  const [got, setGot] = useState<{ asked: string; loaded: ChartLoaded }>();
  useEffect(() => {
    let live = true;
    void loadChart(fetch, serverUrl, token, path).then((loaded) => {
      if (live) setGot({ asked, loaded });
    });
    return () => {
      live = false;
    };
  }, [asked, fetch, serverUrl]);
  return got?.asked === asked ? got.loaded : null;
}

/** The chart's players with your own marked for an ESPN league, whose chart the server
 * can't mark. A league it can't read, or one read over a day ago, marks nobody. */
export function useMarked(
  from: From,
  token: string,
  setup: LeagueSetup,
  players: readonly ChartPlayer[],
): readonly ChartPlayer[] {
  const { fetch, serverUrl } = from;
  const leagueId = setup.source.kind === "espn" ? setup.source.id : "";
  const ids = leagueId === "" ? "" : players.map((p) => p.playerId).join(",");
  const asked = ids === "" ? "" : `${token}|${leagueId}|${ids}`;
  const [got, setGot] = useState<{ asked: string; yours: ReadonlySet<string> }>();
  useEffect(() => {
    if (asked === "") return undefined;
    let live = true;
    const of = { fetch, serverUrl, token, platform: "espn", leagueId } as const;
    void loadOwners(of, ids.split(",")).then((owners) => {
      const yours = [...owners].filter(([, owner]) => owner.status === "yours");
      if (live) setGot({ asked, yours: new Set(yours.map(([id]) => id)) });
    });
    return () => {
      live = false;
    };
  }, [asked, fetch, serverUrl]);
  if (got?.asked !== asked) return players;
  return players.map((p) => (got.yours.has(p.playerId) ? { ...p, mine: true } : p));
}

/** The trade check's answer for these sides, asked only when `wanted`; `null` until then. */
export function useCheck(
  from: From,
  token: string,
  setup: LeagueSetup,
  give: readonly string[],
  get: readonly string[],
  wanted: boolean,
): TradeCheckOut | null {
  const { fetch, serverUrl } = from;
  const body = requestBody(setup, give, get, []);
  const asked = wanted ? JSON.stringify(body) : "";
  const [got, setGot] = useState<{ asked: string; answer: TradeCheckOut }>();
  useEffect(() => {
    if (asked === "") return undefined;
    let live = true;
    void checkTrade(fetch, serverUrl, token, body).then((loaded) => {
      if (live && loaded.kind === "ok") setGot({ asked, answer: loaded.value });
    });
    return () => {
      live = false;
    };
  }, [asked, token, fetch, serverUrl]);
  return got?.asked === asked ? got.answer : null;
}
