/**
 * The guide, privacy policy and terms have no script (their security policy allows
 * none), so their menu and footer are plain HTML. This keeps them the same as the menu
 * the other pages build from `SITE_PAGES` and `SITE_FOOTER`.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { PROBLEM_HREF, SITE_FOOTER, SITE_PAGES } from "../src/ui/SiteNav";

function page(name: string): Document {
  const html = readFileSync(resolve(`src/dashboard/${name}/index.html`), "utf8");
  return new DOMParser().parseFromString(html, "text/html");
}

const hrefs = (root: Element | null): (string | null)[] =>
  [...(root?.querySelectorAll("a") ?? [])].map((a) => a.getAttribute("href"));

describe.each(["guide", "privacy", "terms"])("the %s page", (name) => {
  const doc = page(name);
  it("has no script", () => {
    expect(doc.querySelectorAll("script")).toHaveLength(0);
  });
  it("has the site menu as a row and as a Menu fold, both as SITE_PAGES", () => {
    const all = SITE_PAGES.map((p) => p.href);
    expect(hrefs(doc.querySelector(".site-row"))).toEqual(all);
    expect(hrefs(doc.querySelector(".site-fold nav"))).toEqual(all);
    expect(doc.querySelector(".site-fold summary")?.textContent?.trim()).toBe("Menu");
    const labels = [...doc.querySelectorAll(".site-row a")].map((a) => a.textContent);
    expect(labels).toEqual(SITE_PAGES.map((p) => p.label));
  });
  it("has the footer as SITE_FOOTER, the report link naming this page", () => {
    // The last link is "Report a problem", which says which page it was pressed on.
    const found = hrefs(doc.querySelector("footer.site-foot")).map((h) =>
      h === `${PROBLEM_HREF}?from=${name}` ? PROBLEM_HREF : h,
    );
    expect(found).toEqual(SITE_FOOTER.map((f) => f.href));
    const labels = [...doc.querySelectorAll("footer.site-foot a")].map((a) => a.textContent);
    expect(labels).toEqual(SITE_FOOTER.map((f) => f.label));
  });
});
