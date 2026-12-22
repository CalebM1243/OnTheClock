/**
 * The extension's ESPN league reader on a REAL league (docs/REAL-LEAGUE-TEST.md).
 *
 * `backend/tests/fixtures/espn/league/espn-league-fixture.json.gz` is every ESPN answer the
 * extension and the League page read, captured from a real 12-team league in December
 * 2026 and sanitized in the page by `scripts/espn-league-capture.mjs` (no team or manager
 * names, no league id, no account ids). The reader runs against it exactly as it runs on
 * ESPN (same URLs, same filter headers); what it would send to the server is compared with
 * `snapshots/*.json`, which the backend's real-league test posts to the real endpoints.
 *
 * Changed what the extension sends? Rebuild the snapshots with `npm run fixture:espn-league`
 * and commit them, so the server is tested with what the extension really sends. Reading a
 * new ESPN view? Capture the league again with the script (the test names the missing URL).
 */
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { gunzipSync } from "node:zlib";
import { describe, expect, it } from "vitest";
import {
  LeagueReader,
  RIVALRIES_SENT,
  SCOUTING_SENT,
  type SnapshotMessage,
} from "../src/extension/espn-league";
import { webDigest } from "../src/core/espn";
import { readShare } from "../src/extension/espn-share";
import type { ReadJson } from "../src/extension/espn-scouting";

const HERE = dirname(fileURLToPath(import.meta.url));
const DIR = join(HERE, "..", "..", "backend", "tests", "fixtures", "espn", "league");
const UPDATE = process.env.UPDATE_ESPN_LEAGUE === "1";

interface Captured {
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

const bundle = JSON.parse(
  gunzipSync(readFileSync(join(DIR, "espn-league-fixture.json.gz"))).toString("utf8"),
) as Bundle;
const BASE =
  "https://lm-api-reads.fantasy.espn.com/apis/v3/games/ffl/seasons/" +
  `${bundle.season}/segments/0/leagues/${bundle.leagueId}`;

/** A free agents filter without how many it asks for. */
function anyLimit(filter: string | null): string | null {
  return filter?.replace(/("filterStatus".*?"limit":)\d+/, "$1N") ?? null;
}

/** Run the reader on the captured league; what it sent and any URL the capture lacks. */
async function readLeague(): Promise<{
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
      const hit = bundle.requests.find(
        (r) => r.path === path && anyLimit(r.filter) === anyLimit(filter),
      );
      if (hit === undefined) missing.push(`${path}${filter === null ? "" : " (with a filter)"}`);
      return Promise.resolve({
        ok: hit !== undefined && hit.status === 200,
        status: hit?.status ?? 404,
        json: () => Promise.resolve(structuredClone(hit?.body ?? null)),
      });
    },
    send: (message) => {
      (message.route === "practice" ? practice : sent).push(message);
      return Promise.resolve(
        message.route === "transactions"
          ? "history: sent this league to OnTheClock"
          : message.route === "rivalries"
            ? RIVALRIES_SENT
            : message.route === "scouting"
              ? SCOUTING_SENT
              : "waivers: sent this league to OnTheClock",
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
const capturedRead: ReadJson = (url, headers) => {
  const filter = headers["X-Fantasy-Filter"] ?? null;
  const path = url.startsWith(BASE) ? url.slice(BASE.length) : url;
  const hit = bundle.requests.find((r) => r.path === path && r.filter === filter);
  return Promise.resolve(hit?.status === 200 ? structuredClone(hit.body) : null);
};

function golden(name: string, value: unknown): void {
  const file = join(DIR, "snapshots", `${name}.json`);
  const text = `${JSON.stringify(value, null, 1)}\n`;
  if (UPDATE) {
    mkdirSync(dirname(file), { recursive: true });
    writeFileSync(file, text);
    return;
  }
  const kept = JSON.parse(readFileSync(file, "utf8")) as unknown;
  expect(
    value,
    `${name}.json is not what the extension sends now: run \`npm run fixture:espn-league\` in clients/ and commit the snapshots`,
  ).toEqual(kept);
}

describe("the extension on a real ESPN league", () => {
  it("sends the real league to practice drafts, with no account ids", async () => {
    const { practice } = await readLeague();
    expect(practice).toHaveLength(1);
    const snapshot = practice[0]?.snapshot as unknown as {
      teamId: number;
      league: { teams: unknown[]; settings: object };
    };
    expect(snapshot.teamId).toBeGreaterThan(0);
    expect(snapshot.league.teams).toHaveLength(12);
    expect(JSON.stringify(snapshot)).not.toContain(bundle.ownerSwid.replace(/[{}]/g, ""));
    expect(JSON.stringify(snapshot)).not.toMatch(/"owners"|"members"|"primaryOwner"/);
  });

  it("shares the finished draft with no names or account ids", async () => {
    const made = await readShare(
      { leagueId: bundle.leagueId, season: bundle.season },
      bundle.ownerSwid,
      capturedRead,
      webDigest,
    );
    if (!("snapshot" in made)) throw new Error(made.problem);
    expect(made.snapshot.seasons.map((s) => s.season)).toEqual([String(bundle.season)]);
    const text = JSON.stringify(made.snapshot);
    expect(text).not.toMatch(/[0-9A-F]{8}-[0-9A-F]{4}-/i);
    expect(text).not.toMatch(/Team \d/);
    golden("share", made.snapshot);
  });

  it("reads only views the capture has, and sends both the waivers read and the history", async () => {
    const { sent, missing } = await readLeague();
    expect(
      missing,
      "the extension asks ESPN for a view the real-league capture lacks: capture it again with scripts/espn-league-capture.mjs",
    ).toEqual([]);
    expect(sent.map((m) => m.route ?? "waivers")).toEqual([
      "waivers",
      "transactions",
      "rivalries",
      "scouting",
    ]);
  });

  it("sends the season's regular-season games for the Rivalries tab, without owner ids", async () => {
    const { sent } = await readLeague();
    const rivalries = sent.find((m) => m.route === "rivalries")?.snapshot as unknown as {
      teams: number[];
      myTeam: number | null;
      seasons: { season: number; games: { week: number }[] }[];
      leftOut: number;
    };
    expect(rivalries.teams).toHaveLength(12);
    expect(rivalries.myTeam).not.toBeNull();
    // A first-season league: no earlier season to read.
    expect(rivalries.seasons.map((s) => s.season)).toEqual([bundle.season]);
    const games = rivalries.seasons[0]?.games ?? [];
    expect(games).toHaveLength(14 * 6);
    expect(Math.max(...games.map((g) => g.week))).toBe(14);
    expect(rivalries.leftOut).toBe(0);
    expect(JSON.stringify(rivalries)).not.toMatch(/[0-9A-F]{8}-[0-9A-F]{4}-/i);
    golden("rivalries", rivalries);
  });

  it("sends the finished draft with team names and owner keys, and no account ids", async () => {
    const { sent } = await readLeague();
    const scouting = sent.find((m) => m.route === "scouting")?.snapshot as unknown as {
      season: number;
      teams: { id: number; name: string; ownerKey: string }[];
      seasons: {
        season: string;
        league: { draftDetail: { picks: unknown[] } };
        players: unknown[];
      }[];
    };
    expect(scouting.season).toBe(bundle.season);
    expect(scouting.teams).toHaveLength(12);
    expect(scouting.teams.map((t) => t.name)).toEqual(scouting.teams.map((t) => `Team ${t.id}`));
    expect(new Set(scouting.teams.map((t) => t.ownerKey)).size).toBe(12);
    expect(scouting.teams.every((t) => /^[0-9a-f]{32}$/.test(t.ownerKey))).toBe(true);
    // This season's finished draft is the one season (a first-season league), with the
    // players it took.
    expect(scouting.seasons.map((s) => s.season)).toEqual([String(bundle.season)]);
    const draft = scouting.seasons[0];
    expect(draft?.league.draftDetail.picks).toHaveLength(12 * 16);
    expect(draft?.players.length).toBeGreaterThan(150);
    const text = JSON.stringify(scouting);
    expect(text).not.toMatch(/[0-9A-F]{8}-[0-9A-F]{4}-/i);
    expect(text).not.toContain(bundle.ownerSwid.replace(/[{}]/g, ""));
    golden("scouting", scouting);
  });

  it("finds the person's own team and the league's free agents", async () => {
    const { sent } = await readLeague();
    const waivers = sent[0]?.snapshot as unknown as {
      period: number;
      teamId: number;
      players: unknown[];
      teams: { players: number[] }[];
    };
    expect(waivers.period).toBe(bundle.period);
    expect(waivers.teamId).toBeGreaterThan(0);
    expect(waivers.teams).toHaveLength(12);
    const rostered = waivers.teams.reduce((n, t) => n + t.players.length, 0);
    // Rostered players plus ESPN's free agents (the capture has 100).
    expect(waivers.players.length).toBeGreaterThan(rostered + 50);
    golden("waivers", waivers);
  });

  it("sends every played week, every team's lineup and the season's moves", async () => {
    const { sent } = await readLeague();
    const history = sent[1]?.snapshot as unknown as {
      season: number;
      weeks: { week: number; teams: { starters: number[] }[] }[];
      moves: { kind: string }[];
      players: { id: number }[];
    };
    expect(history.season).toBe(bundle.season);
    expect(history.weeks.map((w) => w.week)).toEqual(
      Array.from({ length: bundle.period - 1 }, (_, i) => i + 1),
    );
    for (const week of history.weeks) {
      expect(week.teams).toHaveLength(12);
      for (const team of week.teams) expect(team.starters.length).toBeGreaterThan(5);
    }
    const kinds = new Set(history.moves.map((m) => m.kind));
    // Every trade in the league's Recent Activity feed is on the card, none dropped.
    const feed = bundle.requests.find((r) => r.path.startsWith("/communication/"))?.body as {
      topics: { messages: { messageTypeId: number }[] }[];
    };
    const feedTrades = feed.topics.filter((t) => t.messages.some((m) => m.messageTypeId === 244));
    expect(feedTrades.length).toBeGreaterThan(20);
    expect(history.moves.filter((m) => m.kind === "trade")).toHaveLength(feedTrades.length);
    expect([...kinds].sort()).toEqual(["free_agent", "trade", "waiver"]);
    // ESPN team defenses have negative ids (PR 290): the real league has them.
    expect(history.players.some((p) => p.id < 0)).toBe(true);
    golden("history", history);
  });
});
