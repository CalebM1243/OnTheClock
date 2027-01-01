import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { NewsOut, PlayoffOdds, TransactionCard } from "../src/core/api.gen";
import type { LeagueFetch } from "../src/league/load";
import { Starters } from "../src/league/Starters";
import { level, nextUp, seasonOf, WeekSide, yourNews } from "../src/league/WeekSide";

afterEach(cleanup);

class Store {
  getItem = (): string | null => null;
  setItem = (): void => undefined;
  removeItem = (): void => undefined;
}

/** Answers by the last part of the address. */
const fake =
  (answers: Record<string, { status: number; body: unknown }>): LeagueFetch =>
  (url: string) => {
    const end = new URL(url).pathname.split("/").at(-1) ?? "";
    const { status, body } = answers[end] ?? { status: 404, body: {} };
    return Promise.resolve({ status, json: () => Promise.resolve(body) });
  };

const row = (name: string, day: string, kind: "injury" | "adds" = "injury"): NewsOut => ({
  playerId: name,
  espnId: null,
  name,
  position: "WR",
  team: "KC",
  day,
  known: true,
  facts: [{ kind, before: null, after: "Questionable" }],
});

describe("news of your players", () => {
  it("is the newest three of yours, without an injury a job already names", () => {
    const rows = [
      row("Old", "2026-12-20"),
      row("Theirs", "2026-12-28"),
      row("Named", "2026-12-28"),
      row("A", "2026-12-27"),
      row("B", "2026-12-26"),
      row("C", "2026-12-25"),
    ];
    const found = yourNews(rows, (r) => r.name !== "Theirs", new Set(["Named"]));
    expect(found.map((r) => r.name)).toEqual(["A", "B", "C"]);
  });
});

describe("the columns", () => {
  const card = (bottom: number): HTMLElement => {
    const el = document.createElement("section");
    el.getBoundingClientRect = () => ({ bottom }) as DOMRect;
    return el;
  };

  it("stops at the first card that would end far past the other one", () => {
    const cards = document.createElement("div");
    cards.append(card(600), card(900), card(650));
    level(cards, card(500));
    expect([...cards.children].map((c) => (c as HTMLElement).hidden)).toEqual([false, true, true]);
    level(cards, card(800));
    expect([...cards.children].map((c) => (c as HTMLElement).hidden)).toEqual([
      false,
      false,
      false,
    ]);
  });
});

const last = 5;
const ODDS = {
  weeks: [1, 2, 3, 4, last],
  teams: [{ team: 3, playoffs: [0.5, 0.5, 0.6, 0.7, 0.82], title: [], places: [] }],
  swings: [],
  teamNames: { "3": "Mine", "5": "Them" },
  mine: 3,
  playoffTeams: 6,
  regularWeeks: last + 3,
  ahead: [{ week: last + 2, team: 3, opponent: 5, chance: 0.54 }],
} as unknown as PlayoffOdds;
const stand = (team: number, wins: number) => ({
  team,
  wins,
  losses: last - wins,
  ties: 0,
  pointsFor: 500,
});
const CARD = {
  mine: 3,
  luck: { teams: [stand(3, 4), stand(5, 3)] },
  teamNames: {},
  moves: [],
  teams: [],
  weeksGraded: last,
} as unknown as TransactionCard;
const MINE = { players: [{ playerId: "1", name: "Mine One" }] };
const LEAGUE = {
  week: 6,
  weeksCounted: 5,
  teams: [{ teamId: "3", label: "Mine", mine: true, players: MINE.players }],
};
const NEWS = {
  today: "2026-12-29",
  days: 7,
  missing: [],
  rows: [{ ...row("x", "2026-12-28"), ...MINE.players[0] }],
};

const ALL = {
  today: { status: 200, body: NEWS },
  "trade-league": { status: 200, body: LEAGUE },
  "playoff-odds": { status: 200, body: ODDS },
  transactions: { status: 200, body: CARD },
};

function side(fetch: LeagueFetch, onOpen = vi.fn()) {
  render(
    <WeekSide
      serverUrl="https://x.test"
      fetch={fetch}
      token="k"
      platform="sleeper"
      storage={new Store()}
      leagueId="1"
      username="me"
      now={() => Date.parse("2026-12-29T12:00:00Z")}
      week={last + 1}
      survival={false}
      inJobs={new Set()}
      onOpen={onOpen}
    />,
  );
  return onOpen;
}

const titles = (): string[] =>
  [...document.querySelectorAll(".otl-later h2")].map((h) => h.textContent ?? "");

describe("the cards under the starters", () => {
  it("come in order and lead to their pages", async () => {
    const opened = side(fake(ALL));
    await waitFor(() =>
      expect(titles()).toEqual(["News of your players", "Next up", "Your place"]),
    );
    expect(screen.getByRole("link", { name: "All news" }).getAttribute("href")).toBe(
      "/app/today/?only=mine",
    );
    for (const name of ["Weeks ahead", "Standings", "Playoff odds"]) {
      fireEvent.click(screen.getByRole("button", { name }));
    }
    expect(opened.mock.calls.flat()).toEqual(["weeks-ahead", "standings", "odds"]);
  });

  it("leaves out the ones whose read fails", async () => {
    side(
      fake({ ...ALL, today: { status: 500, body: {} }, "playoff-odds": { status: 500, body: {} } }),
    );
    await waitFor(() => expect(titles()).toEqual(["Your place"]));
    expect(screen.queryByRole("button", { name: "Playoff odds" })).toBeNull();
  });

  it("is empty while the reads are slow, and when none has anything to say", async () => {
    side((() => new Promise(() => undefined)) as unknown as LeagueFetch);
    expect(titles()).toEqual([]);
    cleanup();
    const none = fake({
      today: { status: 200, body: { ...NEWS, rows: [] } },
      "trade-league": { status: 200, body: LEAGUE },
      "playoff-odds": { status: 409, body: {} },
      transactions: { status: 409, body: {} },
    });
    side(none);
    await new Promise((done) => setTimeout(done, 20));
    expect(titles()).toEqual([]);
  });

  it("says nothing about next week once no game is listed", () => {
    const season = seasonOf({
      odds: { kind: "ok", odds: ODDS },
      card: { kind: "ok", card: CARD },
    } as never);
    expect(season && nextUp(season, last + 5)).toBeNull();
  });
});

describe("named rows", () => {
  it("say each starter's name, game and points", () => {
    render(
      <Starters
        kept={false}
        rows
        onOpen={() => undefined}
        lineup={
          {
            changes: [],
            holes: [{ slot: "K", player: null, fix: null, reason: "empty" }],
            startersKnown: true,
            best: [
              {
                slot: "RB",
                player: {
                  playerId: "1",
                  name: "Some Back",
                  position: "RB",
                  team: "KC",
                  injury: null,
                  projected: 11.25,
                  counted: null,
                  low: 3,
                  high: 20,
                  kickoff: "2027-01-03T18:00:00Z",
                },
              },
              { slot: "K", player: null },
            ],
            pointsBest: 11.3,
            pointsSet: 11.3,
          } as never
        }
      />,
    );
    const rows = [...document.querySelectorAll(".otl-named li")].map((li) => li.textContent ?? "");
    expect(rows[0]).toMatch(/Some Back.*RB · KC.*(Sun|Sat|Mon) .*11\.[23]/);
    expect(rows[1]).toBe("Empty slot");
  });
});
