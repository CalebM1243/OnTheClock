import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { beforeAll, afterEach, describe, expect, it, vi } from "vitest";

import type {
  DraftSnapshot,
  AvailabilityReport,
  DraftContext,
  ServedAdvice,
  SheetPlayer,
} from "../src/core/api.gen";
import type { PlayerTag } from "../src/core/tags";
import { CheatSheetApp, readAtLine, Sheet } from "../src/cheatsheet/CheatSheetApp";
import { DEFAULT_SETUP, loadSetup, saveSetup } from "../src/site/league-setup";
import { loadReady } from "../src/site/ready";
import {
  cleanSettings,
  cleanSlots,
  ESPN_DEFAULTS,
  ESPN_SLOTS,
  startersIn,
} from "../src/cheatsheet/settings";
import {
  loadBoard,
  loadSheetFromSettings,
  loadSleeperSheet,
  type Server,
  type SheetFetch,
} from "../src/cheatsheet/load";
import {
  adpChance,
  myPickNumbers,
  picksToCome,
  rowsOf,
  sameRows,
  shownPerPosition,
  tiersByPosition,
  tiersOf,
  turnsOf,
  windowsOf,
  type Row,
} from "../src/cheatsheet/sheet";

import sheetFixture from "./fixtures/sheet-12x16.json";
import { loadLeagueForm } from "../src/site/league-form-later";

// What "Change" opens is a script of its own: here before the page is drawn.
beforeAll(async () => void (await loadLeagueForm()));

afterEach(cleanup);

const TOKEN = "cheat-token-0123456789";
const DRAFT = "1180208371531350016";

function context(extra: Record<string, unknown> = {}, settings: Record<string, unknown> = {}) {
  return {
    season: "2027",
    settings: { teams: 4, rounds: 4, draftType: "snake", reversalRound: 0, ...settings },
    slotToManagerId: { "1": "m1", "2": "m2", "3": "m3", "4": "m4" },
    tradedPicks: [],
    managers: [
      { platformId: "m1", teamName: "Alpha", displayName: "a" },
      { platformId: "m3", teamName: null, displayName: "Cee" },
    ],
    roster: { slots: { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, K: 1, DEF: 1 }, positionLimits: {} },
    ...extra,
  } as unknown as DraftContext;
}

function row(id: string, position: Row["position"], value: number, adp: number | null = null): Row {
  return {
    adp,
    id,
    name: id,
    position,
    team: "KC",
    value,
    points: value * 2,
    price: null,
    bidUpTo: null,
  };
}

describe("pick numbers", () => {
  it("snakes back and forth", () => {
    const picks = myPickNumbers(context(), 3).map((p) => p.pickNo);
    expect(picks).toEqual([3, 6, 11, 14]);
  });
  it("is the same column every round in a linear draft", () => {
    const picks = myPickNumbers(context({}, { draftType: "linear" }), 3).map((p) => p.pickNo);
    expect(picks).toEqual([3, 7, 11, 15]);
  });
  it("repeats round two in a third-round-reversal draft", () => {
    const picks = myPickNumbers(context({}, { reversalRound: 3 }), 1).map((p) => p.pickNo);
    expect(picks).toEqual([1, 8, 12, 13]);
  });
  it("leaves out traded-away picks and adds picks traded in", () => {
    const traded = [
      { round: 1, originalManagerId: "m3", ownerManagerId: "m1" },
      { round: 2, originalManagerId: "m1", ownerManagerId: "m2" },
    ];
    const ctx = context({ tradedPicks: traded });
    expect(myPickNumbers(ctx, 1).map((p) => p.pickNo)).toEqual([1, 3, 9, 16]);
    expect(myPickNumbers(ctx, 3).map((p) => p.pickNo)).toEqual([6, 11, 14]);
  });
  it("has none in an auction or for a slot off the board", () => {
    expect(myPickNumbers(context({}, { draftType: "auction" }), 1)).toEqual([]);
    expect(myPickNumbers(context(), 9)).toEqual([]);
    expect(myPickNumbers(context(), 5)).toEqual([]); // teams + 1
    expect(myPickNumbers(context(), 0)).toEqual([]);
    expect(myPickNumbers(context(), 4)).toHaveLength(4); // the last team has picks
  });
  it("reports round and place in the round", () => {
    expect(myPickNumbers(context(), 2)[1]).toEqual({ pickNo: 7, round: 2, roundPick: 3 });
  });
});

describe("picks still to come", () => {
  // Four teams, one keeper each in round 4: picks 13 to 16 are on the board already.
  const keptAt = [13, 14, 15, 16].map((pickNo) => ({ pickNo }));
  const board = (extra: Record<string, unknown>) =>
    ({
      context: context(),
      picks: keptAt,
      picksMade: 4,
      onTheClock: { pickNo: 1 },
      ...extra,
    }) as unknown as DraftSnapshot;
  const numbers = (extra: Record<string, unknown> = {}) =>
    picksToCome(board(extra), 1).map((p) => p.pickNo);

  it("keeps the first pick and drops the one a keeper used", () => {
    expect(numbers()).toEqual([1, 8, 9]);
  });

  it("drops picks before the one on the clock and picks already made", () => {
    const made = [1, 2, 3, 4, 5].map((pickNo) => ({ pickNo }));
    expect(numbers({ picks: made, picksMade: 5, onTheClock: { pickNo: 6 } })).toEqual([8, 9, 16]);
  });

  it("has every pick before anything is read, and none once the draft is over", () => {
    expect(numbers({ picks: undefined, onTheClock: null })).toEqual([1, 8, 9, 16]);
    expect(numbers({ onTheClock: null, status: "complete" })).toEqual([]);
  });
});

describe("tiers", () => {
  it("starts a tier where the value drops by a good share of the best", () => {
    const rows = [100, 98, 95, 70, 69, 40].map((v, i) => row(`p${i}`, "RB", v));
    const tiers = tiersOf(rows, 10);
    expect(tiers.map((t) => t.rows.length)).toEqual([3, 2, 1]);
    expect(tiers.map((t) => t.number)).toEqual([1, 2, 3]);
  });
  it("breaks at exactly the gap, and needs a point of drop when values are tiny", () => {
    const exact = tiersOf([row("a", "RB", 100), row("b", "RB", 92), row("c", "RB", 84.5)], 9);
    expect(exact.map((t) => t.rows.map((r) => r.id))).toEqual([["a"], ["b", "c"]]);
    const kickers = tiersOf([row("k1", "K", 5), row("k2", "K", 4.5), row("k3", "K", 3.5)], 9);
    expect(kickers.map((t) => t.rows.length)).toEqual([2, 1]); // 0.5 is no break, 1 is
  });
  it("shows only as many as asked and none for nothing", () => {
    const rows = [5, 4, 3].map((v, i) => row(`p${i}`, "QB", v));
    expect(tiersOf(rows, 2).flatMap((t) => t.rows)).toHaveLength(2);
    expect(tiersOf([], 5)).toEqual([]);
  });
  it("counts what the league starts, flex shared out, with a floor and a cap", () => {
    const counts = shownPerPosition(context());
    expect(counts.RB).toBe(Math.round(2.5 * 4 * 1.3));
    expect(counts.K).toBe(6);
    expect(counts.TE).toBe(6);
    expect(shownPerPosition(context({ roster: { slots: { QB: 1 }, positionLimits: {} } })).RB).toBe(
      0,
    );
    expect(shownPerPosition(context({}, { teams: 32 })).WR).toBe(30);
    expect(shownPerPosition(context({}, { teams: 32 })).K).toBe(6);
    expect(shownPerPosition(context({}, { teams: 32 })).DEF).toBe(6);
  });
  it("counts a superflex spot for the quarterbacks", () => {
    const roster = { slots: { QB: 1, SUPER_FLEX: 1, RB: 2, WR: 2, TE: 1 }, positionLimits: {} };
    const counts = shownPerPosition(context({ roster }, { teams: 10 }));
    expect(counts.QB).toBe(Math.round(2 * 10 * 1.3));
    expect(counts.RB).toBe(Math.round(2 * 10 * 1.3)); // not again for the running backs
    expect(counts.K).toBe(0);
  });
  it("keeps injured-reserve players out of the tiers and lists them apart", () => {
    const rows = [
      { ...row("hurt", "QB", 50), injury: "IR" },
      { ...row("maybe", "QB", 40), injury: "Questionable" },
      row("well", "QB", 30),
    ];
    const qb = tiersByPosition(rows, context())[0];
    expect(qb?.tiers.flatMap((t) => t.rows.map((r) => r.id))).toEqual(["maybe", "well"]);
    expect(qb?.out.map((r) => r.id)).toEqual(["hurt"]);
  });
  it("handles a position that is all injured, none injured, and any case", () => {
    const allHurt = tiersByPosition(
      [
        { ...row("a", "QB", 50), injury: "ir" },
        { ...row("b", "QB", 40), injury: " OUT " },
      ],
      context(),
    )[0];
    expect(allHurt?.tiers).toEqual([]);
    expect(allHurt?.out.map((r) => r.id)).toEqual(["a", "b"]);
    const noneHurt = tiersByPosition(
      [row("c", "QB", 50), { ...row("d", "QB", 40), injury: "Sus" }],
      context(),
    )[0];
    expect(noneHurt?.out).toEqual([]);
    expect(noneHurt?.tiers.flatMap((t) => t.rows.map((r) => r.id))).toEqual(["c", "d"]); // suspended stays
  });
  it("keeps an injured player in the tiers when the projections stand in", () => {
    const rows = [{ ...row("hurt", "QB", 50), injury: "IR" }, row("well", "QB", 30)];
    const qb = tiersByPosition(rows, context(), true)[0];
    expect(qb?.tiers.flatMap((t) => t.rows.map((r) => r.id))).toEqual(["hurt", "well"]);
    expect(qb?.out).toEqual([]);
  });
  it("makes a block per position the league starts", () => {
    const rows = [row("a", "QB", 5), row("b", "RB", 5), row("c", "K", 1)];
    const groups = tiersByPosition(rows, context());
    expect(groups.map((g) => g.position)).toEqual(["QB", "RB", "WR", "TE", "K", "DEF"]);
    expect(groups[0]?.tiers[0]?.rows[0]?.id).toBe("a");
  });
});

function report(): AvailabilityReport {
  const odds = (playerId: string, adp: number, p: [number, number | null, number | null]) => ({
    playerId,
    name: playerId,
    position: "RB",
    nflTeam: "KC",
    adp,
    pNext: p[0],
    pFollowing: p[1],
    pAfter: p[2],
  });
  return {
    nextPickNo: 3,
    followingPickNo: 6,
    afterPickNo: null,
    players: [
      odds("a", 3, [0.9, 0.1, null]),
      odds("b", 8, [0.3, 0.7, null]),
      odds("c", 40, [1, 1, null]),
    ],
  } as unknown as AvailabilityReport;
}

describe("windows", () => {
  const rows = [row("a", "RB", 90), row("b", "RB", 80), row("c", "RB", 10), row("z", "RB", 99)];
  const picks = [
    { pickNo: 3, round: 1, roundPick: 3 },
    { pickNo: 6, round: 2, roundPick: 2 },
    { pickNo: 30, round: 8, roundPick: 2 },
  ];
  const windows = windowsOf(picks, rows, report());
  it("uses the model's chances for the picks it covered", () => {
    expect(windows[0]?.basis).toBe("model");
    // "c" is there at every pick, so he can wait; "a" will be gone by the next one.
    expect(windows[0]?.targets.map((r) => r.id)).toEqual(["a"]);
    expect(windows[0]?.ifFalls.map((r) => r.id)).toEqual(["b"]);
    expect(windows[1]?.targets.map((r) => r.id)).toEqual(["b"]);
  });
  it("estimates later picks from ADP and ignores players it has no ADP for", () => {
    expect(windows[2]?.basis).toBe("adp");
    expect(windows[2]?.targets.map((r) => r.id)).toEqual(["c"]);
    expect(windows.flatMap((w) => w.targets).some((r) => r.id === "z")).toBe(false);
  });
  it("has no windows without predictions or any ADP", () => {
    expect(windowsOf(picks, rows, null)).toEqual([]);
  });
  it("uses the board's ADP when there are no predictions", () => {
    const board = [row("a", "RB", 90, 2), row("b", "RB", 80, 40)];
    const windows = windowsOf(picks, board, null);
    expect(windows.map((w) => w.basis)).toEqual(["adp", "adp", "adp"]);
    expect(windows[0]?.targets).toEqual([]); // "b" lasts to the next pick
    expect(windows[0]?.ifFalls.map((r) => r.id)).toEqual(["a"]);
    expect(windows[2]?.targets.map((r) => r.id)).toEqual(["b"]); // the last pick: now or never
  });
  it("uses the third modelled pick and cuts at exactly a half and 0.12", () => {
    const third = {
      nextPickNo: 1,
      followingPickNo: 2,
      afterPickNo: 3,
      players: [
        { playerId: "h", adp: 1, pNext: 0.5, pFollowing: 0.12, pAfter: 0.11 },
        { playerId: "l", adp: 1, pNext: 0.49, pFollowing: 0.119, pAfter: 0.6 },
      ],
    } as unknown as AvailabilityReport;
    const both = [row("h", "WR", 50), row("l", "WR", 40)];
    const w = windowsOf(
      [1, 2, 3].map((n) => ({ pickNo: n, round: n, roundPick: 1 })),
      both,
      third,
    );
    expect(w.map((x) => x.basis)).toEqual(["model", "model", "model"]);
    expect(w[0]?.targets.map((r) => r.id)).toEqual(["h"]);
    expect(w[0]?.ifFalls.map((r) => r.id)).toEqual(["l"]);
    expect(w[1]?.targets).toEqual([]);
    expect(w[1]?.ifFalls.map((r) => r.id)).toEqual(["h"]);
    expect(w[2]?.targets.map((r) => r.id)).toEqual(["l"]);
    expect(w[2]?.ifFalls).toEqual([]);
  });
  it("adp chance falls as the pick comes later than the player's ADP", () => {
    expect(adpChance(40, 10)).toBeGreaterThan(0.9);
    expect(adpChance(10, 40)).toBeLessThan(0.1);
    expect(adpChance(20, 20)).toBeCloseTo(0.5);
    expect(adpChance(5, 6)).toBeGreaterThan(adpChance(5, 12));
    // Early picks keep a spread of two picks (12% of pick 3 would be far tighter).
    expect(adpChance(5, 3)).toBeCloseTo(1 / (1 + Math.exp(-1)));
    expect(adpChance(60, 50)).toBeCloseTo(1 / (1 + Math.exp(-10 / 6)));
  });
});

describe("rows", () => {
  it("reads an auction's prices and a snake's values", () => {
    const auction = {
      advice: {
        advice: { options: [] },
        auction: {
          options: [
            {
              playerId: "x",
              name: "X",
              position: "WR",
              nflTeam: "SF",
              points: 200,
              gain: 50,
              price: 30,
              bidUpTo: 36,
              worth: 36,
            },
          ],
        },
      },
    } as unknown as ServedAdvice;
    expect(rowsOf(auction)[0]).toMatchObject({ id: "x", price: 30, bidUpTo: 36, value: 50 });
    const snake = {
      advice: {
        auction: null,
        advice: {
          options: [
            {
              playerId: "y",
              name: "Y",
              position: "RB",
              nflTeam: null,
              points: 150,
              value: null,
              teamValue: 12,
            },
          ],
        },
      },
    } as unknown as ServedAdvice;
    expect(rowsOf(snake)[0]).toMatchObject({ id: "y", value: 12, price: null });
    const valued = {
      advice: {
        auction: null,
        advice: {
          options: [
            {
              playerId: "v",
              name: "V",
              position: "WR",
              nflTeam: null,
              points: 150,
              value: 30,
              teamValue: 12,
            },
          ],
        },
      },
    } as unknown as ServedAdvice;
    expect(rowsOf(valued)[0]?.value).toBe(30);
  });
  it("takes the whole board when sent, with an auction's prices where it has them", () => {
    const board = [
      { playerId: "x", name: "X", position: "WR", nflTeam: "SF", points: 200, value: 50, adp: 3 },
      { playerId: "k", name: "K", position: "K", nflTeam: "SF", points: 140, value: 9, adp: null },
      {
        playerId: "q",
        name: "Q",
        position: "QB",
        nflTeam: null,
        points: 300,
        value: 4,
        adp: 90,
        price: 7,
        bidUpTo: 2,
      },
    ] as unknown as SheetPlayer[];
    const auction = {
      advice: {
        advice: { options: [] },
        auction: { options: [{ playerId: "x", price: 30, bidUpTo: 36 }] },
      },
    } as unknown as ServedAdvice;
    expect(rowsOf(auction, board)).toEqual([
      {
        id: "x",
        name: "X",
        position: "WR",
        team: "SF",
        value: 50,
        points: 200,
        price: 30,
        bidUpTo: 36,
        adp: 3,
        injury: null,
      },
      {
        id: "k",
        name: "K",
        position: "K",
        team: "SF",
        value: 9,
        points: 140,
        price: null,
        bidUpTo: null,
        adp: null,
        injury: null,
      },
      {
        id: "q",
        name: "Q",
        position: "QB",
        team: null,
        value: 4,
        points: 300,
        price: 7,
        bidUpTo: 2,
        adp: 90,
        injury: null,
      },
    ]);
  });
});

type Reply = { status: number; body?: unknown; retry?: string };

function fetcher(replies: Record<string, Reply[]>) {
  const calls: string[] = [];
  const fn: SheetFetch = (url, init) => {
    calls.push(url);
    expect(init.credentials).toBe("same-origin");
    const key = Object.keys(replies).find((k) => url.includes(k)) ?? "";
    const list = replies[key] ?? [];
    const reply = list.length > 1 ? list.shift() : list[0];
    if (reply === undefined) return Promise.reject(new Error("offline"));
    return Promise.resolve({
      status: reply.status,
      json: () => Promise.resolve(reply.body ?? {}),
      headers: { get: () => reply.retry ?? null },
    });
  };
  return { fn, calls };
}

const server = (fn: SheetFetch, extra: Partial<Server> = {}): Server => ({
  fetch: fn,
  baseUrl: "https://otc.example",
  token: TOKEN,
  sleep: () => Promise.resolve(),
  ...extra,
});

describe("loading", () => {
  it("reads the board", async () => {
    const { fn } = fetcher({ "/live": [{ status: 200, body: { snapshot: { version: 1 } } }] });
    expect(await loadBoard(server(fn), DRAFT)).toEqual({ kind: "ok", value: { version: 1 } });
  });
  const SHEET_BODY = { snapshot: {}, advice: {}, board: [] };
  it("waits while the server says it is not ready, then gives up", async () => {
    const sleeps: number[] = [];
    const sleep = (ms: number) => {
      sleeps.push(ms);
      return Promise.resolve();
    };
    const ok = fetcher({
      "/sheet": [
        { status: 503, retry: "3" },
        { status: 503, retry: "600" },
        { status: 503, retry: "-4" },
        { status: 503, retry: "soon" },
        { status: 503, retry: "0" },
        { status: 200, body: SHEET_BODY },
      ],
    });
    expect((await loadSleeperSheet(server(ok.fn, { sleep }), DRAFT, 2)).kind).toBe("ok");
    // As asked, at most 10 s, and 2 s for a wait that is no number of seconds.
    expect(sleeps).toEqual([3000, 10_000, 2000, 2000, 2000]); // "0" is no instant retry
    const never = fetcher({ "/sheet": [{ status: 503, body: { detail: "busy" } }] });
    const answer = await loadSleeperSheet(server(never.fn, { sleep }), DRAFT, 2);
    expect(answer).toEqual({ kind: "problem", message: "busy" });
    expect(never.calls).toHaveLength(6);
  });
  it("asks for a key, and never sends it to a server that isn't https", async () => {
    const denied = fetcher({ "/live": [{ status: 401 }] });
    expect(await loadBoard(server(denied.fn), DRAFT)).toEqual({
      kind: "needs-key",
      wrongKey: true,
    });
    expect(
      await loadBoard(server(denied.fn, { baseUrl: "http://otc.example" }), DRAFT),
    ).toMatchObject({ kind: "problem" });
    const headers: Record<string, string>[] = [];
    const seen: SheetFetch = (_url, init) => {
      headers.push(init.headers);
      return Promise.resolve({ status: 200, json: () => Promise.resolve(SHEET_BODY) });
    };
    await loadSleeperSheet(server(seen, { baseUrl: "http://otc.example" }), DRAFT, 1);
    await loadSheetFromSettings(server(seen, { baseUrl: "http://otc.example" }), ESPN_DEFAULTS);
    await loadSleeperSheet(server(seen), DRAFT, 1);
    expect(headers[0]?.Authorization).toBeUndefined();
    expect(headers[1]?.Authorization).toBeUndefined();
    expect(headers[2]?.Authorization).toBe(`Bearer ${TOKEN}`);
    expect(headers[1]?.["Content-Type"]).toBe("application/json");
    expect(headers[2]?.["Content-Type"]).toBeUndefined();
  });
  it("says so when the server can't be reached or answers nonsense", async () => {
    const down = fetcher({});
    expect(await loadBoard(server(down.fn), DRAFT)).toMatchObject({
      kind: "problem",
      message: expect.stringContaining("connect"),
    });
    const odd = fetcher({ "/live": [{ status: 200, body: [] }], "/sheet": [{ status: 404 }] });
    expect(await loadBoard(server(odd.fn), DRAFT)).toMatchObject({ kind: "problem" });
    expect(await loadSleeperSheet(server(odd.fn), DRAFT, 1)).toMatchObject({
      kind: "problem",
      message: expect.stringContaining("can't find"),
    });
    const partial = fetcher({ "/sheet": [{ status: 200, body: { snapshot: {}, advice: {} } }] });
    expect(await loadSleeperSheet(server(partial.fn), DRAFT, 1)).toMatchObject({
      kind: "problem",
      message: expect.stringContaining("went wrong"),
    });
    const failed = fetcher({ "/sheet": [{ status: 500, body: "<html>" }] });
    expect(await loadSleeperSheet(server(failed.fn), DRAFT, 1)).toEqual({
      kind: "problem",
      message: "Something went wrong on our side. Try again in a minute. (500)",
    });
  });
});

function memory() {
  const data = new Map<string, string>();
  return {
    getItem: (k: string) => data.get(k) ?? null,
    setItem: (k: string, v: string) => void data.set(k, v),
  };
}

describe("the page", () => {
  const snapshot = { version: 1, picksMade: 0, context: context() };
  const advice = {
    advice: {
      auction: null,
      advice: {
        options: [
          {
            playerId: "a",
            name: "Alpha Back",
            position: "RB",
            nflTeam: "KC",
            points: 300,
            value: 90,
            teamValue: 90,
          },
          {
            playerId: "q",
            name: "Quinn Arm",
            position: "QB",
            nflTeam: "BUF",
            points: 350,
            value: 40,
            teamValue: 40,
          },
        ],
      },
    },
    projections: {},
  };
  const replies = () => ({
    "/live": [{ status: 200, body: { snapshot } }],
    "/sheet": [
      {
        status: 200,
        body: { snapshot, advice, availability: report(), noOddsBecause: null, board: [] },
      },
    ],
  });

  it("counts the defender rounds it leaves to the reader", () => {
    const made = {
      slot: 3,
      defenders: 11,
      sheet: {
        snapshot: { ...snapshot, context: context() },
        advice,
        availability: report(),
        noOddsBecause: null,
        board: [],
      },
    } as unknown as Parameters<typeof Sheet>[0]["made"];
    render(<Sheet made={made} />);
    const sheet = screen.getByRole("article", { name: "Draft cheat sheet" });
    expect(sheet.textContent).toContain("15 rounds: 4 here, 11 for your defenders");
    expect(sheet.textContent).toContain("Pick your 11 defenders yourself.");
  });

  it("says what an auction keeps for defenders, and bids the live draft's most", () => {
    const made = {
      slot: 3,
      defenders: 7,
      sheet: {
        snapshot: { ...snapshot, context: context() },
        advice: {
          ...advice,
          advice: { ...advice.advice, auction: { budgetLeft: 193, maxBid: 179, options: [] } },
        },
        availability: report(),
        noOddsBecause: null,
        board: [],
      },
    } as unknown as Parameters<typeof Sheet>[0]["made"];
    render(<Sheet made={made} />);
    const sheet = screen.getByRole("article", { name: "Draft cheat sheet" });
    expect(sheet.textContent).toContain(
      "$200 to spend, $7 of it kept for your defenders, no bid above $179",
    );
    expect(sheet.textContent).toContain("This sheet keeps $7 for them, $1 each.");
    expect(sheet.textContent).not.toContain("middle rounds");
  });

  it("prints a rookie draft's sheet: its rounds, your picks and one list by place", () => {
    const made = {
      slot: 3,
      rookie: { id: "900", rounds: 4, picks: [3, 14] },
      sheet: {
        snapshot: { ...snapshot, context: context() },
        advice,
        availability: report(),
        noOddsBecause: null,
        board: [],
      },
    } as unknown as Parameters<typeof Sheet>[0]["made"];
    render(<Sheet made={made} />);
    const sheet = screen.getByRole("article", { name: "Draft cheat sheet" });
    expect(sheet.textContent).toContain("4 rounds, rookies only");
    expect(sheet.textContent).toMatch(/Your picks: 1\.03, /);
    expect(screen.getByRole("heading", { level: 2 }).textContent).not.toContain("pick");
    expect(screen.getByRole("heading", { name: "By place" }).parentElement?.textContent).toMatch(
      /1Alpha Back KC RB2Quinn Arm BUF QB/,
    );
    // No odds from full drafts, and nothing said about them.
    expect(sheet.querySelector("table")).toBeNull();
    expect(sheet.textContent).not.toContain("who lasts");
  });

  it("titles a sheet with the drafter and the pick, and can jump by position", () => {
    const made = {
      slot: 3,
      sheet: {
        snapshot: { ...snapshot, context: context() },
        advice,
        availability: report(),
        noOddsBecause: null,
        board: [],
      },
    } as unknown as Parameters<typeof Sheet>[0]["made"];
    render(<Sheet made={made} />);
    expect(screen.getByRole("heading", { level: 2 }).textContent).toBe("Cee, pick 3");
    const nav = screen.getByRole("navigation", { name: "Jump to" });
    const links = [...nav.querySelectorAll("a")].map((a) => a.getAttribute("href"));
    expect(links).toContain("#cs-QB");
    for (const href of links) expect(document.querySelector(href as string)).toBeTruthy();
  });

  it("goes from a draft link to a sheet", async () => {
    const { fn, calls } = fetcher(replies());
    const print = vi.fn();
    vi.stubGlobal("print", print);
    render(<CheatSheetApp serverUrl="https://otc.example" storage={memory()} fetch={fn} />);
    fireEvent.click(screen.getByText("A Sleeper draft"));
    fireEvent.input(screen.getByLabelText("Sleeper draft link or ID"), {
      target: { value: `https://sleeper.com/draft/nfl/${DRAFT}` },
    });
    fireEvent.click(screen.getByText("Find the teams"));
    await screen.findByLabelText("Your team");
    expect(screen.getByText("1. Alpha")).toBeTruthy();
    expect(screen.getByText("3. Cee")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Your team"), { target: { value: "3" } });
    screen.getByText("Make my sheet").focus();
    fireEvent.click(screen.getByText("Make my sheet"));
    await screen.findByLabelText("Draft cheat sheet");
    await waitFor(() => expect(document.activeElement?.tagName).toBe("H1"));
    expect(screen.getAllByText("Alpha Back")[0]).toBeTruthy();
    expect(screen.getAllByText("Quinn Arm")[0]).toBeTruthy();
    expect(calls.some((c) => c.includes("slot=3"))).toBe(true);
    expect(screen.getByText("3.03", { exact: false })).toBeTruthy();
    fireEvent.click(screen.getByText("Print or save as PDF"));
    expect(print).toHaveBeenCalled();
    vi.unstubAllGlobals();
  });

  it("says when the windows are ADP only because there are no predictions", async () => {
    const board = [
      {
        playerId: "a",
        name: "Alpha Back",
        position: "RB",
        nflTeam: "KC",
        points: 300,
        value: 90,
        adp: 2,
      },
    ];
    const body = {
      snapshot,
      advice,
      availability: null,
      noOddsBecause: "models are not loaded",
      board,
    };
    const { fn } = fetcher({
      "/live": [{ status: 200, body: { snapshot } }],
      "/sheet": [{ status: 200, body }],
    });
    render(<CheatSheetApp serverUrl="https://otc.example" storage={memory()} fetch={fn} />);
    fireEvent.click(screen.getByText("A Sleeper draft"));
    fireEvent.input(screen.getByLabelText("Sleeper draft link or ID"), {
      target: { value: DRAFT },
    });
    fireEvent.click(screen.getByText("Find the teams"));
    fireEvent.click(await screen.findByText("Make my sheet"));
    await screen.findByLabelText("Draft cheat sheet");
    expect(
      screen.getByText("No pick predictions (models are not loaded)", { exact: false }),
    ).toBeTruthy();
    expect(screen.getAllByRole("img", { name: "rougher guess" }).length).toBeGreaterThan(0);
    // Every pick has the dot, and the line above says why: no key.
    expect(screen.queryByText(/Later picks go by/)).toBeNull();
  });

  it("refuses text that is not a draft and shows a server problem", async () => {
    const { fn } = fetcher({ "/live": [{ status: 404 }] });
    render(<CheatSheetApp serverUrl="https://otc.example" storage={memory()} fetch={fn} />);
    fireEvent.click(screen.getByText("A Sleeper draft"));
    fireEvent.input(screen.getByLabelText("Sleeper draft link or ID"), {
      target: { value: "nope" },
    });
    fireEvent.click(screen.getByText("Find the teams"));
    expect((await screen.findByRole("alert")).textContent).toContain("isn't a Sleeper draft");
    fireEvent.input(screen.getByLabelText("Sleeper draft link or ID"), {
      target: { value: DRAFT },
    });
    fireEvent.click(screen.getByText("Find the teams"));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("can't find"));
  });

  it("asks for the key when the server wants one", async () => {
    const { fn } = fetcher({ "/live": [{ status: 401 }] });
    const store = memory();
    render(<CheatSheetApp serverUrl="https://otc.example" storage={store} fetch={fn} />);
    fireEvent.click(screen.getByText("A Sleeper draft"));
    fireEvent.input(screen.getByLabelText("Sleeper draft link or ID"), {
      target: { value: DRAFT },
    });
    fireEvent.click(screen.getByText("Find the teams"));
    fireEvent.input(await screen.findByLabelText("Access key"), { target: { value: TOKEN } });
    fireEvent.click(screen.getByRole("button", { name: "Use this key" }));
    await waitFor(() => expect(store.getItem("ontheclock.dashboard.v1")).toContain(TOKEN));
  });
});

describe("league settings", () => {
  it("keeps a lineup in range, and falls back to ESPN's when it has no starters", () => {
    expect(cleanSlots({ QB: 2, RB: 0, WR: 11, BN: 31, DL: 2 })).toEqual({ QB: 2 });
    expect(cleanSlots({ BN: 5 })).toEqual(ESPN_SLOTS);
    expect(cleanSlots({ QB: 10, RB: 10, WR: 1 })).toEqual(ESPN_SLOTS); // 21 starters
    expect(cleanSlots({ QB: 10, RB: 10 })).toEqual({ QB: 10, RB: 10 });
    expect(cleanSlots("x")).toEqual(ESPN_SLOTS);
    expect(startersIn({ QB: 1, RB: 2, BN: 9 })).toBe(3);
  });
  it("keeps what is in range and drops the rest", () => {
    expect(cleanSettings(null)).toEqual(ESPN_DEFAULTS);
    const kept = cleanSettings({
      ...ESPN_DEFAULTS,
      teams: 12,
      slot: 11,
      lineup: "sf",
      tePremium: 0.5,
    });
    expect(kept).toMatchObject({ teams: 12, slot: 11, lineup: "sf", tePremium: 0.5 });
    const odd = cleanSettings({
      teams: 99,
      slot: 14,
      lineup: "3qb",
      bench: -1,
      tePremium: 9,
      kicker: "x",
      platform: "yahoo",
    });
    expect(odd).toMatchObject({
      teams: 10,
      slot: 10,
      lineup: "1qb",
      bench: 7,
      tePremium: 0,
      kicker: true,
      platform: "espn",
    });
    expect(cleanSettings({ teams: 8, slot: 2.5 }).slot).toBe(1);
  });
});

describe("the page from league settings", () => {
  const auctionSnapshot = {
    version: 1,
    picksMade: 0,
    context: context({}, { draftType: "auction", teams: 4 }),
  };
  const auctionAdvice = {
    advice: {
      advice: { options: [] },
      auction: {
        budgetLeft: 200,
        maxBid: 185,
        options: [
          {
            playerId: "x",
            name: "Xavier Wide",
            position: "WR",
            nflTeam: "SF",
            points: 250,
            gain: 60,
            price: 42,
            bidUpTo: 51,
            worth: 51,
          },
        ],
      },
    },
    projections: {},
  };

  it("posts the settings and prints an auction's prices", async () => {
    const sent: { url: string; body: string | undefined; method: string | undefined }[] = [];
    const fn: SheetFetch = (url, init) => {
      sent.push({ url, body: init.body, method: init.method });
      const body = {
        snapshot: auctionSnapshot,
        advice: auctionAdvice,
        availability: null,
        noOddsBecause: "auction drafts are not predicted yet",
        board: [],
      };
      return Promise.resolve({ status: 200, json: () => Promise.resolve(body) });
    };
    const store = memory();
    render(<CheatSheetApp serverUrl="https://otc.example" storage={store} fetch={fn} />);
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    fireEvent.change(screen.getByLabelText("Draft type"), { target: { value: "auction" } });
    fireEvent.input(screen.getByLabelText("Teams"), { target: { value: "12" } });
    fireEvent.input(screen.getByLabelText("Your draft spot"), { target: { value: "4" } });
    fireEvent.change(screen.getByLabelText("Scoring"), { target: { value: "half" } });
    fireEvent.input(screen.getByLabelText("Superflex (OP)"), { target: { value: "1" } });
    fireEvent.input(screen.getByLabelText("K"), { target: { value: "0" } });
    fireEvent.change(screen.getByLabelText("Your league is on"), { target: { value: "sleeper" } });
    fireEvent.input(screen.getByLabelText("Flex spots"), { target: { value: "2" } });
    fireEvent.input(screen.getByLabelText("Bench"), { target: { value: "6" } });
    fireEvent.input(screen.getByLabelText("TE premium"), { target: { value: "0.5" } });
    fireEvent.click(screen.getByText("Make my sheet"));
    await screen.findByLabelText("Draft cheat sheet");
    const posted = sent.find((call) => call.method === "POST");
    expect(posted?.url).toBe("https://otc.example/api/v1/sheet?own_calls=true");
    expect(JSON.parse(posted?.body ?? "{}")).toEqual({
      ...ESPN_DEFAULTS,
      lineup: "sf",
      bench: 6,
      flex: 2,
      kicker: false,
      platform: "sleeper",
      teams: 12,
      scoring: "half",
      tePremium: 0.5,
      auction: true,
      slot: 4,
      slots: { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 2, SUPER_FLEX: 1, DEF: 1, BN: 6 },
    });
    expect(loadSetup(store).teams).toBe(12);
    expect(screen.getByText("Xavier Wide")).toBeTruthy();
    expect(screen.getByText("$42–$51", { exact: false })).toBeTruthy();
    expect(screen.getByText("$200 to spend", { exact: false })).toBeTruthy();
    expect(screen.queryByText("Your picks: who should still be there")).toBeNull();
    fireEvent.click(screen.getByText("Change settings"));
    expect(await screen.findByText("12 teams · half PPR · superflex · auction")).toBeTruthy();
  });

  it("keeps what the sheet was printed for, only for a league that was chosen", async () => {
    const puts: string[] = [];
    const fn: SheetFetch = (url, init) => {
      if (url.includes("/prep-done/") && (init as { method?: string }).method === "PUT") {
        puts.push(url);
      }
      return Promise.resolve({
        status: 200,
        json: () =>
          Promise.resolve({
            snapshot: auctionSnapshot,
            advice: auctionAdvice,
            availability: null,
            noOddsBecause: "auction drafts are not predicted yet",
            board: [],
          }),
      });
    };
    vi.stubGlobal("print", vi.fn());
    const printFor = async (store: ReturnType<typeof memory>): Promise<void> => {
      render(<CheatSheetApp serverUrl="https://otc.example" storage={store} fetch={fn} />);
      // A league that was read makes its own sheet; a typed one waits for the press.
      if (loadSetup(store).source.kind === "typed") {
        fireEvent.click(screen.getByText("Make my sheet"));
      }
      await screen.findByLabelText("Draft cheat sheet");
      fireEvent.click(screen.getByText("Print or save as PDF"));
      cleanup();
    };
    const typed = memory();
    await printFor(typed);
    expect(loadReady(typed).printed).toEqual({});
    expect(puts).toEqual([]);
    const chosen = memory();
    saveSetup(chosen, {
      ...loadSetup(chosen),
      source: { kind: "espn", id: "111" },
      teams: 12,
      slot: 7,
      scoring: "half",
    });
    await printFor(chosen);
    expect(loadReady(chosen).printed["espn:111"]).toMatchObject({
      spot: 7,
      teams: 12,
      scoring: "half",
      auction: false,
      lineup: "1qb",
    });
    // And the account is told, so other devices tick it too (#2979).
    expect(puts).toEqual(["https://otc.example/api/v1/prep-done/espn%3A111"]);
    vi.unstubAllGlobals();
  });

  it("offers the ESPN league the extension read, and won't send a lineup with no starters", async () => {
    const kept = [
      {
        leagueId: "123456",
        season: 2026,
        readAt: "2026-12-01T00:00:00Z",
        teams: 12,
        slots: { QB: 1, RB: 2, WR: 3, TE: 1, FLEX: 1, DEF: 1, K: 1, BN: 6 },
      },
    ];
    const posts: string[] = [];
    const fn: SheetFetch = (url, init) => {
      if (init.method === "POST") posts.push(init.body ?? "");
      if (url.endsWith("/api/v1/espn/leagues")) {
        return Promise.resolve({ status: 200, json: () => Promise.resolve(kept) });
      }
      return Promise.resolve({ status: 409, json: () => Promise.resolve({ detail: "later" }) });
    };
    render(<CheatSheetApp serverUrl="https://otc.example" storage={memory()} fetch={fn} />);
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    fireEvent.click(await screen.findByText("Use ESPN league 123456", { exact: false }));
    expect(screen.getByLabelText<HTMLInputElement>("Teams").value).toBe("12");
    expect(screen.getByLabelText<HTMLInputElement>("WR").value).toBe("3");
    for (const slot of ["QB", "RB", "WR", "TE", "Flex (RB/WR/TE)", "D/ST", "K"]) {
      fireEvent.input(screen.getByLabelText(slot), { target: { value: "0" } });
    }
    const make = screen.getByText<HTMLButtonElement>("Make my sheet");
    expect(make.disabled).toBe(true);
    expect(screen.getByText("0 starters: use 1 to 20", { exact: false })).toBeTruthy();
    fireEvent.submit(make.closest("form") as HTMLFormElement);
    expect(posts).toEqual([]);
    fireEvent.input(screen.getByLabelText("QB"), { target: { value: "1" } });
    fireEvent.click(screen.getByText("Make my sheet"));
    await screen.findByRole("alert");
    expect(JSON.parse(posts[0] ?? "{}")).toMatchObject({ teams: 12, slots: { QB: 1, BN: 6 } });
  });

  it("shows the server's reason when there is no sheet", async () => {
    const fn: SheetFetch = () =>
      Promise.resolve({
        status: 409,
        json: () => Promise.resolve({ detail: "no projections yet" }),
      });
    render(<CheatSheetApp serverUrl="https://otc.example" storage={memory()} fetch={fn} />);
    fireEvent.click(screen.getByText("Make my sheet"));
    expect((await screen.findByRole("alert")).textContent).toContain("no projections yet");
  });
});

describe("when the numbers were read", () => {
  it("prints the date in the given time zone, with the reminder", () => {
    expect(readAtLine("2027-08-28T14:14:00Z", "America/Chicago")).toBe(
      "Player numbers read Sat, Aug 28, 2027, 9:14 AM. Print again on draft day.",
    );
  });
  it("says it isn't known for null, missing or text that isn't a date", () => {
    for (const bad of [null, undefined, "", "last Tuesday"]) {
      const line = readAtLine(bad, "America/Chicago");
      expect(line).toBe(
        "It isn't known when these player numbers were read. Print again on draft day.",
      );
      expect(line).not.toContain("Invalid");
    }
  });

  const snapshot = { version: 1, picksMade: 0, context: context() };
  const served = (projections: Record<string, unknown>) => ({
    advice: { auction: null, advice: { options: [] }, rosterWithoutProjection: [] },
    projections,
  });
  const show = (projections: Record<string, unknown>) =>
    render(
      <Sheet
        made={
          {
            slot: 1,
            sheet: {
              snapshot,
              advice: served(projections),
              availability: null,
              noOddsBecause: null,
              board: [],
            },
          } as never
        }
      />,
    );

  it("shows the older date and 'read 7 days ago' on a week-old sheet", () => {
    show({ readAt: "2027-08-21T14:14:00Z", daysOld: 7 });
    expect(screen.getByText(/Player numbers read .*2027.*Print again on draft day\./)).toBeTruthy();
    expect(screen.getByText("These projections were read 7 days ago.")).toBeTruthy();
  });
  it("prints the unknown line when readAt is null", () => {
    show({ readAt: null });
    expect(screen.getByText(/isn't known when these player numbers were read/)).toBeTruthy();
    expect(screen.queryByText(/Invalid/)).toBeNull();
  });
  it("repeats the panel's expert-rank notes, used, unused or absent", () => {
    const used = show({
      readAt: null,
      expertRanks: { used: true, weight: 0.25, scraped: "2027-08-20", reason: null },
    });
    expect(
      screen.getByText("Projections: Sleeper 75%, FantasyPros expert ranks of 2027-08-20 25%."),
    ).toBeTruthy();
    used.unmount();
    const unused = show({
      readAt: null,
      expertRanks: { used: false, weight: 0, scraped: null, reason: "too old" },
    });
    expect(
      screen.getByText("FantasyPros expert ranks not used (too old): Sleeper's projections alone."),
    ).toBeTruthy();
    unused.unmount();
    show({ readAt: null });
    expect(screen.queryByText(/FantasyPros/)).toBeNull();
  });
});

describe("a draft spot that isn't known", () => {
  const snapshot = { version: 1, picksMade: 0, context: context() };
  const body = {
    snapshot,
    advice: { advice: { auction: null, advice: { options: [] } }, projections: {} },
    availability: null,
    noOddsBecause: null,
    board: [],
  };
  const fn: SheetFetch = () => Promise.resolve({ status: 200, json: () => Promise.resolve(body) });

  it("asks for it above the button, and the sheet says which pick is shown", async () => {
    const store = memory();
    saveSetup(store, { ...DEFAULT_SETUP, slot: 0 });
    render(<CheatSheetApp serverUrl="https://otc.example" storage={store} fetch={fn} />);
    expect(screen.getByLabelText<HTMLSelectElement>("Draft spot").value).toBe("0");
    fireEvent.click(screen.getByText("Make my sheet"));
    const sheet = await screen.findByLabelText("Draft cheat sheet");
    expect(sheet.querySelector("h2")?.textContent).toBe("Your league");
    expect(screen.getByRole("note").textContent).toBe("Shown for the 1st pick.");
    expect(screen.queryByText(/draft spot isn't/)).toBeNull();
  });

  it("is set from the list, kept, and can be taken back", async () => {
    const store = memory();
    saveSetup(store, { ...DEFAULT_SETUP, slot: 0 });
    render(<CheatSheetApp serverUrl="https://otc.example" storage={store} fetch={fn} />);
    fireEvent.change(screen.getByLabelText("Draft spot"), { target: { value: "3" } });
    expect(loadSetup(store).slot).toBe(3);
    fireEvent.change(screen.getByLabelText("Draft spot"), { target: { value: "0" } });
    expect(loadSetup(store).slot).toBe(0);
    fireEvent.change(screen.getByLabelText("Draft spot"), { target: { value: "3" } });
    fireEvent.click(screen.getByText("Make my sheet"));
    const sheet = await screen.findByLabelText("Draft cheat sheet");
    expect(sheet.querySelector("h2")?.textContent).toBe("Your league, pick 3");
  });

  it("can be chosen on the sheet, which is made again for it", async () => {
    const store = memory();
    saveSetup(store, { ...DEFAULT_SETUP, slot: 0 });
    render(<CheatSheetApp serverUrl="https://otc.example" storage={store} fetch={fn} />);
    fireEvent.click(screen.getByText("Make my sheet"));
    fireEvent.change(await screen.findByLabelText("Choose your spot"), { target: { value: "3" } });
    await waitFor(() =>
      expect(document.querySelector("h2")?.textContent).toBe("Your league, pick 3"),
    );
    expect(loadSetup(store).slot).toBe(3);
    expect(screen.queryByRole("note")).toBeNull();
  });

  it("takes the league's name from the League page's choice when the setup has none", async () => {
    const store = memory();
    saveSetup(store, {
      ...DEFAULT_SETUP,
      slot: 0,
      source: { kind: "sleeper", id: "1180208371531350016" },
    });
    const name = "The Forty Letter Long Sunday Crew Leagues";
    store.setItem(
      "ontheclock.league.v1",
      JSON.stringify({ leagueId: "1180208371531350016", username: "someone", name }),
    );
    render(<CheatSheetApp serverUrl="https://otc.example" storage={store} fetch={fn} />);
    fireEvent.click(screen.getByText("Make my sheet"));
    const sheet = await screen.findByLabelText("Draft cheat sheet");
    expect(sheet.querySelector("h2")?.textContent).toBe(name);
  });

  it("starts from the League page's league when no prep page has saved one, as the Board does", () => {
    const store = memory();
    const name = "Sunday Crew";
    store.setItem(
      "ontheclock.league.v1",
      JSON.stringify({ leagueId: "1180208371531350016", username: "someone", name }),
    );
    render(<CheatSheetApp serverUrl="https://otc.example" storage={store} fetch={fn} />);
    expect(screen.getByText(name)).toBeTruthy();
    // It stands in for this visit: nothing is saved by opening the page.
    expect(loadSetup(store).source).toEqual({ kind: "typed" });
  });

  it("says nothing when the spot is known", async () => {
    const store = memory();
    saveSetup(store, { ...DEFAULT_SETUP, slot: 3 });
    render(<CheatSheetApp serverUrl="https://otc.example" storage={store} fetch={fn} />);
    expect(screen.queryByLabelText("Draft spot")).toBeNull();
    fireEvent.click(screen.getByText("Make my sheet"));
    await screen.findByLabelText("Draft cheat sheet");
  });

  it("is not said for an auction, which has no spot", () => {
    const store = memory();
    saveSetup(store, { ...DEFAULT_SETUP, slot: 0, auction: true });
    render(<CheatSheetApp serverUrl="https://otc.example" storage={store} fetch={fn} />);
    expect(screen.queryByLabelText("Draft spot")).toBeNull();
  });
});

describe("with a league chosen", () => {
  const snapshot = {
    version: 1,
    picksMade: 0,
    context: context({}, { teams: 32 }),
  };
  const body = {
    snapshot,
    advice: { advice: { auction: null, advice: { options: [] } }, projections: {} },
    availability: null,
    noOddsBecause: null,
    board: [],
  };
  const sent: string[] = [];
  const fn: SheetFetch = (_url, init) => {
    if (init.method === "POST") sent.push(init.body ?? "");
    return Promise.resolve({ status: 200, json: () => Promise.resolve(body) });
  };
  const chosen = (extra: Record<string, unknown> = {}) => {
    const store = memory();
    saveSetup(store, {
      ...DEFAULT_SETUP,
      settingsRead: true,
      scoringChecked: true,
      source: { kind: "sleeper", id: "111", name: "Sunday Crew" },
      teams: 12,
      slot: 3,
      ...extra,
    });
    return store;
  };
  const show = (store: ReturnType<typeof memory>) =>
    render(<CheatSheetApp serverUrl="https://otc.example" storage={store} fetch={fn} />);

  it("makes itself, counts as not printed, and keeps the form once asked for", async () => {
    sent.length = 0;
    const store = chosen();
    show(store);
    const sheet = await screen.findByLabelText("Draft cheat sheet");
    expect(sheet.querySelector("h2")?.textContent).toBe("Sunday Crew, pick 3");
    expect(sent).toHaveLength(1);
    expect(loadReady(store).printed).toEqual({});
    fireEvent.click(screen.getByText("Change settings"));
    expect(screen.getByText("16 rounds, 7 bench")).toBeTruthy();
    const fold = screen.getByText("Change settings").closest("details") as HTMLDetailsElement;
    expect(fold.open).toBe(false);
    expect(fold.textContent).toContain("A Sleeper draft");
    expect(screen.queryByLabelText("Draft spot")).toBeNull();
    await new Promise((done) => setTimeout(done, 20));
    expect(sent).toHaveLength(1); // it does not make itself again
    fireEvent.click(screen.getByText("Make my sheet"));
    await screen.findByLabelText("Draft cheat sheet");
    expect(sent).toHaveLength(2);
  });

  it("shows a sheet that was asked for from its top, and leaves the page alone on opening", async () => {
    const scrolled = vi.spyOn(window, "scrollTo").mockImplementation(() => undefined);
    show(chosen());
    await screen.findByLabelText("Draft cheat sheet");
    expect(scrolled).not.toHaveBeenCalled();
    fireEvent.click(screen.getByText("Change settings"));
    fireEvent.click(screen.getByText("Make my sheet"));
    await screen.findByLabelText("Draft cheat sheet");
    expect(scrolled.mock.calls).toEqual([[0, 0]]);
    scrolled.mockRestore();
  });

  it.each([
    ["an auction", { auction: true }],
    ["a rookie draft", { rookie: { id: "111", rounds: 4, picks: [3, 15] } }],
    ["a typed league", { source: { kind: "typed" } }],
    ["settings not read", { settingsRead: false }],
    ["scoring not checked", { scoringChecked: false }],
    ["a draft spot nobody knows", { slot: 0 }],
  ])("waits for a press with %s", async (_what, extra) => {
    sent.length = 0;
    show(chosen(extra));
    await new Promise((done) => setTimeout(done, 20));
    expect(sent).toEqual([]);
    expect(screen.getByText("Make my sheet")).toBeTruthy();
  });

  it("leaves the pick out of an auction's title, and counts no rounds", () => {
    show(chosen({ auction: true, slots: { QB: 2, RB: 2, WR: 2, TE: 1, BN: 5 } }));
    expect(screen.getByText("5 bench")).toBeTruthy();
  });

  it("folds a typed league's settings too, and says the lineup it will use", () => {
    show(chosen({ source: { kind: "typed" }, slots: { QB: 1, RB: 2, FLEX: 1, BN: 5 } }));
    const used = screen.getByText("ESPN: QB, 2 RB, Flex");
    const make = screen.getByRole("button", { name: "Make my sheet" });
    const fold = screen.getByText("Change settings").closest("details");
    expect(fold?.open).toBe(false);
    // The words, the button, then the fold.
    expect(used.compareDocumentPosition(make) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(
      make.compareDocumentPosition(fold as Node) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  });

  it("still opens the form when a league's settings were not read", () => {
    show(chosen({ settingsRead: false }));
    expect(screen.getByText("Change settings").closest("details")?.open).toBe(true);
  });
});

describe("windows on the server's own spelling of ids", () => {
  // `sleeper:<id>` on the board, the bare id in the pick odds.
  const rows = [
    row("sleeper:11", "RB", 90),
    row("sleeper:22", "RB", 80),
    row("sleeper:33", "RB", 10),
  ];
  const picks = [{ pickNo: 3, round: 1, roundPick: 3 }];
  const odds = (id: string, adp: number) => ({
    playerId: id,
    name: id,
    position: "RB",
    nflTeam: "KC",
    adp,
    pNext: 0.9,
    pFollowing: 0.1,
    pAfter: null,
  });
  const served = (ids: readonly string[]) =>
    ({
      nextPickNo: 3,
      followingPickNo: 6,
      afterPickNo: null,
      players: ids.map((id, i) => odds(id, i + 1)),
    }) as unknown as AvailabilityReport;

  it("matches a board key to the bare id in the odds", () => {
    const [w] = windowsOf(picks, rows, served(["11", "22"]));
    expect(w?.basis).toBe("model");
    expect(w?.targets.map((r) => r.id)).toEqual(["sleeper:11", "sleeper:22"]);
  });
  it("still matches when both sides use the same spelling", () => {
    const [w] = windowsOf(picks, rows, served(["sleeper:11"]));
    expect(w?.targets.map((r) => r.id)).toEqual(["sleeper:11"]);
  });
  it("falls back to the ADP windows when no odds name anyone on the board", () => {
    const board = [row("sleeper:11", "RB", 90, 2), row("sleeper:22", "RB", 80, 3)];
    const [w] = windowsOf(picks, board, served(["999", "998"]));
    expect(w?.basis).toBe("adp");
    expect((w?.targets.length ?? 0) + (w?.ifFalls.length ?? 0)).toBeGreaterThan(0);
  });
  it("names someone at the first 8 picks of a 12-team snake from a real server answer", () => {
    const fixture = sheetFixture as unknown as {
      board: SheetPlayer[];
      availability: AvailabilityReport;
    };
    const board = fixture.board.map((p) => ({
      ...row(p.playerId, p.position, p.value),
      name: p.name,
    }));
    const slot = 5;
    const mine = Array.from({ length: 8 }, (_, r) => ({
      pickNo: r * 12 + (r % 2 === 0 ? slot : 13 - slot),
      round: r + 1,
      roundPick: r % 2 === 0 ? slot : 13 - slot,
    }));
    const windows = windowsOf(mine, board, fixture.availability);
    expect(windows).toHaveLength(8);
    expect(windows.slice(0, 3).map((w) => w.basis)).toEqual(["model", "model", "model"]);
    for (const w of windows) expect(w.targets.length + w.ifFalls.length).toBeGreaterThan(0);
  });
});

describe("windows at the turn of a snake draft", () => {
  // 200 players with ordinary ADPs: QB/RB/WR/TE through the first 120, kickers and
  // defenses only after that, value falling with ADP.
  const board = Array.from({ length: 200 }, (_, i): Row => {
    const adp = i + 1;
    const position: Row["position"] =
      adp > 120
        ? i % 2 === 0
          ? "K"
          : "DEF"
        : (["RB", "WR", "WR", "RB", "QB", "TE"] as const)[i % 6]!;
    return row(`sleeper:${adp}`, position, 300 - adp, adp);
  });
  const picksOf = (slot: number, teams = 12, rounds = 16) =>
    Array.from({ length: rounds }, (_, r) => {
      const roundPick = r % 2 === 0 ? slot : teams + 1 - slot;
      return { pickNo: r * teams + roundPick, round: r + 1, roundPick };
    });
  for (const slot of [1, 2, 12]) {
    it(`names at least three players at every pick to round 8 from slot ${slot}`, () => {
      const windows = windowsOf(picksOf(slot), board, null, 12);
      for (const w of windows.slice(0, 8)) {
        expect(w.targets.length, `pick ${w.pickNo}`).toBeGreaterThanOrEqual(3);
        expect(w.targets.some((r) => r.position === "K" || r.position === "DEF")).toBe(false);
      }
    });
  }
  it("judges both picks of a turn against the next turn", () => {
    const [first, second] = windowsOf(picksOf(12), board, null, 12);
    expect(first?.pickNo).toBe(12);
    expect(second?.pickNo).toBe(13);
    // One in the middle of the round is there at 12 and gone by 37, whatever the pick in between.
    expect(first?.targets.map((r) => r.id)).toContain("sleeper:12");
  });
  it("leaves a middle slot as it was (the next pick is already half a round away)", () => {
    const picks = picksOf(6);
    expect(windowsOf(picks, board, null, 12)).toEqual(windowsOf(picks, board, null));
  });
  it("names at least three at the last turn of 15 rounds from slot 1 (now or never)", () => {
    const windows = windowsOf(picksOf(1, 12, 15), board, null, 12);
    const turn = windows.find((w) => w.pickNo === 168);
    expect(turn?.targets.length).toBeGreaterThanOrEqual(3);
  });
  it("keeps the next-pick rule at the last pick and without a team count", () => {
    const last = windowsOf(picksOf(1).slice(-1), board, null, 12)[0];
    expect(last?.targets.length).toBeGreaterThan(0); // now or never
  });
});

describe("your targets and players to avoid on the sheet", () => {
  const snapshot = { version: 1, picksMade: 0, context: context() };
  const boardRow = (
    id: string,
    name: string,
    position: string,
    value: number,
    injury?: string,
  ) => ({
    playerId: id,
    name,
    position,
    nflTeam: "KC",
    points: value * 2,
    value,
    adp: null,
    ...(injury === undefined ? {} : { injury }),
  });
  const made = (board: unknown[], projections: Record<string, unknown> = {}) =>
    ({
      slot: 1,
      sheet: {
        snapshot,
        advice: {
          advice: { auction: null, advice: { options: [] }, rosterWithoutProjection: [] },
          projections: { standsInFor: null, ...projections },
        },
        availability: null,
        noOddsBecause: null,
        board,
      },
    }) as never;
  const BOARD = [
    boardRow("sleeper:1", "Star Back", "RB", 90),
    boardRow("sleeper:2", "Bust Back", "RB", 80),
    boardRow("sleeper:3", "Hurt Wideout", "WR", 70, "IR"),
    boardRow("sleeper:4", "Plain Wideout", "WR", 60),
    boardRow("sleeper:5", "Maybe Wideout", "WR", 50, "Questionable"),
  ];
  const tag = (playerId: string, kind: PlayerTag["tag"]): PlayerTag => ({
    playerId,
    tag: kind,
    note: "",
  });
  const tags = (...list: PlayerTag[]) => new Map(list.map((t) => [t.playerId, t]));

  it("prints a mark for each, a key, and a line for the targets who are out", () => {
    render(
      <Sheet
        made={made(BOARD)}
        tags={tags(
          tag("sleeper:1", "target"),
          tag("sleeper:2", "avoid"),
          tag("sleeper:3", "target"),
          tag("sleeper:5", "target"),
          tag("sleeper:4", "watch"),
        )}
      />,
    );
    expect(screen.getAllByRole("img", { name: "on my list" })).toHaveLength(3);
    expect(screen.getAllByRole("img", { name: "avoid" })).toHaveLength(1);
    expect(screen.getByText(/Key: ★ on your list · ✕ player to avoid/)).toBeTruthy();
    // Questionable is not out; the listed IR target is.
    expect(document.querySelector(".cs-marks .cs-hurt")?.textContent).toBe(
      "Out on your list: Hurt Wideout (IR)",
    );
    expect(screen.queryByText(/Maybe Wideout \(Questionable\)\)/)).toBeNull();
  });

  it("reads tags spelled with or without the sleeper: prefix", () => {
    render(<Sheet made={made(BOARD)} tags={tags(tag("1", "target"), tag("sleeper:2", "avoid"))} />);
    expect(screen.getAllByRole("img", { name: "on my list" })).toHaveLength(1);
    expect(screen.getAllByRole("img", { name: "avoid" })).toHaveLength(1);
  });

  it("names a hurt player who is not a target nowhere in the line", () => {
    render(<Sheet made={made(BOARD)} tags={tags(tag("sleeper:2", "avoid"))} />);
    expect(screen.queryByText(/Out on your list/)).toBeNull();
    expect(screen.getByText(/Key: ✕ player to avoid/)).toBeTruthy();
    expect(screen.queryByText(/★ on your list/)).toBeNull();
  });

  it("is identical to today's page when there are no tags", () => {
    const plain = render(<Sheet made={made(BOARD)} />);
    const before = plain.container.textContent;
    cleanup();
    const empty = render(<Sheet made={made(BOARD)} tags={new Map()} />);
    expect(empty.container.textContent).toBe(before);
    expect(empty.container.querySelector(".cs-mark")).toBeNull();
    expect(before).not.toContain("Key:");
    cleanup();
    // A tag on a player that isn't on the sheet changes no row.
    const other = render(<Sheet made={made(BOARD)} tags={tags(tag("sleeper:999", "avoid"))} />);
    expect(other.container.textContent).toBe(before);
  });

  it("says when a target is not on the sheet at all, unless the draft already took him", () => {
    const line = "1 player on your list isn't on this sheet. Look at My list on the Board.";
    render(<Sheet made={made(BOARD)} tags={tags(tag("sleeper:999", "target"))} />);
    expect(screen.getByText(line)).toBeTruthy();
    cleanup();
    render(
      <Sheet
        made={made(BOARD)}
        tags={tags(tag("sleeper:999", "target"), tag("sleeper:998", "target"), tag("998", "avoid"))}
      />,
    );
    expect(screen.getByText(/2 players on your list aren't on this sheet/)).toBeTruthy();
    cleanup();
    // Taken by a pick: not missing. Not a target: no line.
    const begun = made(BOARD) as unknown as {
      sheet: { snapshot: { picks?: unknown[] } };
    };
    begun.sheet.snapshot = {
      ...begun.sheet.snapshot,
      picks: [{ player: { playerKey: "sleeper:999", platformId: "999" } }],
    };
    render(<Sheet made={begun as never} tags={tags(tag("sleeper:999", "target"))} />);
    expect(screen.queryByText(/isn't on this sheet/)).toBeNull();
    cleanup();
    render(<Sheet made={made(BOARD)} tags={tags(tag("sleeper:999", "watch"))} />);
    expect(screen.queryByText(/isn't on this sheet/)).toBeNull();
  });

  it("calls nobody out while another season's numbers stand in", () => {
    render(
      <Sheet made={made(BOARD, { standsInFor: "2027" })} tags={tags(tag("sleeper:3", "target"))} />,
    );
    expect(screen.queryByText(/Out on your list/)).toBeNull();
    // He stays in his tier, marked, and is not "missing" either.
    expect(screen.getAllByRole("img", { name: "on my list" })).toHaveLength(1);
    expect(screen.queryByText(/isn't on this sheet/)).toBeNull();
  });

  it("counts a target who is not printed (cut by the per-position limit) as missing", () => {
    const qbs = Array.from({ length: 40 }, (_, i) =>
      boardRow(`sleeper:${300 + i}`, `Arm ${i}`, "QB", 100 - i * 2),
    );
    render(<Sheet made={made([...BOARD, ...qbs])} tags={tags(tag("sleeper:339", "target"))} />);
    expect(screen.queryByRole("img", { name: "on my list" })).toBeNull();
    expect(screen.getByText(/1 player on your list isn't on this sheet/)).toBeTruthy();
    // And the key never explains a star that isn't there.
    expect(screen.queryByText(/Key:/)).toBeNull();
  });

  it("lists every target who is out, even past the five shown per position", () => {
    const many = Array.from({ length: 7 }, (_, i) =>
      boardRow(`sleeper:${100 + i}`, `Out ${i}`, "WR", 40 - i, "IR"),
    );
    render(
      <Sheet
        made={made([...BOARD, ...many])}
        tags={tags(...many.map((p) => tag(p.playerId, "target")))}
      />,
    );
    expect(document.querySelector(".cs-marks .cs-hurt")?.textContent).toMatch(
      /Out 0 \(IR\).*Out 6 \(IR\)/,
    );
  });

  it("marks players in the pick windows too", () => {
    const board = Array.from({ length: 30 }, (_, i) => ({
      ...boardRow(`sleeper:${i + 1}`, `Guy ${i + 1}`, "WR", 100 - i),
      adp: i + 1,
    }));
    render(<Sheet made={made(board)} tags={tags(tag("sleeper:4", "target"))} />);
    expect(screen.getAllByRole("img", { name: "on my list" }).length).toBeGreaterThan(0);
  });

  it("shows marks on the page from the tags call, and works as today when it fails", async () => {
    const reply = {
      snapshot,
      advice: (made([]) as unknown as { sheet: { advice: unknown } }).sheet.advice,
      availability: null,
      noOddsBecause: null,
      board: BOARD,
    };
    const go = async (loadTags: (token: string) => Promise<readonly PlayerTag[] | null>) => {
      const { fn } = fetcher({
        "/live": [{ status: 200, body: { snapshot } }],
        "/sheet": [{ status: 200, body: reply }],
      });
      render(
        <CheatSheetApp
          serverUrl="https://otc.example"
          storage={memory()}
          fetch={fn}
          loadTags={loadTags}
        />,
      );
      fireEvent.click(screen.getByText("Make my sheet"));
      await screen.findByLabelText("Draft cheat sheet");
    };
    await go(() => Promise.resolve([tag("sleeper:1", "target")]));
    await waitFor(() => expect(screen.getAllByRole("img", { name: "on my list" })).toHaveLength(1));
    cleanup();
    await go(() => Promise.reject(new Error("down")));
    expect(screen.queryByRole("img", { name: "on my list" })).toBeNull();
    expect(screen.getByText("Star Back")).toBeTruthy();
    cleanup();
    await go(() => Promise.resolve(null));
    expect(screen.queryByText(/Key:/)).toBeNull();
  });
});

describe("the picks table", () => {
  const slotToManagerId = Object.fromEntries(
    Array.from({ length: 12 }, (_, i) => [String(i + 1), `m${i + 1}`]),
  );
  const twelve = () => context({ slotToManagerId }, { teams: 12, rounds: 6 });
  const player = (id: string, adp: number) => row(id, "RB", 100 - adp, adp);
  const rows = Array.from({ length: 80 }, (_, i) => player(`p${i + 1}`, i + 1));
  const table = (slot: number, ctx = twelve(), report_: AvailabilityReport | null = null) => {
    const made = {
      slot,
      sheet: {
        snapshot: { version: 1, picksMade: 0, context: ctx },
        advice: { advice: { auction: null, advice: { options: [] } }, projections: {} },
        availability: report_,
        noOddsBecause: null,
        board: rows.map((r) => ({
          playerId: r.id,
          name: r.name,
          position: r.position,
          nflTeam: r.team,
          points: r.points,
          value: r.value,
          adp: r.adp,
        })),
      },
    } as unknown as Parameters<typeof Sheet>[0]["made"];
    const { container } = render(<Sheet made={made} />);
    return [...container.querySelectorAll(".cs-windows tbody tr")];
  };
  const picks = (tr: Element) =>
    [...tr.querySelectorAll(".cs-pick")].map((e) => e.textContent?.replace("•", ""));

  it("puts the two picks at a turn in one row, from the first and last spots", () => {
    expect(table(1).map(picks)).toEqual([["1.01"], ["2.12", "3.01"], ["4.12", "5.01"], ["6.12"]]);
    cleanup();
    expect(table(12).map(picks)).toEqual([
      ["1.12", "2.01"],
      ["3.12", "4.01"],
      ["5.12", "6.01"],
    ]);
    cleanup();
    expect(table(6).map(picks)).toHaveLength(6);
  });

  it("joins three picks in a row after a trade, and no others", () => {
    // Slot 2's second-round pick (7) traded to us: 7, 8 and 9 come together.
    const traded = context(
      { tradedPicks: [{ round: 2, originalManagerId: "m2", ownerManagerId: "m1" }] },
      { teams: 4, rounds: 4 },
    );
    expect(table(1, traded).map(picks)).toEqual([["1.01"], ["2.03", "2.04", "3.01"], ["4.04"]]);
  });

  /** A report for the turn at picks 24 and 25 of spot 1, with these chances at each. */
  const turnReport = (second: (id: string) => number) =>
    ({
      nextPickNo: 24,
      followingPickNo: 25,
      afterPickNo: 48,
      players: ["p24", "p25"].map((id) => ({
        playerId: id,
        adp: 25,
        pNext: 0.9,
        pFollowing: second(id),
        pAfter: 0.1,
      })),
    }) as unknown as AvailabilityReport;

  it("lists a shared list once and says take two, with no dot on forecast picks", () => {
    const turn = table(
      1,
      twelve(),
      turnReport(() => 0.9),
    )[1] as Element;
    expect(turn.querySelector(".cs-take")?.textContent).toBe("take two");
    expect(turn.querySelector("td")?.textContent).toBe("p24, p25");
    expect(turn.querySelector(".cs-rough")).toBeNull();
  });

  it("gives each pick its own line when the lists differ", () => {
    const turn = table(
      1,
      twelve(),
      turnReport((id) => (id === "p24" ? 0.9 : 0.2)),
    )[1] as Element;
    expect(turn.querySelector(".cs-take")).toBeNull();
    const lines = [...(turn.querySelector("td") as Element).children].map((e) => e.textContent);
    expect(lines).toEqual(["2.12: p24, p25", "3.01: p24"]);
  });

  it("marks a pick with nobody to name beside one that has somebody", () => {
    const turn = table(
      1,
      twelve(),
      turnReport(() => 0),
    )[1] as Element;
    const lines = [...(turn.querySelector("td") as Element).children].map((e) => e.textContent);
    expect(lines.at(-1)).toBe("3.01: –");
  });

  it("has no From column, and leaves an empty cell empty", () => {
    const rowsShown = table(6);
    const heads = [...document.querySelectorAll(".cs-windows thead th")].map((e) => e.textContent);
    expect(heads).toHaveLength(3);
    expect(heads[2]).toBe("If he falls");
    expect(rowsShown.every((tr) => !tr.textContent?.includes("—"))).toBe(true);
  });

  it("says what the dot means only where it tells picks apart", () => {
    const key = /Later picks go by where players usually get drafted/;
    table(
      1,
      twelve(),
      turnReport(() => 0.9),
    );
    expect(screen.getByText(key)).toBeTruthy();
    cleanup();
    table(1); // no predictions: every pick has the dot
    expect(screen.queryByText(key)).toBeNull();
  });

  it("groups only picks directly after one another", () => {
    const window = (pickNo: number, targets: Row[]) => ({
      pickNo,
      round: 1,
      roundPick: pickNo,
      basis: "model" as const,
      targets,
      ifFalls: [],
    });
    expect(turnsOf([window(1, []), window(2, []), window(4, [])]).map((t) => t.length)).toEqual([
      2, 1,
    ]);
    const a = row("a", "RB", 10);
    const b = row("b", "RB", 9);
    expect(
      sameRows([
        [a, b],
        [a, b],
      ]),
    ).toBe(true);
    expect(sameRows([[a], [b]])).toBe(false);
  });
});
