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
function view(
  over: { planned?: boolean; level?: string; stays?: number; levelStays?: number } = {},
): PanelView {
  const message = structuredClone(
    demoMessages(demo({ picksMade: 30 })).find((m) => m.type === "advice"),
  ) as any;
  const advice = message.advice.advice;
  const [first, second] = advice.options;
  Object.assign(first, { position: "K", role: "starter", slot: "K", name: "A Kicker" });
  first.stays = over.stays ?? 0.39;
  Object.assign(second, { position: over.level ?? "WR", behindBest: 0.5, name: "Level Man" });
  second.stays = over.levelStays ?? 0.64;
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
    // The tiles beside say each one's chance; what he adds comes first.
    expect(best.reasons[0]).toMatch(/^Adds /);
    expect(best.reasons.join(" ")).not.toMatch(/likely to last/);
  });

  it("names no one where the level player is a defense", () => {
    const best = view({ level: "DEF" }).advice.best!;
    expect(best.early).toBe("Why a kicker now");
    expect(best.reasons.join(" ")).not.toContain("as good a pick");
  });

  it("says he can wait when he is likely to last and another is as good", () => {
    const best = view({ stays: 0.997, levelStays: 0.64 }).advice.best!;
    expect(best.early).toBe("The kicker can wait");
    expect(best.reasons).toHaveLength(2);
    expect(best.reasons[0]).toMatch(/^>99% likely to last to /);
    expect(best.reasons[1]).toBe("Level Man is as good a pick, and likelier to be gone.");
  });

  it("does not call the other likelier to be gone when both last", () => {
    const best = view({ stays: 0.95, levelStays: 0.92 }).advice.best!;
    expect(best.early).toBe("The kicker can wait");
    expect(best.reasons[1]).toBe("Level Man is as good a pick.");
  });

  it("gives the reasons for now when no runner, receiver or tight end is level", () => {
    const best = view({ level: "DEF", stays: 0.997 }).advice.best!;
    expect(best.early).toBe("Why a kicker now");
  });

  it("changes its heading at 65%, as shown", () => {
    expect(view({ stays: 0.644 }).advice.best!.early).toBe("Why a kicker now");
    expect(view({ stays: 0.646 }).advice.best!.early).toBe("The kicker can wait");
  });

  it("says nothing on a quick answer", () => {
    expect(view({ planned: false }).advice.best!.early).toBeNull();
  });

  it("folds the reasons in a toss-up, and shows them all beside a clear best pick", () => {
    render(<Panel view={view()} onChooseSlot={() => undefined} onRetry={() => undefined} />);
    expect(document.querySelector(".otc-level-tiles")).not.toBeNull();
    expect(document.querySelector(".otc-reasons-row")?.getAttribute("data-open")).toBe("false");
    cleanup();
    const clear = view();
    const best = { ...clear.advice.best!, level: [], band: null };
    render(
      <Panel
        view={{ ...clear, advice: { ...clear.advice, best } }}
        onChooseSlot={() => undefined}
        onRetry={() => undefined}
      />,
    );
    expect(document.querySelector(".otc-reasons-row")?.getAttribute("data-open")).toBe("true");
  });

  it("has one heading and no Why button where nothing is cut", () => {
    render(<Panel view={view()} onChooseSlot={() => undefined} onRetry={() => undefined} />);
    expect(screen.getAllByText("Why a kicker now")).toHaveLength(1);
    expect(screen.queryByRole("button", { name: "Why" })).toBeNull();
  });
});
