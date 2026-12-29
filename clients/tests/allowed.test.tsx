import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import type { ComponentChildren } from "preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AllowedOut, LineupPlayerOut } from "../src/core/api.gen";
import { PlayerOpener } from "../src/player/Tap";
import { loadAllowed } from "../src/league/allowed-load";
import { AllowedView } from "../src/league/Allowed";
import { SHADE_PERCENT, shadeOf } from "../src/league/allowed-shade";
import { COUNTED, missingWords, placeWords, TOO_EARLY, UNREAD } from "../src/league/allowed-words";
import type { LeagueFetch } from "../src/league/load";
import { COLOR, LIGHT } from "../src/site/tokens";
import { GivenUp } from "../src/teams/GivenUp";

afterEach(cleanup);

/** As on the League page: a player's picture is a button that opens him. */
const opening = (view: ComponentChildren) =>
  render(<PlayerOpener platform="espn">{view}</PlayerOpener>);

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
    opening(<AllowedView found={FOUND} starters={[starter]} />);
    expect(screen.getByRole("heading", { name: "Quarterbacks: points given up" })).toBeTruthy();
    expect(screen.getByText(new RegExp(COUNTED))).toBeTruthy();
    const items = [...document.querySelectorAll("ol li")];
    expect(items).toHaveLength(3);
    // Al Arm (BUF) plays KC this week: his picture is on KC's row.
    expect(items[0]?.textContent).toContain("Last four 23.4 · Plays BUF");
    expect(items[0]?.textContent).toContain("22.4 a game");
    expect(
      within(items[0] as HTMLElement)
        .getByRole("button")
        .getAttribute("aria-label"),
    ).toBe("Al Arm, player details");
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

  it("puts your starters' pictures on the row of the club they meet", () => {
    wide();
    const back = { playerId: "p2", name: "Bo Back", position: "RB", team: "BUF" };
    opening(<AllowedView found={FOUND} starters={[starter, back as LineupPlayerOut]} />);
    const chiefs = screen.getByRole("rowheader", { name: /Chiefs/ }).closest("tr") as HTMLElement;
    expect(
      within(chiefs)
        .getAllByRole("button")
        .map((b) => b.getAttribute("aria-label")),
    ).toEqual(["Al Arm, player details", "Bo Back, player details"]);
    expect(screen.getByRole("columnheader", { name: "Yours" })).toBeTruthy();
  });

  it("shades by the place in the column, and ties alike", () => {
    wide();
    const { container } = render(<AllowedView found={FOUND} starters={[]} />);
    const first = container.querySelector("tbody tr") as HTMLElement;
    expect(
      [...first.querySelectorAll("td[data-step]")].map((td) => td.getAttribute("data-step")),
    ).toEqual(["4", "2"]);
    expect([1, 8, 9, 17, 25, 32].map((place) => shadeOf(place, 32))).toEqual([4, 4, 3, 2, 1, 1]);
  });

  it("drops the opponent column once no games are left", () => {
    wide();
    render(<AllowedView found={{ ...FOUND, opponents: {} }} starters={[]} />);
    expect(screen.queryByRole("columnheader", { name: "Plays" })).toBeNull();
    expect(screen.queryByText("Bye")).toBeNull();
  });
});

describe("your starters on top", () => {
  const tiles = (): string[] =>
    [...document.querySelectorAll(".otl-allowed-starters li")].map((li) => li.textContent ?? "");
  const player = (name: string, position: string, team: string | null): LineupPlayerOut =>
    ({ playerId: name, name, position, team }) as LineupPlayerOut;

  it("says what the defense he meets gives up, in the lineup's order", () => {
    render(<AllowedView found={FOUND} starters={[player("Bo", "RB", "KC"), starter]} />);
    expect(screen.getByRole("heading", { name: "Your starters this week" })).toBeTruthy();
    expect(tiles()[0]).toContain("Bovs Bills30.0 a game, 1st of 2 against RB");
    expect(tiles()[1]).toContain("Al Armvs Chiefs22.4 a game, 1st of 3 against QB");
    // The position switch leaves them as they are.
    fireEvent.click(screen.getByRole("button", { name: "RB" }));
    expect(tiles()).toHaveLength(2);
  });

  it("says a bye and a missing figure, and leaves out who has no column", () => {
    const starters = [
      player("Rest", "QB", "SF"),
      player("Guard", "DEF", "KC"),
      player("Free", "QB", null),
      player("Odd", "RB", "NYG"),
    ];
    render(<AllowedView found={{ ...FOUND, opponents: { NYG: "SF" } }} starters={starters} />);
    expect(tiles()).toEqual([
      expect.stringContaining("RestOn a bye"),
      expect.stringContaining("No figure for this defense yet."),
    ]);
  });

  it("is absent without a lineup or once no games are left", () => {
    render(<AllowedView found={FOUND} starters={[]} />);
    expect(screen.queryByRole("heading", { name: "Your starters this week" })).toBeNull();
    cleanup();
    render(<AllowedView found={{ ...FOUND, opponents: {} }} starters={[starter]} />);
    expect(screen.queryByRole("heading", { name: "Your starters this week" })).toBeNull();
  });
});

it("keeps words readable on the strongest shade, dark and light", () => {
  const lum = (hex: readonly number[]): number => {
    const [r = 0, g = 0, b = 0] = hex.map((v) => {
      const c = v / 255;
      return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const rgb = (hex: string): number[] =>
    [1, 3, 5].map((i) => Number.parseInt(hex.slice(i, i + 2), 16));
  for (const color of [COLOR, LIGHT.color]) {
    for (const percent of Object.values(SHADE_PERCENT)) {
      const surface = rgb(color.surface);
      const ground = lum(
        rgb(color.accent).map((v, i) => (v * percent + (surface[i] ?? 0) * (100 - percent)) / 100),
      );
      for (const words of [color.text, color.text2]) {
        const [high, low] = [lum(rgb(words)), ground].sort((a, b) => b - a) as [number, number];
        expect((high + 0.05) / (low + 0.05)).toBeGreaterThanOrEqual(4.5);
      }
    }
  }
});
