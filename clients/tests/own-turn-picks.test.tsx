/** On the person's turn, the Opponents tab and the row of teams name whom the teams before
 * their next pick will likely take (issue #2463). */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { buildView } from "../src/core/view";
import { OpponentsTab } from "../src/ui/Opponents";
import { TurnRail } from "../src/ui/Rails";
import { demoState, NOW } from "./helpers";

afterEach(cleanup);

const AS_IF = "Counted as if you take nobody they want.";
const seen = (picksMade: number, slot: number) =>
  buildView(demoState({ picksMade, slot }), slot, NOW).opponents;
const chips = (card: Element | null) => card?.querySelectorAll(".otc-chip").length ?? 0;

describe("on the person's turn", () => {
  it("names likely picks for every team before their next turn, on the tab", () => {
    const { container } = render(
      <OpponentsTab opponents={seen(30, 7)} hasMe onSayPresence={undefined} />,
    );
    expect(screen.getByText(/teams pick before your next turn/)).toBeTruthy();
    expect(screen.getByText(AS_IF)).toBeTruthy();
    const before = [...container.querySelectorAll('.otc-opps[data-after="false"] .otc-opp')];
    expect(before.length).toBeGreaterThan(0);
    for (const card of before) expect(chips(card)).toBeGreaterThanOrEqual(3);
    // Short names: every team has a line, and the tab is narrow.
    expect(before[0]?.querySelector(".otc-chip")?.textContent).toMatch(/^[A-Z]\. /);
  });

  it("shows both picks of a team that picks twice, in the row of teams", () => {
    const opponents = seen(30, 7);
    const twice = opponents.upcoming.filter(
      (pick) => pick.managerId === opponents.upcoming[0]?.managerId,
    );
    expect(twice).toHaveLength(2);
    const { container } = render(<TurnRail opponents={opponents} />);
    expect(screen.getByText(AS_IF)).toBeTruthy();
    const led = [...container.querySelectorAll(".otc-turn-at")].map((one) => one.textContent);
    expect(led).toContain(`At ${twice[0]?.pick ?? ""}`);
    expect(led).toContain(`At ${twice[1]?.pick ?? ""}`);
  });

  it("says after your two picks when two come in a row", () => {
    const opponents = seen(11, 12);
    render(<TurnRail opponents={opponents} />);
    expect(screen.getByText("11 teams after your two picks")).toBeTruthy();
    cleanup();
    render(<OpponentsTab opponents={opponents} hasMe onSayPresence={undefined} />);
    expect(screen.getByText("11 teams pick after your two picks")).toBeTruthy();
    expect(screen.queryByText("After your next turn")).toBeNull();
  });

  it("looks as before when the report names no picks", () => {
    const state = demoState({ picksMade: 30 });
    const report = structuredClone(state.report);
    Object.assign(report ?? {}, { upcomingPicks: [] });
    const { opponents } = buildView({ ...state, report }, 7, NOW);
    const { container } = render(
      <OpponentsTab opponents={opponents} hasMe onSayPresence={undefined} />,
    );
    expect(screen.queryByText(AS_IF)).toBeNull();
    expect(container.querySelectorAll(".otc-chip")).toHaveLength(0);
  });
});

describe("while another team is up", () => {
  it("says nothing about the person's turn", () => {
    render(<TurnRail opponents={seen(26, 7)} />);
    expect(screen.queryByText(AS_IF)).toBeNull();
  });
});
