/** The build step that leaves comments out of the style sheets the pages carry. */
import { describe, expect, it } from "vitest";

import { cssCommentsPlugin } from "../scripts/css-comments-plugin.mjs";

const plugin = cssCommentsPlugin();
const CSS = "export const X = `\n/* note */\n.a { color: red; }\n/* two\nlines */ .b { top: 0; }`;";

describe("css comments plugin", () => {
  it.each([
    "/repo/clients/src/league/styles.ts",
    "/repo/clients/src/league/lineup.styles.ts",
    "/repo/clients/src/site/base.ts",
    "C:\\\\repo\\\\clients\\\\src\\\\league\\\\styles.ts",
  ])("removes comments and keeps the style in %s", (id) => {
    const out = plugin.transform(CSS, id);
    expect(out?.code).toContain(".a { color: red; }");
    expect(out?.code).toContain(".b { top: 0; }");
    expect(out?.code).not.toContain("/*");
  });

  it.each([
    "/repo/clients/src/league/Waivers.tsx",
    "/repo/clients/src/ui/panel.ts",
    "/repo/clients/scripts/styles.ts",
  ])("does not touch %s", (id) => {
    expect(plugin.transform(CSS, id)).toBeNull();
  });
});
