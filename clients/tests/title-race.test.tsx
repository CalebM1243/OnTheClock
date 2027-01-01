/** Issue #2498: the week of the final leads with the champion. */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { StoryGameOut, WeekStory } from "../src/core/api.gen";
import { Story } from "../src/league/Story";
import { orderGames, raceMark } from "../src/league/title-race";
import { weekResult } from "../src/league/week-result";
import { weekData } from "../src/share/week-card";
import fixture from "./fixtures/story-week.json";

afterEach(cleanup);

const STORY = fixture as unknown as WeekStory;

/** The fixture's two games (teams 2 and 3, teams 1 and 4) with these places in the race. */
function raced(marks: StoryGameOut["titleRace"][], mine: number | null = null): WeekStory {
  return {
    ...STORY,
    playoff: true,
    mine,
    games: STORY.games.map((game, i) => (marks[i] ? { ...game, titleRace: marks[i] } : game)),
  };
}

const order = (story: WeekStory) => {
  const { lead, others, out } = orderGames(story);
  return { lead: lead?.game, others: others.map((t) => t.game), out: out.map((t) => t.game) };
};

describe("the order of a playoff week's games", () => {
  it("leads with the final, even when yours was another game", () => {
    expect(order(raced(["out", "final"], 2))).toEqual({ lead: 1, others: [0], out: [] });
  });

  it("leads with your game earlier on, the title race next and the rest apart", () => {
    expect(order(raced(["out", "semifinal"], 2))).toEqual({ lead: 0, others: [1], out: [] });
    expect(order(raced(["semifinal", "out"], 2))).toEqual({ lead: 0, others: [], out: [1] });
    expect(order(raced(["out", "semifinal"]))).toEqual({ lead: 1, others: [], out: [0] });
  });

  it("is the recap's own, your game first, when the bracket says nothing", () => {
    expect(order({ ...STORY, mine: 4 })).toEqual({ lead: 1, others: [0], out: [] });
    expect(order({ ...STORY, mine: null })).toEqual({ lead: 0, others: [1], out: [] });
  });

  it("marks a game with the lineup page's words", () => {
    const [first, second] = raced(["final", "quarterfinal"]).games;
    expect([raceMark(first), raceMark(second)]).toEqual(["Title game", "Quarterfinal"]);
    expect(raceMark(raced(["semifinal"]).games[0])).toBe("Semifinal");
    expect(raceMark(raced(["out"]).games[0])).toBeNull();
  });
});

describe("the page and the picture", () => {
  it("shows the marks and the teams already out", async () => {
    const story = raced(["semifinal", "out"]);
    render(
      <Story
        serverUrl="https://example.test"
        fetch={() => Promise.resolve({ status: 200, json: () => Promise.resolve(story) })}
        token="league-token-0123456789"
        platform="sleeper"
        leagueId="1180208371531350016"
      />,
    );
    expect(await screen.findByRole("heading", { name: "Teams already out" })).toBeTruthy();
    expect(screen.getAllByText("Semifinal")).toHaveLength(1);
    expect(screen.queryByRole("heading", { name: "The other games" })).toBeNull();
  });

  it("puts the champion on the shared card", () => {
    const champion = { team: 2, name: "Monday Mayhem", points: 120 };
    const result = weekResult(STORY, STORY.games[0]!.winner!)!;
    expect(weekData({ ...STORY, titleWinner: champion }, result, false).headline).toEqual([
      "Monday Mayhem",
      "won the title",
    ]);
    expect(weekData(STORY, result, false).headline).toEqual(result.headline);
  });
});
