import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { TextStore } from "../src/dashboard/remembered";
import { LeagueChooser } from "../src/league/LeagueChooser";
import type { LeagueFetch } from "../src/league/load";
import { rememberTeam, shownUser } from "../src/site/sleeper-id";

afterEach(cleanup);

const LEAGUE = "1180208371531350016";
const ID = "458221377416564736";
const TEAMS = [
  { roster: 1, name: "Gridiron Gang", manager: "Ann", picture: null, taken: true },
  { roster: 2, name: null, manager: "benny", picture: "abc123", taken: true },
  { roster: 3, name: null, manager: null, picture: null, taken: false },
];
const USERS: Record<string, string> = { "1": "ann_u", "2": ID };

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

function server(status = 200, chosen = 200) {
  const urls: string[] = [];
  const fetch: LeagueFetch = (url) => {
    urls.push(url);
    const roster = new URL(url).searchParams.get("roster");
    const code = roster === null ? status : chosen;
    return Promise.resolve(
      answer(code, {
        detail: code === 503 ? "Sleeper isn't answering right now. Try again in a minute." : null,
        name: "Sunday Crew",
        teams: TEAMS.map((t) => ({
          ...t,
          user: String(t.roster) === roster ? USERS[roster] : null,
        })),
      }),
    );
  };
  return { urls, fetch };
}

function view(fetch: LeagueFetch, store = new Store()) {
  const onSleeper = vi.fn();
  const onUserTyped = vi.fn();
  render(
    <LeagueChooser
      serverUrl="https://x.test"
      storage={store}
      fetch={fetch}
      token="league-token-0123456789"
      onKey={vi.fn()}
      platform="sleeper"
      onPlatform={vi.fn()}
      choice={null}
      onSleeper={onSleeper}
      onEspn={vi.fn()}
      onYahoo={() => undefined}
      onUserTyped={onUserTyped}
      start
    />,
  );
  return { onSleeper, onUserTyped, store };
}

function paste(user = "") {
  fireEvent.input(screen.getByLabelText("Your Sleeper username"), { target: { value: user } });
  fireEvent.input(screen.getByLabelText("Sleeper league link or number"), {
    target: { value: `https://sleeper.com/leagues/${LEAGUE}/team` },
  });
  fireEvent.click(screen.getByRole("button", { name: "Use this league" }));
}

describe("which team is yours (#1707)", () => {
  it("lists the teams for a link without a username", async () => {
    const { urls, fetch } = server();
    view(fetch);
    paste();
    await screen.findByText("Sunday Crew · 3 teams");
    expect(urls.filter((u) => u.includes("/sleeper/"))).toEqual([
      `https://x.test/api/v1/sleeper/leagues/${LEAGUE}/teams`,
    ]);
    expect(document.activeElement?.textContent).toBe("Which team is yours?");
    expect(screen.getByRole("button", { name: /Gridiron Gang.*Ann/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Team 2.*benny/ })).toBeTruthy();
    // nobody runs it: shown, not a button
    expect(screen.getByText("Team 3")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Team 3/ })).toBeNull();
  });

  it("opens the league as if the username had been typed", async () => {
    const { fetch } = server();
    const { onSleeper, onUserTyped } = view(fetch);
    paste();
    fireEvent.click(await screen.findByRole("button", { name: /Gridiron Gang/ }));
    await waitFor(() => expect(onSleeper).toHaveBeenCalled());
    expect(onSleeper).toHaveBeenCalledWith({
      leagueId: LEAGUE,
      username: "ann_u",
      name: "Sunday Crew",
    });
    expect(onUserTyped).toHaveBeenCalledWith("ann_u");
  });

  it("never shows Sleeper's number for someone without a username", async () => {
    const { fetch } = server();
    const { onSleeper, store } = view(fetch);
    paste();
    fireEvent.click(await screen.findByRole("button", { name: /Team 2/ }));
    await waitFor(() => expect(onSleeper).toHaveBeenCalled());
    expect(onSleeper.mock.calls[0]?.[0]).toMatchObject({ username: ID });
    expect(shownUser(store, ID)).toBe("Team 2");
    expect(document.body.textContent).not.toContain(ID);
  });

  it("goes back to the link, still there", async () => {
    const { fetch } = server();
    view(fetch);
    paste();
    fireEvent.click(await screen.findByRole("button", { name: "Not here? Check the link" }));
    expect(
      screen.getByLabelText<HTMLInputElement>("Sleeper league link or number").value,
    ).toContain(LEAGUE);
  });

  it("says a league that is gone isn't here any more", async () => {
    view(server(404).fetch);
    paste();
    expect((await screen.findByRole("alert")).textContent).toContain(
      "This league isn't here any more",
    );
  });

  it("offers to try again when Sleeper isn't answering", async () => {
    view(server(503).fetch);
    paste();
    expect((await screen.findByRole("alert")).textContent).toContain("Sleeper isn't answering");
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });

  it("keeps the list when the chosen team can't be read", async () => {
    const { onSleeper } = view(server(200, 503).fetch);
    paste();
    fireEvent.click(await screen.findByRole("button", { name: /Gridiron Gang/ }));
    expect((await screen.findByRole("alert")).textContent).toContain("Sleeper isn't answering");
    expect(onSleeper).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: /Gridiron Gang/ })).toBeTruthy();
  });

  it("opens straight away with a username, as before", () => {
    const { urls, fetch } = server();
    const { onSleeper } = view(fetch);
    paste("me_user");
    expect(onSleeper).toHaveBeenCalledWith({ leagueId: LEAGUE, username: "me_user" });
    expect(urls.filter((u) => u.includes("/teams"))).toEqual([]);
  });

  it("prints a username as it is, and nothing for an unknown number", () => {
    const store = new Store();
    rememberTeam(store, "me_user", "Gang");
    expect(store.data.size).toBe(0);
    expect(shownUser(store, "me_user")).toBe("me_user");
    expect(shownUser(store, ID)).toBe("");
  });
});
