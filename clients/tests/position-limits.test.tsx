/** ESPN's position limits, said beside a player and never held against the advice (#2381). */
import { cleanup, render } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { DraftState } from "../src/core/state";
import { buildView } from "../src/core/view";
import { Panel } from "../src/ui/Panel";
import { NOW, demoState } from "./helpers";

afterEach(cleanup);

/** The demo draft at pick 30, the person's team (slot 7) holding `tightEnds` tight ends,
 * the first of them kept, and the league's limits as given. */
function draft(tightEnds: number, positionLimits?: Record<string, number>): DraftState {
  const state = demoState();
  const live = structuredClone(state.live!) as any;
  const { snapshot } = live;
  const mine = snapshot.context.slotToManagerId["7"];
  const team = snapshot.teams.find((one: any) => one.managerId === mine);
  const spare = team.entries[0];
  const others = team.entries.filter((entry: any) => entry.player.position !== "TE");
  team.entries = [
    ...others,
    ...Array.from({ length: tightEnds }, (_, i) => ({
      ...spare,
      isKeeper: i === 0,
      player: { ...spare.player, id: `te${i}`, position: "TE" },
    })),
  ];
  if (positionLimits !== undefined) snapshot.context.positionLimits = positionLimits;
  return { ...state, live };
}

const SAID = "Your league allows 3 tight ends, and you have 3. ESPN may refuse this pick.";

describe("an ESPN league's position limits", () => {
  it("says so where the team has as many as the league allows, a kept player counted", () => {
    expect(buildView(draft(3, { TE: 3, QB: 4 }), 7, NOW).limits).toEqual({ TE: SAID });
    expect(buildView(draft(1, { TE: 1 }), 7, NOW).limits).toEqual({
      TE: "Your league allows 1 tight end, and you have 1. ESPN may refuse this pick.",
    });
  });

  it("says nothing for a third or with no limits", () => {
    expect(buildView(draft(2, { TE: 3 }), 7, NOW).limits).toEqual({});
    expect(buildView(draft(3), 7, NOW).limits).toEqual({});
  });

  it("leaves the advice and the odds as they are", () => {
    const { limits: _with, ...limited } = buildView(draft(3, { TE: 3 }), 7, NOW);
    const { limits: _without, ...free } = buildView(draft(3), 7, NOW);
    expect(limited).toEqual(free);
  });

  it("stands at each tight end in the panel, and only there", () => {
    const view = buildView(draft(3, { TE: 3 }), 7, NOW);
    const { container } = render(<Panel view={view} onChooseSlot={vi.fn()} onRetry={vi.fn()} />);
    const notes = [...container.querySelectorAll(".otc-limit-note")];
    expect(notes.length).toBeGreaterThan(0);
    for (const note of notes) {
      expect(note.textContent).toBe(SAID);
      const row = note.closest(".otc-player, .otc-lead-who")!;
      expect(row.querySelector(".op-pos, [data-pos]")?.textContent).toBe("TE");
    }
  });
});
