import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type {
  CorrectedPlayer,
  CorrectionsOut,
  EspnChange,
  EspnLeagueChanges,
  MatchupChange,
} from "../src/core/api.gen";
import { CorrectionsApp } from "../src/corrections/CorrectionsApp";
import { CorrectedLine, EspnCorrectedLine } from "../src/corrections/Line";
import {
  espnWords,
  matchupWords,
  NO_COPY,
  NONE_YET,
  pointsLine,
  statLines,
} from "../src/corrections/words";

afterEach(cleanup);

const PLAYER: CorrectedPlayer = {
  playerId: "1",
  name: "Made Up",
  position: "WR",
  team: "KC",
  stats: [
    { stat: "rec_yd", before: 101, after: 100 },
    { stat: "bonus_rec_yd_100", before: 1, after: 0 },
  ],
  before: 12.1,
  after: 12,
};

const change = (over: Partial<MatchupChange>): MatchupChange => ({
  changed: true,
  before: 118.2,
  after: 116.2,
  opponentBefore: 113,
  opponentAfter: 113,
  ...over,
});

describe("the words", () => {
  it("say a win that shrank", () => {
    expect(matchupWords(change({}))).toBe(
      "Your score went from 118.2 to 116.2. You still won by 3.2.",
    );
  });

  it("say a win turned into a loss, and into a tie", () => {
    expect(matchupWords(change({ after: 112.6, before: 113.4 }))).toContain(
      "You had won; now you lost by 0.4.",
    );
    expect(matchupWords(change({ after: 113 }))).toContain("You had won; now you tied.");
  });

  it("say their score moved, and leave an opponent out where there is none", () => {
    expect(matchupWords(change({ after: 118.2, opponentAfter: 114 }))).toBe(
      "Their score went from 113.0 to 114.0. You still won by 4.2.",
    );
    expect(matchupWords(change({ opponentBefore: null, opponentAfter: null }))).toBe(
      "Your score went from 118.2 to 116.2.",
    );
  });

  it("list the stats people know, and the points", () => {
    expect(statLines(PLAYER)).toEqual(["Receiving yards: 101 → 100"]);
    expect(pointsLine(PLAYER)).toBe("12.1 → 12.0 points");
  });
});

const answer = (over: Partial<CorrectionsOut>): CorrectionsOut => ({
  season: 2026,
  weeks: [15, 14],
  week: 15,
  copied: true,
  comparedAt: "2026-12-24T15:00:00Z",
  players: [PLAYER],
  ...over,
});

function store(username: string): Storage {
  const kept = new Map<string, string>([
    ["ontheclock.dashboard.v1", JSON.stringify({ token: "k".repeat(24) })],
    ["ontheclock.league.v1", JSON.stringify({ leagueId: "1180000000000000001", username })],
  ]);
  return {
    getItem: (key: string) => kept.get(key) ?? null,
    setItem: (key: string, value: string) => void kept.set(key, value),
    removeItem: (key: string) => void kept.delete(key),
  } as Storage;
}

const reply = (status: number, body: unknown) =>
  Promise.resolve({ status, ok: status === 200, json: () => Promise.resolve(body) });

function open(found: CorrectionsOut | null, username = "sam"): string[] {
  const asked: string[] = [];
  const fetch = (url: string) => {
    const at = new URL(url, "https://x.test");
    asked.push(at.pathname + at.search);
    if (at.pathname === "/api/v1/corrections") {
      if (found === null) return reply(500, {});
      const week = Number(at.searchParams.get("week") ?? found.week);
      return reply(200, { ...found, week });
    }
    if (at.pathname === "/api/v1/corrections/league") return reply(200, change({}));
    if (at.pathname.endsWith("/leagues")) {
      return reply(200, [{ leagueId: "1180000000000000001", name: "Sunday Club" }]);
    }
    return reply(404, {});
  };
  render(
    <CorrectionsApp serverUrl="https://x.test" storage={store(username)} fetch={fetch as never} />,
  );
  return asked;
}

describe("the page", () => {
  it("shows your leagues first, then everyone", async () => {
    open(answer({}));
    expect(await screen.findByText(/You still won by 3.2/)).toBeTruthy();
    const headings = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
    expect(headings).toEqual(["Your leagues", "Everyone"]);
    expect(screen.getByText("Sunday Club")).toBeTruthy();
    expect(screen.getByText("Receiving yards: 101 → 100")).toBeTruthy();
  });

  it("shows the player's picture", async () => {
    open(answer({}));
    await screen.findByText("Sunday Club");
    await waitFor(() =>
      expect(
        document.querySelector('img[src*="sleepercdn.com/content/nfl/players/thumb/1.jpg"]'),
      ).toBeTruthy(),
    );
  });

  it("asks for another week when picked", async () => {
    const asked = open(answer({}));
    fireEvent.change(await screen.findByRole("combobox"), { target: { value: "14" } });
    await waitFor(() => expect(asked.some((a) => a.includes("week=14"))).toBe(true));
  });

  it("says none so far, and no copy", async () => {
    open(answer({ players: [] }));
    expect(await screen.findByText(NONE_YET)).toBeTruthy();
    cleanup();
    open(answer({ copied: false, players: [] }));
    expect(await screen.findByText(NO_COPY)).toBeTruthy();
  });

  it("asks you to choose a Sleeper league when none is known", async () => {
    open(answer({}), "");
    const link = await screen.findByRole("link", { name: "League page" });
    expect(link.getAttribute("href")).toBe("/app/league/");
  });

  it("says so when the list can't be read", async () => {
    open(null);
    expect(await screen.findByRole("button", { name: /try again/i })).toBeTruthy();
  });
});

describe("the recap's line", () => {
  const show = (found: MatchupChange) =>
    render(
      <div data-testid="at">
        <CorrectedLine
          serverUrl="https://x.test"
          token="k"
          fetch={() => reply(200, found)}
          leagueId="1"
          username="sam"
          week={14}
        />
      </div>,
    );

  it("is there only when your matchup changed", async () => {
    show(change({}));
    const link = await screen.findByRole("link", { name: "Score corrections" });
    expect(link.getAttribute("href")).toBe("/app/corrections/");
    cleanup();
    show(change({ changed: false }));
    await Promise.resolve();
    expect(within(screen.getByTestId("at")).queryByRole("link")).toBeNull();
  });
});

const espnChange = (over: Partial<EspnChange> = {}): EspnChange => ({
  week: 16,
  home: { name: "Mine", mine: true, before: 118.2, after: 116.2 },
  away: { name: "Theirs", mine: false, before: 100, after: 100 },
  players: [{ name: "Bills D/ST", before: 9, after: 7, mine: true }],
  winnerChanged: false,
  ...over,
});

describe("ESPN's corrections (#2270)", () => {
  it("say what changed on ESPN, and whether you still won", () => {
    expect(espnWords(espnChange())).toBe(
      "Week 16: ESPN changed your score from 118.2 to 116.2. You still won.",
    );
    const lost = espnChange({ home: { name: "Mine", mine: true, before: 101, after: 99 } });
    expect(espnWords(lost)).toContain("You had won; now you lost.");
  });

  it("say who wins now in a matchup that is not yours", () => {
    const theirs = espnChange({
      home: { name: "Ants", mine: false, before: 90, after: 80 },
      away: { name: "Bees", mine: false, before: 85, after: 85 },
      winnerChanged: true,
    });
    expect(espnWords(theirs)).toBe(
      "Week 16: ESPN changed Ants\u2019s score from 90.0 to 80.0. Bees now beats Ants.",
    );
  });

  const leagues: EspnLeagueChanges[] = [
    { leagueId: "555", name: "Made-up league", season: 2026, changes: [espnChange()] },
  ];
  const fetch = (url: string) =>
    Promise.resolve(
      reply(200, url.includes("/corrections/espn") ? leagues : answer({ players: [] })),
    );

  it("lists them on the page and names the player", async () => {
    render(<CorrectionsApp serverUrl="https://x.test" storage={store("")} fetch={fetch} />);
    expect(await screen.findByText("Changed on ESPN")).toBeTruthy();
    expect(screen.getByText("Made-up league")).toBeTruthy();
    expect(screen.getByText("Bills D/ST: 9 to 7.")).toBeTruthy();
  });

  it("gives the recap one line for that league and week, and none otherwise", async () => {
    const line = (leagueId: string, week: number) =>
      render(
        <EspnCorrectedLine
          serverUrl="https://x.test"
          token="k"
          fetch={fetch}
          leagueId={leagueId}
          week={week}
        />,
      );
    line("555", 16);
    expect(await screen.findByText(/You still won/)).toBeTruthy();
    cleanup();
    line("999", 16);
    line("555", 3);
    await waitFor(() => expect(screen.queryByText(/ESPN changed/)).toBeNull());
  });
});
