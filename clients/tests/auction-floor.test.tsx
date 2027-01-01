/** The auction's look: the sale that just ended in the block's place, the time left as a bar,
 * and what each other team can still do about the player up for bids. */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { latestSale, spentView } from "../src/core/auction-floor";
import { buildView, type PanelView } from "../src/core/view";
import { SpentBar } from "../src/ui/AuctionFloor";
import { Panel } from "../src/ui/Panel";
import { NOW, auctionState } from "./helpers";

afterEach(cleanup);

const ME = 7;

interface Sale {
  id: string;
  slot: number;
  price: number | null;
  keeper?: boolean;
  position?: string;
}

/** An auction with these sales, in order, and the block as told. */
function moment(
  sales: readonly Sale[],
  change: {
    up?: { player?: string; bid: number; bidder: number; endsIn?: number };
    choosing?: number;
    money?: Record<number, { left: number; most: number; spots?: number }>;
  } = {},
): PanelView {
  const base = auctionState();
  const live = structuredClone(base.live!) as any;
  const { snapshot } = live;
  const like = snapshot.picks[0];
  snapshot.picks = sales.map((sale, at) => ({
    ...like,
    pickNo: at + 1,
    draftSlot: sale.slot,
    isKeeper: sale.keeper ?? false,
    auctionAmount: sale.price,
    manager: { ...like.manager, displayName: `Team ${sale.slot}`, teamName: null },
    player: {
      ...like.player,
      playerKey: sale.id,
      name: `Sold ${sale.id}`,
      position: sale.position ?? "WR",
      nflTeam: "KC",
    },
  }));
  for (const [slot, money] of Object.entries(change.money ?? {})) {
    const id = snapshot.context.slotToManagerId[slot];
    const team = snapshot.teams.find((each: any) => each.managerId === id);
    Object.assign(team, { budgetLeft: money.left, maxBid: money.most });
    if (money.spots !== undefined) team.rosterSpotsLeft = money.spots;
  }
  const { up } = change;
  const block =
    up === undefined
      ? null
      : {
          playerId: up.player ?? "a1",
          bid: up.bid,
          bidderSlot: up.bidder,
          nominatorSlot: 1,
          endsAt: NOW + (up.endsIn ?? 20_000),
        };
  const news = { block, at: 1, ...(change.choosing ? { nominatingSlot: change.choosing } : {}) };
  return buildView({ ...base, live, block: news }, ME, NOW);
}

const panel = (view: PanelView) => <Panel view={view} onChooseSlot={() => {}} onRetry={() => {}} />;
const sold = (): HTMLElement | null => screen.queryByLabelText("Last sale");
const row = (view: PanelView, slot: number) => view.opponents.rows.find((r) => r.slot === slot)!;

describe("the sale that just ended", () => {
  const first: Sale = { id: "s1", slot: 2, price: 14 };
  const second: Sale = { id: "s2", slot: ME, price: 21 };

  it("stands where the player on the block stood, with who bought him and for how much", () => {
    const page = render(panel(moment([], { up: { player: "s1", bid: 14, bidder: 2 } })));
    expect(sold()).toBeNull();
    page.rerender(panel(moment([first], { choosing: 3 })));
    expect(sold()!.textContent).toMatch(/^SoldSold s1WR KC\$14to /);
    expect(sold()!.dataset["verdict"]).toBe("sold");
    // The next player is up: his card has the place again.
    page.rerender(panel(moment([first], { up: { bid: 1, bidder: 3 } })));
    expect(sold()).toBeNull();
    expect(screen.getByLabelText("On the block")).toBeTruthy();
  });

  it("is said as yours when you bought him", () => {
    render(panel(moment([first, second], { choosing: 3 })));
    expect(sold()!.textContent).toBe("YoursSold s2WR KC$21on your team now");
    expect(sold()!.dataset["verdict"]).toBe("won");
  });

  it("never shows the sale before, while the one that just ended is still on its way", () => {
    const page = render(panel(moment([first], { up: { player: "s2", bid: 21, bidder: ME } })));
    page.rerender(panel(moment([first], { choosing: 3 })));
    expect(sold()).toBeNull();
    page.rerender(panel(moment([first, second], { choosing: 3 })));
    expect(sold()!.textContent).toContain("Sold s2");
  });

  it("gives way to whom to put up on your own turn, and the clock says whose sale it was", () => {
    const view = moment([first], { choosing: ME });
    render(panel(view));
    expect(sold()).toBeNull();
    expect(view.clock!.headline).toBe("Your turn to nominate");
    expect(view.clock!.sub).toMatch(/^Last sale: Sold s1 to .* for \$14$/);
  });

  it("is never a keeper, and there is none before the first sale", () => {
    const keeper: Sale = { id: "k", slot: 4, price: 30, keeper: true };
    const view = moment([first, keeper], { choosing: 3 });
    expect(view.advice.auction!.sold!.playerId).toBe("s1");
    expect(moment([keeper]).advice.auction!.sold).toBeNull();
    expect(latestSale({ picks: [] } as any)).toBeUndefined();
  });

  it("goes without a price it doesn't know", () => {
    render(panel(moment([{ ...first, price: null }], { choosing: 3 })));
    expect(sold()!.textContent).not.toContain("$");
  });
});

describe("the player on the block", () => {
  const bar = (): HTMLElement => document.querySelector(".otc-block-time")!;
  const left = (): number => Number(bar().querySelector("i")!.style.getPropertyValue("--left"));

  it("empties a bar with the time, which a new bid fills again", () => {
    const at = (endsIn: number) => panel(moment([], { up: { bid: 5, bidder: 2, endsIn } }));
    const page = render(at(20_000));
    expect(left()).toBe(1);
    page.rerender(at(5_000));
    expect(left()).toBe(0.25);
    expect(bar().dataset["low"]).toBe("true");
    page.rerender(at(20_000));
    expect(left()).toBe(1);
    expect(bar().dataset["low"]).toBe("false");
  });

  it("says the high bid as a number of its own, marked when it is yours", () => {
    const page = render(panel(moment([], { up: { bid: 5, bidder: 2 } })));
    const high = (): HTMLElement => document.querySelector(".otc-high")!;
    expect(high().querySelector("b")!.textContent).toBe("$5");
    expect(high().dataset["mine"]).toBe("false");
    page.rerender(panel(moment([], { up: { bid: 6, bidder: ME } })));
    expect(high().textContent).toBe("$6 high bid by you");
    expect(high().dataset["mine"]).toBe("true");
  });
});

describe("what the other teams can still pay", () => {
  const money = {
    1: { left: 100, most: 90 },
    2: { left: 50, most: 40 },
    3: { left: 25, most: 20 },
    4: { left: 3, most: 0, spots: 0 },
    7: { left: 60, most: 50 },
  };

  it("tells who has the bid, who can go over it and who can't", () => {
    const view = moment([], { money, up: { bid: 40, bidder: 3 } });
    expect(row(view, 1).money!.standing).toBe("in");
    expect(row(view, 2).money!.standing).toBe("out"); // $40 is not over $40
    expect(row(view, 3).money!.standing).toBe("high");
    expect(row(view, 4).money).toMatchObject({ most: null, standing: "out" });
    expect(row(moment([], { money }), 1).money!.standing).toBe("none");
  });

  it("draws each bar beside the richest team's", () => {
    const view = moment([], { money });
    const richest = Math.max(...view.opponents.rows.map((r) => r.money!.left));
    expect(row(view, 2).money!.share).toBe(50 / richest);
    expect(row(view, 2).budget).toBe("$50 left · bids up to $40");
    expect(row(view, 4).budget).toBe("$3 left · roster full");
  });
});

describe("where the money went", () => {
  const over = (sales: Sale[]) => {
    const live = structuredClone(auctionState().live!) as any;
    const like = live.snapshot.picks[0];
    live.snapshot.picks = sales.map((sale) => ({
      ...like,
      draftSlot: sale.slot,
      auctionAmount: sale.price,
      player: { ...like.player, position: sale.position ?? "WR" },
    }));
    const id = live.snapshot.context.slotToManagerId[ME];
    live.snapshot.teams.find((each: any) => each.managerId === id).budgetLeft = 9;
    return live.snapshot;
  };

  it("adds up by position, most first, with what was left", () => {
    const money = spentView(
      over([
        { id: "a", slot: ME, price: 30, position: "WR" },
        { id: "b", slot: ME, price: 41, position: "RB" },
        { id: "c", slot: ME, price: 20, position: "WR" },
        { id: "d", slot: 1, price: 99, position: "QB" },
      ]),
      ME,
    )!;
    expect(money).toMatchObject({ spent: 91, budget: 100, left: 9 });
    expect(money.parts.map((part) => part.position)).toEqual(["WR", "RB"]);
    render(<SpentBar money={money} />);
    expect(screen.getByText("You spent $91 of $100")).toBeTruthy();
    expect(screen.getByText("Not spent $9")).toBeTruthy();
  });

  it("is left out where a price is missing, with no team, and in a snake draft", () => {
    expect(spentView(over([{ id: "a", slot: ME, price: null }]), ME)).toBeNull();
    const fine = over([{ id: "a", slot: ME, price: 5 }]);
    expect(spentView(fine, null)).toBeNull();
    expect(spentView(null, ME)).toBeNull();
    fine.context.settings.draftType = "snake";
    expect(spentView(fine, ME)).toBeNull();
    const { container } = render(<SpentBar money={null} />);
    expect(container.textContent).toBe("");
  });
});

describe("the most to bid, while the sheet for the latest sale is worked out", () => {
  /** You (slot 7) just won a player: the board says $40 is the most left to bid, and $90 for
   * the richest of the others with a spot open. The sheet says $100 and $128. */
  function view(fresh: boolean): PanelView {
    const base = auctionState();
    const live = structuredClone(base.live!) as any;
    const ids = live.snapshot.context.slotToManagerId;
    for (const team of live.snapshot.teams) {
      const mine = team.managerId === ids["7"];
      Object.assign(team, { maxBid: mine ? 40 : 90, rosterSpotsLeft: 3 });
      if (team.managerId === ids["1"]) Object.assign(team, { maxBid: 150, rosterSpotsLeft: 0 });
    }
    const advice = structuredClone(base.advice!) as any;
    advice.advice.engineVersion = live.snapshot.version - (fresh ? 0 : 1);
    return buildView({ ...base, live, advice }, ME, NOW);
  }

  it("says the board's money, not that of before the sale", () => {
    const auction = view(false).advice.auction!;
    expect([auction.maxBid, auction.othersMaxBid]).toEqual([40, 90]);
    expect(auction.rows.map((r) => r.bidUpTo)).toEqual([40, 30, 5]);
    render(panel(view(false)));
    expect(screen.getByLabelText("Your budget").textContent).toBe(
      "$40 most you can bid on one playerAnyone else can bid up to $90.",
    );
  });

  it("leaves a sheet for this board as it is", () => {
    const auction = view(true).advice.auction!;
    expect([auction.maxBid, auction.othersMaxBid]).toEqual([100, 128]);
    expect(auction.rows.map((r) => r.bidUpTo)).toEqual([60, 30, 5]);
  });
});

it("shows no question mark for the position of a player who has no row yet", () => {
  render(panel(moment([], { up: { player: "zz", bid: 1, bidder: 3 } })));
  const card = screen.getByRole("region", { name: "On the block" });
  expect(card.querySelector(".otc-best-name")!.textContent).toBe("A player not on our list");
  expect(card.querySelector(".otc-pos")).toBeNull();
  expect(card.textContent).not.toContain("?");
});
