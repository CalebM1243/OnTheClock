/** Winter in a league that keeps players (#3196): whom to keep, or what the roster is worth. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { DynastyRosterOut } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import { LeagueApp } from "../src/league/LeagueApp";
import { ESPN_CHOICE_KEY, saveChoice, savePlatform, type LeagueFetch } from "../src/league/load";
import { nextThings } from "../src/league/off-season-facts";
import { OffSeason } from "../src/league/OffSeason";
import { mineFor, saveMine, takeMine } from "../src/site/keepers-mine";
import { espnKindKey, rememberKind } from "../src/site/league-kind";
import { startOn } from "./more-tabs";

afterEach(() => {
  cleanup();
  localStorage.clear();
});

const LEAGUE = "1180208371531350016";

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

const man = (n: number, value: number | null) => ({
  playerId: `${n}`,
  name: `Player ${n}`,
  position: "RB",
  team: "KC",
  age: 24,
  value,
});
const ROSTER: DynastyRosterOut = {
  format: "1qb",
  players: [man(1, 900), man(2, null), man(3, 4100), man(4, 2000), man(5, 1500)],
  rank: 2,
  teams: 12,
  total: 8500,
};

/** The League page of a finished Sleeper league; `roster`: what its values answer. */
function open(kind: string | null, roster?: object, status = "complete") {
  const store = new Store();
  saveChoice(store, { leagueId: LEAGUE, username: "me", name: "Office" });
  store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: "league-token-0123456789" }));
  const asked: string[] = [];
  const reply = (code: number, body: unknown = {}) =>
    Promise.resolve({ status: code, json: () => Promise.resolve(body) });
  const fetch: LeagueFetch = (url) => {
    asked.push(url);
    if (url.includes("/format"))
      return reply(200, { status, name: "Office", draftId: "55", leagueKind: kind });
    if (url.includes("/dynasty-roster")) return roster ? reply(200, roster) : reply(503);
    return reply(503);
  };
  render(
    <LeagueApp
      serverUrl="https://x.test"
      storage={store}
      fetch={fetch}
      now={() => Date.parse("2027-01-20T12:00:00Z")}
      tabHistory={startOn("week")}
    />,
  );
  return { asked, store };
}

const headings = (): string[] =>
  screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent ?? "");
const kickoff = () => screen.findByRole("heading", { name: /weeks to kickoff/ });
const row = (name: RegExp) => screen.queryByRole("link", { name });

describe("a finished league that keeps players", () => {
  it("asks a keeper league whom to keep, right under how the season ended", async () => {
    const { asked } = open("keeper");
    const go = await screen.findByRole("link", { name: "Choose my keepers" });
    expect(go.getAttribute("href")).toBe("/app/keepers/#fill");
    expect(headings().slice(0, 2)).toEqual(["This season is over", "Who to keep"]);
    expect(row(/Practice draft/)).not.toBeNull();
    expect(asked.some((url) => url.includes("dynasty-roster"))).toBe(false);
  });

  it("names the keepers already worked out, and leaves them for practice", async () => {
    const pick = (name: string) => ({ player: name, name, position: "RB", round: 3 });
    saveMine(`sleeper:${LEAGUE}`, ["Ann", "Bo", "Cy"].map(pick));
    open("keeper");
    await screen.findByText("Your last answer from Keepers: Ann, Bo and Cy.");
    expect(screen.getByRole("link", { name: "Look again" })).toBeTruthy();
    expect(takeMine(`sleeper:${LEAGUE}`)).toHaveLength(3);
    expect(mineFor(`sleeper:${LEAGUE}`)).toHaveLength(3);
    expect(mineFor("sleeper:1")).toEqual([]);
  });

  it("shows a dynasty league its roster's worth, the three best first", async () => {
    open("dynasty", ROSTER);
    await screen.findByText("8,500");
    expect(headings().slice(0, 2)).toEqual(["This season is over", "Your dynasty roster"]);
    const card = screen.getByRole("region", { name: "Your dynasty roster" });
    expect(card.textContent).toContain("2nd");
    const names = [...card.querySelectorAll(".otl-job-title")].map((n) => n.textContent);
    expect(names).toEqual(["Player 3", "Player 4", "Player 5"]);
    expect(row(/Practice draft/)).toBeNull();
    expect(row(/^Rookies/)?.getAttribute("href")).toBe("/app/rookies/");
    expect(row(/^Draft class/)?.getAttribute("href")).toBe("/app/draft-class/");
    fireEvent.click(screen.getByRole("button", { name: "See the whole roster" }));
    await screen.findByRole("heading", { name: "Your roster" });
  });

  it("leaves the card out when the values can't be read, with no error", async () => {
    const { asked } = open("dynasty");
    await waitFor(() => expect(asked.some((url) => url.includes("dynasty-roster"))).toBe(true));
    await waitFor(() => expect(headings()).not.toContain("Your dynasty roster"));
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it.each(["redraft", null])("is today's page for a league of kind %s", async (kind) => {
    open(kind, ROSTER);
    await kickoff();
    expect(headings()).not.toContain("Who to keep");
    expect(headings()).not.toContain("Your dynasty roster");
    expect(row(/Practice draft/)).not.toBeNull();
    expect(row(/^Rookies/)).toBeNull();
  });

  it("knows an ESPN keeper league by its own number", async () => {
    const store = new Store();
    savePlatform(store, "espn");
    store.setItem(ESPN_CHOICE_KEY, "222");
    rememberKind(store, espnKindKey("222"), "keeper");
    render(
      <OffSeason
        serverUrl="https://x.test"
        storage={store}
        fetch={() => Promise.resolve({ status: 503, json: () => Promise.resolve({}) })}
        token="t"
        platform="espn"
        leagueId="222"
        message=""
        onKey={() => undefined}
        now={() => Date.parse("2027-01-20T12:00:00Z")}
      />,
    );
    expect(await screen.findByRole("heading", { name: "Who to keep" })).toBeTruthy();
  });
});

describe("before a dynasty league's draft", () => {
  it("leads to the roster, not to keepers", async () => {
    open("dynasty", ROSTER, "pre_draft");
    const link = await screen.findByRole("link", { name: "Your dynasty roster" });
    expect(link.getAttribute("href")).toBe("#dynasty-roster");
    expect(screen.queryByRole("link", { name: "Keepers" })).toBeNull();
  });

  it("a keeper league still has Keepers", async () => {
    open("keeper", undefined, "pre_draft");
    expect(await screen.findByRole("link", { name: "Keepers" })).toBeTruthy();
  });
});

describe("what is worth doing until kickoff", () => {
  it("gives rookies the place of practice in a dynasty league, and nothing else changes", () => {
    const names = (dynasty: boolean) => nextThings(dynasty).map((thing) => thing.name);
    expect(names(false)).toContain("Practice draft");
    expect(names(true)).toEqual([
      "Rookies",
      "Draft class",
      ...names(false).filter((name) => name !== "Practice draft"),
    ]);
  });
});
