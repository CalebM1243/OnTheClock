// The playoffs drawn as a bracket (issue #2037).
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type {
  BracketGameOut,
  BracketOut,
  BracketRoundOut,
  BracketSideOut,
  PlayoffOdds as Odds,
} from "../src/core/api.gen";
import { Bracket } from "../src/league/Bracket";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const LONG = "The Extraordinarily Long Named Fantasy Football Club";

const side = (team: number, seed: number, extra: Partial<BracketSideOut> = {}): BracketSideOut => ({
  team,
  seed,
  points: null,
  chance: null,
  either: [],
  ...extra,
});

const waiting = (either: number[] = []): BracketSideOut => ({
  team: null,
  seed: null,
  points: null,
  chance: null,
  either,
});

const game = (
  a: BracketSideOut,
  b: BracketSideOut | null,
  winner: number | null = null,
): BracketGameOut => ({ a, b, winner });

const round = (
  name: string,
  weeks: number[],
  games: BracketGameOut[],
  extra: Partial<BracketRoundOut> = {},
): BracketRoundOut => ({ name, weeks, games, weeksPlayed: 0, current: false, ...extra });

const SEMIS = [
  game(side(1, 1, { chance: 0.62 }), side(4, 4, { chance: 0.38 })),
  game(side(2, 2, { chance: 0.55 }), side(3, 3, { chance: 0.45 })),
];

function odds(rounds: BracketRoundOut[], extra: Partial<BracketOut> = {}, mine = 4): Odds {
  const bracket: BracketOut = {
    round: "semifinals",
    week: 16,
    basis: "points",
    readAt: "2026-12-23T00:00:00Z",
    twoWeek: false,
    note: null,
    caveats: [],
    teams: [],
    reseed: false,
    rounds,
    ...extra,
  };
  return { mine, teamNames: { "1": LONG, "4": "Night Owls" }, bracket } as unknown as Odds;
}

const BEFORE = [
  round("semifinals", [16], SEMIS, { current: true }),
  round("final", [17], [game(waiting([1, 4]), waiting([2, 3]))]),
];

/** The sentences a screen reader hears, in order. */
const heard = (box: Element): string[] =>
  [...box.querySelectorAll("p.ot-sr")].map((p) => p.textContent ?? "");

const screenIs = (wide: boolean): void => {
  vi.stubGlobal("matchMedia", () => ({
    matches: wide,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
};

describe("the playoff bracket", () => {
  it("is not drawn without rounds (before the playoffs, or an older answer)", () => {
    expect(render(<Bracket odds={odds([])} />).container.childElementCount).toBe(0);
    const none = { ...odds([]), bracket: null } as Odds;
    expect(render(<Bracket odds={none} />).container.childElementCount).toBe(0);
  });

  it("opens a phone on the round being played and moves with the round buttons", () => {
    screenIs(false);
    const { container } = render(<Bracket odds={odds(BEFORE)} />);
    const rounds = () => [...container.querySelectorAll(".otl-br-round")];
    expect(rounds().map((r) => r.classList.contains("ot-sr"))).toEqual([false, true]);
    fireEvent.click(screen.getByRole("button", { name: "Final" }));
    expect(rounds().map((r) => r.classList.contains("ot-sr"))).toEqual([true, false]);
    expect(screen.getByRole("button", { name: "Final" }).getAttribute("aria-pressed")).toBe("true");
  });

  it("shows every round with no buttons when asked whole, as in the yearbook", () => {
    const { container } = render(<Bracket odds={odds(BEFORE)} whole />);
    expect(screen.queryByRole("group", { name: "Rounds" })).toBeNull();
    expect(container.querySelectorAll(".otl-br-rounds > [hidden]")).toHaveLength(0);
  });

  it("draws every round side by side on a computer, with no round buttons", () => {
    screenIs(false);
    screenIs(true);
    const { container } = render(<Bracket odds={odds(BEFORE)} />);
    expect(screen.queryByRole("group", { name: "Rounds" })).toBeNull();
    expect(container.querySelector(".otl-br-round.ot-sr")).toBeNull();
    expect(container.querySelectorAll(".otl-br-games[data-joined]")).toHaveLength(1);
  });

  it("says each game in a sentence with whole names, and marks your games", () => {
    const { container } = render(<Bracket odds={odds(BEFORE)} />);
    expect(heard(container)[0]).toBe(
      `${LONG}, seed 1, against Night Owls (you), seed 4. ${LONG} has a 62% chance to win.`,
    );
    expect(heard(container)[2]).toBe(
      `Winner of ${LONG} and Night Owls (you), against Winner of Team 2 and Team 3.`,
    );
    const mine = container.querySelectorAll(".otl-br-game[data-mine]");
    expect(mine).toHaveLength(1);
    expect(mine[0]?.querySelector(".otl-br-you")?.textContent).toBe("You");
  });

  it("shows the points of a round played, a tie in one decimal, and a bye", () => {
    const rounds = [
      round(
        "quarterfinals",
        [15],
        [
          game(side(1, 1), null, 1),
          game(side(4, 4, { points: 117.62 }), side(5, 5, { points: 117.58 }), 4),
        ],
        { weeksPlayed: 1 },
      ),
      ...BEFORE,
    ];
    const { container } = render(<Bracket odds={odds(rounds)} />);
    expect(heard(container)[0]).toBe(`${LONG}, seed 1, has a bye.`);
    expect(heard(container)[1]).toBe(
      "Night Owls (you), seed 4, beat Team 5, seed 5, 117.62 to 117.58.",
    );
    expect(screen.getByText("Bye")).toBeTruthy();
    const won = container.querySelector('[data-won="true"]');
    expect(won?.textContent).toContain("Night Owls");
  });

  it("says how far a two-week round is", () => {
    const rounds = [
      round(
        "final",
        [16, 17],
        [game(side(1, 1, { points: 90, chance: 0.4 }), side(4, 4, { points: 101, chance: 0.6 }))],
        { current: true, weeksPlayed: 1 },
      ),
    ];
    const { container } = render(<Bracket odds={odds(rounds)} />);
    expect(screen.getByText("Weeks 16 and 17, after week 1 of 2")).toBeTruthy();
    expect(heard(container)[0]).toContain("So far 90.0 to 101.0.");
  });

  it("leaves a reseeding league's later sides open and says how they are set", () => {
    screenIs(true);
    const rounds = [
      round("semifinals", [16], SEMIS, { current: true }),
      round("final", [17], [game(waiting(), waiting())]),
    ];
    const { container } = render(<Bracket odds={odds(rounds, { reseed: true })} />);
    expect(screen.getByText("Best seed left plays the worst.")).toBeTruthy();
    expect(screen.getAllByText("To be decided")).toHaveLength(2);
    expect(container.querySelector("[data-joined]")).toBeNull();
  });

  it("puts the champion on top once the final is played, and opens on the final", () => {
    screenIs(false);
    const rounds = [
      round("semifinals", [16], SEMIS, { weeksPlayed: 1 }),
      round("final", [17], [game(side(4, 4, { points: 130 }), side(2, 2, { points: 99 }), 4)], {
        weeksPlayed: 1,
      }),
    ];
    const { container } = render(<Bracket odds={odds(rounds, { round: "done" })} />);
    expect(container.querySelector(".otl-br-champion")?.textContent).toContain(
      "ChampionNight Owls (you)",
    );
    expect(screen.getByRole("button", { name: "Final" }).getAttribute("aria-pressed")).toBe("true");
  });
});
