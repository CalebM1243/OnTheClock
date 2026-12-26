import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { DraftStore } from "../src/core/state";
import { buildView, startDate } from "../src/core/view";
import { LivePanel } from "../src/ui/LivePanel";
import { demoMessages } from "../src/demo/scenario";

afterEach(cleanup);

const NOW = Date.parse("2027-08-27T23:00:00Z");

function store(startsInSeconds: number | null, { order = true, type = "snake" } = {}) {
  const [live] = demoMessages({ picksMade: 0, slot: 7, lastPickAt: new Date(NOW).toISOString() });
  const snapshot = live.snapshot;
  const made = new DraftStore();
  made.dispatch({ kind: "status", status: { phase: "open" } });
  made.dispatch({
    kind: "message",
    message: {
      ...live,
      snapshot: {
        ...snapshot,
        status: "pre_draft",
        picks: [],
        picksMade: 0,
        context: {
          ...snapshot.context,
          startTime:
            startsInSeconds === null ? null : new Date(NOW + startsInSeconds * 1000).toISOString(),
          settings: { ...snapshot.context.settings, draftType: type as "snake" },
          slotToManagerId: order ? snapshot.context.slotToManagerId : {},
        },
      },
    },
  });
  return made;
}

const clockFor = (made: DraftStore) => buildView(made.state, 7, NOW).clock!;

describe("the wait for a draft to start", () => {
  it("names the day when it is more than a day off", () => {
    const clock = clockFor(store(2 * 86_400));
    expect(clock.headline).toBe(`Starts ${startDate(NOW + 2 * 86_400_000)}`);
    expect(clock.startSeconds).toBeUndefined();
  });

  it("counts down nine minutes, with the first pick under it", () => {
    const clock = clockFor(store(581));
    expect([clock.headline, clock.startSeconds]).toEqual(["Starts in", 581]);
    expect(clock.sub).toMatch(/^Your first pick is 1\.\d\d$/);
    expect(clock.secondsLeft).toBeNull();
  });

  it.each([0, -300])("says it is waiting once the time has passed (%i s)", (left) => {
    const clock = clockFor(store(left));
    expect(clock.headline).toBe("Waiting for the draft to start");
    expect(clock.sub).toBe("This page changes by itself.");
  });

  it("keeps the old words with no start time", () => {
    expect(clockFor(store(null)).headline).toBe("Draft hasn't started");
  });

  it("says when there is no order yet, but not in an auction", () => {
    expect(clockFor(store(600, { order: false })).sub).toBe("Draft order not set yet");
    expect(clockFor(store(600, { order: false, type: "auction" })).sub).not.toContain("order");
  });

  it("says Ready, not Live, and shows the time as the card's figure", () => {
    render(
      <LivePanel
        store={store(581)}
        slot={7}
        now={() => NOW}
        onChooseSlot={() => undefined}
        onRetry={() => undefined}
      />,
    );
    expect(screen.getByRole("timer", { name: "Starts in 9:41" }).textContent).toBe("9:41");
    expect(screen.getByText("Ready")).toBeTruthy();
    expect(screen.queryByText("Live")).toBeNull();
  });
});

describe("the Advice tab before the draft", () => {
  it("says one calm line, with nothing spinning", () => {
    const advice = buildView(store(581).state, 7, NOW).advice;
    expect([advice.status, advice.reason]).toEqual([
      "none",
      "Your advice appears here when the draft starts.",
    ]);
  });
});
