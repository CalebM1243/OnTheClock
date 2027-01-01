// @vitest-environment happy-dom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { DraftRounds, RoundCell } from "../src/core/api.gen";
import { mineOf, RoundsApp } from "../src/rounds/RoundsApp";
import { biggestDrops, share, standsOut } from "../src/rounds/load";

afterEach(cleanup);

function cell(position: string, drafted: number, top24: number): RoundCell {
  return {
    position,
    drafted,
    top12: Math.floor(top24 / 2),
    top24,
    top36: top24,
    best: [{ playerId: "00-0000001", name: "Good Pick", team: "KC", year: 2019, place: 2 }],
    worst: [{ playerId: null, name: "Bad Pick", team: null, year: 2020, place: null }],
  };
}

const ANSWER: DraftRounds = {
  teams: 12,
  years: [2015, 2016],
  rounds: [
    {
      round: 1,
      cells: [cell("RB", 20, 16), cell("WR", 20, 16), cell("QB", 0, 0), cell("TE", 3, 3)],
    },
    {
      round: 2,
      cells: [cell("RB", 20, 14), cell("WR", 20, 8), cell("QB", 10, 8), cell("TE", 9, 6)],
    },
    {
      round: 3,
      cells: [cell("RB", 20, 6), cell("WR", 20, 8), cell("QB", 12, 9), cell("TE", 12, 9)],
    },
  ],
};

const store = (kept: Record<string, string> = {}) => ({
  getItem: (key: string) => kept[key] ?? null,
  setItem: (key: string, value: string) => void (kept[key] = value),
  removeItem: (key: string) => void delete kept[key],
});

const setup = (over: object) =>
  store({ "ontheclock.setup.v1": JSON.stringify({ teams: 12, scoring: "ppr", slot: 5, ...over }) });

function open(storage = setup({}), asked: string[] = []) {
  return render(
    <RoundsApp
      serverUrl="https://h.example"
      storage={{ ...storage, getItem: (k) => storage.getItem(k) }}
      fetch={(url) => {
        asked.push(url);
        return Promise.resolve(new Response(JSON.stringify(ANSWER)));
      }}
    />,
  );
}

describe("the numbers", () => {
  it("gives no share for fewer than ten drafted", () => {
    expect(share(cell("TE", 9, 6), 24)).toBeNull();
    expect(share(cell("TE", 10, 6), 24)).toBe(0.6);
  });

  it("finds the round after which each share falls the most", () => {
    expect(biggestDrops(ANSWER, 24)).toEqual([
      { position: "RB", after: 2 },
      { position: "WR", after: 1 },
      { position: "QB", after: 2 },
    ]);
    expect(standsOut(ANSWER, 24)).toBe(
      "The biggest drops: running backs after round 2, wide receivers after round 1, quarterbacks after round 2.",
    );
  });

  it("marks nobody's picks without a saved league or in an auction", () => {
    expect(mineOf(store())).toEqual({ teams: 12, scoring: "half", picks: [] });
    expect(mineOf(setup({ auction: true })).picks).toEqual([]);
    expect(mineOf(setup({})).picks.slice(0, 3)).toEqual([5, 20, 29]);
  });
});

describe("the page", () => {
  it("shows percents, counts under ten, your picks and the credit", async () => {
    const asked: string[] = [];
    open(setup({}), asked);
    await waitFor(() => screen.getByText("your pick 1.05"));
    expect(asked[0]).toContain("scoring=ppr");
    expect(screen.getByText("your pick 2.08")).toBeTruthy();
    expect(screen.getAllByText("80%").length).toBe(3);
    expect(screen.getByText("3 of 3")).toBeTruthy();
    const credit = screen.getByRole("link", { name: "Fantasy Football Calculator" });
    expect(credit.getAttribute("href")).toBe("https://fantasyfootballcalculator.com");
  });

  it("names a round by its picks in a draft of another size", async () => {
    open(setup({ teams: 10, slot: 3 }));
    await waitFor(() => screen.getByText("Picks 13–24"));
    expect(screen.getByText("yours: 18, 23")).toBeTruthy();
    expect(screen.getByText(/running backs after pick 24/)).toBeTruthy();
  });

  it("opens a number to the names behind it", async () => {
    open();
    const number = await waitFor(() =>
      screen.getByRole("button", { name: "running backs, Round 3: 30%" }),
    );
    fireEvent.click(number);
    expect(screen.getByText("6 of 20")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Good Pick" }).getAttribute("href")).toBe(
      "/app/seasons/?player=00-0000001&position=RB",
    );
    expect(screen.queryByRole("link", { name: "Bad Pick" })).toBeNull();
    expect(screen.getByText("2020 · not in the best 60")).toBeTruthy();
    fireEvent.click(number);
    expect(screen.queryByText("Good Pick")).toBeNull();
  });

  it("reads again for another scoring", async () => {
    const asked: string[] = [];
    open(setup({}), asked);
    await waitFor(() => screen.getByRole("table"));
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "std" } });
    await waitFor(() => expect(asked.at(-1)).toContain("scoring=std"));
  });
});
