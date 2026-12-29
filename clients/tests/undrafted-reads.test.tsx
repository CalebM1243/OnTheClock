/** A league that hasn't drafted is kept for weeks (issue #997): what the extension says,
 * what the pages say about an old read, and what they say about one that ran out. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeAll, describe, expect, it } from "vitest";

import { draftedOf, waiverSnapshot } from "../src/core/espn-waivers";
import { readScouting, type ReadJson } from "../src/extension/espn-scouting";
import type { TextStore } from "../src/dashboard/remembered";
import { LeagueApp } from "../src/league/LeagueApp";
import { ESPN_EXPIRED, failure, oldReadText, type LeagueFetch } from "../src/league/load";
import { loadTradeLeague } from "../src/league/trade-load";
import { loadScouting } from "../src/scouting/load";
import { leagueCode } from "./league-code";

beforeAll(leagueCode);

afterEach(cleanup);

const ANN = "{11111111-1111-4111-8111-111111111111}";
const DAY = 24 * 3600 * 1000;
const NOW = Date.parse("2027-08-20T12:00:00Z");
const TOKEN = "league-token-0123456789";
const iso = (daysAgo: number): string => new Date(NOW - daysAgo * DAY).toISOString();

describe("oldReadText", () => {
  it("says nothing for a read of the last week", () => {
    expect(oldReadText(iso(0), NOW)).toBe("");
    expect(oldReadText(iso(6.9), NOW)).toBe("");
    expect(oldReadText(null, NOW)).toBe("");
    expect(oldReadText("not a time", NOW)).toBe("");
  });

  it("counts the days of an older read and says what to do", () => {
    expect(oldReadText(iso(9), NOW)).toBe(
      "Last read on ESPN 9 days ago. Open the league on your computer to refresh it.",
    );
    expect(oldReadText(iso(44.5), NOW)).toContain("44 days ago");
  });

  it("asks for next season's league once a season is over (#1616)", () => {
    expect(oldReadText(iso(6), NOW, 2026)).toBe("");
    expect(oldReadText(iso(60), NOW, 2026)).toBe(
      "Renewed for 2027? Open the new season on ESPN on your computer, and it is here too.",
    );
  });
});

describe("what a 410 means", () => {
  it("is an expired read, not a missing one", () => {
    expect(failure(410, TOKEN, "never read")).toEqual({ kind: "stale", message: ESPN_EXPIRED });
    expect(failure(404, TOKEN, "never read")).toEqual({ kind: "problem", message: "never read" });
    expect(ESPN_EXPIRED).toContain("expired");
  });

  it("is told apart on the trades pages", async () => {
    const reply = (status: number) => () =>
      Promise.resolve({ status, json: () => Promise.resolve({}) });
    const gone = await loadTradeLeague(reply(410), "https://x.test", "k", "espn", "111", null);
    const never = await loadTradeLeague(reply(404), "https://x.test", "k", "espn", "111", null);
    expect(gone).toEqual({ kind: "problem", message: ESPN_EXPIRED });
    expect(never).toMatchObject({ kind: "problem" });
    expect(never).not.toEqual(gone);
  });

  it("is told apart on the scouting page", async () => {
    const reply = (status: number) => () =>
      Promise.resolve({ status, json: () => Promise.resolve({}) });
    const gone = await loadScouting(reply(410), "https://x.test", "k", "1111", 1000, "espn");
    const never = await loadScouting(reply(404), "https://x.test", "k", "1111", 1000, "espn");
    expect(gone).toMatchObject({
      kind: "problem",
      message: expect.stringContaining("a fresh look"),
    });
    expect(never).toMatchObject({
      kind: "problem",
      message: expect.stringContaining("haven't read"),
    });
  });
});

describe("what the extension says about the draft", () => {
  it("reads ESPN's draftDetail, and null when it doesn't say", () => {
    expect(draftedOf({ draftDetail: { drafted: false } })).toBe(false);
    expect(draftedOf({ draftDetail: { drafted: true } })).toBe(true);
    expect(draftedOf({ draftDetail: {} })).toBeNull();
    expect(draftedOf({ draftDetail: { drafted: "yes" } })).toBeNull();
    expect(draftedOf({})).toBeNull();
    expect(draftedOf(null)).toBeNull();
  });

  it("sends it with the waivers read", () => {
    const league = {
      scoringPeriodId: 1,
      draftDetail: { drafted: false },
      settings: {},
      teams: [{ id: 1, roster: { entries: [] } }],
      status: {},
    };
    const made = waiverSnapshot(league, {}, 1, 2027);
    expect("snapshot" in made && made.snapshot.drafted).toBe(false);
  });

  it("sends it with the scouting read", async () => {
    for (const drafted of [false, true]) {
      const league = {
        id: 1111,
        seasonId: 2027,
        status: { previousSeasons: [] },
        draftDetail: { drafted, picks: [] },
        teams: [{ id: 1, name: "A", primaryOwner: ANN, owners: [ANN] }],
      };
      const read: ReadJson = () => Promise.resolve(league);
      const digest = (text: string) =>
        Promise.resolve(`h${text.length}${text.slice(-6)}`.padEnd(40, "0"));
      const made = await readScouting({ leagueId: "1111", season: 2027 }, read, digest);
      expect("snapshot" in made && made.snapshot.drafted).toBe(drafted);
    }
  });
});

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

const answer = (status: number, body: unknown = {}) => ({
  status,
  json: () => Promise.resolve(body),
});

describe("the ESPN bar on a phone", () => {
  function open(readAt: string) {
    const store = new Store();
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    const fetch: LeagueFetch = (url) =>
      Promise.resolve(
        url.endsWith("/api/v1/espn/leagues")
          ? answer(200, [{ leagueId: "1249989", season: 2027, readAt }])
          : answer(409, { detail: "This league was last read on ESPN before its draft" }),
      );
    render(<LeagueApp serverUrl="https://x.test" storage={store} fetch={fetch} now={() => NOW} />);
    fireEvent.click(screen.getByRole("button", { name: /^ESPN/ }));
  }

  it("shows how old a read from before the draft is, in the bar and the chooser", async () => {
    open(iso(9));
    await waitFor(() => expect(screen.getAllByText(/Last read on ESPN 9 days ago/).length).toBe(1));
    fireEvent.click(screen.getByRole("button", { name: "Switch league" }));
    await waitFor(() => expect(screen.getAllByText(/Last read on ESPN 9 days ago/).length).toBe(2));
  });

  it("shows no age line for a fresh read", async () => {
    open(iso(1));
    await screen.findByText("League 1249989 (2027)");
    expect(screen.queryByText(/Last read on ESPN/)).toBeNull();
  });
});
