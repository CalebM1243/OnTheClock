/** A rookie draft knows only its own picks, not the team they join (#1577): no slots, no
 * roles, no grade. */
import { cleanup, render } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { DraftContext } from "../src/core/api.gen";
import { rookieDraft } from "../src/core/rookie";
import { EMPTY_STATE, reduce, type DraftState } from "../src/core/state";
import { buildView } from "../src/core/view";
import { demoDraftReport, demoDynasty, demoMessages } from "../src/demo/scenario";
import { Panel } from "../src/ui/Panel";
import { NOW, demo } from "./helpers";

afterEach(cleanup);

const WORDS = /Starts at|Fills your|backup|Your (QB|RB|WR|TE)\d|Need |from waivers|power ranking/;

/** The demo draft as a dynasty league's four-round rookie draft. `traded`: column 1's
 * later picks that went to seat 7. `small`: a roster with little room left, and a best pick who
 * would not start. */
function rookieState(picksMade: number, traded: readonly number[] = [], small = false): DraftState {
  const over = picksMade === 48;
  let state = reduce(EMPTY_STATE, { kind: "status", status: { phase: "open" } });
  for (const message of demoMessages(demo({ picksMade }))) {
    let copy = structuredClone(message) as any;
    if (copy.type === "advice") copy = demoDynasty(copy, "rookie");
    if (small && copy.type === "advice") copy.advice.advice.options[0].role = "bench";
    const context = copy.snapshot?.context;
    if (context !== undefined) {
      if (over) Object.assign(copy.snapshot, { status: "complete", onTheClock: null });
      context.leagueKind = "dynasty";
      context.settings.rounds = 4;
      context.settings.playerPool = "rookies";
      if (small) context.roster.slots.BN = 1;
      context.tradedPicks = traded.map((round) => ({
        round,
        originalManagerId: context.slotToManagerId["1"],
        ownerManagerId: context.slotToManagerId["7"],
      }));
    }
    state = reduce(state, { kind: "message", message: { ...copy, type: message.type } });
  }
  return state;
}

const panel = (state: DraftState) =>
  render(<Panel view={buildView(state, 7, NOW)} onChooseSlot={() => {}} onRetry={() => {}} />)
    .container;

describe("a rookie draft", () => {
  it("is told from the same facts as on the server", () => {
    const context = (pool: string, leagueKind: string, rounds: number): DraftContext =>
      ({
        leagueKind,
        settings: { playerPool: pool, rounds },
        roster: { slots: { QB: 1, RB: 2, WR: 3, TE: 1, BN: 10 } },
      }) as unknown as DraftContext;
    expect(rookieDraft(context("rookies", "redraft", 15))).toBe(true);
    expect(rookieDraft(context("all", "dynasty", 4))).toBe(true);
    expect(rookieDraft(context("all", "dynasty", 25))).toBe(false);
    expect(rookieDraft(context("all", "redraft", 4))).toBe(false);
  });

  it("counts the picks held, traded ones too, and says nothing about slots or roles", () => {
    const view = buildView(rookieState(25, [3]), 7, NOW);
    expect(view.me?.sheet.summary).toMatch(/^Your picks: \d+ of 5$/);
    expect(view.me?.needs).toEqual([]);
    expect(view.advice.best?.role).toBe("");
    expect(view.advice.listed.every((row) => row.role === "")).toBe(true);
    expect(panel(rookieState(25, [3])).textContent).not.toMatch(WORDS);
  });

  it("says nothing about slots on the clock either", () => {
    expect(panel(rookieState(30)).textContent).not.toMatch(WORDS);
    cleanup();
    const small = panel(rookieState(30, [], true)).textContent;
    expect(small).toContain("on the clock");
    expect(small).not.toMatch(/still open|Bench/);
  });

  it("ends with the rookies taken and no grade or report", () => {
    let state = rookieState(48);
    state = reduce(state, { kind: "message", message: demoDraftReport() });
    const view = buildView(state, 7, NOW);
    expect(view.report).toBeNull();
    expect(view.yourTeam?.line).toBe("That was your last pick.");
    const text = panel(state).textContent ?? "";
    expect(text).not.toMatch(WORDS);
    expect(text).not.toContain("grade");
    expect(text).toContain(view.me?.roster[0]?.name);
  });
});
