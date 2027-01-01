/** The daily check of the front page's own Sleeper read (tests/live/front-peek.ts), on a
 * made-up Sleeper: what it catches, and that it prints nothing of a league. */
import { describe, expect, it } from "vitest";

import { checkFrontPeek, DOC_DRAFTS, DOC_LEAGUES, type Break, type Get } from "./live/front-peek";
import { LEAGUE, matchups, ME, rosters, users, world } from "./peek-kit";

const ORIGIN = "https://app.example";

interface Setup {
  readonly over?: Record<string, unknown>;
  /** The permission header Sleeper sends; `null` for none. */
  readonly allow?: string | null;
  readonly broken?: Break;
}

async function run(setup: Setup = {}) {
  const sleeper = world({
    [`/draft/${DOC_DRAFTS[0]}`]: { draft_order: { [ME]: 1 } },
    [`/draft/${DOC_DRAFTS[1]}`]: null,
    [`/league/${DOC_LEAGUES[0]}/users`]: [],
    [`/user/${ME}`]: { user_id: ME, username: "me_myself", display_name: "me_myself" },
    ...setup.over,
  });
  const origins = new Set<string>();
  const waits: number[] = [];
  const allow = setup.allow === undefined ? "*" : setup.allow;
  const get: Get = async (url, init) => {
    origins.add(init.headers.Origin ?? "");
    const answer = await sleeper.fetch(url, init);
    return {
      status: answer.status,
      headers: { get: () => allow },
      json: () => answer.json(),
    };
  };
  const outcome = await checkFrontPeek({
    get,
    origin: ORIGIN,
    broken: setup.broken ?? null,
    wait: (ms) => Promise.resolve(waits.push(ms)),
  });
  return { ...outcome, text: outcome.lines.join("\n"), origins, waits, asked: sleeper.asked };
}

/** `value` with every field called `from` renamed. */
const renamed = (value: unknown, from: string): unknown =>
  JSON.parse(JSON.stringify(value).replaceAll(`"${from}":`, `"${from}_x":`));

const weeks = (from: string): Record<string, unknown> =>
  Object.fromEntries(
    [1, 2, 3, 4, 5, 6].map((w) => [`/league/${LEAGUE}/matchups/${w}`, renamed(matchups(w), from)]),
  );

/** Every made-up name and id, none of which may be printed. */
const PERSONAL = [
  ME,
  LEAGUE,
  "me_myself",
  "My Team",
  "Test League",
  "second",
  "third",
  "fourth",
  "999999999999999991",
];

describe("the daily check of the front page's Sleeper read", () => {
  it("passes when all is well, asking with our address", async () => {
    const seen = await run();
    expect(seen.status).toBe("ok");
    expect(seen.lines).toContain("L1: ok");
    expect([...seen.origins]).toEqual([ORIGIN]);
  });

  it.each([
    ["fpts", { [`/league/${LEAGUE}/rosters`]: renamed(rosters(), "fpts") }, "no-points"],
    ["wins", { [`/league/${LEAGUE}/rosters`]: renamed(rosters(), "wins") }, "no-records"],
    ["roster_id", { [`/league/${LEAGUE}/rosters`]: renamed(rosters(), "roster_id") }, "no-teams"],
    [
      "display_name",
      { [`/league/${LEAGUE}/users`]: renamed(users(), "display_name") },
      "no-people",
    ],
    ["points", weeks("points"), "no-scores"],
    ["matchup_id", weeks("matchup_id"), "no-records"],
    ["league_season", { "/state/nfl": { week: 6 } }, "unreadable"],
    ["username", { [`/user/${ME}`]: { user_id: ME } }, "no-league"],
  ])("fails when Sleeper renames %s", async (_field, over, code) => {
    const seen = await run({ over });
    expect(seen.status).toBe("broken");
    expect(seen.lines.at(-1)).toBe(`result: broken (${code})`);
  });

  it.each([
    ["no header", null],
    ["someone else's address", "https://elsewhere.example"],
  ])("fails with %s", async (_what, allow) => {
    const seen = await run({ allow });
    expect(seen.lines.at(-1)).toBe("result: broken (no-permission-header)");
  });

  it("takes a header that names our own address", async () => {
    expect((await run({ allow: ORIGIN })).status).toBe("ok");
  });

  it.each([429, 503])("tries once more after a minute, then says busy (%i)", async (status) => {
    const seen = await run({ over: { "/state/nfl": status } });
    expect(seen.status).toBe("busy");
    expect(seen.waits).toEqual([60_000]);
    expect(seen.asked).toHaveLength(2);
  });

  it("says unreachable when a request fails", async () => {
    const seen = await run({ over: { "/state/nfl": new Error("down me_myself") } });
    expect(seen.lines.at(-1)).toBe("result: broken (unreachable)");
  });

  it("fails when nobody has a league", async () => {
    const seen = await run({
      over: {
        [`/user/${ME}/leagues/nfl/2026`]: [],
        [`/user/${ME}/leagues/nfl/2025`]: [],
      },
    });
    expect(seen.lines.at(-1)).toBe("result: broken (no-league)");
  });

  it("reads last season's league before this one is renewed", async () => {
    const before = world().routes[`/user/${ME}/leagues/nfl/2026`] as Record<string, unknown>[];
    const seen = await run({
      over: {
        [`/user/${ME}/leagues/nfl/2026`]: before.map((l) => ({ ...l, status: "pre_draft" })),
        [`/user/${ME}/leagues/nfl/2025`]: before.map((l) => ({
          ...l,
          season: "2025",
          status: "complete",
        })),
      },
    });
    expect(seen.status).toBe("ok");
  });

  it("breaks the answers on request", async () => {
    expect((await run({ broken: "field" })).status).toBe("broken");
    expect((await run({ broken: "header" })).status).toBe("broken");
  });

  it("prints nothing of a league or a person", async () => {
    const runs = await Promise.all([
      run(),
      run({ broken: "field" }),
      run({ allow: null }),
      run({ over: { [`/league/${LEAGUE}/rosters`]: new Error(PERSONAL.join(" ")) } }),
    ]);
    for (const { text } of runs) for (const word of PERSONAL) expect(text).not.toContain(word);
  });
});
