import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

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
    expect(items[0]?.textContent).toContain("Last four 23.4 · Plays BUF22.4 a game");
    expect(items[2]?.textContent).toContain("· Bye");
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

describe("logos and the wide table", () => {
  const wide = (): void => {
    vi.stubGlobal("matchMedia", () => ({
      matches: true,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    }));
  };
  afterEach(() => vi.unstubAllGlobals());

  const rowOf = (name: RegExp): string =>
    screen.getByRole("rowheader", { name }).closest("tr")?.textContent ?? "";
  const clubs = (): (string | null)[] =>
    screen.getAllByRole("link", { name: /Chiefs|Bills|49ers/ }).map((a) => a.textContent);

  it("has a logo on a narrow screen and no table", () => {
    const { container } = render(<AllowedView found={FOUND} starters={[]} />);
    expect(container.querySelectorAll("li .ont-logo")).toHaveLength(3);
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("shows every position at once, with a dash for a club a position lacks", () => {
    wide();
    const { container } = render(<AllowedView found={FOUND} starters={[]} />);
    expect(screen.queryByRole("listitem")).toBeNull();
    expect(container.querySelectorAll("tbody .ont-logo")).toHaveLength(3);
    expect(rowOf(/Chiefs/)).toContain("BUF22.4 1st20.0 2nd");
    expect(rowOf(/49ers/)).toContain("Bye12.0 3rd—");
  });

  it("sorts by the pressed position and marks its column", () => {
    wide();
    render(<AllowedView found={FOUND} starters={[]} />);
    const sorted = (): string[] =>
      screen
        .getAllByRole("columnheader")
        .filter((th) => th.getAttribute("aria-sort") === "descending")
        .map((th) => th.textContent ?? "");
    expect(sorted()).toEqual(["QB"]);
    expect(clubs()[0]).toContain("Chiefs");
    fireEvent.click(screen.getByRole("button", { name: "RB" }));
    expect(sorted()).toEqual(["RB"]);
    expect(clubs()[0]).toContain("Bills");
    expect(clubs()[2]).toContain("49ers");
  });

  it("names your starters once each, under the club they play", () => {
    wide();
    const back = { playerId: "p2", name: "Bo Back", position: "RB", team: "BUF" };
    render(<AllowedView found={FOUND} starters={[starter, back as LineupPlayerOut]} />);
    expect(rowOf(/Chiefs/)).toContain("Your starters here: Al Arm, Bo Back");
    expect(screen.getAllByText(/Al Arm/)).toHaveLength(1);
  });

  it("drops the opponent column once no games are left", () => {
    wide();
    render(<AllowedView found={{ ...FOUND, opponents: {} }} starters={[]} />);
    expect(screen.queryByRole("columnheader", { name: "Plays" })).toBeNull();
    expect(screen.queryByText("Bye")).toBeNull();
  });
});
