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

  /** Sleeper knows nobody by any name, but has the league. */
  function nobody() {
    const { urls, fetch } = server();
    const asked: LeagueFetch = (url, init) =>
      url.includes("/users/") ? Promise.resolve(answer(404)) : fetch(url, init);
    return { urls, fetch: asked };
  }
  const search = (user: string): void => {
    fireEvent.input(screen.getByLabelText("Your Sleeper username"), { target: { value: user } });
    fireEvent.click(screen.getByRole("button", { name: "Find my leagues" }));
  };

  it("asks which team is yours when Sleeper doesn't know the name", async () => {
    const { fetch } = nobody();
    const { onSleeper } = view(fetch);
    search("sundaycrew");
    expect((await screen.findByRole("alert")).textContent).toContain("No Sleeper user");
    paste("sundaycrew");
    await screen.findByText("Sunday Crew · 3 teams");
    expect(onSleeper).not.toHaveBeenCalled();
  });

  it("trusts another name typed after the one Sleeper doesn't know", async () => {
    const { onSleeper } = view(nobody().fetch);
    search("sundaycrew");
    await screen.findByRole("alert");
    paste("me_user");
    expect(onSleeper).toHaveBeenCalledWith({ leagueId: LEAGUE, username: "me_user" });
  });

  it("asks which team is yours when what is in the box can't be a username", async () => {
    const { onSleeper } = view(server().fetch);
    paste("Sunday Crew");
    await screen.findByText("Sunday Crew · 3 teams");
    expect(onSleeper).not.toHaveBeenCalled();
  });

  it("takes a league link put in the username box", async () => {
    const { onUserTyped } = view(server().fetch);
    search(`https://sleeper.com/leagues/${LEAGUE}/team`);
    await screen.findByText("Sunday Crew · 3 teams");
    expect(onUserTyped).toHaveBeenLastCalledWith("");
    fireEvent.click(screen.getByRole("button", { name: "Not here? Check the link" }));
    expect(screen.getByLabelText<HTMLInputElement>("Your Sleeper username").value).toBe("");
    expect(
      screen.getByLabelText<HTMLInputElement>("Sleeper league link or number").value,
    ).toContain(LEAGUE);
  });

  it("says what an ESPN link in the username box is", async () => {
    view(server().fetch);
    search("https://fantasy.espn.com/football/league?leagueId=1");
    expect((await screen.findByRole("alert")).textContent).toContain("That's an ESPN league");
  });

  it("shows one answer at a time", async () => {
    view(nobody().fetch);
    search("sundaycrew");
    await screen.findByText(/No Sleeper user/);
    search("Sunday Crew");
    await waitFor(() => expect(screen.queryByText(/No Sleeper user/)).toBeNull());
    expect(screen.getAllByRole("alert")).toHaveLength(1);
    expect(screen.getAllByText("Where do I find it?")).toHaveLength(1);
  });

  it("drops an answer still on its way once another name is refused", async () => {
    let arrive: (() => void) | undefined;
    const slow: LeagueFetch = (url) =>
      url.includes("/users/")
        ? new Promise((done) => {
            arrive = () => {
              done(answer(404));
            };
          })
        : Promise.resolve(answer(200, {}));
    view(slow);
    search("sundaycrew");
    await screen.findByText("Looking for your leagues…");
    const box = screen.getByLabelText("Your Sleeper username");
    fireEvent.input(box, { target: { value: "Sunday Crew" } });
    fireEvent.submit(box.closest("form")!);
    await screen.findByText(/have no spaces/);
    arrive?.();
    await Promise.resolve();
    expect(screen.queryByText("Looking for your leagues…")).toBeNull();
    expect(screen.queryByText(/No Sleeper user/)).toBeNull();
  });

  it("prints a username as it is, and nothing for an unknown number", () => {
    const store = new Store();
    rememberTeam(store, "me_user", "Gang");
    expect(store.data.size).toBe(0);
    expect(shownUser(store, "me_user")).toBe("me_user");
    expect(shownUser(store, ID)).toBe("");
  });
});
