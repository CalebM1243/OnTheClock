/** A league's settings line says what sets it apart and its real size (#1569). */
import { describe, expect, it } from "vitest";

import { setupFromKnown, type EspnKnown, mergeKnown } from "../src/site/espn-known";
import {
  cleanSetup,
  DEFAULT_SETUP,
  describeSetup,
  describeShort,
  type LeagueSetup,
} from "../src/site/league-setup";

const GUILLOTINE: LeagueSetup = {
  ...DEFAULT_SETUP,
  source: { kind: "sleeper", id: "118" },
  teams: 16,
  leagueTeams: 17,
  formatName: "guillotine",
};

describe("the settings line", () => {
  it("shows the league's own size and its kind", () => {
    expect(describeSetup(GUILLOTINE)).toBe("17 teams · guillotine · PPR · 1 QB · snake");
    // The kind stays before the scoring in the short line, and the lineup is dropped.
    expect(describeShort(GUILLOTINE)).toBe("17 teams · guillotine · PPR");
    expect(describeSetup({ ...GUILLOTINE, formatName: "" })).toBe("17 teams · PPR · 1 QB · snake");
  });

  it("goes by the pages' size once that was changed", () => {
    expect(describeSetup({ ...GUILLOTINE, teams: 12 })).toContain("12 teams");
  });

  it("forgets both for another league, and keeps them for the same one", () => {
    const same = cleanSetup({ source: GUILLOTINE.source, scoring: "half" }, GUILLOTINE);
    expect(same).toMatchObject({ leagueTeams: 17, formatName: "guillotine" });
    const other = cleanSetup({ source: { kind: "sleeper", id: "119" } }, GUILLOTINE);
    expect(other).not.toHaveProperty("leagueTeams");
    expect(other).not.toHaveProperty("formatName");
    expect(cleanSetup({ formatName: "<b>" }, DEFAULT_SETUP)).not.toHaveProperty("formatName");
  });

  it("names an ESPN guillotine league", () => {
    const kept = {
      drafted: true,
      guillotine: true,
      leagueId: "7",
      name: "Chop",
      readAt: "2026-12-01T00:00:00Z",
      season: 2026,
      seasonOver: false,
      pictures: {},
      leagueKind: null,
      slots: {},
      teams: 18,
    };
    const [known] = mergeKnown([kept], []);
    const patch = setupFromKnown(known as EspnKnown, DEFAULT_SETUP);
    expect(describeSetup(cleanSetup(patch))).toMatch(/^18 teams · guillotine · /);
  });
});
