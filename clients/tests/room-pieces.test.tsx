/** The website's turn-screen pieces in a draft room's panel (#3248): folded to a line. */
import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { buildView } from "../src/core/view";
import { reduce } from "../src/core/state";
import type { ChannelMessage } from "../src/core/messages";
import { demoMessages } from "../src/demo/scenario";
import { RoomPieces } from "../src/extension/room-pieces";
import { Panel } from "../src/ui/Panel";
import { NOW, demo, demoState } from "./helpers";

afterEach(() => {
  cleanup();
  localStorage.clear();
});

const WAITS = [
  { position: "RB", now: 228, later: 172, have: 0, spots: 2, full: false },
  { position: "TE", now: 176, later: 151, have: 0, spots: 1, full: false },
];

const turn = (name: string, position: string) => ({
  pickNo: 42,
  position,
  runs: 100,
  times: 55,
  players: [{ playerId: "sleeper:955", name, times: 55, nflTeam: null }],
});

/** The person's turn; `gaps`: how far the first options are behind the best. `older`: a
 * server that sends neither field. */
function show(gaps: readonly number[], tab: "advice" | "odds" = "advice", older = false) {
  const message = structuredClone(
    demoMessages(demo({ picksMade: 30 })).find((m) => m.type === "advice"),
  ) as any;
  const advice = message.advice.advice;
  advice.orderedBy = "planner";
  gaps.forEach((gap, i) => (advice.options[i].behindBest = gap));
  if (older) delete message.advice.waiting;
  else {
    message.advice.waiting = WAITS;
    advice.nextPicks = gaps.map((_, i) => ({
      playerId: advice.options[i].playerId,
      turns: [i === 0 ? turn("Harold Fannin", "TE") : turn("Mike Evans", "WR")],
    }));
  }
  const state = reduce(demoState({ picksMade: 30 }), {
    kind: "message",
    message: message as Extract<ChannelMessage, { type: "advice" }>,
  });
  return render(
    <RoomPieces>
      <Panel
        view={buildView(state, 7, NOW)}
        onChooseSlot={() => {}}
        onRetry={() => {}}
        initialTab={tab}
        waitCosts
      />
    </RoomPieces>,
  );
}

describe("the panel in a draft room", () => {
  it("says whom a toss-up leads to, and opens the table without the page's storage", () => {
    show([0, 1, 20]);
    expect(screen.getByText(/: then a tight end\.$/)).toBeTruthy();
    expect(screen.queryByRole("table", { name: /get next/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Show who" }));
    const table = screen.getByRole("table", { name: "Who you'd probably get next" });
    expect(within(table).getByText("Fannin")).toBeTruthy();
    // No page of ours stands behind it, so a name has nothing to open.
    expect(within(table).queryByRole("button")).toBeNull();
    expect(localStorage.length).toBe(0);
    // Drawn anew (the panel folded and opened): still open in this draft.
    cleanup();
    show([0, 1, 20]);
    fireEvent.click(screen.getByRole("button", { name: "Hide" }));
    expect(screen.queryByRole("table", { name: /get next/ })).toBeNull();
  });

  it("keeps both behind Why for a clear best pick, though the screen is wide", () => {
    show([0, 20, 30]);
    expect(screen.queryByRole("button", { name: "Show who" })).toBeNull();
    expect(screen.queryByText(/falls off most/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Why" }));
    expect(screen.getByRole("button", { name: "Show who" })).toBeTruthy();
    expect(screen.getByText(/Running back falls off most/)).toBeTruthy();
  });

  it("starts what waiting costs as one row on Who lasts", () => {
    show([0, 20, 30], "odds");
    const costs = screen.getByRole("region", { name: "What waiting costs" });
    expect(costs.getAttribute("data-open")).toBe("false");
    fireEvent.click(within(costs).getByRole("button", { name: "Show" }));
    expect(costs.getAttribute("data-open")).toBe("true");
  });

  it("leaves both out with a server that doesn't send them", () => {
    show([0, 1, 20], "advice", true);
    expect(screen.queryByRole("button", { name: "Show who" })).toBeNull();
    cleanup();
    show([0, 1, 20], "odds", true);
    expect(screen.queryByRole("region", { name: "What waiting costs" })).toBeNull();
  });
});
