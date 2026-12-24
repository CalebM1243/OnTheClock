// @vitest-environment node
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

const src = join(__dirname, "..", "src");
const pages = readdirSync(src, { recursive: true, encoding: "utf8" })
  .filter((name) => name.endsWith(".html"))
  .map((name) => readFileSync(join(src, name), "utf8"));

describe("the tab icon", () => {
  it("has no bare # in a data address, which would cut the picture off there", () => {
    const icons = pages.flatMap((page) => page.match(/href="data:[^"]*"/g) ?? []);
    expect(icons.length).toBeGreaterThan(5);
    for (const icon of icons) expect(icon).not.toContain("#");
  });
});
