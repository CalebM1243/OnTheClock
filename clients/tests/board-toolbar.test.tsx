// The Board page's toolbar (#1966): where the count and the list's words stand, the search,
// and which tier it names once it has stuck.
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { tierAt } from "../src/board/Toolbar";
import { TiersView } from "../src/board/views";
import type { BoardOut, BoardPlayer } from "../src/core/api.gen";

afterEach(cleanup);

const player = (n: number, position: string): BoardPlayer => ({
  playerId: `sleeper:${n}`,
  name: `Player ${n}`,
  position,
  team: "KC",
  points: 300 - n,
  value: 100 - n,
  valueRank: n,
  overallTier: n,
  positionTier: 1,
  adp: n,
  adpGap: 0,
  label: null,
  adpChange: null,
  injury: null,
  bye: null,
});

const board = {
  season: "2027",
  standsInFor: null,
  picksFrom: "sleeper",
  unread: false,
  teams: 12,
  players: [player(1, "RB"), player(2, "WR")],
  adpDays: null,
  historyDays: 0,
  researchUsed: false,
} as unknown as BoardOut;
const notes = { byId: new Map() } as never;

const show = (dynasty = false) =>
  render(<TiersView board={board} notes={notes} dynasty={dynasty} />);

const follows = (a: Element, b: Element): boolean =>
  (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0;

describe("the toolbar over the tiers", () => {
  it("leaves the title to screen readers and puts the count after the list", () => {
    const { container } = show();
    expect(screen.getByRole("heading", { name: "Overall tiers" }).className).toBe("otb-sr");
    const count = screen.getByRole("status");
    expect(count.textContent).toBe("2 players in 2 tiers · 2027 projections");
    const rows = container.querySelectorAll(".otb-row");
    expect(follows(rows[rows.length - 1] as Element, count)).toBe(true);
  });

  it("keeps a dynasty league's line above the list", () => {
    const { container } = show(true);
    const line = screen.getByRole("link", { name: "Dynasty values" }).closest("p") as Element;
    expect(follows(line, container.querySelector(".otb-row") as Element)).toBe(true);
  });

  it("closes the search, which empties it and returns to the chosen position", () => {
    show();
    const field = screen.getByRole<HTMLInputElement>("searchbox");
    field.focus();
    fireEvent.input(field, { target: { value: "Player 2" } });
    expect(screen.getByRole("status").textContent).toContain("1 players");
    fireEvent.click(screen.getByRole("button", { name: "Close the search" }));
    expect(field.value).toBe("");
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "All" }));
    expect(screen.getByRole("status").textContent).toContain("2 players");
  });
});

describe("the tier in view", () => {
  it("is the last one that starts above the toolbar's foot", () => {
    const section = document.createElement("section");
    for (const [name, top] of [
      ["Tier 1", -300],
      ["Tier 2", 40],
      ["Tier 3", 400],
    ] as const) {
      const tier = document.createElement("div");
      tier.className = "otb-tier";
      const badge = document.createElement("span");
      badge.className = "otb-tier-badge";
      badge.textContent = name;
      tier.append(badge);
      tier.getBoundingClientRect = () => ({ top }) as DOMRect;
      section.append(tier);
    }
    expect(tierAt(section, 56)).toBe("Tier 2");
    expect(tierAt(section, -400)).toBe("");
  });
});
