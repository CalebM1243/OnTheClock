/** The best pick's reasons on a phone, on the person's turn, where they keep to two lines:
 * none is shown in part. */
import { cleanup, render } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { buildView, leadPart } from "../src/core/view";
import { Panel } from "../src/ui/Panel";
import { NOW, demoState } from "./helpers";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

/** A card held to two lines, where reasons longer than 30 letters would wrap. */
function squeezed(): void {
  const style = window.getComputedStyle.bind(window);
  vi.stubGlobal("getComputedStyle", (element: Element) => {
    if (element.matches("ul.otc-reasons")) return { flexWrap: "wrap" };
    return element.matches(".otc-reasons li") ? { lineHeight: "20px" } : style(element);
  });
  vi.spyOn(Element.prototype, "scrollHeight", "get").mockImplementation(function (this: Element) {
    return this.tagName === "LI" && (this.textContent ?? "").length > 30 ? 40 : 20;
  });
}

function reasons(): Element[] {
  const view = buildView(demoState({ picksMade: 30 }), 7, NOW);
  render(<Panel view={view} onChooseSlot={vi.fn()} onRetry={vi.fn()} />);
  return [...document.querySelector(".otc-reasons")!.children];
}

describe("the closed card on a phone shows no part of a sentence", () => {
  it("marks every reason that would wrap, and no other", () => {
    squeezed();
    const items = reasons();
    const long = items.filter((li) => (li.textContent ?? "").length > 30);
    expect(long.length).toBeGreaterThan(0);
    for (const item of items) expect(item.hasAttribute("data-lead")).toBe(long.includes(item));
  });

  it("holds nothing back where the reasons have all their lines", () => {
    for (const item of reasons()) expect(item.hasAttribute("data-lead")).toBe(false);
  });

  it("cuts a reason about lasting only where its opening stands by itself", () => {
    const opening = "Only 7% likely to last to 3.12";
    expect(leadPart(`${opening}, after your two picks.`)).toBe(opening);
    expect(leadPart("Almost sure to be gone by your next turn.")).toBe(
      "Almost sure to be gone by your next turn",
    );
    expect(leadPart("Adds 2.1 points to your team against what you'd expect to get later.")).toBe(
      "Adds 2.1 points to your team",
    );
    expect(leadPart("WR and TE are still open, but nobody left there helps.")).toBe(
      "WR and TE are still open",
    );
    expect(leadPart("Fills your open RB spot.")).toBeNull();
  });
});
