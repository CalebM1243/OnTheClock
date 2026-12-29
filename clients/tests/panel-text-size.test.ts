/** The draft panel's text follows one unit (#1018): 1 px in the extension, where the draft
 * site's own font size must not resize it, and the pages' `--ot-u` on our site. */
import { describe, expect, it } from "vitest";

import { PRACTICE_CSS } from "../src/practice/styles";
import { DASHBOARD_CSS } from "../src/dashboard/styles";
import { PANEL_CSS } from "../src/ui/styles";

describe("the draft panel's text size", () => {
  it("writes every size as a number of --otc-u", () => {
    const fixed = [...PANEL_CSS.matchAll(/(?<![-\w])font(?:-size)?:\s*([^;}]+)/g)]
      .map((m) => m[1] ?? "")
      // Take away what is sized by the unit; a px or rem left over is a fixed size.
      .map((value) => value.replace(/calc\(\d+(\.\d+)? \* var\(--otc-u\)\)/g, ""))
      .filter((value) => /[\d.]+(px|rem|pt)\b/.test(value));
    expect(fixed).toEqual([]);
  });

  it("is 1 px on the panel itself, whatever the host page's font size is", () => {
    expect(PANEL_CSS).toMatch(/\.otc, \.otc-pill \{[^}]*--otc-u: 1px;/);
    expect(PANEL_CSS).not.toMatch(/[\d.]rem\b/);
  });

  it("follows the pages' unit on our own site", () => {
    expect(DASHBOARD_CSS).toContain("#app > .otc { --otc-u: var(--ot-u, 1px);");
    expect(PRACTICE_CSS).toContain(
      ".otp-advice > .otc { --otc-u: var(--ot-u, 1px); overflow-y: auto; }",
    );
  });
});
