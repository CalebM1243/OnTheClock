/** Six small things around the clock (issue #1490). */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { DraftStore } from "../src/core/state";
import { buildView, type MyTeamView, type OpponentRow } from "../src/core/view";
import type { TextStore } from "../src/dashboard/remembered";
import { demoMessages } from "../src/demo/scenario";
import { LivePanel } from "../src/ui/LivePanel";
import { TeamRail } from "../src/ui/MyTeam";
import { TurnRail, beforeYou } from "../src/ui/Rails";
import { PANEL_CSS } from "../src/ui/styles";
import { demo, demoState, NOW } from "./helpers";

afterEach(cleanup);

const storage = (): TextStore => {
  const data = new Map<string, string>();
  return {
    getItem: (key) => data.get(key) ?? null,
    setItem: (key, value) => void data.set(key, value),
  };
};

describe("the bell", () => {
  it("is in the text color when the board is behind on your turn", () => {
    expect(PANEL_CSS).toContain(
      '.otc-clock[data-mode="mine"][data-behind="true"] .otc-tell summary { color: var(--text); }',
    );
  });

  it("says what it is until the draft runs, and only then", () => {
    const show = (status: "pre_draft" | "drafting") => {
      const store = new DraftStore();
      store.dispatch({ kind: "status", status: { phase: "open" } });
      for (const message of demoMessages(demo())) store.dispatch({ kind: "message", message });
      const state = store.state as unknown as { live: { snapshot: { status: string } } };
      state.live.snapshot.status = status;
      render(
        <LivePanel
          store={store}
          onChooseSlot={() => undefined}
          onRetry={() => undefined}
          slot={7}
          turnSignal={{ storage: storage() }}
        />,
      );
      return document.querySelector(".otc-tell summary")?.textContent ?? null;
    };
    expect(show("pre_draft")).toBe("Tell me when I'm up");
    cleanup();
    expect(show("drafting")).toBe("");
  });
});

describe("before the draft", () => {
  it("has nobody on the clock, and counts the teams before you", () => {
    const state = demoState({ picksMade: 0 }) as unknown as {
      live: { snapshot: { status: string } };
    };
    state.live.snapshot.status = "pre_draft";
    const { opponents } = buildView(state as never, 7, NOW);
    expect(opponents.notStarted).toBe(true);
    expect(opponents.rows.some((row: OpponentRow) => row.onTheClock)).toBe(false);
    render(<TurnRail opponents={opponents} />);
    expect(screen.queryByText("On the clock")).toBeNull();
    expect(screen.getByText("6 teams pick before you")).toBeTruthy();
  });

  it("speaks of your next turn once it runs", () => {
    expect(beforeYou(11)).toBe("11 teams pick before your next turn");
    expect(beforeYou(1, true)).toBe("1 team picks before you");
  });
});

it("keeps the clock's second line to one line between turns", () => {
  expect(PANEL_CSS).toContain(
    '.otc-clock[data-mode="waiting"] .otc-clock-sub { display: block; white-space: nowrap;',
  );
});

it("writes SFLX in My team, and SUPERFLEX for a screen reader", () => {
  const row = { slot: "SUPERFLEX", name: null, playerId: null, position: null, pick: null };
  const me = {
    needs: [],
    finished: false,
    bestBall: false,
    sheet: { summary: "0 of 1", rows: [row], byPosition: false, bench: [], benchOpen: 0 },
  } as unknown as MyTeamView;
  render(<TeamRail me={me} picker={null} />);
  expect(screen.getByText("SFLX").getAttribute("aria-hidden")).toBe("true");
  expect(screen.getByText("SUPERFLEX").className).toBe("otc-sr");
});
