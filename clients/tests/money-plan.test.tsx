import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { BoardFetch } from "../src/board/load";
import type {
  DraftContext,
  PlanOut,
  Position,
  RosterSlot,
  Sheet as SheetBody,
} from "../src/core/api.gen";
import { DEFAULT_SETUP } from "../src/site/league-setup";
import { Sheet } from "../src/cheatsheet/CheatSheetApp";
import { keptHtml } from "../src/cheatsheet/kept-sheet";
import { SheetPlan } from "../src/cheatsheet/PlanBlock";
import { loadPlan, MONEY_PLAN_KEY } from "../src/cheatsheet/saved-plan";
import {
  bump,
  examples,
  fitPlan,
  fits,
  planned,
  seatBought,
  spotsOf,
  startPlan,
  STARTS,
  type Priced,
} from "../src/cheatsheet/money-plan";

afterEach(cleanup);

type Slots = Partial<Record<RosterSlot, number>>;

const USUAL: Slots = { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, K: 1, DEF: 1, BN: 6 };

const contextOf = (slots: Slots, rounds = 15): DraftContext =>
  ({ settings: { teams: 12, rounds }, roster: { slots } }) as unknown as DraftContext;

/** Seeded, so a failure repeats. */
function dice(seed: number): () => number {
  let s = seed;
  return () => (s = (s * 48271) % 2147483647) / 2147483647;
}

const POSITIONS: readonly Position[] = ["QB", "RB", "WR", "TE", "K", "DEF"];

/** A league's prices: a few dear players, many at a dollar or two, dearest first. */
function market(roll: () => number, budget: number, count: number): Priced[] {
  return Array.from({ length: count }, (_, i) => {
    const position = POSITIONS[Math.floor(roll() * POSITIONS.length)] as Position;
    const price = Math.max(1, Math.round(roll() ** 3 * budget * 0.4));
    return { id: `p${i}`, name: `Player ${i}`, position, price, value: price, team: null };
  }).sort((a, b) => b.price - a.price);
}

describe("a plan", () => {
  it("adds up, with a dollar or more on every spot and nobody named twice", () => {
    const roll = dice(7);
    const pick = (most: number) => Math.floor(roll() * (most + 1));
    for (let league = 0; league < 1000; league++) {
      const slots: Slots = {
        QB: 1 + pick(1),
        RB: pick(3),
        WR: pick(3),
        TE: pick(2),
        FLEX: pick(2),
        SUPER_FLEX: pick(1),
        K: pick(1),
        DEF: pick(1),
        BN: pick(8),
      };
      const budget = 50 + pick(950);
      const spots = spotsOf(contextOf(slots));
      const players = market(roll, budget, 40 + pick(300));
      for (const { start } of STARTS) {
        const dollars = startPlan(spots, budget, players, start);
        expect(dollars).not.toBeNull();
        if (dollars === null) continue;
        expect(planned(spots, dollars)).toBe(budget);
        expect(Math.min(...Object.values(dollars))).toBeGreaterThanOrEqual(1);
        const named = examples(spots, dollars, players);
        const all = [...named.values()].flat().map((p) => p.id);
        expect(new Set(all).size).toBe(all.length);
        for (const spot of spots) {
          for (const p of named.get(spot.id) ?? []) {
            expect(p.price).toBeLessThanOrEqual(dollars[spot.id] ?? 0);
            expect(fits(spot.slot, p.position)).toBe(true);
          }
        }
      }
    }
  });

  it("lists superflex, two tight ends and no kicker as the league has them", () => {
    const spots = spotsOf(contextOf({ QB: 1, TE: 2, SUPER_FLEX: 1, BN: 2 }));
    expect(spots.map((s) => s.label)).toEqual([
      "QB",
      "TE 1",
      "TE 2",
      "Superflex",
      "Bench 1",
      "Bench 2",
    ]);
    const players: Priced[] = [
      { id: "q1", name: "Q1", position: "QB", price: 40, value: 9, team: "KC" },
      { id: "q2", name: "Q2", position: "QB", price: 30, value: 8, team: "KC" },
    ];
    const dollars = startPlan(spots, 200, players, "even") ?? {};
    const named = examples(spots, dollars, players);
    expect([...named.values()].flat()).toHaveLength(2);
    expect(named.get("TE1")).toEqual([]);
  });

  it("counts the rounds left over as the bench when the lineup names none", () => {
    expect(spotsOf(contextOf({ QB: 1, RB: 2 }, 6)).filter((s) => s.slot === "BN")).toHaveLength(3);
  });

  it("puts more on two stars, and on the bench, when asked", () => {
    const spots = spotsOf(contextOf(USUAL));
    const players = market(dice(3), 200, 250);
    const even = startPlan(spots, 200, players, "even") ?? {};
    const stars = startPlan(spots, 200, players, "stars") ?? {};
    const bench = startPlan(spots, 200, players, "bench") ?? {};
    const benchOf = (d: Record<string, number>) =>
      planned(
        spots.filter((s) => s.slot === "BN"),
        d,
      );
    expect((stars.RB1 ?? 0) + (stars.WR1 ?? 0)).toBeGreaterThan((even.RB1 ?? 0) + (even.WR1 ?? 0));
    expect(benchOf(even)).toBe(6);
    expect(benchOf(bench)).toBeGreaterThan(6);
    expect(even.K1).toBe(1);
  });

  it("is not made without a dollar for every spot", () => {
    const spots = spotsOf(contextOf(USUAL));
    expect(startPlan(spots, spots.length - 1, [], "even")).toBeNull();
  });

  it("stops at the money and at a dollar", () => {
    const spots = spotsOf(contextOf({ QB: 1, RB: 1 }, 2));
    const full = { QB1: 1, RB1: 199 };
    expect(bump(spots, full, 200, "QB1", 1)).toEqual(full);
    expect(bump(spots, full, 200, "QB1", -1)).toEqual(full);
    expect(bump(spots, full, 200, "RB1", -1).RB1).toBe(197);
    expect(bump(spots, { QB1: 1, RB1: 198 }, 200, "QB1", 1).QB1).toBe(2);
  });

  it("keeps its shares for another budget, and gives back the money of a spot that is gone", () => {
    const before = { dollars: { QB1: 20, RB1: 100, RB2: 80 }, money: 200 };
    const spots = spotsOf(contextOf({ QB: 1, RB: 1 }, 2));
    expect(fitPlan(spots, before, 200)).toEqual({ QB1: 20, RB1: 100 });
    expect(fitPlan(spots, before, 400)).toEqual({ QB1: 40, RB1: 200 });
    const more = spotsOf(contextOf({ QB: 1, RB: 2, TE: 1 }, 4));
    const fitted = fitPlan(more, before, 200);
    expect(planned(more, fitted)).toBe(200);
    expect(fitted.TE1).toBe(1);
  });

  it("seats keepers first: their own position, then a flex, then the bench", () => {
    const spots = spotsOf(contextOf({ RB: 1, FLEX: 1, BN: 1 }, 3));
    const rb = (name: string) => ({
      id: name,
      team: null,
      name,
      position: "RB" as const,
      paid: 10,
    });
    const { held, open } = seatBought(spots, [rb("a"), rb("b"), rb("c"), rb("d")]);
    expect([...held].map(([id, p]) => `${id}:${p.name}`)).toEqual(["RB1:a", "FLEX1:b", "BN1:c"]);
    expect(open).toEqual([]);
  });
});

function sheet(auction: boolean, picks: readonly unknown[] = [], budgetLeft = 200): SheetBody {
  const position = (i: number) => (["QB", "RB", "WR", "TE", "K", "DEF"] as const)[i % 6];
  return {
    advice: {
      advice: {
        auction: auction ? { budgetLeft, maxBid: budgetLeft - 14, options: [] } : null,
        advice: { options: [] },
      },
      projections: { season: "2027", readAt: "2027-08-28T12:00:00Z", standsInFor: null },
      projectionNotes: [],
    },
    availability: null,
    board: Array.from({ length: 120 }, (_, i) => ({
      playerId: `sleeper:${i}`,
      name: `Made Up ${i}`,
      position: position(i),
      nflTeam: "KC",
      value: 200 - i,
      points: 300 - i,
      price: auction ? Math.max(1, 60 - i) : null,
      bidUpTo: null,
      adp: i + 1,
    })),
    noOddsBecause: null,
    snapshot: {
      picks,
      context: {
        season: "2027",
        settings: { teams: 12, rounds: 15, draftType: auction ? "auction" : "snake" },
        slotToManagerId: { "1": "me" },
        managers: [],
        tradedPicks: [],
        roster: { slots: USUAL },
      },
    },
  } as unknown as SheetBody;
}

const ESPN = { ...DEFAULT_SETUP, auction: true, source: { kind: "espn" as const, id: "1" } };

/** An account that keeps the plan it is sent, and a browser with `kept` in it. */
function account(plan: Partial<PlanOut> = {}, kept: Record<string, string> = {}) {
  let saved: Partial<PlanOut> = { rounds: [], ...plan };
  const items = new Map(Object.entries(kept));
  const fetch: BoardFetch = (_url, init) => {
    if (init.method === "PUT") saved = { ...(JSON.parse(init.body!) as PlanOut), updatedAt: "t" };
    return Promise.resolve({ status: 200, json: () => Promise.resolve(saved) });
  };
  const storage = {
    getItem: (k: string) => items.get(k) ?? null,
    setItem: (k: string, v: string) => void items.set(k, v),
    removeItem: () => undefined,
  };
  return {
    at: { fetch, serverUrl: "https://x.test", storage },
    dollars: (): Record<string, number> =>
      Object.fromEntries((saved.spots ?? []).map((s) => [s.id, s.dollars])),
    saved: () => saved,
    storage,
  };
}

const sum = (dollars: Record<string, number>): number =>
  Object.values(dollars).reduce((a, b) => a + b, 0);
const card = () => screen.getByRole("region", { name: /Your money/ });
const button = (name: string) => within(card()).getByRole<HTMLButtonElement>("button", { name });
/** Drawn, and the account's plan read. */
async function draw(body: SheetBody, on = account()) {
  render(
    <SheetPlan at={on.at} token="k" setup={ESPN}>
      <Sheet made={{ sheet: body, slot: 1 }} storage={on.storage} />
    </SheetPlan>,
  );
  if (screen.queryByRole("region", { name: /Your money/ }) !== null)
    await waitFor(() => expect(button("Even").disabled).toBe(false));
  return on;
}

describe("the card", () => {
  it("is on an auction's sheet only", async () => {
    await draw(sheet(false));
    expect(screen.queryByRole("region", { name: /Your money/ })).toBeNull();
    cleanup();
    await draw(sheet(true));
    expect(card().textContent).toContain("A way to keep count, not advice.");
    expect(card().textContent).toContain("All of it is planned.");
    expect(card().textContent).toMatch(/about \$\d+: Made Up/);
  });

  it("stops plus until a dollar is taken off, and keeps the plan on the account", async () => {
    const on = await draw(sheet(true));
    expect(button("Add $2 to TE").disabled).toBe(true);
    expect(on.saved().spots).toBeUndefined();
    fireEvent.click(button("Take $2 from RB 1"));
    expect(card().textContent).toContain("$2 left over.");
    fireEvent.click(button("Add $2 to TE"));
    expect(card().textContent).toContain("All of it is planned.");
    await waitFor(() => expect(sum(on.dollars())).toBe(200));
    expect(on.saved().money).toBe(200);
    expect(on.storage.getItem(MONEY_PLAN_KEY)).toBeNull();
    cleanup();
    await draw(sheet(true), on);
    expect(card().textContent).toContain(`RB 1 $${on.dollars().RB1}`);
  });

  it("starts over from another start", async () => {
    const on = await draw(sheet(true));
    fireEvent.click(button("Strong bench"));
    await waitFor(() => expect(on.saved().spots).toBeDefined());
    const bench = Object.entries(on.dollars()).filter(([id]) => id.startsWith("BN"));
    expect(sum(Object.fromEntries(bench))).toBeGreaterThan(6);
  });

  it("takes over this browser's plan once, and then forgets it", async () => {
    const plans = JSON.stringify({
      "espn:1": { money: 200, dollars: { RB1: 60 } },
      typed: { money: 200, dollars: { RB1: 7 } },
    });
    const on = await draw(sheet(true), account({}, { [MONEY_PLAN_KEY]: plans }));
    await waitFor(() => expect(on.dollars().RB1).toBe(60));
    expect(card().textContent).toContain("RB 1 $60");
    await waitFor(() => expect(loadPlan(on.storage, "espn:1")).toBeNull());
    expect(loadPlan(on.storage, "typed")?.dollars.RB1).toBe(7);
  });

  it("goes by the account's plan where both have one", async () => {
    const plans = JSON.stringify({ "espn:1": { money: 200, dollars: { RB1: 60 } } });
    const mine = { money: 200, spots: [{ id: "RB1", dollars: 33, players: [] }] };
    const on = await draw(sheet(true), account(mine, { [MONEY_PLAN_KEY]: plans }));
    expect(card().textContent).toContain("RB 1 $33");
    await waitFor(() => expect(loadPlan(on.storage, "espn:1")).toBeNull());
    expect(on.dollars().RB1).toBe(33);
  });

  it("names the person's own players on a spot, and leaves them where they are", async () => {
    const who = { playerId: "sleeper:7", name: "Made Up 7", position: "RB", team: "KC" };
    const on = account({ spots: [{ id: "RB1", dollars: 0, players: [who] }] });
    await draw(sheet(true), on);
    expect(card().textContent).toContain("your plan: Made Up 7 $53");
    fireEvent.click(button("Take $2 from RB 1"));
    await waitFor(() => expect(on.saved().money).toBe(200));
    expect(on.saved().spots?.find((s) => s.id === "RB1")?.players).toEqual([who]);
  });

  it("takes what was already bought first, price and spot", async () => {
    const pick = {
      manager: { platformId: "me" },
      auctionAmount: 45,
      isKeeper: true,
      player: { name: "Kept One", position: "RB", playerKey: "sleeper:999", platformId: "999" },
    };
    await draw(sheet(true, [pick], 155));
    expect(card().textContent).toContain("Your money: $200");
    expect(card().textContent).toContain("RB 1 $45 yours: Kept One");
    expect(within(card()).queryByRole("button", { name: /from RB 1$/ })).toBeNull();
  });

  it("opens the player behind each name", async () => {
    await draw(sheet(true));
    const names = card().querySelectorAll("[data-player]");
    expect(names.length).toBeGreaterThan(5);
    expect(names[0]?.getAttribute("role")).toBe("button");
    expect(names[0]?.getAttribute("aria-haspopup")).toBe("dialog");
  });

  it("reads nothing from a broken save", () => {
    const { storage } = account();
    for (const text of ["nonsense", "[]", '{"espn:1":{"money":"x"}}', "null"]) {
      storage.setItem(MONEY_PLAN_KEY, text);
      expect(loadPlan(storage, "espn:1")).toBeNull();
    }
  });

  it("goes on the page kept on the phone, escaped", () => {
    const html = keptHtml({
      title: "t",
      facts: [],
      made: "now",
      auction: true,
      groups: [],
      windows: [],
      placed: [],
      notes: [],
      money: ["RB 1: $40 (<b>)"],
      file: { name: "a.csv", text: "" },
      markOf: () => undefined,
    });
    expect(html).toContain('<a href="#money">Money</a>');
    expect(html).toContain("<p>RB 1: $40 (&lt;b&gt;)</p>");
  });
});
