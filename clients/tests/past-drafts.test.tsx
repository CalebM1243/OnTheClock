/** Our drafts (issue #2715). */
import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { PastDraft, PastDrafts, PastPick } from "../src/core/api.gen";
import { PlayerOpener } from "../src/player/Tap";
import { loadPastDrafts } from "../src/league/past-drafts-load";
import { bestPick, lateFind, youByRound } from "../src/league/past-drafts";
import { columnNames, PastDraftsView } from "../src/league/PastDraftsPage";

afterEach(cleanup);

function pick(pickNo: number, round: number, team: number, over: number, extra = {}): PastPick {
  return {
    pickNo,
    round,
    team,
    playerId: String(pickNo),
    name: `Player ${pickNo}`,
    position: "RB",
    club: "KC",
    keeper: false,
    amount: null,
    points: 100 + over,
    games: 10,
    rank: pickNo,
    over,
    unrated: false,
    ...extra,
  };
}

const draft = (season: string, picks: PastPick[], myTeam: number | null = 1): PastDraft => ({
  season,
  kind: "snake",
  teams: 2,
  teamNames: { "1": "Mine" },
  myTeam,
  picks,
});

const NEW = draft("2025", [
  pick(1, 1, 1, 50),
  pick(2, 1, 2, -40),
  pick(3, 2, 2, 90),
  pick(4, 2, 1, -50),
  pick(5, 3, 1, 1, { rank: 20 }),
  pick(6, 3, 2, 999, { keeper: true }),
]);
const OLD = draft("2023", [pick(1, 1, 1, -5, { name: "Old Timer" })]);

const past = (seasons: PastDraft[], closed: string | null = null): PastDrafts => ({
  seasons,
  notes: [],
  closed,
});

describe("what is said about a draft", () => {
  it("finds the best pick and the latest top one, never a keeper", () => {
    expect(bestPick(NEW)?.pickNo).toBe(3);
    expect(lateFind(NEW)?.pickNo).toBe(4);
  });

  it("counts your own picks by round, as a hand count would", () => {
    // Season's widest gap is 90: 50 is a gain, -50 a loss, 1 about usual.
    expect(youByRound([NEW])).toEqual([{ label: "Rounds 1-3", beat: 1, matched: 1, missed: 1 }]);
  });

  it("names a column with nobody now as a former manager", () => {
    expect(columnNames(NEW)).toEqual({ "1": "Mine (you)", "2": "A former manager" });
  });
});

describe("the page", () => {
  it("shows the newest season and changes to another", () => {
    render(<PastDraftsView past={past([NEW, OLD])} />);
    expect(screen.getByRole("heading", { name: "The 2025 draft" })).toBeTruthy();
    expect(screen.getByText(/Over 2 seasons/)).toBeTruthy();
    fireEvent.click(within(screen.getByRole("group", { name: "Season" })).getByText("2023"));
    expect(screen.getByRole("heading", { name: "The 2023 draft" })).toBeTruthy();
    expect(screen.getAllByText("Old Timer").length).toBeGreaterThan(0);
  });

  it("says why when there is nothing", () => {
    render(<PastDraftsView past={past([], "Not read yet.")} />);
    expect(screen.getByText("Not read yet.")).toBeTruthy();
  });
});

describe("a player Sleeper doesn't know", () => {
  it("is named and pictured but can't be opened", () => {
    const [first, ...rest] = NEW.picks;
    if (first === undefined) throw new Error("no pick");
    const unknown = { ...first, playerId: "espn:123", name: "Nobody Known", unrated: true };
    const draft = { ...NEW, picks: [unknown, ...rest] };
    render(
      <PlayerOpener platform="espn" serverUrl="" storage={localStorage} fetch={vi.fn()} token="t">
        <PastDraftsView past={past([draft])} />
      </PlayerOpener>,
    );
    expect(screen.getAllByText("Nobody Known").length).toBeGreaterThan(0);
    expect(document.querySelector('button[data-player="espn:123"]')).toBeNull();
    expect(document.querySelector("button[data-player]")).not.toBeNull();
  });
});

describe("reading", () => {
  const answer = (status: number, body: unknown) => (url: string) => {
    expect(url).toContain("/api/v1/sleeper/leagues/9/past-drafts?user=me");
    return Promise.resolve({ status, json: () => Promise.resolve(body) });
  };

  it("takes an answer and refuses a broken one", async () => {
    const good = await loadPastDrafts(answer(200, past([NEW])), "", "t", "sleeper", "9", "me");
    expect(good.kind).toBe("ok");
    const bad = await loadPastDrafts(answer(200, {}), "", "t", "sleeper", "9", "me");
    expect(bad.kind).toBe("problem");
    const gone = await loadPastDrafts(answer(404, {}), "", "t", "sleeper", "9", "me");
    expect(gone.kind).toBe("problem");
  });

  it("asks an ESPN league's own route, with no Sleeper name", async () => {
    const asked: string[] = [];
    const fetchFn = (url: string) => {
      asked.push(url);
      return Promise.resolve({ status: 200, json: () => Promise.resolve(past([NEW])) });
    };
    const got = await loadPastDrafts(fetchFn, "", "t", "espn", "42", "me");
    expect(got.kind).toBe("ok");
    expect(asked).toEqual(["/api/v1/espn/leagues/42/past-drafts"]);
  });
});
