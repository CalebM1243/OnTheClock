/** Why a kicker, defense or second quarterback is suggested early (issue #2821). */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { earlyPick } from "../src/core/early-pick";
import { reduce } from "../src/core/state";
import { buildView, type PanelView } from "../src/core/view";
import { demoMessages } from "../src/demo/scenario";
import { Panel } from "../src/ui/Panel";
import { NOW, demo, demoState } from "./helpers";

afterEach(cleanup);

const oneQb = { QB: 1, RB: 2, WR: 2, TE: 1, K: 1, DEF: 1, BN: 6 };
const starter = (position: string) => ({ position, role: "starter", depth: null });
const backupQb = { position: "QB", role: "bench", depth: 1 };

describe("an early pick", () => {
  it("is a kicker or defense with picks to spare", () => {
    expect(earlyPick(starter("K"), { K: 1, WR: 1, DEF: 1, BN: 4 }, 7, oneQb)).toBe("K");
    expect(earlyPick(starter("DEF"), { DEF: 1, BN: 1 }, 3, oneQb)).toBe("DEF");
  });

  it("is not one at the end of the draft, nor a second kicker, nor a runner", () => {
    expect(earlyPick(starter("DEF"), { DEF: 1 }, 2, oneQb)).toBeNull();
    expect(earlyPick({ position: "K", role: "bench", depth: 1 }, {}, 7, oneQb)).toBeNull();
    expect(earlyPick(starter("RB"), {}, 7, oneQb)).toBeNull();
  });

  it("is a first backup quarterback only where one starts", () => {
    expect(earlyPick(backupQb, {}, 7, oneQb)).toBe("QB2");
    expect(earlyPick(backupQb, {}, 7, { ...oneQb, SUPER_FLEX: 1 })).toBeNull();
    expect(earlyPick(backupQb, {}, 7, { ...oneQb, QB: 2 })).toBeNull();
    expect(earlyPick({ ...backupQb, depth: 2 }, {}, 7, oneQb)).toBeNull();
    expect(earlyPick(starter("QB"), {}, 7, oneQb)).toBeNull();
  });
});

/** The demo's turn with a kicker on top and the second option level with him. */
function view(over: { planned?: boolean; level?: string } = {}): PanelView {
  const message = structuredClone(
    demoMessages(demo({ picksMade: 30 })).find((m) => m.type === "advice"),
  ) as any;
  const advice = message.advice.advice;
  const [first, second] = advice.options;
  Object.assign(first, { position: "K", role: "starter", slot: "K", name: "A Kicker" });
  Object.assign(second, { position: over.level ?? "WR", behindBest: 0.5, name: "Level Man" });
  advice.options.slice(2).forEach((option: any) => (option.behindBest = 20));
  advice.orderedBy = (over.planned ?? true) ? "planner" : "advice";
  message.advice.onTheClock = true;
  return buildView(reduce(demoState({ picksMade: 30 }), { kind: "message", message }), 7, NOW);
}

describe("the card on an early kicker", () => {
  it("has a heading and names the level receiver", () => {
    const best = view().advice.best!;
    expect(best.early).toBe("Why a kicker now");
    expect(best.reasons).toContain("Level Man is as good a pick.");
    expect(best.reasons.length).toBeLessThanOrEqual(3);
    expect(best.reasons[0]).toMatch(/%/);
  });

  it("names no one where the level player is a defense", () => {
    const best = view({ level: "DEF" }).advice.best!;
    expect(best.early).toBe("Why a kicker now");
    expect(best.reasons.join(" ")).not.toContain("as good a pick");
  });

  it("says nothing on a quick answer", () => {
    expect(view({ planned: false }).advice.best!.early).toBeNull();
  });

  it("shows the reasons under the heading, with no Why button", () => {
    render(<Panel view={view()} onChooseSlot={() => undefined} onRetry={() => undefined} />);
    expect(screen.getAllByText("Why a kicker now")).toHaveLength(1);
    expect(document.querySelector(".otc-reasons-row")?.getAttribute("data-open")).toBe("true");
    expect(screen.queryByRole("button", { name: "Why" })).toBeNull();
  });
});
