import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CareerApp } from "../src/career/CareerApp";
import {
  headline,
  leagueLine,
  notCounted,
  record,
  winShare,
  ESPN_ONLY,
  NO_NAME,
} from "../src/career/words";
import type { Career, CareerLeague, CareerTotals } from "../src/core/api.gen";
import { careerData } from "../src/share/career-card";

afterEach(cleanup);

const league = (over: Partial<CareerLeague> = {}): CareerLeague => ({
  leagueId: "1",
  season: "2025",
  name: "Sunday Club",
  kind: "counted",
  wins: 9,
  losses: 5,
  ties: 0,
  points: 1500,
  teams: 12,
  place: 2,
  pointsPlace: 3,
  playoffs: true,
  title: true,
  ...over,
});

const totals = (over: Partial<CareerTotals> = {}): CareerTotals => ({
  seasons: [
    { season: "2024", wins: 4, losses: 10, ties: 0 },
    { season: "2025", wins: 9, losses: 5, ties: 0 },
  ],
  leagues: 2,
  wins: 13,
  losses: 15,
  ties: 0,
  playoffs: 1,
  titles: 1,
  best: "2025",
  worst: "2024",
  apart: 0,
  leftOut: 0,
  taken: [{ playerId: "9", name: "Ace Runner", position: "RB", times: 3 }],
  ...over,
});

const career = (over: Partial<Career> = {}): Career => ({
  name: "made-up",
  read: 2,
  total: 2,
  stopped: false,
  totals: totals(),
  leagues: [league(), league({ leagueId: "2", season: "2024", title: false, playoffs: false })],
  ...over,
});

function page(...answers: readonly Career[]) {
  const fetch = vi.fn(() => {
    const body = answers[Math.min(fetch.mock.calls.length - 1, answers.length - 1)];
    return Promise.resolve(new Response(JSON.stringify(body), { status: 200 }));
  });
  const kept = new Map<string, string>();
  const storage = {
    getItem: (key: string) => kept.get(key) ?? null,
    setItem: (key: string, value: string) => void kept.set(key, value),
    removeItem: (key: string) => void kept.delete(key),
  };
  render(<CareerApp serverUrl="https://example.test" storage={storage} fetch={fetch} />);
  return fetch;
}

describe("an ESPN league and no Sleeper name", () => {
  it("is told the career is Sleeper's only, and where its own past seasons are", async () => {
    const storage = {
      getItem: (key: string) => (key === "ontheclock.league.platform.v1" ? "espn" : null),
      setItem: () => undefined,
      removeItem: () => undefined,
    };
    const fetch = vi.fn(() =>
      Promise.resolve(new Response(JSON.stringify(career({ name: null })), { status: 200 })),
    );
    render(<CareerApp serverUrl="https://example.test" storage={storage} fetch={fetch} />);
    expect(await screen.findByText(ESPN_ONLY, { exact: false })).toBeTruthy();
    expect(screen.queryByText(NO_NAME, { exact: false })).toBeNull();
  });
});

describe("the career's words", () => {
  it("says the whole career in one line", () => {
    expect(headline(totals({ wins: 131, losses: 98, titles: 3, leagues: 19 }))).toBe(
      "2 seasons, 19 leagues, 131 wins and 98 losses, 3 titles",
    );
    expect(headline(totals({ wins: 1, losses: 1, ties: 1, titles: 1, leagues: 1 }))).toContain(
      "1 league, 1 win and 1 loss, 1 tie, 1 title",
    );
  });

  it("counts a tie as half a win", () => {
    expect(winShare({ wins: 1, losses: 1, ties: 2 })).toBe(0.5);
    expect(winShare({ wins: 0, losses: 0, ties: 0 })).toBe(0);
    expect(record({ wins: 2, losses: 3, ties: 1 })).toBe("2-3-1");
  });

  it("says how each kind of league went", () => {
    expect(leagueLine(league())).toBe("9-5, 2nd of 12, champion");
    expect(leagueLine(league({ title: false, playoffs: false }))).toBe("9-5, 2nd of 12");
    expect(leagueLine(league({ kind: "apart" }))).toBe("Counted apart. Champion.");
    expect(leagueLine(league({ kind: "playing" }))).toBe("In progress");
    expect(leagueLine(league({ kind: "left_out" }))).toBe("Not counted");
  });

  it("says what was not counted", () => {
    expect(notCounted(totals())).toBeNull();
    expect(notCounted(totals({ apart: 2, leftOut: 1 }))).toBe(
      "2 best ball, guillotine or one-week leagues counted apart (titles still count). 1 league left out: never finished.",
    );
  });
});

describe("the career card", () => {
  it("leaves league names out unless ticked, and counts the rest past six", () => {
    const won = Array.from({ length: 8 }, (_, i) => league({ leagueId: String(i) }));
    const hidden = careerData(totals(), won, false);
    expect(hidden.titles).toHaveLength(6);
    expect(hidden.more).toBe(2);
    expect(JSON.stringify(hidden)).not.toContain("Sunday Club");
    expect(careerData(totals(), won, true).titles[0]?.name).toBe("Sunday Club");
  });
});

describe("the career page", () => {
  it("shows the numbers, titles, seasons, players and leagues", async () => {
    page(career());
    expect(await screen.findByText(/^2 seasons, 2 leagues, 13 wins/)).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Titles" })).toBeTruthy();
    expect(screen.getByText(/64% won.*best/s)).toBeTruthy();
    expect(screen.getByText("Ace Runner")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Share" })).toBeTruthy();
    expect(screen.getByText("2024 · 9-5, 2nd of 12")).toBeTruthy();
  });

  it("asks again while leagues are being read, and offers no card until then", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const fetch = page(career({ read: 1 }), career());
    expect(await screen.findByText("1 of 2 leagues read.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Share" })).toBeNull();
    await vi.advanceTimersByTimeAsync(1_100);
    await waitFor(() => expect(screen.queryByText("1 of 2 leagues read.")).toBeNull());
    expect(fetch).toHaveBeenCalledTimes(2);
    vi.useRealTimers();
  });

  it("offers to try again when Sleeper stopped answering", async () => {
    const fetch = page(career({ read: 1, stopped: true }));
    fireEvent.click(await screen.findByRole("button", { name: "Try again" }));
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2));
  });

  it("asks for a league first when no Sleeper name is kept", async () => {
    page(career({ name: null, read: 0, total: 0, totals: null, leagues: [] }));
    expect(await screen.findByText(/Choose one of your Sleeper leagues/)).toBeTruthy();
  });
});
