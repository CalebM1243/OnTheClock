/** The recorded real league and the extension's reader run on it, for the tests of the
 * two (docs/REAL-LEAGUE-TEST.md). */
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { gunzipSync } from "node:zlib";
import {
  LeagueReader,
  RIVALRIES_SENT,
  SCOUTING_SENT,
  type SnapshotMessage,
} from "../src/extension/espn-league";
import type { ReadJson } from "../src/extension/espn-scouting";

const HERE = dirname(fileURLToPath(import.meta.url));
export const DIR = join(HERE, "..", "..", "backend", "tests", "fixtures", "espn", "league");

export interface Captured {
  readonly path: string;
  readonly filter: string | null;
  readonly status: number;
  readonly body: unknown;
}
interface Bundle {
  readonly season: number;
  readonly leagueId: string;
  readonly ownerSwid: string;
  readonly period: number;
  readonly requests: Captured[];
}

export const bundle = JSON.parse(
  gunzipSync(readFileSync(join(DIR, "espn-league-fixture.json.gz"))).toString("utf8"),
) as Bundle;
const BASE =
  "https://lm-api-reads.fantasy.espn.com/apis/v3/games/ffl/seasons/" +
  `${bundle.season}/segments/0/leagues/${bundle.leagueId}`;

/** The one view the capture lacks: the running week's transactions, read since #2049.
 * Stood in with no moves until the league is captured again. */
const RUNNING_WEEK: Captured = {
  path: `?view=mTransactions2&scoringPeriodId=${bundle.period}`,
  filter: null,
  status: 200,
  body: { transactions: [] },
};

/** A free agents filter without how many it asks for. */
function anyLimit(filter: string | null): string | null {
  return filter?.replace(/("filterStatus".*?"limit":)\d+/, "$1N") ?? null;
}

/** Run the reader on the captured league; what it sent and any URL the capture lacks. */
export async function readLeague(
  requests: readonly Captured[] = [...bundle.requests, RUNNING_WEEK],
  /** The body as the reader gets it; a test with frozen answers may hand them as they are. */
  given: (body: unknown) => unknown = structuredClone,
): Promise<{
  sent: SnapshotMessage[];
  practice: SnapshotMessage[];
  missing: string[];
}> {
  /** The waivers and history snapshots; the practice one is kept apart. */
  const sent: SnapshotMessage[] = [];
  const practice: SnapshotMessage[] = [];
  const missing: string[] = [];
  const reader = new LeagueReader({
    href: () =>
      `https://fantasy.espn.com/football/league?leagueId=${bundle.leagueId}&seasonId=${bundle.season}`,
    cookies: () => `espn_s2=not-a-real-cookie; SWID=${bundle.ownerSwid}`,
    fetch: (url, init) => {
      const filter = init.headers["X-Fantasy-Filter"] ?? null;
      const path = url.startsWith(BASE) ? url.slice(BASE.length) : url;
      // The capture was made asking for 100 free agents: it answers a longer ask too.
      const hit = requests.find((r) => r.path === path && anyLimit(r.filter) === anyLimit(filter));
      if (hit === undefined) missing.push(`${path}${filter === null ? "" : " (with a filter)"}`);
      return Promise.resolve({
        ok: hit !== undefined && hit.status === 200,
        status: hit?.status ?? 404,
        json: () => Promise.resolve(given(hit?.body ?? null)),
      });
    },
    send: (message) => {
      (message.route === "practice" ? practice : sent).push(message);
      return Promise.resolve(
        message.route === "transactions"
          ? "history: sent this league to Handcuff"
          : message.route === "rivalries"
            ? RIVALRIES_SENT
            : message.route === "scouting"
              ? SCOUTING_SENT
              : "waivers: sent this league to Handcuff",
      );
    },
    setTimeout: () => 0,
    clearTimeout: () => undefined,
    setInterval: () => 0,
    now: () => 0,
    today: () => new Date("2026-12-16T00:00:00Z"),
    history: true,
  });
  await reader.check();
  return { sent, practice, missing };
}

/** The captured ESPN answers, as the reads `readShare` makes. */
export const readFrom =
  (
    requests: readonly Captured[] = bundle.requests,
    given: (body: unknown) => unknown = structuredClone,
  ): ReadJson =>
  (url, headers) => {
    const filter = headers["X-Fantasy-Filter"] ?? null;
    const path = url.startsWith(BASE) ? url.slice(BASE.length) : url;
    const hit = requests.find((r) => r.path === path && r.filter === filter);
    return Promise.resolve(hit?.status === 200 ? given(hit.body) : null);
  };
