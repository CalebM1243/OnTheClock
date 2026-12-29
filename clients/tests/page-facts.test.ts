/** Every page describes itself in its own `page.json` (scripts/pages.mjs): a new page needs
 * no line anywhere else to be built, found, checked and named in a report. */
import { cpSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { afterEach, describe, expect, it } from "vitest";

import {
  PAGES_ROOT,
  checkedPages,
  pageInputs,
  readPages,
  serverList,
  rowsModule,
} from "../scripts/pages.mjs";
import { FOOTER, MENU } from "../src/site/page-menu-rows";
import { REPORTS } from "../src/site/page-report-rows";
import { SEARCH } from "../src/site/page-search-rows";
import { PLACES } from "../src/site/jump-list";
import { PROBLEM_FROM, fromWords } from "../src/site/problem-from";

const made: string[] = [];
afterEach(() => {
  for (const dir of made.splice(0)) rmSync(dir, { recursive: true, force: true });
});

const PLAIN = {
  label: "Byes",
  report: "Byes",
  menu: null,
  footer: null,
  search: null,
  everything: null,
};

/** A copy of the real pages with one more folder, holding `facts` (none: no page.json). */
function withPage(facts: object | null): string {
  const root = mkdtempSync(join(tmpdir(), "pages-"));
  made.push(root);
  cpSync(PAGES_ROOT, root, {
    recursive: true,
    filter: (from) => !/\.(tsx?|png|jpg|webp|mp4|woff2)$/.test(from),
  });
  mkdirSync(join(root, "byes"));
  writeFileSync(join(root, "byes/index.html"), "<title>Byes</title>");
  if (facts !== null) writeFileSync(join(root, "byes/page.json"), JSON.stringify(facts));
  return root;
}

describe("a page's own file", () => {
  it("is all a new page needs to be built, checked and named in a report", () => {
    const root = withPage({ ...PLAIN, description: "Bye weeks." });
    expect(Object.keys(pageInputs(root))).toContain("byes");
    expect(checkedPages("phone", root)).toContain("/byes/");
    expect(checkedPages("a11y", root)).toContain("/byes/");
    expect(serverList(readPages(root)).find((p) => p.id === "byes")).toEqual({
      id: "byes",
      file: "byes/index.html",
      report: "Byes",
      listed: null,
      preview: true,
    });
  });

  it("stops the build when it is missing, naming it", () => {
    expect(() => readPages(withPage(null))).toThrow(/byes.page\.json is missing/);
  });

  it.each([
    ["a field left out", { label: "Byes" }, /byes.page\.json: wrong "report"/],
    ["a wrong value", { ...PLAIN, search: { order: 1 } }, /wrong "search"/],
    ["an unknown field", { ...PLAIN, colour: "red" }, /wrong "colour"/],
    ["a question to another site", { ...PLAIN, early: ["https://a.example/"] }, /wrong "early"/],
    ["a question that isn't the server's", { ...PLAIN, early: ["/auth/out"] }, /wrong "early"/],
    ["a section nobody has", { ...PLAIN, menu: { section: "Fun", order: 1 } }, /wrong "menu"/],
    ["a taken place", { ...PLAIN, menu: { section: "Prep", order: 30 } }, /order 30: both/],
  ])("stops the build on %s", (_, facts, says) => {
    expect(() => readPages(withPage(facts))).toThrow(says);
  });

  it("is where site search and the report names come from", () => {
    for (const page of readPages()) {
      expect(PROBLEM_FROM).toContain(page.id);
      expect(fromWords(page.id)).toBe(page.report);
      if (page.search !== null) expect(PLACES.map((p) => p.href)).toContain(page.address);
    }
  });

  it("is written into a build as the same lists the source files give", () => {
    const built = ["menu", "search", "report"]
      .map((list) => rowsModule(`page-${list}-rows.ts`))
      .join("\n");
    for (const [name, rows] of Object.entries({ MENU, FOOTER, SEARCH, REPORTS }))
      expect(built).toContain(`export const ${name} = ${JSON.stringify(rows)};`);
  });
});
