import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AvailabilityReport, DraftContext, ServedAdvice } from "../src/core/api.gen";
import { CheatSheetApp } from "../src/cheatsheet/CheatSheetApp";
import {
  loadAdvice,
  loadBoard,
  loadOdds,
  type Server,
  type SheetFetch,
} from "../src/cheatsheet/load";
import {
  adpChance,
  myPickNumbers,
  rowsOf,
  shownPerPosition,
  tiersByPosition,
  tiersOf,
  windowsOf,
  type Row,
} from "../src/cheatsheet/sheet";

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

function row(id: string, position: Row["position"], value: number): Row {
  return {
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
  });
  it("reports round and place in the round", () => {
    expect(myPickNumbers(context(), 2)[1]).toEqual({ pickNo: 7, round: 2, roundPick: 3 });
  });
});

describe("tiers", () => {
  it("starts a tier where the value drops by a good share of the best", () => {
    const rows = [100, 98, 95, 70, 69, 40].map((v, i) => row(`p${i}`, "RB", v));
    const tiers = tiersOf(rows, 10);
    expect(tiers.map((t) => t.rows.length)).toEqual([3, 2, 1]);
    expect(tiers.map((t) => t.number)).toEqual([1, 2, 3]);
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
    expect(windows[0]?.targets.map((r) => r.id)).toEqual(["a", "c"]);
    expect(windows[0]?.ifFalls.map((r) => r.id)).toEqual(["b"]);
    expect(windows[1]?.targets.map((r) => r.id)).toEqual(["b", "c"]);
  });
  it("estimates later picks from ADP and ignores players it has no ADP for", () => {
    expect(windows[2]?.basis).toBe("adp");
    expect(windows[2]?.targets.map((r) => r.id)).toEqual(["c"]);
    expect(windows.flatMap((w) => w.targets).some((r) => r.id === "z")).toBe(false);
  });
  it("has no windows without predictions", () => {
    expect(windowsOf(picks, rows, null)).toEqual([]);
  });
  it("adp chance falls as the pick comes later than the player's ADP", () => {
    expect(adpChance(40, 10)).toBeGreaterThan(0.9);
    expect(adpChance(10, 40)).toBeLessThan(0.1);
    expect(adpChance(20, 20)).toBeCloseTo(0.5);
    expect(adpChance(5, 6)).toBeGreaterThan(adpChance(5, 12));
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
  it("waits while the server says it is not ready, then gives up", async () => {
    const sleeps: number[] = [];
    const sleep = (ms: number) => {
      sleeps.push(ms);
      return Promise.resolve();
    };
    const ok = fetcher({
      "/advice": [
        { status: 503, retry: "3" },
        { status: 200, body: { advice: {} } },
      ],
    });
    expect((await loadAdvice(server(ok.fn, { sleep }), DRAFT, 2)).kind).toBe("ok");
    expect(sleeps).toEqual([3000]);
    const never = fetcher({ "/advice": [{ status: 503, body: { detail: "busy" } }] });
    const answer = await loadAdvice(server(never.fn, { sleep }), DRAFT, 2);
    expect(answer).toEqual({ kind: "problem", message: "busy" });
    expect(never.calls).toHaveLength(6);
  });
  it("asks for a key, and only sends it to a secure server", async () => {
    const denied = fetcher({ "/live": [{ status: 401 }] });
    expect(await loadBoard(server(denied.fn), DRAFT)).toEqual({
      kind: "needs-key",
      wrongKey: true,
    });
    expect(
      await loadBoard(server(denied.fn, { baseUrl: "http://otc.example" }), DRAFT),
    ).toMatchObject({ kind: "problem" });
  });
  it("says so when the server can't be reached or answers nonsense", async () => {
    const down = fetcher({});
    expect(await loadBoard(server(down.fn), DRAFT)).toMatchObject({
      kind: "problem",
      message: expect.stringContaining("reach"),
    });
    const odd = fetcher({ "/live": [{ status: 200, body: [] }], "/advice": [{ status: 404 }] });
    expect(await loadBoard(server(odd.fn), DRAFT)).toMatchObject({ kind: "problem" });
    expect(await loadAdvice(server(odd.fn), DRAFT, 1)).toMatchObject({
      kind: "problem",
      message: expect.stringContaining("know"),
    });
  });
  it("treats missing predictions as none, but a key problem as a problem", async () => {
    const none = fetcher({ "/availability": [{ status: 409, body: { detail: "auction" } }] });
    expect(await loadOdds(server(none.fn), DRAFT, 1)).toBeNull();
    const key = fetcher({ "/availability": [{ status: 401 }] });
    expect(await loadOdds(server(key.fn), DRAFT, 1)).toMatchObject({ kind: "needs-key" });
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
    "/advice": [{ status: 200, body: advice }],
    "/availability": [{ status: 200, body: report() }],
  });

  it("goes from a draft link to a sheet", async () => {
    const { fn, calls } = fetcher(replies());
    const print = vi.fn();
    vi.stubGlobal("print", print);
    render(<CheatSheetApp serverUrl="https://otc.example" storage={memory()} fetch={fn} />);
    fireEvent.input(screen.getByLabelText("Sleeper draft link or ID"), {
      target: { value: `https://sleeper.com/draft/nfl/${DRAFT}` },
    });
    fireEvent.click(screen.getByText("Find the teams"));
    await screen.findByLabelText("Your team");
    expect(screen.getByText("1. Alpha")).toBeTruthy();
    expect(screen.getByText("3. Cee")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Your team"), { target: { value: "3" } });
    fireEvent.click(screen.getByText("Make my sheet"));
    await screen.findByLabelText("Backup draft cheat sheet");
    expect(screen.getAllByText("Alpha Back")[0]).toBeTruthy();
    expect(screen.getAllByText("Quinn Arm")[0]).toBeTruthy();
    expect(calls.some((c) => c.includes("slot=3"))).toBe(true);
    expect(screen.getByText("3.03", { exact: false })).toBeTruthy();
    fireEvent.click(screen.getByText("Print"));
    expect(print).toHaveBeenCalled();
    vi.unstubAllGlobals();
  });

  it("refuses text that is not a draft and shows a server problem", async () => {
    const { fn } = fetcher({ "/live": [{ status: 404 }] });
    render(<CheatSheetApp serverUrl="https://otc.example" storage={memory()} fetch={fn} />);
    fireEvent.input(screen.getByLabelText("Sleeper draft link or ID"), {
      target: { value: "nope" },
    });
    fireEvent.click(screen.getByText("Find the teams"));
    expect((await screen.findByRole("alert")).textContent).toContain("isn't a Sleeper draft");
    fireEvent.input(screen.getByLabelText("Sleeper draft link or ID"), {
      target: { value: DRAFT },
    });
    fireEvent.click(screen.getByText("Find the teams"));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("doesn't know"));
  });

  it("asks for the key when the server wants one", async () => {
    const { fn } = fetcher({ "/live": [{ status: 401 }] });
    const store = memory();
    render(<CheatSheetApp serverUrl="https://otc.example" storage={store} fetch={fn} />);
    fireEvent.input(screen.getByLabelText("Sleeper draft link or ID"), {
      target: { value: DRAFT },
    });
    fireEvent.click(screen.getByText("Find the teams"));
    fireEvent.input(await screen.findByLabelText("Access key"), { target: { value: TOKEN } });
    fireEvent.click(screen.getByText("Save key"));
    await waitFor(() => expect(store.getItem("ontheclock.dashboard.v1")).toContain(TOKEN));
  });
});
