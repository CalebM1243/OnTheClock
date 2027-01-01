/**
 * Keyboard focus and the browser title on the League page (issue #1017): a page opened from
 * More, or "Back to More", puts focus on that page's heading; the four tab buttons, a first load and
 * a timed re-read do not move it; the title follows the open page.
 */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { LineupOut } from "../src/core/api.gen";
import { LeagueApp } from "../src/league/LeagueApp";
import { savePlatform, type LeagueFetch } from "../src/league/load";
import { startOn } from "./more-tabs";

afterEach(cleanup);

const TOKEN = "league-token-0123456789";
const LINEUP = {
  week: 16,
  team: "Little Lambs",
  autoSubs: [],
  opponent: "Rams",
  noOdds: null,
  notes: [],
  startersKnown: true,
  fine: false,
  oddsSet: 0.5,
  oddsBest: 0.5,
  oddsIfTheyFix: null,
  pointsSet: 100,
  pointsBest: 100,
  weeklySource: "sleeper",
  opponentPoints: 100,
  holes: [],
  changes: [],
  upside: null,
  closeCalls: [],
  best: [],
  projectionsAt: "2026-12-27T15:50:00Z",
  rainPending: false,
} as LineupOut;

/** Answers held back: a request whose URL holds one of these never comes back. */
function open(start: string, held: readonly string[] = ["playoff-odds"]) {
  const store = new Map<string, string>();
  const storage = {
    getItem: (k: string) => store.get(k) ?? null,
    setItem: (k: string, v: string) => void store.set(k, v),
  };
  storage.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
  savePlatform(storage, "espn");
  storage.setItem("ontheclock.league.espn.v1", "1249989");
  // As on a second visit: the league is known not to be a guillotine one.
  storage.setItem("ontheclock.league.guillotine.v1", JSON.stringify({ "espn:1249989": false }));
  const fetch: LeagueFetch = (url) => {
    const reply = (status: number, body: unknown) =>
      Promise.resolve({ status, json: () => Promise.resolve(body) });
    if (url.endsWith("/api/v1/espn/leagues")) {
      return reply(200, [{ leagueId: "1249989", season: 2026, readAt: "2026-12-27T15:00:00Z" }]);
    }
    if (held.some((part) => url.includes(part))) return new Promise(() => undefined);
    if (url.includes("/lineup")) return reply(200, LINEUP);
    return reply(404, {});
  };
  return render(
    <LeagueApp
      serverUrl="https://x.test"
      storage={storage}
      fetch={fetch}
      now={() => Date.now()}
      tabHistory={startOn(start)}
    />,
  );
}

const press = (name: string): void => void fireEvent.click(screen.getByRole("button", { name }));

describe("keyboard focus on the League page", () => {
  it("first load leaves focus alone", async () => {
    open("lineup");
    await screen.findByRole("heading", { name: "Week 16 lineup" });
    expect(document.activeElement).toBe(document.body);
  });

  it("More puts focus on the More heading only when opened from inside the page", async () => {
    open("lineup");
    await screen.findByRole("heading", { name: "Week 16 lineup" });
    const more = screen.getByRole("button", { name: "More" });
    more.focus();
    fireEvent.click(more);
    // The More button on the bar keeps focus, as today.
    await screen.findByRole("heading", { name: "More" });
    expect(document.activeElement).toBe(more);
  });

  it("a page opened from the list takes focus on its heading, '‹ More' on More's", async () => {
    const scroll = vi.fn();
    globalThis.scrollTo = scroll;
    open("more");
    await screen.findByRole("heading", { name: "More" });
    press("Playoff odds");
    // The page has no heading yet (it is still reading): focus waits on its loading line.
    expect(document.activeElement?.matches("[data-loading]")).toBe(true);
    // And its top shows at once, however far down the list the tap was.
    expect(scroll).toHaveBeenCalledWith(0, 0);
    scroll.mockClear();
    const heading = document.createElement("h2");
    heading.setAttribute("data-page-heading", "");
    heading.textContent = "Your title chance";
    heading.setAttribute("data-page-heading", ""); // only a page's own heading takes focus
    document.querySelector(".otl-stick")?.after(heading);
    await waitFor(() => expect(document.activeElement).toBe(heading));
    expect(heading.getAttribute("tabindex")).toBe("-1");
    expect(scroll).toHaveBeenCalledWith(0, 0);
    heading.remove();
    press("Back to More from Playoff odds");
    await waitFor(() => expect(document.activeElement?.textContent).toBe("More"));
  });

  it("a quick second tap is not taken for the first page's mark (a late effect)", async () => {
    globalThis.scrollTo = vi.fn();
    open("lineup");
    await screen.findByRole("heading", { name: "Week 16 lineup" });
    // Plain clicks, no waiting between: the More page's effect has not run yet when the next
    // page is asked for, as on a slow phone. Its heading must not take the next page's focus.
    screen.getByRole("button", { name: "More" }).click();
    await waitFor(() => expect(screen.getByRole("heading", { name: "More" })).toBeTruthy());
    screen.getByRole("button", { name: "Playoff odds" }).click();
    await waitFor(() => expect(document.title).toBe("Playoff odds · League · Handcuff"));
    const heading = document.createElement("h2");
    heading.textContent = "Your title chance";
    heading.setAttribute("data-page-heading", ""); // only a page's own heading takes focus
    document.querySelector(".otl-stick")?.after(heading);
    await waitFor(() => expect(document.activeElement).toBe(heading));
  });

  it("the tab buttons keep focus on the button", async () => {
    open("lineup");
    await screen.findByRole("heading", { name: "Week 16 lineup" });
    const waivers = screen.getByRole("button", { name: "Waivers" });
    waivers.focus();
    fireEvent.click(waivers);
    await waitFor(() => expect(waivers.getAttribute("aria-pressed")).toBe("true"));
    await new Promise((done) => setTimeout(done, 30));
    expect(document.activeElement).toBe(waivers);
  });
});

describe("the browser title on the League page", () => {
  it("follows the open page", async () => {
    open("lineup");
    await waitFor(() => expect(document.title).toBe("Lineup · League · Handcuff"));
    fireEvent.click(screen.getByRole("button", { name: "Waivers" }));
    await waitFor(() => expect(document.title).toBe("Waivers · League · Handcuff"));
    fireEvent.click(screen.getByRole("button", { name: "More" }));
    await waitFor(() => expect(document.title).toBe("More · League · Handcuff"));
    press("Playoff odds");
    await waitFor(() => expect(document.title).toBe("Playoff odds · League · Handcuff"));
  });

  it("opens a page named by the history with that page's title", async () => {
    open("odds");
    await waitFor(() => expect(document.title).toBe("Playoff odds · League · Handcuff"));
  });
});

describe("which heading takes focus, and for how long it waits", () => {
  it("never takes the footer's heading", async () => {
    open("more");
    await screen.findByRole("heading", { name: "More" });
    press("Playoff odds");
    const footer = document.querySelector("footer");
    const heading = document.createElement("h2");
    heading.setAttribute("data-page-heading", "");
    footer?.append(heading);
    await new Promise((done) => setTimeout(done, 50));
    expect(document.activeElement).not.toBe(heading);
    expect(heading.hasAttribute("tabindex")).toBe(false);
  });

  it("takes only a heading marked as the page's own, never another card's", async () => {
    open("more");
    await screen.findByRole("heading", { name: "More" });
    press("Playoff odds");
    const card = document.createElement("h2");
    card.textContent = "Phone alerts";
    document.querySelector(".otl-stick")?.after(card);
    await new Promise((done) => setTimeout(done, 50));
    expect(document.activeElement).not.toBe(card);
    expect(document.activeElement?.matches("[data-loading]")).toBe(true);
  });

  it("leaves focus where the person put it while the page loads", async () => {
    open("more");
    await screen.findByRole("heading", { name: "More" });
    press("Playoff odds");
    const waivers = screen.getByRole("button", { name: "Waivers" });
    waivers.focus();
    const heading = document.createElement("h2");
    heading.setAttribute("data-page-heading", "");
    document.querySelector(".otl-stick")?.after(heading);
    await new Promise((done) => setTimeout(done, 50));
    expect(document.activeElement).toBe(waivers);
  });

  it("waits as long as a page may load for a late heading, not for ever", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    try {
      for (const [late, focused] of [
        [20_000, true],
        [45_000, false],
      ] as const) {
        open("more");
        await screen.findByRole("heading", { name: "More" });
        press("Playoff odds");
        await vi.advanceTimersByTimeAsync(late);
        const heading = document.createElement("h2");
        heading.setAttribute("data-page-heading", "");
        document.querySelector(".otl-stick")?.after(heading);
        await vi.advanceTimersByTimeAsync(10);
        expect(document.activeElement === heading).toBe(focused);
        heading.remove();
        cleanup();
      }
    } finally {
      vi.useRealTimers();
    }
  });
});
