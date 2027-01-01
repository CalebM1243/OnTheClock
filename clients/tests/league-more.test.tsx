import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, beforeAll, describe, expect, it } from "vitest";

import type { TextStore } from "../src/dashboard/remembered";
import { LeagueApp } from "../src/league/LeagueApp";
import { saveChoice, type LeagueFetch } from "../src/league/load";
import { FIRST_TAB, MAIN_TABS, MORE_GROUPS, TABS, isMoreTab, moreGroups } from "../src/league/tabs";
import { openTab, startOn } from "./more-tabs";
import { leagueCode } from "./league-code";

beforeAll(leagueCode);

afterEach(cleanup);

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

/** Every page answers "not found": these tests look at the buttons, not the pages. */
const fetch: LeagueFetch = () => Promise.resolve({ status: 404, json: () => Promise.resolve({}) });

function app(extra: Record<string, unknown> = {}, withLeague = true) {
  const store = new Store();
  store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: "league-token-0123456789" }));
  if (withLeague) saveChoice(store, { leagueId: "1180208371531350016", username: "me", name: "L" });
  // As on a second visit: the league is known not to be a guillotine one.
  const known = { "sleeper:1180208371531350016": false };
  store.setItem("ontheclock.league.guillotine.v1", JSON.stringify(known));
  return render(
    <LeagueApp serverUrl="https://x.test" storage={store} fetch={fetch} now={() => 0} {...extra} />,
  );
}

const buttons = (): string[] =>
  [...screen.getByRole("group", { name: "Section" }).querySelectorAll("button")].map(
    (b) => b.textContent ?? "",
  );
const pressed = (name: string): boolean =>
  screen.getByRole("button", { name }).getAttribute("aria-pressed") === "true";

describe("the League page's buttons and the More list", () => {
  it("lists every page it had before, so none is lost, with ids that did not change", () => {
    expect(TABS.map((t) => t.id).sort()).toEqual(
      [
        "built",
        "defenses",
        "all-league",
        "who-is-hurt",
        "draft",
        "dynasty-roster",
        "all-rosters",
        "lineup",
        "injury-luck",
        "luck",
        "managers",
        "moves",
        "nfl-games",
        "odds",
        "past-drafts",
        "awards",
        "players",
        "power",
        "prizes",
        "recap",
        "records",
        "regret",
        "rivalries",
        "season-preview",
        "league-history",
        "league-rules",
        "standings",
        "week-by-week",
        "trade",
        "waiver-results",
        "two-teams",
        "waivers",
        "week",
        "week-recap",
        "weeks-ahead",
        "whatif",
        "whos-left",
      ].sort(),
    );
    expect(new Set(TABS.map((t) => t.id)).size).toBe(TABS.length);
  });

  it("puts This week first and every other page one list away", () => {
    expect(MAIN_TABS.map((t) => t.id)).toEqual(["week", "lineup", "waivers", "trade"]);
    const underMore = MORE_GROUPS.flatMap((g) => g.items.map((i) => i.tab.id));
    // A guillotine league's one row in "The race" stands in for the pages about games.
    const guillotine = moreGroups("guillotine").flatMap((g) => g.items.map((i) => i.tab.id));
    expect(guillotine).toContain("whos-left");
    for (const gone of ["odds", "power", "luck", "rivalries", "whatif"]) {
      expect(guillotine).not.toContain(gone);
    }
    expect(moreGroups(null).map((g) => g.title)).toEqual(["This week", "Looking back"]);
    expect(moreGroups("usual")).toBe(MORE_GROUPS);
    expect(
      [
        ...MAIN_TABS.map((t) => t.id),
        ...underMore,
        "whos-left",
        "dynasty-roster",
        "players",
        "two-teams",
      ].sort(),
    ).toEqual(TABS.map((t) => t.id).sort());
    for (const id of underMore) expect(isMoreTab(id)).toBe(true);
    for (const tab of MAIN_TABS) expect(isMoreTab(tab.id)).toBe(false);
  });

  it("gives every page under More a one-line description, in three named groups", () => {
    expect(MORE_GROUPS.map((g) => g.title)).toEqual(["This week", "The race", "Looking back"]);
    for (const { items } of MORE_GROUPS) {
      for (const { about } of items) {
        expect(about.length).toBeGreaterThan(15);
        expect(about.length).toBeLessThan(80);
      }
    }
  });

  it("shows five buttons, This week open, with Trades short for the trade analyzer", () => {
    app();
    expect(buttons()).toEqual(["This week", "Lineup", "Waivers", "Trades", "More"]);
    expect(pressed("This week")).toBe(true);
    expect(pressed("More")).toBe(false);
  });

  it("opens the More list in the page, with each page's question", () => {
    app();
    fireEvent.click(screen.getByRole("button", { name: "More" }));
    expect(pressed("More")).toBe(true);
    expect(pressed("Lineup")).toBe(false);
    expect(screen.getByRole("heading", { level: 1, name: "More" })).toBeTruthy();
    const list = screen.getByRole("region", { name: "More" });
    expect(within(list).getByRole("heading", { level: 2, name: "The league" })).toBeTruthy();
    expect(within(list).getByRole("heading", { level: 2, name: "Look back" })).toBeTruthy();
    // Every page once, and "Edit".
    const listed = MORE_GROUPS.flatMap((g) => g.items);
    expect(within(list).getAllByRole("button")).toHaveLength(listed.length + 1);
    const luck = within(list).getByRole("button", { name: "Luck" });
    expect(luck.textContent).toContain("Wins that luck gave or took");
    expect(luck.getAttribute("aria-describedby")).toBe("otl-about-luck");
    expect(document.getElementById("otl-about-luck")?.textContent).toContain("luck");
  });

  it("opens a page from the list with More still marked, and a way back", async () => {
    app();
    await openTab("Luck");
    expect(pressed("More")).toBe(true);
    expect(screen.getByRole("button", { name: /^Back to More/ })).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "The league" })).toBeNull();
    // On an upright phone the row is the page's title too: there the h1 is only heard.
    const back = screen.getByRole("button", { name: /^Back to More/ });
    expect(back.querySelector(".otl-back-title")?.textContent).toBe("Luck");
    expect(back.getAttribute("aria-label")).toBe("Back to More from Luck");
    expect(screen.getAllByRole("heading", { level: 1 }).map((h) => h.textContent)).toEqual([
      "Luck",
    ]);
    fireEvent.click(screen.getByRole("button", { name: /^Back to More/ }));
    expect(screen.getByRole("heading", { name: "The league" })).toBeTruthy();
  });

  it("shows no way back on a page that has a button of its own", () => {
    app();
    fireEvent.click(screen.getByRole("button", { name: "Waivers" }));
    expect(pressed("Waivers")).toBe(true);
    expect(screen.queryByRole("button", { name: /^Back to More/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Trades" }));
    expect(pressed("Trades")).toBe(true);
    expect(pressed("More")).toBe(false);
  });

  it("reaches every page under More in two taps", async () => {
    for (const { items } of MORE_GROUPS) {
      for (const { tab } of items) {
        cleanup();
        app();
        await openTab(tab.label);
        expect(pressed("More"), tab.id).toBe(true);
        expect(screen.getByRole("button", { name: /^Back to More/ }), tab.id).toBeTruthy();
      }
    }
  });

  it("opens the More list from the browser history, and an unknown page opens This week", () => {
    app({ tabHistory: startOn("more") });
    expect(screen.getByRole("heading", { name: "More" })).toBeTruthy();
    cleanup();
    app({ tabHistory: startOn("nonsense") });
    expect(pressed("This week")).toBe(true);
    cleanup();
    app({ tabHistory: startOn("rivalries") });
    expect(pressed("More")).toBe(true);
    expect(screen.getByRole("button", { name: /^Back to More/ })).toBeTruthy();
  });

  it("opens on This week on a fresh visit, with no saved tab or an unreadable one", () => {
    const none = {
      current: () => null,
      push: () => undefined,
      replace: () => undefined,
      listen: () => () => undefined,
    };
    app();
    expect(pressed("This week")).toBe(true);
    cleanup();
    app({ tabHistory: none });
    expect(pressed("This week")).toBe(true);
    expect(FIRST_TAB.id).toBe("week");
  });

  it("keeps the league chooser in place of the list until a league is chosen", () => {
    app({}, false);
    expect(screen.getByLabelText("Your Sleeper username")).toBeTruthy();
    expect(screen.getByRole("heading", { level: 1, name: "Find your team" })).toBeTruthy();
    // The tabs have nothing to read yet: they come with the league.
    expect(screen.queryByRole("group", { name: "Section" })).toBeNull();
    expect(screen.getByRole("heading", { name: "What you get" })).toBeTruthy();
  });
});
