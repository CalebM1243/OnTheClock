import { describe, expect, it } from "vitest";

import {
  clockText,
  criterionName,
  safeLink,
  managerName,
  ordinal,
  percent,
  pickLabel,
  points,
  signed,
  slotName,
} from "../src/core/format";

describe("format", () => {
  it("labels picks the way draft rooms do", () => {
    expect(pickLabel(1, 12)).toBe("1.01");
    expect(pickLabel(12, 12)).toBe("1.12");
    expect(pickLabel(13, 12)).toBe("2.01");
    expect(pickLabel(31, 12)).toBe("3.07");
    expect(pickLabel(180, 12)).toBe("15.12");
    expect(pickLabel(3, 2)).toBe("2.01");
    for (const bad of [0, -1, 1.5, Number.NaN]) expect(pickLabel(bad, 12)).toBe("");
    expect(pickLabel(5, 0)).toBe("");
  });

  it("never shows a near-certainty as a certainty", () => {
    expect(percent(0)).toBe("0%");
    expect(percent(1)).toBe("100%");
    expect(percent(0.004)).toBe("<1%");
    expect(percent(0.996)).toBe(">99%");
    expect(percent(0.125)).toBe("13%");
    expect(percent(-3)).toBe("0%");
    expect(percent(7)).toBe("100%");
    expect(percent(Number.NaN)).toBe("");
  });

  it("writes points briefly", () => {
    expect(points(4.25)).toBe("4.3");
    expect(points(4)).toBe("4");
    expect(points(9.96)).toBe("10");
    expect(points(38.4)).toBe("38");
    expect(points(-7.5)).toBe("7.5");
    expect(points(Number.POSITIVE_INFINITY)).toBe("");
    expect(signed(12)).toBe("+12");
    expect(signed(-3.5)).toBe("-3.5");
    expect(signed(0)).toBe("0");
  });

  it("counts in words", () => {
    expect([1, 2, 3, 4, 11, 12, 13, 21, 22, 23, 101, 111].map(ordinal)).toEqual([
      "1st",
      "2nd",
      "3rd",
      "4th",
      "11th",
      "12th",
      "13th",
      "21st",
      "22nd",
      "23rd",
      "101st",
      "111th",
    ]);
  });

  it("writes a clock", () => {
    expect(clockText(52)).toBe("0:52");
    expect(clockText(125.9)).toBe("2:05");
    expect(clockText(-4)).toBe("0:00");
    // Slow drafts: from an hour up, hours and minutes; from a day, days and hours (#1216).
    expect(clockText(3599)).toBe("59:59");
    expect(clockText(3600)).toBe("1 h 0 min");
    expect(clockText(28799)).toBe("7 h 59 min");
    expect(clockText(86400)).toBe("1 d 0 h");
    expect(clockText(97200)).toBe("1 d 3 h");
  });

  it("names slots and teams", () => {
    expect(slotName("SUPER_FLEX")).toBe("SUPERFLEX");
    expect(slotName("RB")).toBe("RB");
    const manager = {
      platformId: "m1",
      userId: null,
      hasAccount: null,
      displayName: "pat",
      teamName: "  ",
      draftSlot: 4,
      division: null,
    };
    expect(managerName(manager, 4)).toBe("pat");
    expect(managerName({ ...manager, teamName: "The Team" }, 4)).toBe("The Team");
    expect(managerName({ ...manager, displayName: null }, null)).toBe("Team 4");
    expect(managerName(undefined, 9)).toBe("Team 9");
    expect(managerName(undefined, null)).toBe("A team");
    expect(managerName({ ...manager, teamName: "x".repeat(200) }, 1)).toHaveLength(40);
  });
});

describe("research wording", () => {
  it("names the criteria it knows, and any other in plain words", () => {
    expect(criterionName("injury_risk")).toBe("Injury risk");
    expect(criterionName("upside_contingency")).toBe("Upside");
    expect(criterionName("weather_luck")).toBe("Weather luck");
    expect(criterionName("___")).toBe("Research");
    expect(criterionName("x".repeat(90))).toHaveLength(40);
  });

  it("links only plain web addresses, and says where they go", () => {
    expect(safeLink("https://www.example.com/a?b=1")).toEqual({
      href: "https://www.example.com/a?b=1",
      host: "example.com",
    });
    expect(safeLink("http://news.example.org")).toEqual({
      href: "http://news.example.org/",
      host: "news.example.org",
    });
    for (const bad of [
      "javascript:alert(1)",
      "JavaScript:alert(1)",
      "data:text/html,<script>alert(1)</script>",
      "vbscript:x",
      "ftp://example.com/",
      "https://user:secret@example.com/",
      "not a link",
      "",
      `https://example.com/${"x".repeat(600)}`,
    ]) {
      expect(safeLink(bad)).toBeNull();
    }
  });
});
