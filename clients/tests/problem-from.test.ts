/** Where a report says it was written from, and the short facts about the browser. */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { pageInputs } from "../scripts/pages.mjs";

import { TABS } from "../src/league/tabs";
import { MORE_ID } from "../src/league/MoreList";
import {
  BROWSER_NAMES,
  LEAGUE_TAB_NAMES,
  PROBLEM_FROM,
  SYSTEM_NAMES,
  backPath,
  clientFacts,
  clientWords,
  fromForPath,
  fromWords,
  leagueFrom,
  problemFrom,
  problemPath,
} from "../src/site/problem-from";
import { LEAGUE_PAGES } from "../src/site/league-page-files";
import { nameRows } from "../src/site/league-row-lists.mjs";

const names = readFileSync(resolve("../backend/src/ontheclock/problems/names.py"), "utf8");

/** The quoted strings of a Python tuple assignment, in order. */
function tuple(name: string): string[] {
  const block = new RegExp(`^${name} = \\((.*?)\\)$`, "ms").exec(names);
  if (block?.[1] === undefined) throw new Error(`no ${name} in names.py`);
  return [...block[1].matchAll(/"([^"]+)"/g)].map((m) => m[1] as string);
}

describe("the lists the server takes", () => {
  // The pages' own names come from their page.json on both sides (pages.py reads them).
  it("are the same as the server's, in the same words", () => {
    // The pages under More come from their own files on both sides.
    expect([...LEAGUE_TAB_NAMES]).toEqual([
      ...["week", "lineup", "waivers", "trade"],
      ...nameRows(LEAGUE_PAGES),
      "more",
    ]);
    expect(names).toContain(
      'LEAGUE_TABS = ("week", "lineup", "waivers", "trade", *LEAGUE_PAGE_IDS, "more")',
    );
    const others = /^OTHER_LABELS = \{(.*?)\}$/ms.exec(names)?.[1] ?? "";
    const theirs = [...others.matchAll(/"([^"]+)": "([^"]+)"/g)].map((m) => [m[1], m[2]]);
    expect(theirs).toHaveLength(5);
    for (const [name, words] of theirs) expect(fromWords(name as string)).toBe(words);
    expect([...BROWSER_NAMES]).toEqual(tuple("BROWSERS"));
    expect([...SYSTEM_NAMES]).toEqual(tuple("SYSTEMS"));
  });

  it("name every League tab, so a new tab is listed here and on the server", () => {
    for (const tab of TABS) expect(LEAGUE_TAB_NAMES, tab.id).toContain(tab.id);
    expect(LEAGUE_TAB_NAMES).toContain(MORE_ID);
  });

  it("has words for every name", () => {
    for (const name of PROBLEM_FROM) expect(fromWords(name)).not.toBe("");
    expect(fromWords("league-waivers")).toBe("League, Waivers");
    expect(fromWords("panel-espn")).toBe("Draft panel on ESPN");
    // A name with no words of its own would read as a League tab ("League, New").
    for (const name of PROBLEM_FROM) {
      if (!name.startsWith("league-")) expect(fromWords(name), name).not.toMatch(/^League, /);
    }
  });
});

describe("naming where a page is", () => {
  it("uses only the folder under /app/, never the query or the # part", () => {
    expect(fromForPath("/app/")).toBe("panel");
    expect(fromForPath("/app/league/")).toBe("league");
    expect(fromForPath("/app/cheatsheet/")).toBe("cheatsheet");
    expect(fromForPath("/app/problem/")).toBe("problem");
    expect(problemFrom(fromForPath("/app/unknown-page/"))).toBe("other");
    expect(fromForPath("/somewhere/else")).toBe("panel");
  });

  it("names a League tab from the code's own list of tabs", () => {
    expect(leagueFrom("waivers")).toBe("league-waivers");
    for (const tab of TABS) expect(PROBLEM_FROM, tab.id).toContain(leagueFrom(tab.id));
    expect(PROBLEM_FROM).toContain(leagueFrom(MORE_ID));
  });

  it("has a name for every folder of the site, so a page's footer names it", () => {
    const folders = Object.keys(pageInputs()).filter((name) => name !== "main");
    expect(folders.length).toBeGreaterThan(12);
    for (const folder of folders)
      expect(problemFrom(fromForPath(`/app/${folder}/`)), folder).not.toBe("other");
  });

  it("turns a made-up name into other", () => {
    expect(problemFrom("league-waivers")).toBe("league-waivers");
    expect(problemFrom("https://evil.example/")).toBe("other");
    expect(problemFrom("")).toBe("other");
    expect(problemFrom(null)).toBe("other");
  });

  it("builds the report page's address with the name and a well-formed extension version", () => {
    expect(problemPath("league-waivers")).toBe("/app/problem/?from=league-waivers");
    expect(problemPath("panel-espn", "0.1.2")).toBe("/app/problem/?from=panel-espn&ext=0.1.2");
    expect(problemPath("panel-espn", "0.1/2<")).toBe("/app/problem/?from=panel-espn");
  });

  it("leads back only to a page that can be gone back to", () => {
    expect(backPath("panel")).toBe("/app/");
    expect(backPath("front")).toBe("/app/");
    expect(fromWords("front")).toBe("Front page");
    expect(backPath("league-lineup")).toBe("/app/league/");
    expect(backPath("stats")).toBe("/app/stats/");
    for (const none of ["panel-espn", "panel-sleeper", "extension-settings", "other"] as const)
      expect(backPath(none)).toBeNull();
  });
});

describe("the browser's short facts", () => {
  it.each([
    [
      "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36",
      "Chrome 143 on Windows",
    ],
    [
      "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36 Edg/143.0.0.0",
      "Edge 143 on Windows",
    ],
    [
      "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.2 Safari/605.1.15",
      "Safari 18 on macOS",
    ],
    [
      "Mozilla/5.0 (iPhone; CPU iPhone OS 18_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.2 Mobile/15E148 Safari/604.1",
      "Safari 18 on iOS",
    ],
    [
      "Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Mobile Safari/537.36",
      "Chrome 143 on Android",
    ],
    [
      "Mozilla/5.0 (X11; Linux x86_64; rv:134.0) Gecko/20100101 Firefox/134.0",
      "Firefox 134 on Linux",
    ],
    [
      "Mozilla/5.0 (Linux; Android 14; SM-S921B) AppleWebKit/537.36 (KHTML, like Gecko) SamsungBrowser/27.0 Chrome/125.0.0.0 Mobile Safari/537.36",
      "Samsung Internet 27 on Android",
    ],
    ["curl/8.0", "other on other"],
    ["", "other on other"],
  ])("reads %s as %s", (agent, words) => {
    expect(clientWords(clientFacts(agent))).toBe(words);
  });

  it("keeps nothing of the user agent but a name, a whole number and a name", () => {
    const facts = clientFacts("Mozilla/5.0 (Windows NT 10.0) Chrome/143.0.0.0 secret-token-abc");
    expect(Object.keys(facts).sort()).toEqual(["browser", "browserVersion", "system"]);
    expect(JSON.stringify(facts)).not.toContain("secret");
    expect(Number.isInteger(facts.browserVersion)).toBe(true);
  });
});
