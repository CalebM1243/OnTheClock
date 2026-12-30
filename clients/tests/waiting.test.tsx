// @vitest-environment happy-dom
// What waiting costs at each position (#3231): the rows, the line and the tap.
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { OddsView } from "../src/core/view";
import { waitLine, waitRows } from "../src/core/waiting";
import { WaitContext, WaitLine, WaitTable } from "../src/ui/WaitTable";

afterEach(cleanup);

const row = (position: "QB" | "RB" | "TE", now: number, later: number, full = false) => ({
  position,
  now,
  later,
  have: full ? 1 : 0,
  spots: 1,
  full,
});

const odds = (waiting: OddsView["waiting"], showNext = false): OddsView => ({
  status: "ready",
  reason: null,
  fresh: true,
  showNext,
  nextLabel: "1.05",
  followingLabel: "2.08",
  rows: [],
  notes: [],
  ...(waiting === undefined ? {} : { waiting }),
});

const TABLE = [row("QB", 362, 356), row("RB", 291, 251), row("TE", 235, 135, true)];

describe("what waiting costs", () => {
  it("puts the biggest drop first and a filled position last", () => {
    const rows = waitRows(odds(TABLE));
    expect(rows?.map((one) => [one.position, one.drop, one.full])).toEqual([
      ["RB", 40, null],
      ["QB", 6, null],
      ["TE", 100, "you have 1 of 1"],
    ]);
  });

  it("has nothing to show without the server's table", () => {
    expect(waitRows(odds(undefined))).toBeNull();
    expect(waitLine(odds(undefined))).toBeNull();
  });

  it("says the position that stands out, on the person's turn only", () => {
    expect(waitLine(odds(TABLE))).toBe("Running back falls off most by your next turn: 40 points.");
    expect(waitLine(odds(TABLE, true))).toBeNull();
    // Too small to be worth saying.
    expect(waitLine(odds([row("QB", 300, 299)]))).toBeNull();
    expect(waitLine(odds([row("QB", 300, 291)]))).toBeNull();
    expect(waitLine(odds([row("QB", 300, 290)]))).toBe(
      "Quarterback falls off most by your next turn: 10 points.",
    );
    // Not twice the second.
    expect(waitLine(odds([row("QB", 300, 279), row("RB", 291, 251)]))).toBeNull();
  });

  it("filters by the row tapped, and shows the old line without a table", () => {
    const picked: (string | null)[] = [];
    const show = (view: OddsView) =>
      render(
        <WaitContext.Provider value={view}>
          <WaitLine mine />
          <WaitTable chosen={null} onPick={(p) => picked.push(p)}>
            <p>Likely gone</p>
          </WaitTable>
        </WaitContext.Provider>,
      );
    show(odds(TABLE));
    fireEvent.click(screen.getByRole("button", { name: /^RB/ }));
    expect(picked).toEqual(["RB"]);
    expect(screen.queryByText("Likely gone")).toBeNull();
    cleanup();
    show(odds(undefined));
    expect(screen.getByText("Likely gone")).toBeTruthy();
  });
});
