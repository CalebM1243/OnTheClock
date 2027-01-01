/**
 * The user guide (/app/guide/) keeps up with the product: every page in the site menu
 * is linked from it, every League page tab is named in it, and its table of contents
 * points at headings that exist. A new page or tab fails here until the guide says
 * what it is: add a line to clients/src/dashboard/guide/index.html.
 */
import { readFileSync, readdirSync } from "node:fs";
import { join, resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { MAIN_TABS, TABS } from "../src/league/tabs";
import { ALL_PAGES } from "../src/ui/SiteNav";
import { pageList, withPageList } from "../scripts/guide-pages-plugin.mjs";

const GUIDE = resolve("src/dashboard/guide/index.html");

function guide(): Document {
  return new DOMParser().parseFromString(withPageList(readFileSync(GUIDE, "utf8")), "text/html");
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

  // Other pages and messages link to these.
  it.each([
    "install",
    "update",
    "sign-in",
    "draft",
    "panel",
    "phone",
    "add-to-phone",
    "before",
    "share",
    "league",
    "guillotine",
    "alerts",
    "trust",
    "trouble",
    "pages",
    "your-data",
  ])("keeps the address #%s", (id) => {
    expect(guide().getElementById(id)).not.toBeNull();
  });

  it("opens with how to start, then the words", () => {
    const ids = [...guide().querySelectorAll("main > section")].map((e) => e.id);
    expect(ids).toEqual(["start", "words"]);
  });

  // The list of all pages is written by the build from each page's own help, so it isn't
  // counted: the guide's own words don't grow with a new page.
  it("stays short: at most 2,400 words, what is folded away included", () => {
    const own = new DOMParser().parseFromString(readFileSync(GUIDE, "utf8"), "text/html");
    expect(text(own).trim().split(" ").length).toBeLessThanOrEqual(2400);
  });

  it("ends with every page and what it answers", () => {
    const list = pageList();
    expect(list.match(/<li>/g)?.length).toBeGreaterThan(30);
    expect(guide().querySelector("#pages")?.textContent).toContain(
      "Each team's chance of the playoffs and the title.",
    );
  });

  it("gives every topic a tile at the top and a way back to the tiles", () => {
    const doc = guide();
    const topics = [...doc.querySelectorAll("main section:has(.topic)")];
    expect(topics.length).toBeGreaterThan(5);
    const tiles = [...doc.querySelectorAll("#topics a")].map((a) => a.getAttribute("href"));
    for (const topic of topics) {
      const name = topic.querySelector("h2")?.textContent ?? "";
      expect(topic.querySelector('.topic a[href="#topics"]'), name).not.toBeNull();
      // "Your data" is the small print at the end: no tile.
      if (name !== "Your data") expect(tiles, name).toContain(`#${topic.id}`);
    }
  });

  it("puts a folded part's address inside the fold, so a link to it opens it", () => {
    const doc = guide();
    expect(doc.querySelectorAll("details").length).toBeGreaterThan(0);
    expect([...doc.querySelectorAll("details[id], summary[id]")].map((e) => e.id)).toEqual([]);
    expect(doc.getElementById("guillotine")?.closest("details")).not.toBeNull();
  });
});

/** Words the guide names in bold or quotes as something to press or read on screen, each with
 * the source file that draws it. Rename a button and this fails until the guide follows. */
const SCREEN_WORDS: ReadonlyArray<readonly [string, string]> = [
  ["See both lineups", "src/league/MatchupCard.tsx"],
  ["Players you follow", "src/league/Followed.tsx"],
  ["Find a trade", "src/league/TradeSend.tsx"],
  ["Sign out everywhere else", "src/account/AccountApp.tsx"],
  ["Turn on alerts", "src/league/PhoneAlerts.tsx"],
  ["Send a test alert", "src/league/PhoneAlerts.tsx"],
  ["All my leagues", "src/account/AlertSettings.tsx"],
  ["Before kickoff and Saturday evening", "src/account/AlertSettings.tsx"],
  ["When my player's status changes", "src/account/AlertSettings.tsx"],
  ["Touchdowns", "src/account/AlertSettings.tsx"],
  ["When my pick is near", "src/account/AlertSettings.tsx"],
  ["Before my drafts", "src/account/AlertSettings.tsx"],
  ["Waivers and trade deadline", "src/account/AlertSettings.tsx"],
  ["Turn off on all devices", "src/account/AlertSettings.tsx"],
  ["Not my team?", "src/ui/MyTeam.tsx"],
  ["Likely still there", "src/ui/Panel.tsx"],
  ["Copy diagnostics", "src/ui/Panel.tsx"],
  ["Find my leagues", "src/league/LeagueChooser.tsx"],
  ["Switch league", "src/league/LeagueChooser.tsx"],
  ["Your ESPN draft is live. Follow it", "src/dashboard/espn-drafts.tsx"],
  ["Look again", "src/dashboard/espn-drafts.tsx"],
  ["Open the draft", "src/dashboard/Lobby.tsx"],
  ["Follow a different draft", "src/dashboard/Lobby.tsx"],
  ["Check my setup", "src/extension/options.html"],
  ["Needs a look", "src/extension/options.html"],
  ["Share past drafts", "src/extension/espn-share-panel.ts"],
];

/** The pages' own source, without the guide and without comments: what is on somebody's screen. */
function sources(): string {
  return readdirSync(resolve("src"), { recursive: true, encoding: "utf8" })
    .filter((file) => /\.(tsx?|html)$/.test(file) && !/api\.gen|guide/.test(file))
    .map((file) => readFileSync(join(resolve("src"), file), "utf8"))
    .join("\n")
    .replace(/\/\*[\s\S]*?\*\/|^\s*\/\/.*$|<!--[\s\S]*?-->/gm, "")
    .replace(/&apos;/g, "'")
    .replace(/\s+/g, " ");
}

/** The buttons, tabs and tags the guide tells a person to look for. */
function named(doc: Document): string[] {
  const names = [...doc.querySelectorAll("main b.ui:not([data-elsewhere])")].map((name) =>
    (name.textContent ?? "").replace(/\s+/g, " ").trim(),
  );
  return [...new Set(names)];
}

/** Whether the name stands by itself in the source: all of a string or of an element's text,
 * or the start of one that goes on with a value (`Toss-up with ${name}`). */
function onScreen(name: string, source: string): boolean {
  const words = name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return new RegExp(`["'\`>] ?${words}(?: ?["'\`<]|:| ?[$]?[{])`).test(source);
}

describe("the guide's button names", () => {
  const source = sources();

  it.each(named(guide()))("%s is on some screen", (name) => {
    expect(
      onScreen(name, source),
      `the guide says "${name}", but no page shows it any more: correct ` +
        `src/dashboard/guide/index.html (data-elsewhere is for Chrome's and phones' own names)`,
    ).toBe(true);
  });

  it("notices a name that is gone, whatever else still holds the words", () => {
    expect(onScreen("Follow it now", "<button> Follow the draft </button>")).toBe(false);
    expect(onScreen("Follow the draft", "<button> Follow the draft </button>")).toBe(true);
    expect(onScreen("Plan for", "`Plan for ${name}`")).toBe(true);
    expect(onScreen("Plan", '"Plan for it"')).toBe(false);
  });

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
