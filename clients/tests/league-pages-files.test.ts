/** Each page under More says everything about itself in two files of its own
 * (src/league/pages), and the app's lists are made from them. */
import { cpSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import {
  LEAGUE_ROOT,
  LEAGUE_SECTIONS,
  leagueScripts,
  readLeaguePages,
  rowsModule,
} from "../scripts/pages.mjs";
import { SECTIONS } from "../src/league/more-layout";
import { PAGE_CODE } from "../src/league/more-pages";
import { meta, MORE } from "../src/league/more-meta";
import { LEAGUE_PAGES } from "../src/site/league-page-files";

/** A copy of the pages' folder with one file changed. */
function withChange(file: string, change: (text: string) => string): string {
  const root = mkdtempSync(join(tmpdir(), "league-"));
  cpSync(LEAGUE_ROOT, root, { recursive: true });
  writeFileSync(join(root, file), change(readFileSync(join(root, file), "utf8")));
  return root;
}

describe("the League pages' files", () => {
  const pages = readLeaguePages();

  it("may name exactly the groups More draws", () => {
    expect(LEAGUE_SECTIONS).toEqual([...SECTIONS]);
  });

  it("are what the app reads, each with its code", () => {
    const keys = pages.map((p) => p.key);
    expect(LEAGUE_PAGES.map((p) => p.key).sort()).toEqual([...keys].sort());
    expect(Object.keys(MORE).sort()).toEqual([...keys].sort());
    expect(Object.keys(PAGE_CODE).sort()).toEqual([...keys].sort());
    expect(Object.keys(leagueScripts())).toHaveLength(keys.length);
  });

  it("are written into the build as the app reads them from the source", async () => {
    const rows = await import("../src/site/league-list-rows");
    expect(rowsModule("league-list-rows.ts")).toBe(
      `export const LIST = ${JSON.stringify(rows.LIST)};`,
    );
  });

  it("stop the build on a wrong field, a missing one or a place taken twice", () => {
    const broken: [(text: string) => string, RegExp][] = [
      [(t) => t.replace('"group": "race"', '"group": "rase"'), /wrong "group"/],
      [(t) => t.replace('"on": "all",', ""), /wrong "on"/],
      [(t) => t.replace('"on": "all",', '"on": "all", "more": 1,'), /wrong "more"/],
      [(t) => t.replace(/"early": \[[^\]]*\]/, '"early": ["/auth/out"]'), /wrong "early"/],
      // The first page's place (nfl.json).
      [(t) => t.replace(/"order": \d+/, '"order": 10'), /"order" 10: both/],
    ];
    for (const [change, says] of broken) {
      const root = withChange("odds.json", change);
      expect(() => readLeaguePages(root)).toThrow(says);
      rmSync(root, { recursive: true });
    }
  });

  it("say so at once when the code asks for a page with no file", () => {
    expect(() => meta("nothing")).toThrow("nothing");
  });
});
