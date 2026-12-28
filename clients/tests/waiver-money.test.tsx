/** Every team's waiver money on the Waivers tab (issue #2075). Made-up league. */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { WaiverAdvice, WaiverMoney } from "../src/core/api.gen";
import { MoneySheet, MoneyTag } from "../src/league/MoneyTag";
import { yourPlace } from "../src/league/WaiverMoney";
import type { MoneyPlace } from "../src/league/WaiverMoney";

afterEach(cleanup);

const advice = (money: number | null, place?: number): WaiverAdvice =>
  ({ budgetLeft: money, ...(place === undefined ? {} : { claimPlace: place }) }) as WaiverAdvice;

const MONEY: WaiverMoney = {
  mine: 2,
  budget: 100,
  order: null,
  readAt: null,
  teams: [
    { team: 1, name: "Red Kites", left: 120, place: 2 },
    { team: 2, name: "Blue Owls", left: 41, place: 1 },
    { team: 3, name: "Team 3", left: 0, place: null },
  ],
  biggest: [
    {
      player: { playerId: "900001", name: "Made Up", position: "RB", team: "KC" },
      amount: 37,
      week: 4,
      team: 1,
    },
  ],
};

function place(money: WaiverMoney | null, extra: Partial<MoneyPlace> = {}) {
  const asked: string[] = [];
  const fetch = vi.fn((url: string) => {
    asked.push(url);
    return Promise.resolve({
      ok: money !== null,
      status: money === null ? 404 : 200,
      headers: { get: () => null },
      json: () => Promise.resolve(money),
    });
  });
  const where: MoneyPlace = {
    fetch: fetch,
    serverUrl: "https://otc.example.test",
    token: "",
    platform: "sleeper",
    leagueId: "1111",
    username: "made_up",
    now: () => 0,
    ...extra,
  };
  return { where, asked };
}

const page = (shown: WaiverAdvice, where: MoneyPlace | null) =>
  render(
    <MoneySheet place={where}>
      <MoneyTag advice={shown} />
    </MoneySheet>,
  );

describe("the waiver money tag", () => {
  it("asks nothing until tapped, then once, and lists every team", async () => {
    const { where, asked } = place(MONEY);
    page(advice(41), where);
    expect(asked).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: /\$41 left to bid/ }));
    const dialog = await screen.findByRole("dialog");
    await within(dialog).findByText("You have $41 of $100 left. 1 team has more than you.");
    expect(asked).toEqual([
      "https://otc.example.test/api/v1/sleeper/leagues/1111/waiver-money?user=made_up",
    ]);
    const [teams, bids] = within(dialog).getAllByRole("list");
    expect(
      within(teams!)
        .getAllByRole("listitem")
        .map((li) => li.textContent),
    ).toEqual([
      expect.stringContaining("Red Kites$120Claims 2nd"),
      expect.stringContaining("Blue Owls (you)$41Claims 1st"),
      expect.stringContaining("Team 3$0"),
    ]);
    expect(bids?.textContent).toContain("Made UpWeek 4 · Red Kites$37");
    fireEvent.click(within(dialog).getByRole("button", { name: "Close" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("opens the claim order where there is no money, with the league's rule", async () => {
    const order: WaiverMoney = {
      mine: 2,
      budget: null,
      order: "standings",
      readAt: null,
      teams: [
        { team: 1, name: "Red Kites", left: null, place: 1 },
        { team: 2, name: "Blue Owls", left: null, place: 4 },
      ],
      biggest: [],
    };
    const { where } = place(order);
    page(advice(null, 4), where);
    fireEvent.click(screen.getByRole("button", { name: /You claim 4th/ }));
    const dialog = await screen.findByRole("dialog");
    await within(dialog).findByText("You claim 4th.");
    expect(within(dialog).getByRole("heading", { name: "Claim order" })).toBeTruthy();
    expect(dialog.textContent).toContain("the worst team claims first");
    expect(dialog.textContent).not.toContain("$");
  });

  it("has no button where there is no money and no order", () => {
    const { where } = place(MONEY);
    const { container } = page(advice(null), where);
    expect(container.textContent).toBe("");
  });

  it("stays words where there is nobody to ask (Yahoo)", () => {
    page(advice(41), null);
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.getByText("$41 left to bid")).toBeTruthy();
  });

  it("says how old an ESPN read is", async () => {
    const { where, asked } = place(
      { ...MONEY, readAt: "1970-01-01T00:00:00Z", biggest: [] },
      { platform: "espn", username: null, now: () => 3 * 3_600_000 },
    );
    page(advice(41), where);
    fireEvent.click(screen.getByRole("button", { name: /left to bid/ }));
    await screen.findByText("Read on ESPN 3 h ago.");
    expect(asked[0]).toBe("https://otc.example.test/api/v1/espn/leagues/1111/waiver-money");
  });

  it("says when the list can't be had", async () => {
    const { where } = place(null);
    page(advice(41), where);
    fireEvent.click(screen.getByRole("button", { name: /left to bid/ }));
    await screen.findByText(/We couldn.t load the waiver list/);
  });
});

describe("your place in one sentence", () => {
  it.each([
    [{ ...MONEY, mine: 1 }, "No team has more than you."],
    [{ ...MONEY, mine: 3 }, "2 teams have more than you."],
    [{ ...MONEY, mine: 9 }, "How much you have left isn't known."],
    [{ ...MONEY, mine: 9, budget: null }, "Your place in the claim order isn't known."],
  ])("%#", (money, said) => {
    expect(yourPlace(money)).toContain(said);
  });
});
