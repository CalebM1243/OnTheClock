/** The short season's list of pages (tests/season/pages.ts) keeps up with the app's, and
 * its rules catch what they are for. */
import { describe, expect, it } from "vitest";

import { faultsOnPage, type Seen } from "./season/checks.ts";
import { MORE_PAGES, rowFaults, unlisted } from "./season/pages.ts";

const seen = (text: string, when: NonNullable<Seen["when"]>): string[] =>
  faultsOnPage({ moment: "m", tab: "t", text, sidewaysPixels: 0, when });

const ROWS = MORE_PAGES.map((page) => page.label).filter(
  (label) => !["All players", "Who's left", "Your dynasty roster", "Two teams"].includes(label),
);

describe("the season check's pages", () => {
  it("has a line only for pages the app has", () => {
    expect(unlisted()).toEqual([]);
  });

  it("names a line for a page the app has not", () => {
    const pages = MORE_PAGES.filter((page) => page.id !== "roster");
    expect(unlisted(pages)).toEqual([
      'tests/season/pages.ts has a line for "roster", which the app has not',
    ]);
  });

  it("names a row that is missing, and one that should not be there", () => {
    expect(rowFaults(ROWS, "season")).toEqual([]);
    expect(
      rowFaults(
        ROWS.filter((r) => r !== "Luck"),
        "season",
      ),
    ).toEqual(["More has no row for Luck"]);
    expect(rowFaults([...ROWS, "Who's left"], "season")[0]).toMatch(/^More lists Who's left/);
  });

  it("asks for no row where the page is a tab, and names one that is both", () => {
    const after = ["Off-season", "Recap", "Standings", "More"];
    const rows = ROWS.filter((r) => r !== "Season recap" && r !== "Standings");
    expect(rowFaults(rows, "season", false, after)).toEqual([]);
    expect(rowFaults([...rows, "Standings"], "season", false, after)).toEqual([
      "Standings is a tab and a row of More",
    ]);
  });
});

describe("what a page may not say", () => {
  it("is this week once the season is over", () => {
    expect(seen("Up 3 spots this week", "over")).toHaveLength(1);
    expect(seen("Up 3 spots this week", "season")).toEqual([]);
  });

  it("is that the season is over before it began", () => {
    expect(seen("The regular season is over.", "before")).toHaveLength(1);
    expect(seen("The regular season is over.", "over")).toEqual([]);
  });

  it("is a week the NFL hasn't got, at any time", () => {
    for (const when of ["before", "season", "over"] as const) {
      expect(seen("Week 19 recap", when)).toHaveLength(1);
    }
    expect(seen("Week 18 recap", "over")).toEqual([]);
  });
});
