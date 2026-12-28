import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { AllowedOut, LineupPlayerOut } from "../src/core/api.gen";
import { loadAllowed } from "../src/league/allowed-load";
import { AllowedView } from "../src/league/Allowed";
import { COUNTED, missingWords, placeWords, TOO_EARLY, UNREAD } from "../src/league/allowed-words";
import type { LeagueFetch } from "../src/league/load";
import { GivenUp } from "../src/teams/GivenUp";

afterEach(cleanup);

const row = (team: string, place: number, perGame: number) => ({
  team,
  games: 5,
  perGame,
  place,
  recent: perGame + 1,
});

const FOUND: AllowedOut = {
  unread: false,
  early: false,
  weeks: 5,
  missing: [],
  week: 7,
  opponents: { KC: "BUF", BUF: "KC" },
  positions: [
    { position: "QB", defenses: [row("KC", 1, 22.4), row("BUF", 2, 18), row("SF", 3, 12)] },
    { position: "RB", defenses: [row("BUF", 1, 30), row("KC", 2, 20)] },
  ],
};

const starter = { playerId: "p1", name: "Al Arm", position: "QB", team: "BUF" } as LineupPlayerOut;

const answer =
  (status: number, body: unknown): LeagueFetch =>
  () =>
    Promise.resolve({ status, json: () => Promise.resolve(body) });

describe("the words", () => {
  it("says the place and the weeks left out", () => {
    expect(placeWords(1)).toBe("Most");
    expect(placeWords(3)).toBe("3rd most");
    expect(missingWords(FOUND)).toBeNull();
    expect(missingWords({ ...FOUND, missing: [5] })).toContain("Week 5 couldn't");
    expect(missingWords({ ...FOUND, missing: [2, 5] })).toContain("Weeks 2, 5 couldn't");
  });
});

it("reads the answer, and turns a strange one into a problem", async () => {
  const ok = await loadAllowed(answer(200, FOUND), "https://x", "key", "sleeper", "1");
  expect(ok.kind).toBe("ok");
  const bad = await loadAllowed(answer(200, { no: 1 }), "https://x", "key", "espn", "1");
  expect(bad.kind).not.toBe("ok");
});

describe("the League page", () => {
  it("lists a position's defenses with this week's opponent and your starter facing one", () => {
    render(<AllowedView found={FOUND} starters={[starter]} />);
    expect(screen.getByRole("heading", { name: "Quarterbacks: points given up" })).toBeTruthy();
    expect(screen.getByText(new RegExp(COUNTED))).toBeTruthy();
    const items = screen.getAllByRole("listitem");
    expect(items).toHaveLength(3);
    // Al Arm (BUF) plays KC this week: he is on KC's row.
    expect(items[0]?.textContent).toContain("Your starters here: Al Arm");
    expect(items[0]?.textContent).toContain("22.4 a game · last four 23.4 · Plays BUF");
    expect(items[2]?.textContent).toContain("Bye this week");
  });

  it("switches position", () => {
    render(<AllowedView found={FOUND} starters={[]} />);
    fireEvent.click(screen.getByRole("button", { name: "RB" }));
    expect(screen.getByRole("heading", { name: "Running backs: points given up" })).toBeTruthy();
  });

  it("says when it is too early or can't be read", () => {
    render(<AllowedView found={{ ...FOUND, early: true, positions: [] }} starters={[]} />);
    expect(screen.getByText(TOO_EARLY)).toBeTruthy();
    cleanup();
    render(<AllowedView found={{ ...FOUND, unread: true }} starters={[]} />);
    expect(screen.getByText(UNREAD)).toBeTruthy();
  });
});

describe("the club page", () => {
  it("shows the club's own rows", () => {
    render(<GivenUp team="KC" found={FOUND} />);
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
    expect(screen.getByText("2nd most")).toBeTruthy();
  });

  it("shows nothing without an answer, too early or for an unknown club", () => {
    const { container, rerender } = render(<GivenUp team="KC" found={null} />);
    expect(container.textContent).toBe("");
    rerender(<GivenUp team="KC" found={{ ...FOUND, early: true }} />);
    expect(container.textContent).toBe("");
    rerender(<GivenUp team="NYG" found={FOUND} />);
    expect(container.textContent).toBe("");
  });
});
