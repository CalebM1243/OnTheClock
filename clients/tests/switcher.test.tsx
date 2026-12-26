/** "Switch league" as one list of every league (issue #1472). */
import type { EspnLeagueKept } from "../src/core/api.gen";
import { espnLeagueLabel } from "../src/league/LeagueChooser";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import type { TextStore } from "../src/dashboard/remembered";
import { forgetWeeks } from "../src/league/AllLeagues";
import { LeagueApp } from "../src/league/LeagueApp";
import { ESPN_CHOICE_KEY, loadChoice, loadPlatform, saveChoice } from "../src/league/load";

beforeEach(forgetWeeks);
afterEach(cleanup);

const TOKEN = "league-token-0123456789";
const ONE = "1180208371531350016";
const TWO = "1180208371531350017";

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem = (key: string): string | null => this.data.get(key) ?? null;
  setItem = (key: string, value: string): void => void this.data.set(key, value);
}

const sleeperRow = (leagueId: string, name: string, teams = 12, status = "in_season") => ({
  leagueId,
  name,
  teams,
  guillotine: false,
  draftId: null,
  draftStart: null,
  status,
});
const espnRow = (leagueId: string, name: string, readAt = "2026-12-24T19:00:00Z") => ({
  leagueId,
  name,
  season: 2026,
  teams: 10,
  readAt,
  drafted: true,
  seasonOver: false,
});

/** `null`: that site can't be read. */
function open(sleeper: unknown[] | null, espn: unknown[] | null) {
  const store = new Store();
  store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
  saveChoice(store, { leagueId: ONE, username: "me", name: "Office" });
  const urls: string[] = [];
  const fetch = (url: string) => {
    urls.push(url);
    const list = url.includes("/users/friend/")
      ? [sleeperRow(`${TWO}1`, "Theirs"), sleeperRow(`${TWO}2`, "Theirs too")]
      : url.includes("/users/")
        ? sleeper
        : /\/(practice\/espn-leagues|espn\/leagues)$/.test(url)
          ? espn
          : undefined;
    const status = list === null ? 500 : list === undefined ? 404 : 200;
    return Promise.resolve({ status, json: () => Promise.resolve(list ?? {}) });
  };
  render(
    <LeagueApp
      serverUrl="https://x.test"
      storage={store}
      fetch={fetch}
      now={() => Date.parse("2026-12-24T19:20:00Z")}
    />,
  );
  return { store, urls };
}

const button = () => screen.getByRole("button", { name: "Switch league" });
const list = () => screen.findByRole("list", { name: "Your leagues" });
const rows = async () =>
  within(await list())
    .getAllByRole("button")
    .map((b) => b.textContent?.replace(/^[A-Z0-9]{1,2}(?=[A-Z])/, ""));

describe("Switch league", () => {
  it("lists both sites, the open one marked, and takes one tap to the other site", async () => {
    const { store } = open([sleeperRow(ONE, "Office")], [espnRow("424242", "Neighbors")]);
    fireEvent.click(button());
    const found = within(await list()).getAllByRole("button");
    expect(found.map((b) => b.getAttribute("aria-pressed"))).toEqual(["true", "false"]);
    expect(found[0]?.textContent).toContain("Sleeper · 12 teams · open now");
    expect(found[1]?.textContent).toContain("ESPN · 10 teams");
    await waitFor(() => expect(document.activeElement).toBe(found[0]));
    fireEvent.click(found[1]!);
    expect(loadPlatform(store)).toBe("espn");
    expect(store.getItem(ESPN_CHOICE_KEY)).toBe("424242");
    await waitFor(() => expect(screen.queryByRole("list", { name: "Your leagues" })).toBeNull());
  });

  it("lists the one site there is, with the chooser behind Add a league", async () => {
    open([sleeperRow(ONE, "Office")], []);
    fireEvent.click(button());
    expect((await rows()).length).toBe(1);
    expect(screen.queryByLabelText("Your Sleeper username")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Add a league" }));
    expect(screen.getByLabelText("Your Sleeper username")).toBeTruthy();
    expect(screen.getByLabelText("Sleeper league link or number")).toBeTruthy();
    expect(screen.getByRole("button", { name: "ESPN" })).toBeTruthy();
  });

  it("goes to the picked league's page, also after a tap on the site already chosen", async () => {
    open([sleeperRow(ONE, "Office")], [espnRow("424242", "Neighbors")]);
    fireEvent.click(button());
    await list();
    fireEvent.click(screen.getByRole("button", { name: "Add a league" }));
    fireEvent.click(screen.getByRole("button", { name: "Sleeper" }));
    fireEvent.click(button());
    fireEvent.click(button());
    fireEvent.click(within(await list()).getAllByRole("button")[1]!);
    await waitFor(() => expect(screen.queryByRole("list", { name: "Your leagues" })).toBeNull());
    await waitFor(() => expect(document.activeElement).not.toBe(document.body));
    expect(document.activeElement).not.toBe(button());
  });

  it("doesn't count a friend's leagues as one's own", async () => {
    open([sleeperRow(ONE, "Office")], []);
    fireEvent.click(button());
    await list();
    fireEvent.click(screen.getByRole("button", { name: "Add a league" }));
    const search = (user: string): void => {
      fireEvent.input(screen.getByLabelText("Your Sleeper username"), { target: { value: user } });
      fireEvent.click(screen.getByRole("button", { name: "Find my leagues" }));
    };
    search("friend");
    await screen.findByText("Theirs too");
    expect(screen.queryByRole("button", { name: /All leagues/ })).toBeNull();
  });

  it("says which site it couldn't read, under the leagues it could", async () => {
    const { urls } = open([sleeperRow(ONE, "Office")], null);
    fireEvent.click(button());
    expect((await rows()).length).toBe(1);
    const asked = () => urls.filter((u) => u.endsWith("/api/v1/espn/leagues")).length;
    expect(screen.getByRole("alert").textContent).toContain("Couldn't read your ESPN leagues.");
    const before = asked();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(asked()).toBe(before + 1));
  });

  it("tells two leagues of one name apart, and folds the finished ones last", async () => {
    open(
      [sleeperRow(ONE, "Office"), sleeperRow(TWO, "Old", 8, "complete")],
      [espnRow("7", "Office", "2026-12-01T00:00:00Z")],
    );
    fireEvent.click(button());
    expect(await rows()).toEqual(["OfficeSleeper · 12 teams · open now", "OfficeESPN · 10 teams"]);
    expect(document.querySelector(".otl-old-read")).not.toBeNull(); // not read this week
    expect(screen.getByText("1 finished league").closest("details")?.open).toBe(false);
  });

  it("keeps last season's other leagues once one is renewed (#1489)", async () => {
    const { urls } = open(
      [sleeperRow(ONE, "Office"), { ...sleeperRow(TWO, "Dropped"), lastSeason: true }],
      [],
    );
    fireEvent.click(button());
    expect(await rows()).toEqual(["OfficeSleeper · 12 teams · open now"]);
    const ended = screen.getByRole("list", { name: "Your finished leagues" });
    expect(within(ended).getByRole("button", { name: /Dropped/ })).toBeTruthy();
    expect(urls.some((url) => url.endsWith("/leagues?last=true"))).toBe(true);
  });

  it("tells a finished ESPN league to renew, not to read it again (#1616)", async () => {
    const kept = { ...espnRow("7", "Bar League", "2026-10-01T00:00:00Z"), seasonOver: true };
    open([sleeperRow(ONE, "Office")], [kept]);
    fireEvent.click(button());
    await list();
    expect(document.querySelector(".otl-old-read")?.textContent).toContain("Renewed for 2027?");
  });

  it("keeps an ESPN league's own name in the header and the chooser (#1616)", () => {
    const kept = { leagueId: "7", season: 2026, name: "Bar League" } as EspnLeagueKept;
    expect(espnLeagueLabel(kept)).toBe("Bar League (2026)");
  });

  it("opens at once the second time, from the copy kept", async () => {
    open([sleeperRow(ONE, "Office")], []);
    fireEvent.click(button());
    await list();
    fireEvent.click(button());
    fireEvent.click(button());
    expect(screen.getByRole("list", { name: "Your leagues" })).toBeTruthy();
  });

  it("closes on Escape and gives the button the focus back", async () => {
    const { store } = open([sleeperRow(ONE, "Office")], []);
    button().focus();
    fireEvent.click(button());
    await list();
    await waitFor(() => expect(document.activeElement?.textContent).toContain("open now"));
    fireEvent(screen.getByRole("dialog"), new Event("cancel", { cancelable: true }));
    await waitFor(() => expect(screen.queryByRole("list", { name: "Your leagues" })).toBeNull());
    expect(document.activeElement).toBe(button());
    expect(loadChoice(store)?.leagueId).toBe(ONE);
  });

  it("is a dialog over the page, closed by its button and the page around it", async () => {
    open([sleeperRow(ONE, "Office")], []);
    const closing = [
      () => fireEvent.click(screen.getByRole("button", { name: "Close", hidden: true })),
      () => fireEvent.click(screen.getByRole("dialog")),
    ];
    for (const close of closing) {
      fireEvent.click(button());
      expect((await screen.findByRole("dialog", { name: "Your leagues" })).tagName).toBe("DIALOG");
      await list();
      close();
      await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
      expect(document.activeElement).toBe(button());
    }
  });

  it("goes on in the chooser when a league is added from the keyboard", async () => {
    open([sleeperRow(ONE, "Office"), sleeperRow(TWO, "Family")], null);
    fireEvent.click(await screen.findByRole("button", { name: "Switch league" }));
    const add = await screen.findByRole("button", { name: "Add a league" });
    add.focus();
    fireEvent.click(add);
    const sites = await screen.findByRole("group", { name: "Platform" });
    expect(document.activeElement).toBe(within(sites).getByRole("button", { pressed: true }));
  });
});
