// @vitest-environment node
/**
 * `scripts/espn-league-capture.mjs` (the copy of a league the owner runs in the browser)
 * on a stand-in ESPN. The stand-in is made from the real-league fixture's players, with
 * made-up team names, manager names, account ids and a league id that must not survive.
 */
import { readFileSync } from "node:fs";
import { gunzipSync } from "node:zlib";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const SCRIPT = readFileSync(new URL("../scripts/espn-league-capture.mjs", import.meta.url), "utf8");
const FIXTURE = JSON.parse(
  gunzipSync(
    readFileSync(
      new URL(
        "../../backend/tests/fixtures/espn/league/espn-league-fixture.json.gz",
        import.meta.url,
      ),
    ),
  ).toString("utf8"),
) as { requests: { path: string; body: unknown }[] };

interface Player {
  id: number;
  fullName: string;
  defaultPositionId: number;
}
const POOL: Player[] = (() => {
  const found = new Map<number, Player>();
  const add = (p: Player) =>
    found.set(p.id, {
      id: p.id,
      fullName: p.fullName,
      defaultPositionId: p.defaultPositionId,
    });
  const views = FIXTURE.requests[0]?.body as {
    teams: { roster: { entries: { playerPoolEntry: { player: Player } }[] } }[];
  };
  for (const team of views.teams)
    for (const entry of team.roster.entries) add(entry.playerPoolEntry.player);
  const free = FIXTURE.requests[1]?.body as { players: { player: Player }[] };
  for (const entry of free.players) add(entry.player);
  return [...found.values()];
})();

const SEASON = 2026;
const LEAGUE_ID = "987654";
const OWNER = "{AAAAAAAA-1111-4222-8333-BBBBBBBBBBBB}";
const RIVAL = "{CCCCCCCC-1111-4222-8333-DDDDDDDDDDDD}";
const NAMES = ["Gridiron Gang", "Waiver", "Pat Example", "patex99", "Sunday Money League"];

interface Options {
  period?: number;
  finalWeek?: number;
  owner?: string;
  /** Answers with this status instead, for the URLs it matches. */
  refuse?: (url: string, filter: string | null) => number | null;
  extra?: Record<string, unknown>;
  /** Changes an answer before the script sees it. */
  change?: (url: string, body: unknown) => unknown;
}

interface Call {
  url: string;
  filter: string | null;
}

const stats = (week: number) =>
  [1, 0].map((source) => ({
    seasonId: SEASON,
    scoringPeriodId: week,
    statSourceId: source,
    statSplitTypeId: 1,
    // A float whose decimals hold the league id's digits, as ESPN's long floats can.
    appliedTotal: 10.987654,
    stats: { "3": 1 },
  }));

function answer(url: string, filter: string | null, options: Options): unknown {
  const week = Number(/scoringPeriodId=(\d+)/.exec(url)?.[1] ?? 0);
  const teams = Array.from({ length: 4 }, (_, i) => ({
    id: i + 1,
    name: i === 0 ? "Gridiron Gang" : i === 1 ? "Waiver" : `Club number ${i}`,
    owners: [i === 0 ? (options.owner ?? OWNER) : RIVAL],
    waiverRank: 4 - i,
    eliminated: i === 3,
    eliminationMatchupPeriod: i === 3 ? 14 : 0,
    transactionCounter: { acquisitionBudgetSpent: 35 * i },
    roster: {
      entries: POOL.slice(i * 16, (i + 1) * 16).map((p) => ({
        playerId: p.id,
        lineupSlotId: 20,
        playerPoolEntry: { player: { ...p, stats: stats(week) } },
      })),
    },
  }));
  if (url.includes("view=mSettings&view=mRoster"))
    return {
      scoringPeriodId: options.period ?? 18,
      status: { finalScoringPeriod: options.finalWeek ?? 17, createdAsLeagueType: 6 },
      settings: {
        name: "Sunday Money League",
        scheduleSettings: { divisions: [{ id: 0, name: "Pat's side" }] },
      },
      members: [{ id: OWNER, displayName: "patex99", firstName: "Pat", lastName: "Example" }],
      teams,
      ...options.extra,
    };
  if (url.includes("view=mRoster")) return { teams };
  if (url.includes("mTransactions2"))
    return {
      transactions: [
        {
          type: "WAIVER",
          status: "EXECUTED",
          bidAmount: 35,
          teamId: 2,
          memberId: RIVAL,
          scoringPeriodId: week,
          items: [{ playerId: POOL[100]?.id, type: "ADD" }],
        },
      ],
    };
  if (url.includes("kona_player_info")) {
    const asked = JSON.parse(filter ?? "{}") as { players: { limit: number } };
    return {
      players: POOL.slice(0, asked.players.limit).map((p) => ({
        id: p.id,
        onTeamId: 0,
        status: "FREEAGENT",
        player: {
          ...p,
          ownership: { percentOwned: 50 },
          draftRanksByRankType: {},
          stats: stats(week),
        },
      })),
    };
  }
  if (url.includes("mDraftDetail")) return { draftDetail: { picks: [{ playerId: POOL[0]?.id }] } };
  if (url.includes("mMatchupScore")) return { schedule: [{ matchupPeriodId: 1, winner: "HOME" }] };
  return {};
}

interface Element {
  textContent: string;
  style: { cssText: string };
  children: Element[];
  href: string;
  download: string;
  appendChild(child: Element): void;
  addEventListener(name: string, listener: () => void): void;
  click(): void;
  remove(): void;
}

interface Summary {
  complete: boolean;
  problems: string[];
  weeks: { week: number; players: number; freeAgents: number }[];
  claims: number;
  leaks: string[];
}

async function run(options: Options = {}, page = `?leagueId=${LEAGUE_ID}&seasonId=${SEASON}`) {
  const calls: Call[] = [];
  const pauses: number[] = [];
  const downloads: { name: string }[] = [];
  let copied = "";
  let open = 0;
  let mostOpen = 0;
  const made: Element[] = [];
  const listeners = new Map<Element, () => void>();
  const element = (): Element => {
    const el: Element = {
      textContent: "",
      style: { cssText: "" },
      children: [],
      href: "",
      download: "",
      appendChild: (child) => el.children.push(child),
      addEventListener: (_name, listener) => listeners.set(el, listener),
      click: () => downloads.push({ name: el.download }),
      remove: () => undefined,
    };
    made.push(el);
    return el;
  };
  const window: {
    __otcDone?: Promise<unknown>;
    __otcCapture?: Summary;
    __otcRunning?: boolean;
  } = {};
  const url = new URL(`https://fantasy.espn.com/football/league${page}`);
  const fetch = (address: string, init: { headers: Record<string, string>; signal: unknown }) => {
    const filter = init.headers["X-Fantasy-Filter"] ?? null;
    calls.push({ url: address, filter });
    expect(init.signal).toBeInstanceOf(AbortSignal);
    open += 1;
    mostOpen = Math.max(mostOpen, open);
    const status = options.refuse?.(address, filter) ?? 200;
    const given = answer(address, filter, options);
    const body = options.change?.(address, given) ?? given;
    return Promise.resolve().then(() => {
      open -= 1;
      return { ok: status === 200, status, json: () => Promise.resolve(body) };
    });
  };
  // The script is run as a bookmark runs it: as text, with the page's globals.
  // eslint-disable-next-line @typescript-eslint/no-implied-eval
  const start = new Function(
    "window",
    "location",
    "fetch",
    "document",
    "navigator",
    "setTimeout",
    `${SCRIPT}\nreturn window.__otcDone;`,
  ) as (...args: unknown[]) => Promise<unknown>;
  let error: Error | null = null;
  await start(
    window,
    { href: url.href, hostname: url.hostname },
    fetch,
    {
      cookie: `espn_s2=x; SWID=${OWNER}`,
      createElement: element,
      body: { appendChild: () => undefined },
    },
    { clipboard: { writeText: (t: string) => Promise.resolve(void (copied = t)) } },
    (done: () => void, ms: number) => {
      pauses.push(ms);
      done();
    },
  ).catch((e: unknown) => {
    error = e as Error;
  });
  const press = async (label: string) => {
    const button = made.find((el) => el.textContent.startsWith(label));
    listeners.get(button as Element)?.();
    await Promise.resolve();
  };
  /** The saved file, read back from the copy button. */
  const file = async () => {
    await press("Copy as text");
    return gunzipSync(Buffer.from(copied, "base64")).toString("utf8");
  };
  return {
    calls,
    pauses,
    mostOpen,
    downloads,
    press,
    file,
    error: error as Error | null,
    summary: window.__otcCapture as Summary,
    running: window.__otcRunning,
    shown: made.map((el) => el.textContent).join("\n"),
  };
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2027-01-06T12:00:00Z"));
});
afterEach(() => {
  vi.useRealTimers();
});

describe("the league copy script", () => {
  it("has every week's free agents, keeps the guillotine facts and says it is complete", async () => {
    const result = await run();
    expect(result.error).toBeNull();
    expect(result.summary.problems).toEqual([]);
    expect(result.summary.complete).toBe(true);
    expect(result.shown).toContain("COMPLETE: this copy has everything.");
    expect(result.summary.weeks.map((w) => w.week)).toEqual(
      Array.from({ length: 17 }, (_, i) => i + 1),
    );
    for (const week of result.summary.weeks) {
      expect(week.players).toBeGreaterThan(150);
      expect(week.freeAgents).toBeGreaterThan(50);
    }
    expect(result.summary.claims).toBe(17);

    const text = await result.file();
    for (const secret of [...NAMES.filter((n) => n !== "Waiver"), "Pat's side", "AAAAAAAA"])
      expect(text).not.toContain(secret);
    expect(text).not.toContain("CCCCCCCC");
    const bundle = JSON.parse(text) as {
      requests: { path: string; filter: string | null; body: Record<string, unknown> }[];
    };
    const views = bundle.requests[0]?.body as {
      teams: {
        name: string;
        waiverRank: number;
        eliminationMatchupPeriod: number;
        transactionCounter: { acquisitionBudgetSpent: number };
      }[];
    };
    expect(views.teams[3]).toMatchObject({
      name: "Team 4",
      waiverRank: 1,
      eliminationMatchupPeriod: 14,
      transactionCounter: { acquisitionBudgetSpent: 105 },
    });
    // A team called "Waiver" doesn't rewrite the claims.
    const moves = bundle.requests.find((r) => r.path === "?view=mTransactions2&scoringPeriodId=17");
    expect(moves?.body.transactions).toMatchObject([{ type: "WAIVER", bidAmount: 35 }]);
    const list = bundle.requests.find(
      (r) => r.path === "?view=kona_player_info&scoringPeriodId=17" && r.filter?.includes('"0120'),
    );
    const first = (list?.body.players as { player: Record<string, unknown> }[])[0]?.player;
    expect(first).not.toHaveProperty("draftRanksByRankType");
    expect(first?.stats).toEqual([
      expect.objectContaining({ statSourceId: 1, appliedTotal: 10.987654 }),
      expect.objectContaining({ statSourceId: 0, appliedTotal: 10.987654 }),
    ]);
  });

  it("asks one thing at a time with a pause before each", async () => {
    const result = await run();
    expect(result.mostOpen).toBe(1);
    expect(result.pauses).toHaveLength(result.calls.length - 1);
    expect(Math.min(...result.pauses)).toBeGreaterThanOrEqual(1000);
    expect(result.calls.length).toBeLessThan(70);
  });

  it("saves a file named without the league or its id", async () => {
    const result = await run();
    expect(result.downloads).toEqual([]);
    await result.press("Save the file");
    expect(result.downloads).toEqual([{ name: "ontheclock-espn-2026-guillotine-4-teams.json.gz" }]);
  });

  it("reads nothing more of a league the account has no team in", async () => {
    const result = await run({ owner: RIVAL });
    expect(result.calls).toHaveLength(1);
    expect(result.error?.message).toContain("no team in this league");
    expect(result.summary).toBeNull();
    expect(result.shown).toContain("nothing saved");
  });

  it("asks nothing on a page that names no league", async () => {
    const result = await run({}, "");
    expect(result.calls).toEqual([]);
    expect(result.error?.message).toContain("league's page");
  });

  it("reports a refused week and goes on with the rest", async () => {
    const result = await run({
      refuse: (url) => (/kona_player_info&scoringPeriodId=3$/.test(url) ? 500 : null),
    });
    expect(result.summary.complete).toBe(false);
    expect(result.summary.problems).toEqual(["Week 3: missing player list."]);
    expect(result.summary.weeks[16]?.freeAgents).toBeGreaterThan(50);
    expect(result.shown).toContain("INCOMPLETE");
    await result.press("Save the file");
    expect(result.downloads).toHaveLength(1);
  });

  it("asks for fewer players when ESPN refuses the longer list", async () => {
    const result = await run({
      refuse: (_url, filter) => (filter?.includes('"limit":500,"sortPerc') ? 400 : null),
    });
    expect(result.summary.complete).toBe(true);
    expect(result.shown).toContain("so only the 250 most-owned");
    expect(result.calls.filter((c) => c.filter?.includes('"limit":250,"sortPerc'))).not.toEqual([]);
  });

  it("stops asking after several failures in a row", async () => {
    const result = await run({
      refuse: (url) => (url.includes("view=mSettings&view=mRoster") ? null : 500),
    });
    expect(result.calls).toHaveLength(5);
    expect(result.summary.complete).toBe(false);
    expect(result.summary.problems[0]).toContain("4 requests in a row failed");
  });

  it.each([401, 403, 429])("asks nothing more after a %i", async (status) => {
    const result = await run({
      refuse: (url) => (/mTransactions2&scoringPeriodId=2$/.test(url) ? status : null),
    });
    expect(result.calls.at(-1)?.url).toContain("mTransactions2&scoringPeriodId=2");
    expect(result.summary.complete).toBe(false);
    expect(result.shown).toContain(`ESPN answered ${status}, so it stopped asking.`);
  });

  it("leaves ESPN's code words and players' names alone, whatever teams are called", async () => {
    const jefferson = POOL[5] as Player;
    const called = ["Home", "Waiver", jefferson.fullName.split(" ")[0] ?? "", jefferson.fullName];
    const result = await run({
      change: (url, body) => {
        const teams = (body as { teams?: { id: number; name?: string }[] }).teams;
        if (url.includes("view=mSettings&view=mRoster"))
          for (const team of teams ?? []) team.name = called[team.id - 1] as string;
        if (url.includes("view=mStandings"))
          return {
            winner: "HOME",
            acquisitionType: "WAIVERS_TRADITIONAL",
            note: "Homer beat Home",
            nested: { owner: { nickname: "Zed", displayName: "someone" } },
          };
        return body;
      },
    });
    expect(result.error).toBeNull();
    expect(result.summary.complete).toBe(true);
    const bundle = JSON.parse(await result.file()) as {
      requests: { path: string; body: Record<string, unknown> }[];
    };
    expect(bundle.requests.find((r) => r.path === "?view=mStandings")?.body).toEqual({
      winner: "HOME",
      acquisitionType: "WAIVERS_TRADITIONAL",
      note: "Homer beat Redacted",
      nested: { owner: { nickname: "Redacted", displayName: "Redacted" } },
    });
    const list = bundle.requests.find((r) => r.path === "?view=kona_player_info&scoringPeriodId=1");
    const players = list?.body.players as { player: { fullName: string } }[];
    expect(players.map((p) => p.player.fullName)).toContain(jefferson.fullName);
    expect(result.shown).toContain("Names were also rewritten in: note (1)");
  });

  // ESPN keys some answers by time, and a nickname can be a number or two letters.
  it("saves the real league's answers whatever short names teams have", async () => {
    const called = ["Home", "Waiver", "Allen", "Win", "DJ", "10", "T0", "Pass", "Run", "Trade"];
    const result = await run({
      change: (url, body) => {
        const path = url.slice(url.indexOf("?"));
        const real = FIXTURE.requests.find((r) => r.path === path);
        if (real === undefined || path.includes("kona")) return body;
        const copy = structuredClone(real.body) as {
          teams?: { id: number; name: string; owners?: string[] }[];
        };
        if (path.includes("mSettings&view=mRoster"))
          for (const team of copy.teams ?? []) {
            team.name = called[team.id - 1] ?? team.name;
            if (team.id === 1) team.owners = [OWNER];
          }
        return copy;
      },
    });
    expect(result.error).toBeNull();
    expect(result.summary.leaks).toEqual([]);
    await result.press("Save the file");
    expect(result.downloads).toHaveLength(1);
  });

  it("shows an error, and can be run again", async () => {
    const result = await run({
      change: (url, body) => (url.includes("view=mSettings&view=mRoster") ? { teams: 5 } : body),
    });
    expect(result.error).not.toBeNull();
    expect(result.shown).toContain("nothing saved");
    expect(result.running).toBe(false);
  });

  it("finishes when the draft answer is empty, and says so", async () => {
    const result = await run({
      change: (url, body) => (url.endsWith("?view=mDraftDetail") ? {} : body),
    });
    expect(result.error).toBeNull();
    expect(result.summary.problems).toEqual(["The draft is empty."]);
  });

  it.each([
    ["mRoster&", { teams: [] }, "rosters"],
    ["mTransactions2", {}, "moves and bids"],
  ])("isn't complete when every %s answer is empty", async (view, empty, what) => {
    const result = await run({
      change: (url, body) => (url.includes(`view=${view.replace("&", "")}&scoring`) ? empty : body),
    });
    expect(result.summary.complete).toBe(false);
    expect(result.summary.problems).toContain(`Week 17: missing ${what}.`);
  });

  it("isn't complete with no schedule", async () => {
    const result = await run({
      change: (url, body) => (url.endsWith("?view=mMatchupScore") ? { schedule: [] } : body),
    });
    expect(result.summary.problems).toEqual(["The schedule is empty."]);
  });

  it("says a week that isn't over is missing", async () => {
    const result = await run({ period: 18, finalWeek: 18 });
    expect(result.summary.complete).toBe(false);
    expect(result.summary.problems).toEqual(["Week 18 isn't over yet. Run this again afterwards."]);
  });

  it("takes the last week as over once the NFL season is, if ESPN stays on it", async () => {
    vi.setSystemTime(new Date("2027-01-20T12:00:00Z"));
    const result = await run({ period: 17 });
    expect(result.summary.complete).toBe(true);
  });

  it("refuses to save a file with a name left in it", async () => {
    const result = await run({ extra: { notes: { "Gridiron Gang": 1 } } });
    expect(result.error?.message).toContain("not saved");
    expect(result.summary.leaks).not.toEqual([]);
    expect(result.summary.complete).toBe(false);
    expect(result.shown).not.toContain("Save the file");
    expect(result.shown).not.toContain("Copy as text");
  });
});
