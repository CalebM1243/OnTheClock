/**
 * The user guide (/app/guide/) keeps up with the product: every page in the site menu
 * is linked from it, every League page tab is named in it, and its table of contents
 * points at headings that exist. A new page or tab fails here until the guide says
 * what it is: add a line to clients/src/dashboard/guide/index.html.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { TABS } from "../src/league/tabs";
import { SITE_PAGES } from "../src/ui/SiteNav";

const GUIDE = resolve("src/dashboard/guide/index.html");

function guide(): Document {
  return new DOMParser().parseFromString(readFileSync(GUIDE, "utf8"), "text/html");
}

/** The guide's words, with the line breaks and indents of the source folded away. */
function text(doc: Document): string {
  return (doc.querySelector("main")?.textContent ?? "").replace(/\s+/g, " ");
}

describe("the user guide", () => {
  it.each(SITE_PAGES.filter((p) => p.page !== "guide").map((p) => [p.label, p.href]))(
    "links to the %s page (%s)",
    (_label, href) => {
      const hrefs = [...guide().querySelectorAll("main a")].map((a) => a.getAttribute("href"));
      expect(hrefs, `add a link to ${href} in the user guide`).toContain(href);
    },
  );

  it.each(TABS.map((tab) => tab.label))("explains the League page's %s tab", (label) => {
    expect(text(guide()), `add a line for the "${label}" tab to the user guide`).toContain(
      `${label}:`,
    );
  });

  it("has a heading for every entry of its table of contents", () => {
    const doc = guide();
    const targets = [...doc.querySelectorAll('nav[aria-label="On this page"] a')].map(
      (a) => a.getAttribute("href") ?? "",
    );
    expect(targets.length).toBeGreaterThan(0);
    for (const target of targets) {
      expect(target.startsWith("#"), target).toBe(true);
      expect(doc.getElementById(target.slice(1)), target).not.toBeNull();
    }
  });

  it("numbers its sections in order", () => {
    const numbers = [...guide().querySelectorAll("h2")]
      .map((h) => /^(\d+)\./.exec(h.textContent?.trim() ?? "")?.[1])
      .filter((n): n is string => n !== undefined)
      .map(Number);
    expect(numbers).toEqual(numbers.map((_, i) => i + 1));
  });
});
