/** The league's record book page (issue #2202), on a made-up league. */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { MarkOut, RecordBookOut } from "../src/core/api.gen";
import { RecordsView } from "../src/league/RecordBook";
import { sourceWords } from "../src/league/record-words";
import { loadRecords } from "../src/league/records-load";
import { recordCard } from "../src/share/record-card";

afterEach(cleanup);

const mark = (team: number, value: number, more: Partial<MarkOut> = {}): MarkOut => ({
  team,
  season: 2024,
  week: 6,
  value,
  other: 3,
  points: value,
  otherPoints: 90,
  ...more,
});

const BOOK: RecordBookOut = {
  records: [
    {
      key: "most_week",
      top: [mark(2, 198.4), mark(1, 171.2), mark(3, 160, { season: 2025, week: 2 })],
      yours: mark(1, 171.2),
      brokenThisSeason: false,
    },
    {
      key: "biggest_win",
      top: [mark(1, 80.5, { season: 2025 })],
      yours: mark(1, 80.5, { season: 2025 }),
      brokenThisSeason: true,
    },
    { key: "a_record_of_tomorrow", top: [mark(1, 1)], yours: null, brokenThisSeason: false },
  ],
  teamBests: [mark(2, 198.4), mark(1, 171.2)],
  firstSeason: 2024,
  lastSeason: 2025,
  otherRules: [2024],
  myTeam: 1,
  teamNames: { "1": "Mud Hens", "2": "Night Owls", "3": "Sea Dogs" },
  seasonNames: { "2024": { "2": "Early Birds" } },
};

describe("the record book page", () => {
  it("puts what fell this season first, with the name of that season", () => {
    render(<RecordsView book={BOOK} platform="sleeper" />);
    const titles = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
    expect(titles).toEqual([
      "This season",
      "Biggest win",
      "Most points in a week",
      "Best week of each team",
    ]);
    expect(screen.getByText("Broken in 2025: biggest win.")).toBeTruthy();
    expect(screen.getByText("198.40 points")).toBeTruthy();
    expect(screen.getAllByText(/Early Birds \(Night Owls\)/).length).toBeGreaterThan(0);
  });

  it("shows your own best only under a record that is not yours", () => {
    const { container } = render(<RecordsView book={BOOK} platform="sleeper" />);
    const yours = [...container.querySelectorAll(".otlr-yours")].map((p) => p.textContent);
    expect(yours).toEqual(["Yours: 171.20 points, Week 6, 2024"]);
  });

  it("says records begin this year in a league's first season", () => {
    render(<RecordsView book={{ ...BOOK, firstSeason: 2025 }} platform="sleeper" />);
    expect(screen.getByText("Records begin this year.")).toBeTruthy();
  });

  it("says where the games come from", () => {
    expect(sourceWords(BOOK, true)).toBe(
      "Regular season weeks only. Games the extension has sent, since 2024. " +
        "Scoring or starting spots were different in 2024.",
    );
    expect(sourceWords({ ...BOOK, otherRules: [] }, false)).toBe("Regular season weeks only.");
  });

  it("draws one record as a picture that says nothing of who is looking", () => {
    const [week] = BOOK.records;
    const card = recordCard(BOOK, "most_week", week?.top[1] ?? mark(1, 1));
    expect(card.alt).toContain("Most points in a week: 171.20 points");
    expect(card.alt).toContain("Mud Hens. 171.20 to 90.00 against Sea Dogs. Week 6, 2024");
    expect(card.alt).not.toContain("(you)");
  });

  it("asks for the book, and reads its answers", async () => {
    const asked: string[] = [];
    const answer = (body: unknown, status = 200) =>
      loadRecords(
        (url) => {
          asked.push(url);
          return Promise.resolve(new Response(JSON.stringify(body), { status }));
        },
        "https://otc.test",
        "key",
        "sleeper",
        "1180000000000000777",
        "me",
      );
    expect((await answer(BOOK)).kind).toBe("ok");
    expect(asked[0]).toBe(
      "https://otc.test/api/v1/sleeper/leagues/1180000000000000777/records?user=me",
    );
    expect((await answer({})).kind).toBe("problem");
    expect((await answer({ detail: "no game of this league has been played yet" }, 409)).kind).toBe(
      "stale",
    );
  });
});
