/** The reason that says why an open starting spot is passed over (#923), and the bar's
 * wording once the draft is over. */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { Option } from "../src/core/api.gen";
import { TeamFooter } from "../src/ui/MyTeam";
import {
  TOSS_UP_POINTS,
  buildView,
  openSpotReason,
  openSpots,
  type PanelView,
} from "../src/core/view";
import { NOW, demoState } from "./helpers";

afterEach(cleanup);

const option = (change: Partial<Option>): Option =>
  ({
    playerId: "p",
    name: "A Player",
    position: "RB",
    role: "bench",
    behindBest: 0,
    ...change,
  }) as Option;

const best = option({ name: "Best", position: "RB", role: "bench" });

describe("openSpots", () => {
  const options = [best, option({ name: "Next", position: "TE", behindBest: 3 })];

  it("is said for a bench pick, an open WR spot and few picks left", () => {
    // 1 open starter spot plus 3 spare = 4 picks left at most.
    expect(openSpots(best, options, { WR: 1, BN: 5 }, 4)).toEqual({
      positions: ["WR"],
      rival: null,
    });
  });

  it("is not said when the best pick starts", () => {
    expect(openSpots({ ...best, role: "starter" }, options, { WR: 1 }, 1)).toBeNull();
  });

  it("is not said when only FLEX, K or DEF is open", () => {
    expect(openSpots(best, options, { FLEX: 1, K: 1, DEF: 1, BN: 5 }, 1)).toBeNull();
  });

  it("is not said when no starting spot is open", () => {
    expect(openSpots(best, options, { BN: 4 }, 1)).toBeNull();
  });

  it("is not said early: more picks left than open spots plus three", () => {
    expect(openSpots(best, options, { WR: 1, BN: 5 }, 5)).toBeNull();
    expect(openSpots(best, options, { WR: 1, BN: 5 }, 4)).not.toBeNull();
    // Every open starting spot counts, not only the one said.
    expect(openSpots(best, options, { WR: 1, K: 1, BN: 5 }, 5)).not.toBeNull();
    expect(openSpots(best, options, { WR: 1, K: 1, BN: 5 }, 6)).toBeNull();
  });

  it("lists the open positions in lineup order, and keeps the bench out of the count", () => {
    expect(openSpots(best, options, { TE: 1, QB: 1, BN: 3 }, 2)?.positions).toEqual(["QB", "TE"]);
  });

  it("names a level option at an open position, not one at another or one behind", () => {
    const level = option({ name: "Level WR", position: "WR", behindBest: TOSS_UP_POINTS });
    const behind = option({ name: "Behind WR", position: "WR", behindBest: TOSS_UP_POINTS + 0.1 });
    const wrongPosition = option({ name: "Level RB", position: "RB", behindBest: 0.1 });
    const found = (rest: Option[]) => openSpots(best, [best, ...rest], { WR: 1 }, 1)?.rival;
    expect(found([level])).toEqual({ name: "Level WR", position: "WR" });
    expect(found([wrongPosition, behind])).toBeNull();
  });
});

describe("the level option follows the toss-up line of the kind of answer", () => {
  const opts = [best, option({ name: "Level WR", position: "WR", behindBest: 2.5 })];
  it("is 1 point for a quick answer and 3 for the whole-draft check's", () => {
    expect(openSpots(best, opts, { WR: 1 }, 1, false)?.rival).toBeNull();
    expect(openSpots(best, opts, { WR: 1 }, 1, true)?.rival).toEqual({
      name: "Level WR",
      position: "WR",
    });
    const far = [best, option({ name: "Far WR", position: "WR", behindBest: 3.1 })];
    expect(openSpots(best, far, { WR: 1 }, 1, true)?.rival).toBeNull();
  });
});

describe("openSpotReason", () => {
  it("words one, two and three positions, and a level option", () => {
    expect(openSpotReason({ positions: ["WR"], rival: null })).toBe(
      "WR is still open, but no WR left helps your team more than this pick.",
    );
    expect(openSpotReason({ positions: ["WR", "TE"], rival: null })).toBe(
      "WR and TE are still open, but nobody left there helps your team more than this pick.",
    );
    expect(openSpotReason({ positions: ["QB", "WR", "TE"], rival: null })).toContain(
      "QB, WR and TE are still open",
    );
    expect(openSpotReason({ positions: ["WR"], rival: { name: "Jo Doe", position: "WR" } })).toBe(
      "WR is still open: Jo Doe is as good a pick.",
    );
  });
});

/** The demo on the clock (pick 31), with the person's team and best pick changed. */
function late(change: {
  open: Record<string, number>;
  have: number;
  role?: "starter" | "bench";
  rival?: boolean;
}) {
  const state = structuredClone(demoState({ picksMade: 30 }));
  const mine = state.advice!.advice.managerId;
  const team = state.live!.snapshot.teams.find((candidate) => candidate.managerId === mine)!;
  (team as { openSlots: unknown }).openSlots = change.open;
  (team as { entries: unknown }).entries = Array.from(
    { length: change.have },
    () => team.entries[0],
  );
  const options = state.advice!.advice.advice.options as unknown as Option[];
  options[0] = { ...options[0]!, role: change.role ?? "bench" };
  if (change.rival === true) options[1] = { ...options[1]!, position: "WR", behindBest: 0.4 };
  else options[1] = { ...options[1]!, position: "TE", behindBest: 4 };
  return state;
}

const reasons = (view: PanelView) => view.advice.best?.reasons ?? [];

describe("on the card", () => {
  it("adds the reason, and it takes the place of the 'points ahead' one", () => {
    const view = buildView(late({ open: { WR: 1, BN: 3 }, have: 14 }), 7, NOW);
    expect(reasons(view)).toHaveLength(3);
    expect(reasons(view)).toContain(
      "WR is still open, but no WR left helps your team more than this pick.",
    );
    expect(reasons(view).some((line) => line.includes("ahead of the next option"))).toBe(false);
  });

  it("is not there early in the draft, for a starter, or with a full lineup", () => {
    const said = (view: PanelView) => reasons(view).some((line) => line.includes("still open"));
    expect(said(buildView(late({ open: { WR: 1, BN: 3 }, have: 8 }), 7, NOW))).toBe(false);
    expect(
      said(buildView(late({ open: { WR: 1, BN: 3 }, have: 14, role: "starter" }), 7, NOW)),
    ).toBe(false);
    expect(said(buildView(late({ open: { BN: 3 }, have: 14 }), 7, NOW))).toBe(false);
    expect(said(buildView(late({ open: { K: 1, BN: 3 }, have: 14 }), 7, NOW))).toBe(false);
  });

  it("names a level option at the open position", () => {
    const view = buildView(late({ open: { WR: 1, BN: 3 }, have: 14, rival: true }), 7, NOW);
    expect(
      reasons(view).some((line) => /^WR is still open: .+ is as good a pick\.$/.test(line)),
    ).toBe(true);
  });

  it("is not said while the whole-draft check runs, or for the board before", () => {
    const state = late({ open: { WR: 1, BN: 3 }, have: 14 });
    (state.advice as { planPending?: boolean }).planPending = true;
    expect(reasons(buildView(state, 7, NOW)).some((line) => line.includes("still open"))).toBe(
      false,
    );
    const old = late({ open: { WR: 1, BN: 3 }, have: 14 });
    (old.live!.snapshot as { version: number }).version += 1;
    expect(reasons(buildView(old, 7, NOW)).some((line) => line.includes("still open"))).toBe(false);
  });

  it("is not said for advice that is for the board before, even if it is not yet your turn", () => {
    const old = late({ open: { WR: 1, BN: 3 }, have: 14 });
    (old.live!.snapshot as { version: number }).version += 1;
    // Someone else's pick is now on the clock, so this is not "your turn" any more.
    const clock = old.live!.snapshot.onTheClock!;
    (old.live!.snapshot as { onTheClock: unknown }).onTheClock = {
      ...clock,
      managerId: "someone-else",
      pickNo: clock.pickNo + 1,
    };
    const view = buildView(old, 7, NOW);
    expect(view.advice.fresh).toBe(false);
    expect(reasons(view).some((line) => line.includes("still open"))).toBe(false);
  });

  it("is said on your own turn only, also when the card has no 'best option' chance", () => {
    // Between turns, with the chance to be the best option left out: the three-reason
    // limit would no longer hide the line, so the turn has to.
    const waiting = structuredClone(demoState({ picksMade: 26 }));
    const mine = waiting.advice!.advice.managerId;
    const team = waiting.live!.snapshot.teams.find((candidate) => candidate.managerId === mine)!;
    (team as { openSlots: unknown }).openSlots = { WR: 1, BN: 3 };
    (team as { entries: unknown }).entries = Array.from({ length: 14 }, () => team.entries[0]);
    const options = waiting.advice!.advice.advice.options as unknown as Option[];
    options[0] = { ...options[0]!, role: "bench", pTop: null };
    const view = buildView(waiting, 7, NOW);
    expect(view.advice.best?.reasons.some((line) => line.includes("still open"))).toBe(false);
  });

  it("leaves the options and their order as they were", () => {
    const state = late({ open: { WR: 1, BN: 3 }, have: 14 });
    const names = buildView(state, 7, NOW).advice.listed.map((row) => row.name);
    const plain = buildView(late({ open: { BN: 3 }, have: 14 }), 7, NOW).advice.listed.map(
      (row) => row.name,
    );
    expect(names).toEqual(plain);
  });
});

describe("the bar once the draft is over", () => {
  const sheetControl = {
    open: false,
    toggle: () => {},
    close: () => {},
    footerRef: { current: null },
    sheetRef: { current: null },
    id: "x",
    onKeyDown: () => {},
  };
  const bar = (state: ReturnType<typeof late>, finished: boolean) => {
    const view = buildView(state, 7, NOW);
    const me = { ...view.me!, finished };
    render(<TeamFooter me={me} sheet={sheetControl as never} />);
  };

  it("says 'Need WR' during the draft", () => {
    bar(late({ open: { WR: 1, BN: 3 }, have: 14 }), false);
    expect(screen.getAllByText("Need WR").length).toBeGreaterThan(0);
  });

  it("sends an open slot to the waivers when the draft is over", () => {
    bar(late({ open: { WR: 1, BN: 3 }, have: 14 }), true);
    expect(screen.getAllByText("WR open: fill it from waivers").length).toBeGreaterThan(0);
    cleanup();
    bar(late({ open: { WR: 2, TE: 1, BN: 3 }, have: 12 }), true);
    expect(screen.getAllByText(/open: fill them from waivers/).length).toBeGreaterThan(0);
  });

  it("says only 'open' after a best ball draft, which has no waivers", () => {
    const state = late({ open: { WR: 1, BN: 3 }, have: 14 });
    const view = buildView(state, 7, NOW);
    render(
      <TeamFooter
        me={{ ...view.me!, finished: true, bestBall: true }}
        sheet={sheetControl as never}
      />,
    );
    expect(screen.getAllByText("WR open").length).toBeGreaterThan(0);
    expect(screen.queryByText(/waivers/)).toBeNull();
    (state.live!.snapshot.context as { bestBall: boolean }).bestBall = true;
    expect(buildView(state, 7, NOW).me?.bestBall).toBe(true);
  });

  it("says the lineup is filled when nothing is open, over or not", () => {
    bar(late({ open: { BN: 3 }, have: 14 }), true);
    expect(screen.getAllByText("Lineup filled").length).toBeGreaterThan(0);
  });

  it("builds `finished` from the board's status", () => {
    const state = late({ open: { WR: 1 }, have: 14 });
    expect(buildView(state, 7, NOW).me?.finished).toBe(false);
    (state.live!.snapshot as { status: string }).status = "complete";
    expect(buildView(state, 7, NOW).me?.finished).toBe(true);
  });
});
