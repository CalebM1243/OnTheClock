import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { StoryGameOut, StorySideOut, WeekStory } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import { loadPicked } from "../src/league/PlayoffOdds";
import { loadStory } from "../src/league/story-load";
import { weekResult } from "../src/league/week-result";
import { MARGIN, WIDTH } from "../src/share/canvas";
import { ShareWeek } from "../src/share/ShareWeek";
import { weekCard, weekData } from "../src/share/week-card";
import { fakeContext } from "./share-canvas";

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

const side = (team: number, points: number, name = `Club ${team}`): StorySideOut =>
  ({
    team,
    name,
    points,
    starters: [
      { name: "Low Man", position: "RB", points: 4 },
      { name: "Top Man", position: "WR", points: 31.4 },
    ],
  }) as unknown as StorySideOut;

/** Team 1 against team 2, and six other teams with the given scores. */
function story(
  a: number,
  b: number,
  others: readonly number[] = [90, 80, 70, 60, 50, 40],
  over: Partial<WeekStory> = {},
): WeekStory {
  const [first, second] = a >= b ? [side(1, a), side(2, b)] : [side(2, b), side(1, a)];
  const game = {
    week: 9,
    first,
    second,
    winner: a === b ? null : first.team,
    margin: first.points - second.points,
  } as unknown as StoryGameOut;
  return {
    week: 9,
    playoff: false,
    guillotine: false,
    games: [game],
    table: [a, b, ...others].map((points, i) => ({ team: i + 1, name: `Club ${i + 1}`, points })),
    mine: 1,
    ...over,
  } as unknown as WeekStory;
}

const headline = (s: WeekStory, team = 1): string | null =>
  weekResult(s, team)?.headline.join(" ") ?? null;

describe("which weeks are worth posting, and the headline", () => {
  it.each([
    [104.99, 100, "Survived by 4.99 points"],
    [105, 100, "Best score in the league"],
    [100.04, 100, "Survived by 0.04 points"],
    [101, 100, "Survived by 1 point"],
    [129.99, 100, "Best score in the league"],
    [130, 100, "Never close"],
  ])("%d to %d", (a, b, said) => {
    expect(headline(story(a, b))).toBe(said);
  });

  it("says the margin when the score wasn't the week's best", () => {
    expect(headline(story(112.4, 100, [150, 1, 1, 1, 1, 1]))).toBe("Won by 12.4 points");
    expect(headline(story(105, 100, [150, 1, 1, 1, 1, 1]))).toBe("Won by 5.0 points");
  });

  it("counts an equal best score as the best", () => {
    expect(headline(story(120, 100, [120, 1, 1, 1, 1, 1]))).toBe("Best score in the league");
  });

  it("posts a loss only for the 2nd or 3rd best score of eight teams or more", () => {
    expect(headline(story(120, 121))).toBe("2nd-best score. Still lost.");
    expect(headline(story(120, 130, [140, 1, 1, 1, 1, 1]))).toBe("3rd-best score. Still lost.");
    expect(headline(story(120, 130, [140, 135, 1, 1, 1, 1]))).toBeNull();
    expect(headline(story(120, 121, [1, 1, 1, 1, 1]))).toBeNull();
  });

  it("has nothing for a tie, a bye or a guillotine week", () => {
    expect(headline(story(100, 100))).toBeNull();
    expect(headline(story(100, 90), 5)).toBeNull();
    expect(headline(story(100, 90, undefined, { guillotine: true }))).toBeNull();
  });
});

describe("the card's words", () => {
  const data = (s: WeekStory, leaveOut = false) => weekData(s, weekResult(s, 1)!, leaveOut);

  it("names the week, both scores and the best own starter", () => {
    expect(data(story(118.6, 118))).toMatchObject({
      week: "Week 9",
      mine: { name: "Club 1", score: "118.6" },
      theirs: { name: "Club 2", score: "118.0" },
      star: { name: "Top Man", line: "31.4 points, my best starter" },
    });
    expect(data(story(118.6, 118, undefined, { playoff: true })).week).toBe("Week 9, playoffs");
  });

  it("gives both scores two decimals when either needs them", () => {
    expect(data(story(118.6, 118.04))).toMatchObject({
      mine: { score: "118.60" },
      theirs: { score: "118.04" },
    });
  });

  it("leaves the player out without a lineup", () => {
    const s = story(100, 90);
    Object.assign(s.games[0]!.first, { starters: [] });
    expect(data(s).star).toBeNull();
    const { context, drawn } = fakeContext();
    weekCard(data(s)).draw(context);
    expect(drawn.map((d) => d.text).join(" ")).not.toContain("starter");
  });

  it("leaves the other name out everywhere when asked", () => {
    const card = weekCard(data(story(100, 90), true));
    const { context, drawn } = fakeContext();
    card.draw(context);
    const all = [card.alt, card.fileName, ...drawn.map((d) => d.text)].join(" ");
    expect(all).toContain("A leaguemate");
    expect(all).not.toContain("Club 2");
  });

  it.each([
    "Sixty characters of a very long fantasy team name indeed yes",
    "🏈🔥👨‍👩‍👧 Crêpe Fañtasy 🏆🏆🏆🏆🏆🏆🏆🏆🏆🏆🏆🏆🏆🏆🏆🏆",
    "W".repeat(60),
  ])("keeps %s inside the margins", (name) => {
    const s = story(188.88, 188.84);
    Object.assign(s.games[0]!.first, { name });
    Object.assign(s.games[0]!.second, { name });
    const { context, drawn } = fakeContext();
    weekCard(data(s)).draw(context);
    for (const d of drawn) {
      expect(d.left, d.text).toBeGreaterThanOrEqual(MARGIN - 12);
      expect(d.right, d.text).toBeLessThanOrEqual(WIDTH - MARGIN + 12);
    }
  });
});

describe("Share my result", () => {
  beforeEach(() => {
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(
      () => fakeContext().context,
    );
    vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation((done) =>
      done(new Blob(["png"])),
    );
    vi.spyOn(HTMLCanvasElement.prototype, "toDataURL").mockReturnValue("data:image/png;base64,AA");
  });
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("has no button when the person's week is nothing to post", () => {
    render(<ShareWeek story={story(100, 100)} storage={new Store()} leagueId="L" />);
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("asks which team is yours when the answer doesn't know, and remembers it", async () => {
    const store = new Store();
    const unknown = story(100, 90, undefined, { mine: null });
    render(<ShareWeek story={unknown} storage={store} leagueId="L" />);
    fireEvent.click(screen.getByRole("button", { name: "Share my result" }));
    const team = await screen.findByRole("combobox", { name: /Which team is yours/ });
    expect(screen.getByText("Pick your team first.")).toBeTruthy();
    fireEvent.change(team, { target: { value: "5" } });
    expect(await screen.findByText("Nothing to post for that team this week.")).toBeTruthy();
    fireEvent.change(team, { target: { value: "1" } });
    await waitFor(() => expect(screen.getByRole("img").getAttribute("alt")).toContain("Club 1"));
    expect(loadPicked(store, "L")).toBe(1);
  });
});

describe("asking for the story", () => {
  it("sends the Sleeper name, never one for ESPN", async () => {
    const urls: string[] = [];
    const fetch = (url: string) => {
      urls.push(url);
      return Promise.resolve({ status: 409, json: () => Promise.resolve({}) });
    };
    await loadStory(fetch, "https://x.test", "t", "sleeper", "1", 3, "me");
    await loadStory(fetch, "https://x.test", "t", "espn", "1", null, "me");
    expect(urls.map((u) => u.replace("https://x.test", ""))).toEqual([
      "/api/v1/sleeper/leagues/1/story?week=3&user=me",
      "/api/v1/espn/leagues/1/story",
    ]);
  });
});

describe("the headline against the week's facts, over random leagues", () => {
  it("never disagrees", () => {
    let seed = 7;
    const random = (): number => (seed = (seed * 48271) % 2147483647) / 2147483647;
    const score = (): number => Math.round((60 + random() * 100) * 100) / 100;
    for (let run = 0; run < 500; run++) {
      const a = score();
      const b = run % 10 === 0 ? a : score();
      const others = Array.from({ length: Math.floor(random() * 13) }, score);
      const s = story(a, b, others);
      const above = s.table.filter((line) => line.points! > a).length;
      const result = weekResult(s, 1);
      if (a === b) expect(result).toBeNull();
      else if (a < b) {
        const posted = s.table.length >= 8 && (above === 1 || above === 2);
        expect(result !== null, `${a} to ${b}`).toBe(posted);
        expect(result?.won ?? false).toBe(false);
      } else {
        const said = result!.headline.join(" ");
        const margin = Math.round((a - b) * 100) / 100;
        expect(said.startsWith("Survived")).toBe(margin < 5);
        expect(said === "Never close").toBe(margin >= 30);
        expect(said.startsWith("Best score")).toBe(margin >= 5 && margin < 30 && above === 0);
      }
    }
  });
});

describe("a two-week matchup, decided", () => {
  /** The second week was lost 90 to 110; both weeks were won 242 to 210. */
  const decided = (): WeekStory => {
    const s = story(90, 110);
    const [game] = s.games;
    return {
      ...s,
      playoff: true,
      week: 16,
      // This week's higher scorer, team 2, is listed first.
      games: [{ ...game!, half: 2, totalFirst: 210, totalSecond: 242, winner: 1, margin: 32 }],
    };
  };

  it("prints both weeks' points and says so", () => {
    const at = decided();
    const data = weekData(at, weekResult(at, 1)!, false);
    expect([data.week, data.mine.score, data.theirs.score]).toEqual([
      "Weeks 15 and 16, playoffs",
      "242.0",
      "210.0",
    ]);
    expect(data.headline).toEqual(["Never close"]);
    expect(data.star?.line ?? "this week").toContain("this week");
  });

  it("has no card for the side that lost both weeks together", () => {
    expect(weekResult(decided(), 2)).toBeNull();
  });

  it("never calls this week's score the best of a game two weeks long", () => {
    const at = decided();
    const [game] = at.games;
    const close = { ...at, games: [{ ...game!, totalSecond: 220, margin: 10 }] };
    expect(headline(close)).toBe("Won by 10.0 points");
  });
});
