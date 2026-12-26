/** The off-season page's code can arrive after the waiting line is drawn and before the page
 * asks for it (a kept answer gives way to the new one): it must still be shown. */
import { options, render } from "preact";
import { expect, it, vi } from "vitest";

vi.mock("../src/league/OffSeason", () => ({ OffSeason: () => <p>The off-season page</p> }));

import { OffSeasonLater } from "../src/league/OffSeasonLater";

it("shows the page when its code came between the drawing and the asking", async () => {
  // The effects wait until the test lets them run.
  const effects: (() => void)[] = [];
  options.requestAnimationFrame = (run) => void effects.push(run);
  const props = {} as Parameters<typeof OffSeasonLater>[0];
  const first = document.createElement("div");
  const second = document.createElement("div");

  render(<OffSeasonLater {...props} />, first);
  effects.splice(0).forEach((run) => run());
  render(<OffSeasonLater {...props} />, second);
  await vi.waitFor(() => expect(first.textContent).toBe("The off-season page"));
  expect(second.textContent).toContain("Reading your season…");

  effects.splice(0).forEach((run) => run());
  await vi.waitFor(() => expect(second.textContent).toBe("The off-season page"));
});
