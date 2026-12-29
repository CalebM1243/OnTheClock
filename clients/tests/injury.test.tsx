/** Injury statuses on the panel: the tag each status gets, what it says, where it
 * shows, and what a tap and a screen reader get. */
import { cleanup, fireEvent, render, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { ServedAdvice } from "../src/core/api.gen";
import { injuryLookup, injuryView } from "../src/core/injury";
import { parseMessage } from "../src/core/messages";
import { buildView, type PanelView } from "../src/core/view";
import { Panel } from "../src/ui/Panel";
import { auctionState, demo, demoState, NOW } from "./helpers";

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

const panel = (view: PanelView) => (
  <Panel view={view} onChooseSlot={() => undefined} onRetry={() => undefined} />
);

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

  it("closes the words when another player becomes the best", () => {
    const { state, first, second } = hurtState();
    const view = buildView(state, demo().slot, NOW);
    const screen = render(panel(view));
    fireEvent.click(screen.getByRole("button", { name: ", on injured reserve" }));
    const next = {
      ...state,
      advice: {
        ...state.advice,
        injuries: { [second.playerId]: "Questionable" },
        advice: {
          ...state.advice.advice,
          advice: {
            ...state.advice.advice.advice,
            options: state.advice.advice.advice.options.filter((o) => o !== first),
          },
        },
      },
    };
    screen.rerender(panel(buildView(next, demo().slot, NOW)));
    const tag = screen.getByRole("button", { name: ", questionable" });
    expect(tag.getAttribute("aria-expanded")).toBe("false");
    expect(screen.queryByText("Listed as questionable.")).toBeNull();
  });

  it("draws the tag in the other options and who lasts, quietly for questionable", () => {
    const { state, second } = hurtState();
    const view = buildView(state, demo().slot, NOW);
    const screen = render(panel(view));
    const others = screen.getByRole("table", { name: "Other options" });
    const listed = within(others).getByRole("button", { name: ", questionable" });
    expect(listed.getAttribute("data-quiet")).toBe("true");
    expect(listed.closest('[role="row"]')!.textContent).toContain(second.name);
    const best = screen.getByRole("button", { name: ", on injured reserve" });
    expect(best.getAttribute("data-quiet")).toBe("false");
    fireEvent.click(screen.getByRole("tab", { name: "Who lasts" }));
    const lasts = screen.getByRole("table", { name: "Chance each player is still available" });
    expect(within(lasts).getByRole("button", { name: ", on injured reserve" })).toBeTruthy();
    expect(within(lasts).getByRole("button", { name: ", questionable" })).toBeTruthy();
  });

  it("tags the auction rows and the player on the block", () => {
    const news = {
      playerId: "a1",
      bid: 10,
      bidderSlot: 3,
      nominatorSlot: 3,
      endsAt: NOW + 30_000,
    };
    const up = { ...auctionState(), block: { block: news, at: 1 } };
    const hurtOne = {
      ...up,
      advice: { ...up.advice!, injuries: { "sleeper:a1": "Out", a1: "Out", "sleeper:a2": "IR" } },
    };
    const view = buildView(hurtOne, demo().slot, NOW);
    const screen = render(panel(view));
    const block = screen.getByRole("region", { name: "On the block" });
    expect(within(block).getByRole("button", { name: ", out" })).toBeTruthy();
    const rows = screen.getByRole("table", { name: "Worth to you" });
    // The player on the block is on his card only, so the rows' tag is another player's.
    expect(within(rows).getByRole("button", { name: ", on injured reserve" })).toBeTruthy();
  });
});

describe("a message from the server", () => {
  const advice = () => ({ ...demoState().advice!, type: "advice" });
  const read = (message: object) => parseMessage(JSON.stringify(message));

  it("takes statuses, or none from an older server", () => {
    const { injuries: _none, ...older } = advice();
    expect(read(older).ok).toBe(true);
    expect(read({ ...advice(), injuries: { "sleeper:1": "IR" } }).ok).toBe(true);
  });

  it.each([null, "IR", { "sleeper:1": 3 }])("refuses injuries %j", (injuries) => {
    expect(read({ ...advice(), injuries }).ok).toBe(false);
  });

  it("refuses a read time that is not text", () => {
    const message = advice();
    expect(read({ ...message, projections: { ...message.projections, readAt: 3 } }).ok).toBe(false);
  });
});
