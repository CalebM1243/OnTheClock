/** "You" in the recap's sentences (#2579), over every wording the server has. */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { sayYou } from "../src/league/you-words";

const builtin = readFileSync(
  resolve(__dirname, "../../backend/src/ontheclock/story/builtin.py"),
  "utf8",
);
const tables = builtin.slice(
  builtin.indexOf("WORDINGS: dict"),
  builtin.indexOf("_OTHER_TABLES = {"),
);
/** Every headline and sentence that names a team. */
const wordings = [...tables.matchAll(/"([^"\n]*\{[wl]\}[^"\n]*)"/g)].map((m) => m[1] ?? "");

const fill = (wording: string): string =>
  wording.replace(/\{(\w+)\}/g, (_, blank: string) =>
    blank === "w" ? "Sunday Crew" : blank === "l" ? "Robin's Team" : "7",
  );

const BROKEN =
  /\byou (gets|has|is|was|does|sits|wins)\b|you's|took down you|\bat you\b|you [\d.]+ back/i;

describe("every built-in wording", () => {
  it("is found", () => {
    expect(wordings.length).toBeGreaterThan(100);
  });

  it.each([
    ["the winner", "Sunday Crew", "Robin's Team"],
    ["the loser", "Robin's Team", "Sunday Crew"],
  ])("reads right with you as %s", (_, mine, other) => {
    const kept: string[] = [];
    for (const wording of wordings) {
      const filled = fill(wording);
      const said = sayYou(filled, mine, other);
      expect(said, wording).not.toMatch(BROKEN);
      // All or nothing: your name never stands beside "you", and theirs is left alone.
      if (said !== filled) {
        expect(said, wording).not.toContain(mine);
        expect(said.includes(other), wording).toBe(filled.includes(other));
        expect(said, wording).not.toMatch(/(^|[.!?] )you/);
        expect(said, wording).not.toMatch(/[a-z,:] You/);
      } else if (filled.includes(mine)) kept.push(wording);
    }
    // Only where the grammar wouldn't hold.
    for (const wording of kept)
      expect(wording).toMatch(/them|their|it (still )?lost|gets|back|took down|regrets at/);
  });
});

describe("sayYou", () => {
  const you = (text: string, mine = "Robin's Team", other = "Team 3"): string =>
    sayYou(text, mine, other);

  it("says it as a person would", () => {
    expect(you("Team 3 beat Robin's Team 111.1 to 94.1.")).toBe("Team 3 beat you 111.1 to 94.1.");
    expect(you("Robin's Team beat Team 3.")).toBe("You beat Team 3.");
    expect(you("Robin's Team's best lineup beats Team 3")).toBe("Your best lineup beats Team 3");
    expect(you("The matchup is Robin's Team's")).toBe("The matchup is yours");
    expect(you("Close one: Robin's Team over Team 3")).toBe("Close one: you over Team 3");
  });

  it("finds a name the server cut, and leaves a name that only starts like yours", () => {
    const long = "The Extremely Long Named Team of Doom";
    expect(you(`${long.slice(0, 27).trimEnd()}… beat Team 3`, long)).toBe("You beat Team 3");
    expect(you("Team 10 beat Team 1", "Team 1", "Team 10")).toBe("Team 10 beat you");
  });
});
