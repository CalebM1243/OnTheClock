import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { MONEY_PLAN_KEY } from "../src/cheatsheet/saved-plan";
import { Spent } from "../src/practice/Finished";
import { DEFAULT_SETTINGS, type PracticePick } from "../src/practice/load";
import { againstPlan } from "../src/practice/planned";

const storage = (plans: unknown) => {
  const items = new Map([[MONEY_PLAN_KEY, JSON.stringify(plans)]]);
  return {
    getItem: (k: string) => items.get(k) ?? null,
    setItem: (k: string, v: string) => void items.set(k, v),
    removeItem: (k: string) => void items.delete(k),
  };
};

const bought = (name: string, position: string, price: number, kept = false): PracticePick => ({
  isYou: true,
  kept,
  name,
  nflTeam: null,
  pickNo: 1,
  playerId: name,
  position,
  price,
  round: 1,
  team: "You",
});

const PLAN = { money: 200, dollars: { RB1: 40, RB2: 22, WR1: 50, FLEX1: 20, BN1: 1, K1: 1 } };
const MINE = [
  bought("Cheap Back", "RB", 6),
  bought("Back One", "RB", 50),
  bought("Back Two", "RB", 31),
  bought("Catcher", "WR", 44),
  bought("Boot", "K", 1),
];
const settings = { ...DEFAULT_SETTINGS, draftType: "auction" as const };

describe("planned against spent", () => {
  afterEach(cleanup);

  it("seats the dearest first: their own spot, then a flex, then the bench", () => {
    const lines = againstPlan(storage({ typed: PLAN }), settings, 200, MINE);
    expect(lines?.map((l) => [l.on, l.planned, l.spent])).toEqual([
      ["running backs", 62, 81],
      ["receivers", 50, 44],
      ["flex spots", 20, 6],
      ["kickers", 1, 1],
      ["the bench", 1, 0],
    ]);
  });

  it("reads the league's own plan, and keeps its shares for other money", () => {
    const league = { ...settings, sleeperLeague: "123" };
    const store = storage({ "sleeper:123": PLAN });
    expect(againstPlan(store, league, 400, MINE)?.[0]).toEqual({
      on: "running backs",
      planned: 124,
      spent: 81,
    });
    expect(againstPlan(store, settings, 200, MINE)).toBeNull();
    const espn = { ...settings, espnLeague: "9" };
    expect(againstPlan(storage({ "espn:9": PLAN }), espn, 200, MINE)).not.toBeNull();
  });

  it("leaves kept players out of both", () => {
    const mine = [...MINE, bought("Kept Catcher", "WR", 100, true)];
    const lines = againstPlan(storage({ typed: PLAN }), settings, 300, mine);
    expect(lines?.[1]).toEqual({ on: "receivers", planned: 50, spent: 44 });
  });

  it("says nothing without a plan, settings or storage", () => {
    expect(againstPlan(storage({}), settings, 200, MINE)).toBeNull();
    expect(againstPlan(storage({ typed: PLAN }), null, 200, MINE)).toBeNull();
    expect(againstPlan(undefined, settings, 200, MINE)).toBeNull();
    expect(
      againstPlan(storage({ typed: { money: 200, dollars: {} } }), settings, 200, MINE),
    ).toBeNull();
  });

  it("is written under where the money went", () => {
    const auction = {
      block: null,
      budget: 200,
      budgetLeft: 68,
      lastSale: null,
      maxBid: 1,
      phase: null,
      spotsLeft: 0,
    };
    render(
      <Spent
        auction={auction}
        mine={MINE}
        against={againstPlan(storage({ typed: PLAN }), settings, 200, MINE)}
      />,
    );
    const list = screen.getByRole("list", { name: "Against your plan" });
    expect(list.textContent).toContain("Planned $62 on running backs, spent $81");
  });
});
