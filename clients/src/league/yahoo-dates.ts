/**
 * When a Yahoo league drafts, for its card on "Your leagues" (issue #1617). Yahoo's list
 * says only that the draft is to come; the date is in the league's own settings, read once
 * a visit, one league after another, because Yahoo allows few reads. Until it is here, and
 * when it can't be read, the card says "Hasn't drafted yet".
 */
import { useEffect, useState } from "preact/hooks";

import type { AllLeaguesProps } from "./AllLeagues";
import { MAX_READ, type MyLeague } from "./all-leagues";
import { LOAD_TIMEOUT_MS, request } from "./load";

type Server = Pick<AllLeaguesProps, "serverUrl" | "fetch" | "token">;

/** Draft dates by server, person and league; `null`: no date set, or it couldn't be read. */
const kept = new Map<string, number | null>();

export function forgetYahooDates(): void {
  kept.clear();
}

async function readDate(at: Server, leagueId: string): Promise<number | null> {
  const path = `/api/v1/yahoo/leagues/${encodeURIComponent(leagueId)}/format`;
  const found = await request<{ kind: "ok"; at: number | null }>(
    at.fetch,
    at.serverUrl,
    at.token,
    path,
    async (answer) => {
      const body = answer.status === 200 ? await answer.json() : null;
      const start = (body as { draftStart?: unknown } | null)?.draftStart;
      return { kind: "ok", at: typeof start === "number" ? start : null };
    },
    LOAD_TIMEOUT_MS,
  );
  return found.kind === "ok" ? found.at : null;
}

/** The leagues, with the draft date of each Yahoo one that is known by now. */
export function useYahooDates(at: Server, leagues: readonly MyLeague[]): readonly MyLeague[] {
  const { serverUrl, fetch, token } = at;
  const [, draw] = useState(0);
  const id = (league: MyLeague): string => [serverUrl, token, league.leagueId].join(" ");
  const asked = leagues
    .filter((l) => l.platform === "yahoo" && l.undrafted && !l.over && l.draftAt === null)
    .slice(0, MAX_READ);
  useEffect(() => {
    let live = true;
    void (async () => {
      for (const league of asked) {
        if (kept.has(id(league))) continue;
        kept.set(id(league), await readDate({ serverUrl, fetch, token }, league.leagueId));
        if (!live) return;
        draw((n) => n + 1);
      }
    })();
    return () => {
      live = false;
    };
  }, [asked.map(id).join()]);
  return leagues.map((league) =>
    asked.includes(league) ? { ...league, draftAt: kept.get(id(league)) ?? null } : league,
  );
}
