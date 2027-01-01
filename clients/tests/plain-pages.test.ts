/**
 * The guide, privacy policy and terms are plain HTML that reads without script. Their header
 * and footer are not copied into them: the build draws the app's own (site/chrome.tsx, #1591).
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { withEarlyStart } from "../scripts/early-start-plugin.mjs";
import { FOOT_MARK, HEAD_MARK, withChrome } from "../scripts/site-chrome-plugin.mjs";
import { draw } from "../src/site/chrome-draw";
import { BAR_PAGES, SITE_ACCOUNT, SITE_ALL, SITE_FOOTER, SITE_PAGES } from "../src/ui/SiteNav";

const source = (name: string): string =>
  readFileSync(resolve(`src/dashboard/${name}/index.html`), "utf8");

const links = (root: Document, scope: string): [string | null, string][] =>
  [...root.querySelectorAll(`${scope} a`)].map((a) => [a.getAttribute("href"), a.textContent]);

describe.each(["guide", "privacy", "terms"] as const)("the %s page", (name) => {
  const html = source(name);
  const built = new DOMParser().parseFromString(withChrome(html, name, draw(name)), "text/html");

  it("keeps two places for the header and footer, and no copy of its own", () => {
    expect(html.split(HEAD_MARK)).toHaveLength(2);
    expect(html.split(FOOT_MARK)).toHaveLength(2);
    expect(html).not.toMatch(/class="site-|\.site-(bar|foot|tabs|row|name)/);
    expect(html.match(/<script[^>]*>/g)).toEqual([
      '<script type="module" src="../../site/chrome-main.tsx">',
    ]);
  });

  it("has the app's menus and footer in the built page", () => {
    const menu = [...SITE_PAGES, SITE_ALL, SITE_ACCOUNT].map((p) => [p.href, p.label]);
    expect(links(built, '[aria-label="Handcuff pages"]')).toEqual(menu);
    expect(links(built, '[aria-label="Handcuff places"]')).toEqual(
      BAR_PAGES.map((p) => [p.href, p.label]),
    );
    const foot = links(built, "footer.ot-sitefoot").map(([, label]) => label);
    expect(foot).toEqual(SITE_FOOTER.map((f) => f.label));
    expect(built.querySelector("footer a[href$='?from=" + name + "']")).not.toBeNull();
  });

  it("doesn't get the script that asks the server early, or its styles a second time", () => {
    const page = '<head><script type="module" src="x.js"></script></head>';
    expect(withEarlyStart(page, `/${name}/index.html`, ["early.js"])).toBe(page);
    expect(withEarlyStart(page, "/board/index.html", ["early.js"])).toContain("early.js");
    expect(readFileSync(resolve("src/site/chrome.tsx"), "utf8")).not.toContain("_CSS");
  });
});
