/** The League page loads every tab's styles into one `<style>`, so a class name used by
 * two sources (#937: `.otl-bar` was the league bar and a 10 px chart bar) is decided by
 * whichever comes last. This fails when two sources give the same single-class selector
 * different rules, unless the pair is listed here with a reason. */
import { describe, expect, it } from "vitest";

import { DASHBOARD_CSS } from "../src/dashboard/styles";
import { STATS_CSS } from "../src/stats/styles";
import { SITE_NAV_CSS } from "../src/ui/SiteNav";
import { ALL_LEAGUES_CSS } from "../src/league/all-leagues.styles";
import { AROUND_CSS } from "../src/league/AroundLeague";
import { GAME_CSS } from "../src/league/GameRows";
import { START_CSS } from "../src/league/start.styles";
import { LEAGUE_CSS } from "../src/league/styles";
import { MORE_STYLES } from "../src/league/more-styles";
import { MORE, type MoreId } from "../src/league/more-meta";
import { TABS, isMoreTab } from "../src/league/tabs";

interface Source {
  name: string;
  css: string;
}

export const SOURCES: Source[] = [
  { name: "dashboard", css: DASHBOARD_CSS },
  { name: "stats", css: STATS_CSS },
  { name: "league", css: LEAGUE_CSS },
  { name: "all leagues", css: ALL_LEAGUES_CSS },
  { name: "start", css: START_CSS },
  { name: "games", css: GAME_CSS },
  { name: "around", css: AROUND_CSS },
  ...TABS.filter((tab) => !isMoreTab(tab.id)).map((tab) => ({
    name: `tab ${tab.id}`,
    css: tab.css ?? "",
  })),
  ...Object.entries(MORE_STYLES).map(([page, css]) => ({
    name: `tab ${MORE[page as MoreId].id}`,
    css,
  })),
  { name: "site nav", css: SITE_NAV_CSS },
];

/** Selectors that are repeated on purpose (identical meaning), with the reason. */
const ALLOWED: Record<string, string> = {
  ".otl-up": "colour only, the same green in every source (one adds !important)",
  ".otl-down": "colour only, the same red in every source (one adds !important)",
  ".otl-sr": "visually hidden text in both; they differ only in padding and margin of a 1 px box",
  ".ots-card": "the shared card, each page restyles it on purpose (its own page loads only one)",
  ".otl-axis":
    "older: luck sets the line (stroke), odds the label (fill); neither bar is hidden by it",
  ".otl-chart":
    "older: three charts on three tabs differ in width only; not the #937 fault, rename later",
};

/** Every source's rules for each selector that is one bare class, as one text per source. */
export function singleClassRules(sources: readonly Source[]): Map<string, Map<string, string>> {
  const found = new Map<string, Map<string, string>>();
  for (const { name, css } of sources) {
    const plain = css.replace(/\/\*[\s\S]*?\*\//g, "");
    for (const match of plain.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
      const body = (match[2] ?? "").replace(/\s+/g, " ").trim();
      for (const raw of (match[1] ?? "").split(",")) {
        const selector = raw.trim();
        if (!/^\.[\w-]+$/.test(selector)) continue;
        const bySource = found.get(selector) ?? new Map<string, string>();
        bySource.set(name, `${bySource.get(name) ?? ""}${body};`);
        found.set(selector, bySource);
      }
    }
  }
  return found;
}

export function clashes(sources: readonly Source[]): string[] {
  const out: string[] = [];
  for (const [selector, bySource] of singleClassRules(sources)) {
    if (new Set(bySource.values()).size > 1 && !(selector in ALLOWED)) {
      out.push(`${selector}: ${[...bySource.keys()].join(" and ")}`);
    }
  }
  return out.sort();
}

describe("class names shared by the League page's style sources", () => {
  it("are not given different rules by two sources", () => {
    expect(clashes(SOURCES)).toEqual([]);
  });

  it("is able to see a clash (the league bar against a 10 px chart bar)", () => {
    const sources = [
      { name: "league", css: ".otl-bar { display: flex; }" },
      { name: "analyzer", css: ".otl-bar { height: 10px; overflow: hidden; }" },
    ];
    expect(clashes(sources)).toEqual([".otl-bar: league and analyzer"]);
  });

  it("lets one source repeat itself and two sources agree", () => {
    const sources = [
      { name: "a", css: ".x { color: red; } .x { color: red; }" },
      { name: "b", css: ".x { color: red; } .x { color: red; }" },
    ];
    expect(clashes(sources)).toEqual([]);
  });

  it("keeps the league bar and the trade analyzer's bar apart", () => {
    const league = singleClassRules(SOURCES);
    expect([...(league.get(".otl-bar") ?? new Map()).keys()]).toEqual(["league"]);
    expect([...(league.get(".otl-find") ?? new Map()).keys()]).toEqual(["league"]);
  });
});
