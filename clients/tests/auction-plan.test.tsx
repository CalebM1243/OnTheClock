/** My plan for an auction (#3002): its sums, the Board's tab, Add to plan and the draft night
 * card. Every league, team and player is made up. */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { BoardFetch } from "../src/board/load";
import { AddToPlan } from "../src/board/plan/AddToPlan";
import { bidsNow } from "../src/board/plan/bids";
import {
  alsoOn,
  firstsOver,
  goneSpots,
  leftOver,
  madePlan,
  toSave,
  withPlayers,
} from "../src/board/plan/money";
import { MoneyView } from "../src/board/plan/MoneyView";
import { inRows, PlanBids } from "../src/board/plan/PlanBids";
import type { MoneyPlan } from "../src/board/plan/use-plan";
import type { Prices } from "../src/board/prices";
import { AuctionContext } from "../src/board/views";
import { spotsIn, type Bought, type Priced } from "../src/cheatsheet/money-plan";
import type { BoardPlayer, DraftSnapshot, PlanOut, Position } from "../src/core/api.gen";
import { DEFAULT_SETUP, type LeagueSetup } from "../src/site/league-setup";

afterEach(cleanup);
afterEach(() => kept.clear());

const POSITIONS: readonly Position[] = ["RB", "WR", "QB", "TE", "K", "DEF"];
const at = (n: number): Position => POSITIONS[n % 6]!;
const who = (n: number) => ({
  playerId: String(n),
  name: `Player ${String(n)}`,
  position: at(n),
  team: "KC",
});
const PRICED: readonly Priced[] = Array.from({ length: 90 }, (_, n) => ({
  ...who(n),
  id: `sleeper:${String(n)}`,
  price: Math.max(1, 60 - n),
  value: 100 - n,
}));
const SLOTS = { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, K: 1, DEF: 1, BN: 5 };
const SPOTS = spotsIn(SLOTS, 14);
const input = (more: object = {}) => ({
  spots: SPOTS,
  money: 200,
  bought: [] as readonly Bought[],
  players: PRICED,
  ...more,
});
const plan = (dollars: Record<string, number>, players: Record<string, number[]> = {}) => ({
  money: 200,
  spots: Object.entries(dollars).map(([id, d]) => ({
    id,
    dollars: d,
    players: (players[id] ?? []).map(who),
  })),
});

describe("the sums", () => {
  it("start from the even plan until dollars are chosen, players or not", () => {
    const empty = madePlan(null, input())!;
    const named = madePlan(withPlayers(null, "RB1", [who(0)]), input())!;
    expect(named.dollars).toEqual(empty.dollars);
    expect(leftOver(empty, 200)).toBe(0);
    expect(withPlayers(null, "RB1", [who(0)]).money).toBeUndefined();
  });

  it("have none without a dollar for every spot", () => {
    expect(madePlan(null, input({ money: 13 }))).toBeNull();
    expect(madePlan(plan({ RB1: 60 }), input({ money: 13 }))).toBeNull();
  });

  it("give a gone spot's money back, and list its players until they are taken off", () => {
    const saved = plan({ RB1: 60, SUPER_FLEX1: 30 }, { SUPER_FLEX1: [2] });
    const made = madePlan(saved, input())!;
    expect(made.dollars.RB1).toBe(60);
    // $60, and $1 for each of the other 13.
    expect(leftOver(made, 200)).toBe(127);
    expect(goneSpots(saved, SPOTS).map((s) => s.id)).toEqual(["SUPER_FLEX1"]);
    const kept = toSave(saved, input(), made, made.dollars);
    expect(kept.spots.find((s) => s.id === "SUPER_FLEX1")).toEqual({
      id: "SUPER_FLEX1",
      dollars: 0,
      players: [who(2)],
    });
    const off = withPlayers(kept, "SUPER_FLEX1", []);
    expect(goneSpots(off, SPOTS)).toEqual([]);
  });

  it("are made from what is left after kept players", () => {
    const bought = [{ ...who(0), id: "sleeper:0", paid: 45 }];
    const made = madePlan(null, input({ money: 155, bought }))!;
    expect([...made.held.keys()]).toEqual(["RB1"]);
    expect(leftOver(made, 155)).toBe(0);
    const saved = toSave(null, input({ money: 155, bought }), made, made.dollars);
    expect(saved.money).toBe(200);
    expect(saved.spots[1]).toMatchObject({ id: "RB1", dollars: 45 });
    expect(saved.spots.reduce((n, s) => n + s.dollars, 0)).toBe(200);
    // And read again with the same money it is the same plan.
    expect(madePlan(saved, input({ money: 155, bought }))!.dollars).toEqual(made.dollars);
  });

  it("keep the shares for a team with other money", () => {
    expect(madePlan(plan({ RB1: 60, WR1: 40 }), input({ money: 100 }))!.dollars).toMatchObject({
      RB1: 30,
      WR1: 20,
    });
  });

  it("say by how much the first choices are too dear, one on two spots paid once", () => {
    const price = (id: string): number => PRICED[Number(id)]!.price;
    const saved = plan({}, {});
    const dear = [0, 1, 2, 3].reduce<MoneyPlan>(
      (was, n, i) => withPlayers(was, ["RB1", "WR1", "QB1", "TE1"][i]!, [who(n)]),
      saved,
    );
    // $60 + $59 + $58 + $57, and $1 for the ten others.
    expect(firstsOver(dear, SPOTS, 200, price)).toEqual({ cost: 234, over: 44 });
    const twice = withPlayers(dear, "FLEX1", [who(0)]);
    expect(firstsOver(twice, SPOTS, 200, price)).toEqual({ cost: 234, over: 44 });
    expect(alsoOn(twice, SPOTS, "FLEX1", "0")).toEqual(["RB 1"]);
    expect(firstsOver(saved, SPOTS, 5, price).over).toBe(0);
  });
});

const PRICES: Prices = {
  by: new Map(
    PRICED.map((p, n) => [
      String(n),
      { text: `$${p.price}`, price: p.price, bidUpTo: p.price + 5 },
    ]),
  ),
  budget: 200,
  priced: PRICED,
};
const SETUP: LeagueSetup = { ...DEFAULT_SETUP, auction: true, slots: SLOTS };

function account(plan: Partial<PlanOut> = {}) {
  let saved: Partial<PlanOut> = { rounds: [], ...plan };
  const fetch: BoardFetch = (_url, init) => {
    if (init.method === "PUT") saved = { ...(JSON.parse(init.body!) as PlanOut), updatedAt: "t" };
    return Promise.resolve({ status: 200, json: () => Promise.resolve(saved) });
  };
  const on = (id: string) => saved.spots?.find((s) => s.id === id);
  return { on, saved: () => saved, server: { fetch, serverUrl: "https://x.test", token: "k" } };
}

const kept = new Map<string, string>();
const STORE = {
  getItem: (k: string) => kept.get(k) ?? null,
  setItem: (k: string, v: string) => void kept.set(k, v),
  removeItem: () => undefined,
};

describe("the Board's tab", () => {
  const BOARD = PRICED.map((_, n) => who(n)) as unknown as readonly BoardPlayer[];
  const draw = (to: ReturnType<typeof account>, more: Partial<LeagueSetup> = {}) =>
    render(
      <AuctionContext.Provider value={{ prices: PRICES, failed: false, words: "" }}>
        <MoneyView
          players={BOARD}
          list={[BOARD[6]!]}
          setup={{ ...SETUP, ...more }}
          server={to.server}
          storage={STORE}
        />
      </AuctionContext.Provider>,
    );
  const spot = (name: RegExp) => screen.findByRole("listitem", { name });

  it("has a card for each spot, moves its dollars and saves them", async () => {
    const to = account();
    draw(to);
    await spot(/^RB 1, /);
    expect(screen.getAllByRole("listitem", { name: /, \$\d+$/ })).toHaveLength(14);
    expect(screen.getByText(/\$200 to spend\. All of it is planned\./)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Take $2 from RB 1" }));
    expect(screen.getByText(/\$2 left over\./)).toBeTruthy();
    await waitFor(() => expect(to.saved().money).toBe(200));
    fireEvent.click(screen.getByRole("button", { name: "Two stars" }));
    await waitFor(() => expect(to.on("RB1")!.dollars).toBeGreaterThan(40));
  });

  it("offers My list first, and finds only who may play there", async () => {
    const to = account();
    draw(to);
    const first = within(await spot(/^RB 1, /));
    const chips = first.getByRole("list", { name: /^About \$\d+ for RB 1$/ });
    expect(chips.textContent).toMatch(/^Player 6\$54|Player \d+\$\d+/);
    fireEvent.click(first.getByRole("button", { name: "More players for RB 1" }));
    const box = first.getByRole("searchbox");
    fireEvent.input(box, { target: { value: "player 1" } });
    // 12 and 18 are backs; 1, 10, 11 and the rest are not.
    expect(first.getAllByRole("button", { name: /^Player 1\d/ }).map((b) => b.textContent)).toEqual(
      ["Player 12RB KC  ", "Player 18RB KC  "],
    );
    fireEvent.click(first.getByRole("button", { name: /^Player 12/ }));
    await waitFor(() => expect(to.on("RB1")?.players[0]?.name).toBe("Player 12"));
    expect(to.saved().money).toBeUndefined();
    expect(first.getByText("about $48")).toBeTruthy();
    expect(first.getByText("bid to $53")).toBeTruthy();
  });

  it("marks a player on two spots, says what is too dear and keeps the homeless", async () => {
    const to = account(
      plan(
        { RB1: 60, FLEX1: 20, SUPER_FLEX1: 9 },
        { RB1: [0], WR1: [1], FLEX1: [0], WR2: [7], TE1: [3], QB1: [2], SUPER_FLEX1: [8] },
      ),
    );
    draw(to);
    expect(within(await spot(/^RB 1, /)).getByText("also Flex")).toBeTruthy();
    expect(within(await spot(/^No spot for$/)).getByText("Player 8")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Remove Player 8" }));
    await waitFor(() => expect(screen.queryByText("No spot for")).toBeNull());
  });

  it("sends a rookie draft to the price list, and names the defenders' dollars", async () => {
    draw(account(), { rookie: { id: "1", rounds: 4, picks: [] } });
    expect(screen.getByRole("link", { name: "See the price list." })).toBeTruthy();
    cleanup();
    draw(account(), { defenders: 3 });
    expect(await screen.findByText(/\$3 more is kept for defenders, \$1 each\./)).toBeTruthy();
  });
});

describe("Add to plan", () => {
  it("offers the spots he can fill, an empty one first, and leaves the dollars", async () => {
    const to = account(plan({ RB1: 60, RB2: 30, FLEX1: 20 }, { RB1: [6] }));
    render(<AddToPlan player={who(0)} setup={SETUP} server={to.server} />);
    const spots = await screen.findByRole<HTMLSelectElement>("combobox", {
      name: "Roster spot to plan him for",
    });
    expect([...spots.options].map((o) => o.value)).toEqual([
      "RB1",
      "RB2",
      "FLEX1",
      "BN1",
      "BN2",
      "BN3",
      "BN4",
      "BN5",
    ]);
    expect(spots.value).toBe("RB2");
    expect(spots.selectedOptions[0]!.textContent).toBe("RB 2, $30");
    fireEvent.click(screen.getByRole("button", { name: "Add to plan" }));
    await screen.findByRole("button", { name: "In your plan" });
    expect(to.on("RB2")).toEqual({ id: "RB2", dollars: 30, players: [who(0)] });
    expect(to.on("RB1")).toMatchObject({ dollars: 60, players: [who(6)] });
  });
});

const sale = (n: number, auctionAmount: number, pickNo: number | null, isKeeper = false) => ({
  auctionAmount,
  isKeeper,
  pickNo,
  player: { ...who(n), playerKey: `sleeper:${String(n)}`, nflTeam: "KC" },
});
function room(mine: ReturnType<typeof sale>[], theirs: ReturnType<typeof sale>[] = []) {
  const spent = mine.reduce((n, e) => n + e.auctionAmount, 0);
  return {
    status: "drafting",
    context: {
      leagueId: "77",
      platform: "sleeper",
      settings: { teams: 2, rounds: 14, draftType: "auction" },
      roster: { slots: SLOTS },
      slotToManagerId: { "1": "a", "2": "b" },
    },
    teams: [
      {
        managerId: "a",
        entries: mine,
        budgetLeft: 200 - spent,
        budgetSpent: spent,
        rosterSpotsLeft: 14 - mine.length,
      },
      { managerId: "b", entries: theirs, budgetLeft: 100, budgetSpent: 100, rosterSpotsLeft: 3 },
    ],
  } as unknown as DraftSnapshot;
}

describe("draft night", () => {
  const PLAN = plan({ RB1: 60, RB2: 30, WR1: 50, FLEX1: 20 }, { RB1: [0, 6], RB2: [12], WR1: [1] });
  const line = (now: ReturnType<typeof bidsNow>, id: string) =>
    now!.spots.find((s) => s.spot.id === id)!;

  it("strikes who is sold with his price, and marks who is up", () => {
    const now = bidsNow(PLAN, room([], [sale(0, 63, 1)]), 1, "sleeper:6");
    expect(line(now, "RB1").players.map((p) => [p.player.name, p.sold, p.up])).toEqual([
      ["Player 0", 63, false],
      ["Player 6", null, true],
    ]);
    expect(now!.stand).toBe("$200 left for 14 spots.");
  });

  it("fills the spot a player was meant for, and says over or under", () => {
    const over = bidsNow(PLAN, room([sale(12, 41, 2)]), 1, null);
    expect(line(over, "RB2").yours).toMatchObject({ name: "Player 12", paid: 41 });
    expect(over!.stand).toBe("$11 over plan. $159 left for 13 spots.");
    const under = bidsNow(PLAN, room([sale(12, 41, 2), sale(1, 30, 3)]), 1, null);
    expect(under!.stand).toBe("$9 under plan. $129 left for 12 spots.");
    // Nothing is moved: the open spots keep their dollars.
    expect(line(under, "RB1").dollars).toBe(60);
    expect(line(under, "FLEX1").dollars).toBe(20);
  });

  it("seats someone unplanned where the dollars are nearest, and never moves him", () => {
    const one = bidsNow(PLAN, room([sale(18, 28, 4)]), 1, null);
    expect(line(one, "RB2").yours?.name).toBe("Player 18");
    const two = bidsNow(PLAN, room([sale(24, 9, 5), sale(18, 28, 4)]), 1, null);
    expect(line(two, "RB2").yours?.name).toBe("Player 18");
  });

  it("has no dollars when only players were planned, and nothing without a plan", () => {
    const names = withPlayers(null, "RB1", [who(0)]);
    const now = bidsNow(names, room([sale(0, 41, 1)]), 1, null);
    expect(now!.stand).toBe("$159 left for 13 spots.");
    expect(line(now, "RB1").dollars).toBeNull();
    expect(bidsNow(null, room([]), 1, null)).toBeNull();
    expect(bidsNow(PLAN, room([]), null, null)).toBeNull();
    expect(bidsNow(PLAN, room([]), 9, null)).toBeNull();
  });

  it("lists the spot of who is up first, and the filled ones last", () => {
    const now = bidsNow(PLAN, room([sale(6, 41, 2)]), 1, "sleeper:1")!;
    const { rows, open } = inRows(now.spots);
    expect(rows.map((r) => r.spot.id)).toEqual(["WR1", "RB2", "RB1"]);
    expect(open).toHaveLength(11);
  });

  it("is a card that folds, and still says how you stand", async () => {
    render(
      <PlanBids
        server={account(PLAN).server}
        storage={STORE}
        snapshot={room([sale(12, 41, 2)], [sale(0, 63, 1)])}
        slot={1}
        up="sleeper:1"
      />,
    );
    const card = within(await screen.findByRole("region", { name: "Your plan" }));
    expect(card.getByText("Player 0").tagName).toBe("S");
    expect(card.getByText("up for bids").parentElement?.textContent).toContain("Player 1");
    expect(card.getByText("planned $30").parentElement?.textContent).toContain("Player 12");
    expect(card.getByText(/^Nobody planned: QB \$1, WR 2 \$1, TE \$1, Flex \$20, /)).toBeTruthy();
    fireEvent.click(card.getByRole("button", { name: "Your plan" }));
    expect(card.queryByText("Player 0")).toBeNull();
    expect(card.getByText("$11 over plan. $159 left for 13 spots.")).toBeTruthy();
    expect(kept.get("ot:plan-folded")).toBe("1");
  });

  it("starts folded on a short phone, with the spot of who is up for bids", async () => {
    vi.stubGlobal("matchMedia", (query: string) => ({ matches: query === "(max-height: 700px)" }));
    render(
      <PlanBids
        server={account(PLAN).server}
        storage={STORE}
        snapshot={room([sale(12, 41, 2)])}
        slot={1}
        up="sleeper:1"
      />,
    );
    const card = within(await screen.findByRole("region", { name: "Your plan" }));
    expect(card.getAllByRole("listitem")).toHaveLength(1);
    expect(card.getByText("up for bids").parentElement?.textContent).toContain("Player 1");
    fireEvent.click(card.getByRole("button", { name: "Your plan" }));
    expect(card.getAllByRole("listitem").length).toBeGreaterThan(1);
    expect(kept.get("ot:plan-folded")).toBe("0");
    vi.unstubAllGlobals();
  });
});
