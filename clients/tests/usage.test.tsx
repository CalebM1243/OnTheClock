import { render } from "preact";
import { act } from "preact/test-utils";
import { afterEach, describe, expect, it } from "vitest";

import type { PlayerUsage } from "../src/core/api.gen";
import { Usage, usageSentence } from "../src/player/Usage";

const snaps = (...shares: number[]): PlayerUsage[] =>
  shares.map((share, i) => ({ week: i + 1, snaps: share, targets: 4, carries: 10 }));

let box: HTMLElement | undefined;
function show(usage: readonly PlayerUsage[] | undefined): HTMLElement {
  box = document.body.appendChild(document.createElement("div"));
  void act(() => render(<Usage usage={usage} />, box as HTMLElement));
  return box;
}
afterEach(() => {
  if (box) void act(() => render(null, box as HTMLElement));
  document.body.replaceChildren();
});

const rows = (at: HTMLElement): string[] =>
  [...at.querySelectorAll("tbody tr")].map((row) => row.querySelector("th")?.textContent ?? "");

describe("the sentence about his snaps", () => {
  it("says a clear change, over the last three games against those before", () => {
    expect(usageSentence(snaps(48, 47, 49, 70, 71, 72))).toBe(
      "Snaps: 71% over the last 3 games, 48% before.",
    );
    expect(usageSentence(snaps(70, 71, 72, 48, 47, 49))).toBe(
      "Snaps: 48% over the last 3 games, 71% before.",
    );
  });

  it("says nothing when the change is small, the games few, or he left the last one", () => {
    expect(usageSentence(snaps(60, 60, 60, 69, 69, 69))).toBeNull();
    expect(usageSentence(snaps(40, 40, 70, 70, 70))).toBeNull(); // two before
    expect(usageSentence(snaps(80, 80, 80, 80, 80, 12))).toBeNull();
    expect(usageSentence([])).toBeNull();
  });
});

describe("how he is used", () => {
  it("lists the last five games, newest first, and all of them when asked", () => {
    const at = show(snaps(48, 47, 49, 70, 71, 72, 73));
    expect(at.querySelector("h3")?.textContent).toBe("How he is used");
    expect(rows(at)).toEqual(["7", "6", "5", "4", "3"]);
    const button = at.querySelector("button") as HTMLButtonElement;
    expect(button.textContent).toBe("Show all 7 games");
    void act(() => button.click());
    expect(rows(at)).toHaveLength(7);
    expect(button.textContent).toBe("Show last 5");
  });

  it("draws the share with words for a screen reader", () => {
    const at = show(snaps(48, 72));
    expect(at.querySelector("svg")?.getAttribute("aria-label")).toBe(
      "Share of snaps by week: week 1, 48%; week 2, 72%.",
    );
    expect(at.querySelector("button")).toBeNull();
  });

  it("leaves a dash, never a 0, where a number isn't given", () => {
    const at = show([
      { week: 1, carries: 4 },
      { week: 2, snaps: 30, targets: 1, nearGoal: 2 },
    ]);
    expect(at.querySelector("tbody tr:last-child td")?.textContent).toBe("–not given");
    expect(at.textContent).toContain("Near goal: targets and carries inside the 20.");
    expect(at.querySelector("svg")).toBeNull(); // one share is no line
  });

  it("shows a quarterback's passes and carries, and nothing for a player without a list", () => {
    const at = show([{ week: 1, passes: 31, carries: 3 }]);
    const heads = [...at.querySelectorAll("thead th")].map((th) => th.textContent);
    expect(heads).toEqual(["Week", "Passes", "Carries"]);
    render(null, at);
    expect(show(undefined).textContent).toBe("");
  });
});
