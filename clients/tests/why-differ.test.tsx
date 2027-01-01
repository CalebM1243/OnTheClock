/** Each page whose number another page's can differ from says so once, and search finds the
 * guide's answer (issue #2578). */
import { readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

import { find } from "../src/site/jump-list";
import {
  WHY_DIFFER,
  WHY_RANKINGS,
  WHY_STREAMERS,
  WHY_WAIVERS,
  WHY_WEEKS_AHEAD,
} from "../src/site/why-differ";

const PAGES = [
  ["src/league/WeeksAhead.tsx", "WHY_WEEKS_AHEAD"],
  ["src/streamers/StreamersApp.tsx", "WHY_STREAMERS"],
  ["src/rankings/RankingsApp.tsx", "WHY_RANKINGS"],
  ["src/league/Waivers.tsx", "WHY_WAIVERS"],
] as const;

describe("why two pages can show different points", () => {
  it.each(PAGES)("is said once in %s", (file, name) => {
    const code = readFileSync(file, "utf8").replace(/^import .*$/gm, "");
    expect(code.split(name)).toHaveLength(2);
  });

  it("names the other page in one short sentence", () => {
    expect(WHY_WEEKS_AHEAD).toContain("Defenses and kickers");
    expect(WHY_STREAMERS).toContain("Weeks ahead");
    expect(WHY_RANKINGS).toContain("Lineup");
    expect(WHY_WAIVERS).toContain("Lineup");
  });

  it.each(["different points", "numbers don't match", "which is right"])(
    "is found by searching %s",
    (typed) => {
      expect(find(typed).map((place) => place.href)).toContain(WHY_DIFFER.href);
    },
  );

  it("has the guide's answer where search leads", () => {
    const guide = readFileSync("src/dashboard/guide/index.html", "utf8");
    expect(guide).toContain(`id="${WHY_DIFFER.href.split("#")[1]}"`);
    expect(guide).toContain(WHY_DIFFER.label);
  });
});
