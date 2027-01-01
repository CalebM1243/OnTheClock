// @vitest-environment happy-dom
import { cleanup, render, screen } from "@testing-library/preact";
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import type { DateRow, LeagueRulesAnswer } from "../src/core/api.gen";
import { RulesView } from "../src/league/LeagueRules";
import { entries, farWords, whenWords } from "../src/league/season-dates";
import { isPast, soonLine } from "../src/league/season-soon";
import { useDatesLine } from "../src/league/season-line";
import { calendarFile } from "../src/site/calendar-file";

beforeAll(() => vi.stubEnv("TZ", "America/Chicago"));
afterAll(() => vi.unstubAllEnvs());
afterEach(cleanup);

const row = (key: string, more: Partial<DateRow> = {}): DateRow => ({
  key,
  label: key,
  at: null,
  firstWeek: null,
  lastWeek: null,
  weekEnds: null,
  note: null,
  ...more,
});

const NOW = Date.parse("2026-11-17T18:00:00Z");
const DEADLINE = row("deadline", {
  label: "Trade deadline",
  lastWeek: 11,
  // Monday night, after the clocks went back.
  weekEnds: "2026-11-23T20:15:00-05:00",
});
const DRAFT = row("draft", { label: "Draft", at: "2026-09-01T19:00:00Z" });
const END = row("regular_end", {
  label: "Regular season ends",
  lastWeek: 14,
  weekEnds: "2026-12-14T20:15:00-05:00",
});
const FINAL = row("final", {
  label: "Championship",
  firstWeek: 16,
  lastWeek: 17,
  weekEnds: "2027-01-04T20:15:00-05:00",
});
const ABOUT = {
  name: "The league with a very long name, and more; of it than a calendar line holds",
  league: "sleeper-1",
  season: 2026,
  link: "https://x.test/app/league/#league-rules",
};

describe("the season's dates in words", () => {
  it("says a week with its last game, and how far off what is close is", () => {
    expect(whenWords(DEADLINE)).toBe("Week 11, ends Mon, Nov 23");
    expect(farWords(DEADLINE, NOW)).toBe("in 6 days");
    expect(whenWords(FINAL)).toBe("Weeks 16 to 17, ends Mon, Jan 4");
    expect(farWords(FINAL, NOW)).toBe("");
    expect(whenWords({ ...DEADLINE, weekEnds: null })).toBe("Week 11");
    expect(whenWords(row("pickups", { note: "Daily" }))).toBe("Daily");
  });

  it("gives an exact moment in the reader's own zone, either side of winter time", () => {
    expect(whenWords(DRAFT)).toBe("Tue, Sep 1, 2:00 PM");
    expect(whenWords(row("deadline", { at: "2026-11-25T17:00:00Z" }))).toBe(
      "Wed, Nov 25, 11:00 AM",
    );
  });

  it("knows what is past", () => {
    expect(isPast(DRAFT, NOW)).toBe(true);
    expect(isPast(DEADLINE, Date.parse("2026-11-24T02:00:00Z"))).toBe(false);
    expect(isPast(DEADLINE, Date.parse("2026-11-24T12:00:00Z"))).toBe(true);
    expect(isPast(row("playoffs-1", { label: "No playoffs" }), NOW)).toBe(false);
  });

  it("has the More row speak in the week before the deadline and the playoffs", () => {
    expect(soonLine([DEADLINE, END, FINAL], NOW)).toBe("Trade deadline Monday");
    expect(soonLine([DEADLINE], Date.parse("2026-11-23T18:00:00Z"))).toBe("Trade deadline today");
    expect(soonLine([DEADLINE], Date.parse("2026-11-10T18:00:00Z"))).toBeNull();
    const late = Date.parse("2026-12-10T18:00:00Z");
    expect(soonLine([DEADLINE, END, FINAL], late)).toBe("Playoffs start next week");
    expect(soonLine([END], late)).toBeNull(); // no playoffs
  });
});

describe("the calendar file of the season", () => {
  it("has an event for each coming date, the deadline with a reminder the day before", () => {
    const list = entries([DRAFT, DEADLINE, row("pickups"), END, FINAL], ABOUT, NOW);
    expect(list.map((e) => e.uid)).toEqual([
      "date-deadline-sleeper-1-2026@handcuff",
      "date-regular_end-sleeper-1-2026@handcuff",
      "date-final-sleeper-1-2026@handcuff",
    ]);
    const text = calendarFile(list, NOW);
    expect(text).toContain("DTSTART;VALUE=DATE:20261123\r\nDTEND;VALUE=DATE:20261124");
    expect(text.match(/TRIGGER:-P1D/g)).toHaveLength(1);
    expect(text.match(/BEGIN:VEVENT/g)).toHaveLength(3);
    expect(text.replace(/\r\n /g, "")).toContain("and more\\; of it");
    expect(text.replace(/\r\n /g, "")).toContain(": Championship ends");
    const bytes = new TextEncoder();
    for (const line of text.split("\r\n"))
      expect(bytes.encode(line).length).toBeLessThanOrEqual(75);
  });

  it("keeps the id the draft's own button gives it", () => {
    const [draft] = entries([DRAFT], ABOUT, Date.parse("2026-08-01T00:00:00Z"));
    expect(draft?.uid).toBe("draft-sleeper-1-2026@handcuff");
    expect(draft?.remind).toBe("-PT1H");
  });
});

const rules = (dates: readonly DateRow[]): LeagueRulesAnswer => ({
  different: [],
  groups: [{ title: "Passing", closed: false, rows: [{ label: "Sack", value: "1 point" }] }],
  partial: false,
  bestBall: false,
  readAt: null,
  dates: [...dates],
  season: 2026,
  leagueName: "Sunday Club",
});

describe("the Dates this season card", () => {
  it("stands first, with the way into the calendar", () => {
    render(
      <RulesView rules={rules([DRAFT, DEADLINE])} platform="sleeper" leagueId="1" now={NOW} />,
    );
    const [first] = screen.getAllByRole("heading");
    expect(first?.textContent).toBe("Dates this season");
    expect(screen.getByText("in 6 days")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Add to calendar" })).toBeTruthy();
  });

  it("offers no calendar when nothing is to come, and no card with no dates", () => {
    render(<RulesView rules={rules([DRAFT])} platform="sleeper" leagueId="1" now={NOW} />);
    expect(screen.queryByRole("button", { name: "Add to calendar" })).toBeNull();
    cleanup();
    render(<RulesView rules={rules([])} platform="sleeper" leagueId="1" now={NOW} />);
    expect(screen.queryByText("Dates this season")).toBeNull();
  });
});

function MoreRow({ reader }: { readonly reader: Parameters<typeof useDatesLine>[0] }) {
  return <p>{useDatesLine(reader, [{ page: "rules" }]) ?? "nothing"}</p>;
}

function device(): Parameters<typeof useDatesLine>[0] {
  const kept = new Map<string, string>([
    ["ontheclock.league.v1", JSON.stringify({ leagueId: "1180208371531350016", username: "me" })],
    ["ontheclock.dashboard.v1", JSON.stringify({ token: "key" })],
  ]);
  return {
    storage: {
      getItem: (key: string) => kept.get(key) ?? null,
      setItem: (key: string, value: string) => void kept.set(key, value),
    },
    token: "key",
    platform: "sleeper",
    now: () => NOW,
    serverUrl: "https://x.test",
    fetch: vi.fn(() => Promise.resolve(new Response(JSON.stringify(rules([DEADLINE]))))),
  };
}

describe("the More row", () => {
  it("asks once in the season, and then says the deadline", async () => {
    const reader = device();
    render(<MoreRow reader={reader} />);
    expect(await screen.findByText("Trade deadline Monday")).toBeTruthy();
    cleanup();
    render(<MoreRow reader={reader} />);
    expect(screen.getByText("Trade deadline Monday")).toBeTruthy();
    expect(reader.fetch).toHaveBeenCalledTimes(1);
  });
});
