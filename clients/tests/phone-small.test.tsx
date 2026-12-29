/** The small phone changes of #2579 that need no page of their own to be checked. */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { describe, expect, it, vi } from "vitest";

import { FIRST_ONES, noneKept, NONE_YET } from "../src/corrections/words";
import { LeadersView } from "../src/leaders/LeadersView";
import { inYourWords } from "../src/league/you-words";
import { yoursFirst, type Card } from "../src/sunday/scores";
import type { LeaderOut, TeamScoreOut, WeekLeadersOut, WeekStory } from "../src/core/api.gen";

describe("corrections with nothing kept", () => {
  it("says September before week 1, and Thursday in the season", () => {
    expect(noneKept(new Date(2027, 7, 15))).toBe(FIRST_ONES);
    expect(noneKept(new Date(2027, 1, 1))).toBe(FIRST_ONES);
    expect(noneKept(new Date(2027, 9, 15))).toBe(NONE_YET);
    expect(noneKept(new Date(2027, 0, 5))).toBe(NONE_YET);
  });
});

const side = (teamId: string): TeamScoreOut => ({ teamId }) as TeamScoreOut;

describe("a phone's scores", () => {
  const cards: Card[] = [
    [side("1"), side("2")],
    [side("3"), side("4")],
    [side("5"), side("6")],
  ];
  const [lead, mine, last] = cards as [Card, Card, Card];

  it("puts your game first and takes it out of where it stood", () => {
    expect(yoursFirst(cards, "4", lead, [mine, last])).toEqual({
      first: mine,
      lead,
      rest: [last],
    });
    expect(yoursFirst(cards, "1", lead, [mine, last])).toEqual({
      first: lead,
      lead: null,
      rest: [mine, last],
    });
  });

  it("keeps your game when the turn doesn't hold it, and marks nothing without a team", () => {
    expect(yoursFirst(cards, "6", lead, [mine]).first).toBe(last);
    expect(yoursFirst(cards, undefined, lead, [mine, last]).first).toBeNull();
  });
});

describe("the recap in your words", () => {
  const story = (mine: number | null): WeekStory =>
    ({
      mine,
      games: [{ first: { team: 3, name: "Team 3" }, second: { team: 1, name: "Robin's Team" } }],
      recap: {
        chat: "Team 3 beat Robin's Team",
        games: [{ game: 0, headline: "Team 3 edged Robin's Team", text: "Team 3 won." }],
      },
    }) as unknown as WeekStory;

  it("says you in your own game, never in the text for the chat", () => {
    const said = inYourWords(story(1));
    expect(said.recap.games[0]?.headline).toBe("Team 3 edged you");
    expect(said.recap.chat).toBe("Team 3 beat Robin's Team");
  });

  it("leaves a league with no team of yours as it was", () => {
    expect(inYourWords(story(null)).recap.games).toEqual(story(null).recap.games);
  });
});

describe("best of the week on a phone", () => {
  it("shows one position, chosen by a button", () => {
    const player = (name: string, position: string): LeaderOut =>
      ({ playerId: name, name, position, points: 10, line: null }) as unknown as LeaderOut;
    const leaders = {
      best: [],
      total: 0,
      yours: null,
      positions: [
        { position: "QB", players: [player("Ace Thrower", "QB")] },
        { position: "RB", players: [player("Ace Runner", "RB")] },
      ],
    } as unknown as WeekLeadersOut;
    vi.stubGlobal("matchMedia", () => ({
      matches: false,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    }));
    render(<LeadersView leaders={leaders} />);
    expect(screen.queryByRole("heading", { name: "Running backs" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Running backs" }));
    expect(screen.getByRole("heading", { name: "Running backs" })).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Quarterbacks" })).toBeNull();
    cleanup();
    vi.unstubAllGlobals();
  });
});
