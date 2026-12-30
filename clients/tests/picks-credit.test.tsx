/** The credit on pages that show Fantasy Football Calculator's average picks (#2918). */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { EMPTY_STATE, reduce, type DraftState } from "../src/core/state";
import { buildView } from "../src/core/view";
import { demoDraftReport, demoMessages } from "../src/demo/scenario";
import { PicksCredit, PICKS_URL } from "../src/site/PicksCredit";
import { Panel } from "../src/ui/Panel";
import { NOW, demo } from "./helpers";

afterEach(cleanup);

describe("the average picks' credit", () => {
  it("names the list and links to it", () => {
    render(<PicksCredit from="ffc" />);
    const link = screen.getByRole("link", { name: "Fantasy Football Calculator" });
    expect(link.getAttribute("href")).toBe(PICKS_URL);
  });

  it.each(["sleeper", undefined] as const)("says nothing for %s", (from) => {
    const { container } = render(<PicksCredit from={from} />);
    expect(container.textContent).toBe("");
  });
});

const NAME = "Fantasy Football Calculator";

/** The demo draft as someone other than the owner gets it: nobody but the first is listed. */
function draft(theirs: boolean, over = false): DraftState {
  let state = reduce(EMPTY_STATE, { kind: "status", status: { phase: "open" } });
  const take = (message: any) => {
    state = reduce(state, { kind: "message", message });
  };
  for (const message of demoMessages(demo())) {
    const copy = structuredClone(message) as any;
    if (copy.type === "availability" && theirs) {
      copy.report.picksFrom = "ffc";
      copy.report.players.forEach((player: any, n: number) => (player.adp = n === 0 ? 7.7 : 0));
    }
    if (copy.type === "live" && over) {
      copy.feed = "finished";
      Object.assign(copy.snapshot, { status: "complete", onTheClock: null });
    }
    take(copy);
  }
  if (over) take({ ...demoDraftReport(), ...(theirs ? { picksFrom: "ffc" } : {}) });
  return state;
}

function show(state: DraftState, tab: RegExp) {
  render(<Panel view={buildView(state, 7, NOW)} onChooseSlot={() => {}} onRetry={() => {}} />);
  fireEvent.click(screen.getByRole("tab", { name: tab }));
}

describe("the average picks in a draft", () => {
  it("shows a dash for a player who isn't on their list, and the credit once", () => {
    show(draft(true), /odds|lasts/i);
    const cells = [...document.querySelectorAll(".otc-table .otc-behind")].map(
      (cell) => cell.textContent,
    );
    expect(cells.length).toBeGreaterThan(1);
    expect(cells.filter((text) => text !== "–")).toEqual(["7.7"]);
    expect(screen.getAllByRole("link", { name: NAME })).toHaveLength(1);
  });

  it("credits their list under the draft report", () => {
    show(draft(true, true), /report/i);
    expect(screen.getAllByRole("link", { name: NAME })).toHaveLength(1);
  });

  it.each([
    [false, /odds|lasts/i],
    [true, /report/i],
  ])("says nothing new to the owner (over: %s)", (over, tab) => {
    show(draft(false, over), tab);
    expect(screen.queryByRole("link", { name: NAME })).toBeNull();
  });
});
