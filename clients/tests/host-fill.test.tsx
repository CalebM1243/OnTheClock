// Host a draft starts from the order just drawn, or from the person's league (issue #2575).
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { DRAW_KEPT_MS, drawnOrder, leagueRules } from "../src/host/from-elsewhere";
import { HostApp } from "../src/host/HostApp";
import { HOST_KEY } from "../src/host/keep";
import { newDraft } from "../src/host/model";
import type { LeagueFetch } from "../src/league/load";
import { PAGE_KEY } from "../src/order/keep";
import { forgetAccountProbe, skipAccountWait } from "../src/site/account-probe";

const NOW = new Date(2027, 7, 28, 20, 0).getTime();
const DRAWN = ["Owls, the", "Aces", "Bears", "Cats"];

function memory() {
  const map = new Map<string, string>();
  return {
    getItem: (key: string) => map.get(key) ?? null,
    setItem: (key: string, value: string) => void map.set(key, value),
    removeItem: (key: string) => void map.delete(key),
  };
}
let store = memory();

const draw = (at: number, shown = DRAWN.length): void =>
  store.setItem(
    PAGE_KEY,
    JSON.stringify({ teams: [], drawn: { names: DRAWN, balls: null, at, count: 1, shown } }),
  );

const league = (kind: string, more: object = {}): void => {
  store.setItem(
    "ontheclock.setup.v1",
    JSON.stringify({ source: { kind, id: "4242" }, settingsRead: true, ...more }),
  );
  store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: "k" }));
};

const answers = (body: unknown, status = 200) =>
  vi.fn<LeagueFetch>(() =>
    Promise.resolve({
      status,
      ok: status === 200,
      json: () => Promise.resolve(body),
    } as Response),
  );

const offline = () => Promise.reject(new Error("offline"));

const open = (fetch: LeagueFetch = answers({})) =>
  render(
    <HostApp
      storage={store}
      fetch={offline}
      door={{ serverUrl: "https://x", fetch }}
      tv={false}
      now={() => NOW}
    />,
  );

const box = (): HTMLTextAreaElement => screen.getByRole<HTMLTextAreaElement>("textbox");
const press = (name: string): void => {
  fireEvent.click(screen.getByRole("button", { name }));
};
const number = (label: string): string =>
  screen.getByRole<HTMLInputElement>("spinbutton", { name: label }).value;

beforeEach(() => {
  store = memory();
  forgetAccountProbe();
  skipAccountWait();
});
afterEach(cleanup);

describe("the order just drawn", () => {
  it("fills the names, in order, and says when it was drawn", () => {
    draw(NOW - 1000);
    open();
    expect(box().value).toBe(DRAWN.join("\n"));
    expect(screen.getByText(/In the order you drew at 7:59/)).toBeTruthy();
    fireEvent.input(box(), { target: { value: "A\nB\nC\nD" } });
    expect(screen.queryByText(/In the order you drew/)).toBeNull();
  });

  it("is left alone after a day, or while some of it is still hidden", () => {
    draw(NOW - DRAW_KEPT_MS);
    expect(drawnOrder(store, NOW)).toBeNull();
    draw(NOW - 1000, 2);
    expect(drawnOrder(store, NOW)).toBeNull();
    open();
    expect(box().value).toContain("Team 12");
  });

  it("never touches a draft under way", () => {
    draw(NOW - 1000);
    const draft = newDraft(
      {
        teams: ["W", "X", "Y", "Z"],
        rounds: 2,
        snake: true,
        seconds: 0,
        lineup: { QB: 1, RB: 1, WR: 0, TE: 0, FLEX: 0, K: 0, DEF: 0, BN: 0 },
      },
      NOW,
    );
    store.setItem(HOST_KEY, JSON.stringify(draft));
    open();
    expect(screen.queryByText(/In the order you drew/)).toBeNull();
    expect(screen.queryByRole("textbox")).toBeNull();
  });
});

describe("Fill in from my league", () => {
  it("is not offered signed out or with no league", () => {
    open();
    expect(screen.queryByRole("button", { name: "Fill in from my league" })).toBeNull();
  });

  it("fills a Sleeper league's names, lineup, rounds and order", async () => {
    league("sleeper", {
      slots: { QB: 1, RB: 2, WR: 3, TE: 1, SUPER_FLEX: 1, BN: 5 },
      defenders: 2,
    });
    const fetch = answers({
      teams: [1, 2, 3, 4].map((roster) => ({ roster, name: `Side ${roster}` })),
    });
    open(fetch);
    press("Fill in from my league");
    await waitFor(() => expect(box().value).toBe("Side 1\nSide 2\nSide 3\nSide 4"));
    expect(number("WR")).toBe("3");
    expect(number("K")).toBe("0");
    expect(number("Bench")).toBe("5");
    expect(number("Rounds")).toBe("15");
    expect(screen.getByText(/no spot for Superflex \(OP\), individual defenders/)).toBeTruthy();
    expect(screen.queryByText(/Check the order/)).toBeNull();
    expect(fetch.mock.calls[0]?.[0]).toContain("/sleeper/leagues/4242/teams");
  });

  it("asks before replacing names, and says to check an ESPN league's order", async () => {
    league("espn", { auction: true });
    draw(NOW - 1000);
    open(answers({ teams: ["E1", "E2", "E3", "E4"].map((label) => ({ label })) }));
    press("Fill in from my league");
    await screen.findByText("Replace the names?");
    press("Keep mine");
    expect(box().value).toBe(DRAWN.join("\n"));
    press("Fill in from my league");
    await screen.findByText("Replace the names?");
    press("Replace");
    expect(box().value).toBe("E1\nE2\nE3\nE4");
    expect(screen.getByText(/Check the order/)).toBeTruthy();
    // An auction league fills in as an auction, with its money (#2977).
    expect(screen.getByRole("button", { name: "Auction" }).getAttribute("aria-pressed")).toBe(
      "true",
    );
    expect(number("Money each ($)")).toBe("200");
    // What this button filled in is replaced without asking.
    press("Fill in from my league");
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Fill in from my league" })).toBeTruthy(),
    );
    expect(screen.queryByText("Replace the names?")).toBeNull();
  });

  it("keeps the lineup of a league whose settings were not read", async () => {
    league("sleeper", { settingsRead: false });
    expect(leagueRules(store)).toBeNull();
    open(answers({ teams: [1, 2, 3, 4].map((roster) => ({ roster, name: null })) }));
    press("Fill in from my league");
    await waitFor(() => expect(box().value).toContain("Team 4"));
    expect(number("WR")).toBe("2");
  });

  it("says when the league couldn't be read", async () => {
    league("sleeper");
    open(answers({}, 404));
    press("Fill in from my league");
    await screen.findByRole("alert");
    expect(box().value).toContain("Team 12");
  });
});
