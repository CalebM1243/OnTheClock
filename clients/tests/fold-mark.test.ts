/** Every part of a page that opens when tapped shares one mark (#1064). The mark is a
 * ::before in the shared site CSS, so a page that styles its own `summary` keeps it as long
 * as it does not take the mark away or paint a second one. This fails when it does. */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { SITE_CSS } from "../src/site/base";

const SRC = join(__dirname, "..", "src");

function styleFiles(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return styleFiles(path);
    return /styles?\.ts$/.test(name) ? [path] : [];
  });
}

/** Style files outside the dashboard pages' frame (the overlay in the draft room draws its own). */
const OWN_LOOK = new Set([join("ui", "styles.ts"), join("site", "base.ts")]);

describe("the shared fold mark", () => {
  it("is in the site CSS, turns when open, and hides the browser's own marker", () => {
    expect(SITE_CSS).toContain(".ots-frame summary::before");
    expect(SITE_CSS).toContain("details[open] > summary::before");
    expect(SITE_CSS).toContain("::-webkit-details-marker { display: none; }");
  });

  it("is not removed or doubled by a page's own summary rule", () => {
    const bad: string[] = [];
    for (const file of styleFiles(SRC)) {
      const rel = file.slice(SRC.length + 1);
      if (OWN_LOOK.has(rel)) continue;
      const rules = readFileSync(file, "utf8").match(/[^{}]*summary[^{}]*\{[^}]*\}/g) ?? [];
      for (const rule of rules) {
        if (/::before|::after|list-style|details-marker|::marker/.test(rule))
          bad.push(`${rel}: ${rule.trim()}`);
      }
    }
    expect(bad).toEqual([]);
  });
});
