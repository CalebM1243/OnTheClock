/** One quiet line on This week (#2875): what happened to your players since the last visit,
 * with the way to Player news. Nothing when there is nothing, or when it can't be read. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { NewsOut } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import { loadNews } from "../today/load";
import { standing } from "../today/mine";
import { sinceLastVisit } from "../today/seen";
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
  useEffect(() => {
    let live = true;
    setFound(null);
    void newRows(props).then(
      (got) => live && setFound(got),
      () => undefined,
    );
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, username]);
  const count = found === null ? 0 : countYours(found.rows, found.yours, props.inJobs);
  if (count === 0) return null;
  return (
    <p class="otl-note">
      <a href="/app/today/?only=mine">
        {count === 1 ? "1 change for your players" : `${count} changes for your players`}
      </a>
    </p>
  );
}
