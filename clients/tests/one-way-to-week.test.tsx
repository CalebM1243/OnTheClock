/** After the draft the Draft page's card has the button to the League page; the row under the
 * page to the same place is gone (#1534 item 5). Before the draft, after the season and
 * without a league the row stays. */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { App, type AppProps } from "../src/dashboard/app";
import type { TextStore } from "../src/dashboard/remembered";

afterEach(cleanup);

const ID = "1180000000000000002";

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

function open(state: { kind: "drafted" | "over" } | { kind: "pre-draft"; draftId: string }): void {
  const store = new Store();
  store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: "league-token-0123456789" }));
  const read: NonNullable<AppProps["readLeague"]> = () =>
    Promise.resolve({ state, name: "Office League", draftSlot: null, draftedId: "900002" });
  render(
    <App
      serverUrl="https://draft.example"
      storage={store}
      leagueId={ID}
      leagueUser="me"
      readLeague={read}
      loadLeagues={() => Promise.resolve({ kind: "ok", leagues: [] })}
    />,
  );
}

/** Every link of the page's own (not the menu's) that leads to the League page's first tab. */
const toLeague = () =>
  [...document.querySelectorAll("form.otd-setup a")].filter(
    (link) => link.getAttribute("href") === "/app/league/",
  );

describe("the Draft page's ways to the League page (#1534)", () => {
  it("has one after the draft: the card's button", async () => {
    open({ kind: "drafted" });
    const button = await screen.findByRole("link", { name: "See your week" });
    expect(toLeague()).toEqual([button]);
    expect(screen.queryByRole("link", { name: /^Your league/ })).toBeNull();
    // The way to the next draft's players stays.
    expect(screen.getByRole("link", { name: "Get ready for a draft" })).toBeTruthy();
  });

  it("keeps the row after the season, where the card leads to the recap", async () => {
    open({ kind: "over" });
    await screen.findByRole("link", { name: "See the season recap" });
    expect(toLeague()).toHaveLength(1);
    expect(screen.getByRole("link", { name: /^Your league/ })).toBeTruthy();
  });

  // The page is about that league's draft itself (#3152).
  it("has no row, and none to the Board, before the draft", async () => {
    open({ kind: "pre-draft", draftId: "900002" });
    await screen.findByRole("button", { name: "Open the draft" });
    expect(screen.queryByRole("link", { name: /^Your league/ })).toBeNull();
    expect(screen.queryByRole("link", { name: "Get ready for a draft" })).toBeNull();
  });

  it("keeps the row without a league", () => {
    render(<App serverUrl="https://draft.example" storage={new Store()} />);
    expect(screen.getByRole("link", { name: /^Your league/ })).toBeTruthy();
  });
});
