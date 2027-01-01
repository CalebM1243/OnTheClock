/**
 * Pages as the build draws them, without their scripts. Drawn by Vite's own runner, so this
 * file has a process of its own (vitest.config.ts).
 */
import { describe, expect, it } from "vitest";

import { drawing, withDrawing } from "../scripts/drawn-page-plugin.mjs";
import { ANSWER, HEADING, NO_LIST } from "../src/handcuffs/HandcuffsPage";

const SHELL =
  '<html lang="en"><head><title>x</title></head><body><main id="app"></main></body></html>';

describe("the built guillotine calculator", () => {
  it("has the answer, the headings and both tables without any script", async () => {
    const html = withDrawing(SHELL, await drawing("/guillotine/index.html"));
    const page = new DOMParser().parseFromString(html, "text/html");
    expect(page.querySelector("h1")?.textContent).toBe("Guillotine survival calculator");
    expect(page.querySelector(".otgl-big")?.textContent).toBe("88% to survive");
    expect([...page.querySelectorAll("h2")].map((h) => h.textContent)).toEqual([
      "Chance to survive",
      "Were the chances right?",
      "How guillotine leagues work",
    ]);
    const [everyone, checked] = page.querySelectorAll(".otgl-table tbody");
    expect(everyone?.querySelectorAll("tr")).toHaveLength(5);
    expect(checked?.querySelectorAll("tr")).toHaveLength(5);
    expect(checked?.textContent).toContain("14.8%");
  });
});

describe("the built handcuffs page", () => {
  it("has the heading, the answer, both costs and a row to fill, without scripts", async () => {
    const drawn = await drawing("/handcuffs/index.html");
    const html = withDrawing(
      '<html><head></head><body><main id="app"></main></body></html>',
      drawn,
    );
    const page = new DOMParser().parseFromString(html, "text/html");
    expect(page.querySelector("h1")?.textContent).toBe(HEADING);
    const text = page.querySelector("main")?.textContent ?? "";
    for (const said of [ANSWER, "−13.2", "−4.6", "68%", NO_LIST]) expect(text).toContain(said);
    const { row } = drawn.data as { row: string };
    for (const mark of ["__NAME__", "__STARTER__", "__BACKUP__", "qqq.png", "QQQ"])
      expect(row).toContain(mark);
  });

  it("stands above the answer, and has no box without scripts", async () => {
    const drawn = await drawing("/handcuffs/index.html");
    expect(drawn.html).not.toContain('type="search"');
    expect(drawn.html.indexOf('class="oth-find"')).toBeGreaterThan(-1);
    expect(drawn.html.indexOf('class="oth-find"')).toBeLessThan(drawn.html.indexOf(ANSWER));
  });
});
