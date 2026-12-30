import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { PlayoffOdds, TransactionCard, WeekStory } from "../src/core/api.gen";
import type { RecapInput } from "../src/league/recap-text";
import { FEWEST_CARDS, lineText, storyCards, type StoryCard } from "../src/season/cards";
import { Deck } from "../src/season/Deck";
import { endedByStory, placeIn } from "../src/season/end";
import { SeasonCardsLink } from "../src/season/SeasonCardsLink";
import { NOT_OVER, SeasonApp } from "../src/season/SeasonApp";
import { drawStory, storyCard, storyData } from "../src/share/season-story-card";
import { fakeContext } from "./share-canvas";

const NAMES: Record<number, string> = { 1: "Gridiron Ghosts", 2: "Punt Intended", 3: "Bye Week" };

type Week = [week: number, actual: number, opponent: number | null];

const regretTeam = (team: number, weeks: Week[], regret = 40, winsLost = 1) => ({
  team,
  regret,
  actual: 1000,
  best: 1000 + regret,
  winsLost,
  weeks: weeks.map(([week, actual, opponent]) => ({
    week,
    actual,
    best: actual,
    regret: 0,
    opponent,
    lostWin: false,
  })),
});

const luckRow = (team: number, wins: number, expectedWins: number) =>
  ({ team, wins, expectedWins, losses: 3 - wins, ties: 0, pointsFor: 300 + wins }) as never;

const BEST_MAN = {
  playerId: "7",
  name: "Star Passer",
  points: 214.6,
  starts: 13,
  position: "QB",
  team: "DET",
};

const REGRET = {
  opponentsKnown: true,
  weeks: 3,
  blunders: [],
  teams: [
    {
      ...regretTeam(1, [
        [1, 101.5, 2],
        [2, 140.2, 2],
        [3, 90, 3],
      ]),
      bestMan: BEST_MAN,
    },
    regretTeam(2, [
      [1, 100, 1],
      [2, 99, 1],
      [3, 80, null],
    ]),
    regretTeam(3, [
      [1, 70, null],
      [2, 71, null],
      [3, 91.2, 1],
    ]),
  ],
};

const CARD = {
  season: 2026,
  moves: [
    {
      kind: "waiver",
      week: 4,
      swing: 33,
      winner: 1,
      sides: [{ team: 1, gets: ["Gem Wideout"], gives: [], gain: 33 }],
    },
  ],
  teams: [],
  luck: { weeks: [1], teams: [luckRow(1, 2, 1.1), luckRow(2, 1, 1.4), luckRow(3, 0, 0.5)] },
  regret: REGRET,
  teamNames: { 1: NAMES[1], 2: NAMES[2], 3: NAMES[3] },
} as unknown as TransactionCard;

const pick = (player: string, round: number, surplus: number) => ({
  team: NAMES[1]!,
  teamNo: 1,
  player,
  round,
  surplus,
});

const INPUT: RecapInput = {
  season: 2026,
  transactions: CARD,
  teamName: (t) => NAMES[t] ?? `Team ${t}`,
  records: [{ team: 1, wins: 2, losses: 1, ties: 0, pointsFor: 331.7 }],
  draft: [pick("Gem Back", 9, 80), pick("Star Passer", 1, 5)],
  finish: { champion: { team: 1, name: NAMES[1]! }, mine: null },
  ended: { words: null },
};

const byId = (cards: readonly StoryCard[], id: string): StoryCard | undefined =>
  cards.find((c) => c.id === id);
const texts = (card: StoryCard | undefined): string[] => card?.lines.map((l) => l.text) ?? [];

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("your season's cards", () => {
  it("tells a champion's year, the summary last in five lines", () => {
    const cards = storyCards(INPUT, 1);
    expect(cards.map((c) => c.id)).toEqual([
      "finish",
      "best-week",
      "best-pick",
      "pickup",
      "best-man",
      "close",
      "luck",
      "bench",
      "beat",
      "end",
    ]);
    expect(byId(cards, "finish")?.big).toBe("Champions");
    expect(byId(cards, "best-week")?.big).toBe("140.2");
    expect(texts(byId(cards, "best-week"))).toContain("The most in your league that week.");
    expect(byId(cards, "best-pick")?.big).toBe("Gem Back");
    expect(byId(cards, "best-man")?.big).toBe("Star Passer");
    expect(texts(byId(cards, "best-man"))).toEqual([
      "214.6 points in 13 starts for you, in the regular season.",
      "Drafted in round 1.",
    ]);
    expect(texts(byId(cards, "close"))).toEqual([
      "Won by 1.5 against Punt Intended in week 1.",
      "Lost by 1.2 against Bye Week in week 3.",
    ]);
    expect(byId(cards, "luck")?.big).toBe("Lucky");
    expect(byId(cards, "beat")?.big).toBe("2 wins");
    expect(byId(cards, "end")?.lines).toHaveLength(5);
  });

  it("leads a season that missed the playoffs with its wins", () => {
    const cards = storyCards(
      {
        ...INPUT,
        records: [{ team: 1, wins: 0, losses: 3, ties: 0, pointsFor: 200 }],
        finish: {
          champion: { team: 2, name: NAMES[2]! },
          mine: { team: 1, name: NAMES[1]!, state: "Missed the playoffs" },
        },
      },
      1,
    );
    expect(byId(cards, "finish")?.big).toBe("0 wins");
  });

  it("counts a tie in the record and in no close game", () => {
    const tied = storyCards(
      {
        ...INPUT,
        records: [{ team: 1, wins: 1, losses: 1, ties: 1, pointsFor: 200 }],
        transactions: {
          ...CARD,
          regret: { ...REGRET, teams: [regretTeam(1, [[1, 100, 2]]), REGRET.teams[1]!] },
        },
      },
      1,
    );
    expect(texts(byId(tied, "finish"))).toContain("Record 1-1-1.");
    expect(byId(tied, "close")).toBeUndefined();
  });

  it("leaves the bench out of best ball and games out without opponents", () => {
    const best = storyCards(
      { ...INPUT, transactions: { ...CARD, regret: { ...REGRET, bestBall: true } } },
      1,
    );
    expect(byId(best, "bench")).toBeUndefined();
    const chop = storyCards(
      {
        ...INPUT,
        finish: null,
        ended: { words: "You won it" },
        transactions: {
          ...CARD,
          luck: null,
          regret: { ...REGRET, opponentsKnown: false },
        },
      },
      1,
    );
    expect(chop.map((c) => c.id)).not.toContain("close");
    expect(chop.map((c) => c.id)).not.toContain("beat");
    expect(byId(chop, "finish")?.big).toBe("You won it");
  });

  it("copes with a team that joined late", () => {
    const late = storyCards(
      { ...INPUT, transactions: { ...CARD, regret: { ...REGRET, teams: [] } } },
      1,
    );
    expect(late.map((c) => c.id)).toEqual(["finish", "best-pick", "pickup", "luck", "end"]);
  });

  it.each([
    ["finish", { records: [], finish: null, ended: { words: null } }],
    ["best-pick", { draft: [] }],
    ["pickup", { transactions: { ...CARD, moves: [] } }],
    [
      "best-man",
      { transactions: { ...CARD, regret: { ...REGRET, teams: REGRET.teams.slice(1) } } },
    ],
    ["luck", { transactions: { ...CARD, luck: null } }],
  ] as const)("leaves out the %s card without its fact", (id, without) => {
    const cards = storyCards({ ...INPUT, ...without }, 1);
    expect(cards.map((c) => c.id)).not.toContain(id);
    expect(cards.length).toBeGreaterThanOrEqual(FEWEST_CARDS);
  });

  it("says how he was got, and names up to two missing weeks", () => {
    const team = (weeks: Week[]) => ({
      ...regretTeam(1, weeks),
      bestMan: { ...BEST_MAN, name: "Gem Wideout" },
    });
    const of = (weeks: Week[]) =>
      byId(
        storyCards(
          {
            ...INPUT,
            transactions: { ...CARD, regret: { ...REGRET, teams: [team(weeks)] } },
          },
          1,
        ),
        "best-man",
      );
    // He left and came back: the pickup is what the moves say.
    expect(
      texts(
        of([
          [1, 90, null],
          [3, 90, null],
        ]),
      ),
    ).toEqual([
      "214.6 points in 13 starts for you, in the regular season.",
      "Picked up in week 4.",
      "Not counted: week 2.",
    ]);
    expect(of([[4, 90, null]])).toBeUndefined();
  });

  it("offers nothing under five cards", () => {
    expect(storyCards({ season: 2026, draft: INPUT.draft!, finish: null }, 1)).toEqual([]);
  });
});

describe("leagues without a bracket", () => {
  const story = (more: Partial<WeekStory>): WeekStory =>
    ({
      guillotine: false,
      finishedWeeks: [17, 18],
      regularWeeks: 18,
      mine: 1,
      finishes: [],
      champion: null,
      ...more,
    }) as unknown as WeekStory;

  it("waits for the last week, then says your place", () => {
    const card = { ...CARD, mine: 1 };
    expect(endedByStory(story({ finishedWeeks: [17] }), card)).toEqual({ kind: "not-over" });
    expect(endedByStory(story({}), card)).toEqual({
      kind: "over",
      finish: null,
      words: "Finished 1st of 3",
    });
    expect(placeIn(card, 9)).toBeNull();
  });

  it("says where a guillotine team came, once someone has won", () => {
    const chop = story({ guillotine: true });
    expect(endedByStory(chop, CARD)).toEqual({ kind: "not-over" });
    const won = story({
      guillotine: true,
      champion: { team: 2, name: NAMES[2]!, points: 1 },
      finishes: [{ team: 1, name: NAMES[1]!, place: 3, of: 10, outWeek: 9 }],
    });
    expect(endedByStory(won, CARD)).toMatchObject({
      words: "You finished 3rd of 10, out in week 9",
    });
  });
});

describe("the recap's button", () => {
  const link = () => screen.queryByRole("link", { name: "See your season in cards" });

  it("shows once the season is over and there are five cards", () => {
    const view = render(
      <SeasonCardsLink input={{ ...INPUT, finish: null, ended: null }} you={1} />,
    );
    expect(link()).toBeNull();
    view.rerender(<SeasonCardsLink input={INPUT} you={1} />);
    expect(link()?.getAttribute("href")).toBe("../season/");
    view.rerender(<SeasonCardsLink input={INPUT} you={9} />);
    expect(link()).toBeNull();
  });
});

describe("the deck", () => {
  const cards = storyCards(INPUT, 1);
  const open = () =>
    render(
      <Deck
        cards={cards}
        team="Gridiron Ghosts"
        season={2026}
        storage={{ getItem: () => null, setItem: () => undefined }}
      />,
    );
  const at = () => screen.getByRole("status").textContent;
  const button = (name: string) => screen.getByRole<HTMLButtonElement>("button", { name });

  it("goes on and back by button, key, tap and swipe, and stops at the ends", () => {
    const view = open();
    expect(at()).toBe(`Card 1 of ${cards.length}`);
    expect(button("Back").disabled).toBe(true);
    fireEvent.click(button("Next"));
    fireEvent.keyDown(window, { key: "ArrowRight" });
    expect(at()).toBe(`Card 3 of ${cards.length}`);
    fireEvent.keyDown(window, { key: "ArrowLeft" });
    const stage = view.container.querySelector(".otss-stage")!;
    fireEvent.click(stage);
    expect(at()).toBe(`Card 3 of ${cards.length}`);
    fireEvent.pointerDown(stage, { clientX: 20, clientY: 10 });
    fireEvent.pointerUp(stage, { clientX: 200, clientY: 14 });
    fireEvent.click(stage);
    expect(at()).toBe(`Card 2 of ${cards.length}`);
    for (let i = 0; i < 20; i += 1) fireEvent.click(button("Next"));
    expect(at()).toBe(`Card ${cards.length} of ${cards.length}`);
    expect(button("Next").disabled).toBe(true);
  });

  it("gives a screen reader the finished number while it counts up", () => {
    vi.stubGlobal("matchMedia", () => ({ matches: false }));
    vi.stubGlobal("requestAnimationFrame", () => 1);
    vi.stubGlobal("cancelAnimationFrame", () => undefined);
    const view = open();
    fireEvent.click(button("Next"));
    expect(view.container.querySelector(".otss-big .ot-sr")?.textContent).toBe("140.2");
    expect(view.container.querySelector('.otss-big [aria-hidden="true"]')?.textContent).toBe("0.0");
    vi.unstubAllGlobals();
  });
});

describe("the pictures", () => {
  const cards = storyCards(INPUT, 1);

  it("name another team only on its own card, and not when names are hidden", () => {
    for (const card of cards) {
      const named = card.lines.some((l) => l.against !== undefined);
      expect(named).toBe(card.id === "close" || card.id === "beat");
      const data = storyData(card, NAMES[1]!, 2026, true);
      expect(`${data.big} ${data.lines.join(" ")}`).not.toMatch(/Punt Intended|Bye Week/);
    }
    expect(lineText(byId(cards, "beat")!.lines[0]!, true)).toBe("Over another team.");
  });

  it("draw every card inside the picture, long names too", () => {
    const long = "The Extraordinarily Long Named Fantasy Football Club of Somewhere";
    for (const card of cards) {
      const fake = fakeContext();
      const data = storyData({ ...card, big: long }, long, 2026, false);
      drawStory(fake.context, data);
      expect(storyCard(data).fileName).toBe(`handcuff-season-${card.id}.png`);
    }
  });
});

describe("the page", () => {
  const odds = (state: "champion" | "alive") =>
    ({
      weeks: [],
      teams: [],
      swings: [],
      playoffTeams: 2,
      mine: 1,
      teamNames: CARD.teamNames,
      bracket: { teams: [{ team: 1, state, outRound: null }] },
    }) as unknown as PlayoffOdds;

  const open = (state: "champion" | "alive") => {
    const answers: Record<string, unknown> = {
      transactions: { ...CARD, mine: 1, weeksGraded: 3 },
      "playoff-odds": odds(state),
      "draft-report": { picks: [], teamDrafts: [], curve: [], teams: 3, teamNames: {} },
    };
    const kept = new Map([
      [
        "ontheclock.league.v1",
        JSON.stringify({ leagueId: "123456789012345678", username: "someone" }),
      ],
    ]);
    return render(
      <SeasonApp
        serverUrl="https://example.test"
        storage={{ getItem: (k) => kept.get(k) ?? null, setItem: () => undefined }}
        fetch={(url) => {
          const what = Object.keys(answers).find((k) => url.includes(`/${k}`));
          return Promise.resolve({
            status: what === undefined ? 404 : 200,
            json: () => Promise.resolve(what === undefined ? {} : answers[what]),
          });
        }}
      />,
    );
  };

  it("reports no fault for an ESPN league with no weeks read yet", async () => {
    const kept = new Map([
      ["ontheclock.league.platform.v1", "espn"],
      ["ontheclock.league.espn.v1", "4242"],
    ]);
    render(
      <SeasonApp
        serverUrl="https://example.test"
        storage={{ getItem: (k) => kept.get(k) ?? null, setItem: () => undefined }}
        fetch={() => Promise.resolve({ status: 404, json: () => Promise.resolve({}) })}
      />,
    );
    expect(await screen.findByRole("heading", { name: "No cards yet" })).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("says the season isn't over while your team is still playing", async () => {
    open("alive");
    expect(await screen.findByText(NOT_OVER)).toBeTruthy();
  });

  it("opens on how you finished once there is a champion", async () => {
    open("champion");
    expect(await screen.findByText("Champions")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Back to the recap" }).getAttribute("href")).toBe(
      "../league/#recap",
    );
  });

  it.each(["no league", "signed out", "cards"] as const)(
    "has our name, the menu and one title: %s",
    async (state) => {
      if (state === "cards") open("champion");
      else {
        const token = state === "signed out" ? "" : "test-token-0123456789";
        const kept = new Map([["ontheclock.dashboard.v1", JSON.stringify({ token, slots: {} })]]);
        if (state === "signed out")
          kept.set(
            "ontheclock.league.v1",
            JSON.stringify({ leagueId: "123456789012345678", username: "someone" }),
          );
        render(
          <SeasonApp
            serverUrl="https://example.test"
            storage={{ getItem: (k) => kept.get(k) ?? null, setItem: () => undefined }}
            fetch={() => Promise.resolve({ status: 401, json: () => Promise.resolve({}) })}
          />,
        );
      }
      const expected = { "no league": "No league yet", "signed out": /Sign in to see/ };
      if (state === "cards") await screen.findByText("Champions");
      else expect(await screen.findByText(expected[state])).toBeTruthy();
      expect([...document.querySelectorAll("h1")].map((h) => h.textContent)).toEqual([
        "Your season",
      ]);
      expect(document.querySelector(".ots-header .ots-logoline")?.textContent).toContain(
        "Handcuff",
      );
      expect(screen.getAllByRole("navigation").length).toBeGreaterThan(0);
    },
  );
});
