import { describe, expect, it } from "vitest";

import { clubName, draftName } from "../src/core/short-name";
import { surname } from "../src/core/view";

describe("a defense's name in the draft room", () => {
  it.each([
    ["Los Angeles Rams", "Rams"],
    ["San Francisco 49ers", "49ers"],
    ["Rams D/ST", "Rams"],
    ["Houston Texans DST", "Texans"],
    ["Rams", "Rams"],
  ])("%s is %s", (name, club) => {
    expect(clubName(name)).toBe(club);
    expect(draftName(name, "DEF")).toBe(club);
    expect(surname(name, "DEF")).toBe(club);
  });

  it("leaves a player as he was", () => {
    expect(draftName("Amon-Ra St. Brown", "WR")).toBe("A. St. Brown");
    expect(surname("Amon-Ra St. Brown", "WR")).toBe("St. Brown");
  });
});
