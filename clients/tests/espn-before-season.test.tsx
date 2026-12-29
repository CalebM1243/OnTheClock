/** An ESPN league that has sent only its draft part is listed and opens before the season
 * (issue #2376). */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { TextStore } from "../src/dashboard/remembered";
import { LeagueApp } from "../src/league/LeagueApp";
import { LeagueChooser } from "../src/league/LeagueChooser";
import { joinEspnLists, loadListedEspn } from "../src/league/espn-listed";
import type { LeagueFetch } from "../src/league/load";

afterEach(cleanup);

const NOW = Date.parse("2026-08-10T12:00:00Z");
const DRAFT = Date.parse("2026-08-30T23:00:00Z");

const coming = (leagueId: string, extra: Record<string, unknown> = {}) => ({
  leagueId,
  name: "Office Legends",
  season: 2026,
  teams: 10,
  draftDate: DRAFT,
  drafted: false,
  readAgeSeconds: 3600,
  ...extra,
});

const weekly = (leagueId: string, extra: Record<string, unknown> = {}) => ({
  leagueId,
  name: "Old Guard",
  season: 2025,
  readAt: "2026-01-05T00:00:00Z",
  teams: 12,
  slots: {},
  pictures: {},
  guillotine: false,
  leagueKind: null,
  drafted: true,
  seasonOver: true,
  ...extra,
});

type Answer = readonly [number, unknown];

function server(kept: Answer, practice: Answer) {
  const asked: string[] = [];
  const fetch: LeagueFetch = (url) => {
    asked.push(url);
    const [status, body] = url.endsWith("/api/v1/practice/espn-leagues")
      ? practice
      : url.endsWith("/api/v1/espn/leagues")
        ? kept
        : [404, {}];
    return Promise.resolve({ status, json: () => Promise.resolve(body) });
  };
  return { fetch, asked };
}

const listed = async (kept: Answer, practice: Answer, shown: string | null = null) =>
  loadListedEspn(server(kept, practice).fetch, "https://x.test", "key", { shown });

describe("joining the two lists", () => {
  it("adds a league that has only the draft part, and dates it", () => {
    const [league] = joinEspnLists([], [coming("77")], NOW);
    expect(league).toMatchObject({
      leagueId: "77",
      name: "Office Legends",
      drafted: false,
      seasonOver: false,
      draftAt: DRAFT,
      readAt: new Date(NOW - 3_600_000).toISOString(),
    });
  });

  it("lets the newer season win over last season's weekly part", () => {
    const [league, ...more] = joinEspnLists([weekly("77")], [coming("77")], NOW);
    expect(more).toEqual([]);
    expect(league).toMatchObject({ season: 2026, drafted: false, seasonOver: false });
  });

  it("leaves a finished league with no new season, and two leagues with a part each", () => {
    expect(joinEspnLists([weekly("77")], [], NOW)).toEqual([weekly("77")]);
    const both = joinEspnLists([weekly("77")], [coming("88")], NOW);
    expect(both.map((l) => l.leagueId)).toEqual(["77", "88"]);
  });

  it("shows one row once the weekly part arrives", () => {
    const now = weekly("77", { season: 2026, seasonOver: false, drafted: false });
    const rows = joinEspnLists([now], [coming("77")], NOW);
    expect(rows).toHaveLength(1);
    expect(rows[0]).toMatchObject({ name: "Old Guard", draftAt: DRAFT });
  });

  it("keeps a league that drafted and was read lately with no week (#2435)", () => {
    const [league] = joinEspnLists([], [coming("77", { drafted: true })], NOW);
    expect(league).toMatchObject({ leagueId: "77", drafted: true, noWeek: true });
  });

  it("adds nothing from an old copy of a drafted league: its week has only run out", () => {
    const old = coming("77", { drafted: true, readAgeSeconds: 8 * 24 * 3600 });
    expect(joinEspnLists([], [old], NOW)).toEqual([]);
  });
});

describe("one list failing", () => {
  it("keeps what the other knows", async () => {
    const practiceOnly = await listed([500, {}], [200, [coming("77")]]);
    expect(practiceOnly.kind === "ok" && practiceOnly.leagues).toHaveLength(1);
    const weeklyOnly = await listed([200, [weekly("77")]], [500, {}]);
    expect(weeklyOnly.kind === "ok" && weeklyOnly.leagues).toHaveLength(1);
  });

  it("says so rather than leave out the league on screen, or show nothing", async () => {
    expect((await listed([500, {}], [200, [coming("77")]], "99")).kind).toBe("problem");
    expect((await listed([500, {}], [200, []])).kind).toBe("problem");
  });

  it("reads only the weekly list when it settles the league on screen", async () => {
    const kept = weekly("77", { season: 2026, seasonOver: false });
    const { fetch, asked } = server([200, [kept]], [200, []]);
    await loadListedEspn(fetch, "https://x.test", "key", { shown: "77", quick: true });
    expect(asked).toEqual(["https://x.test/api/v1/espn/leagues"]);
  });
});

class Store implements TextStore {
  readonly data = new Map<string, string>([
    ["ontheclock.dashboard.v1", JSON.stringify({ token: "league-token-0123456789" })],
    ["ontheclock.league.platform.v1", "espn"],
  ]);
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

const open = (fetch: LeagueFetch) =>
  render(
    <LeagueApp serverUrl="https://x.test" storage={new Store()} fetch={fetch} now={() => NOW} />,
  );

describe("the League page before the season", () => {
  it("lists the league by name with its draft, and never says to get the extension", async () => {
    open(server([200, []], [200, [coming("77")]]).fetch);
    await waitFor(() => expect(screen.getAllByText(/Office Legends/).length).toBeGreaterThan(0));
    await waitFor(() => expect(screen.getAllByText("Your draft").length).toBeGreaterThan(0));
    expect(document.body.textContent).not.toContain("No ESPN league yet");
  });

  it("dates the league in the chooser", async () => {
    const chosen = vi.fn();
    render(
      <LeagueChooser
        serverUrl="https://x.test"
        storage={new Store()}
        fetch={server([200, []], [200, [coming("77"), coming("88", { draftDate: null })]]).fetch}
        token="league-token-0123456789"
        onKey={vi.fn()}
        platform="espn"
        onPlatform={vi.fn()}
        choice={null}
        onSleeper={vi.fn()}
        onEspn={chosen}
        onYahoo={vi.fn()}
        now={() => NOW}
      />,
    );
    await waitFor(() => expect(screen.getByText(/^Draft August 30, /)).toBeTruthy());
    expect(screen.getByText("No draft date yet")).toBeTruthy();
    fireEvent.click(screen.getAllByRole("button", { name: /Office Legends/ })[0] as HTMLElement);
    expect(chosen).toHaveBeenCalledWith("77");
  });

  it("says week 1 isn't open for a drafted league with no week, never that it is old", async () => {
    open(server([200, []], [200, [coming("77", { drafted: true })]]).fetch);
    expect(await screen.findByRole("heading", { name: "Week 1 isn't open yet" })).toBeTruthy();
    expect(document.body.textContent).not.toContain("too old");
  });

  it("says there is no league only when both lists are empty", async () => {
    open(server([200, []], [200, []]).fetch);
    await waitFor(() => expect(screen.getAllByRole("button").length).toBeGreaterThan(0));
    await waitFor(() => expect(document.body.textContent).toContain("extension"));
    expect(document.body.textContent).not.toContain("Office Legends");
  });
});
