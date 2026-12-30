/** The news line on This week (#2875): there when your players have news, gone otherwise. */
import { cleanup, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { NewsOut } from "../src/core/api.gen";
import type { LeagueFetch } from "../src/league/load";
import { countYours, NewsLine } from "../src/league/NewsLine";
import { SAME_VISIT_MS, sinceLastVisit } from "../src/today/seen";

afterEach(cleanup);

const row = (playerId: string, over: Partial<NewsOut> = {}): NewsOut => ({
  day: "2027-01-04",
  playerId,
  espnId: null,
  name: `Player ${playerId}`,
  position: "WR",
  team: "DEN",
  known: true,
  facts: [{ kind: "injury", before: null, after: "Out" }],
  ...over,
});

const store = () => {
  const kept = new Map<string, string>();
  return {
    getItem: (k: string) => kept.get(k) ?? null,
    setItem: (k: string, v: string) => void kept.set(k, v),
  };
};

describe("since the last visit", () => {
  it("counts from nothing on the first visit, then only what is new", () => {
    const storage = store();
    expect(sinceLastVisit(storage, "l", [row("a")], 0)).toEqual([]);
    const later = SAME_VISIT_MS * 2;
    const both = [row("a"), row("b")];
    expect(sinceLastVisit(storage, "l", both, later).map((r) => r.playerId)).toEqual(["b"]);
    // A reload is the same visit; the next one has seen it.
    expect(sinceLastVisit(storage, "l", both, later + 1000)).toHaveLength(1);
    expect(sinceLastVisit(storage, "l", both, later + SAME_VISIT_MS * 2)).toEqual([]);
  });

  it("does not count a player who stays among the most added", () => {
    const storage = store();
    const added = (day: string, place: string) =>
      row("a", { day, facts: [{ kind: "adds", before: null, after: place }] });
    sinceLastVisit(storage, "l", [added("2027-01-04", "1")], 0);
    const next = [added("2027-01-05", "3")];
    expect(sinceLastVisit(storage, "l", next, SAME_VISIT_MS * 2)).toEqual([]);
  });

  it("starts over from a stored value it can't read", () => {
    const storage = store();
    storage.setItem("otc.news-seen.l", "{nonsense");
    expect(sinceLastVisit(storage, "l", [row("a")], 0)).toEqual([]);
  });
});

describe("the count", () => {
  it("is yours only, and leaves out an injury a job already shows", () => {
    const rows = [
      row("a"),
      row("b", {
        facts: [
          { kind: "injury", before: null, after: "Out" },
          { kind: "adds", before: null, after: "1" },
        ],
      }),
      row("c"),
    ];
    const yours = (r: NewsOut) => r.playerId !== "c";
    expect(countYours(rows, yours, new Set())).toBe(3);
    expect(countYours(rows, yours, new Set(["Player b"]))).toBe(2);
  });
});

const answer = (body: unknown, status = 200) => ({ status, json: () => Promise.resolve(body) });

const server =
  (rows: readonly NewsOut[]): LeagueFetch =>
  (url: string) =>
    Promise.resolve(
      url.includes("/api/v1/today")
        ? answer({ today: "2027-01-04", days: 7, rows, missing: [] })
        : answer({
            week: 5,
            weeksCounted: 4,
            teams: [
              {
                teamId: "1",
                mine: true,
                label: "Me",
                players: [{ playerId: "a", name: "Player a", position: "WR", team: "DEN" }],
              },
            ],
          }),
    );

const line = (fetch: LeagueFetch, storage = store(), now = 0, starters: readonly string[] = []) => (
  <NewsLine
    {...{ fetch, storage }}
    serverUrl=""
    token="t"
    platform="sleeper"
    leagueId="1"
    username="me"
    inJobs={new Set<string>()}
    starters={starters}
    now={() => now}
  />
);

describe("the line", () => {
  it("opens Player news at your own", async () => {
    const storage = store();
    sinceLastVisit(storage, "sleeper.1", [], 0);
    render(line(server([row("a"), row("z")]), storage, SAME_VISIT_MS * 2));
    const link = await screen.findByRole("link", { name: "1 change for your players" });
    expect(link.getAttribute("href")).toBe("/app/today/?only=mine");
  });

  it("is not there on a first visit, or when the news can't be read", async () => {
    const storage = store();
    render(line(server([row("a")]), storage));
    await waitFor(() => expect(storage.getItem("otc.news-seen.sleeper.1")).not.toBeNull());
    cleanup();
    render(line(() => Promise.resolve(answer({}, 503))));
    await new Promise((done) => setTimeout(done, 10));
    expect(screen.queryByRole("link")).toBeNull();
  });
});
