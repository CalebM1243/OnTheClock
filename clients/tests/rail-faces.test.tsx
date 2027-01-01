/** The draft page's left column: a face, a name and a chance in line for whom each team
 * before the person will likely take, and an Opponents tab that repeats none of it (#2805). */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { buildView, type OpponentsView } from "../src/core/view";
import { OpponentsTab } from "../src/ui/Opponents";
import { TurnRail } from "../src/ui/Rails";
import { demoState, NOW } from "./helpers";

afterEach(cleanup);

const seen = (picksMade: number, slot: number) =>
  buildView(demoState({ picksMade, slot }), slot, NOW).opponents;
const rows = (container: Element) => [...container.querySelectorAll(".otc-turn-likely li")];

describe("the column of teams before the person", () => {
  it("gives each likely player a picture, a short name and a chance in one row", () => {
    const { container } = render(<TurnRail opponents={seen(27, 7)} />);
    expect(rows(container).length).toBeGreaterThan(0);
    for (const row of rows(container)) {
      expect(row.querySelector(".op-pic.op-s")).not.toBeNull();
      expect(row.querySelector(".otc-turn-player")?.textContent).not.toBe("");
      expect(row.querySelector("b")?.textContent).toMatch(/%$/);
    }
    expect(container.querySelector(".otc-rail-title")?.textContent).toMatch(
      /^\d+ teams? before your next turn$/,
    );
  });

  it("names one player for each pick, led by the pick, when a team picks twice", () => {
    const opponents = seen(30, 7);
    const { container } = render(<TurnRail opponents={opponents} />);
    const led = [...container.querySelectorAll('.otc-turn-likely[data-led="true"]')];
    expect(led.length).toBeGreaterThan(0);
    for (const list of led) {
      expect(list.querySelectorAll("li")).toHaveLength(2);
      expect(list.querySelectorAll(".otc-turn-at")).toHaveLength(2);
    }
  });

  it("shows only what a team can spend and whom it wants in an auction", () => {
    const opponents = seen(27, 7);
    const auction: OpponentsView = {
      ...opponents,
      upcoming: [],
      rows: opponents.rows.map((row) => ({ ...row, budget: "$54 left · bids up to $40" })),
    };
    const { container } = render(<TurnRail opponents={auction} />);
    expect(screen.getAllByText("$54 left · bids up to $40").length).toBe(auction.rows.length);
    expect(container.querySelector(".otc-turn-pick")).toBeNull();
    expect(container.querySelector(".otc-turn-at")).toBeNull();
  });

  it("draws no list for a team with no likely names", () => {
    const opponents = seen(27, 7);
    const none: OpponentsView = {
      ...opponents,
      upcoming: [],
      rows: opponents.rows.map((row) => ({ ...row, likely: [] })),
    };
    const { container } = render(<TurnRail opponents={none} />);
    expect(container.querySelector(".otc-turn-likely")).toBeNull();
    expect(container.querySelectorAll(".otc-turn").length).toBe(none.rows.length);
  });

  it("holds fifteen other teams", () => {
    const opponents = seen(27, 7);
    const [one] = opponents.rows;
    const many: OpponentsView = {
      ...opponents,
      rows: Array.from({ length: 15 }, (_, i) => ({
        ...one!,
        managerId: `m${i}`,
        name: `Made Up ${i}`,
        beforeMe: true,
      })),
    };
    const { container } = render(<TurnRail opponents={many} />);
    expect(container.querySelectorAll(".otc-turn")).toHaveLength(15);
  });
});

describe("the Opponents tab beside the column", () => {
  it("keeps every team's roster and drops the likely picks", () => {
    const opponents = seen(27, 7);
    const { container } = render(
      <OpponentsTab opponents={opponents} hasMe onSayPresence={undefined} column />,
    );
    expect(container.querySelectorAll(".otc-opp")).toHaveLength(opponents.rows.length);
    expect(container.querySelectorAll(".otc-opp-roster")).toHaveLength(opponents.rows.length);
    expect(container.querySelector(".otc-chips")).toBeNull();
    expect(screen.queryByText(/before your next turn/)).toBeNull();
  });

  it("is whole without the column", () => {
    const { container } = render(
      <OpponentsTab opponents={seen(27, 7)} hasMe onSayPresence={undefined} />,
    );
    expect(container.querySelector(".otc-chips")).not.toBeNull();
    expect(screen.getByText(/before your next turn/)).toBeTruthy();
  });
});
