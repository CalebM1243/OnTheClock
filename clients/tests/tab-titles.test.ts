/** #1166: one pattern for every tab title: the page first, then the product. */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative, resolve } from "node:path";
import { describe, expect, it } from "vitest";

import { PRODUCT_NAME, pageTitle } from "../src/site/name";

const SRC = resolve(__dirname, "..", "src");

function htmlPages(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return htmlPages(path);
    return name.endsWith(".html") ? [path] : [];
  });
}

/** The dashboard's own front page names the product itself (#1113 owns its wording). */
const FRONT_PAGE = join(SRC, "dashboard", "index.html");
/** So does the mock draft a stranger comes to from a search (#1380). */
const TRY_PAGE = join(SRC, "dashboard", "try", "index.html");

describe("tab titles", () => {
  it("builds 'Page · Handcuff', and names both when one page sits inside another", () => {
    expect(pageTitle("Prep board")).toBe("Prep board · Handcuff");
    expect(pageTitle("Lineup", "League")).toBe("Lineup · League · Handcuff");
    expect(PRODUCT_NAME).toBe("Handcuff");
  });

  const pages = htmlPages(SRC);
  it("finds the pages", () => expect(pages.length).toBeGreaterThanOrEqual(18));

  it.each(pages.map((page) => [relative(SRC, page), page]))(
    "%s has a title in the pattern",
    (_name, page) => {
      const title = /<title>([^<]*)<\/title>/.exec(readFileSync(page, "utf8"))?.[1];
      expect(title).toBeDefined();
      if (page === FRONT_PAGE || page === TRY_PAGE) {
        expect(title).toMatch(/^Handcuff: /);
        return;
      }
      expect(title).toMatch(new RegExp(`^[^·]+ · ${PRODUCT_NAME}$`));
      expect(title).not.toMatch(/ - |: /);
    },
  );
});
