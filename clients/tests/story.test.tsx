import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { WeekStory } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import { LeagueApp } from "../src/league/LeagueApp";
import { saveChoice, type LeagueFetch } from "../src/league/load";
import { Story, pts, scoreLine } from "../src/league/Story";
import { NOTHING_YET, loadStory, looksLikeStory } from "../src/league/story-load";
import fixture from "./fixtures/story-week.json";

afterEach(cleanup);

const STORY = fixture as unknown as WeekStory;
const TOKEN = "league-token-0123456789";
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

function answer(status: number, body: unknown = {}) {
  return { status, json: () => Promise.resolve(body) };
}

function props(fetch: LeagueFetch, platform: "sleeper" | "espn" = "sleeper") {
  return { serverUrl: "https://example.test", fetch, token: TOKEN, platform, leagueId: LEAGUE };
}

describe("the Week recap page", () => {
  it("shows the lead game first, then the others, awards, power, next week and sharing", async () => {
    render(<Story {...props(() => Promise.resolve(answer(200, STORY)))} />);
    expect(await screen.findByRole("heading", { name: `Week ${STORY.week} recap` })).toBeTruthy();
    const lead = STORY.recap.games[0]!;
    expect(screen.getByRole("heading", { name: lead.headline })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "The other games" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Awards" })).toBeTruthy();
    expect(
      screen.getByRole("heading", { name: `Power rankings after week ${STORY.week}` }),
    ).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Next week" })).toBeTruthy();
    expect(screen.getByText(STORY.recap.watch!)).toBeTruthy();
    expect(document.querySelector(".otw-chat")?.textContent).toBe(STORY.recap.chat);
    for (const g of STORY.games) expect(screen.getAllByText(scoreLine(g)).length).toBe(1);
  });

  it("offers every finished week, newest first, and asks for the one picked", async () => {
    const urls: string[] = [];
    const fetch: LeagueFetch = (url) => {
      urls.push(url);
      return Promise.resolve(answer(200, STORY));
    };
    render(<Story {...props(fetch)} />);
    const select = await screen.findByRole<HTMLSelectElement>("combobox");
    expect([...select.options].map((o) => o.value)).toEqual(["4", "3", "2", "1"]);
    expect(urls[0]).toMatch(/\/sleeper\/leagues\/\d+\/story$/);
    fireEvent.change(select, { target: { value: "2" } });
    await waitFor(() => expect(urls.at(-1)).toMatch(/story\?week=2$/));
  });

  it("keeps the week picker on the page while a week loads, and when it fails", async () => {
    let fail = false;
    let release: () => void = () => undefined;
    const fetch: LeagueFetch = () =>
      fail
        ? new Promise((resolve) => {
            release = () => resolve(answer(409));
          })
        : Promise.resolve(answer(200, STORY));
    render(<Story {...props(fetch)} />);
    const select = await screen.findByRole<HTMLSelectElement>("combobox");
    select.focus();
    fail = true;
    fireEvent.change(select, { target: { value: "2" } });
    expect(await screen.findByText(/Reading last week/)).toBeTruthy();
    expect(screen.getByRole("combobox")).toBe(select);
    expect(select.value).toBe("2");
    release();
    expect(await screen.findByText(NOTHING_YET)).toBeTruthy();
    expect(screen.getByRole("combobox")).toBe(select);
    expect(document.activeElement).toBe(select);
  });

  it("shows two decimals when the second is not a zero", () => {
    expect(pts(115.72)).toBe("115.72");
    expect(pts(115.7)).toBe("115.7");
    expect(pts(115)).toBe("115.0");
    expect(pts(0.04)).toBe("0.04");
  });

  it("copies the group chat version and the version for your own AI, and says what goes", async () => {
    const written: string[] = [];
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText: (t: string) => (written.push(t), Promise.resolve()) },
    });
    render(<Story {...props(() => Promise.resolve(answer(200, STORY)))} />);
    fireEvent.click(await screen.findByRole("button", { name: "Copy for the group chat" }));
    await waitFor(() =>
      expect(screen.getByRole("status").textContent).toMatch(/Copied the group chat/),
    );
    fireEvent.click(screen.getByRole("button", { name: "Copy for your own AI" }));
    await waitFor(() => expect(screen.getByRole("status").textContent).toMatch(/Copied the facts/));
    expect(written).toEqual([STORY.recap.chat, STORY.recap.ai]);
    expect(written[0]!.length).toBeLessThanOrEqual(700);
    expect(screen.getByText(/team and player names/i)).toBeTruthy();
  });

  it("says so when copying is not possible or refused", async () => {
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: undefined });
    render(<Story {...props(() => Promise.resolve(answer(200, STORY)))} />);
    fireEvent.click(await screen.findByRole("button", { name: "Copy for the group chat" }));
    expect(screen.getByRole("status").textContent).toMatch(/isn't available/);
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText: () => Promise.reject(new Error("no")) },
    });
    fireEvent.click(screen.getByRole("button", { name: "Copy for your own AI" }));
    await waitFor(() => expect(screen.getByRole("status").textContent).toMatch(/Couldn't copy/));
  });

  it("shows team names as text, never as markup", async () => {
    const evil = {
      ...STORY,
      recap: {
        ...STORY.recap,
        headline: "x",
        games: STORY.recap.games.map((g, i) =>
          i === 0 ? { ...g, headline: "<img src=x onerror=alert(1)> wins" } : g,
        ),
      },
    };
    const { container } = render(<Story {...props(() => Promise.resolve(answer(200, evil)))} />);
    await screen.findByText("<img src=x onerror=alert(1)> wins");
    expect(container.querySelector("img")).toBeNull();
  });

  it("tells a week not finished, a playoff week and a league with no games", async () => {
    render(<Story {...props(() => Promise.resolve(answer(409)))} />);
    expect(await screen.findByText(NOTHING_YET)).toBeTruthy();
    cleanup();
    const playoff = { ...STORY, playoff: true };
    render(<Story {...props(() => Promise.resolve(answer(200, playoff)))} />);
    expect(await screen.findByText("Playoff week")).toBeTruthy();
    expect(screen.getByText(/Playoff week: records, luck and head-to-head stay/)).toBeTruthy();
    cleanup();
    const none = {
      ...STORY,
      guillotine: true,
      games: [],
      recap: { ...STORY.recap, games: [], watch: null },
    };
    render(<Story {...props(() => Promise.resolve(answer(200, none)))} />);
    expect(await screen.findByText(/no head-to-head games/)).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "The other games" })).toBeNull();
  });

  it("handles a server error with a way to try again, a missing key, and odd data", async () => {
    let status = 503;
    const fetch: LeagueFetch = () =>
      Promise.resolve(status === 200 ? answer(200, STORY) : answer(status));
    render(<Story {...props(fetch)} />);
    expect(await screen.findByRole("alert")).toBeTruthy();
    status = 200;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("heading", { name: `Week ${STORY.week} recap` })).toBeTruthy();
    cleanup();
    render(<Story {...props(() => Promise.resolve(answer(401)))} />);
    expect(await screen.findByLabelText("Access key")).toBeTruthy();
    cleanup();
    render(<Story {...props(() => Promise.resolve(answer(200, { week: "x" })))} />);
    expect(await screen.findByRole("alert")).toBeTruthy();
  });

  it("asks the ESPN route for an ESPN league and checks what comes back", async () => {
    const urls: string[] = [];
    const fetch: LeagueFetch = (url) => (urls.push(url), Promise.resolve(answer(200, STORY)));
    await loadStory(fetch, "https://example.test", TOKEN, "espn", LEAGUE, 5);
    expect(urls[0]).toBe(`https://example.test/api/v1/espn/leagues/${LEAGUE}/story?week=5`);
    expect(looksLikeStory(STORY)).toBe(true);
    expect(looksLikeStory(null)).toBe(false);
    expect(looksLikeStory({ ...STORY, recap: null })).toBe(false);
  });

  it("is the first page under More, 'Looking back', and loads its code when opened", async () => {
    const store = new Store();
    saveChoice(store, { leagueId: LEAGUE, username: "someone" });
    const urls: string[] = [];
    const fetch: LeagueFetch = (url) => {
      urls.push(url);
      return Promise.resolve(answer(200, STORY));
    };
    render(
      <LeagueApp serverUrl="https://example.test" storage={store} fetch={fetch} now={() => 0} />,
    );
    fireEvent.click(screen.getByRole("button", { name: "More" }));
    const items = screen
      .getByRole("heading", { name: "Looking back" })
      .parentElement!.querySelectorAll("li button strong");
    expect(items[0]!.textContent).toBe("Week recap");
    expect(urls.some((u) => u.includes("/story"))).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Week recap" }));
    await waitFor(() =>
      expect(screen.getByRole("heading", { name: `Week ${STORY.week} recap` })).toBeTruthy(),
    );
    expect(urls.some((u) => u.endsWith(`/sleeper/leagues/${LEAGUE}/story`))).toBe(true);
  });
});
