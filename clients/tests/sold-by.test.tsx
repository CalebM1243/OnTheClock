/** What the finder says of a player already taken: in an auction the price, not a pick
 * label (an auction has no rounds). */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { DraftPick } from "../src/core/api.gen";
import { buildView, soldBy } from "../src/core/view";
import { Panel } from "../src/ui/Panel";
import { NOW, auctionState, demoState } from "./helpers";

afterEach(cleanup);

const pick = (change: Partial<DraftPick>): DraftPick =>
  ({ pickNo: 33, isKeeper: false, auctionAmount: 27, ...change }) as DraftPick;

describe("soldBy", () => {
  it("says the price in an auction, only the team with no price", () => {
    expect(soldBy("Team 1", pick({}), true, 10)).toBe("Team 1, $27");
    expect(soldBy("Team 1", pick({ auctionAmount: 0 }), true, 10)).toBe("Team 1, $0");
    expect(soldBy("Team 1", pick({ auctionAmount: null }), true, 10)).toBe("Team 1");
  });

  it("says keeper for a keeper, in either kind of draft", () => {
    expect(soldBy("Team 1", pick({ isKeeper: true }), true, 10)).toBe("Team 1, keeper");
    expect(soldBy("Team 1", pick({ isKeeper: true }), false, 10)).toBe("Team 1, keeper");
  });

  it("keeps the pick label in a snake draft, whatever a price says", () => {
    expect(soldBy("Team 1", pick({ pickNo: 33 }), false, 10)).toBe("Team 1, 4.03");
  });
});

/** The demo with its picks sold in an auction: priced, one without a price, one kept. */
function sold() {
  const state = structuredClone(demoState({ picksMade: 30 }));
  const snapshot = state.live!.snapshot as unknown as { context: any; picks: any[] };
  snapshot.context.settings.draftType = "auction";
  // An auction's advice is its value sheet; without one the panel says it can't be read.
  (state as any).advice = auctionState().advice;
  snapshot.picks[0].auctionAmount = 186;
  snapshot.picks[1].auctionAmount = null;
  snapshot.picks[2].isKeeper = true;
  snapshot.picks[3].auctionAmount = 1;
  // The demo's advice is a snake draft's; an auction's advice is its value sheet.
  return { ...state, advice: auctionState().advice };
}

describe("in the board's list of taken players", () => {
  it("is priced in an auction, and keeps keepers and unpriced sales apart", () => {
    const taken = buildView(sold(), 7, NOW).finder.taken;
    expect(taken[0]!.by).toMatch(/, \$186$/);
    expect(taken[1]!.by).not.toMatch(/\$|\d\.\d\d$/);
    expect(taken[2]!.by).toMatch(/, keeper$/);
    expect(taken[3]!.by).toMatch(/, \$1$/);
    expect(taken[4]!.by).not.toMatch(/\d\.\d\d$/); // never a pick label
  });

  it("is still a pick label in a snake draft", () => {
    const taken = buildView(demoState({ picksMade: 30 }), 7, NOW).finder.taken;
    expect(taken[0]!.by).toMatch(/, 1\.01$/);
  });

  it("is what the search shows, with a long team name", () => {
    const state = sold();
    const view = buildView(state, 7, NOW);
    const first = view.finder.taken[0]!;
    render(
      <Panel
        view={{
          ...view,
          finder: {
            ...view.finder,
            taken: [{ ...first, by: "A Team With A Very Long Name Indeed, $186" }],
          },
        }}
        onChooseSlot={() => {}}
        onRetry={() => {}}
        initialFinder={{ query: first.name.split(" ").at(-1)!, position: null }}
      />,
    );
    expect(screen.getByRole("list", { name: "Already drafted" }).textContent).toContain(
      "Gone: A Team With A Very Long Name Indeed, $186",
    );
  });
});
