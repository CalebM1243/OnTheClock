import { afterEach, describe, expect, it } from "vitest";

import { SITE_CSS } from "../src/site/base";
import { showPresses, TOUCHED } from "../src/site/touch";
import { RESET_CSS } from "../src/site/tokens";

const root = document.documentElement;
afterEach(() => root.removeAttribute(TOUCHED));

describe("the focus ring", () => {
  it("is left out after a tap and comes back with a key, whoever stops the event", () => {
    showPresses();
    const button = document.createElement("button");
    button.addEventListener("pointerdown", (event) => event.stopPropagation());
    document.body.append(button);
    button.dispatchEvent(new Event("pointerdown", { bubbles: true }));
    expect(root.hasAttribute(TOUCHED)).toBe(true);
    button.dispatchEvent(new KeyboardEvent("keydown", { key: "Tab", bubbles: true }));
    expect(root.hasAttribute(TOUCHED)).toBe(false);
    button.remove();
  });

  it("is styled on every page, and a box typed in keeps its own", () => {
    for (const css of [SITE_CSS, RESET_CSS]) {
      expect(css).toContain(`:root[${TOUCHED}] :not(input, select, textarea):focus-visible`);
    }
  });
});
