/** A league that starts defenders (#1126): the panel says once that we don't rate them, and
 * late in the draft tells the person to fill those spots. */
import { cleanup } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { IDP_PANEL_NOTE, defenderSpotsIn } from "../src/core/idp";
import { buildView } from "../src/core/view";
import { NOW, demoState } from "./helpers";

afterEach(cleanup);

/** The demo on the clock, in a league with defender spots, the team's spots as given. */
function league(change: {
  readonly slots?: Record<string, number>;
  readonly open: Record<string, number>;
  readonly starters: number;
  readonly left: number;
  readonly auction?: boolean;
}) {
  const state = structuredClone(demoState({ picksMade: 30 }));
  const snapshot = state.live!.snapshot;
  const mine = state.advice!.advice.managerId;
  const team = snapshot.teams.find((candidate) => candidate.managerId === mine)!;
  Object.assign(team, {
    openSlots: change.open,
    openStarters: change.starters,
    rosterSpotsLeft: change.left,
  });
  if (change.slots !== undefined) {
    (snapshot.context.roster as { slots: unknown }).slots = change.slots;
  }
  return state;
}

const IDP_SLOTS = { QB: 1, RB: 2, WR: 2, TE: 1, DL: 2, LB: 2, DB: 2, IDP_FLEX: 1, BN: 6 };
const view = (state: ReturnType<typeof league>) => buildView(state, 7, NOW).advice;

describe("defenderSpotsIn", () => {
  it("counts DL, LB, DB and IDP flex, not a team defense", () => {
    expect(defenderSpotsIn(IDP_SLOTS)).toBe(7);
    expect(defenderSpotsIn({ QB: 1, DEF: 1, K: 1, BN: 5 })).toBe(0);
    expect(defenderSpotsIn({})).toBe(0);
  });
});

describe("the panel in a league that starts defenders", () => {
  const defenders = { DL: 2, LB: 2, DB: 2, IDP_FLEX: 1 };

  it("says we don't rate them, early or late", () => {
    const early = view(
      league({ slots: IDP_SLOTS, open: { ...defenders, WR: 1 }, starters: 8, left: 14 }),
    );
    expect(early.notes).toContain(IDP_PANEL_NOTE);
    expect(early.fillDefenders).toBeNull();
  });

  it("says to fill the defenders once the picks left are no more than the open spots", () => {
    const late = view(league({ slots: IDP_SLOTS, open: defenders, starters: 7, left: 7 }));
    expect(late.fillDefenders).toBe("Fill your defenders now: 7 spots open, 7 picks left");
    expect(late.notes[0]).toBe(IDP_PANEL_NOTE);
  });

  it("leads with that card while every open starting spot is a defender's", () => {
    const late = view(league({ slots: IDP_SLOTS, open: defenders, starters: 7, left: 7 }));
    expect(late.defendersLead).toBe(true);
    expect(late.title).toBe("If you'd rather take someone else");
  });

  it("lets the best pick lead while another spot is open too", () => {
    const open = { ...defenders, WR: 1 };
    const mixed = view(league({ slots: IDP_SLOTS, open, starters: 8, left: 8 }));
    expect(mixed.defendersLead).toBeUndefined();
    expect(mixed.title).not.toBe("If you'd rather take someone else");
  });

  it("does not say it one pick earlier, with 8 picks left", () => {
    const earlier = view(league({ slots: IDP_SLOTS, open: defenders, starters: 7, left: 8 }));
    expect(earlier.fillDefenders).toBeNull();
  });

  it("still says it when an open offensive spot remains, and keeps the options in order", () => {
    const base = league({ slots: IDP_SLOTS, open: defenders, starters: 7, left: 8 });
    const mixed = league({ slots: IDP_SLOTS, open: { ...defenders, WR: 1 }, starters: 8, left: 8 });
    const found = view(mixed);
    expect(found.fillDefenders).toBe("Fill your defenders now: 8 spots open, 8 picks left");
    expect(found.best?.name).toBe(view(base).best?.name);
  });

  it("is not said when only offensive spots are open", () => {
    const state = league({ slots: IDP_SLOTS, open: { WR: 1, TE: 1 }, starters: 2, left: 2 });
    expect(view(state).fillDefenders).toBeNull();
  });

  it("says one spot and one pick in the singular", () => {
    const state = league({ slots: IDP_SLOTS, open: { DB: 1 }, starters: 1, left: 1 });
    expect(view(state).fillDefenders).toBe("Fill your defenders now: 1 spot open, 1 pick left");
  });
});

describe("a league with no defender spots", () => {
  it("gets the same panel as before: no note, no card", () => {
    const plain = { QB: 1, RB: 2, WR: 2, TE: 1, K: 1, DEF: 1, BN: 6 };
    const state = league({ slots: plain, open: { DEF: 1, K: 1 }, starters: 2, left: 2 });
    const advice = view(state);
    expect(advice.fillDefenders).toBeNull();
    expect(advice.notes).not.toContain(IDP_PANEL_NOTE);
  });
});
