import { describe, expect, it } from "vitest";

import type { Digest } from "../src/core/espn";
import {
  LeagueReader,
  PRACTICE_SENT,
  SCOUTING_SENT,
  sendSnapshot,
  snapshotMessage,
  type ReaderFetch,
  type SnapshotMessage,
} from "../src/extension/espn-league";
import { readScouting, type ReadJson } from "../src/extension/espn-scouting";

const ANN = "{11111111-1111-4111-8111-111111111111}";
const BOB = "{22222222-2222-4222-8222-222222222222}";
const digest: Digest = (text) =>
  Promise.resolve(`h${text.length}${text.slice(-6)}`.padEnd(40, "0"));

function league(season: number, drafted: boolean, previous: number[] = []) {
  return {
    id: 1111,
    seasonId: season,
    status: { previousSeasons: previous },
    settings: { draftSettings: { type: "SNAKE" } },
    draftDetail: {
      drafted,
      picks: drafted
        ? [
            { overallPickNumber: 1, playerId: 10 + season, teamId: 1, memberId: ANN },
            { overallPickNumber: 2, playerId: 20 + season, teamId: 2, memberId: BOB },
          ]
        : [],
    },
    teams: [
      { id: 1, name: "Gridiron Gang", primaryOwner: ANN, owners: [ANN] },
      { id: 2, location: "Taco", nickname: "Tuesday", primaryOwner: BOB, owners: [BOB] },
      { id: 3, name: "Nobody's" },
    ],
  };
}

function reading(current: ReturnType<typeof league>, past: Record<number, unknown> = {}) {
  const urls: string[] = [];
  const read: ReadJson = (url, headers) => {
    urls.push(url);
    if (url.includes("/players?")) {
      expect(headers["X-Fantasy-Filter"]).toContain("filterIds");
      return Promise.resolve([]);
    }
    const season = Number(
      /\/seasons\/(\d{4})\//.exec(url)?.[1] ?? /\/(\d{4})\/segments/.exec(url)?.[1],
    );
    return Promise.resolve(season === current.seasonId ? current : (past[season] ?? null));
  };
  return { read, urls };
}

const PAGE = { leagueId: "1111", season: 2026 };

describe("readScouting", () => {
  it("sends this season's finished draft and the earlier ones, with team names and owner keys", async () => {
    const { read } = reading(league(2026, true, [2025, 2024]), {
      2025: league(2025, true),
      2024: league(2024, false),
    });
    const made = await readScouting(PAGE, read, digest);
    if (!("snapshot" in made)) throw new Error(made.problem);
    const { snapshot } = made;
    expect(snapshot.season).toBe(2026);
    expect(snapshot.seasons.map((s) => s.season)).toEqual(["2026", "2025"]); // 2024 never drafted
    expect(snapshot.teams.map((t) => t.name)).toEqual(["Gridiron Gang", "Taco Tuesday"]);
    // ESPN account ids never leave the page: only keys.
    const text = JSON.stringify(snapshot);
    expect(text).not.toContain(ANN);
    expect(text).not.toContain(BOB.slice(1, 9));
    expect(snapshot.teams.every((t) => t.ownerKey.length === 32)).toBe(true);
  });

  it("leaves out a season still to draft, and says when nothing can be read", async () => {
    const { read } = reading(league(2027, false, [2026]), { 2026: league(2026, true) });
    const made = await readScouting({ ...PAGE, season: 2027 }, read, digest);
    expect("snapshot" in made && made.snapshot.seasons.map((s) => s.season)).toEqual(["2026"]);
    const none: ReadJson = () => Promise.resolve(null);
    expect(await readScouting(PAGE, none, digest)).toEqual({
      problem: "couldn't read the league from ESPN",
    });
    const ownerless = { ...league(2026, true), teams: [{ id: 3, name: "Nobody's" }] };
    expect(await readScouting(PAGE, reading(ownerless).read, digest)).toEqual({
      problem: "no team of this league has an owner",
    });
    const broken: ReadJson = () => Promise.reject(new Error("boom"));
    expect(await readScouting(PAGE, broken, digest)).toEqual({
      problem: "couldn't read the league's past drafts",
    });
  });
});

describe("the reader sends past drafts to the scouting report", () => {
  function run(
    reply: () => string,
    { period = 1, practice = PRACTICE_SENT }: { period?: number; practice?: string } = {},
  ) {
    const urls: string[] = [];
    const sent: SnapshotMessage[] = [];
    let now = 0;
    const drafted = league(2026, true, [2025]);
    // Enough of a league for the waivers read that comes first.
    const current = {
      ...drafted,
      scoringPeriodId: period,
      settings: { ...drafted.settings, rosterSettings: { lineupSlotCounts: { "2": 1 } } },
      teams: drafted.teams.map((t) => ({ ...t, roster: { entries: [] } })),
    };
    const fetch: ReaderFetch = (url) => {
      urls.push(url);
      const body = url.includes("/players?")
        ? []
        : url.includes("/2025/")
          ? league(2025, true)
          : current;
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(body) });
    };
    const reader = new LeagueReader({
      href: () => "https://fantasy.espn.com/football/team?leagueId=1111",
      cookies: () => `SWID=${ANN}`,
      fetch,
      send: (m) => {
        sent.push(m);
        if (m.route === "practice") return Promise.resolve(practice);
        return Promise.resolve(m.route === "scouting" ? reply() : "other");
      },
      setTimeout: () => 0,
      clearTimeout: () => undefined,
      setInterval: () => 0,
      now: () => now,
      today: () => new Date("2026-12-15T00:00:00Z"),
      history: true,
      digest,
    });
    const espnReads = () => urls.filter((u) => u.includes("view=mTeam&view=mDraftDetail")).length;
    return { reader, sent, espnReads, tick: (ms: number) => (now += ms) };
  }

  it("sends them before ESPN has a week, when there is no weekly part (#2436)", async () => {
    const { reader, sent } = run(() => SCOUTING_SENT, { period: 0 });
    await reader.check();
    expect(reader.outcome).toBe("waivers: no current week in the league");
    expect(reader.scoutingOutcome).toBe(SCOUTING_SENT);
    expect(sent.map((m) => m.route)).toEqual(["practice", "scouting"]);
  });

  it("reads no past drafts with no week when the server didn't take the league", async () => {
    const practice = "practice: the server answered 500";
    const { reader, sent } = run(() => SCOUTING_SENT, { period: 0, practice });
    await reader.check();
    expect(sent.map((m) => m.route)).toEqual(["practice"]);
  });

  it("reads ESPN again only after six hours, and sends the kept drafts in between", async () => {
    const { reader, sent, espnReads, tick } = run(() => SCOUTING_SENT);
    await reader.check();
    expect(reader.scoutingOutcome).toBe(SCOUTING_SENT);
    const first = espnReads();
    tick(30 * 60_000);
    await reader.check();
    expect(espnReads()).toBe(first);
    const scouting = sent.filter((m) => m.route === "scouting");
    expect(scouting).toHaveLength(2);
    expect(scouting[1]?.snapshot).toBe(scouting[0]?.snapshot);
  });

  it("reads again at the next check when the server didn't take them", async () => {
    let answer = "scouting: the server answered 500";
    const { reader, espnReads, tick } = run(() => answer);
    await reader.check();
    const first = espnReads();
    answer = SCOUTING_SENT;
    tick(30 * 60_000);
    await reader.check();
    expect(espnReads()).toBeGreaterThan(first);
  });
});

describe("the worker posts them", () => {
  it("to the scouting route, and says what happened", async () => {
    const message = {
      kind: "ontheclock-espn-waivers",
      leagueId: "1111",
      route: "scouting",
      snapshot: { season: 2026, teams: [], seasons: [] },
    };
    const parsed = snapshotMessage(message);
    expect(parsed?.route).toBe("scouting");
    expect(snapshotMessage({ ...message, route: "elsewhere" })).toBeNull();
    const posted: string[] = [];
    const server = { ok: true as const, url: "https://otc.example", token: "t" };
    const ok = await sendSnapshot(server, parsed as SnapshotMessage, (url) => {
      posted.push(url);
      return Promise.resolve({ status: 200 });
    });
    expect(posted).toEqual(["https://otc.example/api/v1/espn/leagues/1111/scouting"]);
    expect(ok).toBe(SCOUTING_SENT);
    const refused = await sendSnapshot(server, parsed as SnapshotMessage, () =>
      Promise.resolve({ status: 422 }),
    );
    expect(refused).toBe("scouting: the server answered 422");
    expect(
      await sendSnapshot({ ok: false, problem: "no server" }, parsed as SnapshotMessage, () =>
        Promise.resolve({ status: 200 }),
      ),
    ).toBe("scouting: no server");
  });
});
