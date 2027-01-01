/** The first screen the build draws into every page's HTML (site/first-screen.tsx,
 * scripts/first-screen-plugin.mjs, scripts/early-start-plugin.mjs). */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, resolve } from "node:path";
import { render } from "preact";
import { act } from "preact/test-utils";
import { beforeAll, describe, expect, it, vi } from "vitest";

import {
  files,
  nextPages,
  pageParts,
  partsNotBuilt,
  withEarlyStart,
  withFilesForKnown,
  withParts,
} from "../scripts/early-start-plugin.mjs";
import {
  couldMatch,
  drawFirstScreens,
  FIRST_CSS,
  TITLE_CSS,
  rules,
  usedCss,
  withFirstScreen,
  withoutUnusedVars,
  type Drawn,
} from "../scripts/first-screen-plugin.mjs";
import { TITLE_LETTERS } from "../scripts/fonts-plugin.mjs";
import { BOOT_APP, BOOT_CSS } from "../scripts/boot-guard-plugin.mjs";
import { MORE_ID } from "../src/league/MoreList";
import { afterIds } from "../src/league/after-tabs";
import { AFTER_TAB_LABELS, MAIN_TAB_LABELS } from "../src/league/tab-labels";
import { MAIN_TABS } from "../src/league/tabs";
import { Skeleton } from "../src/site/Skeleton";

/** Pages without a shape of their own: the script-free ones, the ones the build draws whole
 * (scripts/drawn-page-plugin.mjs), and the try-a-draft page, which has its own small header,
 * Sunday on the TV, and defenses and kickers ahead. */
const WITHOUT = [
  "guide",
  "privacy",
  "terms",
  "strategies",
  "handcuffs",
  "guillotine",
  "team-names",
  "try",
  "sunday",
  "host",
  "grade",
];

describe("the first screens", () => {
  let drawn: Record<string, Drawn> = {};
  beforeAll(async () => {
    drawn = await drawFirstScreens();
  }, 30_000);

  it("are there for every page with an app, and only for pages there are", () => {
    const root = resolve("src/dashboard");
    const pages = readdirSync(root).filter(
      (name) =>
        statSync(join(root, name)).isDirectory() &&
        readdirSync(join(root, name)).includes("index.html"),
    );
    const mine = pages
      .filter((name) => !WITHOUT.includes(name))
      .map((name) => `/${name}/index.html`);
    const other = Object.keys(drawn).filter((path) => path !== "/index.html");
    // A page kept from strangers (the owner's own) may go without.
    expect(other.filter((path) => !mine.includes(path))).toEqual([]);
    expect(mine.filter((path) => !other.includes(path)).filter((p) => !/admin/.test(p))).toEqual(
      [],
    );
  });

  it("say what the page says, with nothing waiting on a script", () => {
    for (const [path, { html }] of Object.entries(drawn)) {
      expect(html, path).toContain("Handcuff");
      expect(html, path).not.toMatch(/undefined|\[object| on[a-z]+=/);
      expect(html, path).not.toContain("<script");
      // Without its code a form would put the access key in the address.
      expect(html, path).not.toMatch(/<form|type="submit"/);
    }
  });

  it("the League page's tabs are named as the real ones", () => {
    expect(MAIN_TAB_LABELS).toEqual([
      ...MAIN_TABS.map((tab) => [tab.id, tab.label]),
      [MORE_ID, "More"],
    ]);
    // Each has the rule that shows its title.
    for (const [id] of MAIN_TAB_LABELS)
      expect(TITLE_CSS).toContain(`:root[data-tab=${id}] .otc-first-title[data-for=${id}]`);
  });

  it("a finished league's tabs are drawn too, shown only by the row this device kept", () => {
    const ids = AFTER_TAB_LABELS.map(([id]) => id);
    const every = new Set(ids);
    expect(new Set([...afterIds(every, false), ...afterIds(every, true)])).toEqual(every);
    const html = drawn["/league/index.html"]?.html ?? "";
    for (const id of ["over", ...ids]) expect(html).toContain(`data-after="${id}"`);
    for (const id of ids)
      expect(TITLE_CSS).toContain(`:root:not([data-row~=${id}]) .otl-tabs [data-after=${id}]`);
    expect(TITLE_CSS).toContain(":root:not([data-row]) .otl-tabs [data-after]");
  });

  it("go into the holder that the running app replaces, with only the styles they use", () => {
    const page = `<html><head></head><body><main id="app">${BOOT_APP}</main></body></html>`;
    const out = withFirstScreen(page, {
      html: '<h1 class="a">Title</h1><img src="x.jpg">',
      css: ".a{color:var(--ot-text)}.b{color:red}:root{--ot-text:#111;--ot-unused:#222}",
    });
    expect(out).toContain('<h1 class="a">Title</h1>');
    expect(out).toContain('<img loading="lazy" src="x.jpg">');
    expect(out).toContain(".a{color:var(--ot-text)}");
    expect(out).toContain("--ot-text:#111");
    expect(out).not.toContain("--ot-unused");
    expect(out).not.toContain(".b{");
    const count = (what: RegExp): number => out.match(what)?.length ?? 0;
    expect(count(/<otc-boot/g)).toBe(1);
    expect(count(/<div/g)).toBe(count(/<\/div>/g));
    expect(withFirstScreen("<p>other</p>", { html: "x", css: "" })).toBe("<p>other</p>");
  });
});

describe("the title's small cut of the headline font", () => {
  it("has every letter of the drawn titles in the small cut they wait for", async () => {
    const titles = Object.values(await drawFirstScreens()).flatMap(({ html }) =>
      [...html.matchAll(/<h1[^>]*>(.*?)<\/h1>/g)].map((found) => found[1] ?? ""),
    );
    expect(titles.length).toBeGreaterThan(10);
    titles.push("Handcuff");
    const missing = Array.from(titles.join("")).filter((letter) => !TITLE_LETTERS.includes(letter));
    expect(missing).toEqual([]);
    expect(
      statSync(resolve("src/dashboard/public/fonts/barlow-condensed-title-v5.woff2")).size,
    ).toBeLessThan(4000);
  });
});

describe("the styles they need", () => {
  it("are picked by the classes and tags on the page", () => {
    const has = (selector: string): boolean =>
      couldMatch(selector, new Set(["card", "title"]), new Set(["main", "p", "h2"]));
    expect(has(".card .title")).toBe(true);
    expect(has(".card > p:hover")).toBe(true);
    expect(has(".card table")).toBe(false);
    expect(has(".missing p")).toBe(false);
    expect(has(".card:not(.missing)")).toBe(true);
    expect(has(":is(.missing, .card) p")).toBe(true);
    expect(has(":is(.missing, .gone) p")).toBe(false);
  });

  it("keep the media rules and only the animations that are used", () => {
    const css =
      "/* x */ @media (min-width: 9px) { .card { top: 0 } .gone { top: 1px } }" +
      "@media print { .card { display: none } }" +
      "@keyframes pulse { from { opacity: 0 } } @keyframes spin { to { top: 0 } }" +
      ".card { animation: pulse 1s }";
    const kept = usedCss(css, '<p class="card">');
    expect(kept).toBe(
      "@media (min-width:9px){.card{top:0}}@keyframes pulse{from{opacity:0}}.card{animation:pulse 1s}",
    );
    expect(rules(".a{b:c}.d{e:f}")).toHaveLength(2);
  });

  it("drop a named color nothing reads, and one only it read", () => {
    const css = ":root{--a:var(--b);--b:1px;--c:2px}.x{top:var(--c)}";
    expect(withoutUnusedVars(css)).toBe(":root{--c:2px}.x{top:var(--c)}");
  });
});

describe("the early script's place", () => {
  const chunk = (name: string, imports: string[] = [], dynamicImports: string[] = []) => ({
    type: "chunk",
    name,
    fileName: `assets/${name}-1.js`,
    imports,
    dynamicImports,
  });
  const bundle = Object.fromEntries(
    [
      chunk("early", ["assets/a-1.js"]),
      chunk("a", ["assets/b-1.js"]),
      chunk("b"),
      chunk("league", ["assets/a-1.js"], ["assets/more-1.js", "assets/sheets-1.js"]),
      chunk("main", [], ["assets/boot-1.js", "assets/open-1.js"]),
      chunk("more"),
      chunk("sheets"),
      chunk("boot"),
      chunk("open"),
    ].map((one) => [one.fileName, one]),
  );

  it("is before the page's own scripts, with what it loads, nothing named twice", () => {
    const html =
      '<head><script>theme</script><script type="module" crossorigin src="../assets/league-1.js"></script>\n' +
      '<link rel="modulepreload" crossorigin href="../assets/a-1.js">\n' +
      '<link rel="modulepreload" crossorigin href="../assets/z-1.js"></head>';
    const out = withEarlyStart(html, "/league/index.html", files(bundle, "early"));
    expect(out.indexOf("early-1.js")).toBeLessThan(out.indexOf("league-1.js"));
    expect(out).toContain('<script type="module" async crossorigin src="../assets/early-1.js">');
    expect(out.match(/a-1\.js/g)).toHaveLength(1);
    expect(out).toContain("z-1.js");
    expect(withEarlyStart(html, "/index.html", files(bundle, "early"))).toContain(
      'src="./assets/early-1.js"',
    );
  });

  it("names the draft page's files on the front door's first script only", () => {
    const html = "<head><script>theme</script></head>";
    expect(withFilesForKnown(html, "/index.html", ["assets/x.js", "assets/y.js"])).toContain(
      '<script data-files="assets/x.js assets/y.js">theme</script>',
    );
    expect(withFilesForKnown(html, "/league/index.html", ["assets/x.js"])).toBe(html);
  });

  it("stays off a page without scripts", () => {
    expect(withEarlyStart("<head></head>", "/terms/index.html", ["a.js"])).toBe("<head></head>");
  });

  it("the next pages' files leave out what is drawn on request or for strangers", () => {
    expect(nextPages(bundle)).toEqual({
      league: ["assets/league-1.js", "assets/a-1.js", "assets/more-1.js", "assets/b-1.js"],
      main: ["assets/main-1.js", "assets/boot-1.js"],
      // The bar's other three pages: nothing of them is in this small build.
      board: [],
      today: [],
      account: [],
    });
  });
});

describe("the parts a page may open on", () => {
  const chunk = (fileName: string, name: string, imports: string[] = []) => ({
    type: "chunk",
    fileName,
    name,
    imports,
  });
  const bundle = Object.fromEntries(
    [
      chunk("assets/league-1.js", "league", ["assets/shared-1.js"]),
      chunk("assets/shared-1.js", "shared"),
      chunk("assets/Lineup-1.js", "Lineup", ["assets/shared-1.js", "assets/pics-1.js"]),
      chunk("assets/pics-1.js", "pics"),
    ].map((one) => [one.fileName, one]),
  );

  it("are named with only what the page doesn't load already", () => {
    expect(pageParts(bundle, "/league/index.html").Lineup).toEqual([
      "assets/Lineup-1.js",
      "assets/pics-1.js",
    ]);
    expect(pageParts(bundle, "/board/index.html")).toEqual({});
  });

  it("stop the build when a renamed file left one with no script", () => {
    expect(partsNotBuilt(bundle, "/league/index.html")).toContain("Odds");
    expect(partsNotBuilt(bundle, "/league/index.html")).not.toContain("Lineup");
    expect(partsNotBuilt(bundle, "/board/index.html")).toEqual([]);
  });

  it("stand on the early script's tag", () => {
    const page = '<script type="module" async crossorigin src="../assets/early-1.js"></script>';
    const named = withParts(page, "/league/index.html", { Lineup: ["assets/Lineup-1.js"] });
    expect(named).toContain(
      `data-from="../assets/" data-names="Lineup-1" data-parts='{"Lineup":[0]}'`,
    );
    expect(withParts(page, "/board/index.html", {})).toBe(page);
  });
});

describe("the shapes' 200 ms wait", () => {
  const wait = (): string => document.documentElement.style.getPropertyValue("--skel-wait");

  it("comes back a second after the first ones are gone, not between two waits", () => {
    vi.useFakeTimers();
    const host = document.createElement("div");
    try {
      // Shown at once by the first screen's own rule, 200 ms by the site's.
      expect(readFileSync("src/site/pieces.ts", "utf8")).toContain("var(--skel-wait, 200ms)");
      void act(() => {
        render(<Skeleton key="league" />, host);
      });
      void act(() => {
        render(<Skeleton key="week" />, host);
      });
      vi.advanceTimersByTime(5000);
      expect(wait()).toBe("");
      void act(() => {
        render(null, host);
      });
      vi.advanceTimersByTime(999);
      expect(wait()).toBe("");
      vi.advanceTimersByTime(1);
      expect(wait()).toBe("200ms");
    } finally {
      vi.useRealTimers();
      document.documentElement.style.removeProperty("--skel-wait");
    }
  });
});

it("the first screen's logo and links have the page's own colours", () => {
  // The logo's cream half would vanish on a light page, and only Reload is an amber button.
  expect(FIRST_CSS).toContain(":root[data-theme=light] .otc-boot{--ot-mark-starter:#d98a00");
  expect(BOOT_CSS).toContain(".otc-boot-slow a{");
  expect(BOOT_CSS).not.toContain(".otc-boot a{");
});
