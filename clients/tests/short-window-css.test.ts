import { describe, expect, it } from "vitest";

import { PANEL_CSS } from "../src/ui/styles";

/** The rules inside `@media (max-height: 479px) { ... }` (one level of braces deep). */
function shortWindowRules(): string {
  const start = PANEL_CSS.indexOf("@media (max-height: 479px) {");
  expect(start).toBeGreaterThan(-1);
  const end = PANEL_CSS.indexOf("\n}\n", start);
  return PANEL_CSS.slice(start, end);
}

describe("the panel in a short window (a laptop zoomed to 150-200%)", () => {
  it("scrolls as one, with the clock pinned in one compact line", () => {
    const css = shortWindowRules();
    expect(css).toMatch(/\.otc \{[^}]*overflow-y: auto/);
    expect(css).toMatch(/\.otc-body \{[^}]*overflow: visible/);
    expect(css).toMatch(/\.otc-clock \{[^}]*position: sticky; top: 0/);
    // The sub line stays for a screen reader, but is not drawn.
    expect(css).toMatch(/\.otc-clock-sub \{[^}]*clip: rect\(0 0 0 0\)/);
  });

  it("keeps the focused item out from under the pinned clock", () => {
    expect(shortWindowRules()).toMatch(/scroll-padding-top: 5\dpx/);
  });

  it("comes before the touch rules, so a finger keeps its bigger tabs", () => {
    expect(PANEL_CSS.indexOf("max-height: 479px")).toBeLessThan(
      PANEL_CSS.indexOf("@media (pointer: coarse)"),
    );
  });

  it("changes nothing at 480 px and above", () => {
    const outside = PANEL_CSS.replace(shortWindowRules(), "");
    expect(outside).not.toMatch(/\.otc-clock \{[^}]*position: sticky/);
    expect(outside).not.toMatch(/\.otc \{[^}]*overflow-y: auto/);
  });
});
