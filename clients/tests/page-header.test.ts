/** Issue #2644: every page has the site's header, with our name, the menu and the title. A
 * page without it must say why here. */
import { existsSync, readdirSync, readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

/** Pages that don't draw `PageHeader` themselves, each with the reason. */
const WITHOUT: Readonly<Record<string, string>> = {
  sample: "draws the League page, which has the header",
  season: "a deck of cards with its own top and a way back to the recap",
  try: "for someone without an account: its own top, as the front page has",
};

const PAGES = readdirSync("src/dashboard").filter((name) =>
  existsSync(`src/dashboard/${name}/page.json`),
);

/** The folder of src the page's own script is in. */
function folderOf(page: string): string {
  const html = readFileSync(`src/dashboard/${page}/index.html`, "utf8");
  return /src="\.\.\/\.\.\/([a-z0-9-]+)\/[a-z-]*main\.tsx"/.exec(html)?.[1] ?? "";
}

const drawsHeader = (folder: string): boolean =>
  readdirSync(`src/${folder}`)
    .filter((name) => name.endsWith(".tsx"))
    .some((name) => readFileSync(`src/${folder}/${name}`, "utf8").includes("<PageHeader"));

describe("the site's header", () => {
  it("is drawn by every page, or the page says why not", () => {
    expect(PAGES.length).toBeGreaterThan(40);
    const missing = PAGES.filter((page) => !(page in WITHOUT)).filter((page) => {
      const folder = folderOf(page);
      return folder === "" || !drawsHeader(folder);
    });
    expect(missing).toEqual([]);
  });

  it("has no reason left over for a page that has it, or is gone", () => {
    const stale = Object.keys(WITHOUT).filter(
      (page) => !PAGES.includes(page) || drawsHeader(folderOf(page)),
    );
    expect(stale).toEqual([]);
  });
});
