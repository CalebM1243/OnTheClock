/** A draft nobody's picks were predicted for says no chance anywhere (#1576): every
 * `pHere` is then 1, which would read "100% to be there at your pick" for every player. */
import { cleanup, render } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { EMPTY_STATE, reduce, type DraftState } from "../src/core/state";
import { buildView } from "../src/core/view";
import { demoMessages } from "../src/demo/scenario";
import { Panel } from "../src/ui/Panel";
import { NOW, demo } from "./helpers";

afterEach(cleanup);

/** The demo draft off the clock, as the app answers it when nothing could be predicted. */
function stateFor(noOddsBecause: string | null): DraftState {
  let state = reduce(EMPTY_STATE, { kind: "status", status: { phase: "open" } });
  for (const message of demoMessages(demo({ picksMade: 25 }))) {
    const copy = structuredClone(message) as any;
    if (copy.type === "advice") {
      copy.noOddsBecause = noOddsBecause;
      for (const option of copy.advice.advice.options) {
        option.pHere = 1;
        option.stays = null;
        option.pTop = noOddsBecause === null ? 0.4 : null;
      }
    }
    state = reduce(state, { kind: "message", message: copy });
  }
  return state;
}

describe("off the clock with nothing predicted", () => {
  for (const why of ["dynasty drafts are not predicted", "leagues of 18 teams are not predicted"]) {
    const view = buildView(stateFor(why), 7, NOW);

    it(`says no chance (${why})`, () => {
      expect(view.advice.oddsLabel).toBeNull();
      expect(view.advice.listed.every((row) => row.chance === null)).toBe(true);
      expect(view.advice.best?.reasons.join(" ")).not.toMatch(/to be there|best option when/);
      expect(view.advice.notes.join(" ")).toContain(why);
    });

    it(`shows no 100% on the panel (${why})`, () => {
      const { container } = render(
        <Panel view={view} onChooseSlot={() => {}} onRetry={() => {}} />,
      );
      expect(container.textContent).not.toContain("100%");
      expect(container.textContent).not.toContain("There at");
    });
  }

  it("still shows a real 100% in a predicted draft, also with no `stays`", () => {
    const view = buildView(stateFor(null), 7, NOW);
    expect(view.advice.oddsLabel).toMatch(/^There at /);
    expect(view.advice.listed[0]?.chance).toBe(1);
    expect(view.advice.best?.reasons.join(" ")).toContain("100% to be there");
    const { container } = render(<Panel view={view} onChooseSlot={() => {}} onRetry={() => {}} />);
    expect(container.textContent).toContain("100%");
  });
});
