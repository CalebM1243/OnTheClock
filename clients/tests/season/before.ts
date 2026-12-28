/** The ESPN league before week 1, at five moments of one summer (#2378): renewed in June
 * with no draft date, then a date, then a draft order, then drafted with no week yet, then
 * the first week.
 *
 * ESPN's answer here is made up, and what it says before the season is what our notes
 * expect, not a recorded answer (#244): above all `scoringPeriodId: 0`, so no weekly part.
 * Replace it with a real one next August. What is sent is made from it by the extension's
 * own reader, so the server gets what it would really get, or really nothing. */
import { resolve } from "node:path";

import { createServer as createVite } from "vite";

import { ESPN_LEAGUE_ID, ESPN_NAME as NAME, espnRoom } from "./espn.ts";
import { MINE, TEAMS } from "./league.ts";
import { SEASON } from "./nfl.ts";
import type { Sleeper } from "./sleeper.ts";

type Extension = typeof import("../../src/extension/espn-league.ts");
type Core = typeof import("../../src/core/espn-waivers.ts");

/** The extension's modules as its build reads them: Node alone can't load them. */
async function extension(): Promise<Extension & Core> {
  const vite = await createVite({
    root: resolve(import.meta.dirname, "../.."),
    configFile: false,
    logLevel: "error",
    optimizeDeps: { noDiscovery: true },
    server: { middlewareMode: true, ws: false },
  });
  const read = await vite.ssrLoadModule("/src/extension/espn-league.ts");
  const core = await vite.ssrLoadModule("/src/core/espn-waivers.ts");
  await vite.close();
  return { ...read, ...core } as Extension & Core;
}

let loaded: ReturnType<typeof extension> | undefined;

export type Stage = "renewed" | "dated" | "ordered" | "drafted";

const DRAFT_DATE = Date.parse("2027-08-28T19:00:00-05:00");
const ACCOUNT = "{11111111-2222-3333-4444-555555555555}";

/** ESPN's answer for the league page's views at `stage`. */
function answer(sleeper: Sleeper, stage: Stage) {
  const { name, slots, scoring, teams } = espnRoom(sleeper);
  const order = Array.from({ length: TEAMS }, (_, i) => i + 1);
  return {
    id: Number(ESPN_LEAGUE_ID),
    seasonId: SEASON,
    scoringPeriodId: 0,
    status: { firstScoringPeriod: 1, finalScoringPeriod: 17, currentMatchupPeriod: 0 },
    draftDetail: { drafted: stage === "drafted", inProgress: false },
    settings: {
      name,
      size: TEAMS,
      draftSettings: {
        type: "SNAKE",
        ...(stage === "renewed" ? {} : { date: DRAFT_DATE }),
        ...(stage === "ordered" || stage === "drafted" ? { pickOrder: order } : {}),
      },
      rosterSettings: { lineupSlotCounts: slots },
      scoringSettings: { scoringType: "H2H_POINTS", scoringItems: scoring },
    },
    teams: teams.map((team, i) => ({
      id: i + 1,
      name: team,
      owners: i === MINE ? [ACCOUNT] : [],
    })),
  };
}

/** What the extension sends on opening the league's page at `stage`: each route with its
 * body. The reader decides; a part it wouldn't send isn't here. */
export async function extensionRead(
  sleeper: Sleeper,
  stage: Stage,
): Promise<[route: string, body: object][]> {
  const league = answer(sleeper, stage);
  const sent: [string, object][] = [];
  loaded ??= extension();
  const { LeagueReader, PRACTICE_SENT, READS, WAIVERS_SENT } = await loaded;
  const reader = new LeagueReader({
    href: () => "",
    cookies: () => `SWID=${ACCOUNT}`,
    fetch: (url) => {
      const body = url.startsWith(`${READS}/`) && url.includes("view=mSettings") ? league : {};
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(body) });
    },
    send: (message) => {
      const route = message.route ?? "waivers";
      sent.push([route, message.snapshot]);
      return Promise.resolve(route === "practice" ? PRACTICE_SENT : WAIVERS_SENT);
    },
    setTimeout: () => 0,
    clearTimeout: () => undefined,
    setInterval: () => 0,
    now: () => Date.now(),
  });
  const report = await reader.readNow({ leagueId: ESPN_LEAGUE_ID, season: SEASON });
  if (!sent.some(([route]) => route === "practice"))
    throw new Error(`the extension sent no draft part: ${report.text}`);
  return sent;
}

/** The pages opened before week 1, by their addresses. */
export const EARLY_PAGES: readonly (readonly [label: string, path: string])[] = [
  ["Draft", "/app/"],
  ["Prep board", "/app/board/"],
  ["Practice", "/app/practice/"],
  ["Scouting", "/app/scouting/"],
  ["League", "/app/league/"],
  ["This week", `/app/league/#lineup/espn/${ESPN_LEAGUE_ID}`],
  ["Waivers", `/app/league/#waivers/espn/${ESPN_LEAGUE_ID}`],
  ["Trades", `/app/league/#trades/espn/${ESPN_LEAGUE_ID}`],
  ["Your leagues", "/app/league/#leagues"],
  ["Your players", "/app/league/#your-players"],
];

/** Pages that must say which league they are about. */
const NAMED = new Set(["Draft", "League", "This week", "Waivers", "Trades", "Your leagues"]);

/** Filed, not fixed (#2435): after the draft and before ESPN has a week, these pages call
 * the league too old, and Your leagues drops it. A line that stops being true fails the run. */
const TOO_OLD = new Set(["This week", "Waivers", "Trades", "League"]);

function filed(stage: Stage, page: string, text: string): boolean | undefined {
  if (stage !== "drafted") return undefined;
  // With a Sleeper league too, League and Trades open on Your leagues, without the ESPN one.
  const dropped =
    (page === "League" || page === "Trades") && /Your leagues[\s\S]*Add a league/.test(text);
  if (TOO_OLD.has(page)) return dropped || /too old to use/.test(text);
  return page === "Your leagues" ? !text.includes(NAME) : undefined;
}

export interface EarlyPage {
  readonly where: string;
  readonly stage: Stage;
  readonly page: string;
  readonly text: string;
  readonly errorCards: number;
}

/** What is wrong with a page before week 1, beyond what is wrong on any page. */
export function earlyFaults({ where, stage, page, text, errorCards }: EarlyPage): string[] {
  const out: string[] = [];
  if (errorCards > 0) out.push(`${where}: an error card for a state that is normal`);
  if (/get the extension/i.test(text))
    out.push(`${where}: offers the extension for a league it knows`);
  const still = filed(stage, page, text);
  if (still === false) out.push(`${where}: #2435 looks fixed here: remove it from before.ts`);
  if (still !== true && NAMED.has(page) && !text.includes(NAME))
    out.push(`${where}: the league's name is not on the page: ${text.slice(0, 200)}`);
  return out;
}
