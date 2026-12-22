/** Injury statuses on the panel: the tag each status gets, what it says, where it
 * shows, and what a tap and a screen reader get. */
import { cleanup, fireEvent, render } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { ServedAdvice } from "../src/core/api.gen";
import { injuryLookup, injuryView } from "../src/core/injury";
import { buildView } from "../src/core/view";
import { Panel } from "../src/ui/Panel";
import { demo, demoState, NOW } from "./helpers";

afterEach(cleanup);

const RESERVE = "Players listed like this before week 1 have missed about 13 of 17 games.";

describe("injuryView", () => {
  it.each([
    ["IR", "IR", `On injured reserve. ${RESERVE}`],
    ["PUP", "PUP", `On the physically unable to perform list. ${RESERVE}`],
    [
      "Out",
      "Out",
      "Listed as out. Players listed like this before week 1 have missed about 8 of 17 games.",
    ],
    ["Doubtful", "Doubtful", "Listed as doubtful."],
    ["Sus", "Suspended", "Suspended."],
    ["Questionable", "Questionable", "Listed as questionable."],
    [" ir ", "IR", `On injured reserve. ${RESERVE}`],
  ])("tags %j as %s", (status, tag, detail) => {
    const view = injuryView(status);
    expect(view).toMatchObject({ tag, detail, quiet: tag === "Questionable" });
  });

  it.each([null, undefined, "", "NA", "Something new", "constructor"])(
    "has none for %j",
    (status) => {
      expect(injuryView(status)).toBeNull();
    },
  );

  it("says when the status was read, if the time makes sense", () => {
    expect(injuryView("Doubtful", "2027-08-30T19:05:00Z")!.detail).toMatch(
      /^Listed as doubtful\. Status read Aug \d\d, \d{1,2}:05\s[AP]M\.$/,
    );
    expect(injuryView("Doubtful", "not a time")!.detail).toBe("Listed as doubtful.");
  });

  it("finds a player by our key or the bare id", () => {
    const lookup = injuryLookup({ injuries: { "sleeper:7": "IR" }, projections: {} });
    expect(lookup("sleeper:7")!.tag).toBe("IR");
    expect(lookup("7")!.tag).toBe("IR");
    expect(lookup("8")).toBeNull();
    expect(injuryLookup(null)("7")).toBeNull();
  });
});

/** The demo draft, with the best option on injured reserve and the next questionable. */
function hurtState() {
  const state = demoState();
  const [first, second] = state.advice!.advice.advice.options;
  const advice: ServedAdvice = {
    ...state.advice!,
    injuries: { [first!.playerId]: "IR", [second!.playerId]: "Questionable" },
  };
  return { state: { ...state, advice }, first: first!, second: second! };
}

describe("the panel", () => {
  it("puts the tag on the best option, the other options and the who-lasts list", () => {
    const { state, first, second } = hurtState();
    const view = buildView(state, demo().slot, NOW);
    expect(view.advice.best!.injury!.tag).toBe("IR");
    expect(view.advice.others[0]!.injury!.tag).toBe("Questionable");
    const tags = new Map(view.odds.rows.map((row) => [`sleeper:${row.playerId}`, row.injury?.tag]));
    const bare = new Map(view.odds.rows.map((row) => [row.playerId, row.injury?.tag]));
    for (const [option, tag] of [
      [first, "IR"],
      [second, "Questionable"],
    ] as const) {
      expect(tags.get(option.playerId) ?? bare.get(option.playerId)).toBe(tag);
    }
  });

  it("reads the status with the name, and opens the words on a tap", () => {
    const { state } = hurtState();
    const view = buildView(state, demo().slot, NOW);
    const screen = render(
      <Panel view={view} onChooseSlot={() => undefined} onRetry={() => undefined} />,
    );
    const tag = screen.getByRole("button", { name: ", on injured reserve" });
    expect(tag.parentElement!.textContent).toContain(view.advice.best!.name);
    expect(tag.getAttribute("title")).toContain("13 of 17");
    expect(screen.queryByText(/13 of 17/)).toBeNull();
    fireEvent.click(tag);
    expect(tag.getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByText(/13 of 17/)).toBeTruthy();
    fireEvent.click(tag);
    expect(screen.queryByText(/13 of 17/)).toBeNull();
  });
});
