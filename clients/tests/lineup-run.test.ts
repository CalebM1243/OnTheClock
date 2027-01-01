/** One confirmed change from start to end, against a made-up ESPN and server (issue #2010). */
import { beforeEach, describe, expect, it } from "vitest";

import type { OrderOut } from "../src/core/api.gen";
import { LineupRuns, type RunDeps } from "../src/extension/lineup-run";
import { answerSite, fromOurSite, type Sender, type SiteDeps } from "../src/extension/lineup-site";
import { siteRequest } from "../src/core/lineup-order";
import { LEAGUE_ID, ORDER_ID, StandInEspn } from "./stand-in-espn";

const SERVER = "https://handcuff.example";
const SWAP = { 11: 2, 2: 20 };

/** The server's part: a change is started once, and only while the switch is on. */
class StandInServer {
  on = true;
  agreed = true;
  down: string[] = [];
  readonly asked: string[] = [];
  results: unknown[] = [];
  constructor(public order: OrderOut) {}

  fetch = (url: string, init: RequestInit) => {
    const path = url.replace(`${SERVER}/api/v1/espn/leagues/${LEAGUE_ID}/lineup/orders/`, "");
    const what = path === ORDER_ID ? "read" : path.replace(`${ORDER_ID}/`, "");
    this.asked.push(what);
    expect(init.headers).toMatchObject({ Authorization: "Bearer the-token" });
    const say = (status: number, body: unknown = {}) =>
      Promise.resolve({ status, json: () => Promise.resolve(body) });
    if (this.down.includes(what)) return Promise.reject(new TypeError("Failed to fetch"));
    if (what === "result") {
      const result = JSON.parse(init.body as string) as { outcome: OrderOut["state"] };
      this.results.push(result);
      this.order = { ...this.order, state: result.outcome };
      return say(200, this.order);
    }
    if (!this.on) return say(404);
    if (what === "read") return say(200, this.order);
    if (!this.agreed) return say(403);
    if (this.order.state !== "waiting") return say(409);
    this.order = { ...this.order, state: "sending" };
    return say(200, this.order);
  };
}

let espn: StandInEspn;
let server: StandInServer;
let refreshed: number;
let rested: number;
const mine = { leagueId: LEAGUE_ID, season: 2026, teamId: 3 };

function runs(over: Partial<RunDeps> = {}): LineupRuns {
  return new LineupRuns({
    server: () => Promise.resolve({ ok: true, url: SERVER, token: "the-token" }),
    allowed: () => Promise.resolve(true),
    leagues: () => Promise.resolve([mine] as unknown as Awaited<ReturnType<RunDeps["leagues"]>>),
    serverFetch: server.fetch,
    espnRead: espn.read,
    espnWrite: espn.write,
    progress: () => Promise.resolve(),
    rest: () => Promise.resolve((rested += 1)).then(() => undefined),
    wait: () => Promise.resolve(),
    refresh: () => Promise.resolve((refreshed += 1)),
    ...over,
  });
}
const set = (over?: Partial<RunDeps>) => runs(over).set(LEAGUE_ID, ORDER_ID);

beforeEach(() => {
  espn = new StandInEspn();
  server = new StandInServer(espn.order(SWAP));
  refreshed = 0;
  rested = 0;
});

describe("a change", () => {
  it("is done only once ESPN shows it, and then told to the server", async () => {
    expect(await set()).toEqual({ state: "done" });
    expect(server.asked).toEqual(["read", "start", "result"]);
    expect(server.results).toEqual([{ outcome: "done" }]);
    expect(espn.team[11]?.slot).toBe(2);
    expect([espn.requests.length, espn.reads, refreshed, rested]).toEqual([1, 2, 1, 1]);
  });

  it("can be put back the same way", async () => {
    await set();
    server = new StandInServer(espn.order({ 11: 20, 2: 2 }, { undoes: "x" }));
    expect(await set()).toEqual({ state: "done" });
    expect([espn.team[11]?.slot, espn.team[2]?.slot]).toEqual([20, 2]);
  });

  it("asked for twice at once is made once, with one answer", async () => {
    const one = runs();
    const both = [one.set(LEAGUE_ID, ORDER_ID), one.set(LEAGUE_ID, ORDER_ID)];
    const other = one.set(LEAGUE_ID, "z".repeat(32));
    expect(await other).toEqual({ state: "busy" });
    expect(await Promise.all(both)).toEqual([{ state: "done" }, { state: "done" }]);
    expect(espn.requests).toHaveLength(1);
    // And again later, from a page that was loaded again: it has been used.
    expect(await one.set(LEAGUE_ID, ORDER_ID)).toEqual({ state: "refused", reason: "late" });
    expect(espn.requests).toHaveLength(1);
  });

  it("ordered from a phone carries the server's word that it is this computer's", async () => {
    const bodies: Record<string, unknown> = {};
    const one = runs({
      serverFetch: (url, init) => {
        bodies[url.split("/").at(-1) ?? ""] = JSON.parse((init.body as string | undefined) ?? "0");
        return server.fetch(url, init);
      },
    });
    expect(one.busy).toBe(false);
    const made = one.set(LEAGUE_ID, ORDER_ID, "t".repeat(32));
    expect(one.busy).toBe(true);
    expect(await made).toEqual({ state: "done" });
    expect(one.busy).toBe(false);
    expect(bodies).toEqual({
      [ORDER_ID]: 0,
      start: { taker: "t".repeat(32) },
      result: { outcome: "done", taker: "t".repeat(32) },
    });
  });

  it("asked for by two browsers at once is made once", async () => {
    const all = await Promise.all([set(), set()]);
    expect(espn.requests).toHaveLength(1);
    expect(all.filter((r) => r.state === "done")).toHaveLength(1);
  });
});

describe("when ESPN", () => {
  it("made it without answering, it is seen, and not sent again", async () => {
    espn.mode = "silent";
    expect(await set()).toEqual({ state: "done" });
    expect(espn.requests).toHaveLength(1);
  });

  it("fails without making it, nobody knows, and it is not sent again", async () => {
    espn.mode = "broken";
    expect(await set()).toEqual({ state: "unknown", reason: "no_answer" });
    expect(espn.requests).toHaveLength(1);
    expect(espn.reads).toBe(4);
  });

  it("made half of it, it is never called done", async () => {
    espn.mode = "half";
    expect(await set()).toEqual({ state: "unknown", reason: "not_shown" });
    expect(server.results).toEqual([{ outcome: "unknown", reason: "not_shown" }]);
  });

  it.each([
    ["refuse", "refused"],
    ["signed-out", "signed_out"],
  ] as const)("says no (%s), nothing changed and it says why", async (mode, reason) => {
    espn.mode = mode;
    expect(await set()).toEqual({ state: "refused", reason });
    expect(espn.team[11]?.slot).toBe(20);
  });

  it("is signed out or silent at the first read, nothing is sent", async () => {
    espn.signedOut = true;
    expect(await set()).toEqual({ state: "refused", reason: "signed_out" });
    espn.signedOut = false;
    espn.down = true;
    server = new StandInServer(server.order);
    server.order = { ...server.order, state: "waiting" };
    expect(await set()).toEqual({ state: "refused", reason: "no_answer" });
    expect([espn.requests.length, server.asked.includes("start")]).toEqual([0, false]);
  });

  it("shows another team than was on the screen, nothing is sent", async () => {
    delete espn.team[14];
    expect(await set()).toEqual({ state: "refused", reason: "changed" });
    expect([espn.requests.length, server.asked.includes("start")]).toEqual([0, false]);
  });
});

describe("nothing is sent", () => {
  it("when it is switched off between the tap and the sending", async () => {
    const read = () => {
      server.on = false;
      return espn.read();
    };
    expect(await set({ espnRead: read })).toEqual({ state: "refused", reason: "off" });
    expect(espn.requests).toHaveLength(0);
  });

  /** Something the person does while ESPN is being read, or while leave is asked for. */
  const during = (what: "read" | "start", then: () => void): Partial<RunDeps> =>
    what === "read"
      ? { espnRead: () => (then(), espn.read()) }
      : {
          serverFetch: (url, init) => {
            if (url.endsWith("/start")) then();
            return server.fetch(url, init);
          },
        };
  it.each(["read", "start"] as const)("once the box is taken back (%s)", async (what) => {
    let on = true;
    const over = { ...during(what, () => (on = false)), allowed: () => Promise.resolve(on) };
    expect(await set(over)).toEqual({ state: "not-allowed" });
    expect([espn.requests.length, refreshed]).toEqual([0, 0]);
    expect(server.asked.includes("start")).toBe(what === "start");
  });

  it.each([
    ["signed out", { ok: true, url: SERVER, token: "" }],
    ["signed in as someone else", { ok: true, url: SERVER, token: "another" }],
    ["on another server", { ok: true, url: "https://b.example", token: "the-token" }],
    ["without the agreement", { ok: false, problem: "not agreed" }],
  ] as const)("once %s", async (_what, then) => {
    for (const what of ["read", "start"] as const) {
      server.order = { ...server.order, state: "waiting" };
      let now: Awaited<ReturnType<RunDeps["server"]>> = {
        ok: true,
        url: SERVER,
        token: "the-token",
      };
      const over = { ...during(what, () => (now = then)), server: () => Promise.resolve(now) };
      expect(await set(over)).toEqual({ state: "signed-out" });
      expect([espn.requests.length, refreshed]).toEqual([0, 0]);
    }
  });

  it.each([
    [403, "off"],
    [404, "off"],
    [409, "late"],
    [429, "no_leave"],
    [500, "no_leave"],
  ])("when the server answers %i", async (status, reason) => {
    const json = () => Promise.resolve({});
    const over = { serverFetch: () => Promise.resolve({ status, json }) };
    expect(await set(over)).toEqual({ state: "refused", reason });
    expect(espn.requests.length).toBe(0);
  });

  it("when the server doesn't know the extension's sign-in", async () => {
    const no = {
      serverFetch: () => Promise.resolve({ status: 401, json: () => Promise.resolve({}) }),
    };
    expect(await set(no)).toEqual({ state: "signed-out" });
    expect(espn.reads).toBe(0);
  });

  it("without an agreement to the words of today", async () => {
    server.agreed = false;
    expect(await set()).toEqual({ state: "refused", reason: "off" });
    expect(espn.requests).toHaveLength(0);
  });

  it.each(["read", "start"])("when the server doesn't answer (%s)", async (step) => {
    server.down = [step];
    expect(await set()).toEqual({ state: "refused", reason: "no_leave" });
    expect(espn.requests).toHaveLength(0);
  });

  it("without Chrome's leave, or signed out of Handcuff", async () => {
    expect(await set({ allowed: () => Promise.resolve(false) })).toEqual({ state: "not-allowed" });
    const out = { server: () => Promise.resolve({ ok: true, url: SERVER, token: "" } as const) };
    expect(await set(out)).toEqual({ state: "signed-out" });
    expect([server.asked, espn.reads]).toEqual([[], 0]);
  });

  it.each([
    ["never opened here", []],
    ["with another team of theirs", [{ ...mine, teamId: 5 }]],
    ["of another season", [{ ...mine, season: 2025 }]],
  ])("for a league %s", async (_what, leagues) => {
    const known = () =>
      Promise.resolve(leagues as unknown as Awaited<ReturnType<RunDeps["leagues"]>>);
    expect(await set({ leagues: known })).toEqual({ state: "refused", reason: "not_yours" });
    expect(espn.reads).toBe(0);
  });

  it.each([
    ["another change", { id: "z".repeat(32) }],
    ["another league", { leagueId: "77" }],
    ["one already used", { state: "sending" as const }],
    ["one with a move that has no number", { moves: [{ playerId: "1" }] as never }],
    ["one with no team", { before: null as never }],
  ])("when the server answers with %s", async (_what, over) => {
    server.order = { ...server.order, ...over };
    expect(await set()).toEqual({ state: "refused", reason: "late" });
    expect([espn.reads, espn.requests.length]).toEqual([0, 0]);
  });
});

describe("who may ask", () => {
  const page: Sender = {
    url: `${SERVER}/app/league/?x=1`,
    origin: SERVER,
    frameId: 0,
    tab: {},
  };
  const hello = { kind: "handcuff-espn-lineup", action: "hello" };
  let opened: number;
  let asked: string[];
  const deps: SiteDeps = {
    serverUrl: () => Promise.resolve(SERVER),
    signedIn: () => Promise.resolve(true),
    allowed: () => Promise.resolve(false),
    openAllow: () => (opened += 1),
    set: (...order) => {
      asked.push(order.join("/"));
      return Promise.resolve({ state: "done" });
    },
  };
  beforeEach(() => {
    opened = 0;
    asked = [];
  });

  it("a page of the app of the server signed in to", async () => {
    expect(await answerSite(hello, page, deps)).toEqual({ signedIn: true, allowed: false });
    expect(opened).toBe(0);
    await answerSite({ ...hello, action: "allow" }, page, deps);
    expect(opened).toBe(1);
    const order = { ...hello, action: "set", leagueId: LEAGUE_ID, order: ORDER_ID };
    expect(await answerSite(order, page, deps)).toEqual({ state: "done" });
    expect(asked).toEqual([`${LEAGUE_ID}/${ORDER_ID}`]);
  });

  it.each<[string, Partial<Sender>]>([
    ["another site", { url: "https://evil.example/app/", origin: "https://evil.example" }],
    ["a site with our name in front", { url: `${SERVER}.evil.example/app/` }],
    ["a page of ours outside the app", { url: `${SERVER}/share/1` }],
    ["a frame", { frameId: 4 }],
    ["a page whose origin was taken away", { origin: "null" }],
    ["no tab", { tab: undefined }],
    ["no address", { url: undefined }],
    [
      "our name without https",
      { url: "http://handcuff.example/app/", origin: "http://handcuff.example" },
    ],
  ])("not %s", async (_what, over) => {
    const sender = { ...page, ...over };
    expect(fromOurSite(sender, SERVER)).toBe(false);
    const order = { ...hello, action: "set", leagueId: LEAGUE_ID, order: ORDER_ID };
    expect(await answerSite(order, sender, deps)).toBeUndefined();
    expect(asked).toEqual([]);
  });

  it.each([
    null,
    "set",
    { action: "set" },
    { ...hello, action: "add" },
    { ...hello, action: "set", leagueId: "1/../2", order: ORDER_ID },
    { ...hello, action: "set", leagueId: LEAGUE_ID, order: "../../x" },
    { ...hello, action: "set", leagueId: 5, order: ORDER_ID },
    { ...hello, action: "set", leagueId: LEAGUE_ID, order: [ORDER_ID] },
  ])("not with %j", (message) => {
    expect(siteRequest(message)).toBeNull();
  });

  it("never with moves of its own: only the number goes on", () => {
    const more = { ...hello, action: "set", leagueId: LEAGUE_ID, order: ORDER_ID, moves: [1] };
    expect(Object.keys(siteRequest(more) ?? {}).sort()).toEqual([
      "action",
      "kind",
      "leagueId",
      "order",
    ]);
  });
});
