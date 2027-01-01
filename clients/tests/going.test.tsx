import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { goingBy, goingHead, goingWords } from "../src/core/going";
import type { OddsRow, OddsView } from "../src/core/view";
import { LivePanel } from "../src/ui/LivePanel";
import type { DraftState, DraftStore } from "../src/core/state";
import { NOW, auctionState, demoState } from "./helpers";

afterEach(cleanup);

const row = (position: string | null, next: number, following: number | null = next): OddsRow =>
  ({
    injury: null,
    playerId: `p${Math.random()}`,
    name: "A Player",
    position,
    nflTeam: null,
    adp: 10,
    next,
    following,
  }) as OddsRow;

const odds = (rows: readonly OddsRow[], over: Partial<OddsView> = {}): OddsView => ({
  status: "ready",
  reason: null,
  fresh: true,
  showNext: true,
  nextLabel: "3.07",
  followingLabel: "4.06",
  rows,
  notes: [],
  ...over,
});

describe("how many of each position go before the person's pick", () => {
  it("adds up the chances that each player is taken", () => {
    const going = goingBy(
      odds([row("RB", 0.1), row("RB", 0.2), row("RB", 0.6), row("WR", 0.3), row("WR", 0.9)]),
    )!;
    // RB: 0.9 + 0.8 + 0.4 = 2.1; WR: 0.7 + 0.1 = 0.8.
    expect(going.positions).toEqual([
      { position: "RB", count: 2 },
      { position: "WR", count: 1 },
    ]);
    expect(going.by).toBe("3.07");
  });

  it("puts the position losing most first, ties in the table's order", () => {
    const going = goingBy(
      odds([row("TE", 0), row("QB", 0), row("WR", 0), row("WR", 0), row("K", 0.6)]),
    )!;
    expect(going.positions.map((one) => one.position)).toEqual(["WR", "TE", "QB"]);
  });

  it("gives a player left over to the position nearest to losing one", () => {
    expect(goingBy(odds([row("QB", 0.51), row("RB", 0.5)]))!.positions).toEqual([
      { position: "RB", count: 1 },
    ]);
  });

  it("adds up to the whole number of picks, which rounding each position alone would not", () => {
    // 1.4 + 1.3 + 0.7 + 0.6: four picks.
    const rows = [
      row("RB", 0.3),
      row("RB", 0.3),
      row("WR", 0.35),
      row("WR", 0.35),
      row("TE", 0.3),
      row("QB", 0.4),
    ];
    expect(goingBy(odds(rows))!.positions).toEqual([
      { position: "RB", count: 1 },
      { position: "WR", count: 1 },
      { position: "TE", count: 1 },
      { position: "QB", count: 1 },
    ]);
  });

  it("is nothing when nobody is expected to go", () => {
    expect(goingBy(odds([row("QB", 1), row("RB", 0.9)]))).toBeNull();
    expect(goingBy(odds([]))).toBeNull();
  });

  it("is nothing until the table is ready", () => {
    for (const status of ["pending", "none", "noTeam"] as const) {
      expect(goingBy(odds([row("RB", 0)], { status }))).toBeNull();
    }
  });

  it("counts to the pick after on the person's own turn", () => {
    const mine = odds([row("RB", 1, 0.1), row("RB", 1, 0.2), row("WR", 1, 0.2)], {
      showNext: false,
    });
    const going = goingBy(mine)!;
    expect(going.by).toBe("4.06");
    expect(going.positions).toEqual([
      { position: "RB", count: 2 },
      { position: "WR", count: 1 },
    ]);
  });

  it("passes over a player without a chance or a position", () => {
    const going = goingBy(
      odds([row(null, 0), row("RB", Number.NaN), row("RB", 0), row("WR", 1, null)], {
        showNext: true,
      }),
    )!;
    expect(going.positions).toEqual([{ position: "RB", count: 1 }]);
    expect(goingBy(odds([row("RB", 1, null)], { showNext: false }))).toBeNull();
  });

  it("holds a chance outside 0 to 1 to that range", () => {
    expect(goingBy(odds([row("RB", -3), row("WR", 7)]))!.positions).toEqual([
      { position: "RB", count: 1 },
    ]);
  });

  it("is worded with the pick, or without one", () => {
    const going = goingBy(odds([row("RB", 0), row("RB", 0), row("QB", 0)]))!;
    expect(goingHead(going)).toBe("Likely gone by 3.07");
    expect(goingWords(going)).toBe("Likely gone by 3.07: 2 RB, 1 QB");
    const unnamed = goingBy(odds([row("RB", 0)], { nextLabel: null }))!;
    expect(goingWords(unnamed)).toBe("Likely gone by your next pick: 1 RB");
  });
});

describe("in Who lasts", () => {
  const show = (state: DraftState) => {
    const store = { state, subscribe: () => () => undefined } as unknown as DraftStore;
    const none = () => undefined;
    render(
      <LivePanel
        store={store}
        slot={7}
        onChooseSlot={none}
        onRetry={none}
        now={() => NOW}
        initialTab="odds"
      />,
    );
  };
  const line = () => document.querySelector(".otc-going");
  const parts = () => [...(line()?.querySelectorAll(".otc-going-one") ?? [])];

  it("stands above the table, and adds up to about the picks before theirs", () => {
    show(demoState({ picksMade: 26 }));
    expect(line()?.querySelector(".otc-going-head")?.textContent).toBe("Likely gone by 3.07");
    const counts = parts().map((part) => Number(part.querySelector("b")?.textContent));
    // Four teams pick before 3.07.
    const sum = counts.reduce((all, count) => all + count, 0);
    expect(sum).toBeGreaterThanOrEqual(3);
    expect(sum).toBeLessThanOrEqual(5);
    expect([...counts].sort((a, b) => b - a)).toEqual(counts);
    const table = screen.getByRole("table", { name: "Chance each player is still available" });
    expect(line()!.compareDocumentPosition(table) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("counts to the pick after on the person's own turn", () => {
    show(demoState({ picksMade: 30 }));
    expect(line()?.querySelector(".otc-going-head")?.textContent).toMatch(/^Likely gone by 4\./);
    expect(parts().length).toBeGreaterThan(0);
  });

  it("marks the position the table is narrowed to", () => {
    show(demoState({ picksMade: 26 }));
    const first = parts()[0]!;
    const position = first.textContent.trim().split(" ")[1]!;
    expect(first.getAttribute("data-chosen")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: position }));
    expect(parts()[0]!.getAttribute("data-chosen")).toBe("true");
    expect(parts().filter((part) => part.getAttribute("data-chosen") === "true")).toHaveLength(1);
  });

  it("is not in an auction, which has no pick to wait for", () => {
    show(auctionState());
    expect(line()).toBeNull();
  });
});
