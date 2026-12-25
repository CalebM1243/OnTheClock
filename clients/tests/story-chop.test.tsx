/** The Week recap of a guillotine league: who went out and who won (#1464). */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { WeekStory } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import { Story } from "../src/league/Story";
import { WIDTH } from "../src/share/canvas";
import { chopCard, chopData } from "../src/share/chop-card";
import fixture from "./fixtures/story-week.json";
import { fakeContext } from "./share-canvas";

afterEach(cleanup);

const BASE = fixture as unknown as WeekStory;
const LEAD = "Knocked out: Team 4, 85.98 points. 5 teams left.";

const store: TextStore = { getItem: () => null, setItem: () => undefined };

/** A week without games: Team 4 is marked out unless `over` says otherwise. */
function chopped(over: Partial<WeekStory> = {}, lead: string = LEAD): WeekStory {
  return {
    ...BASE,
    guillotine: true,
    playoff: false,
    games: [],
    mine: null,
    knockedOut: [{ team: 4, name: "Team 4", points: 85.98 }],
    teamsLeft: 5,
    champion: null,
    recap: { ...BASE.recap, games: [], watch: null, lead },
    ...over,
  };
}

async function show(story: WeekStory): Promise<void> {
  const fetch = () => Promise.resolve({ status: 200, json: () => Promise.resolve(story) });
  render(
    <Story
      serverUrl="https://example.test"
      fetch={fetch}
      token="league-token-0123456789"
      platform="sleeper"
      leagueId="1180208371531350016"
      username="me"
      storage={store}
    />,
  );
  await screen.findByRole("heading", { name: "Scores" });
}

const tags = (): (string | null)[] =>
  [...document.querySelectorAll('[aria-labelledby="otw-scores"] .otl-tag')].map(
    (t) => t.textContent,
  );

describe("a guillotine week", () => {
  it("opens with who was knocked out, marks them and drops the head-to-head line", async () => {
    await show(chopped());
    expect(screen.getByText(LEAD)).toBeTruthy();
    expect(document.querySelectorAll(".otw-chop .ots-team")).toHaveLength(1);
    expect(tags()).toEqual(["Knocked out"]);
    expect(screen.queryByText(/no head-to-head games/)).toBeNull();
    expect(screen.getByRole("button", { name: "Share this week" })).toBeTruthy();
  });

  it("names the last one standing", async () => {
    const champion = { team: 2, name: "Team 2", points: 120 };
    await show(chopped({ champion, teamsLeft: 1 }, "Last one standing: Team 2"));
    expect(screen.getByText("Last one standing: Team 2")).toBeTruthy();
    expect(tags().sort()).toEqual(["Knocked out", "Last one standing"]);
  });

  it("says nothing about being out while nobody is marked", async () => {
    const lead = "Lowest score: Team 4, 85.98 points.";
    await show(chopped({ knockedOut: [], teamsLeft: null }, lead));
    expect(screen.getByText(lead)).toBeTruthy();
    expect(document.querySelector(".otw-chop .ots-team")).toBeNull();
    expect(tags()).toEqual([]);
  });
});

describe("the guillotine card to share", () => {
  it("carries the news: knocked out, the champion, or only the lowest score", () => {
    const gone = chopData(chopped());
    expect(gone).toMatchObject({ headline: "Knocked out", foot: "5 teams left.", lead: LEAD });
    expect(gone?.teams).toEqual([{ name: "Team 4", line: "85.98 points" }]);
    const champion = { team: 2, name: "Team 2", points: 120 };
    const won = chopData(chopped({ champion }, "Last one standing: Team 2"));
    expect(won).toMatchObject({ headline: "Last one standing", champion: true, foot: "" });
    expect(won?.teams.map((t) => t.name)).toEqual(["Team 2"]);
    const low = BASE.awards.find((a) => a.kind === "low_score")!.entries[0]!;
    const unmarked = chopData(chopped({ knockedOut: [], teamsLeft: null }, "Lowest score: x"));
    expect(unmarked?.headline).toBe("Lowest score");
    expect(unmarked?.teams[0]?.name).toBe(low.name);
    expect(chopData(chopped({}, ""))).not.toBeNull();
    expect(chopData({ ...chopped(), recap: { ...BASE.recap, lead: null } })).toBeNull();
  });

  it("draws every name inside the card", () => {
    const two = chopped({
      knockedOut: [
        { team: 4, name: "Team 4", points: 85.98 },
        { team: 5, name: "A very long name ".repeat(12), points: null },
      ],
    });
    for (const story of [chopped(), two]) {
      const card = chopCard(chopData(story)!);
      const x = fakeContext();
      card.draw(x.context);
      expect(x.drawn.every((d) => d.left >= 0 && d.right <= WIDTH)).toBe(true);
      expect(card.alt).toContain(story.recap.lead!);
    }
  });
});
