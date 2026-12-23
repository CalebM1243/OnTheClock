/** The moment after the person's own pick: the answer on the clock is for a pick that is
 * over, so the panel says what was taken, calmly, and never "Best pick now" in the
 * on-the-clock look. */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { reduce } from "../src/core/state";
import { buildView } from "../src/core/view";
import { demoMessages } from "../src/demo/scenario";
import { Panel } from "../src/ui/Panel";
import { NOW, demo, demoState } from "./helpers";

afterEach(cleanup);

/** The advice is still the one for pick 31 (the person's), and the board has moved on:
 * pick 31 is made, by the person. */
function afterOwnPick(change: (pick31: any) => void = () => {}) {
  const state = demoState({ picksMade: 30 });
  const [live] = demoMessages(demo({ picksMade: 31 }));
  const board = structuredClone(live) as any;
  const pick31 = board.snapshot.picks.find((pick: any) => pick.pickNo === 31);
  change(pick31);
  return reduce(state, { kind: "message", message: board });
}

const draw = (view: ReturnType<typeof buildView>) =>
  render(<Panel view={view} onChooseSlot={() => {}} onRetry={() => {}} />);

describe("right after the person's own pick", () => {
  it("says what was taken and that the next pick is being planned", () => {
    const view = buildView(afterOwnPick(), 7, NOW);
    const took = view.advice.reason ?? "";
    expect(view.advice.status).toBe("pending");
    expect(view.advice.best).toBeNull();
    expect(took).toMatch(/^You took .+\. Planning your next pick…$/);
    const ours = afterOwnPick().live!.snapshot.picks.find((pick) => pick.pickNo === 31)!;
    expect(took).toContain(ours.player.name);
  });

  it("says 'Pick made' when the player's name is not known yet", () => {
    const view = buildView(
      afterOwnPick((pick) => (pick.player.name = "  ")),
      7,
      NOW,
    );
    expect(view.advice.reason).toBe("Pick made. Planning your next pick…");
  });

  it("is drawn as the calm waiting card, with no 'Best pick now' and no amber card", () => {
    draw(buildView(afterOwnPick(), 7, NOW));
    expect(screen.getByText(/^You took .+\. Planning your next pick…$/)).toBeTruthy();
    expect(screen.queryByText("Best pick now")).toBeNull();
    expect(document.querySelector('.otc-card[data-mine="true"]')).toBeNull();
  });

  it("is not said for a keeper made at that number, or for another team's pick", () => {
    const keeper = buildView(
      afterOwnPick((pick) => (pick.isKeeper = true)),
      7,
      NOW,
    );
    expect(keeper.advice.reason ?? "").not.toMatch(/You took/);
    const other = buildView(
      afterOwnPick((pick) => (pick.manager = { ...pick.manager, platformId: "someone-else" })),
      7,
      NOW,
    );
    expect(other.advice.reason ?? "").not.toMatch(/You took/);
  });

  it("does not touch the ordinary on-the-clock card", () => {
    const view = buildView(demoState({ picksMade: 30 }), 7, NOW);
    expect(view.advice.status).toBe("ready");
    expect(view.advice.title).toBe("Best pick now");
  });
});
