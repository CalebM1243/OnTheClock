/** The page-weight check (scripts/page-weight.mjs) and the guide's lazy pictures. */
import { randomBytes } from "node:crypto";
import { mkdirSync, mkdtempSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { gzipSync } from "node:zlib";

import { describe, expect, it } from "vitest";

import {
  FREE,
  drift,
  fold,
  judge,
  laterImports,
  limits,
  pageWeights,
  raiseFor,
  referencedFiles,
  staticImports,
  // @ts-expect-error plain .mjs script with no type file
} from "../scripts/page-weight.mjs";

describe("referencedFiles", () => {
  it("lists scripts, preloads and style sheets, not icons or other sites", () => {
    const html = `<link rel="icon" href="data:image/svg+xml,x"><link rel="manifest" href="../m.json">
      <script type="module" crossorigin src="./assets/a.js"></script>
      <link rel="modulepreload" crossorigin href="./assets/b.js">
      <link rel="stylesheet" href="./assets/c.css"><script src="https://x.test/y.js"></script>`;
    expect(referencedFiles(html)).toEqual(["./assets/a.js", "./assets/b.js", "./assets/c.css"]);
  });
});

describe("staticImports", () => {
  it("follows static imports but not dynamic ones", () => {
    const js = `import{a as b}from"./x.js";import"./y.js";\nconst z=()=>import("./lazy.js");`;
    expect(staticImports(js).sort()).toEqual(["./x.js", "./y.js"]);
  });
});

describe("laterImports", () => {
  it("finds code fetched on demand, in any quote style, and not static imports", () => {
    const js = 'import"./a.js";x=()=>import("./b.js");y=import(`./c.js`);z=import(\'./d.js\')';
    expect(laterImports(js).sort()).toEqual(["./b.js", "./c.js", "./d.js"]);
  });
});

describe("pageWeights", () => {
  it("weighs each piece a page fetches later on its own, the page's code included once", () => {
    const dist = mkdtempSync(join(tmpdir(), "weight-"));
    mkdirSync(join(dist, "assets"));
    const noise = (n: number): string => randomBytes(n).toString("hex");
    const files = {
      shared: `/*${noise(3000)}*/`,
      front: `import"./shared.js";/*${noise(1000)}*/`,
      app: `import"./shared.js";/*${noise(4000)}*/`,
      main: `import"./shared.js";import("./front-AbCd1234.js");import("./app-WxYz5678.js");/*${noise(500)}*/`,
      html: `<script type="module" src="./assets/main.js"></script>`,
    };
    writeFileSync(join(dist, "assets", "shared.js"), files.shared);
    writeFileSync(join(dist, "assets", "front-AbCd1234.js"), files.front);
    writeFileSync(join(dist, "assets", "app-WxYz5678.js"), files.app);
    writeFileSync(join(dist, "assets", "main.js"), files.main);
    writeFileSync(join(dist, "index.html"), files.html);
    const size = (text: string): number => gzipSync(text).length;
    const entry = size(files.html) + size(files.main) + size(files.shared);
    const weights = pageWeights(dist);
    expect(weights["."]).toBe(entry);
    // A visit that needs the front page downloads the entry and the front page, never the app.
    expect(weights[". +front"]).toBe(entry + size(files.front));
    expect(weights[". +app"]).toBe(entry + size(files.app));
  });

  it("counts each file once, with what the script imports, and leaves lazy code out", () => {
    const dist = mkdtempSync(join(tmpdir(), "weight-"));
    mkdirSync(join(dist, "assets"));
    mkdirSync(join(dist, "p"));
    // Random bytes do not shrink when gzipped, so every file has a different, known size.
    const noise = (n: number): string => randomBytes(n).toString("hex");
    const files = {
      dep: `/*${noise(2000)}*/`,
      shared: `/*${noise(3000)}*/`,
      deeper: `/*${noise(1500)}*/`,
      lazy: `const d=()=>import("./deeper.js");/*${noise(5000)}*/`,
      main: `import"./shared.js";import"./dep.js";const l=()=>import("./lazy.js");/*${noise(1000)}*/`,
      html: `<script type="module" src="../assets/main.js"></script><link rel="modulepreload" href="../assets/shared.js">`,
    };
    writeFileSync(join(dist, "assets", "shared.js"), files.shared);
    writeFileSync(join(dist, "assets", "dep.js"), files.dep);
    writeFileSync(join(dist, "assets", "lazy.js"), files.lazy);
    writeFileSync(join(dist, "assets", "deeper.js"), files.deeper);
    writeFileSync(join(dist, "assets", "main.js"), files.main);
    writeFileSync(join(dist, "p", "index.html"), files.html);
    const size = (text: string): number => gzipSync(text).length;
    // The page, main.js, shared.js (imported and preloaded: counted once) and dep.js (reached
    // only by a static import); never lazy.js.
    // lazy.js is weighed by itself, under its own name, with what it loads later in turn.
    expect(pageWeights(dist)["p+later"]).toBe(size(files.lazy) + size(files.deeper));
    expect(pageWeights(dist).p).toBe(
      size(files.html) + size(files.main) + size(files.shared) + size(files.dep),
    );
  });
});

describe("the user guide's pictures", () => {
  it("wait until scrolled to, so the page is not held up by about 950 kB of screenshots", () => {
    const html = readFileSync(resolve("src/dashboard/guide/index.html"), "utf8");
    const images = html.match(/<img\b[^>]*>/g) ?? [];
    expect(images.length).toBeGreaterThan(0);
    for (const image of images) {
      expect(image).toContain('loading="lazy"');
      expect(image).toContain('decoding="async"');
    }
  });
});

describe("limits and their raises", () => {
  function folder(raises: Record<string, object>): string {
    const dir = mkdtempSync(join(tmpdir(), "weights-"));
    writeFileSync(join(dir, "page-weight.json"), JSON.stringify({ a: 1000, b: 500 }));
    mkdirSync(join(dir, "page-weight-raises"));
    for (const [name, raise] of Object.entries(raises))
      writeFileSync(join(dir, "page-weight-raises", name), JSON.stringify(raise));
    return dir;
  }

  it("is the json's number alone when nothing is raised", () => {
    expect(limits(folder({}))).toEqual({ a: 1000, b: 500 });
  });

  it("adds every raise, of an old page or a new one, and can leave one file out", () => {
    const dir = folder({ "one.json": { a: 70 }, "two.json": { a: 30, c: 200 } });
    expect(limits(dir)).toEqual({ a: 1100, b: 500, c: 200 });
    expect(limits(dir, "two.json")).toEqual({ a: 1070, b: 500 });
  });

  it("refuses a raise that is not a whole number above 0", () => {
    for (const a of ["70", 1.5, 0, -100])
      expect(() => limits(folder({ "bad.json": { a } }))).toThrow(/bad\.json/);
  });

  it("raises only a page that is over, by all the change added to it", () => {
    // 40 bytes of slack before, 101 added: 61 over, raised by 101 (to the next 10).
    expect(raiseFor({ a: 1061, b: 450 }, { a: 960, b: 400 }, { a: 1000, b: 500 })).toEqual({
      a: 110,
    });
    // A new page has no limit and no size before.
    expect(raiseFor({ c: 95 }, {}, {})).toEqual({ c: 100 });
    // Far past the limit before this change: at least back within the 3% of drift.
    expect(raiseFor({ a: 1100 }, { a: 1095 }, { a: 1000 })).toEqual({ a: 70 });
  });

  it("keeps two changes, each raised on its own, within the limit together", () => {
    const before = { a: 960 };
    const first = raiseFor({ a: 1061 }, before, { a: 1000 }).a as number;
    const second = raiseFor({ a: 1020 }, before, { a: 1000 }).a as number;
    expect(960 + 101 + 60).toBeLessThanOrEqual(1000 + first + second);
  });

  it("folds the raises into the json without changing a limit", () => {
    const dir = folder({ "one.json": { a: 70 } });
    fold(dir);
    expect(JSON.parse(readFileSync(join(dir, "page-weight.json"), "utf8"))).toEqual({
      a: 1070,
      b: 500,
    });
    expect(readdirSync(join(dir, "page-weight-raises"))).toEqual([]);
    expect(limits(dir)).toEqual({ a: 1070, b: 500 });
  });

  it("can read the repository's own limits", () => {
    expect(limits(resolve("scripts")).league).toBeGreaterThan(0);
  });
});

describe("pages filled by several changes together", () => {
  const free = FREE as number;
  const room = (of: number): number => (drift as (limit: number) => number)(of);
  const limit = 100_000;

  it("lets a little over through when this change added little", () => {
    expect(judge(limit, limit, 0, false)).toBe("ok");
    expect(judge(limit + 400, limit, limit + 400 - free, false)).toBe("drift");
    expect(judge(limit + room(limit), limit, limit + room(limit), false)).toBe("drift");
  });

  it("fails a change that adds more itself, and any change once the room is used up", () => {
    expect(judge(limit + 400, limit, limit + 399 - free, false)).toBe("OVER");
    expect(judge(limit + room(limit) + 1, limit, limit + room(limit), false)).toBe("OVER");
    // Nothing to compare with (no base, a new page): the limit holds.
    expect(judge(limit + 1, limit, undefined, false)).toBe("OVER");
    expect(judge(10, undefined, 10, false)).toBe("NO BUDGET");
  });

  it("keeps main green up to the same line, whatever its last merge added", () => {
    expect(judge(limit + room(limit), limit, undefined, true)).toBe("drift");
    expect(judge(limit + room(limit) + 1, limit, undefined, true)).toBe("OVER");
  });

  it("gives every page 3% and no more, however small", () => {
    expect(room(limit)).toBe(3000);
    expect(room(7_000)).toBe(210);
  });

  it("never lets a later raise take in what others had drifted", () => {
    const raise = (now: number, before: number): number | undefined =>
      (raiseFor as (...of: object[]) => { a?: number })({ a: now }, { a: before }, { a: limit }).a;
    // Drifted 2,000 over; a change adding 1,500 raises by its own 1,500 and leaves the 2,000.
    expect(raise(limit + 3500, limit + 2000)).toBe(1500);
    expect(judge(limit + 3500, limit + 1500, limit + 2000, false, 1500)).toBe("drift");
    expect(judge(limit + 3500, limit, limit + 2000, false)).toBe("OVER");
    // Added nothing, within the 3%: nothing to raise.
    expect(raise(limit + 2000, limit + 2000)).toBeUndefined();
  });
});

describe("the check ends by itself (#2480)", () => {
  it("never calls process.exit, which can hang on Node 24", () => {
    const source = readFileSync(resolve("scripts/page-weight.mjs"), "utf8");
    expect(source).not.toMatch(/process\.exit\(\)?[^)]*\);/);
    expect(source).toContain("process.exitCode =");
  });

  it("runs without V8's background compilers", () => {
    const { scripts } = JSON.parse(readFileSync(resolve("package.json"), "utf8")) as {
      scripts: Record<string, string>;
    };
    for (const name of ["check:weight", "weight:raise"]) {
      expect(scripts[name], name).toContain("--no-maglev --no-concurrent-sparkplug");
    }
  });
});
