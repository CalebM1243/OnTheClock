/** The finished leagues on "Your leagues" (issue #1540). */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { TextStore } from "../src/dashboard/remembered";
import { AllLeagues, forgetWeeks, type AllLeaguesProps } from "../src/league/AllLeagues";
import { COUNT_KEY } from "../src/league/league-count";
import { saveChoice } from "../src/league/load";

const NOW = Date.parse("2028-01-05T18:00:00Z");
const id = (n: number): string => `11802083715313500${10 + n}`;

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem = (key: string): string | null => this.data.get(key) ?? null;
  setItem = (key: string, value: string): void => void this.data.set(key, value);
}

type Reply = readonly [status: number, body?: unknown];
interface League {
  readonly name: string;
  readonly site?: "sleeper" | "espn" | "yahoo";
  readonly listed?: Record<string, unknown>;
  readonly odds?: Reply;
  readonly story?: unknown;
}

const row = (team: number, state: string, outRound: string | null = null) => ({
  team,
  state,
  outRound,
});

/** You are team 1 of three; `mine` is how it ended for you. */
function odds(mine: "champion" | "final" | "missed", more: object = {}): Reply {
  const rows = {
    champion: [row(1, "champion"), row(2, "out", "final"), row(3, "out")],
    final: [row(2, "champion"), row(1, "out", "final"), row(3, "out")],
    missed: [row(2, "champion"), row(3, "out", "final"), row(1, "out")],
  };
  return [
    200,
    {
      weeks: [14],
      teams: [],
      swings: [],
      playoffTeams: 2,
      mine: 1,
      teamNames: { "1": "Casey's Crew", "2": "Quinn's Team" },
      bracket: { round: "done", teams: rows[mine] },
      ...more,
    },
  ];
}

const over = (name: string, answer: Reply = odds("final"), more: Partial<League> = {}): League => ({
  name,
  odds: answer,
  ...more,
  listed: { status: "complete", seasonOver: true, ...more.listed },
});

function server(leagues: Readonly<Record<string, League>>) {
  const urls: string[] = [];
  const list = (site: string): Record<string, unknown>[] =>
    Object.entries(leagues)
      .filter(([, l]) => (l.site ?? "sleeper") === site)
      .map(([leagueId, l]) => ({
        leagueId,
        name: l.name,
        teams: 12,
        season: "2027",
        previousLeagueId: null,
        draftStart: null,
        drafted: true,
        readAt: "2028-01-04T19:00:00Z",
        ...l.listed,
      }));
  const reply = (url: string): Reply => {
    if (/\/users\/[^/]+\/leagues/.test(url)) return [200, list("sleeper")];
    if (url.endsWith("/api/v1/espn/leagues")) return [200, list("espn")];
    if (url.endsWith("/api/v1/yahoo/leagues")) return [200, list("yahoo")];
    const one = /\/leagues\/([^/]+)\/([a-z-]+)/.exec(url);
    const league = one === null ? undefined : leagues[one[1] as string];
    if (one?.[2] === "playoff-odds") return league?.odds ?? [404];
    if (one?.[2] === "story" && league?.story !== undefined) return [200, league.story];
    return [404];
  };
  return {
    urls,
    odds: () => urls.filter((url) => url.includes("/playoff-odds")).length,
    fetch: (url: string) => {
      urls.push(url);
      const [status, body] = reply(url);
      return Promise.resolve({ status, json: () => Promise.resolve(body ?? {}) });
    },
  };
}

let stored: Store;

function open(at: ReturnType<typeof server>, now = NOW) {
  const store = new Store();
  stored = store;
  saveChoice(store, { leagueId: id(1), username: "me", name: "" });
  const onOpen = vi.fn();
  render(
    <AllLeagues
      serverUrl="https://x.test"
      storage={store}
      fetch={at.fetch}
      token="league-token-0123456789"
      now={() => now}
      chooser={{} as AllLeaguesProps["chooser"]}
      onOpen={onOpen}
    />,
  );
  return onOpen;
}

const outside = (): HTMLElement[] =>
  [...document.querySelectorAll<HTMLElement>(".ola-card:not(.ola-last)")].filter(
    (card) => card.closest("details") === null,
  );
const names = (): string[] => outside().map((c) => c.querySelector("h2")?.textContent ?? "");
const said = (name: string): string => {
  const card = outside().find((c) => c.querySelector("h2")?.textContent === name);
  return (card?.textContent ?? "").replace(/\s+/g, " ").trim();
};
const sum = (): string => document.querySelector(".ola-sum")?.textContent ?? "";

beforeEach(forgetWeeks);
afterEach(cleanup);

describe("every league over", () => {
  it("says in spring that last season's aren't renewed yet (#1617)", async () => {
    const last = { listed: { status: "complete", season: "2027", lastSeason: true } };
    open(server({ [id(1)]: over("Office", odds("champion"), last) }));
    await waitFor(() => expect(sum()).toBe("Not renewed for 2028 yet. Here is last season."));
  });

  it("opens each one as a card with its end, titles first and then by name", async () => {
    const at = server({
      [id(1)]: over("Work", odds("missed")),
      [id(2)]: over("Office", odds("champion")),
      "1754691": over("unnamed", odds("final"), {
        site: "espn",
        listed: { season: 2027, name: null },
      }),
    });
    const onOpen = open(at);
    await waitFor(() => expect(names()).toEqual(["Office", "ESPN league 1754691", "Work"]));
    expect(sum()).toBe("Your seasons are over. See how each one ended.");
    expect(document.querySelector("details.ola-ended")).toBeNull();
    expect(said("Office")).toBe("OfficeSleeperYou won the titleYearbook");
    expect(said("ESPN league 1754691")).toBe(
      "ESPN league 1754691ESPNOut in the finalQuinn's Team wonYearbook",
    );
    expect(said("Work")).toBe("WorkSleeperMissed the playoffsQuinn's Team wonYearbook");
    fireEvent.click(screen.getByRole("button", { name: "Work" }));
    expect(onOpen).toHaveBeenCalledWith(expect.objectContaining({ leagueId: id(1) }));
    // The next visit still opens on them.
    expect(JSON.parse(stored.getItem(COUNT_KEY) ?? "null")).toMatchObject({ n: 3 });
  });

  it("doesn't move the cards once the person has touched the page", async () => {
    const at = server({ [id(1)]: over("A"), [id(2)]: over("B", odds("champion")) });
    open(at);
    await waitFor(() => expect(names()).toEqual(["A", "B"]));
    fireEvent.pointerDown(document.body);
    await waitFor(() => expect(said("B")).toContain("You won the titleYearbook"));
    expect(names()).toEqual(["A", "B"]);
  });

  it("shows only the name when the end can't be read, and asks again next visit", async () => {
    const at = server({ [id(1)]: over("Lost", [500]), [id(2)]: over("Read") });
    open(at);
    await waitFor(() => expect(said("Read")).toContain("Out in the final"));
    expect(said("Lost")).toBe("LostSleeper");
    await waitFor(() => expect(document.querySelector(".ola-end:empty")).toBeNull());
    cleanup();
    open(at);
    await waitFor(() => expect(at.odds()).toBe(3)); // only the lost one
  });

  it("keeps an answer for the day", async () => {
    const at = server({ [id(1)]: over("Yard") });
    open(at);
    await waitFor(() => expect(said("Yard")).toContain("Quinn's Team won"));
    expect(sum()).toBe("Your season is over. See how it ended.");
    cleanup();
    open(at, NOW + 23 * 3600_000);
    await waitFor(() => expect(said("Yard")).toContain("Quinn's Team won"));
    expect(at.odds()).toBe(1);
    cleanup();
    open(at, NOW + 25 * 3600_000);
    await waitFor(() => expect(at.odds()).toBe(2));
  });

  it("says who won where your team isn't known", async () => {
    open(server({ [id(1)]: over("Seen", odds("final", { mine: null })) }));
    await waitFor(() => expect(said("Seen")).toBe("SeenSleeperQuinn's Team wonYearbook"));
  });

  it("reads ten at most by itself", async () => {
    const many: Record<string, League> = {};
    for (let i = 10; i < 22; i++) many[id(i)] = over(`L${i}`);
    const at = server(many);
    open(at);
    await waitFor(() => expect(said("L19")).toContain("Out in the final"));
    expect(names()).toHaveLength(12);
    expect(at.odds()).toBe(10);
    expect(said("L20")).toBe("L20Sleeper");
  });
});

describe("a league still to be played", () => {
  it("keeps the finished ones folded and unread while one is going on", async () => {
    const at = server({
      [id(1)]: { name: "Going", listed: { status: "in_season" } },
      [id(2)]: over("Done", odds("champion")),
    });
    open(at);
    const fold = (await screen.findByText("1 finished league")).closest("details");
    expect(fold?.hasAttribute("open")).toBe(false);
    expect(names()).toEqual(["Going"]);
    expect(at.odds()).toBe(0);
  });

  it("folds last year's league once this year's is listed", async () => {
    const at = server({
      [id(1)]: over("Office", odds("champion")),
      [id(2)]: { name: "Office", listed: { status: "pre_draft", season: "2028" } },
      [id(3)]: over("Work"),
    });
    open(at);
    await waitFor(() => expect(said("Work")).toContain("Out in the final"));
    expect(names().sort()).toEqual(["Office", "Work"]);
    expect(said("Office")).toContain("Hasn't drafted yet");
    expect(sum()).toBe("");
    const fold = screen.getByText("1 finished league").closest("details") as HTMLElement;
    expect(within(fold).getAllByRole("button", { hidden: true })).toHaveLength(1);
    expect(at.odds()).toBe(1);
  });
});
