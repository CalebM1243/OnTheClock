/** The build step that takes the indentation out of the guide, privacy and terms pages. */
import { describe, expect, it } from "vitest";

import { staticPagesPlugin, withoutIndent } from "../scripts/static-pages-plugin.mjs";

describe("withoutIndent", () => {
  it("removes the spaces at the start of lines and keeps the text", () => {
    expect(withoutIndent("<div>\n    <p>Hi  there</p>\n\t\t<b>x</b>\n</div>")).toBe(
      "<div>\n<p>Hi  there</p>\n<b>x</b>\n</div>",
    );
  });
  it("keeps the line breaks and spaces inside pre and textarea", () => {
    const html = "<main>\n  <pre>\n    a\n      b\n</pre>\n  <textarea>\n  c</textarea>\n</main>";
    expect(withoutIndent(html)).toBe(
      "<main>\n<pre>\n    a\n      b\n</pre>\n<textarea>\n  c</textarea>\n</main>",
    );
  });
});

describe("the plugin", () => {
  const { handler } = staticPagesPlugin().transformIndexHtml;
  it.each(["/guide/index.html", "/privacy/index.html", "/terms/index.html"])(
    "changes %s",
    (path) => {
      expect(handler("<p>\n   x</p>", { path })).toBe("<p>\nx</p>");
    },
  );
  it("leaves every other page alone", () => {
    expect(handler("<p>\n   x</p>", { path: "/league/index.html" })).toBe("<p>\n   x</p>");
  });
});
