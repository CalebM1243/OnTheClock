// @vitest-environment happy-dom
/** "Nobody took" after a draft (issue #2380). */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { DraftReport, LeftPlayer, TeamReport } from "../src/core/api.gen";
import { LEFT_NOTE, leftRows } from "../src/core/left-over";
import { LeftOver } from "../src/ui/LeftOver";

afterEach(cleanup);

const man = (n: number, position: LeftPlayer["position"], points: number): LeftPlayer => ({
  playerId: `p${n}`,
  name: `Player ${n}`,
  position,
  nflTeam: "KC",
  points,
  injury: null,
});

const MINE = {
  depth: [
    { position: "WR", points: [220, 180, 90] },
    { position: "QB", points: [300, 250] },
  ],
} as unknown as TeamReport;

const report = (left: LeftPlayer[]): DraftReport => ({ left }) as unknown as DraftReport;

describe("where each would stand", () => {
  it("says so only near the top: four deep at receiver, two elsewhere", () => {
    const rows = leftRows(
      report([man(1, "WR", 100), man(2, "WR", 50), man(3, "QB", 200), man(4, "TE", 80)]),
      MINE,
    );
    expect(rows.map((row) => row.line)).toEqual([
      "would be your 3rd receiver",
      "would be your 4th receiver",
      null,
      "would be your 1st tight end",
    ]);
  });

  it("says nothing without a team of your own", () => {
    expect(leftRows(report([man(1, "WR", 100)]), undefined)[0]?.line).toBeNull();
  });
});

describe("the list", () => {
  const many = leftRows(
    report(Array.from({ length: 25 }, (_, n) => man(n, n % 2 ? "RB" : "WR", 200 - n))),
    undefined,
  );
  const face = () => <i />;
  const names = () => [...document.querySelectorAll(".otl-left-name")].map((el) => el.textContent);

  it("shows ten, then all, and filters by position", () => {
    render(<LeftOver rows={many} face={face} bye={() => 7} />);
    expect(names()).toHaveLength(10);
    expect(screen.getByRole("heading", { level: 2 }).textContent).toBe("Nobody took");
    screen.getByText(LEFT_NOTE);
    expect(screen.getAllByText(/bye week 7/)).toHaveLength(10);
    fireEvent.click(screen.getByRole("button", { name: "Show all" }));
    expect(names()).toHaveLength(25);
    fireEvent.click(screen.getByRole("button", { name: "RB" }));
    expect(names()).toHaveLength(12);
  });

  it("is not there with nobody to list", () => {
    const { container } = render(<LeftOver rows={[]} face={face} />);
    expect(container.childElementCount).toBe(0);
  });
});
