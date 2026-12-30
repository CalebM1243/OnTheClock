/** The website's Opponents tab on a phone (#3078): a face and a chance for each team before
 * the person's turn, the rest behind a tap. The extension's panel keeps its own list. */
import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { buildView, type OpponentsView } from "../src/core/view";
import { WithFaces } from "../src/dashboard/OpponentsPhone";
import { OpponentsTab, type OpponentsTabProps } from "../src/ui/Opponents";
import { demoState, NOW } from "./helpers";

afterEach(cleanup);

const seen = (picksMade: number, slot: number): OpponentsView =>
  buildView(demoState({ picksMade, slot }), slot, NOW).opponents;

const tab = (opponents: OpponentsView, more: Partial<OpponentsTabProps> = {}) => (
  <WithFaces>
    <OpponentsTab opponents={opponents} hasMe onSayPresence={undefined} {...more} />
  </WithFaces>
);
const teams = (container: Element, later = false) => [
  ...container.querySelectorAll(`.otd-opps[data-after="${String(later)}"] .otd-opp`),
];
const names = (team: Element | undefined) =>
  [...(team?.querySelectorAll(".otc-turn-player") ?? [])].map((one) => one.textContent);
const ats = (team: Element | undefined) =>
  [...(team?.querySelectorAll(".otc-turn-at") ?? [])].map((one) => one.textContent);
const header = (team: Element | undefined) => team?.querySelector("button.otd-opp-top") as Element;

describe("the Opponents tab with faces", () => {
  it("on the person's turn gives one face for each pick of a team, all closed", () => {
    const opponents = seen(30, 7);
    const { container } = render(tab(opponents));
    screen.getByText(/^\d+ teams before your next turn, if you take none of these$/);
    const before = teams(container);
    expect(before.length).toBeGreaterThanOrEqual(4);
    for (const team of before) {
      const row = opponents.rows.find((one) => one.name === team.getAttribute("aria-label"));
      const picks = opponents.upcoming.filter((pick) => pick.managerId === row?.managerId);
      expect(team.getAttribute("data-open")).toBe("false");
      expect(ats(team)).toEqual(picks.map((pick) => `At ${pick.pick}`));
      expect(team.querySelectorAll(".op-pic")).toHaveLength(picks.length);
      expect(team.querySelector("[role=radiogroup]")).toBeNull();
    }
  });

  it("while waiting shows the team on the clock first and open, and a second man for one pick", () => {
    const { container } = render(tab(seen(27, 7)));
    screen.getByText(/teams pick before your next turn$/);
    const [first, second] = teams(container);
    expect(first?.getAttribute("data-clock")).toBe("true");
    expect(header(first).getAttribute("aria-expanded")).toBe("true");
    expect(names(first)).toHaveLength(3);
    expect(names(second)).toHaveLength(2);
    // The pick leads the first name only.
    expect(ats(second)[1]).toBe("");
  });

  it("speaks of the two picks when two come in a row", () => {
    render(tab(seen(11, 12)));
    screen.getByText("11 teams after your two picks, if you take none of these");
    expect(screen.queryByText("After your next turn")).toBeNull();
  });

  it("opens a team for the rest, and keeps it open when a pick comes in", () => {
    const say = vi.fn();
    const { container, rerender } = render(tab(seen(26, 7), { onSayPresence: say }));
    const name = teams(container)[2]?.getAttribute("aria-label") ?? "";
    fireEvent.click(header(teams(container)[2]));
    const switchOf = () => screen.getByRole("radiogroup", { name: `Who picks for ${name}` });
    expect(names(screen.getByRole("listitem", { name }))).toHaveLength(3);
    rerender(tab(seen(27, 7), { onSayPresence: say }));
    expect(header(screen.getByRole("listitem", { name })).getAttribute("aria-expanded")).toBe(
      "true",
    );
    fireEvent.click(within(switchOf()).getByRole("radio", { name: "On autopick" }));
    expect(say).toHaveBeenCalledWith(expect.any(Number), "autopick");
    fireEvent.click(within(switchOf()).getByRole("radio", { name: "Auto" }));
    expect(say).toHaveBeenCalledTimes(1);
  });

  it("says in the open team why a word did not arrive, and above the list once it is closed", () => {
    const opponents = seen(26, 7);
    const failed = { ...opponents, sayProblem: "The server did not answer." };
    const { container, rerender } = render(tab(opponents, { onSayPresence: vi.fn() }));
    const at = () => teams(container)[2];
    fireEvent.click(header(at()));
    fireEvent.click(within(at() as HTMLElement).getByRole("radio", { name: "Here" }));
    rerender(tab(failed, { onSayPresence: vi.fn() }));
    expect(at()?.querySelector("[role=alert]")?.textContent).toBe("The server did not answer.");
    fireEvent.click(header(at()));
    expect(screen.getByRole("alert").closest(".otd-opp")).toBeNull();
  });

  it("marks a team on autopick, also while closed", () => {
    const opponents = seen(30, 7);
    const rows = opponents.rows.map((row, at) => ({
      ...row,
      autopick: at === 0 ? 0.8 : null,
      presence: at === 1 ? ("autopick" as const) : ("auto" as const),
    }));
    const { container } = render(tab({ ...opponents, rows }));
    const marks = [...container.querySelectorAll(".otd-opp-auto")].map((one) => one.textContent);
    expect(marks).toEqual(["Likely on autopick", "autopick"]);
  });

  it("without fresh predictions shows each team's roster and next pick", () => {
    const opponents = seen(27, 7);
    const rows = opponents.rows.map((row) => ({ ...row, likely: [] }));
    const { container } = render(
      tab({ ...opponents, rows, upcoming: [], note: "Predictions are on their way." }),
    );
    expect(container.querySelector(".otc-turn-likely")).toBeNull();
    expect(container.querySelectorAll(".otc-opp-roster")).toHaveLength(rows.length);
    expect(container.querySelectorAll(".otd-opp-next")).toHaveLength(rows.length);
    screen.getByText("Predictions are on their way.");
  });

  it("keeps the later teams short, under their divider", () => {
    const { container } = render(tab(seen(27, 7)));
    screen.getByText("After your next turn");
    const later = teams(container, true);
    expect(later.length).toBeGreaterThan(0);
    for (const team of later) expect(team.querySelector(".otc-turn-likely")).toBeNull();
  });
});

describe("where the tab stays as it was", () => {
  const plain = (opponents: OpponentsView, more: Partial<OpponentsTabProps> = {}) =>
    render(<OpponentsTab opponents={opponents} hasMe onSayPresence={undefined} {...more} />)
      .container;

  it("in an auction", () => {
    const opponents = seen(27, 7);
    const rows = opponents.rows.map((row) => ({ ...row, budget: "$54 left · bids up to $40" }));
    const auction = { ...opponents, upcoming: [], rows };
    expect(render(tab(auction)).container.isEqualNode(plain(auction))).toBe(true);
  });

  it("beside the laptop's column", () => {
    const opponents = seen(27, 7);
    const { container } = render(tab(opponents, { column: true }));
    expect(container.isEqualNode(plain(opponents, { column: true }))).toBe(true);
  });

  it("in the extension's panel", () => {
    const panel = plain(seen(30, 7));
    expect(panel.querySelector(".otc-chips")).not.toBeNull();
    expect(panel.querySelector(".otd-opp")).toBeNull();
  });
});
