/**
 * The person's own players with the age each will be next season: their roster in the league
 * chosen on the League page, or, before its draft, the players on their list.
 */
import { useEffect, useState } from "preact/hooks";

import type { YourPlayer } from "../core/api.gen";
import { bareId } from "../core/player-id";
import { fetchTags } from "../core/tags";
import type { TextStore } from "../dashboard/remembered";
import { loadChoice, type LeagueFetch } from "../league/load";
import { loadTradeLeague } from "../league/trade-load";
import { loadSetupWithLeague } from "../site/league-link";
import { loadYourAges } from "./load";

export interface Yours {
  readonly from: "roster" | "list";
  readonly players: readonly YourPlayer[];
}

interface Ids {
  readonly from: Yours["from"];
  readonly platform: "sleeper" | "espn";
  readonly ids: readonly string[];
}

async function rosterIds(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  storage: TextStore,
): Promise<Ids | null> {
  const { source } = loadSetupWithLeague(storage);
  if (source.kind !== "sleeper" && source.kind !== "espn") return null;
  const choice = loadChoice(storage);
  const username = choice?.leagueId === source.id ? choice.username : null;
  const read = await loadTradeLeague(fetchFn, baseUrl, token, source.kind, source.id, username);
  const ids = read.kind === "ok" ? (read.league.teams.find((t) => t.mine)?.players ?? []) : [];
  return ids.length === 0
    ? null
    : { from: "roster", platform: source.kind, ids: ids.map((p) => p.playerId) };
}

async function listIds(fetchFn: LeagueFetch, baseUrl: string, token: string): Promise<Ids | null> {
  const tags = await fetchTags(fetchFn, baseUrl, token);
  const ids = (tags ?? [])
    .filter((t) => t.tag !== null && t.tag !== "avoid")
    .map((t) => bareId(t.playerId));
  return ids.length === 0 ? null : { from: "list", platform: "sleeper", ids };
}

/** `null` while there is nobody to mark: the charts stand without. */
export function useYours(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  storage: TextStore,
): Yours | null {
  const [yours, setYours] = useState<Yours | null>(null);
  useEffect(() => {
    let live = true;
    const read = async (): Promise<void> => {
      const asked =
        (await rosterIds(fetchFn, baseUrl, token, storage)) ??
        (await listIds(fetchFn, baseUrl, token));
      if (asked === null || !live) return;
      const got = await loadYourAges(fetchFn, baseUrl, token, asked.platform, asked.ids);
      if (live && got.kind === "ok" && got.answer.players.length > 0) {
        setYours({ from: asked.from, players: got.answer.players });
      }
    };
    void read();
    return () => {
      live = false;
    };
  }, [token]);
  return yours;
}
