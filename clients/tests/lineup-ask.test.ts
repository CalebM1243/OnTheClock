/** A change ordered from a phone, picked up by this computer (issue #2011). */
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { RememberedLeague } from "../src/extension/espn-background-state";
import { type AskDeps, LineupAsker, MOST } from "../src/extension/lineup-ask";

const SERVER = "https://handcuff.example";
const KEY = "k".repeat(32);
const order = (leagueId = "123", id = "a".repeat(32)) => ({ id, leagueId, taker: KEY });
const league = (leagueId: string) => ({ leagueId, season: 2026, teamId: 3 }) as RememberedLeague;

/** What the server says to each ask, in turn; then that there is nothing. */
let says: unknown[];
let asked: { url: string; init: RequestInit }[];
let set: ReturnType<typeof vi.fn<AskDeps["set"]>>;
let alarm: ReturnType<typeof vi.fn<AskDeps["alarm"]>>;

const asker = (over: Partial<AskDeps> = {}) =>
  new LineupAsker({
    server: () => Promise.resolve({ ok: true, url: SERVER, token: "the-token" }),
    allowed: () => Promise.resolve(true),
    leagues: () => Promise.resolve([league("123"), league("456")]),
    fetch: (url, init) => {
      asked.push({ url, init });
      const body = says.shift() ?? { order: null, again: 300 };
      return Promise.resolve({ status: 200, json: () => Promise.resolve(body) });
    },
    busy: () => false,
    set,
    alarm,
    ...over,
  });

beforeEach(() => {
  says = [];
  asked = [];
  set = vi.fn<AskDeps["set"]>(() => Promise.resolve({ state: "done" }));
  alarm = vi.fn<AskDeps["alarm"]>();
});

describe("this computer asks for a change ordered from a phone", () => {
  it("names its leagues, with its own sign-in, and leaves it at the usual five minutes", async () => {
    await asker().ask();
    expect(asked).toHaveLength(1);
    expect(asked[0]?.url).toBe(`${SERVER}/api/v1/espn/lineup-orders/next`);
    expect(asked[0]?.init.headers).toMatchObject({ Authorization: "Bearer the-token" });
    expect(JSON.parse(asked[0]?.init.body as string)).toEqual({ leagues: ["123", "456"] });
    expect(set).not.toHaveBeenCalled();
    expect(alarm).not.toHaveBeenCalled();
  });

  it("asks again sooner when the server says so, never faster than Chrome allows", async () => {
    says = [{ order: null, again: 60 }];
    await asker().ask();
    says = [{ order: null, again: 1 }];
    await asker().ask();
    expect(alarm.mock.calls).toEqual([[60], [60]]);
  });

  it("makes each that waits, one after the other, then asks no more", async () => {
    says = [
      { order: order("123"), again: 60 },
      { order: order("456", "b".repeat(32)), again: 60 },
      { order: null, again: 60 },
    ];
    await asker().ask();
    expect(set.mock.calls).toEqual([
      ["123", "a".repeat(32), KEY],
      ["456", "b".repeat(32), KEY],
    ]);
    expect(asked).toHaveLength(3);
    expect(alarm).toHaveBeenCalledTimes(1);
  });

  it("asked twice at once, it asks the server once", async () => {
    const one = asker();
    await Promise.all([one.ask(), one.ask()]);
    expect(asked).toHaveLength(1);
    await one.ask();
    expect(asked).toHaveLength(2);
  });

  it("takes none while a change is being made, and looks again in a minute", async () => {
    await asker({ busy: () => true }).ask();
    expect(asked).toHaveLength(0);
    expect(alarm.mock.calls).toEqual([[60]]);
  });

  it("stops after a number of them, whatever the server says", async () => {
    says = Array.from({ length: 50 }, () => ({ order: order(), again: 60 }));
    await asker().ask();
    expect(set).toHaveBeenCalledTimes(MOST);
    expect(alarm).toHaveBeenCalledTimes(1);
  });
});

describe("it asks for nothing", () => {
  it.each<[string, Partial<AskDeps>]>([
    ["with the box not ticked", { allowed: () => Promise.resolve(false) }],
    [
      "signed out of Handcuff",
      { server: () => Promise.resolve({ ok: true, url: SERVER, token: "" }) },
    ],
    [
      "without the agreement",
      { server: () => Promise.resolve({ ok: false, problem: "not agreed" }) },
    ],
    ["with no league opened on ESPN here", { leagues: () => Promise.resolve([]) }],
  ])("%s", async (_what, over) => {
    await asker(over).ask();
    expect([asked.length, alarm.mock.calls.length]).toEqual([0, 0]);
  });
});

describe("it makes nothing and keeps to the five minutes", () => {
  it.each([401, 403, 404, 429, 500])("when the server answers %i", async (status) => {
    const json = () => Promise.resolve({ order: order(), again: 60 });
    await asker({ fetch: () => Promise.resolve({ status, json }) }).ask();
    expect([set.mock.calls.length, alarm.mock.calls.length]).toEqual([0, 0]);
  });

  it("when the server can't be reached, and it asks again later", async () => {
    let down = true;
    const fetch = vi.fn<AskDeps["fetch"]>(() =>
      down
        ? Promise.reject(new TypeError("Failed to fetch"))
        : Promise.resolve({ status: 200, json: () => Promise.resolve({ order: null }) }),
    );
    const one = asker({ fetch });
    await one.ask();
    down = false;
    await one.ask();
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(alarm).not.toHaveBeenCalled();
  });

  it.each([
    ["for a league it didn't ask about", order("999")],
    ["with no word that it is this computer's", { ...order(), taker: undefined }],
    ["with a number that isn't one", { ...order(), id: "../../account" }],
  ])("for an order %s", async (_what, given) => {
    says = [{ order: given, again: 300 }];
    await asker().ask();
    expect(set).not.toHaveBeenCalled();
    expect(asked).toHaveLength(1);
  });
});
