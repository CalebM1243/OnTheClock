/** The colored disc every fantasy team wears (issue #1237). */
import { cleanup, render } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { TEAM_FILLS, TeamDisc, teamFill, teamLetters } from "../src/site/TeamDisc";

afterEach(cleanup);

/** WCAG relative luminance. */
function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((at) => {
    const c = parseInt(hex.slice(at, at + 2), 16) / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  }) as [number, number, number];
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/** The disc is lit from its top corner: 8% white mixed into the fill. */
function lit(hex: string): string {
  const part = (at: number): string =>
    Math.round(parseInt(hex.slice(at, at + 2), 16) * 0.92 + 255 * 0.08)
      .toString(16)
      .padStart(2, "0");
  return `#${part(1)}${part(3)}${part(5)}`;
}

describe("a team's disc", () => {
  it("has 14 different colors, each dark enough for its white letters at the lit edge", () => {
    expect(new Set(TEAM_FILLS).size).toBe(14);
    for (const fill of TEAM_FILLS) {
      expect(1.05 / (luminance(fill) + 0.05), fill).toBeGreaterThanOrEqual(4.5);
      // Letters sit in the middle, but even the lightest edge stays above large-text contrast.
      expect(1.05 / (luminance(lit(fill)) + 0.05), fill).toBeGreaterThanOrEqual(4);
    }
  });

  it("gives a team the same color everywhere, and any number a color", () => {
    expect(teamFill(1)).toBe(TEAM_FILLS[0]);
    expect(teamFill(14)).toBe(TEAM_FILLS[13]);
    expect(teamFill(15)).toBe(TEAM_FILLS[0]);
    for (const odd of [0, -3, 2.5, 100]) expect(TEAM_FILLS).toContain(teamFill(odd));
    expect(TEAM_FILLS).toContain(teamFill(Number.NaN));
  });

  it("makes letters from any name", () => {
    expect(teamLetters("Sunday Scaries")).toBe("SS");
    expect(teamLetters("The Blitzkrieg")).toBe("B");
    expect(teamLetters("team 12")).toBe("12");
    expect(teamLetters("Team 1")).toBe("1");
    expect(teamLetters("Team 10")).toBe("10");
    expect(teamLetters("Team 10 Losers")).toBe("TL");
    expect(teamLetters("Sunday Scaries (you)")).toBe("SS");
    expect(teamLetters("Team 10 (you)")).toBe("10");
    const defaults = Array.from({ length: 12 }, (_, i) => teamLetters(`Team ${i + 1}`));
    expect(new Set(defaults).size).toBe(12);
    expect(teamLetters("🏈🔥 Chopped")).toBe("C");
    expect(teamLetters("Édouard's Élite")).toBe("ÉÉ");
    expect(teamLetters("👨‍👩‍👧 🏈")).toBe("👨‍👩‍👧");
    expect(teamLetters("The")).toBe("T");
    expect(teamLetters("  ")).toBe("?");
  });

  it("is decoration: hidden from screen readers and out of copied text", () => {
    const { container } = render(<TeamDisc team={2} name="Bench Warmers" mine />);
    const disc = container.querySelector(".ots-team");
    expect(disc?.getAttribute("aria-hidden")).toBe("true");
    expect(disc?.getAttribute("data-letters")).toBe("BW");
    expect(disc?.hasAttribute("data-mine")).toBe(true);
    expect(container.textContent).toBe("");
  });
});
