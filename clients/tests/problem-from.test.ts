/** Where a report says it was written from, and the short facts about the browser. */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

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

const names = readFileSync(resolve("../backend/src/ontheclock/problems/names.py"), "utf8");

/** The quoted strings of a Python tuple assignment, in order (`league-{tab}` stands for
 * the League tabs, as the file's own generator writes it). */
function tuple(name: string): string[] {
  const block = new RegExp(`^${name} = \\((.*?)\\)$`, "ms").exec(names);
  const one = /^LEAGUE_TABS = \((.*?)\)$/ms.exec(names)?.[1];
  if (block?.[1] === undefined || one === undefined) throw new Error(`no ${name} in names.py`);
  const tabs = [...one.matchAll(/"([^"]+)"/g)].map((m) => m[1] as string);
  return [...block[1].matchAll(/"([^"]+)"/g)].flatMap((m) =>
    m[1] === "league-{tab}" ? tabs.map((tab) => `league-${tab}`) : [m[1] as string],
  );
}

describe("the lists the server takes", () => {
  it("are the same as the server's, in the same words", () => {
    const tabs = tuple("LEAGUE_TABS");
    expect([...LEAGUE_TAB_NAMES]).toEqual(tabs);
    expect(tuple("PAGES")).toEqual([...PROBLEM_FROM]);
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
    expect(fromWords("new")).toBe("What's new");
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
    const config = readFileSync(resolve("vite.dashboard.config.ts"), "utf8");
    const folders = [...config.matchAll(/resolve\(root, "([a-z]+)\/index\.html"\)/g)].map(
      (m) => m[1] as string,
    );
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
