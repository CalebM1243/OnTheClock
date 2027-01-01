/** One quiet line on This week (#2875): what happened to your players since the last visit,
 * with the way to Player news. Nothing when there is nothing, or when it can't be read. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { NewsOut } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import { grouped, loadHeadlines } from "../today/headlines";
import { DAYS, loadNews } from "../today/load";
import { standing } from "../today/mine";
import { headlinesSince, sinceLastVisit } from "../today/seen";
import { ownersOf } from "../teams/owners";
import type { LeagueFetch, Platform } from "./load";
import { loadTradeLeague } from "./trade-load";

export interface NewsLineProps {
  readonly fetch: LeagueFetch;
  readonly serverUrl: string;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly username: string | null;
  readonly storage: TextStore;
  /** Players a job above already names: their injury news is said there. */
  readonly inJobs: ReadonlySet<string>;
  /** Who starts for you, by the site's own numbers: only their headlines count. */
  readonly starters: readonly string[];
  readonly now: () => number;
}

/** How many of the new facts are about your players and not already on the page. */
export function countYours(
  rows: readonly NewsOut[],
  yours: (row: NewsOut) => boolean,
  inJobs: ReadonlySet<string>,
): number {
  return rows
    .filter(yours)
    .reduce(
      (sum, row) =>
        sum + row.facts.filter((f) => f.kind !== "injury" || !inJobs.has(row.name)).length,
      0,
    );
}

/** New headlines about your starters, counted as Player news shows them: one for each man
 * and day. None when they can't be read. */
async function newHeadlines(props: NewsLineProps): Promise<number> {
  const { fetch, serverUrl, token, platform, leagueId, storage, starters } = props;
  if (starters.length === 0 || platform === "yahoo") return 0;
  const ask = { players: starters, platform, days: DAYS };
  const got = await loadHeadlines(fetch, serverUrl, token, ask);
  if (got === null || got === "off") return 0;
  const ours = new Set(starters);
  const rank = (p: { playerId: string; espnId: number | null }) => ({
    rank: ours.has(platform === "espn" ? String(p.espnId) : p.playerId) ? 0 : 1,
  });
  return grouped(headlinesSince(storage, `${platform}.${leagueId}`, got, props.now()), rank).length;
}

async function newRows(props: NewsLineProps) {
  const { fetch, serverUrl, token, platform, leagueId, username, storage } = props;
  const got = await loadNews(fetch, serverUrl, token);
  if (got.kind !== "ok") return null;
  const league = `${platform}.${leagueId}`;
  const rows = sinceLastVisit(storage, league, got.news.rows, props.now());
  if (rows.length === 0) return null;
  const rosters = await loadTradeLeague(fetch, serverUrl, token, platform, leagueId, username);
  if (rosters.kind !== "ok") return null;
  const followed = {
    leagues: [{ name: "", owners: ownersOf(rosters.league, platform) }],
    listed: new Set<string>(),
  };
  return { rows, yours: (row: NewsOut) => standing(row, followed).rank === 0 };
}

export function NewsLine(props: NewsLineProps): JSX.Element | null {
  const { fetch, serverUrl, token, platform, leagueId, username } = props;
  const [found, setFound] = useState<Awaited<ReturnType<typeof newRows>>>(null);
  const [stories, setStories] = useState(0);
  useEffect(() => {
    let live = true;
    setFound(null);
    setStories(0);
    // The line comes once, with its number, and not twice.
    void Promise.all([newRows(props).catch(() => null), newHeadlines(props).catch(() => 0)]).then(
      ([rows, headlines]) => {
        if (!live) return;
        setFound(rows);
        setStories(headlines);
      },
    );
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, username]);
  const changes = found === null ? 0 : countYours(found.rows, found.yours, props.inJobs);
  const count = changes + stories;
  if (count === 0) return null;
  return (
    <p class="otl-note">
      <a href="/app/today/?only=mine">
        {count === 1 ? "1 change for your players" : `${count} changes for your players`}
      </a>
    </p>
  );
}
