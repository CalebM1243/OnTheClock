// An auction in one room (#2977): the rules of a sale, and keeping it over a reload.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { auctionCsv } from "../src/host/auction-exports";
import {
  type Auction,
  bid,
  change,
  changeProblem,
  done,
  moneyLeft,
  mostBid,
  name,
  newAuction,
  openSpots,
  remove,
  saleProblem,
  sell,
  setMoney,
  tripOver,
  turnOf,
  undo,
} from "../src/host/auction-model";
import { AuctionRun, bidWords } from "../src/host/AuctionRun";
import { AuctionTv } from "../src/host/AuctionTv";
import { heldFrom, HOST_KEY, parseDraft, parseHeld, readHeld, writeDraft } from "../src/host/keep";
import { DEFAULT_LINEUP, newDraft, type Player } from "../src/host/model";
import type { Listed } from "../src/host/players";
import { teamsFor } from "../src/host/TeamPick";

afterEach(cleanup);

const TEAMS = ["Mud Hens", "Aces", "Owls", "Bats"];
const fresh = (spots = 4, seconds = 10): Auction =>
  newAuction({
    teams: TEAMS,
    money: TEAMS.map(() => 40),
    minBid: 1,
    spots,
    lineup: DEFAULT_LINEUP,
    seconds,
  });

const player = (n: number): Player => ({
  id: `p${n}`,
  name: `Made Up${n}`,
  position: "RB",
  team: "KC",
});

const bought = (auction: Auction, n: number, team: number, price: number): Auction =>
  sell(auction, player(n), team, price, false);

function store() {
  const held = new Map<string, string>();
  return {
    getItem: (key: string) => held.get(key) ?? null,
    setItem: (key: string, value: string) => void held.set(key, value),
    removeItem: (key: string) => void held.delete(key),
  };
}

describe("the rules of a sale", () => {
  it("leaves the smallest bid for every other open spot", () => {
    const auction = fresh();
    expect(mostBid(auction, 0)).toBe(37);
    expect(saleProblem(auction, 0, 37, false)).toBeNull();
    expect(saleProblem(auction, 0, 38, false)).toBe(
      "Mud Hens can pay at most $37 and still fill 4 spots.",
    );
    expect(saleProblem(auction, 0, 0, false)).toBe("The smallest bid is $1.");
    expect(saleProblem(auction, 0, 1.5, false)).toBe("Type the price in whole dollars.");
    expect(bought(auction, 1, 0, 38)).toBe(auction);
  });

  it("lets a kept player cost nothing, takes it off the money and passes no turn", () => {
    const auction = sell(fresh(), player(1), 0, 0, true);
    expect(openSpots(auction, 0)).toBe(3);
    expect(turnOf(auction)).toBe(0);
    expect(moneyLeft(sell(fresh(), player(2), 1, 12, true), 1)).toBe(28);
  });

  it("never sells a player twice", () => {
    const auction = bought(fresh(), 1, 0, 5);
    expect(bought(auction, 1, 1, 5)).toBe(auction);
  });

  it("goes round the table and passes over a full team", () => {
    let auction = bought(fresh(2), 1, 1, 1);
    expect(turnOf(auction)).toBe(1);
    auction = bought(auction, 2, 1, 1);
    expect(turnOf(auction)).toBe(2);
    auction = bought(bought(auction, 3, 0, 1), 4, 0, 1);
    expect(turnOf(auction)).toBe(2);
    expect(saleProblem(auction, 0, 1, false)).toBe("Mud Hens has no open spot.");
    expect(done(auction)).toBe(false);
  });

  it("takes back the last sale and gives its team the turn again", () => {
    let auction = bought(sell(fresh(), player(9), 3, 2, true), 1, 2, 5);
    auction = undo(bought(auction, 2, 1, 4));
    expect(turnOf(auction)).toBe(1);
    expect(moneyLeft(auction, 1)).toBe(40);
    expect(undo(undo(auction)).sales.map((sale) => sale.player.id)).toEqual(["p9"]);
  });

  it("changes a price or a team by the same rules, and removes a sale", () => {
    const auction = bought(fresh(), 1, 0, 10);
    expect(changeProblem(auction, "p1", 0, 37)).toBeNull();
    expect(changeProblem(auction, "p1", 0, 38)).toContain("at most $37");
    expect(changeProblem(auction, "nobody", 0, 1)).toBe("That sale is gone.");
    const moved = change(auction, "p1", 1, 12);
    expect([moneyLeft(moved, 0), moneyLeft(moved, 1)]).toEqual([40, 28]);
    expect(remove(moved, "p1").sales).toEqual([]);
  });

  it("changes a team's money, never below what it has spent and still needs", () => {
    const auction = bought(fresh(), 1, 0, 10);
    expect(moneyLeft(setMoney(auction, 0, 60), 0)).toBe(50);
    expect(setMoney(auction, 0, 2).setup.money[0]).toBe(13);
    expect(setMoney(auction, 0, Number.NaN).setup.money[0]).toBe(13);
  });

  it("starts the bid clock for a player and again at each bid, and says Sold? at zero", () => {
    const up = name(fresh(), player(1), 1000);
    expect(up.clock.endsAt).toBe(11_000);
    expect(bid(up, 5000).clock.endsAt).toBe(15_000);
    expect(bidWords(up, 4000)).toBe("0:07");
    expect(bidWords(up, 12_000)).toBe("Sold?");
    expect(up.sales).toEqual([]);
    expect(name(fresh(4, 0), player(1), 1000).clock.endsAt).toBeNull();
  });

  it("tells of each trip round the table: the dearest and who has most left", () => {
    let auction = fresh();
    for (const [n, price] of [
      [1, 3],
      [2, 9],
      [3, 4],
    ] as const) {
      auction = bought(auction, n, n - 1, price);
      expect(tripOver(auction)).toBeNull();
    }
    auction = bought(auction, 4, 3, 2);
    expect(tripOver(auction)).toMatchObject({ number: 1, richest: 3 });
    expect(tripOver(auction)?.dearest.price).toBe(9);
    expect(tripOver(name(auction, player(5), 0))).toBeNull();
  });
});

describe("keeping an auction", () => {
  it("comes back after a reload in the middle of a sale", () => {
    const kept = store();
    const up = name(bought(fresh(), 1, 0, 5), player(2), 1000);
    writeDraft(kept, { ...up, block: { player: player(2), team: 2 } });
    expect(readHeld(kept)).toEqual({
      ...up,
      block: { player: player(2), team: 2 },
      recess: undefined,
    });
  });

  it("leaves damaged sales out and keeps the rest", () => {
    const good = bought(fresh(), 1, 0, 5);
    const [sale] = good.sales;
    const read = parseHeld(
      JSON.stringify({
        ...good,
        turn: 99,
        block: { player: {}, team: 1 },
        sales: [sale, sale, { ...sale, team: 9 }, { ...sale, price: "x" }, null],
      }),
    ) as Auction;
    expect(read.sales).toHaveLength(1);
    expect(read.turn).toBe(3);
    expect(read.block).toBeNull();
    expect(heldFrom({ kind: "auction", setup: {} })).toBeNull();
    expect(parseHeld("{broken")).toBeNull();
  });

  it("still opens a snake draft saved before auctions", () => {
    const snake = newDraft(
      { teams: TEAMS, rounds: 2, snake: true, lineup: DEFAULT_LINEUP, seconds: 0 },
      0,
    );
    expect(parseHeld(JSON.stringify(snake))).toEqual(snake);
    expect(parseDraft(JSON.stringify(fresh()))).toBeNull();
  });

  it("downloads each sale with its price", () => {
    const csv = auctionCsv(bought(fresh(), 1, 1, 5));
    expect(csv).toContain('"1","Aces","Made Up1","RB","KC","5",""');
  });
});

const PLAYERS: Listed[] = [1, 2, 3].map((n) => ({ ...player(n), rank: n }));

/** The running screen over a kept auction, drawn again after every change. */
function run(start = fresh()) {
  const kept = store();
  writeDraft(kept, start);
  const held = () => readHeld(kept) as Auction;
  const view = () => (
    <AuctionRun
      auction={held()}
      players={PLAYERS}
      now={() => 0}
      set={(next) => {
        writeDraft(kept, next);
        if (next !== null) drawn.rerender(view());
      }}
    />
  );
  const drawn = render(view());
  return { held, kept };
}

const type = (label: string, value: string): HTMLElement => {
  const field = screen.getByLabelText(label);
  fireEvent.input(field, { target: { value } });
  return field;
};
const enter = (field: HTMLElement) => fireEvent.keyDown(field, { key: "Enter" });

describe("running an auction", () => {
  it("sells by name, team and price, and stops a sale against the rules", () => {
    const { held, kept } = run();
    enter(type("Player", "Made Up1"));
    expect(held().block?.player.id).toBe("p1");
    enter(type("Team that won", "owl"));
    expect(held().block?.team).toBe(2);
    const price = type("Price Owls pays ($)", "38");
    fireEvent.submit(price.closest("form") as HTMLFormElement);
    expect(screen.getByRole("alert").textContent).toBe(
      "Owls can pay at most $37 and still fill 4 spots.",
    );
    type("Price Owls pays ($)", "12");
    fireEvent.submit(price.closest("form") as HTMLFormElement);
    expect(held().sales).toMatchObject([{ team: 2, price: 12 }]);
    expect(held().block).toBeNull();
    expect(screen.getByText("Aces", { selector: "strong" })).toBeTruthy();
    expect(kept.getItem(HOST_KEY)).toContain('"kind":"auction"');
  });

  it("keeps the boxes for a team's money away until they are asked for", () => {
    const { held } = run();
    expect(screen.queryByLabelText("Money Owls started with")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Change money" }));
    const box = screen.getByLabelText("Money Owls started with");
    fireEvent.change(box, { target: { value: "55" } });
    expect(held().setup.money[2]).toBe(55);
    fireEvent.click(screen.getByRole("button", { name: "Close money" }));
    expect(screen.queryByLabelText("Money Owls started with")).toBeNull();
  });

  it("adds a kept player and changes a sale afterwards", () => {
    const { held } = run();
    fireEvent.click(screen.getByRole("button", { name: "Add a kept player" }));
    enter(type("Player", "Made Up2"));
    enter(type("Team that won", "2"));
    const price = type("Price Aces keeps him at ($)", "7");
    fireEvent.submit(price.closest("form") as HTMLFormElement);
    expect(held().sales).toMatchObject([{ team: 1, price: 7, kept: true }]);
    fireEvent.click(screen.getByRole("button", { name: /Made Up2 \(kept\)/ }));
    const changing = screen.getByRole("region", { name: "Change a sale" });
    type("Price ($)", "9");
    fireEvent.submit(
      within(changing).getByLabelText("Price ($)").closest("form") as HTMLFormElement,
    );
    expect(held().sales[0]?.price).toBe(9);
  });

  it("finds a team by letters or number", () => {
    expect(teamsFor(TEAMS, "")).toEqual([0, 1, 2, 3]);
    expect(teamsFor(TEAMS, "3")).toEqual([2]);
    expect(teamsFor(TEAMS, "hen")).toEqual([0]);
    expect(teamsFor(TEAMS, "zzz")).toEqual([]);
  });
});

describe("a team with every spot filled", () => {
  it("reads Full, with no most to bid", () => {
    const auction = [1, 2, 3, 4].reduce((at, n) => bought(at, n, 0, 5), fresh());
    render(<AuctionTv auction={auction} now={() => 0} storage={store()} />);
    const tv = screen.getByRole("heading", { name: "Mud Hens" }).parentElement as HTMLElement;
    expect(tv.textContent).toContain("Full");
    cleanup();
    run(auction);
    const host = screen.getByText("Full").closest("section") as HTMLElement;
    expect(within(host).getByRole("heading", { name: "Mud Hens" })).toBeTruthy();
    expect(host.textContent).toContain("$20 left Full");
  });
});

describe("the auction on the TV", () => {
  it("shows each team's money, the most it can bid and its players, and no values", () => {
    const auction = name(bought(fresh(), 1, 0, 5), player(2), 0);
    render(<AuctionTv auction={auction} now={() => 0} storage={store()} />);
    const hens = screen.getByRole("heading", { name: "Mud Hens" }).parentElement as HTMLElement;
    expect(hens.textContent).toContain("$35");
    expect(hens.textContent).toContain("max $33 · 3 open");
    expect(screen.getByText("Made Up2")).toBeTruthy();
    expect(screen.getByRole("list", { name: "Last sales" }).textContent).toContain("$5");
    expect(document.body.textContent).not.toMatch(/value|suggest/i);
  });
});
