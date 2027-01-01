import { cleanup, fireEvent, render, screen, within, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { WeekStory } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import { LeagueApp } from "../src/league/LeagueApp";
import { saveChoice, type LeagueFetch } from "../src/league/load";
import { pts } from "../src/league/pts";
import { Story } from "../src/league/Story";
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
  return {
    serverUrl: "https://example.test",
    fetch,
    token: TOKEN,
    platform,
    leagueId: LEAGUE,
    username: "me",
  };
}

/** What the two copy buttons say, the group chat's first. */
const said = (): string =>
  screen
    .getAllByRole("status")
    .map((e) => e.textContent)
    .join("");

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
  });

  it("shows the top three and you of a long ranking, and leads to the rest", async () => {
    // Twelve teams, so the ranking is worth cutting; yours is the last.
    const added = Array.from({ length: 8 }, (_, i) => ({
      ...STORY.table[0]!,
      team: 20 + i,
      name: `Team ${20 + i}`,
      rank: 5 + i,
    }));
    const table = [...STORY.table, ...added];
    const all = table.filter((t) => t.rank !== null).length;
    const onOpenTab = vi.fn();
    const show = (mine: number | null): void => {
      cleanup();
      const story = { ...STORY, table, mine };
      const fetch = () => Promise.resolve(answer(200, story));
      render(<Story {...props(fetch)} onOpenTab={onOpenTab} />);
    };
    const rows = (): number =>
      document.querySelectorAll('[aria-labelledby="otw-power"] .otl-team-name').length;
    show(27);
    const more = await screen.findByRole("button", { name: `All ${all} teams` });
    expect(rows()).toBe(4);
    expect(screen.getByText("Team 27 (you)")).toBeTruthy();
    fireEvent.click(more);
    expect(onOpenTab).toHaveBeenCalledWith("power");
    show(null); // whose team it is isn't known: nothing to cut it down to
    await screen.findByRole("heading", { name: `Power rankings after week ${STORY.week}` });
    expect(rows()).toBe(all);
  });

  it("puts the games beside the awards and rankings, and next week beside the copies", async () => {
    const pairs = (): string[][] =>
      [...document.querySelectorAll(".otw-pair.ots-beside")].map((pair) =>
        [...pair.children].map((side) =>
          (side.matches("section") ? [side] : [...side.querySelectorAll("section")])
            .map((card) => card.getAttribute("aria-labelledby"))
            .join(" "),
        ),
      );
    render(<Story {...props(() => Promise.resolve(answer(200, STORY)))} />);
    await screen.findByRole("heading", { name: "Next week" });
    expect(pairs()).toEqual([
      ["otw-title otw-games", "otw-awards otw-power"],
      ["otw-next", "otw-share"],
    ]);
    cleanup();
    // The last week, with nothing to rank and no awards: no half stands empty.
    const table = STORY.table.map((team) => ({ ...team, rank: null }));
    const last = { ...STORY, table, recap: { ...STORY.recap, awards: [], watch: null } };
    render(<Story {...props(() => Promise.resolve(answer(200, last)))} />);
    await screen.findByRole("heading", { name: "Share it" });
    expect(pairs()).toEqual([]);
  });

  it("shows each game as two teams with their scores, the loser marked", async () => {
    render(<Story {...props(() => Promise.resolve(answer(200, { ...STORY, mine: 1 })))} />);
    await screen.findByRole("heading", { name: "The other games" });
    const games = [...document.querySelectorAll(".otl-game")].slice(0, STORY.recap.games.length);
    expect(games.length).toBe(STORY.games.length);
    games.forEach((block, i) => {
      // Your own game leads; the others keep the recap's order.
      const own = (t: { game: number }) =>
        [STORY.games[t.game]!.first.team, STORY.games[t.game]!.second.team].includes(1);
      const texts = [...STORY.recap.games].sort((a, b) => Number(own(b)) - Number(own(a)));
      const game = STORY.games[texts[i]!.game]!;
      const rows = [
        ...block.querySelectorAll<HTMLElement>(i === 0 ? ".otw-side" : ".otl-gameside"),
      ];
      // Your own team (number 1 here) is "You", and on the left of the game that leads.
      const shown = (side: { team: number; name: string }) => (side.team === 1 ? "You" : side.name);
      const sides = [game.first, game.second];
      if (i === 0) sides.sort((a, b) => Number(b.team === 1) - Number(a.team === 1));
      expect(rows.map((r) => r.querySelector(".otl-team-name")?.textContent)).toEqual(
        sides.map(shown),
      );
      expect(rows.map((r) => r.querySelector(".otl-fig-num, .otw-pts")?.textContent)).toEqual(
        sides.map((side) => pts(side.points)),
      );
      expect(rows.map((r) => r.dataset.lost)).toEqual(
        sides.map((side) => String(side.team !== game.winner)),
      );
      expect(block.querySelectorAll(".ots-team").length).toBe(2);
    });
    expect(document.querySelectorAll(".otw-side [data-mine]").length).toBeGreaterThan(0);
  });

  it("shows who brought each side most, and gives each award a row", async () => {
    render(<Story {...props(() => Promise.resolve(answer(200, STORY)))} />);
    await screen.findByRole("heading", { name: "Awards" });
    const game = STORY.games[STORY.recap.games[0]!.game]!;
    const best = [...document.querySelectorAll(".otw-best li")].map((li) => li.textContent);
    expect(best).toEqual(
      [game.first, game.second].map(
        ({ starters: [man] }) => `${man!.name} ${pts(man!.points)} points`,
      ),
    );
    const awards = [...document.querySelectorAll(".otw-awards li")].map((li) => li.textContent);
    expect(awards).toHaveLength(STORY.recap.awards.length);
    expect(awards[0]).toBe("High score Sofa Kings 152.6 ");
    expect(awards.at(-1)).toBe("Top starter Player 9 (Sofa Kings) 28.3 ");
  });

  it("gives every team tied for an award its own row, and nobody a best starter at zero", async () => {
    const [first] = STORY.awards;
    const tied = {
      ...first!,
      entries: [first!.entries[0]!, { ...first!.entries[0]!, team: 9, name: "Twins" }],
    };
    const idle = (side: (typeof STORY.games)[number]["first"]) => ({ ...side, starters: [] });
    const games = STORY.games.map((g) => ({ ...g, first: idle(g.first) }));
    render(
      <Story {...props(() => Promise.resolve(answer(200, { ...STORY, awards: [tied], games })))} />,
    );
    await screen.findByRole("heading", { name: "Awards" });
    const rows = [...document.querySelectorAll(".otw-awards li")].map((li) => li.textContent);
    expect(rows).toEqual(["High score, tied Sofa Kings 152.6 ", "High score, tied Twins 152.6 "]);
    expect(document.querySelector(".otw-best")).toBeNull();
  });

  it("says no score twice: a game's two scores are only in its rows", async () => {
    render(<Story {...props(() => Promise.resolve(answer(200, STORY)))} />);
    await screen.findByRole("heading", { name: "The other games" });
    const first = STORY.games[STORY.recap.games[0]!.game]!.first;
    expect(document.querySelector(".otw-lead")!.textContent).not.toContain(
      `${first.name} ${pts(first.points)},`,
    );
  });

  it("lists everyone's score in a league without games, a dash where there is none", async () => {
    const table = STORY.table.map((t, i) => ({ ...t, points: i === 0 ? null : 80 + i }));
    const recap = { ...STORY.recap, games: [], watch: null };
    const story = { ...STORY, guillotine: true, games: [], nextGames: [], table, recap };
    render(<Story {...props(() => Promise.resolve(answer(200, story)))} />);
    const list = (await screen.findByRole("heading", { name: "Scores" })).parentElement!;
    const rows = [...list.querySelectorAll("li")];
    expect(rows.length).toBe(table.length);
    expect(rows[0]!.textContent).toContain(table.at(-1)!.name);
    expect(rows.at(-1)!.querySelector(".otl-fig-num")?.textContent).toBe("–");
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
    expect(urls[0]).toMatch(/\/sleeper\/leagues\/\d+\/story\?user=me$/);
    fireEvent.change(select, { target: { value: "2" } });
    await waitFor(() => expect(urls.at(-1)).toMatch(/story\?week=2&user=me$/));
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

  it("shows one decimal, two for a few hundredths", () => {
    expect(pts(115.72)).toBe("115.7");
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
    fireEvent.click(await screen.findByRole("button", { name: "Copy for the chat" }));
    expect(await screen.findByRole("button", { name: "Copied" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Copy for your own AI" }));
    await waitFor(() => expect(said()).toMatch(/Copied the facts/));
    expect(written).toEqual([STORY.recap.chat, STORY.recap.ai]);
    expect(written[0]!.length).toBeLessThanOrEqual(700);
    expect(screen.getByText(/team and player names/i)).toBeTruthy();
  });

  it("says so when copying is not possible or refused", async () => {
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: undefined });
    render(<Story {...props(() => Promise.resolve(answer(200, STORY)))} />);
    fireEvent.click(await screen.findByRole("button", { name: "Copy for the chat" }));
    // The words themselves then, to copy by hand.
    expect(screen.getByRole("textbox", { name: "Text for the chat" })).toHaveProperty(
      "value",
      STORY.recap.chat,
    );
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText: () => Promise.reject(new Error("no")) },
    });
    fireEvent.click(screen.getByRole("button", { name: "Copy for your own AI" }));
    await waitFor(() => expect(said()).toMatch(/didn't allow copying/));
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
    const long =
      "The recap covers one week (two in the playoffs), and some of this league's matchups last longer.";
    render(<Story {...props(() => Promise.resolve(answer(409, { detail: long })))} />);
    expect(await screen.findByText(long)).toBeTruthy();
    cleanup();
    const playoff = { ...STORY, playoff: true };
    render(<Story {...props(() => Promise.resolve(answer(200, playoff)))} />);
    expect(await screen.findByText("Playoff week")).toBeTruthy();
    expect(screen.getByText(/Playoff week: records, luck and head-to-head stay/)).toBeTruthy();
    cleanup();
    const none = {
      ...STORY,
      games: [],
      recap: { ...STORY.recap, games: [], watch: null },
    };
    render(<Story {...props(() => Promise.resolve(answer(200, none)))} />);
    expect(await screen.findByText(/no head-to-head games/)).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "The other games" })).toBeNull();
    cleanup();
    const without = { ...none, playoff: true };
    render(<Story {...props(() => Promise.resolve(answer(200, without)))} />);
    expect(await screen.findByRole("button", { name: /Copy for the chat/ })).toBeTruthy();
    expect(screen.queryByText(/Playoff week|no head-to-head games/)).toBeNull();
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

  it("is a tile under More, 'The season so far', and loads its code when opened", async () => {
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
    const group = screen.getByRole("heading", { name: "The season so far" }).parentElement!;
    expect(within(group).getByRole("button", { name: "Week recap" })).toBeTruthy();
    expect(urls.some((u) => u.includes("/story"))).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Week recap" }));
    await waitFor(() =>
      expect(screen.getByRole("heading", { name: `Week ${STORY.week} recap` })).toBeTruthy(),
    );
    expect(urls.some((u) => u.endsWith(`/sleeper/leagues/${LEAGUE}/story?user=someone`))).toBe(
      true,
    );
  });

  it("tells a two-week matchup's half, and both weeks' points", async () => {
    const lead = STORY.recap.games[0]!.game;
    const withHalf = (half: 1 | 2, totalFirst: number | null, totalSecond: number | null) => ({
      ...STORY,
      games: STORY.games.map((g, i) => (i === lead ? { ...g, half, totalFirst, totalSecond } : g)),
    });
    render(<Story {...props(() => Promise.resolve(answer(200, withHalf(2, 338.4, 292.9))))} />);
    const game = STORY.games[lead]!;
    // The large figures are the ones that decided it; this week's own stand under them.
    const week = `This week ${pts(game.first.points)} to ${pts(game.second.points)}`;
    expect(await screen.findByText(week)).toBeTruthy();
    expect([...document.querySelectorAll(".otw-pts")].map((e) => e.textContent)).toEqual([
      "338.4",
      "292.9",
    ]);
    cleanup();
    render(<Story {...props(() => Promise.resolve(answer(200, withHalf(1, null, null))))} />);
    expect(await screen.findByText("Week 1 of 2")).toBeTruthy();
    cleanup();
    // ESPN's total isn't the two weeks added up (issue #1931): this week's own aren't shown.
    const decided = withHalf(2, 338.4, 292.9);
    const unsure = { ...decided, games: decided.games.map((g) => ({ ...g, unsure: true })) };
    render(<Story {...props(() => Promise.resolve(answer(200, unsure)))} />);
    expect(await screen.findByText("Week 2 of 2")).toBeTruthy();
    expect(screen.queryByText(week)).toBeNull();
  });

  it("leads a guillotine week with who was knocked out", async () => {
    const out = STORY.table[2]!;
    const lead = `Knocked out: ${out.name}, 71.0 points. 9 teams left.`;
    const story = {
      ...STORY,
      guillotine: true,
      games: [],
      nextGames: [],
      knockedOut: [{ team: out.team, name: out.name, points: 71 }],
      recap: { ...STORY.recap, games: [], watch: null, lead },
    };
    render(<Story {...props(() => Promise.resolve(answer(200, story)))} />);
    expect(await screen.findByText(lead)).toBeTruthy();
    const tags = screen.getAllByText("Knocked out");
    expect(tags.length).toBe(1);
    expect(tags[0]!.closest("li")!.textContent).toContain(out.name);
  });
});
