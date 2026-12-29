import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { ManagerProfileOut } from "../src/core/api.gen";
import { Profiles, sorted, type TeamRecord } from "../src/league/Profiles";

const manager = (team: number, over: Partial<ManagerProfileOut> = {}): ManagerProfileOut => ({
  team,
  badges: [],
  benchPoints: 40 + team,
  dropRegret: null,
  hitRate: 0.5,
  lineupEfficiency: 0.8 + team / 100,
  pickupHits: 1,
  pickups: 2,
  tradeNet: 0,
  trades: 0,
  weeks: 3,
  ...over,
});
const league = (count: number, over: Partial<ManagerProfileOut> = {}): ManagerProfileOut[] =>
  Array.from({ length: count }, (_, i) => manager(i + 1, over));
const label = (team: number): string => (team === 2 ? "Little Lambs (you)" : `Team ${team}`);
const show = (profiles: ManagerProfileOut[], records?: TeamRecord[]) =>
  render(<Profiles profiles={profiles} label={label} records={records} />);

/** The team names down the table. */
const order = (): string[] =>
  [...document.querySelectorAll(".otl-mgr tbody .otl-cell-team")].map((c) => c.textContent);
const heads = (): string[] =>
  screen.getAllByRole("columnheader").map((th) => th.textContent.trim());

afterEach(cleanup);

describe("Managers (#1443)", () => {
  it.each([8, 12, 20])("has one row a team, best lineup first, with %i teams", (count) => {
    show(league(count));
    expect(order()).toHaveLength(count);
    expect(order()[0]).toBe(`Team ${count}`);
    expect(
      screen.getByRole("columnheader", { name: /Best lineup/ }).getAttribute("aria-sort"),
    ).toBe("descending");
  });

  it("sorts by the column that is tapped, and turns round on the second tap", () => {
    show([
      manager(1, { trades: 1, tradeNet: -3 }),
      manager(2, { trades: 4, tradeNet: 12.25 }),
      manager(3),
    ]);
    const trades = screen.getByRole("button", { name: "Trades" });
    fireEvent.click(trades);
    expect(order()).toEqual(["Little Lambs (you)", "Team 1", "Team 3"]);
    expect(screen.getByText("+12.3 pts")).toBeTruthy();
    fireEvent.click(trades);
    expect(order()).toEqual(["Team 3", "Team 1", "Little Lambs (you)"]);
    expect(trades.closest("th")?.getAttribute("aria-sort")).toBe("ascending");
    fireEvent.click(screen.getByRole("button", { name: "Team" }));
    expect(order()[0]).toBe("Little Lambs (you)");
  });

  it("puts the better record first where the shown numbers are level, and unknown last", () => {
    const profiles = [
      manager(1, { lineupEfficiency: null }),
      manager(2, { lineupEfficiency: 0.841 }),
      manager(3, { lineupEfficiency: 0.838 }),
      manager(4, { lineupEfficiency: 0.84 }),
    ];
    const records = [
      { team: 2, wins: 1, ties: 0, pointsFor: 300 },
      { team: 3, wins: 2, ties: 0, pointsFor: 280 },
      { team: 4, wins: 1, ties: 1, pointsFor: 250 },
    ];
    const teams = (down: boolean) =>
      sorted({ profiles, label, records }, { by: "lineup", down }).map((p) => p.team);
    expect(teams(true)).toEqual([3, 4, 2, 1]);
    expect(teams(false)).toEqual([3, 4, 2, 1]);
  });

  it("leaves a column of zeros out and says so once", () => {
    show(league(8, { pickups: 0, pickupHits: 0, hitRate: null }));
    expect(heads()).toEqual(["Team", "Best lineup", "Points benched", "More"]);
    expect(screen.getByText("No pickups yet. No trades yet.")).toBeTruthy();
  });

  it("keeps pickups that helped nobody: they were made", () => {
    show(league(8, { pickupHits: 0, hitRate: 0 }));
    expect(screen.getAllByText("0 of 2")).toHaveLength(8);
  });

  it("goes without the lineup columns where no lineup is known, in order of record", () => {
    show(league(8, { lineupEfficiency: null, benchPoints: 0 }), [
      { team: 5, wins: 3, ties: 0, pointsFor: 1 },
    ]);
    expect(heads()).toEqual(["Team", "Pickups that helped", "More"]);
    expect(order()[0]).toBe("Team 5");
    // What was benched isn't known either, so it is not said to be nothing.
    expect(screen.queryByText(/on a bench/)).toBeNull();
  });

  it("says one unknown lineup in words", () => {
    show([manager(1, { lineupEfficiency: null, benchPoints: 0 }), manager(2)]);
    expect(screen.getAllByText("Not known").length).toBeGreaterThan(0);
  });

  it("names who stands out, why, and the number behind it", () => {
    show([
      manager(1, { badges: ["regret"], dropRegret: { player: "Dan Dee", points: 41.2 } }),
      manager(2, { badges: ["sharp_lineups", "mystery"], lineupEfficiency: 0.96 }),
    ]);
    const card = within(screen.getByRole("region", { name: "Who stands out" }));
    const rows = card.getAllByRole("listitem").map((li) => li.textContent);
    expect(rows[0]).toMatch(/Little Lambs \(you\).*Sharp lineups Best lineups in the league.*96%/);
    expect(rows[1]).toMatch(/Team 1.*Drop regret Dropped Dan Dee.*41 pts for others/);
    expect(rows).toHaveLength(2);
    expect(document.querySelector("[data-page-heading]")?.textContent).toBe("Who stands out");
  });

  it("leaves that card out while nobody has a badge", () => {
    show(league(8));
    expect(screen.queryByText("Who stands out")).toBeNull();
    expect(document.querySelector("[data-page-heading]")?.textContent).toBe("Every manager");
  });

  it("opens the rest of a row in place", () => {
    show([manager(1, { trades: 2, dropRegret: { player: "Dan Dee", points: 41.2 } }), manager(2)]);
    const button = screen.getByRole("button", { name: "More about Team 1" });
    expect(document.querySelector(".otl-mgr-fold")).toBeNull();
    fireEvent.click(button);
    expect(button.getAttribute("aria-expanded")).toBe("true");
    expect(document.querySelector(".otl-mgr-fold")?.textContent).toMatch(
      /Points benched41Trades2.*Biggest drop regretDan Dee, 41 pts for others/,
    );
    fireEvent.click(screen.getAllByRole("row")[2] as HTMLElement);
    expect(document.querySelector(".otl-mgr-fold")).toBeNull();
  });
});
