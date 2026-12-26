/** The board beside the practice form: true pick numbers for the league's spot. */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { SpotBoard } from "../src/practice/SpotBoard";
import { DEFAULT_SETUP, type LeagueSetup } from "../src/site/league-setup";

afterEach(cleanup);

const show = (change: Partial<LeagueSetup>) =>
  render(<SpotBoard setup={{ ...DEFAULT_SETUP, teams: 12, slot: 3, ...change }} />).container;

describe("SpotBoard", () => {
  it("lights the spot's picks, back and forth", () => {
    const box = show({});
    screen.getByRole("heading", { name: "From spot 3 of 12" });
    screen.getByText("Your picks: 3, 22, 27, 46, 51");
    const lit = [...box.querySelectorAll('[data-yours="true"]')].map((cell) => cell.textContent);
    expect(lit).toEqual(["3", "22", "27", "46", "51"]);
    expect(box.querySelectorAll(".otp-spot-grid span")).toHaveLength(60);
  });
  it("keeps the order every round in a linear draft", () => {
    show({ linear: true });
    screen.getByText("Your picks: 3, 15, 27, 39, 51");
  });
  it.each([0, 13])("lights nothing for a spot that isn't known (%s)", (slot) => {
    const box = show({ slot });
    screen.getByRole("heading", { name: "The first rounds with 12 teams" });
    expect(box.querySelector('[data-yours="true"]')).toBeNull();
  });
  it("draws nothing for an auction", () => {
    expect(show({ auction: true }).childElementCount).toBe(0);
  });
});
