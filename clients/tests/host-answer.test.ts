// @vitest-environment node
/**
 * When the hosting is off, its own answer ("Application not found", a 502 page) must
 * not be read as "your league doesn't exist". Every loader is run against four answers:
 * the host's 404, the host's 502 with an HTML page, OnTheClock's own 404 with a
 * `detail`, and no answer at all. Made-up league ids and names only.
 */
import { describe, expect, it } from "vitest";

import { hostAnswered, isHostAnswer, SERVER_OFF, SERVER_OFF_RESULT } from "../src/core/host-answer";
import { sendSnapshot, type SnapshotMessage } from "../src/extension/espn-league";
import { classifySend, noteView, retryable } from "../src/extension/espn-league-note";
import { checkSetup } from "../src/extension/options-logic";
import { loadAccount, deleteImport } from "../src/account/load";
import { loadSheetFromSettings } from "../src/cheatsheet/load";
import { loadPlan } from "../src/keepers/load";
import { loadDraftReport } from "../src/league/draft-load";
import { loadLineup } from "../src/league/lineup-load";
import { loadAdvice, loadEspnAdvice, loadUserLeagues, type LeagueFetch } from "../src/league/load";
import { loadPlayoffOdds } from "../src/league/oddsLoad";
import { loadAlerts, sendAlerts } from "../src/league/phone-alerts";
import { loadPower } from "../src/league/power-load";
import { loadTradeLeague } from "../src/league/trade-load";
import { leagueTeams } from "../src/practice/load";
import { loadDrafts } from "../src/rewind/load";
import { loadBoard, loadNotes } from "../src/board/load";
import { loadValues } from "../src/dynasty/load";
import { sayPresence } from "../src/core/presence";
import { callShare } from "../src/extension/espn-share";
import { loadStats } from "../src/stats/load";
import { loadScouting } from "../src/scouting/load";

const BASE = "https://otc.example.test";
const KEY = "otc_" + "k".repeat(40);
const HOST_404 = JSON.stringify({ status: "error", code: 404, message: "Application not found" });
const HOST_502_PAGE = "<html><body><h1>502 Bad Gateway</h1></body></html>";
const OURS_404 = JSON.stringify({ detail: "League not found" });

type Scenario = { name: string; fetch: LeagueFetch; ours: boolean };

function answering(status: number, body: string): LeagueFetch {
  return () =>
    Promise.resolve(new Response(body, { status, headers: { "Content-Type": "text/plain" } }));
}

const SCENARIOS: Scenario[] = [
  { name: "the host's 404", fetch: answering(404, HOST_404), ours: false },
  { name: "the host's 502 with HTML", fetch: answering(502, HOST_502_PAGE), ours: false },
  { name: "the host's 503 with nothing", fetch: answering(503, ""), ours: false },
  { name: "our own 404 with detail", fetch: answering(404, OURS_404), ours: true },
  {
    name: "no answer at all",
    fetch: () => Promise.reject(new Error("offline")),
    ours: true,
  },
];

/** Every loader, reduced to the words it shows for a failed load. */
const LOADERS: Record<string, (fetchFn: LeagueFetch) => Promise<unknown>> = {
  "Sleeper waivers": (f) => loadAdvice(f, BASE, KEY, "123456", "alice"),
  "ESPN waivers": (f) => loadEspnAdvice(f, BASE, KEY, "123456"),
  "Sleeper user": (f) => loadUserLeagues(f, BASE, KEY, "alice"),
  "lineup Sleeper": (f) => loadLineup(f, BASE, KEY, "sleeper", "123456", "alice"),
  "lineup ESPN": (f) => loadLineup(f, BASE, KEY, "espn", "123456", null),
  "draft report": (f) => loadDraftReport(f, BASE, KEY, "sleeper", "123456"),
  "power rankings": (f) => loadPower(f, BASE, KEY, "espn", "123456"),
  "playoff odds": (f) =>
    loadPlayoffOdds(f, BASE, KEY, { platform: "sleeper", leagueId: "123456", username: "alice" }),
  "trade league": (f) => loadTradeLeague(f, BASE, KEY, "sleeper", "123456", "alice"),
  scouting: (f) => loadScouting(f, BASE, KEY, "123456"),
  "scouting ESPN": (f) => loadScouting(f, BASE, KEY, "123456", 5000, "espn"),
  "phone alerts": (f) => loadAlerts(f, BASE, KEY),
  rewind: (f) => loadDrafts(f, BASE, KEY, "alice"),
  keepers: (f) => loadPlan(f as never, BASE, KEY, {}),
  account: (f) => loadAccount(f, BASE, KEY),
  "shared draft delete": (f) => deleteImport(f, BASE, KEY, "abc"),
  "practice teams": (f) =>
    leagueTeams({ fetch: f as never, baseUrl: BASE, token: KEY, timeoutMs: 5000 }, "123456"),
  "cheat sheet": (f) =>
    loadSheetFromSettings({ fetch: f, baseUrl: BASE, token: KEY, sleep: () => Promise.resolve() }, {
      draftType: "snake",
    } as never),
};

LOADERS["stats"] = (f) => loadStats(f, BASE, KEY);
LOADERS["draft board"] = (f) => loadBoard(f, BASE, KEY, {} as never);
LOADERS["notes"] = (f) => loadNotes(f, BASE, KEY);
LOADERS["dynasty values"] = (f) => loadValues(f, BASE, KEY, {} as never);

const WRONG = [
  /wasn't found/i,
  /Open the league on ESPN/i,
  /No ESPN read/i,
  /No Sleeper user/i,
  /doesn't know that draft/i,
  /practice draft has ended/i,
  /already gone/i,
  /isn't ready|expects/i,
];

function words(result: unknown): string {
  return JSON.stringify(result);
}

describe.each(Object.entries(LOADERS))("%s", (_name, load) => {
  for (const scenario of SCENARIOS) {
    it(`handles ${scenario.name}`, async () => {
      const said = words(await load(scenario.fetch));
      if (scenario.ours) {
        expect(said).not.toContain("switched off");
      } else {
        expect(said).toContain("OnTheClock's server is switched off or restarting");
        expect(said).toContain("Your league is fine");
        for (const wrong of WRONG) expect(said).not.toMatch(wrong);
      }
    });
  }
});

describe("our own words stay", () => {
  it("keeps today's text for a league that really doesn't exist", async () => {
    const said = words(await loadAdvice(answering(404, OURS_404), BASE, KEY, "123456", "alice"));
    expect(said).toContain("wasn't found");
    expect(words(await loadEspnAdvice(answering(404, OURS_404), BASE, KEY, "123456"))).toContain(
      "No ESPN read of this league yet",
    );
    expect(words(await loadUserLeagues(answering(404, OURS_404), BASE, KEY, "alice"))).toContain(
      "No Sleeper user by that name",
    );
  });

  it("keeps our own 503 with a Retry-After and no body as it is", async () => {
    const f: LeagueFetch = () =>
      Promise.resolve(new Response("", { status: 503, headers: { "Retry-After": "2" } }));
    // Retry-After marks our own "busy" answers, with or without a body.
    const ours: LeagueFetch = () =>
      Promise.resolve(
        new Response(JSON.stringify({ detail: "Sleeper is unavailable" }), {
          status: 503,
          headers: { "Retry-After": "2" },
        }),
      );
    expect(words(await loadLineup(ours, BASE, KEY, "sleeper", "123456", "alice"))).not.toContain(
      "switched off",
    );
    expect(words(await loadLineup(f, BASE, KEY, "sleeper", "123456", "alice"))).not.toContain(
      "switched off",
    );
  });

  it("leaves the body readable for the loader after looking at it", async () => {
    const response = new Response(OURS_404, { status: 404 });
    expect(await hostAnswered(response)).toBe(false);
    expect(await response.json()).toEqual({ detail: "League not found" });
  });
});

describe("isHostAnswer", () => {
  it("is the host's only without our detail field", () => {
    expect(
      isHostAnswer(404, { status: "error", code: 404, message: "Application not found" }),
    ).toBe(true);
    expect(isHostAnswer(404, { message: "application not found " })).toBe(true);
    expect(isHostAnswer(404, { detail: "Not Found" })).toBe(false);
    expect(isHostAnswer(404, { detail: "x", message: "Application not found" })).toBe(false);
    expect(isHostAnswer(404, { message: "something else" })).toBe(false);
    expect(isHostAnswer(404, undefined)).toBe(false);
    expect(isHostAnswer(404, "Application not found")).toBe(false);
    expect(isHostAnswer(404, null)).toBe(false);
    for (const status of [502, 503, 504]) {
      expect(isHostAnswer(status, undefined)).toBe(true);
      expect(isHostAnswer(status, {})).toBe(true);
      expect(isHostAnswer(status, { detail: "busy" })).toBe(false);
    }
    for (const status of [200, 204, 400, 401, 403, 409, 422, 429, 500]) {
      expect(isHostAnswer(status, undefined)).toBe(false);
    }
  });

  it("never throws on an HTML, empty or odd body, or one already read", async () => {
    expect(await hostAnswered(new Response("<html>", { status: 502 }))).toBe(true);
    expect(await hostAnswered(new Response("", { status: 404 }))).toBe(false);
    const used = new Response("{}", { status: 502 });
    await used.text();
    expect(await hostAnswered(used)).toBe(true);
    expect(await hostAnswered({ status: 404, json: () => Promise.reject(new Error("x")) })).toBe(
      false,
    );
    expect(
      await hostAnswered({
        status: 404,
        json: () => Promise.resolve(JSON.parse(HOST_404) as unknown),
      }),
    ).toBe(true);
  });
});

describe("phone alerts when a change is sent", () => {
  it("says the server is off, not a wrong answer", async () => {
    const said = await sendAlerts(answering(404, HOST_404), BASE, KEY, "test", {});
    expect(said).toBe(SERVER_OFF);
  });
});

describe("the extension", () => {
  const message = {
    leagueId: "123456",
    route: "waivers",
    snapshot: {},
  } as unknown as SnapshotMessage;
  const server = { ok: true as const, url: BASE, token: KEY };

  it("tells a send to the host from one to us, and shows a note for it", async () => {
    const off = await sendSnapshot(server, message, answering(404, HOST_404));
    expect(off).toBe(`waivers: ${SERVER_OFF_RESULT}`);
    expect(classifySend(off)).toBe("off");
    expect(retryable("off")).toBe(true);
    expect(noteView("off").lines).toEqual([SERVER_OFF]);
    const ours = await sendSnapshot(server, message, answering(404, OURS_404));
    expect(ours).toBe("waivers: the server answered 404");
    expect(classifySend(ours)).toBeNull();
  });

  it("says so in the settings check, for the health page and for the key check", async () => {
    const deps = (status: number, body: string) =>
      ({
        storage: {
          getItem: () => Promise.resolve(null),
          setItem: () => Promise.resolve(),
        },
        requestOrigin: () => Promise.resolve(true),
        fetch: () => Promise.resolve(new Response(body, { status })),
      }) as never;
    const first = await checkSetup(deps(404, HOST_404), BASE, KEY, false);
    expect(first.text).toBe(SERVER_OFF);
    const bad502 = await checkSetup(deps(502, HOST_502_PAGE), BASE, KEY, false);
    expect(bad502.text).toBe(SERVER_OFF);
  });
});

describe("the calls that read their own body", () => {
  it("says the server is off for presence and for sharing an ESPN league", async () => {
    const reply = (status: number, body: string) => () =>
      Promise.resolve(new Response(body, { status }));
    const presence = await sayPresence(
      {
        fetch: reply(404, HOST_404),
        baseUrl: BASE,
        token: KEY,
        setTimeout: () => 0,
        clearTimeout: () => undefined,
      },
      `draft-${"a".repeat(8)}`,
      3,
      "me" as never,
    );
    expect(presence).toEqual({ ok: false, detail: SERVER_OFF });
    for (const fetchFn of [reply(404, HOST_404), reply(502, HOST_502_PAGE)]) {
      const shared = await callShare(
        { ok: true, url: BASE, token: KEY },
        { kind: "ontheclock-espn-share", action: "status", leagueId: "123456" } as never,
        fetchFn,
      );
      expect(shared).toEqual({ ok: false, problem: SERVER_OFF });
    }
    const ours = await callShare(
      { ok: true, url: BASE, token: KEY },
      { kind: "ontheclock-espn-share", action: "status", leagueId: "123456" } as never,
      reply(404, OURS_404),
    );
    expect(ours).toEqual({ ok: false, problem: "League not found" });
  });

  it("says so in the key check when only the key call meets the host's 404", async () => {
    const deps = {
      storage: { getItem: () => Promise.resolve(null), setItem: () => Promise.resolve() },
      requestOrigin: () => Promise.resolve(true),
      // /healthz is ours and healthy; /api/v1/access is the host's answer.
      fetch: (url: string) =>
        Promise.resolve(
          url.endsWith("/healthz")
            ? new Response("{}", { status: 200 })
            : new Response(HOST_404, { status: 404 }),
        ),
    } as never;
    const checked = await checkSetup(deps, BASE, KEY, false);
    expect(checked).toMatchObject({ kind: "bad", ready: false, text: SERVER_OFF });
    expect(checked.text).not.toContain("older version");
  });
});
