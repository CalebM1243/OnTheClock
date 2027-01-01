/** The person's turn at a glance (#1485, #1486, #1502): an answer still being worked out
 * looks unfinished but never for long, a name that changes is said, and a pick just made
 * keeps its card until the next plan is ready. */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ChannelMessage } from "../src/core/messages";
import { EMPTY_STATE, reduce, type DraftState } from "../src/core/state";
import { BEST_SO_FAR, LANDED_MS, UNFINISHED_MS, WORKING, buildView } from "../src/core/view";
import { demoMessages } from "../src/demo/scenario";
import { Panel, SAID_MS, SEEN_MS } from "../src/ui/Panel";
import { spokenLine } from "../src/ui/spoken";
import { NOW, auctionState, demo, demoState } from "./helpers";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const say = (state: DraftState, message: ChannelMessage, heardAt = NOW): DraftState =>
  reduce(state, { kind: "message", message, heardAt });

const message = (
  made: number,
  type: ChannelMessage["type"],
  change: (m: any) => void = () => {},
) => {
  const found = structuredClone(
    demoMessages(demo({ picksMade: made })).find((m) => m.type === type),
  );
  change(found);
  return found!;
};

/** Pick 31 is the person's (12 teams, 7th): the board says so at NOW, and the advice on
 * hand is the plan from a pick ago. */
const turnBegins = (at = NOW) => say(demoState({ picksMade: 29 }), message(30, "live"), at);

const answer = (pending: boolean, change: (m: any) => void = () => {}) =>
  message(30, "advice", (m) => {
    m.planPending = pending;
    change(m);
  });

/** The second option first. */
const swap = (m: any) => {
  const options = m.advice.advice.options;
  [options[0], options[1]] = [options[1], options[0]];
  options[0].behindBest = 0;
  options[1].behindBest = 5;
};

const view = (state: DraftState, now = NOW) => buildView(state, 7, now);
const draw = (state: DraftState, now = NOW) => (
  <Panel view={view(state, now)} onChooseSlot={() => {}} onRetry={() => {}} />
);
const card = () => document.querySelector(".otc-card-lead")!;

describe("an unfinished answer", () => {
  it("is unfinished for an earlier board and while the check runs, then final", () => {
    for (const state of [turnBegins(), say(turnBegins(), answer(true))]) {
      const advice = view(state).advice;
      expect([advice.pending, advice.title]).toEqual(["working", WORKING]);
    }
    const final = view(say(turnBegins(), answer(false))).advice;
    expect([final.pending, final.title]).toEqual([null, "Best pick now"]);
  });

  it("is drawn without the amber, with 'so far', and marked busy", () => {
    render(draw(say(turnBegins(), answer(true))));
    expect(card().getAttribute("data-working")).toBe("true");
    expect(card().getAttribute("data-mine")).toBe("false");
    expect(card().getAttribute("aria-busy")).toBe("true");
    expect(screen.getByText("so far")).toBeTruthy();
    expect(screen.queryByText("Updating for the latest pick…")).toBeNull();
  });

  it("keeps the Updating line for when the card is scrolled away", () => {
    render(draw(turnBegins()));
    const line = screen.getByText("Updating for the latest pick…");
    expect(line.getAttribute("data-quiet")).toBe("true");
    const body = line.parentElement!;
    Object.defineProperty(body, "scrollTop", { value: 300 });
    fireEvent.scroll(body);
    expect(body.getAttribute("data-scrolled")).toBe("true");
  });

  it("is taken as the answer after four seconds", () => {
    for (const state of [turnBegins(), say(turnBegins(), answer(true))]) {
      expect(view(state, NOW + UNFINISHED_MS - 1).advice.pending).toBe("working");
      const late = view(state, NOW + UNFINISHED_MS).advice;
      expect([late.pending, late.title]).toEqual(["soFar", BEST_SO_FAR]);
    }
    render(draw(say(turnBegins(), answer(true)), NOW + UNFINISHED_MS));
    expect(card().getAttribute("data-working")).toBe("false");
    expect(card().getAttribute("data-mine")).toBe("true");
    expect(screen.queryByText("so far")).toBeNull();
  });

  it("is taken as the answer with 15 seconds or less on the clock", () => {
    const state = say(turnBegins(), answer(true));
    const snapshot = state.live!.snapshot;
    const seconds = view(state).clock!.secondsLeft!;
    expect(seconds).toBeGreaterThan(20);
    // The same moment, heard so late that the wait itself is not yet four seconds.
    const later = NOW + (seconds - 15) * 1000;
    const heard = { ...state, turnSince: { pickNo: snapshot.onTheClock!.pickNo, at: later } };
    expect(view(heard, later - 1000).advice.pending).toBe("working");
    expect(view(heard, later).advice.pending).toBe("soFar");
  });

  it("counts again for the second of two picks in a row", () => {
    const first = turnBegins();
    const next = say(first, message(31, "live"), NOW + 60_000);
    expect(next.turnSince?.pickNo).not.toBe(first.turnSince?.pickNo);
  });

  it("gives way to a lost connection", () => {
    const lost = { ...say(turnBegins(), answer(true)), troubleSince: NOW - 7000 };
    const advice = view(lost).advice;
    expect(advice.pending).toBeNull();
    expect(advice.title).toMatch(/^Best pick as of /);
  });

  it("never happens in an auction, or between turns", () => {
    expect(view(auctionState()).advice.pending).toBeNull();
    expect(view(demoState({ picksMade: 27 })).advice.pending).toBeNull();
  });
});

describe("'Was NAME a moment ago.'", () => {
  const first = () => say(turnBegins(), answer(true));
  const settled = () => say(first(), answer(false, swap));
  const shown = () => view(first()).advice.best!.name;
  const was = () => screen.queryByText(/a moment ago\./)?.textContent ?? null;

  async function run(after: number) {
    vi.useFakeTimers({ now: NOW });
    const drawn = render(draw(first()));
    await act(async () => void (await vi.advanceTimersByTimeAsync(after)));
    await act(() => drawn.rerender(draw(settled())));
    await act(async () => void (await vi.advanceTimersByTimeAsync(100)));
    return drawn;
  }

  it("is said for five seconds when the name had been up for a second", async () => {
    await run(SEEN_MS);
    expect(was()).toBe(`Was ${shown()} a moment ago.`);
    await act(async () => void (await vi.advanceTimersByTimeAsync(SAID_MS)));
    expect(was()).toBeNull();
  });

  it("is not said for a name that was barely up", async () => {
    await run(SEEN_MS - 100);
    expect(was()).toBeNull();
  });

  it("waits for the final answer, and goes with the pick", async () => {
    vi.useFakeTimers({ now: NOW });
    const drawn = render(draw(first()));
    await act(async () => void (await vi.advanceTimersByTimeAsync(SEEN_MS)));
    await act(() => drawn.rerender(draw(say(first(), answer(true, swap)))));
    await act(async () => void (await vi.advanceTimersByTimeAsync(100)));
    expect(was()).toBeNull();
    await act(() => drawn.rerender(draw(settled())));
    await act(async () => void (await vi.advanceTimersByTimeAsync(100)));
    expect(was()).not.toBeNull();
    await act(() => drawn.rerender(draw(say(turnBegins(), message(31, "live")))));
    expect(was()).toBeNull();
  });
});

/** The person has just made pick 31: the advice on hand is still the one for it. */
function landed(change: (pick: any) => void = () => {}, from = demoState({ picksMade: 30 })) {
  return say(
    from,
    message(31, "live", (m) => change(m.snapshot.picks.find((p: any) => p.pickNo === 31))),
  );
}

/** The plan for the next pick. */
const planned = (state: DraftState) =>
  say(
    state,
    message(31, "advice", (m) => (m.advice.pickNo = 34)),
  );

describe("who has been taken, for the card", () => {
  it("goes by the ids the options use, not ESPN's own", () => {
    const state = landed((pick) => (pick.player.platformId = "espn-4242"));
    const { picks } = state.live!.snapshot;
    const { takenIds } = view(state).finder;
    expect(takenIds.has("espn-4242")).toBe(false);
    expect(picks.every((pick) => takenIds.has(pick.player.playerKey))).toBe(true);
  });
});

describe("the moment a pick lands", () => {
  it("shows who was taken, which pick, and the next one", () => {
    const card = view(landed()).advice.landed!;
    const pick = landed().live!.snapshot.picks.find((p) => p.pickNo === 31)!;
    expect(card.name).toBe(pick.player.name);
    expect(card.pick).toBe("3.07");
    expect(card.overall).toBe("31st overall");
    expect(card.role).toMatch(new RegExp(`^Your ${pick.player.position}\\d$`));
    expect(card.next).not.toBeNull();
    expect(card.spoken).toBe(`You took ${pick.player.name}. Planning your next pick…`);
    render(draw(landed()));
    expect(screen.getByText("You drafted")).toBeTruthy();
    expect(screen.getByText(`Planning your next pick, ${card.next}…`)).toBeTruthy();
    // Said by the line that was there before the card, which a screen reader does not skip.
    expect(spokenLine(view(landed()))).toContain(card.spoken.replace(/\.$/, ""));
    expect(document.querySelectorAll('.otc-landed [role="status"]')).toHaveLength(0);
    expect(document.querySelector(".otc-empty")).toBeNull();
  });

  it("says where the next pick is, not that it is being planned, while cut off", () => {
    const next = () => document.querySelector(".otc-landed-next")!.textContent;
    const { rerender } = render(draw(landed()));
    expect(next()).toMatch(/^Planning your next pick, \d+\.\d\d…$/);
    rerender(draw({ ...landed(), troubleSince: NOW - 3000 }));
    expect(next()).toMatch(/^Your next pick is \d+\.\d\d\.$/);
    expect(spokenLine(view({ ...landed(), troubleSince: NOW - 3000 }))).not.toContain("Planning");
  });

  it("does not promise a plan once the draft's feed has stopped", () => {
    const state = landed();
    const stopped = { ...state, live: { ...state.live!, feed: "stopped" as const } };
    render(draw(stopped));
    expect(document.querySelector(".otc-landed-next")!.textContent).toMatch(/^Your next pick is/);
    expect(spokenLine(view(stopped))).not.toContain("Planning");
  });

  it("stays two and a half seconds even with the plan ready, then gives way", () => {
    const state = planned(landed());
    expect(view(state, NOW + LANDED_MS - 1).advice.landed).not.toBeNull();
    expect(view(state, NOW + LANDED_MS).advice.landed).toBeNull();
  });

  it("stays longer while there is no plan yet", () => {
    expect(view(landed(), NOW + 30_000).advice.landed).not.toBeNull();
  });

  it("stays after the last pick, with the way to the report", () => {
    const state = landed();
    const live = structuredClone(state.live!) as any;
    for (const turn of live.snapshot.turns) turn.nextPickNo = null;
    const done = view({ ...state, live }, NOW + 60_000).advice.landed!;
    expect(done.next).toBeNull();
    expect(done.spoken).toMatch(/That was your last pick\.$/);
  });

  it("goes at once when the person is on the clock again, or the pick is undone", () => {
    const state = landed();
    const live = structuredClone(state.live!) as any;
    live.snapshot.onTheClock.managerId = live.snapshot.context.slotToManagerId["7"];
    expect(view({ ...state, live }).advice.landed).toBeNull();
    const undone = say(
      state,
      message(30, "live", (m) => (m.snapshot.version = 99)),
    );
    expect(view(undone).advice.landed).toBeNull();
  });

  it("is not shown for a pick made before anyone was looking, a keeper, or an auction", () => {
    const [live] = demoMessages(demo({ picksMade: 31 }));
    expect(view(say(EMPTY_STATE, live)).advice.landed).toBeNull();
    expect(view(landed((pick) => (pick.isKeeper = true))).advice.landed).toBeNull();
    expect(view(auctionState()).advice.landed).toBeNull();
  });

  it("shows a defense, and leaves the place on the team out without a position", () => {
    const def = view(landed((p) => Object.assign(p.player, { position: "DEF", name: "Lions" })));
    expect(def.advice.landed?.role).toBe("Your DEF1");
    const unknown = view(
      landed((p) => Object.assign(p.player, { position: null, playerKey: "sleeper:0" })),
    );
    expect(unknown.advice.landed?.role).toBeNull();
  });
});

describe("the longer reasons on a phone", () => {
  it("fold behind Why once they don't fit, and stay open once asked for", async () => {
    const tall = vi.spyOn(Element.prototype, "scrollHeight", "get").mockReturnValue(80);
    const short = vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(40);
    const drawn = render(draw(demoState({ picksMade: 30 })));
    await act(() => {});
    await act(() => void fireEvent.click(screen.getByRole("button", { name: "Why" })));
    expect(screen.queryByRole("button", { name: "Why" })).toBeNull();
    // The keyboard's place is on the reasons, not lost with the button.
    expect(document.activeElement).toBe(document.querySelector(".otc-reasons"));
    await act(() => drawn.rerender(draw(say(turnBegins(), answer(false)))));
    expect(screen.queryByRole("button", { name: "Why" })).toBeNull();
    tall.mockRestore();
    short.mockRestore();
  });
});
