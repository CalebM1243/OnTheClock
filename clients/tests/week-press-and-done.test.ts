/** Two looks of a "Do now" row on This week that only a pointer shows: the pressed row's tint
 * is as wide as the row (it used to shrink like a button, a box smaller than its card), and
 * the pointer fills only the Done button's circle (its 44 px square used to cover the
 * "win chance" line above it). */
import { describe, expect, it } from "vitest";

import { MARKED_CSS } from "../src/league/marked.styles";
import { WEEK_CSS } from "../src/league/week.styles";
import { SITE_CSS } from "../src/site/base";

/** The declarations of the first rule whose selector is exactly `selector`. */
function rule(css: string, selector: string): string {
  const at = css.indexOf(`${selector} {`);
  expect(at, selector).toBeGreaterThanOrEqual(0);
  return css.slice(at + selector.length + 2, css.indexOf("}", at));
}

describe("a pressed row on This week", () => {
  it("does not shrink: the press rule leaves the row's button out", () => {
    const press = SITE_CSS.split("\n").find((line) => line.includes("transform: scale(0.97)"));
    expect(press).toBeDefined();
    expect(press).toMatch(/\.ots-frame button:not\([^)]*\.otl-job-go[^)]*\):active/);
  });

  it("is tinted a little past the row on both sides, never inside it", () => {
    const go = rule(WEEK_CSS, ".ots-frame .otl-job-go");
    expect(go).toContain("inset: 0 calc(-1 * var(--ot-space-2));");
    expect(go).toContain("width: auto;");
    expect(go).not.toContain("width: 100%");
  });
});

describe("the Done button under the pointer", () => {
  it("fills its circle, not the square around it", () => {
    expect(rule(MARKED_CSS, ".ots-frame .otl-donebar .otl-done:hover")).toContain(
      "background: transparent;",
    );
    expect(MARKED_CSS).toMatch(
      /@media \(hover: hover\) \{ \.otl-done:hover > span \{ background: var\(--ot-btn-hover\);/,
    );
  });

  it("keeps a 44 px place to tap", () => {
    const done = rule(MARKED_CSS, ".ots-frame .otl-donebar .otl-done");
    expect(done).toContain("width: 44px;");
    expect(done).toContain("height: 44px;");
  });
});
