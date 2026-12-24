// @vitest-environment node
import { readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

const page = readFileSync(new URL("../src/dashboard/privacy/index.html", import.meta.url), "utf8");
const text = page.replace(/\s+/g, " ");

describe("the privacy notice", () => {
  it("says player pictures come from ESPN's and Sleeper's image servers, which see the IP", () => {
    expect(text).toContain("Player pictures and team logos on the site's pages");
    expect(text).toContain("a.espncdn.com");
    expect(text).toContain("sleepercdn.com");
    expect(text).toContain("Player pictures and team logos, on every page that lists players");
    expect(text).toMatch(/see your IP address and which players' pictures are shown/);
  });
});
