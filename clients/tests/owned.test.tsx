/** Owned and started percent: the words, and where free players and the player view say them. */
import { cleanup } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { ownedNotes, percent } from "../src/league/owned";

afterEach(cleanup);

describe("the words", () => {
  it("never calls a rounded-away share 0%", () => {
    expect(percent(0)).toBe("Under 1%");
    expect(percent(62)).toBe("62%");
  });
  it("names a change only when it is 5 points or more", () => {
    expect(ownedNotes(41, 4)).toEqual(["Started in 41%"]);
    expect(ownedNotes(41, 5)).toEqual(["Started in 41%", "Up 5 since last week"]);
    expect(ownedNotes(0, -12)).toEqual(["Started in under 1%", "Down 12 since last week"]);
    expect(ownedNotes()).toEqual([]);
  });
});
