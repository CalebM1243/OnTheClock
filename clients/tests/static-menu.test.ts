/**
 * The guide, privacy policy and terms have no script (their security policy allows
 * none), so their menu and footer are plain HTML. This keeps them the same as the menu
 * the other pages build from `SITE_PAGES` and `SITE_FOOTER`.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { FRAME_WIDE } from "../src/site/wide";
import { BAR_PAGES, PROBLEM_HREF, SITE_ACCOUNT, SITE_FOOTER, SITE_PAGES } from "../src/ui/SiteNav";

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
  it("has the site menu as a row, SITE_PAGES then Account", () => {
    const all = [...SITE_PAGES.map((p) => p.href), SITE_ACCOUNT.href];
    expect(hrefs(doc.querySelector(".site-row"))).toEqual(all);
    const labels = [...doc.querySelectorAll(".site-row a")].map((a) => a.textContent);
    expect(labels).toEqual([...SITE_PAGES.map((p) => p.label), SITE_ACCOUNT.label]);
  });
  it("has the phone's bar at the bottom, as BAR_PAGES", () => {
    expect(hrefs(doc.querySelector(".site-tabs"))).toEqual(BAR_PAGES.map((p) => p.href));
    const labels = [...doc.querySelectorAll(".site-tabs a")].map((a) => a.textContent?.trim());
    expect(labels).toEqual(BAR_PAGES.map((p) => p.label));
    expect(doc.querySelectorAll(".site-tabs svg")).toHaveLength(5);
  });
  it("has the footer as SITE_FOOTER, the report link naming this page", () => {
    // Guide first, on a phone only: it has no place in the bar.
    expect(doc.querySelector("footer .site-phone")?.getAttribute("href")).toBe("/app/guide/");
    const links = "footer.site-foot a:not(.site-phone)";
    // The last link is "Report a problem", which says which page it was pressed on.
    const found = hrefs(doc.querySelector("footer.site-foot"))
      .slice(1)
      .map((h) => (h === `${PROBLEM_HREF}?from=${name}` ? PROBLEM_HREF : h));
    expect(found).toEqual(SITE_FOOTER.map((f) => f.href));
    const labels = [...doc.querySelectorAll(links)].map((a) => a.textContent);
    expect(labels).toEqual(SITE_FOOTER.map((f) => f.label));
  });
});

describe.each(["guide", "privacy", "terms"])("the %s page's logo and name", (name) => {
  const doc = page(name);
  const logo = readFileSync(resolve("src/ui/common.tsx"), "utf8");
  it("has the app's logo", () => {
    const svg = doc.querySelector(".site-name svg");
    expect(svg?.getAttribute("viewBox")).toBe("12 12 72 72");
    const paths = [...(svg?.querySelectorAll("path") ?? [])].map((p) => p.getAttribute("d") ?? "");
    expect(paths.length).toBeGreaterThan(0);
    // The same drawing as the shared Logo component: the cut and the football.
    for (const path of paths.filter((p) => p.startsWith("M24") || p.startsWith("M29.5")))
      expect(logo).toContain(`d="${path}"`);
    expect(svg?.querySelectorAll("rect[rx='8.5']").length).toBe(2);
  });
  it("has the name with nothing after it, and links to the app", () => {
    const link = doc.querySelector("a.site-name");
    expect(link?.getAttribute("href")).toBe("/app/");
    expect(link?.querySelector("b")?.textContent).toBe("Handcuff");
    expect(link?.textContent?.trim()).toBe("Handcuff");
  });
});

describe.each(["guide", "privacy", "terms"])("the %s page's header frame", (name) => {
  it("is as wide, and as far in from the edges, as the app's (#1308)", () => {
    const html = readFileSync(resolve(`src/dashboard/${name}/index.html`), "utf8");
    const app = /\.ots-frame \{[^}]*max-width: (\d+px)/.exec(
      readFileSync(resolve("src/site/base.ts"), "utf8"),
    )?.[1];
    expect(app).toBe("1080px");
    expect(html).toMatch(new RegExp(`\\.site-bar,\\s*\\.site-foot \\{\\s*max-width: ${app};`));
    // And on a computer, where the app's frame grows with the window.
    expect(html).toContain(`max-width: ${FRAME_WIDE};`);
  });
});
