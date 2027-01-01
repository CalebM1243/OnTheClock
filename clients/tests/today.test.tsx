/** Player news (#2875): one of each change, your own first, for either site's league. */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { NewsOut, TodayOut } from "../src/core/api.gen";
import { saveRemembered } from "../src/dashboard/remembered";
import type { LeagueFetch } from "../src/league/load";
import { changeWords } from "../src/site/change-words";
import { loadNews } from "../src/today/load";
import { loadFollowed, NOBODY, standing, type Followed } from "../src/today/mine";
import { shownLines, TodayApp, type TodayProps } from "../src/today/TodayApp";
import { dayTitle, missingWords, nothingSince } from "../src/today/words";
import { FREE, YOURS, type Owners } from "../src/teams/owners";

afterEach(cleanup);

const row = (over: Partial<NewsOut> & { playerId: string }): NewsOut => ({
  day: "2027-01-04",
  espnId: null,
  name: `Player ${over.playerId}`,
  position: "WR",
  team: "DEN",
  known: true,
  facts: [{ kind: "injury", before: null, after: "Out" }],
  ...over,
});

const league = (name: string, owned: Readonly<Record<string, string>>) => ({
  name,
  owners: {
    of: (p: { playerId: string }) => owned[p.playerId] ?? FREE,
    defense: () => null,
  } as Owners,
});

const FOLLOWED: Followed = {
  leagues: [league("Office", { mine: YOURS, taken: "Rivals" }), league("Home", {})],
  listed: new Set(["list"]),
};

const ROWS = [
  row({ playerId: "other" }),
  row({ playerId: "list" }),
  row({ playerId: "mine", facts: [{ kind: "club", before: "NYJ", after: "DAL" }] }),
  row({ playerId: "nobody", known: false }),
  row({ playerId: "taken", known: false, day: "2027-01-03" }),
];

const all = { off: new Set<never>(), mine: false };
const ids = (picked: Parameters<typeof shownLines>[2], followed = FOLLOWED): string[] =>
  shownLines(ROWS, followed, picked).map((l) => l.row.playerId);

describe("whose news stands first", () => {
  it("is newest day first, then yours, your list and the rest", () => {
    expect(ids(all)).toEqual(["mine", "list", "other", "taken"]);
  });

  it("leaves out a player nobody knows, and keeps one somebody has", () => {
    expect(ids(all)).not.toContain("nobody");
    expect(ids(all, NOBODY)).not.toContain("taken");
  });

  it("can show only yours, and turn a kind off", () => {
    expect(ids({ ...all, mine: true })).toEqual(["mine"]);
    expect(ids({ off: new Set(["injury" as const]), mine: false })).toEqual(["mine"]);
  });

  it("puts a team being played before last season's", () => {
    const last = { ...league("Old", { mine: YOURS }), last: true as const };
    const both = { ...FOLLOWED, leagues: [...FOLLOWED.leagues, last] };
    expect(standing(ROWS[2]!, both)).toEqual({ rank: 0, yours: ["Office"], shown: true });
  });

  it("puts an injury before playing time, and the larger swing first", () => {
    const snaps = (playerId: string, before: string, after: string) =>
      row({ playerId, facts: [{ kind: "snaps", before, after }] });
    const rows = [snaps("small", "50", "40"), snaps("big", "20", "69"), row({ playerId: "hurt" })];
    const order = shownLines(rows, FOLLOWED, all).map((l) => l.row.playerId);
    expect(order).toEqual(["hurt", "big", "small"]);
  });

  it("names the league he is yours in", () => {
    expect(standing(ROWS[2]!, FOLLOWED)).toEqual({ rank: 0, yours: ["Office"], shown: true });
  });
});

describe("a finished league before its new draft (#3046)", () => {
  const ID_1 = "100000000000000001";
  const ID_2 = "100000000000000002";
  const ID_3 = "100000000000000003";
  const listed = (leagueId: string, name: string, more: Record<string, unknown>) => ({
    leagueId,
    name,
    teams: 12,
    status: "complete",
    ...more,
  });
  const rosters = (playerId: string, over: string | null) => ({
    week: 1,
    weeksCounted: 0,
    over,
    teams: [{ teamId: "1", label: "A", mine: true, players: [{ playerId, name: "N" }] }],
  });

  async function read(leagues: readonly object[]) {
    const fetch: LeagueFetch = (url) => {
      const path = new URL(url).pathname;
      const body = path.endsWith("/sleeper/users/jo/leagues")
        ? leagues
        : path.endsWith(`/leagues/${ID_1}/trade-league`)
          ? rosters("mine", "The season is over.")
          : path.endsWith(`/leagues/${ID_2}/trade-league`)
            ? rosters("other", null)
            : null;
      const answer = { status: body === null ? 404 : 200, json: () => Promise.resolve(body) };
      return Promise.resolve(answer as Response);
    };
    return loadFollowed(fetch, "https://s", "token", "jo");
  }

  const yoursIn = async (leagues: readonly object[]) => standing(ROWS[2]!, await read(leagues));

  it("says yours last season, until the league's new draft", async () => {
    const old = listed(ID_1, "Office", { lastSeason: true });
    const waiting = listed(ID_3, "Office", { previousLeagueId: ID_1, status: "pre_draft" });
    for (const leagues of [[old], [old, waiting]]) {
      expect(await yoursIn(leagues)).toEqual({
        rank: 0,
        yours: [],
        yoursLast: ["Office"],
        shown: true,
      });
    }
  });

  it("is dropped once the renewed league has drafted", async () => {
    const at = await yoursIn([
      listed(ID_1, "Office", { lastSeason: true }),
      listed(ID_2, "Office", { previousLeagueId: ID_1, status: "in_season" }),
    ]);
    expect(at.rank).toBe(2);
    expect(at.yoursLast).toBeUndefined();
  });
});

describe("the words", () => {
  it.each([
    [{ kind: "injury", before: "Questionable", after: "Out" }, "Now Out, was Questionable."],
    [{ kind: "injury", before: null, after: "Out" }, "Now listed as Out."],
    [{ kind: "injury", before: "Out", after: null }, "No longer listed as Out."],
    [{ kind: "club", before: "NYJ", after: "DAL" }, "Now with the Cowboys, was with the Jets."],
    [{ kind: "club", before: null, after: "DAL" }, "Signed by the Cowboys."],
    [{ kind: "club", before: "NYJ", after: null }, "Without a club, was with the Jets."],
    [
      { kind: "snaps", before: "41", after: "78" },
      "Played 78% of the snaps in his last two games, 41% before.",
    ],
    [{ kind: "depth", before: "3", after: "1" }, "Now 1st WR on the depth chart, was 3rd."],
    [{ kind: "depth", before: null, after: "2" }, "Now 2nd WR on the depth chart."],
    [{ kind: "depth", before: "4", after: null }, "Off the depth chart, was 4th WR."],
    [{ kind: "adds", before: null, after: "1" }, "The most added player today."],
    [{ kind: "adds", before: null, after: "3" }, "One of the most added today."],
  ] as const)("say %o", (change, words) => {
    expect(changeWords(change, "WR")).toBe(words);
  });

  it("name days, the quiet week and what couldn't be read", () => {
    expect(dayTitle("2027-01-04", "2027-01-04")).toBe("Today");
    expect(dayTitle("2027-01-03", "2027-01-04")).toBe("Yesterday");
    expect(dayTitle("2027-01-02", "2027-01-04")).toBe("Saturday, January 2");
    expect(nothingSince("2027-01-05", 7)).toBe("Nothing new since Tuesday.");
    expect(missingWords(["moves", "snaps"])).toBe(
      "Couldn't read club changes or playing time just now.",
    );
  });
});

const answering =
  (news: unknown): LeagueFetch =>
  (url) => {
    const none = { lastRead: null, headlines: [], next: null };
    const body = url.includes("/api/v1/today")
      ? news
      : url.includes("/api/v1/headlines")
        ? none
        : [];
    return Promise.resolve({ status: 200, json: () => Promise.resolve(body) });
  };

function open(news: TodayOut) {
  const data = new Map<string, string>();
  const storage = {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => void data.set(key, value),
    removeItem: (key: string) => void data.delete(key),
  };
  saveRemembered(storage, { token: "key", draftId: null, slots: {} });
  render(
    <TodayApp
      serverUrl="https://x.test"
      storage={storage}
      fetch={answering(news) as TodayProps["fetch"]}
    />,
  );
}

describe("the page", () => {
  it("lists the changes by day, and filters them", async () => {
    const earlier = row({ playerId: "before", day: "2027-01-03" });
    open({ today: "2027-01-04", days: 7, missing: ["adds"], rows: [...ROWS, earlier] });
    await screen.findByRole("heading", { name: "Today" });
    screen.getByRole("heading", { name: "Yesterday" });
    screen.getByText("Couldn't read today's adds just now.");
    screen.getByText("Now with the Cowboys, was with the Jets.");
    fireEvent.click(screen.getByRole("button", { name: "Moves" }));
    expect(screen.queryByText("Now with the Cowboys, was with the Jets.")).toBeNull();
  });

  it("keeps a long day short until the rest are asked for, yours all shown", async () => {
    const many = Array.from({ length: 14 }, (_, n) => row({ playerId: `p${n}` }));
    open({ today: "2027-01-04", days: 7, missing: [], rows: many });
    const more = await screen.findByRole("button", { name: "Changes for 6 more players" });
    expect(screen.queryByText("Player p13")).toBeNull();
    fireEvent.click(more);
    screen.getByText("Player p13");
  });

  it("says when nothing is new", async () => {
    open({ today: "2027-01-05", days: 7, missing: [], rows: [] });
    await screen.findByRole("heading", { name: "No news this week" });
    screen.getByText(/^Nothing new since Tuesday\./);
    // No filters over an empty list.
    expect(screen.queryByRole("group", { name: "Kinds of news" })).toBeNull();
  });

  it("says when the news can't be read", async () => {
    const got = await loadNews(
      () => Promise.resolve({ status: 500, json: () => Promise.resolve({}) }),
      "https://x.test",
      "key",
    );
    expect(got.kind).toBe("problem");
  });
});
