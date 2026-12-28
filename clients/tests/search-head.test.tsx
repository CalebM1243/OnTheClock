/** What search results, link previews and visitors without scripts see of the public pages. */
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { resolve } from "node:path";

import { cleanup, render } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { DESCRIPTIONS, plainFront, withDescription } from "../scripts/search-head-plugin.mjs";
import { readPages } from "../scripts/pages.mjs";
import * as front from "../src/dashboard/front/FrontPage";

afterEach(cleanup);

const SOURCE = resolve(import.meta.dirname, "../src/dashboard");
describe("descriptions", () => {
  it("every page the server may list has one, short enough to be shown whole", () => {
    // The front page has its words in its index.html (backend api/search.py lists these).
    const files = readPages()
      .filter((page) => "listed" in page)
      .map((page) => page.file);
    expect(files.length).toBeGreaterThanOrEqual(7);
    for (const file of files) {
      const built = withDescription(readFileSync(resolve(SOURCE, file), "utf8"), `/${file}`);
      const texts = [...built.matchAll(/name="description"\s+content="([^"]*)"/g)];
      expect(texts, file).toHaveLength(1);
      expect(texts[0]?.[1]?.length ?? 0).toBeGreaterThan(50);
      expect(texts[0]?.[1]?.length ?? 999).toBeLessThanOrEqual(160);
      expect(built.match(/property="og:title"/g), file).toHaveLength(1);
      const own = readPages().find((page) => page.file === file)?.sharePicture;
      expect(built, file).toContain(`content="/app/${own ?? "share.png"}"`);
    }
  });

  it("names a page's own picture where it has one, a 1200 by 630 file under 300 KB", () => {
    const own = readPages().filter((page) => page.sharePicture !== undefined);
    expect(own.map((page) => page.id).sort()).toEqual([
      "draft-order",
      "grade",
      "guillotine",
      "handcuffs",
      "host",
      "schedule",
      "strategies",
      "team-names",
    ]);
    for (const page of own) {
      const built = withDescription("<title>x</title>", `/${page.file}`);
      expect(built).toContain(`property="og:image" content="/app/${page.sharePicture}"`);
      expect(built).toContain(`content="Handcuff: ${page.label}."`);
      const file = readFileSync(resolve(SOURCE, "public", page.sharePicture ?? ""));
      // A PNG's header holds its width and height.
      expect([file.readUInt32BE(16), file.readUInt32BE(20)]).toEqual([1200, 630]);
      expect(file.length).toBeLessThan(300 * 1024);
    }
    const plain = withDescription("<title>x</title>", "/board/index.html");
    expect(plain).toContain('property="og:image" content="/app/share.png"');
  });

  it("no two pages share one", () => {
    const texts = Object.values(DESCRIPTIONS);
    expect(new Set(texts).size).toBe(texts.length);
  });

  it("gives every page of the site a link card, listed or not", () => {
    const folders = readdirSync(SOURCE, { withFileTypes: true })
      .filter(
        (entry) => entry.isDirectory() && existsSync(resolve(SOURCE, entry.name, "index.html")),
      )
      .map((entry) => `/${entry.name}/index.html`);
    for (const path of folders) expect(Object.keys(DESCRIPTIONS), path).toContain(path);
  });

  it("leaves a file that is not a page of the site as it is", () => {
    const html = "<head><title>Demo</title></head>";
    expect(withDescription(html, "/demo/index.html")).toBe(html);
  });
});

describe("the front page without scripts", () => {
  it("says every word the page itself says about the app", () => {
    const inside = plainFront(front).replace(/<\/?noscript>/g, "");
    const plain = new DOMParser().parseFromString(inside, "text/html").body;
    const page = render(
      <front.FrontPage account={null} phone={false} picture="x.jpg" onKey={() => undefined} />,
    );
    const words = (text: string | null | undefined): string => (text ?? "").replace(/\s+/g, " ");
    const said = words(plain.textContent);
    expect(plain.querySelector("h1")?.textContent).toBe(
      page.container.querySelector("h1")?.textContent,
    );
    for (const selector of [".otf-lede", ".otf-works", ".otf-limits", ".otf-covers li > span"]) {
      const shown = [...page.container.querySelectorAll(selector)];
      expect(shown.length, selector).toBeGreaterThan(0);
      for (const item of shown) expect(said).toContain(words(item.textContent));
    }
    // A number never stands without what it was measured on.
    expect(said).toContain("69% more championships. Won the title 14.3% of the time, vs 8.5%.");
    expect(said).toContain(front.RESULT.qualifier);
  });
});
