/** Week recap and Draft vs reality in one column (a phone) and in two (a computer). What the
 * shorter form folds away is one tap from where it stood. */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { SeasonDraftPick, SeasonDraftReport, WeekStory } from "../src/core/api.gen";
import { ReportView } from "../src/league/DraftVsReality";
import { Story } from "../src/league/Story";
import fixture from "./fixtures/story-week.json";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const STORY = fixture as unknown as WeekStory;

function columns(two: boolean): void {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: two && query === "(min-width: 900px)",
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
}

const pick = (name: string, pickNo: number): SeasonDraftPick => ({
  pickNo,
  slot: pickNo,
  round: 1,
  team: 1,
  playerId: name,
  name,
  position: "RB",
  amount: null,
  keeper: false,
  value: 50,
  expected: 40,
  over: 10,
});

const GOOD = pick("Star Back", 5);
const BAD = pick("Slow Runner", 12);
const team = { picks: 2, value: 1, over: 1, grade: "A" };
const REPORT = {
  season: "2026",
  kind: "snake",
  weeksGraded: 14,
  teamNames: {},
  picks: [GOOD, BAD],
  curve: [
    { slot: 1, expected: 80 },
    { slot: 12, expected: 20 },
  ],
  teamDrafts: [
    { ...team, team: 1, rank: 1, best: GOOD, worst: BAD },
    { ...team, team: 2, rank: 2, best: null, worst: null },
  ],
  steals: [GOOD],
  busts: [BAD],
  roundBests: [],
} as unknown as SeasonDraftReport;

const report = (two: boolean): Element => {
  columns(two);
  return render(<ReportView report={REPORT} names={undefined} />).container;
};
const chartName = "Every pick against what it cost";

describe("Draft vs reality", () => {
  it("in one column puts a team's best and worst together and folds the chart", () => {
    const page = report(false);
    const both = [...page.querySelectorAll(".otv-both")];
    expect(both).toHaveLength(1);
    expect(both[0]?.textContent).toContain("Best: S. Back, pick\u00a05");
    expect(both[0]?.textContent).toContain("Worst: S. Runner, pick\u00a012");
    const fold = screen.getByText(chartName).closest("details");
    expect(fold?.open).toBe(false);
    expect(fold?.querySelector("svg")).not.toBeNull();
  });

  it("in two columns keeps whole names, a line each, and the open chart", () => {
    const page = report(true);
    expect(page.querySelector(".otv-both")).toBeNull();
    expect(page.textContent).toContain("Best: Star Back, pick\u00a05");
    expect(screen.getByRole("heading", { name: chartName }).closest("details")).toBeNull();
  });
});

describe("Week recap's text to share", () => {
  async function chat(two: boolean): Promise<Element | null> {
    columns(two);
    render(
      <Story
        serverUrl="https://example.test"
        fetch={() => Promise.resolve({ status: 200, json: () => Promise.resolve(STORY) })}
        token="league-token-0123456789"
        platform="sleeper"
        leagueId="1180208371531350016"
        username="me"
      />,
    );
    await screen.findByRole("heading", { name: "Share it" });
    return document.querySelector(".otw-chat");
  }

  it("waits behind a line in one column, with the copy buttons still in the open", async () => {
    const text = await chat(false);
    expect(text?.textContent).toBe(STORY.recap.chat);
    expect(text?.closest("details")?.open).toBe(false);
    const copy = screen.getByRole("button", { name: "Copy for your own AI" });
    expect(copy.closest("details")).toBeNull();
  });

  it("stands open in two columns", async () => {
    expect((await chat(true))?.closest("details")).toBeNull();
  });
});
