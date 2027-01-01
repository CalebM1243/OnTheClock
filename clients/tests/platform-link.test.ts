import { describe, expect, it } from "vitest";

import { platformLink, siteName } from "../src/league/platform-link";

describe("the link to where a change is made", () => {
  it("is the team page on each site, built from the league id alone", () => {
    expect(platformLink("espn", "1249989")).toBe(
      "https://fantasy.espn.com/football/team?leagueId=1249989",
    );
    expect(platformLink("sleeper", "1180208371531350016")).toBe(
      "https://sleeper.com/leagues/1180208371531350016/team",
    );
  });

  it.each([
    ["espn", ""],
    ["espn", "12a"],
    ["espn", "1/../x"],
    ["espn", "123456789012345678901"],
    ["espn", "https://x.test/?leagueId=1"],
    ["sleeper", ""],
    ["sleeper", "12345"],
    ["sleeper", "abc123456"],
    ["sleeper", "123456/../x"],
    ["sleeper", "https://sleeper.com/leagues/123456789/team"],
  ] as const)("gives no link for a %s id of %j", (platform, id) => {
    expect(platformLink(platform, id)).toBeNull();
  });

  it("accepts the longest ESPN id and no more", () => {
    expect(platformLink("espn", "1".repeat(20))).not.toBeNull();
    expect(platformLink("espn", "1".repeat(21))).toBeNull();
    expect(platformLink("espn", "1")).not.toBeNull();
  });

  it("never puts a username or anything but the id in an address", () => {
    for (const platform of ["espn", "sleeper"] as const) {
      const link = platformLink(platform, "1234567");
      expect(link).toMatch(/^https:\/\/(fantasy\.espn\.com|sleeper\.com)\//);
      expect(link?.replace("1234567", "")).not.toMatch(/\d/);
    }
  });

  it("names the site", () => {
    expect(siteName("espn")).toBe("ESPN");
    expect(siteName("sleeper")).toBe("Sleeper");
  });
});
