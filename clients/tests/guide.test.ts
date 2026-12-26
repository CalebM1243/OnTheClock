/**
 * The user guide (/app/guide/) keeps up with the product: every page in the site menu
 * is linked from it, every League page tab is named in it, and its table of contents
 * points at headings that exist. A new page or tab fails here until the guide says
 * what it is: add a line to clients/src/dashboard/guide/index.html.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { MAIN_TABS, TABS } from "../src/league/tabs";
import { ALL_PAGES } from "../src/ui/SiteNav";

const GUIDE = resolve("src/dashboard/guide/index.html");

function guide(): Document {
  return new DOMParser().parseFromString(readFileSync(GUIDE, "utf8"), "text/html");
}

/** The guide's words, with the line breaks and indents of the source folded away. */
function text(doc: Document): string {
  return (doc.querySelector("main")?.textContent ?? "").replace(/\s+/g, " ");
}

describe("the user guide", () => {
  it.each(ALL_PAGES.filter((p) => p.page !== "guide").map((p) => [p.label, p.href]))(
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

/** Words the guide names in bold or quotes as something to press or read on screen, each with
 * the source file that draws it. Rename a button and this fails until the guide follows. */
const SCREEN_WORDS: ReadonlyArray<readonly [string, string]> = [
  ["Turn on alerts", "src/league/PhoneAlerts.tsx"],
  ["Send a test alert", "src/league/PhoneAlerts.tsx"],
  ["All my leagues", "src/account/AlertSettings.tsx"],
  ["Before kickoff and Saturday evening", "src/account/AlertSettings.tsx"],
  ["Before my drafts", "src/account/AlertSettings.tsx"],
  ["Alert me before kickoff for this league", "src/league/PhoneAlerts.tsx"],
  ["Waivers and trade deadline", "src/account/AlertSettings.tsx"],
  ["Turn off on all phones", "src/account/AlertSettings.tsx"],
  ["Not my team?", "src/ui/MyTeam.tsx"],
  ["Likely still there", "src/ui/Panel.tsx"],
  ["Copy diagnostics", "src/ui/Panel.tsx"],
  ["Find my leagues", "src/league/LeagueChooser.tsx"],
  ["Switch league", "src/league/LeagueChooser.tsx"],
  ["Your ESPN draft is live. Follow it", "src/dashboard/espn-drafts.tsx"],
  ["Look again", "src/dashboard/espn-drafts.tsx"],
  ["Follow the draft", "src/dashboard/app.tsx"],
  ["Check my setup", "src/extension/options.html"],
  ["Needs a look", "src/extension/options.html"],
  ["Share past drafts", "src/extension/espn-share-panel.ts"],
];

describe("the guide's button names", () => {
  it.each(SCREEN_WORDS)("%s is still on screen in %s", (word, file) => {
    expect(readFileSync(resolve(file), "utf8"), `${file} no longer says "${word}"`).toContain(word);
    expect(text(guide()), `the guide no longer says "${word}"`).toContain(word);
  });

  it("names the League page's main buttons in their order", () => {
    const labels = [...MAIN_TABS.map((tab) => tab.short ?? tab.label), "More"];
    expect(text(guide())).toContain(
      `The buttons under the league name are ${labels
        .join(", ")
        .replace(/, ([^,]*)$/, " and $1")
        .replace("Trades", "Trades (the trade analyzer)")}`,
    );
  });
});
