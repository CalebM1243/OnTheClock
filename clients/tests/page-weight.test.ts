/** The page-weight check (scripts/page-weight.mjs) and the guide's lazy pictures. */
import { randomBytes } from "node:crypto";
import { mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { gzipSync } from "node:zlib";

import { describe, expect, it } from "vitest";

import {
  laterImports,
  pageWeights,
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
      lazy: `/*${noise(5000)}*/`,
      main: `import"./shared.js";import"./dep.js";const l=()=>import("./lazy.js");/*${noise(1000)}*/`,
      html: `<script type="module" src="../assets/main.js"></script><link rel="modulepreload" href="../assets/shared.js">`,
    };
    writeFileSync(join(dist, "assets", "shared.js"), files.shared);
    writeFileSync(join(dist, "assets", "dep.js"), files.dep);
    writeFileSync(join(dist, "assets", "lazy.js"), files.lazy);
    writeFileSync(join(dist, "assets", "main.js"), files.main);
    writeFileSync(join(dist, "p", "index.html"), files.html);
    const size = (text: string): number => gzipSync(text).length;
    // The page, main.js, shared.js (imported and preloaded: counted once) and dep.js (reached
    // only by a static import); never lazy.js.
    // lazy.js is weighed by itself, under its own name.
    expect(pageWeights(dist)["p+later"]).toBe(size(files.lazy));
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
