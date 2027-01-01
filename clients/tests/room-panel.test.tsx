/** The panel beside ESPN's room, where there is little width or height (#1552). The page's
 * styles choose between long and short words; a screen reader always hears the long ones. */
import { cleanup, render } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { reduce, type DraftState } from "../src/core/state";
import { buildView } from "../src/core/view";
import { demoMessages } from "../src/demo/scenario";
import { ROOM_CSS } from "../src/extension/room.styles";
import { Panel, tightSub } from "../src/ui/Panel";
import { PANEL_CSS } from "../src/ui/styles";
import { NOW, demo, demoState } from "./helpers";

afterEach(cleanup);

const live = (made: number, type: "live" | "advice", from: DraftState): DraftState =>
  reduce(from, {
    kind: "message",
    message: demoMessages(demo({ picksMade: made })).find((m) => m.type === type)!,
    heardAt: NOW,
  });
const draw = (state: DraftState) => (
  <Panel view={buildView(state, 7, NOW)} onChooseSlot={() => {}} onRetry={() => {}} />
);

describe("the line under a name, said short", () => {
  it.each([
    ["Starts at RB", "RB", "KC · Starts"],
    ["Starts at FLEX", "WR", "KC · FLEX"],
    ["Starts", "QB", "KC · Starts"],
    ["Could start at FLEX", "RB", "Could start"],
    ["Could start at QB", "QB", "Could start"],
    ["2nd backup RB", "RB", "KC · Bench"],
    ["1st backup QB", "QB", "KC · Bench"],
    ["Bench TE", "TE", "KC · Bench"],
    ["Bench", null, "KC · Bench"],
  ])("%s at %s", (role, position, short) => {
    expect(tightSub("KC", role, position)).toBe(short);
  });

  it("leaves out a team there is none of", () => {
    expect(tightSub(null, "Starts at RB", "RB")).toBe("Starts");
  });

  it("keeps the long words for screen readers and in the title", () => {
    render(draw(live(30, "live", demoState({ picksMade: 29 }))));
    const sub = document.querySelector(".otc-table .otc-player-sub")!;
    expect(sub.querySelector(".otc-full")?.textContent).toMatch(/Starts|backup|Bench/);
    expect(sub.querySelector(".otc-tight")?.getAttribute("aria-hidden")).toBe("true");
    expect(sub.getAttribute("title")).toContain(sub.querySelector(".otc-full")!.textContent);
  });
});

describe("a pick just made while the connection is lost", () => {
  const landed = () => live(31, "live", demoState({ picksMade: 30 }));
  const next = () => document.querySelector(".otc-landed-next")!.textContent;

  it("says where the next pick is, not that it is being planned", () => {
    const state = landed();
    const { rerender } = render(draw(state));
    expect(next()).toMatch(/^Planning your next pick, \d+\.\d\d…$/);
    rerender(draw({ ...state, troubleSince: NOW - 3000 }));
    expect(next()).toMatch(/^Your next pick is \d+\.\d\d\.$/);
    rerender(draw(state));
    expect(next()).toMatch(/^Planning/);
  });
});

describe("what the styles put away", () => {
  it("marks the needs only while the draft goes on and something is needed", () => {
    render(draw(live(30, "live", demoState({ picksMade: 29 }))));
    const words = document.querySelector(".otc-foot-text")!;
    expect(words.textContent).toMatch(/^Need /);
    expect(words.hasAttribute("data-need")).toBe(true);
  });

  it("keeps short words hidden everywhere but beside a narrow room", () => {
    expect(PANEL_CSS).toContain(".otc-tight { display: none; }");
    expect(ROOM_CSS).toMatch(/max-width: 379px[\s\S]*\.otc-tight \{ display: inline; \}/);
    expect(ROOM_CSS).toContain("@media (max-height: 699px)");
  });
});
